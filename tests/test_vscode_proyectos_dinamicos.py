#!/usr/bin/env python3
"""test_vscode_proyectos_dinamicos · El selector proySelect lista todos los proyectos activos (t-2c5fd0c7ca).

Determinista, sin red ni modelos: lee panelProvider.ts como texto y llama a tablero.tablero() en proceso.
"""
import os
import re
import sys
import unittest

F = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(F)
N = os.path.join(ROOT, "nucleo")
TS = os.path.join(ROOT, "vscode", "src", "panelProvider.ts")
sys.path.insert(0, N)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import _workspace; _workspace.preparar()  # noqa: E402,E702
import tablero  # noqa: E402


def _bloque_selector():
    with open(TS, encoding="utf8") as f:
        s = f.read()
    i = s.index("// Proyectos selector sync")
    j = s.index("// Normalizar cols a mapa", i)
    return s, s[i:j]


class TestSelectorProyectos(unittest.TestCase):
    def test_no_compara_por_longitud(self):
        s, _ = _bloque_selector()
        self.assertNotIn("sel.options.length !== data.proyectos.length", s)

    def test_compara_valores_de_opciones(self):
        _, b = _bloque_selector()
        self.assertIn("Array.from(sel.options).map(o => o.value)", b)

    def test_sin_truncamiento_fijo(self):
        _, b = _bloque_selector()
        self.assertNotIn(".slice(", b)
        self.assertIsNone(re.search(r"\b(i|idx|n)\s*<\s*\d+", b))

    def test_fija_siempre_el_valor_seleccionado(self):
        _, b = _bloque_selector()
        self.assertIn("sel.value = data.proyecto || 'global'", b)

    def test_agrupa_por_actividad_con_optgroup(self):
        _, b = _bloque_selector()
        self.assertIn("proyectos_actividad", b)
        self.assertIn("optgroup", b)
        self.assertIn("En curso / activos", b)
        self.assertIn("Otros proyectos", b)


class TestTableroProyectos(unittest.TestCase):
    def _comprobar(self, d):
        self.assertIn("proyectos", d)
        self.assertGreater(len(d["proyectos"]), 6)
        self.assertIn("demo-web", d["proyectos"])
        self.assertIn("demo-api", d["proyectos"])

    def test_global(self):
        self._comprobar(tablero.tablero())

    def test_filtrado(self):
        self._comprobar(tablero.tablero("demo-web"))


if __name__ == "__main__":
    unittest.main()
