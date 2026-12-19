#!/usr/bin/env python3
"""test_extension_tablero_ficha · Verifica el tablero estilo zazencodes y la ficha lateral."""
import json
import os
import re
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VSCODE_SRC = os.path.join(ROOT, "vscode", "src")
TABLERO_DIR = os.path.join(VSCODE_SRC, "tablero")


class TestExtensionTableroFicha(unittest.TestCase):
    def test_archivos_modulos_existen(self):
        archivos = ["estilos.ts", "modelo.ts", "tarjeta.ts", "ficha.ts"]
        for a in archivos:
            p = os.path.join(TABLERO_DIR, a)
            self.assertTrue(os.path.isfile(p), f"Debe existir {a}")
            self.assertGreater(os.path.getsize(p), 0, f"{a} no debe estar vacio")

    def test_aislamiento_modulos(self):
        for a in ["modelo.ts", "tarjeta.ts", "ficha.ts"]:
            p = os.path.join(TABLERO_DIR, a)
            if not os.path.isfile(p):
                continue
            with open(p, "r", encoding="utf8") as f:
                content = f.read()
            self.assertFalse(
                re.search(r"from\s+['\"]vscode['\"]", content),
                f"{a} no debe importar vscode",
            )
            self.assertNotIn("child_process", content, f"{a} no debe usar child_process")

    def test_sin_scripts_modificacion(self):
        prohibidos = ["cerrar.py", "orquestar.py", "desplegar.py"]
        ficheros = [
            os.path.join(VSCODE_SRC, "panelProvider.ts"),
            os.path.join(VSCODE_SRC, "tableroBridge.ts"),
        ]
        if os.path.isdir(TABLERO_DIR):
            for f in os.listdir(TABLERO_DIR):
                ficheros.append(os.path.join(TABLERO_DIR, f))
        for f in ficheros:
            if os.path.isfile(f):
                with open(f, "r", encoding="utf8") as fp:
                    txt = fp.read()
                for p in prohibidos:
                    self.assertNotIn(p, txt, f"{f} no debe mencionar {p}")

    def test_paleta_zazencodes_estilos(self):
        p = os.path.join(TABLERO_DIR, "estilos.ts")
        self.assertTrue(os.path.isfile(p), "estilos.ts debe existir")
        with open(p, "r", encoding="utf8") as f:
            txt = f.read().lower()
        colores = [
            "#14151b", "#1a1c24", "#20222c", "#2b2e3b",
            "#e4e5ea", "#868ba0", "#8be9fd", "#50fa7b",
            "#ffb86c", "#ff5555", "#bd93f9",
        ]
        for c in colores:
            self.assertIn(c, txt, f"estilos.ts debe contener el color {c}")

    def test_panel_provider_limite_lineas(self):
        p = os.path.join(VSCODE_SRC, "panelProvider.ts")
        self.assertTrue(os.path.isfile(p), "panelProvider.ts debe existir")
        with open(p, "r", encoding="utf8") as f:
            lineas = len(f.readlines())
        self.assertLessEqual(lineas, 621, f"panelProvider.ts tiene {lineas} lineas (maximo 621)")

    def test_eventos_ficha_y_escape(self):
        encontrado_abrir = False
        encontrado_cerrar = False
        encontrado_escape = False
        for root, _, files in os.walk(VSCODE_SRC):
            for file in files:
                if file.endswith(".ts") or file.endswith(".html"):
                    with open(os.path.join(root, file), "r", encoding="utf8") as f:
                        c = f.read()
                    if "abrirFicha" in c:
                        encontrado_abrir = True
                    if "cerrarFicha" in c:
                        encontrado_cerrar = True
                    if "Escape" in c:
                        encontrado_escape = True
        self.assertTrue(encontrado_abrir, "Debe existir abrirFicha en vscode/src")
        self.assertTrue(encontrado_cerrar, "Debe existir cerrarFicha en vscode/src")
        self.assertTrue(encontrado_escape, "Debe existir Escape en vscode/src")

    def test_tablero_bridge_soporte_run(self):
        p = os.path.join(VSCODE_SRC, "tableroBridge.ts")
        self.assertTrue(os.path.isfile(p), "tableroBridge.ts debe existir")
        with open(p, "r", encoding="utf8") as f:
            c = f.read()
        self.assertIn("--run", c, "tableroBridge.ts debe soportar flag --run")

    def test_renderizado_tarjeta_y_ficha_en_node(self):
        script_prueba = """
        import { escaparHtml, obtenerResumenPaso } from './vscode/src/tablero/modelo.ts';
        import { renderizarTarjeta } from './vscode/src/tablero/tarjeta.ts';
        import { renderizarFicha } from './vscode/src/tablero/ficha.ts';

        // 1. Escapado HTML
        const malicioso = '<script>alert("xss")</script>&"';
        const escapado = escaparHtml(malicioso);
        if (escapado.includes('<script>') || !escapado.includes('&lt;script&gt;')) {
          console.error('Falla escaparHtml:', escapado);
          process.exit(1);
        }

        // 2. Tarjeta con ejecucion
        const tareaConEjecucion = {
          id: 't-1234567890',
          titulo: 'Tarea con ejecucion <test>',
          run: 'run-001',
          coste: 0.1234,
          tiempo: 125,
          chips: [
            { rol: 'verificador', estado: 'aprobado', color: '#50fa7b', texto: 'Verificador' },
            { rol: 'seguridad', estado: 'rechazado', color: '#ff5555', texto: 'Seguridad' },
            { rol: 'ux', estado: 'interrumpida', color: '#ffb86c', texto: 'UX' },
            { rol: 'codigo', estado: 'pendiente', color: '#868ba0', texto: 'Código' }
          ]
        };
        const htmlTarjetaCon = renderizarTarjeta(tareaConEjecucion);
        if (!htmlTarjetaCon.includes('0.12') && !htmlTarjetaCon.includes('0.1234')) {
          console.error('Tarjeta con ejecucion debe incluir coste:', htmlTarjetaCon);
          process.exit(1);
        }
        if (!htmlTarjetaCon.includes('Verificador') || !htmlTarjetaCon.includes('Seguridad')) {
          console.error('Tarjeta con ejecucion debe incluir chips de verificador y revisor:', htmlTarjetaCon);
          process.exit(1);
        }

        // 3. Tarjeta sin ejecucion
        const tareaSinEjecucion = {
          id: 't-sin-run',
          titulo: 'Tarea limpia sin run'
        };
        const htmlTarjetaSin = renderizarTarjeta(tareaSinEjecucion);
        if (htmlTarjetaSin.includes('chip') || htmlTarjetaSin.includes('USD') || htmlTarjetaSin.includes('$') || htmlTarjetaSin.includes('coste')) {
          console.error('Tarjeta sin ejecucion no debe tener chips ni coste inventados:', htmlTarjetaSin);
          process.exit(1);
        }

        // 4. Resumen antes de detalle
        const pasoPrueba = {
          id: 'builder-r1',
          rol: 'builder',
          estado: 'ok',
          status: 'hecho',
          evidencia: ['archivo creado con exito'],
          hallazgos: ['sin observaciones'],
          herramientas: [[1.2, 'run_command npm test']],
          diff: 'diff --git a/file b/file'
        };
        const resPaso = obtenerResumenPaso(pasoPrueba);
        if (!resPaso.resumen || !resPaso.detalle) {
          console.error('Paso debe tener resumen y detalle:', resPaso);
          process.exit(1);
        }

        // 5. Renderizado Ficha
        const htmlFicha = renderizarFicha({
          id: 't-1234567890',
          titulo: 'Tarea ficha <segura>',
          detalle: 'Peticion original de Ignacio <detallada>',
          etapa: 'Builder',
          ronda: 1,
          coste: 0.1234,
          tiempo: 125,
          pasos: [pasoPrueba]
        }, { tarea: 'run-001', diff: 'diff content' }, 'builder-r1');

        if (!htmlFicha.includes('Peticion original de Ignacio &lt;detallada&gt;')) {
          console.error('Ficha debe contener y escapar el texto original de la peticion:', htmlFicha);
          process.exit(1);
        }
        if (!htmlFicha.includes('diff --git')) {
          console.error('Ficha debe contener diff para el builder:', htmlFicha);
          process.exit(1);
        }
        const idxResumen = htmlFicha.indexOf('resumen');
        const idxDetalle = htmlFicha.indexOf('detalle');
        if (idxResumen === -1 || idxDetalle === -1 || idxResumen > idxDetalle) {
          console.error('Ficha debe mostrar el resumen antes del detalle');
          process.exit(1);
        }

        console.log('NODE_TABLERO_PASS');
        """
        res = subprocess.run(
            ["node", "--experimental-strip-types", "-e", script_prueba],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, f"Fallo ejecucion de pruebas de modelo en Node: {res.stderr}\n{res.stdout}")
        self.assertIn("NODE_TABLERO_PASS", res.stdout)


if __name__ == "__main__":
    unittest.main()
