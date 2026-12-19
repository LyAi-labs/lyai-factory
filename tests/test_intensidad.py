"""Intensidad dinámica por tarea (Ignacio, 2026-12-10): deroga «4 revisores siempre»."""
import json, os, subprocess, sys, tempfile, unittest
N = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "nucleo")
sys.path.insert(0, N)
import dimensionar as D  # noqa: E402
import orquestar as O  # noqa: E402


def spec(carril="FTD", riesgo="visual", nf=1, nc=2):
    f = "\n".join(f"- frontend/app/f{i}.tsx" for i in range(nf))
    c = "\n".join(f"- criterio {i}" for i in range(nc))
    return f"# t\ncarril: {carril}\nriesgo: {riesgo}\n\n## Ficheros\n{f}\n\n## Criterios de aceptación\n{c}\n"


DIFF_VISUAL = "diff --git a/src/components/Boton.tsx b/src/components/Boton.tsx\n+1\n"
DIFF_LIB = "diff --git a/src/lib/calc.ts b/src/lib/calc.ts\n+1\n"
DIFF_BACK = "diff --git a/backend/services/x.py b/backend/services/x.py\n+1\n"


class TestForzado(unittest.TestCase):
    def test_alias(self):
        self.assertEqual(D.normalizar("ligera"), "ligero")
        self.assertEqual(D.normalizar("Blindada"), "blindado")
        self.assertIsNone(D.normalizar("turbo"))

    def test_ignacio_puede_subir_y_bajar_sin_riesgo(self):
        self.assertEqual(D.perfil(spec(nf=3), forzado="ligera")["perfil"], "ligero")
        self.assertEqual(D.perfil(spec(), forzado="sensible")["perfil"], "sensible")

    def test_riesgo_no_se_baja(self):
        self.assertEqual(D.perfil(spec(riesgo="datos"), forzado="ligera")["perfil"], "sensible")
        self.assertEqual(D.perfil(spec(carril="SDD"), forzado="ligera")["perfil"], "sensible")
        self.assertEqual(D.perfil(spec(), modo="blindado", forzado="ligera")["perfil"], "blindado")

    def test_diff_solo_sube(self):
        self.assertEqual(D.perfil(spec(), DIFF_BACK, forzado="ligera")["perfil"], "sensible")
        self.assertEqual(D.perfil(spec(), DIFF_VISUAL, forzado="estandar")["perfil"], "estandar")

    def test_subir(self):
        self.assertEqual(D.subir({"perfil": "ligero"}), "estandar")
        self.assertEqual(D.subir({"perfil": "blindado"}), "blindado")


class TestRevisoresPorIntensidad(unittest.TestCase):
    def test_ligera_codigo_y_ui_si_visual(self):
        self.assertEqual(D.revisores({"perfil": "ligero"}, DIFF_LIB, "codigo"), ["codigo"])
        self.assertEqual(D.revisores({"perfil": "ligero"}, DIFF_VISUAL, "visual"), ["codigo", "ui"])

    def test_sensible_y_blindada_los_4(self):
        for p in ("sensible", "blindado"):
            self.assertEqual(sorted(D.revisores({"perfil": p}, DIFF_VISUAL, "visual")), sorted(O.router.REVISORES))

    def test_estandar_delega_en_router(self):
        self.assertEqual(D.revisores({"perfil": "estandar"}, DIFF_VISUAL, "visual"),
                         O.router.revisores(DIFF_VISUAL, "visual"))

    def test_aprobaciones(self):
        self.assertEqual(D.aprobaciones({"perfil": "ligero"}), 1)
        self.assertEqual(D.aprobaciones({"perfil": "estandar"}), 2)


class TestUso(unittest.TestCase):
    def test_uso_claude_y_gemini(self):
        d = tempfile.mkdtemp()
        O._guardar_uso(os.path.join(d, "r1-builder.json"), {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 100}, "claude")
        O._guardar_uso(os.path.join(d, "r1-ui.json"), {"total_tokens": 40}, "gemini")
        O._guardar_uso(os.path.join(d, "r1-codigo.json"), {}, "gemini")  # sin dato: no se inventa
        self.assertFalse(os.path.exists(os.path.join(d, "r1-codigo.json.uso")))
        t = O.uso_total(d)
        self.assertEqual(t["tokens_total"], 155)
        self.assertEqual(t["tokens_out"], 5)


class TestLigeraCLI(unittest.TestCase):
    def run_l(self, *args):
        return subprocess.run([sys.executable, os.path.join(N, "ligera.py"), *args, "--dry-run"], capture_output=True, text=True)

    CRIT = "CUANDO se pinta EL SISTEMA DEBE decir Guardar. Comprobación: `grep -q Guardar src/components/Boton.tsx`"

    def test_spec_valida(self):
        r = self.run_l("Texto", "--detalle", "pon Guardar", "--fichero", "src/components/Boton.tsx", "--criterio", self.CRIT)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("intensidad ligera", r.stdout)

    def test_rechaza_backend_y_tamano(self):
        r = self.run_l("x", "--detalle", "y", "--fichero", "backend/a.py", "--criterio", self.CRIT)
        self.assertIn("NO_LIGERA", r.stderr)
        r = self.run_l("x", "--detalle", "y", "--fichero", "a", "--fichero", "b", "--fichero", "c", "--criterio", self.CRIT)
        self.assertIn("NO_LIGERA", r.stderr)

    def test_criterio_sin_prueba_invalida(self):
        r = self.run_l("x", "--detalle", "y", "--fichero", "src/components/Boton.tsx", "--criterio", "CUANDO a EL SISTEMA DEBE b")
        self.assertIn("SPEC_INVALIDA", r.stderr)


if __name__ == "__main__":
    unittest.main()
