#!/usr/bin/env python3
"""Un README que acompana un cambio visual no escala (run 20261105-195910, botones grafiti); un .md de reglas si."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nucleo"))
import router as R  # noqa: E402

def d(*fs):
    return "".join(f"diff --git a/{f} b/{f}\n+x\n" for f in fs)

class T(unittest.TestCase):
    def test_readme_con_visual_no_escala(self):
        c = R.clasificar(d("frontend/assets/icons/grafiti/README.md", "frontend/src/components/SpatialNav.tsx",
                           "frontend/assets/icons/grafiti/a.png"), "visual", "lyai-ski")
        self.assertFalse(c["incoherente"], c)
    def test_md_de_reglas_escala(self):
        c = R.clasificar(d("CLAUDE.md", "frontend/src/components/SpatialNav.tsx"), "visual", "lyai-ski")
        self.assertTrue(c["incoherente"], c)
    def test_backend_sigue_escalando(self):
        c = R.clasificar(d("backend/services/x.py", "frontend/src/components/SpatialNav.tsx"), "visual", "lyai-ski")
        self.assertTrue(c["incoherente"], c)

class T2(unittest.TestCase):
    def test_icono_con_alerta_en_el_nombre_no_es_alertas_oficiales(self):
        c = R.clasificar(d("frontend/assets/icons/grafiti/app/boton-alertas.png", "frontend/src/components/SpatialNav.tsx"), "visual", "lyai-ski")
        self.assertFalse(c["incoherente"], c)
    def test_codigo_de_alertas_sigue_siendo_sensible(self):
        c = R.clasificar(d("frontend/src/components/AlertSheet.tsx"), "visual", "lyai-ski")
        self.assertTrue(c["incoherente"], c)


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=1).result
    sys.exit(0 if r.wasSuccessful() else 1)
