#!/usr/bin/env python3
import os
import sys
import unittest

F = os.path.dirname(os.path.abspath(__file__))
N = os.path.join(os.path.dirname(F), "nucleo")
sys.path.insert(0, N)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _workspace; _workspace.preparar()  # noqa: E402,E702
import modo  # noqa: E402
import proyecto  # noqa: E402


class TestModoAutonomia(unittest.TestCase):
    def test_modo_por_defecto_es_supervisado(self):
        cfg = proyecto.cargar("demo-web")
        self.assertEqual(cfg.get("modo_autonomia", "supervisado"), "supervisado")

    def test_cambio_modo_en_lab(self):
        # Asegurar lab existe
        modo.fijar_modo("demo-lab", "supervisado")
        self.assertEqual(modo.obtener_modo("demo-lab"), "supervisado")

        modo.fijar_modo("demo-lab", "full")
        self.assertEqual(modo.obtener_modo("demo-lab"), "full")

        cfg = proyecto.cargar("demo-lab")
        self.assertEqual(cfg["modo_autonomia"], "full")

    def test_validacion_modo_invalido(self):
        with self.assertRaises(ValueError):
            modo.fijar_modo("demo-lab", "invalido")


if __name__ == "__main__":
    unittest.main()
