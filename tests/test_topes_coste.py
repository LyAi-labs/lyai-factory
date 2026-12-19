#!/usr/bin/env python3
"""test_topes_coste · Verifica que se aplican los topes de coste por proyecto (5 $/dia) y total (15 $/dia)."""
import os
import sys
import tempfile
import time
import unittest

F = os.path.dirname(os.path.abspath(__file__))
N = os.path.join(os.path.dirname(F), "nucleo")
sys.path.insert(0, N)

import orquestar  # noqa: E402
import proyecto  # noqa: E402


class TestTopesCoste(unittest.TestCase):
    def test_tope_proyecto_individual(self):
        with tempfile.TemporaryDirectory() as td:
            st = os.path.join(td, "lyai-ski")
            os.makedirs(st)
            # Simular gasto de 5.5 $ en el proyecto
            coste_file = os.path.join(st, "ejecucion.coste")
            with open(coste_file, "w") as f:
                f.write("5.50")

            motivo = orquestar.parar(st, tope_proy=5.0, tope_total=15.0)
            self.assertIsNotNone(motivo)
            self.assertIn("tope diario de 5.0 $ alcanzado en proyecto", motivo)

    def test_bajo_tope_pasa(self):
        with tempfile.TemporaryDirectory() as td:
            st = os.path.join(td, "lyai-ski")
            os.makedirs(st)
            with open(os.path.join(st, "ejecucion.coste"), "w") as f:
                f.write("2.10")

            # aislar del gasto real de LyAi: el total se suma sobre este directorio, no sobre el estado real
            orig_sroot = getattr(proyecto, "STATE_ROOT", None)
            try:
                proyecto.STATE_ROOT = td
                motivo = orquestar.parar(st, tope_proy=5.0, tope_total=15.0)
            finally:
                proyecto.STATE_ROOT = orig_sroot
            self.assertIsNone(motivo)

    def test_tope_total_acumulado_lyai(self):
        with tempfile.TemporaryDirectory() as td:
            # Crear estructura de state_root con varios proyectos
            p1 = os.path.join(td, "lyai-ski")
            p2 = os.path.join(td, "lyai-prensa")
            p3 = os.path.join(td, "lyai-dnbculture")
            for p, gasto in [(p1, "4.80"), (p2, "4.90"), (p3, "5.50")]:
                os.makedirs(p)
                with open(os.path.join(p, "run.coste"), "w") as f:
                    f.write(gasto)

            orig_sroot = getattr(proyecto, "STATE_ROOT", None)
            try:
                proyecto.STATE_ROOT = td
                # Proyecto p1 gastó 4.80 (menor a 5.0), pero el total 4.8+4.9+5.5 = 15.2 (supera 15.0)
                motivo = orquestar.parar(p1, tope_proy=5.0, tope_total=15.0)
                self.assertIsNotNone(motivo)
                self.assertIn("tope total diario de 15.0 $ alcanzado en toda LyAi", motivo)
            finally:
                proyecto.STATE_ROOT = orig_sroot


if __name__ == "__main__":
    unittest.main()
