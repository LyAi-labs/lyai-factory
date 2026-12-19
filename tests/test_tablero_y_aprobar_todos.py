#!/usr/bin/env python3
"""test_tablero_y_aprobar_todos · Ordenación por actividad en tablero.py y resolución multi-proyecto en aprobar.py."""
import os
import sys
import tempfile
import unittest
from unittest import mock

F = os.path.dirname(os.path.abspath(__file__))
N = os.path.join(os.path.dirname(F), "nucleo")
sys.path.insert(0, N)

import aprobar  # noqa: E402
import tablero  # noqa: E402


class TestTableroYAprobarTodos(unittest.TestCase):
    def test_ordenar_proyectos_por_actividad(self):
        actividad = {
            "zeta-inactivo": {"en_curso": 0, "activas": 0},
            "alfa-inactivo": {"en_curso": 0, "activas": 0},
            "beta-pendiente": {"en_curso": 0, "activas": 2},
            "gamma-pendiente": {"en_curso": 0, "activas": 4},
            "delta-corriendo": {"en_curso": 1, "activas": 1},
            "omega-corriendo": {"en_curso": 2, "activas": 3},
        }
        orden = tablero.ordenar_proyectos_por_actividad(actividad)
        self.assertEqual(
            orden,
            [
                "omega-corriendo",
                "delta-corriendo",
                "gamma-pendiente",
                "beta-pendiente",
                "alfa-inactivo",
                "zeta-inactivo",
            ],
        )

    def test_contar_actividad_sin_duplicar(self):
        cols = {c: [] for c in tablero.COLS}
        cols["Builder"] = [{"fp": "t-1", "en_curso": True}]
        cols["Spec"] = [{"fp": "t-2", "en_curso": False}]
        cols["Fusionado"] = [{"fp": "t-old", "en_curso": False}]
        tareas = [
            {"id": "t-1", "estado": "abierta"},
            {"id": "t-3", "estado": "abierta"},
            {"id": "t-old", "estado": "cerrada"},
        ]
        res = tablero._contar_actividad(cols, tareas)
        self.assertEqual(res, {"en_curso": 1, "activas": 3, "tareas": 2, "bandeja": 1})

    def test_tablero_proyecto_unico_conserva_orden_actividad(self):
        p_inactivo = {"slug": "aaa-inactivo", "state_dir": "/tmp/a", "specs_dir": "/tmp/sa", "topes_usd": {"dia_proyecto": 100.0, "dia_total": 100.0}}
        p_activo = {"slug": "zzz-activo", "state_dir": "/tmp/z", "specs_dir": "/tmp/sz", "topes_usd": {"dia_proyecto": 100.0, "dia_total": 100.0}}

        def fake_tablero_cfg(cfg):
            cols = {c: [] for c in tablero.COLS}
            if cfg["slug"] == "zzz-activo":
                cols["Builder"] = [{"fp": "t-live", "en_curso": True}]
                return cols, 0, 0.0, 100.0, False, [{"id": "t-live", "estado": "abierta"}]
            return cols, 0, 0.0, 100.0, False, []

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FACTORY_STATE", None)
            with mock.patch.object(tablero.proyecto, "cargar", return_value=p_inactivo), \
                 mock.patch.object(tablero.proyecto, "listar_proyectos", return_value=[p_inactivo, p_activo]), \
                 mock.patch.object(tablero, "_tablero_de_cfg", side_effect=fake_tablero_cfg), \
                 mock.patch.object(tablero, "_leer_veto", return_value={"activo": False, "id": ""}):
                res = tablero.tablero("aaa-inactivo")
        self.assertEqual(res["proyectos"], ["zzz-activo", "aaa-inactivo"])
        self.assertEqual(res["proyectos_actividad"]["zzz-activo"], {"en_curso": 1, "activas": 1, "tareas": 1, "bandeja": 0})
        self.assertEqual(res["proyectos_actividad"]["aaa-inactivo"], {"en_curso": 0, "activas": 0, "tareas": 0, "bandeja": 0})

    def test_aprobar_resuelve_proyecto_unico_y_falla_en_ambiguedad(self):
        with tempfile.TemporaryDirectory() as td:
            d_def = os.path.join(td, "def")
            d_p1 = os.path.join(td, "p1")
            d_p2 = os.path.join(td, "p2")
            for d in (d_def, d_p1, d_p2):
                os.makedirs(d, exist_ok=True)
            cfg_def = {"slug": "lyai-factory", "specs_dir": d_def, "state_dir": d_def}
            cfg_p1 = {"slug": "lyai-secretario", "specs_dir": d_p1, "state_dir": d_p1}
            cfg_p2 = {"slug": "lyai-tg-bridge", "specs_dir": d_p2, "state_dir": d_p2}

            specs_map = {
                d_def: {},
                d_p1: {"t-unica111": os.path.join(d_p1, "s1.md"), "t-ambig001": os.path.join(d_p1, "a1.md")},
                d_p2: {"t-ambig002": os.path.join(d_p2, "a2.md")},
            }

            with mock.patch.object(aprobar.P, "cargar", return_value=cfg_def), \
                 mock.patch.object(aprobar.P, "listar_proyectos", return_value=[cfg_def, cfg_p1, cfg_p2]), \
                 mock.patch.object(aprobar.A, "specs_existentes", side_effect=lambda sdir: specs_map.get(sdir, {})):
                # 1. Coincidencia única en proyecto no-default
                cfg, r = aprobar._resolver_spec_proyecto("t-unica111", None)
                self.assertEqual(cfg["slug"], "lyai-secretario")
                self.assertEqual(len(r), 1)
                self.assertEqual(r[0][0], "t-unica111")

                # 2. Prefijo ambiguo entre dos proyectos -> falla cerrado (len != 1)
                _, r_amb = aprobar._resolver_spec_proyecto("t-ambig", None)
                self.assertEqual(len(r_amb), 2)

                # 3. Spec inexistente -> vacío (len == 0)
                _, r_none = aprobar._resolver_spec_proyecto("t-inexistente", None)
                self.assertEqual(r_none, [])


if __name__ == "__main__":
    unittest.main()
