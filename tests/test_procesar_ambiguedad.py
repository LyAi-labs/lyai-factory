#!/usr/bin/env python3
"""procesar.evaluar_ambiguedad: determinista, 0 $, y retencion con --estricto-ambiguedad."""
import os, sys, tempfile, unittest
from unittest import mock
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "nucleo"))
import procesar  # noqa: E402


class TestAmbiguedad(unittest.TestCase):
    def test_vaga(self):
        r = procesar.evaluar_ambiguedad({"title": "mejorar cosas", "fingerprint": "abcdef1234567890"})
        self.assertTrue(r["ambigua"])
        self.assertTrue(r["motivos"])
        self.assertTrue(1 <= len(r["preguntas"]) <= 3)

    def test_vacia(self):
        self.assertTrue(procesar.evaluar_ambiguedad({})["ambigua"])

    def test_con_fichero(self):
        r = procesar.evaluar_ambiguedad({"title": "Error 500 en nucleo/bucle.py al cerrar la tarea",
                                         "detail": "Traceback KeyError 'run' en la linea 92"})
        self.assertEqual(r, {"ambigua": False, "motivos": [], "preguntas": []})

    def test_exploracion_previa(self):
        with tempfile.TemporaryDirectory() as st:
            fp = "abcdef1234567890"
            os.makedirs(os.path.join(st, "exploraciones"))
            with open(os.path.join(st, "exploraciones", fp[:12] + ".json"), "w") as f:
                f.write("{}")
            self.assertFalse(procesar.evaluar_ambiguedad({"title": "mejorar", "fingerprint": fp}, state_dir=st)["ambigua"])

    def test_estricto_retiene(self):
        plan = {"acciones": [{"accion": "spec_writer", "fingerprint": "f1", "titulo": "x", "usa_modelo": True,
                              "ambiguedad": {"ambigua": True, "motivos": ["m"], "preguntas": ["p?"]}}]}
        with tempfile.TemporaryDirectory() as st, mock.patch.object(procesar.subprocess, "run") as run:
            res = procesar.ejecutar(plan, {"state_dir": st, "repo_dir": st, "slug": "s"}, permitir_modelos=True,
                                    estricto_ambiguedad=True)
            run.assert_not_called()
        self.assertEqual(res[0]["estado"], "PENDIENTE_ACLARACION")
        self.assertEqual(res[0]["preguntas"], ["p?"])


if __name__ == "__main__":
    unittest.main()
