#!/usr/bin/env python3
"""Pruebas unitarias y de integración para el Local Inference Gateway."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nucleo"))
import gateway_local


@unittest.skipUnless(gateway_local.esta_disponible(), "Ollama no disponible en local (se prueba solo donde hay modelo local)")
class TestGatewayLocal(unittest.TestCase):
    def test_01_conexion(self):
        self.assertTrue(gateway_local.esta_disponible(), "Ollama debe estar accesible localmente")

    def test_02_clasificacion_intake(self):
        res = gateway_local.clasificar_intake(
            "fix(frontend): corregir solapamiento de selector en mobile",
            origen="github_issues"
        )
        self.assertIsNotNone(res, "Debe retornar un JSON parseado")
        self.assertIn("destino", res)
        self.assertIn("riesgo", res)
        self.assertIn("zona", res)
        self.assertIn(res["destino"], ["expres", "spec", "investigar", "decision"])

    def test_03_diagnostico_test_fallo(self):
        salida_error = """
=================================== FAILURES ===================================
_________________________ test_coherencia_sdd _________________________
tests/test_coherencia.py:42: in test_coherencia_sdd
    assert result == "OK", "Fallo de asercion"
E   AssertionError: Fallo de asercion
=========================== 1 failed in 0.12s ===========================
"""
        diag = gateway_local.diagnosticar_fallo_test(salida_error)
        self.assertIsNotNone(diag, "Debe retornar diagnóstico estructurado")
        self.assertEqual(diag.get("status"), "fallo")
        self.assertTrue(
            "test_coherencia" in str(diag.get("modulo_fallido")) or "coherencia" in str(diag.get("resumen_error")),
            "Debe identificar el módulo o causa del fallo"
        )


if __name__ == "__main__":
    unittest.main()
