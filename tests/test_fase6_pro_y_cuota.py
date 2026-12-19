#!/usr/bin/env python3
"""Prueba de Fase 6:
1. Plan Pro: Asignación de modelos según carril (Sonnet en exprés/parches, Opus/Pro en SDD).
2. Pausa preventiva si el consumo diario alcanza el umbral de seguridad (>= 90% del límite)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nucleo"))
import router
import orquestar


class TestFase6(unittest.TestCase):
    def test_01_motor_gemini_forzado_y_auto(self):
        # Cascada tri-motor (t-ca52093384): auto -> gemini -> claude -> qwen; FACTORY_MOTOR=gemini fuerza Gemini.
        os.environ["FACTORY_MOTOR"] = "gemini"
        orig_which = router.shutil.which
        try:
            self.assertEqual(router.motor(), "gemini")
            for carril, riesgo in (("FTD", "visual"), ("SDD", "datos")):
                self.assertIn("gemini", router.modelo_builder(carril=carril, riesgo=riesgo).lower())
            os.environ["FACTORY_MOTOR"] = "auto"
            os.environ["FACTORY_CLAUDE_CUOTA_FILE"] = "/tmp/_cuota_test_fase6.json"
            router.shutil.which = lambda cmd: f"/usr/bin/{cmd}" if cmd in ("agy", "claude") else None
            self.assertEqual(router.motor(), "gemini")  # agy disponible sin cuarentena: gemini primero
            router.marcar_claude_sin_cuota("test")
            self.assertEqual(router.motor(), "gemini")  # disyuntor Claude activo: sigue en Gemini
            if os.path.exists("/tmp/_cuota_test_fase6.json"):
                os.remove("/tmp/_cuota_test_fase6.json")
            self.assertIn(router.motor(), ("gemini", "claude", "qwen"))
        finally:
            router.shutil.which = orig_which
            os.environ.pop("FACTORY_MOTOR", None)
            os.environ.pop("FACTORY_CLAUDE_CUOTA_FILE", None)

    def test_01f_modelo_por_rol_sin_high(self):
        prev = os.environ.pop("FACTORY_AGY_MODEL", None)
        try:
            self.assertEqual(router.modelo_agy("explorador"), "gemini-4-hydrogen-medium")
            self.assertEqual(router.modelo_agy("spec"), "gemini-4-hydrogen-medium")  # mas vueltas que razonamiento (router.py MODELO_ROL)
            for rol in ("builder", "codigo", "ui", "ux", "seguridad", "approver", "coherencia"):
                self.assertEqual(router.modelo_agy(rol), "gemini-4-hydrogen-medium")  # high: 12x mas lento medido
            os.environ["FACTORY_AGY_MODEL"] = "gemini-4-hydrogen-high"
            self.assertEqual(router.modelo_agy("codigo"), "gemini-4-hydrogen-high")
        finally:
            if prev is None:
                os.environ.pop("FACTORY_AGY_MODEL", None)
            else:
                os.environ["FACTORY_AGY_MODEL"] = prev

    def test_01b_motor_claude_reactivable(self):
        os.environ["FACTORY_MOTOR"] = "claude"
        try:
            self.assertIn("sonnet", router.modelo_builder(carril="FTD", riesgo="visual").lower())
            self.assertIn("opus", router.modelo_builder(carril="SDD", riesgo="datos").lower())
        finally:
            del os.environ["FACTORY_MOTOR"]

    def test_01e_escaner_de_secretos_sin_falsos_positivos(self):
        hay = lambda t: any(rx.search(t) for rx in orquestar._RX_SECRETOS)
        self.assertFalse(hay("+contacto: ignacio@lyai.es\n+telefono 600 123 456 789"))
        self.assertTrue(hay("+GEMINI_API_KEY=AIza" + "a" * 30))
        self.assertTrue(hay("+password = 'abc12345'"))

    def test_01c_bwrap_confina_escritura(self):
        import shutil
        import tempfile
        if not shutil.which("bwrap"):
            self.skipTest("sin bwrap")
        wt = tempfile.mkdtemp()
        os.makedirs(os.path.expanduser("~/.gemini"), exist_ok=True)
        cmd = orquestar._envolver_bwrap(["sh", "-c", f"touch {wt}/ok; touch /srv/NO_DEBE_EXISTIR 2>/dev/null; touch $HOME/NO_DEBE_EXISTIR 2>/dev/null; true"], wt, escribible=True)
        import subprocess
        subprocess.run(cmd, capture_output=True, timeout=30)
        self.assertTrue(os.path.exists(f"{wt}/ok"))
        self.assertFalse(os.path.exists("/srv/NO_DEBE_EXISTIR"))
        self.assertFalse(os.path.exists(os.path.expanduser("~/NO_DEBE_EXISTIR")))

    def test_01d_cadenas_sin_api_ni_claude(self):
        import json
        with open(os.path.join(os.path.dirname(__file__), "..", "docs", "cadenas-revisor.json")) as f:
            c = json.load(f)
        for k in ("default", "ux", "seguridad"):
            self.assertEqual(c[k], ["agy", "local"])

    def test_02_pausa_cuota_limite_90_porciento(self):
        # Con límite de 5.0$, a partir de 4.50$ (90%) se activa aviso o pausa preventiva
        tope = 5.0
        gasto_seguro = 4.0
        gasto_limite = 4.55
        
        estado_seguro = orquestar.evaluar_alerta_cuota(gasto=gasto_seguro, tope=tope)
        self.assertFalse(estado_seguro["pausar"], "Con 80% no debe pausar")

        estado_alerta = orquestar.evaluar_alerta_cuota(gasto=gasto_limite, tope=tope)
        self.assertTrue(estado_alerta["pausar"], "A partir del 90% debe pausar o exigir aprobación")
        self.assertTrue("90%" in estado_alerta["motivo"] or "91%" in estado_alerta["motivo"])


if __name__ == "__main__":
    unittest.main()
