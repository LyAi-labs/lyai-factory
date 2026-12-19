#!/usr/bin/env python3
"""test_tablero_multiproyecto · Verifica el soporte multiproyecto en tablero.py y generar-dashboard.py."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

F = os.path.dirname(os.path.abspath(__file__))
N = os.path.join(os.path.dirname(F), "nucleo")
sys.path.insert(0, N)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _workspace; _workspace.preparar()  # noqa: E402,E702
import proyecto  # noqa: E402


class TestTableroMultiproyecto(unittest.TestCase):
    def test_tablero_global_devuelve_todos_los_proyectos(self):
        cmd = [sys.executable, os.path.join(N, "tablero.py")]
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        datos = json.loads(res.stdout)
        self.assertIn("proyectos", datos)
        self.assertIn("demo-web", datos["proyectos"])
        self.assertIn("demo-api", datos["proyectos"])
        self.assertIn("cols", datos)

    def test_tablero_filtrado_por_proyecto(self):
        cmd = [sys.executable, os.path.join(N, "tablero.py"), "--proyecto", "demo-web"]
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        datos = json.loads(res.stdout)
        self.assertIn("cols", datos)
        # Verificar que no hay tareas de otros proyectos coladas en la vista filtrada
        for col_nombre, tarjetas in datos["cols"]:
            for t in tarjetas:
                if t.get("proyecto"):
                    self.assertEqual(t.get("proyecto"), "demo-web")

    def test_generar_dashboard_con_proyecto(self):
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "dash.html")
            cmd = [sys.executable, os.path.join(N, "generar-dashboard.py"), out, "--proyecto", "demo-web"]
            res = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0)
            self.assertTrue(os.path.isfile(out))
            with open(out, encoding="utf8") as f:
                c = f.read()
                self.assertIn("Fábrica", c)


if __name__ == "__main__":
    unittest.main()
