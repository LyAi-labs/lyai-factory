#!/usr/bin/env python3
"""Pruebas unitarias de la sonda CódigoClaro para la Factoría IA."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nucleo"))
import sonda_codigoclaro as SC  # noqa: E402


class TestSondaCodigoClaro(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_proyecto_sin_js_ts_no_aplica_y_no_bloquea(self):
        """Un proyecto Python o doc sin JS/TS no debe fallar la sonda."""
        with open(os.path.join(self.test_dir, "app.py"), "w") as f:
            f.write("print('Hola mundo')\n")
        res = SC.auditar_worktree(self.test_dir)
        self.assertTrue(res["ok"])
        self.assertFalse(res["aplica"])

    @unittest.skipUnless(os.path.isfile(SC.CLI_PATH), "CodigoClaro CLI no instalado (CODIGOCLARO_CLI)")
    def test_codigo_peligroso_eval_bloquea_inmediatamente(self):
        """El uso de eval() en código generado por IA debe ser bloqueante."""
        with open(os.path.join(self.test_dir, "danger.js"), "w") as f:
            f.write("const res = eval('2 + 2');\n")
        res = SC.auditar_worktree(self.test_dir)
        self.assertFalse(res["ok"])
        self.assertTrue(res["aplica"])
        self.assertTrue(any("eval" in inc.lower() for inc in res["incidencias"]))

    @unittest.skipUnless(os.path.isfile(SC.CLI_PATH), "CodigoClaro CLI no instalado (CODIGOCLARO_CLI)")
    def test_codigo_limpio_con_test_aprueba(self):
        """Código estructurado y testeado debe ser aprobado."""
        with open(os.path.join(self.test_dir, "math.ts"), "w") as f:
            f.write("export function add(a: number, b: number): number {\n  return a + b;\n}\n")
        with open(os.path.join(self.test_dir, "math.test.ts"), "w") as f:
            f.write("import { add } from './math';\ntest('adds', () => { expect(add(1, 2)).toBe(3); });\n")
        res = SC.auditar_worktree(self.test_dir, umbral=50)
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["aplica"])
        self.assertGreaterEqual(res["score"], 50)


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=1).result
    sys.exit(0 if r.wasSuccessful() else 1)
