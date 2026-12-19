#!/usr/bin/env python3
"""bucle: lote disjunto por proyecto/## Ficheros y cierre serializado con Lock (deterministas, sin red ni modelos)."""
import os, sys, tempfile, threading, time, unittest
from unittest import mock
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "nucleo"))
import bucle  # noqa: E402

SPEC = "# t\n\n## Alcance\nx\n\n## Ficheros\n{}\n\n## Brain citado\n- `nucleo/z.py`\n"


class TestBucle(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.d = self.td.name

    def tearDown(self):
        self.td.cleanup()

    def spec(self, nombre, ficheros):
        p = os.path.join(self.d, nombre + ".md")
        with open(p, "w") as f:
            f.write(SPEC.format("\n".join(f"- `{x}`" for x in ficheros)))
        return p

    def test_ficheros_de_spec(self):
        p = self.spec("a", ["nucleo/a.py", "tests/t.py"])
        self.assertEqual(bucle.ficheros_de_spec(p), {"nucleo/a.py", "tests/t.py"})
        self.assertEqual(bucle.ficheros_de_spec(os.path.join(self.d, "no.md")), set())

    def test_mismo_fichero_solo_uno(self):
        a = {"fp": "a", "proyecto": "p", "spec": self.spec("a", ["x.py"])}
        b = {"fp": "b", "proyecto": "p", "spec": self.spec("b", ["x.py", "y.py"])}
        self.assertEqual([t["fp"] for t in bucle.seleccionar_lote_disjunto([a, b], 2)], ["a"])

    def test_disjuntos_entran(self):
        a = {"fp": "a", "proyecto": "p", "spec": self.spec("a", ["x.py"])}
        b = {"fp": "b", "proyecto": "p", "spec": self.spec("b", ["y.py"])}
        c = {"fp": "c", "proyecto": "q", "spec": self.spec("c", ["x.py"])}
        self.assertEqual([t["fp"] for t in bucle.seleccionar_lote_disjunto([a, b, c], 3)], ["a", "b", "c"])
        self.assertEqual([t["fp"] for t in bucle.seleccionar_lote_disjunto([a, b, c], 1)], ["a"])

    def test_sin_ficheros_mismo_proyecto_no_paralelo(self):
        a = {"fp": "a", "proyecto": "p", "spec": self.spec("a", [])}
        b = {"fp": "b", "proyecto": "p", "spec": self.spec("b", ["y.py"])}
        self.assertEqual([t["fp"] for t in bucle.seleccionar_lote_disjunto([a, b], 2)], ["a"])

    def test_cerrar_serializado(self):
        activos, maximo = [0], [0]
        cand = threading.Lock()

        def fake_run(cmd, **k):
            if any(str(c).endswith("cerrar.py") for c in cmd):
                with cand:
                    activos[0] += 1
                    maximo[0] = max(maximo[0], activos[0])
                time.sleep(0.05)
                with cand:
                    activos[0] -= 1
            return mock.Mock(returncode=0, stdout="", stderr="")

        def fake_tab(slug):
            return {"cols": [("Tu OK", [{"fp": f, "run": "r" + f} for f in "abcd"])]}

        lock = threading.Lock()
        cfg = {"repo_dir": self.d, "rama_principal": "main"}
        with mock.patch.object(bucle.subprocess, "run", fake_run), mock.patch.object(bucle.T, "tablero", fake_tab):
            ths = [threading.Thread(target=bucle.procesar_tarea, args=({"fp": f, "t": f}, "p", cfg, lock)) for f in "abcd"]
            for t in ths:
                t.start()
            for t in ths:
                t.join()
        self.assertEqual(maximo[0], 1)


if __name__ == "__main__":
    unittest.main()
