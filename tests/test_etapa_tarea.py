#!/usr/bin/env python3
"""test_etapa_tarea · Pruebas deterministas de concurrencia y flujo E2E del recorrido de etapas."""
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NUCLEO = os.path.join(RAIZ, "nucleo")
sys.path.insert(0, NUCLEO)

import orquestar  # noqa: E402
import proyecto  # noqa: E402
import tablero  # noqa: E402
import tarea  # noqa: E402
import vivo  # noqa: E402

FAKE_RUNNER = r'''#!/bin/bash
rol=$1; sal=$2
ok='{"status":"aprobado","hallazgos":[],"evidencia":[{"prueba":"p","resultado":"r"}],"sin_comprobar":[],"fuera_de_alcance":[],"incidencias":[]}'
if [ "$rol" = "builder" ]; then
    echo "1" > obra-1.txt
    git add obra-1.txt
    git commit -qm "obra inicial"
    echo '{"status":"hecho","evidencia":[]}' > "$sal"
    exit 0
fi
echo "$ok" > "$sal"
exit 0
'''


class TestEtapaTarea(unittest.TestCase):
    def test_orquestar_estructura_y_ast(self):
        orq_path = os.path.join(NUCLEO, "orquestar.py")
        with open(orq_path, encoding="utf-8") as f:
            src = f.read()
        self.assertEqual(src.count("tarea_id ="), 1)
        self.assertIn("rastro_lock", src)
        self.assertIn('("empieza", "approver"): "Approver"', src)

    def test_concurrencia_marcar_etapa(self):
        with tempfile.TemporaryDirectory() as td:
            st = os.path.join(td, "state")
            os.makedirs(st, exist_ok=True)
            cfg = {"slug": "test-p", "state_dir": st}
            tid = "t-conc1234"
            with open(os.path.join(st, "tareas.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"id": tid, "titulo": "Tarea prueba concurrencia", "estado": "abierta", "proyecto": "test-p", "t": 100}) + "\n")

            etapas = ["Coherencia", "Builder", "Verificador", "Código", "Approver", "Tu OK"]

            def worker(e):
                tarea.marcar_etapa(cfg, tid, e)
                return e

            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
                resultados = list(ex.map(worker, etapas))
            self.assertEqual(len(resultados), 6)

            tareas = tarea.leer(st)
            self.assertEqual(len(tareas), 1)
            self.assertIn(tareas[0]["etapa"], etapas)

    def test_tablero_exposicion_tareas_y_orden_iso(self):
        with tempfile.TemporaryDirectory() as td:
            st = os.path.join(td, "state")
            os.makedirs(st, exist_ok=True)
            cfg = {
                "slug": "test-tablero",
                "state_dir": st,
                "specs_dir": os.path.join(td, "specs"),
                "repo_dir": td,
                "topes_usd": {"dia_proyecto": 10.0, "dia_total": 20.0},
            }
            os.makedirs(cfg["specs_dir"], exist_ok=True)

            correo_sintetico = "persona" + "@" + "empresa.com"
            items = [
                {"id": "t-antigua", "titulo": "Vieja " + correo_sintetico, "estado": "abierta", "t": "2026-11-15T01:00:00Z"},
                {"id": "t-reciente", "titulo": "Nueva", "estado": "abierta", "etapa": "Builder", "t": "2026-11-15T03:00:00Z"},
                {"id": "t-cerrada", "titulo": "Cerrada", "estado": "cerrada", "t": 1700000000},
            ]
            with open(os.path.join(st, "tareas.jsonl"), "w", encoding="utf-8") as f:
                for it in items:
                    f.write(json.dumps(it) + "\n")

            tareas_leidas = tablero._leer_tareas(cfg)
            self.assertEqual(len(tareas_leidas), 3)
            # Ordenadas de mas reciente a mas antigua
            self.assertEqual(tareas_leidas[0]["id"], "t-reciente")
            self.assertEqual(tareas_leidas[1]["id"], "t-antigua")
            self.assertIn("<correo>", tareas_leidas[1]["titulo"])
            self.assertEqual(tareas_leidas[1]["etapa"], "Entradas")
            self.assertEqual(tareas_leidas[2]["etapa"], "Producción")

            cols, inb, g, tope, parado, exposed = tablero._tablero_de_cfg(cfg)
            self.assertEqual(len(exposed), 3)
            for col_name, cards in cols.items():
                for card in cards:
                    self.assertIn("etapa", card)

            old_env = os.environ.get("FACTORY_STATE")
            os.environ["FACTORY_STATE"] = st
            try:
                res_tablero = tablero.tablero(cfg)
                self.assertIn("tareas", res_tablero)
                self.assertEqual(len(res_tablero["tareas"]), 3)
            finally:
                if old_env is not None:
                    os.environ["FACTORY_STATE"] = old_env
                else:
                    os.environ.pop("FACTORY_STATE", None)

    def test_flujo_e2e_recorrido_etapas(self):
        with tempfile.TemporaryDirectory() as td:
            repo = os.path.join(td, "repo")
            os.makedirs(repo, exist_ok=True)
            for c in (["init", "-q", "-b", "main"], ["config", "user.email", "test@test.local"],
                      ["config", "user.name", "Tester"], ["commit", "-q", "--allow-empty", "-m", "base"]):
                subprocess.run(["git", "-C", repo, *c], check=True)

            st = os.path.join(td, "state")
            os.makedirs(st, exist_ok=True)

            fk = os.path.join(td, "fake.sh")
            with open(fk, "w", encoding="utf-8") as f:
                f.write(FAKE_RUNNER)
            os.chmod(fk, 0o755)

            vf = os.path.join(td, "veto.json")
            with open(vf, "w", encoding="utf-8") as f:
                json.dump({"active": False}, f)

            tid = "t-e2e12345"
            with open(os.path.join(st, "tareas.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"id": tid, "titulo": "Tarea E2E", "estado": "abierta", "proyecto": "lyai-factory", "t": 200, "etapa": "Entradas"}) + "\n")

            spec_path = os.path.join(td, "spec.md")
            spec_content = f"""---
id: {tid}
origen: tarea
carril: FTD
riesgo: codigo
humano: si
humano_motivo: prueba de la fabrica, Ignacio decide todo
estado: borrador
creado: 2026-11-15
---
# Funcion clamp de prueba

## Qué
Añadir `tests/e2e_clamp.py` con una funcion `clamp(x, lo, hi)` y sus asserts.

## Alcance
- Entra: ese fichero.
- Fuera de alcance: cualquier otro fichero.

## Criterios de aceptación
- CUANDO x queda fuera del rango EL SISTEMA DEBE devolver el limite. Comprobación: `python3 tests/e2e_clamp.py && test -f tests/e2e_clamp.py`

## Ficheros
- `tests/e2e_clamp.py`

## Brain citado
- `docs/constitucion.md`

## Sin comprobar
- nada

## Checklist
- [ ] Escribir la funcion y sus asserts · prueba: `test -f tests/e2e_clamp.py`

## Evidencia
pendiente

## Siguiente paso
Ejecutar el Builder.
"""
            with open(spec_path, "w", encoding="utf-8") as f:
                f.write(spec_content)

            env = {
                **os.environ,
                "FACTORY_FAKE": fk,
                "FACTORY_STATE": st,
                "FACTORY_REPO": repo,
                "AURELIUS_VETO_FILE": vf,
                "FACTORY_TOPE_DIA": "100",
            }
            cmd = [sys.executable, os.path.join(NUCLEO, "orquestar.py"), spec_path, "--aprobada-por", "Ignacio"]
            r = subprocess.run(cmd, env=env, capture_output=True, text=True)
            self.assertIn("ESPERANDO_A_IGNACIO", r.stdout + r.stderr)

            # Comprobar rastro de ejecucion y transicion de etapas
            tareas = tarea.leer(st)
            self.assertEqual(len(tareas), 1)
            self.assertIn(tareas[0]["etapa"], ["Approver", "Tu OK"])

            # Comprobar foto de vivo
            runs = [d for d in os.listdir(os.path.join(st, "runs")) if os.path.isdir(os.path.join(st, "runs", d))]
            self.assertTrue(len(runs) > 0)
            run_dir = os.path.join(st, "runs", runs[0])
            foto = vivo.foto(run_dir)
            self.assertTrue(len(foto.get("pasos", [])) > 0)

            # Validar transicion final a Producción
            tarea.marcar_etapa({"state_dir": st, "slug": "lyai-factory"}, tid, "Producción")
            cfg = {"slug": "lyai-factory", "state_dir": st, "specs_dir": td, "repo_dir": repo, "topes_usd": {"dia_proyecto": 10.0, "dia_total": 20.0}}
            res_tablero = tablero.tablero(cfg)
            self.assertEqual(res_tablero["tareas"][0]["etapa"], "Producción")


if __name__ == "__main__":
    unittest.main()
