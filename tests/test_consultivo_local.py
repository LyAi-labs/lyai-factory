#!/usr/bin/env python3
"""Spec t-b8efea9ec4: el revisor local es consultivo y infra va a blindado."""
import json, os, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nucleo"))
import orquestar, router


class FakeGW:
    MODELO_CODER = "fake"
    def esta_disponible(self, timeout=1): return True
    def inferir_json(self, prompt, modelo=None, timeout=1): return {"status": "aprobado", "hallazgos": []}


class T(unittest.TestCase):
    def test_local_no_aprueba_ni_rechaza(self):
        orig = orquestar.gateway_local
        orquestar.gateway_local = FakeGW()
        try:
            d = tempfile.mkdtemp(); salida = os.path.join(d, "r1-codigo.json")
            rc = orquestar._respaldo_local("codigo", "p", salida)
            self.assertEqual(rc, 1)                                   # no cuenta como veredicto
            self.assertFalse(os.path.exists(salida))                  # no hay veredicto aprobable
            self.assertTrue(os.path.exists(salida + ".consultivo.json"))  # queda como evidencia
        finally:
            orquestar.gateway_local = orig

    def test_infra_es_blindado(self):
        self.assertEqual(router.resolver_modo("auto", diff="", riesgo="infra", titulo="x"), "blindado")


if __name__ == "__main__":
    unittest.main()
