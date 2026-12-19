#!/usr/bin/env python3
"""test_factory_guard · Prueba la guarda de latido y alertas si la fabrica deja de correr."""
import datetime
import json
import os
import sys
import tempfile
import unittest

F = os.path.dirname(os.path.abspath(__file__))
N = os.path.join(os.path.dirname(F), "nucleo")
sys.path.insert(0, N)

import factory_guard  # noqa: E402
import proyecto  # noqa: E402


class TestFactoryGuard(unittest.TestCase):
    def test_salud_con_latido_fresco(self):
        with tempfile.TemporaryDirectory() as td:
            st = os.path.join(td, "lyai-ski")
            os.makedirs(st)
            ts = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=10)
            with open(os.path.join(st, "last-run.json"), "w") as f:
                json.dump({"last_run": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "sources_ok": 6, "sources_total": 6}, f)

            sano, msg = factory_guard.comprobar_salud_proyecto("lyai-ski", st)
            self.assertTrue(sano)
            self.assertIn("Sana", msg)

    def test_alerta_si_latido_caduca(self):
        with tempfile.TemporaryDirectory() as td:
            st = os.path.join(td, "lyai-ski")
            os.makedirs(st)
            ts = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=50)
            with open(os.path.join(st, "last-run.json"), "w") as f:
                json.dump({"last_run": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "sources_ok": 6, "sources_total": 6}, f)

            sano, msg = factory_guard.comprobar_salud_proyecto("lyai-ski", st)
            self.assertFalse(sano)
            self.assertIn("Latido caducado", msg)

    def test_alerta_con_fichero_stop(self):
        with tempfile.TemporaryDirectory() as td:
            st = os.path.join(td, "lyai-ski")
            os.makedirs(st)
            with open(os.path.join(st, "STOP"), "w") as f:
                f.write("parada")

            sano, msg = factory_guard.comprobar_salud_proyecto("lyai-ski", st)
            self.assertFalse(sano)
            self.assertIn("STOP", msg)

    def test_envio_alerta_y_throttling(self):
        with tempfile.TemporaryDirectory() as td:
            mock_bin = os.path.join(td, "mock_notify.sh")
            with open(mock_bin, "w") as f:
                f.write("#!/bin/bash\necho \"NOTIFIED: $@\" >> " + os.path.join(td, "calls.log") + "\nexit 0\n")
            os.chmod(mock_bin, 0o755)

            # Primer disparo -> enviado
            ok1 = factory_guard.enviar_alerta("Aviso 1", notify_bin=mock_bin, state_root=td)
            self.assertTrue(ok1)
            self.assertTrue(os.path.isfile(os.path.join(td, "calls.log")))

            # Segundo disparo inmediato -> throttled (no reenvia)
            ok2 = factory_guard.enviar_alerta("Aviso 2", notify_bin=mock_bin, state_root=td)
            self.assertFalse(ok2)
            with open(os.path.join(td, "calls.log")) as f:
                lineas = f.readlines()
            self.assertEqual(len(lineas), 1)


if __name__ == "__main__":
    unittest.main()
