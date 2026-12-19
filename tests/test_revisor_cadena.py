#!/usr/bin/env python3
"""Revisores sin bloqueo (Ignacio 2026-11-05: «no bloquear el flujo»).
Cadena agy -> api -> local -> claude; un fallo de infraestructura pasa al siguiente y nunca es objecion.
Sin red ni modelos: cada eslabon se sustituye por un doble."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nucleo"))
import revisor_gemini as R  # noqa: E402

DIFF = "diff --git a/frontend/app/chat.tsx b/frontend/app/chat.tsx\n+  paddingBottom: 96,\n"
OK = json.dumps({"status": "aprobado", "hallazgos": [], "evidencia": [{"prueba": "lectura del diff", "resultado": "sin problemas"}],
                 "sin_comprobar": [], "fuera_de_alcance": [], "incidencias": []})


def falla(nombre):
    def f(prompt, imagenes):
        raise RuntimeError(f"HTTP 429 con todas las claves ({nombre})")
    return f


def responde(txt):
    return lambda prompt, imagenes: txt


class TestCadena(unittest.TestCase):
    def setUp(self):
        self.orig = dict(R.ESLABONES)
        self.cad = R.cadena
        R.cadena = lambda rol: ["agy", "api", "local", "claude"]
        self.fam = R.FAMILIA_BUILDER
        R.FAMILIA_BUILDER = "claude"  # estas pruebas fijan la familia antigua; abajo hay una con el Builder Gemini

    def tearDown(self):
        R.ESLABONES.clear()
        R.ESLABONES.update(self.orig)
        R.cadena = self.cad
        R.FAMILIA_BUILDER = self.fam

    def poner(self, **fns):
        for k, fn in fns.items():
            R.ESLABONES[k] = (fn, self.orig[k][1])

    def test_builder_gemini_anota_agy_y_no_local(self):
        R.FAMILIA_BUILDER = "gemini"
        self.poner(agy=responde(OK))
        v = R.revisar("ux", DIFF)
        self.assertTrue(any("misma familia" in n for n in v["sin_comprobar"]))
        self.poner(agy=falla("agy"), local=responde(OK), claude=falla("claude"))
        v = R.revisar("ux", DIFF)
        # el local es consultivo: no aprueba; sin otro revisor la revision se pausa (infra)
        self.assertEqual(v["status"], "blocked")
        self.assertTrue(v.get("infra"))
        self.assertEqual(v["consultivo"]["status"], "aprobado")

    def test_429_pasa_al_siguiente(self):
        self.poner(agy=falla("agy"), api=falla("api"), local=responde("texto previo " + OK), claude=falla("claude"))
        v = R.revisar("ux", DIFF)
        self.assertEqual(v["status"], "blocked")  # solo respondio el local: veredicto consultivo, no vinculante
        self.assertTrue(v.get("infra"))
        self.assertEqual(v["consultivo"]["modelo"], "local")

    def test_local_consultivo_no_sustituye_a_un_revisor_posterior(self):
        self.poner(agy=falla("agy"), api=falla("api"), local=responde(OK), claude=responde(OK))
        v = R.revisar("ux", DIFF)
        self.assertEqual(v["modelo"], "claude")  # el veredicto vinculante es el del siguiente eslabon, no el local
        self.assertEqual(v["status"], "aprobado")
        self.assertTrue(any("consultivo" in n for n in v["sin_comprobar"]))

    def test_todos_fallan_es_infra_no_objecion(self):
        self.poner(agy=falla("agy"), api=falla("api"), local=responde("no es json"), claude=falla("claude"))
        v = R.revisar("seguridad", DIFF)
        self.assertTrue(v["infra"])
        self.assertIn("infraestructura", v["incidencias"][0])

    def test_misma_familia_que_builder_se_anota(self):
        self.poner(agy=falla("agy"), api=falla("api"), local=falla("local"), claude=responde(OK))
        v = R.revisar("ux", DIFF)
        self.assertEqual(v["modelo"], "claude")
        self.assertTrue(any("misma familia" in n for n in v["sin_comprobar"]))

    def test_primer_eslabon_bueno_sin_notas(self):
        self.poner(agy=responde(OK))
        v = R.revisar("ux", DIFF)
        self.assertEqual(v["modelo"], "agy")
        self.assertEqual(v["sin_comprobar"], [])

    def test_confidencial_no_sale(self):
        llamado = []
        self.poner(agy=lambda p, i: llamado.append(1) or OK)
        v = R.revisar("ux", "diff --git a/backend/.env b/backend/.env\n+X=1\n")
        self.assertEqual(v["status"], "blocked")
        self.assertEqual(llamado, [])

    def test_cadena_en_un_solo_sitio(self):
        R.cadena = self.cad
        self.assertEqual(R.cadena("ux")[0], "agy")
        self.assertIn("local", R.cadena("rol-inexistente"))


class TestSinClaves(unittest.TestCase):
    def test_claves_deshabilitadas_sin_abrir_ficheros(self):
        m = mock.mock_open(read_data="")
        with mock.patch("builtins.open", m), mock.patch.object(R.proyecto, "cargar") as cargar:
            with self.assertRaisesRegex(RuntimeError, "deshabilitad"):
                R.claves()
        self.assertFalse(m.called)
        self.assertFalse(cargar.called)
        self.assertFalse(hasattr(R, "CANDIDATAS"))


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=1).result
    sys.exit(0 if r.wasSuccessful() else 1)
