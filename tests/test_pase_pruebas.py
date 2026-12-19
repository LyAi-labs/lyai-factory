"""Pase de pruebas: la Factoria apagada para todos salvo el proceso con el token (Ignacio, 2026-12-10)."""
import importlib, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "nucleo"))


class TestPase(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        os.environ["FACTORY_STATE_ROOT"] = self.d
        os.environ.pop("FACTORY_PASE", None)
        import interruptor
        self.I = importlib.reload(interruptor)
        self.I.apagar("pruebas", "test")

    def tearDown(self):
        os.environ.pop("FACTORY_PASE", None)
        os.environ.pop("FACTORY_STATE_ROOT", None)

    def test_sin_token_sigue_apagada(self):
        self.I.crear_pase(1, "x")
        self.assertTrue(self.I.apagada())
        self.assertTrue(self.I.stop_activo())

    def test_con_token_encendida_solo_para_mi(self):
        tok, _ = self.I.crear_pase(1, "x")
        os.environ["FACTORY_PASE"] = tok
        self.assertFalse(self.I.apagada())
        self.assertFalse(self.I.stop_activo())
        os.environ["FACTORY_PASE"] = "otro"
        self.assertTrue(self.I.stop_activo())

    def test_caduca_y_revoca(self):
        tok, _ = self.I.crear_pase(-1, "x")
        os.environ["FACTORY_PASE"] = tok
        self.assertTrue(self.I.stop_activo())
        tok, _ = self.I.crear_pase(1, "x")
        os.environ["FACTORY_PASE"] = tok
        self.I.revocar_pase()
        self.assertTrue(self.I.stop_activo())

    def test_stop_de_proyecto_manda(self):
        tok, _ = self.I.crear_pase(1, "x")
        os.environ["FACTORY_PASE"] = tok
        p = os.path.join(self.d, "proy"); os.makedirs(p); open(os.path.join(p, "STOP"), "w").close()
        self.assertTrue(self.I.stop_activo(p))
        self.assertFalse(self.I.stop_activo(self.d))

    def test_tope_8h(self):
        _, d = self.I.crear_pase(100, "x")
        import time
        self.assertLessEqual(d["caduca"] - time.time(), 8 * 3600 + 5)


if __name__ == "__main__":
    unittest.main()
