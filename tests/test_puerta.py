#!/usr/bin/env python3
"""Puerta del verificador (2026-11-05): antes de cualquier revisor se ejecutan los comandos de la ficha y las
`Comprobacion:` de la spec aprobada; una rama no puede tocar zonas protegidas; un diff de codigo sin nada que
ejecutar no se aprueba. Sin red, sin modelos, sin docker."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nucleo"))
import verificador as V  # noqa: E402

DIFF_APP = "diff --git a/frontend/app/chat.tsx b/frontend/app/chat.tsx\n+x\n"
SPEC = "- CUANDO x EL SISTEMA DEBE y. Comprobación: `test -f existe.txt`\n- CUANDO z. Comprobación: `grep -q hola existe.txt`\n"


class TestPuerta(unittest.TestCase):
    def setUp(self):
        self.wt = tempfile.mkdtemp()
        with open(os.path.join(self.wt, "existe.txt"), "w") as f:
            f.write("hola\n")

    def cfg(self, comandos=()):
        return {"pruebas": {"comandos": list(comandos)}}

    def test_comprobaciones_de_la_spec_se_ejecutan_y_pasan(self):
        v = V.verificar(self.wt, DIFF_APP, self.cfg(), spec_txt=SPEC)
        self.assertTrue(v["ok"], v)
        self.assertEqual(len([p for p in v["pruebas"] if p["prueba"].startswith("spec:")]), 2)

    def test_comprobacion_que_falla_rechaza(self):
        v = V.verificar(self.wt, DIFF_APP, self.cfg(), spec_txt=SPEC + "- Comprobación: `test -f no-existe.txt`\n")
        self.assertFalse(v["ok"])

    def test_comando_de_la_ficha_que_falla_rechaza(self):
        v = V.verificar(self.wt, DIFF_APP, self.cfg(["exit 3"]), spec_txt=SPEC)
        self.assertFalse(v["ok"])
        self.assertTrue(any(p.get("rc") == 3 for p in v["pruebas"]))

    def test_codigo_sin_nada_que_ejecutar_no_aprueba(self):
        v = V.verificar(self.wt, DIFF_APP, self.cfg(), spec_txt="sin comprobaciones")
        self.assertFalse(v["ok"])

    def test_zona_protegida_rechaza(self):
        d = "diff --git a/.factory/proyecto.json b/.factory/proyecto.json\n+x\n" + DIFF_APP
        v = V.verificar(self.wt, d, self.cfg(), spec_txt=SPEC)
        self.assertFalse(v["ok"])
        self.assertTrue(any(p["prueba"] == "zonas protegidas" for p in v["pruebas"]))

    def test_diff_vacio_no_ejecuta_nada(self):
        v = V.verificar(self.wt, "", self.cfg(["exit 1"]), spec_txt=SPEC)
        self.assertTrue(v["ok"])
        self.assertFalse(v["aplica"])


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=1).result
    sys.exit(0 if r.wasSuccessful() else 1)
