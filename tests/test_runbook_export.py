#!/usr/bin/env python3
"""test_runbook_export · Verifica la generación estructurada de runbooks en Markdown y HTML print-ready."""
import os
import shutil
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNBOOK_PY = os.path.join(ROOT, "nucleo", "runbook.py")

import sys
sys.path.insert(0, ROOT)
from nucleo.runbook import generar_runbook, DEFAULT_OUT_DIR


class TestRunbookExport(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="test_runbook_")

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_runbook_py_existe(self):
        self.assertTrue(os.path.isfile(RUNBOOK_PY), "nucleo/runbook.py debe existir")

    def test_generar_runbook_md_y_html(self):
        task_id = "test-task-abc"
        res = generar_runbook(task_id, proyecto_slug="demo-proy", salida_dir=self.tmpdir)

        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["task_id"], task_id)

        md_path = res["md_path"]
        html_path = res["html_path"]

        self.assertTrue(os.path.isfile(md_path), "Fichero Markdown debe existir")
        self.assertTrue(os.path.isfile(html_path), "Fichero HTML debe existir")

        # Comprobar Markdown
        with open(md_path, "r", encoding="utf8") as f:
            md_content = f.read()

        self.assertIn("# Dossier de Resolución Industrial", md_content)
        self.assertIn("Vector de Calidad Q", md_content)
        self.assertIn("Auditoría de Seguridad & Veto Aurelius", md_content)
        self.assertIn("checkpoint-pre-test-task-abc", md_content)
        self.assertIn("git reset --hard", md_content)

        # Comprobar HTML
        with open(html_path, "r", encoding="utf8") as f:
            html_content = f.read()

        self.assertIn("<!DOCTYPE html>", html_content)
        self.assertIn("@media print", html_content)
        self.assertIn("window.print()", html_content)
        self.assertIn("page-break-inside: avoid", html_content)
        self.assertIn("Vector de Calidad Q", html_content)
        self.assertIn("checkpoint-pre-test-task-abc", html_content)


if __name__ == "__main__":
    unittest.main()
