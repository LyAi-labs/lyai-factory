#!/usr/bin/env python3
"""test_canvas_3d_layouts · Verifica la presencia y coherencia de los 4 layouts espaciales y transformaciones 3D."""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PANEL_PROVIDER = os.path.join(ROOT, "vscode", "src", "panelProvider.ts")


class TestCanvas3DLayouts(unittest.TestCase):
    def setUp(self):
        self.assertTrue(os.path.isfile(PANEL_PROVIDER), "panelProvider.ts debe existir")
        with open(PANEL_PROVIDER, "r", encoding="utf8") as f:
            self.content = f.read()

    def test_cuatro_layouts_definidos(self):
        # 1. Pipeline
        self.assertIn("layout-pipeline", self.content, "Debe existir clase CSS layout-pipeline")
        self.assertIn("Layout: Pipeline", self.content, "Debe existir opción Pipeline en selector")

        # 2. Jerárquico
        self.assertIn("layout-jerarquico", self.content, "Debe existir clase CSS layout-jerarquico")
        self.assertIn("Layout: Jerárquico", self.content, "Debe existir opción Jerárquico en selector")

        # 3. Swimlanes
        self.assertIn("layout-swimlanes", self.content, "Debe existir clase CSS layout-swimlanes")
        self.assertIn("Layout: Swimlanes", self.content, "Debe existir opción Swimlanes en selector")

        # 4. Plano
        self.assertIn("layout-plano", self.content, "Debe existir clase CSS layout-plano")
        self.assertIn("Layout: Plano", self.content, "Debe existir opción Plano en selector")

    def test_transformaciones_3d_y_sombras(self):
        self.assertIn("translateZ", self.content, "Debe implementar elevación Z con translateZ")
        self.assertIn("preserve-3d", self.content, "Debe habilitar transform-style: preserve-3d")
        self.assertIn("perspective:", self.content, "Debe definir perspectiva óptica 3D")
        self.assertIn("cambiarLayout", self.content, "Debe existir función JS cambiarLayout()")
        self.assertIn("toggleColapso", self.content, "Debe existir función JS toggleColapso() para clústeres")


if __name__ == "__main__":
    unittest.main()
