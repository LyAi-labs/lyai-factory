#!/usr/bin/env python3
"""Regresión 2026-11-07 (+ prueba negativa O14): un nombre suelto casa con su ruta de ## Ficheros; uno ajeno sigue bloqueado."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "nucleo"))
import coherencia_sdd as c  # noqa: E402

AUT = {"nucleo/guardas_infra.py", "nucleo/inventario.py"}


class T(unittest.TestCase):
    def test_nombre_suelto_autorizado(self):
        self.assertTrue(c._autorizado("guardas_infra.py", AUT))

    def test_ruta_completa(self):
        self.assertTrue(c._autorizado("nucleo/inventario.py", AUT))

    def test_negativo_fichero_ajeno(self):
        self.assertFalse(c._autorizado("desplegar.py", AUT))

    def test_negativo_sufijo_parcial(self):
        self.assertFalse(c._autorizado("infra.py", AUT))

    def test_negativo_ruta_distinta(self):
        self.assertFalse(c._autorizado("otro/guardas_infra.py", AUT))


if __name__ == "__main__":
    unittest.main()
