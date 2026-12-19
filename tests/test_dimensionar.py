"""Tests del orquestador de dimensionado y de los cambios de revisores (t-6dff1b4370)."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "nucleo"))
import dimensionar as D  # noqa: E402
import orquestar as O  # noqa: E402


def spec(carril="FTD", riesgo="visual", nf=1, nc=2):
    f = "\n".join(f"- frontend/app/f{i}.tsx" for i in range(nf))
    c = "\n".join(f"- criterio {i}" for i in range(nc))
    return f"# t\ncarril: {carril}\nriesgo: {riesgo}\n\n## Ficheros\n{f}\n\n## Criterios de aceptación\n{c}\n"


DIFF_BACK = "diff --git a/backend/services/x.py b/backend/services/x.py\n+1\n"


class TestPerfil(unittest.TestCase):
    def test_ligero(self):
        p = D.perfil(spec())
        self.assertEqual(p["perfil"], "ligero")
        self.assertFalse(p["premisas"])
        self.assertEqual(p["otra_familia"], [])
        self.assertEqual(p["esfuerzo"]["builder"], "medium")  # Hydrogen medio por defecto (2026-12-10)

    def test_estandar_por_tamano(self):
        self.assertEqual(D.perfil(spec(nf=3))["perfil"], "estandar")
        self.assertEqual(D.perfil(spec(nc=5))["perfil"], "estandar")

    def test_sensible_sdd_y_riesgo(self):
        self.assertEqual(D.perfil(spec(carril="SDD"))["perfil"], "sensible")
        p = D.perfil(spec(riesgo="datos"))
        self.assertEqual(p["perfil"], "sensible")
        self.assertTrue(p["premisas"])
        self.assertIn("codigo", p["otra_familia"])
        self.assertIn("seguridad", p["otra_familia"])
        self.assertEqual(D.perfil(spec(nf=3))["otra_familia"], ["codigo"])

    def test_diff_sensible_sube_perfil(self):
        self.assertEqual(D.perfil(spec(), DIFF_BACK)["perfil"], "sensible")

    def test_blindado(self):
        p = D.perfil(spec(), modo="blindado")
        self.assertEqual(p["perfil"], "blindado")
        self.assertEqual(p["esfuerzo"]["revisor"], "high")

    def test_spec_sin_secciones_no_es_ligero(self):
        self.assertEqual(D.perfil("# t\ncarril: FTD\nriesgo: visual\n")["perfil"], "estandar")


class TestOrquestar(unittest.TestCase):
    def tearDown(self):
        O.PERFIL.clear()

    def test_esfuerzo_en_modelo(self):
        O.PERFIL.update(D.perfil(spec(riesgo="datos")))
        self.assertEqual(O._con_esfuerzo("gemini-3.8-flash-low", "codigo"), "gemini-3.8-flash-medium")
        self.assertEqual(O._con_esfuerzo("otro-modelo", "codigo"), "otro-modelo")

    def test_sin_perfil_no_toca(self):
        self.assertEqual(O._con_esfuerzo("gemini-3.8-flash-medium", "codigo"), "gemini-3.8-flash-medium")

    def test_reglas_proyecto(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "AGENTS.md"), "w") as f:
            f.write("# x\n## Setup\nnpm i\n## Prohibiciones duras\n- no push\n## Seguridad\n- sin secretos\n")
        r = O.reglas_proyecto(d)
        self.assertIn("no push", r)
        self.assertIn("sin secretos", r)
        self.assertNotIn("npm i", r)
        self.assertEqual(O.reglas_proyecto(tempfile.mkdtemp()), "")

    def test_seguridad_registrado_y_confidencial(self):
        self.assertEqual(O.NOMBRES["seguridad"], "factory-rev-seguridad")
        d = tempfile.mkdtemp()
        p1, p2 = os.path.join(d, "a.diff"), os.path.join(d, "b.diff")
        open(p1, "w").write("diff --git a/backend/.e" "nv b/backend/.e" "nv\n+X=1\n")
        open(p2, "w").write("diff --git a/backend/server.py b/backend/server.py\n+x\n")
        self.assertTrue(O._diff_confidencial(p1))
        self.assertFalse(O._diff_confidencial(p2))

    def test_premisas_registrado(self):
        self.assertEqual(O.NOMBRES["premisas"], "factory-premisas")
        self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(__file__), "..", "docs/agents/factory-premisas.md")))


if __name__ == "__main__":
    unittest.main()
