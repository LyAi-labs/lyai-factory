#!/usr/bin/env python3
"""test_extension_v1 · Verifica la estructura, integridad y manifiesto de la nueva extensión de VS Code / Antigravity IDE."""
import json
import os
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VSCODE = os.path.join(ROOT, "vscode")


class TestExtensionV1(unittest.TestCase):
    def test_estructura_nueva_extension(self):
        self.assertTrue(os.path.isdir(VSCODE), "El directorio vscode/ debe existir")
        self.assertTrue(os.path.isfile(os.path.join(VSCODE, "package.json")), "package.json nuevo debe existir")
        self.assertTrue(os.path.isfile(os.path.join(VSCODE, "tsconfig.json")), "tsconfig.json debe existir")
        self.assertTrue(os.path.isfile(os.path.join(VSCODE, "src", "extension.ts")), "extension.ts debe existir")
        self.assertTrue(os.path.isfile(os.path.join(VSCODE, "src", "panelProvider.ts")), "panelProvider.ts debe existir")
        self.assertTrue(os.path.isfile(os.path.join(VSCODE, "src", "tableroBridge.ts")), "tableroBridge.ts debe existir")
        self.assertTrue(os.path.isfile(os.path.join(VSCODE, "instalar.sh")), "instalar.sh debe existir")

    def test_manifiesto_package_json(self):
        pkg_file = os.path.join(VSCODE, "package.json")
        with open(pkg_file, "r", encoding="utf8") as f:
            pkg = json.load(f)

        self.assertEqual(pkg.get("name"), "factoria")
        self.assertEqual(pkg.get("publisher"), "lyai")
        self.assertEqual(pkg.get("version"), "1.3.0")
        self.assertEqual(pkg.get("main"), "./dist/extension.js")

        views = pkg.get("contributes", {}).get("views", {})
        self.assertIn("factoria", views)
        self.assertTrue(any(v.get("id") == "factoria.panel" for v in views["factoria"]))

    def test_sintaxis_instalar_sh(self):
        sh_path = os.path.join(VSCODE, "instalar.sh")
        res = subprocess.run(["bash", "-n", sh_path], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"Error de sintaxis en instalar.sh: {res.stderr}")

    def test_tablero_bridge_soporte(self):
        tablero_py = os.path.join(ROOT, "nucleo", "tablero.py")
        self.assertTrue(os.path.isfile(tablero_py), "tablero.py debe existir para el puente")
        res = subprocess.run(["python3", tablero_py, "--proyecto", "lyai-ski"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"tablero.py debe retornar exit 0: {res.stderr}")
        data = json.loads(res.stdout)
        self.assertIn("cols", data)
        col_names = [c[0] for c in data["cols"]]
        self.assertIn("Inbox", col_names)
        self.assertIn("Builder", col_names)
        self.assertIn("Tu OK", col_names)


if __name__ == "__main__":
    unittest.main()
