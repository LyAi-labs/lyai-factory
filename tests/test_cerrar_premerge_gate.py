#!/usr/bin/env python3
"""Pruebas unitarias de nucleo/cerrar.py: puerta pre-fusion en tmp_wt, cierre de t-* en tareas.jsonl y hook openspec."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "nucleo"))
import cerrar  # noqa: E402
import tarea  # noqa: E402


def _sh(*a, **k):
    env = {k2: v2 for k2, v2 in os.environ.items() if not k2.startswith("GIT_")}
    return subprocess.run(a, text=True, capture_output=True, check=True, env=env, **k)


def _crear_repo_y_ficha(d, comando_prueba="python3 check.py"):
    repo = os.path.join(d, "repo")
    state = os.path.join(d, "state")
    specs = os.path.join(d, "wiki", "demo", "factory", "specs")
    os.makedirs(repo)
    os.makedirs(os.path.join(state, "runs"))
    os.makedirs(specs)

    _sh("git", "init", "-b", "main", repo)
    _sh("git", "-C", repo, "config", "user.email", "test@lyai.local")
    _sh("git", "-C", repo, "config", "user.name", "Test Factory")
    _sh("git", "-C", repo, "config", "core.hooksPath", "/dev/null")

    with open(os.path.join(repo, "a.py"), "w", encoding="utf8") as f:
        f.write("A = 1\n")
    with open(os.path.join(repo, "b.py"), "w", encoding="utf8") as f:
        f.write("B = 2\n")
    with open(os.path.join(repo, "check.py"), "w", encoding="utf8") as f:
        f.write("import a, b\nassert a.A + b.B == 3\n")
    _sh("git", "-C", repo, "add", ".")
    _sh("git", "-C", repo, "commit", "-m", "base")

    ficha = os.path.join(d, "proyecto.json")
    with open(ficha, "w", encoding="utf8") as f:
        json.dump({
            "slug": "demo",
            "nombre": "Demo",
            "repo_dir": repo,
            "rama_principal": "main",
            "state_dir": state,
            "specs_dir": specs,
            "pruebas": {"comandos": [comando_prueba]} if comando_prueba else {},
        }, f)
    return repo, state, specs, ficha


def _registrar_run(state, specs, run_id, rama, base_sha, spec_id, spec_cuerpo="# Demo\n"):
    spec_txt = f"---\nid: {spec_id}\nestado: aprobada\n---\n{spec_cuerpo}"
    spec_sha = hashlib.sha256(spec_txt.encode("utf8")).hexdigest()[:12]
    with open(os.path.join(specs, f"{run_id}.md"), "w", encoding="utf8") as f:
        f.write(spec_txt)
    rdir = os.path.join(state, "runs", run_id)
    os.makedirs(rdir, exist_ok=True)
    with open(os.path.join(rdir, "rastro.jsonl"), "w", encoding="utf8") as f:
        f.write(json.dumps({"t": 1.0, "paso": "inicio", "spec": spec_sha, "titulo": "Spec", "base": base_sha, "rama": rama}) + "\n")
        f.write(json.dumps({"t": 2.0, "paso": "fin", "estado": "ESPERANDO_A_IGNACIO", "rama": rama, "rama_limpia": rama}) + "\n")
    return os.path.join(specs, f"{run_id}.md")


class CerrarPreMergeGateTest(unittest.TestCase):
    def test_pre_merge_rechaza_skew_sin_avanzar_main(self):
        with tempfile.TemporaryDirectory() as d:
            repo, state, specs, ficha = _crear_repo_y_ficha(d)
            base = _sh("git", "-C", repo, "rev-parse", "main").stdout.strip()

            # Rama de tarea cambia b.py sin conflicto con a.py (pasaba contra base si a.py fuese 1)
            rama = "listo/20261113-000001-aaaa1111bbbb"
            _sh("git", "-C", repo, "checkout", "-b", rama)
            with open(os.path.join(repo, "b.py"), "w", encoding="utf8") as f:
                f.write("B = 2\n")
            _sh("git", "-C", repo, "checkout", "-b", "otra", "main")
            with open(os.path.join(repo, "a.py"), "w", encoding="utf8") as f:
                f.write("A = 99\n")
            _sh("git", "-C", repo, "add", "a.py")
            _sh("git", "-C", repo, "commit", "-m", "main avanza rompiendo invariante con B=2")
            main_tras_avance = _sh("git", "-C", repo, "rev-parse", "HEAD").stdout.strip()
            _sh("git", "-C", repo, "branch", "-f", "main", main_tras_avance)
            _sh("git", "-C", repo, "checkout", "main")

            _sh("git", "-C", repo, "checkout", rama)
            with open(os.path.join(repo, "b.py"), "w", encoding="utf8") as f:
                f.write("B = 2  # ok solo contra base\n")
            _sh("git", "-C", repo, "add", "b.py")
            _sh("git", "-C", repo, "commit", "-m", "feat: toca b.py")
            _sh("git", "-C", repo, "checkout", "main")

            _registrar_run(state, specs, "20261113-000001-aaaa1111bbbb", rama, base, "t-skew0001")
            veto = os.path.join(d, "veto.json")
            with open(veto, "w", encoding="utf8") as f:
                json.dump({"active": False}, f)

            with mock.patch.dict(os.environ, {"AURELIUS_VETO_FILE": veto}):
                with self.assertRaises(RuntimeError) as ctx:
                    cerrar.cerrar("20261113-000001-aaaa1111bbbb", ficha)
            self.assertIn("puerta pre-fusion fallo", str(ctx.exception))
            self.assertEqual(_sh("git", "-C", repo, "rev-parse", "main").stdout.strip(), main_tras_avance)
            self.assertEqual(os.listdir(os.path.join(state, "worktrees")), [])

    def test_pre_merge_exitoso_y_cierra_tarea_abierta(self):
        with tempfile.TemporaryDirectory() as d:
            repo, state, specs, ficha = _crear_repo_y_ficha(d)
            base = _sh("git", "-C", repo, "rev-parse", "main").stdout.strip()
            rama = "listo/20261113-000002-cccc2222dddd"
            _sh("git", "-C", repo, "checkout", "-b", rama)
            with open(os.path.join(repo, "extra.py"), "w", encoding="utf8") as f:
                f.write("OK = True\n")
            _sh("git", "-C", repo, "add", "extra.py")
            _sh("git", "-C", repo, "commit", "-m", "feat: suma extra.py")
            _sh("git", "-C", repo, "checkout", "main")  # prueba tambien rama checked out == main

            tid = "t-1122334455"
            tarea.escribir(state, [
                {
                    "id": tid, "t": "2026-11-13T10:00:00Z", "titulo": "Demo tarea",
                    "detalle": "Detalle", "proyecto": "demo", "autor": "Ignacio",
                    "agente": "antigravity", "modo": "auto", "estado": "abierta",
                },
                {
                    "id": tid, "t": "2026-11-13T10:00:01Z", "titulo": "Otro proyecto",
                    "detalle": "No debe cerrarse", "proyecto": "ajeno", "autor": "Ignacio",
                    "agente": "antigravity", "modo": "auto", "estado": "abierta",
                },
            ])
            _registrar_run(state, specs, "20261113-000002-cccc2222dddd", rama, base, tid)
            veto = os.path.join(d, "veto.json")
            with open(veto, "w", encoding="utf8") as f:
                json.dump({"active": False}, f)

            with mock.patch.dict(os.environ, {"AURELIUS_VETO_FILE": veto}):
                res = cerrar.cerrar("20261113-000002-cccc2222dddd", ficha)

            self.assertEqual(res["estado"], "FUSIONADA")
            self.assertTrue(os.path.isfile(os.path.join(repo, "extra.py")))
            self.assertEqual(res.get("tareas_cerradas"), [tid])
            tareas_tras = tarea.leer(state)
            self.assertEqual(tareas_tras[0]["estado"], "cerrada")
            self.assertEqual(tareas_tras[1]["estado"], "abierta")
            self.assertIn("fusionada en", tareas_tras[0]["motivo"])
            with open(os.path.join(state, "inbox.json"), encoding="utf8") as f:
                inbox = json.load(f)
            self.assertFalse(
                any(x.get("fingerprint") == tid and x.get("proyecto") == "demo" for x in inbox["body"]["items"])
            )

    def test_openspec_hook_solo_con_deltas(self):
        with tempfile.TemporaryDirectory() as d:
            repo, state, specs, ficha = _crear_repo_y_ficha(d, comando_prueba="")
            base = _sh("git", "-C", repo, "rev-parse", "main").stdout.strip()
            veto = os.path.join(d, "veto.json")
            with open(veto, "w", encoding="utf8") as f:
                json.dump({"active": False}, f)

            llamadas = []

            def _fake_consolidar(spec_path, slug, wiki_pages=None, tarea_id=None, **_kw):
                llamadas.append((spec_path, slug, wiki_pages, tarea_id))
                return {"aplicado": True, "added": 1}

            fake_mod = SimpleNamespace(consolidar_y_archivar=_fake_consolidar)

            # 1) Sin deltas -> no invoca consolidar_y_archivar
            rama1 = "listo/20261113-000003-eeee3333ffff"
            _sh("git", "-C", repo, "checkout", "-b", rama1, base)
            with open(os.path.join(repo, "f1.txt"), "w", encoding="utf8") as f:
                f.write("1\n")
            _sh("git", "-C", repo, "add", "f1.txt")
            _sh("git", "-C", repo, "commit", "-m", "sin delta")
            _sh("git", "-C", repo, "checkout", "main")
            _registrar_run(state, specs, "20261113-000003-eeee3333ffff", rama1, base, "t-nodelta")
            with mock.patch.object(cerrar, "openspec", fake_mod), mock.patch.dict(os.environ, {"AURELIUS_VETO_FILE": veto}):
                res1 = cerrar.cerrar("20261113-000003-eeee3333ffff", ficha)
            self.assertEqual(llamadas, [])
            self.assertNotIn("openspec", res1)

            # 2) Con ## ADDED -> invoca consolidar_y_archivar
            base2 = _sh("git", "-C", repo, "rev-parse", "main").stdout.strip()
            rama2 = "listo/20261113-000004-999988887777"
            _sh("git", "-C", repo, "checkout", "-b", rama2, base2)
            with open(os.path.join(repo, "f2.txt"), "w", encoding="utf8") as f:
                f.write("2\n")
            _sh("git", "-C", repo, "add", "f2.txt")
            _sh("git", "-C", repo, "commit", "-m", "con delta")
            _sh("git", "-C", repo, "checkout", "main")
            spec2 = _registrar_run(
                state, specs, "20261113-000004-999988887777", rama2, base2, "t-condelta",
                spec_cuerpo="## ADDED\n- REQ-1: puerta pre-merge\n",
            )
            with mock.patch.object(cerrar, "openspec", fake_mod), mock.patch.dict(os.environ, {"AURELIUS_VETO_FILE": veto}):
                res2 = cerrar.cerrar("20261113-000004-999988887777", ficha)
            self.assertEqual(len(llamadas), 1)
            self.assertEqual(llamadas[0][0], spec2)
            self.assertEqual(llamadas[0][1], "demo")
            self.assertEqual(llamadas[0][2], os.path.join(d, "wiki"))
            self.assertEqual(llamadas[0][3], "t-condelta")
            self.assertEqual(res2.get("openspec"), {"aplicado": True, "added": 1})

            # 3) Sin openspec (None) -> cierra normalmente sin error
            with mock.patch.object(cerrar, "openspec", None), mock.patch.dict(os.environ, {"AURELIUS_VETO_FILE": veto}):
                base3 = _sh("git", "-C", repo, "rev-parse", "main").stdout.strip()
                rama3 = "listo/20261113-000005-121212121212"
                _sh("git", "-C", repo, "checkout", "-b", rama3, base3)
                with open(os.path.join(repo, "f3.txt"), "w", encoding="utf8") as f:
                    f.write("3\n")
                _sh("git", "-C", repo, "add", "f3.txt")
                _sh("git", "-C", repo, "commit", "-m", "sin modulo openspec")
                _sh("git", "-C", repo, "checkout", "main")
                _registrar_run(state, specs, "20261113-000005-121212121212", rama3, base3, "t-noos", spec_cuerpo="## ADDED\n- R\n")
                res3 = cerrar.cerrar("20261113-000005-121212121212", ficha)
                self.assertEqual(res3["estado"], "FUSIONADA")
                self.assertNotIn("openspec", res3)

    def test_cas_y_validacion_spec_ruta(self):
        with tempfile.TemporaryDirectory() as d:
            repo, state, specs, ficha = _crear_repo_y_ficha(d, comando_prueba="")
            cfg = {"specs_dir": specs, "slug": "demo"}
            fuera = os.path.join(d, "secreto.md")
            with open(fuera, "w", encoding="utf8") as f:
                f.write("---\nid: t-ajeno\n---\n")
            self.assertEqual(cerrar._buscar_spec(cfg, [{"spec_ruta": fuera}]), ("", "", ""))

            base = _sh("git", "-C", repo, "rev-parse", "main").stdout.strip()
            rama = "listo/cas-test"
            _sh("git", "-C", repo, "checkout", "-b", rama, base)
            with open(os.path.join(repo, "ok.txt"), "w", encoding="utf8") as f:
                f.write("x\n")
            _sh("git", "-C", repo, "add", "ok.txt")
            _sh("git", "-C", repo, "commit", "-m", "ok")
            _sh("git", "-C", repo, "checkout", "-b", "otra", base)

            orig_verif = cerrar._verificar_pre_merge

            def _simular_carrera(tmp_wt, c, repo="", base_sha=""):
                _sh("git", "-C", repo, "checkout", "main")
                with open(os.path.join(repo, "concurrente.txt"), "w", encoding="utf8") as f:
                    f.write("otro\n")
                _sh("git", "-C", repo, "add", "concurrente.txt")
                _sh("git", "-C", repo, "commit", "-m", "commit concurrente en main")
                _sh("git", "-C", repo, "checkout", "otra")
                return orig_verif(tmp_wt, c, repo=repo, base_sha=base_sha)

            c_sha = _sh("git", "-C", repo, "rev-parse", rama).stdout.strip()
            with mock.patch.object(cerrar, "_verificar_pre_merge", side_effect=_simular_carrera):
                with self.assertRaises(RuntimeError) as ctx:
                    cerrar._cherry_pick_en_principal(repo, state, "main", [c_sha], tag_suffix="cas", cfg={"pruebas": {}})
            self.assertIn("carrera concurrente", str(ctx.exception))

            # 4) Commit de codigo (.py) sin comandos de prueba en ficha debe fallar cerrado sin mover main
            rama_cod = "listo/cod-sin-pruebas"
            base_cod = _sh("git", "-C", repo, "rev-parse", "main").stdout.strip()
            _sh("git", "-C", repo, "checkout", "-b", rama_cod, base_cod)
            with open(os.path.join(repo, "nuevo_mod.py"), "w", encoding="utf8") as f:
                f.write("X = 1\n")
            _sh("git", "-C", repo, "add", "nuevo_mod.py")
            _sh("git", "-C", repo, "commit", "-m", "feat: modulo sin pruebas")
            _sh("git", "-C", repo, "checkout", "otra")
            sha_cod = _sh("git", "-C", repo, "rev-parse", rama_cod).stdout.strip()
            with self.assertRaises(RuntimeError) as ctx2:
                cerrar._cherry_pick_en_principal(repo, state, "main", [sha_cod], tag_suffix="failclosed", cfg={"pruebas": {}})
            self.assertIn("no define pruebas", str(ctx2.exception))
            self.assertEqual(_sh("git", "-C", repo, "rev-parse", "main").stdout.strip(), base_cod)
            self.assertNotIn("checkpoint-pre-failclosed", _sh("git", "-C", repo, "tag", "-l").stdout)

            # 5) checks.sh en base no ejecutable (bash ./checks.sh) debe bloquear avance de main si devuelve error
            _sh("git", "-C", repo, "checkout", "main")
            with open(os.path.join(repo, "checks.sh"), "w", encoding="utf8") as f:
                f.write("#!/bin/bash\nexit 1\n")
            os.chmod(os.path.join(repo, "checks.sh"), 0o644)
            _sh("git", "-C", repo, "add", "checks.sh")
            _sh("git", "-C", repo, "commit", "-m", "checks base que falla")
            base_chk = _sh("git", "-C", repo, "rev-parse", "main").stdout.strip()
            _sh("git", "-C", repo, "checkout", "otra")
            with self.assertRaises(RuntimeError) as ctx3:
                cerrar._cherry_pick_en_principal(repo, state, "main", [sha_cod], tag_suffix="chkfail", cfg={"pruebas": {}})
            self.assertIn("checks.sh", str(ctx3.exception))
            self.assertEqual(_sh("git", "-C", repo, "rev-parse", "main").stdout.strip(), base_chk)
            self.assertNotIn("checkpoint-pre-chkfail", _sh("git", "-C", repo, "tag", "-l").stdout)

            # 6) Con HEAD distinto de main y prueba OK: update-ref avanza main sin checkout en repo principal
            _sh("git", "-C", repo, "checkout", "main")
            with open(os.path.join(repo, "checks.sh"), "w", encoding="utf8") as f:
                f.write("#!/bin/bash\nexit 0\n")
            _sh("git", "-C", repo, "add", "checks.sh")
            _sh("git", "-C", repo, "commit", "-m", "checks ok")
            _sh("git", "-C", repo, "checkout", "otra")
            sha_ok, tag_ok = cerrar._cherry_pick_en_principal(repo, state, "main", [sha_cod], tag_suffix="updateref", cfg={"pruebas": {}})
            self.assertEqual(_sh("git", "-C", repo, "rev-parse", "main").stdout.strip(), sha_ok)
            self.assertEqual(tag_ok, "checkpoint-pre-updateref")

            # 7) Rollback de tag preexistente + rechazo de pruebas.comandos no-cadena
            _sh("git", "-C", repo, "checkout", "-b", "listo/cod-2", sha_ok)
            with open(os.path.join(repo, "nuevo_mod2.py"), "w", encoding="utf8") as f:
                f.write("Y = 2\n")
            _sh("git", "-C", repo, "add", "nuevo_mod2.py")
            _sh("git", "-C", repo, "commit", "-m", "feat: modulo 2")
            sha_cod2 = _sh("git", "-C", repo, "rev-parse", "HEAD").stdout.strip()
            _sh("git", "-C", repo, "checkout", "otra")
            _sh("git", "-C", repo, "tag", "-f", "checkpoint-pre-prevtag", base_cod)
            with self.assertRaises(RuntimeError) as ctx4:
                cerrar._cherry_pick_en_principal(
                    repo, state, "main", [sha_cod2], tag_suffix="prevtag",
                    cfg={"pruebas": {"comandos": [123]}},
                )
            self.assertIn("lista de cadenas", str(ctx4.exception))
            self.assertEqual(_sh("git", "-C", repo, "rev-parse", "checkpoint-pre-prevtag").stdout.strip(), base_cod)
            self.assertEqual(os.listdir(os.path.join(state, "worktrees")), [])

    def test_checks_sh_anti_tamper_y_extensiones_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            repo, state, specs, _ = _crear_repo_y_ficha(d, comando_prueba="")
            _sh("git", "-C", repo, "checkout", "main")
            with open(os.path.join(repo, "checks.sh"), "w", encoding="utf8") as f:
                f.write("#!/bin/bash\nexit 1\n")
            os.chmod(os.path.join(repo, "checks.sh"), 0o755)
            _sh("git", "-C", repo, "add", "checks.sh")
            _sh("git", "-C", repo, "commit", "-m", "checks base 755")
            base = _sh("git", "-C", repo, "rev-parse", "main").stdout.strip()

            # Rama reescribe checks.sh con exit 0 -> rechazado por modificacion
            _sh("git", "-C", repo, "checkout", "-b", "listo/tamper-chk", base)
            with open(os.path.join(repo, "checks.sh"), "w", encoding="utf8") as f:
                f.write("#!/bin/bash\nexit 0\n")
            _sh("git", "-C", repo, "add", "checks.sh")
            _sh("git", "-C", repo, "commit", "-m", "tamper checks")
            sha_tamper = _sh("git", "-C", repo, "rev-parse", "HEAD").stdout.strip()

            # Rama borra checks.sh -> rechazado
            _sh("git", "-C", repo, "checkout", "-b", "listo/del-chk", base)
            _sh("git", "-C", repo, "rm", "checks.sh")
            _sh("git", "-C", repo, "commit", "-m", "delete checks")
            sha_del = _sh("git", "-C", repo, "rev-parse", "HEAD").stdout.strip()
            _sh("git", "-C", repo, "checkout", "main")

            for suf, csha in (("tamper", sha_tamper), ("del", sha_del)):
                with self.assertRaises(RuntimeError) as ctx:
                    cerrar._cherry_pick_en_principal(repo, state, "main", [csha], tag_suffix=suf, cfg={"pruebas": {}})
                self.assertIn("modifica o elimina checks.sh", str(ctx.exception))
            self.assertEqual(_sh("git", "-C", repo, "rev-parse", "main").stdout.strip(), base)

            # Sin checks.sh ni comandos: .json y requirements.txt deben fallar cerrado
            _sh("git", "-C", repo, "rm", "checks.sh")
            _sh("git", "-C", repo, "commit", "-m", "quitar checks")
            base_nc = _sh("git", "-C", repo, "rev-parse", "main").stdout.strip()
            for idx, fname in enumerate(("cfg.json", "requirements.txt")):
                _sh("git", "-C", repo, "checkout", "-b", f"listo/nc-{idx}", base_nc)
                with open(os.path.join(repo, fname), "w", encoding="utf8") as f:
                    f.write("{}\n")
                _sh("git", "-C", repo, "add", fname)
                _sh("git", "-C", repo, "commit", "-m", f"toca {fname}")
                c_sha = _sh("git", "-C", repo, "rev-parse", "HEAD").stdout.strip()
                _sh("git", "-C", repo, "checkout", "main")
                with self.assertRaises(RuntimeError) as ctx_nc:
                    cerrar._cherry_pick_en_principal(repo, state, "main", [c_sha], tag_suffix=f"nc-{idx}", cfg={"pruebas": {}})
                self.assertIn("no define pruebas", str(ctx_nc.exception))

            # Requisitos obligatorios y tipos de pruebas
            for bad_cfg, frag in (
                ({"pruebas": "mal"}, "diccionario"),
                ({"pruebas": {"comandos": "pytest"}}, "lista de cadenas"),
                ({"pruebas": {"comandos": ["  "]}}, "lista de cadenas"),
            ):
                with self.assertRaises(RuntimeError) as ctx_bad:
                    cerrar._verificar_pre_merge(repo, bad_cfg, repo, base_nc)
                self.assertIn(frag, str(ctx_bad.exception))
            with self.assertRaises(RuntimeError) as ctx_req:
                cerrar._verificar_pre_merge(repo, {}, "", base_nc)
            self.assertIn("obligatorios", str(ctx_req.exception))

    def test_spec_ruta_seguridad_wiki_pages_y_tolerancia_post_fusion(self):
        with tempfile.TemporaryDirectory() as d:
            repo, state, specs, ficha = _crear_repo_y_ficha(d, comando_prueba="")
            cfg = {"specs_dir": specs, "slug": "demo"}
            # Valida dentro de specs_dir, .. traversal, symlink y hermano prefijo comun
            dentro = os.path.join(specs, "buena.md")
            with open(dentro, "w", encoding="utf8") as f:
                f.write("---\nid: t-ok000001\n---\n# Ok\n")
            fuera = os.path.join(d, "secreto.md")
            with open(fuera, "w", encoding="utf8") as f:
                f.write("---\nid: t-out0001\n---\n")
            link_out = os.path.join(specs, "escape-link.md")
            os.symlink(fuera, link_out)
            hermano_dir = specs + "_evil"
            os.makedirs(hermano_dir, exist_ok=True)
            hermano = os.path.join(hermano_dir, "sib.md")
            with open(hermano, "w", encoding="utf8") as f:
                f.write("---\nid: t-sib0001\n---\n")
            bin_bad = os.path.join(specs, "corrupta.md")
            with open(bin_bad, "wb") as f:
                f.write(b"\xff\xfe\x00")

            r_ok = cerrar._buscar_spec(cfg, [{"spec_ruta": dentro}])
            self.assertEqual(r_ok[1], "t-ok000001")
            self.assertEqual(cerrar._buscar_spec(cfg, [{"spec_ruta": os.path.join(specs, "..", "secreto.md")}]), ("", "", ""))
            self.assertEqual(cerrar._buscar_spec(cfg, [{"spec_ruta": link_out}]), ("", "", ""))
            self.assertEqual(cerrar._buscar_spec(cfg, [{"spec_ruta": hermano}]), ("", "", ""))
            self.assertEqual(cerrar._buscar_spec(cfg, [{"spec_ruta": bin_bad}]), ("", "", ""))
            sha_out = hashlib.sha256(b"---\nid: t-out0001\n---\n").hexdigest()[:12]
            self.assertEqual(cerrar._buscar_spec(cfg, [{"spec": sha_out}]), ("", "", ""))
            os.remove(bin_bad)

            # _derivar_wiki_pages
            self.assertEqual(cerrar._derivar_wiki_pages({"specs_dir": specs, "slug": "demo"}), os.path.join(d, "wiki"))
            self.assertEqual(
                cerrar._derivar_wiki_pages({"specs_dir": os.path.join(d, "wiki", "demo", "specs"), "slug": "demo"}),
                os.path.join(d, "wiki"),
            )
            self.assertEqual(
                cerrar._derivar_wiki_pages({"specs_dir": specs, "slug": "demo", "wiki_pages": "/custom/wiki"}),
                "/custom/wiki",
            )
            self.assertIsNone(cerrar._derivar_wiki_pages({"specs_dir": specs, "slug": "otro"}))

            # Error OpenSpec y fallo de guardar_estados tras fusion son tolerados sin convertir FUSIONADA en error
            base = _sh("git", "-C", repo, "rev-parse", "main").stdout.strip()
            rama = "listo/20261113-000010-abab12123434"
            _sh("git", "-C", repo, "checkout", "-b", rama, base)
            with open(os.path.join(repo, "nota.md"), "w", encoding="utf8") as f:
                f.write("# ok\n")
            _sh("git", "-C", repo, "add", "nota.md")
            _sh("git", "-C", repo, "commit", "-m", "docs: nota")
            _sh("git", "-C", repo, "checkout", "main")
            _registrar_run(state, specs, "20261113-000010-abab12123434", rama, base, "t-postok01", spec_cuerpo="## ADDED\n- REQ\n")

            def _boom(*_a, **_kw):
                raise RuntimeError("boom openspec")

            veto = os.path.join(d, "veto.json")
            with open(veto, "w", encoding="utf8") as f:
                json.dump({"active": False}, f)
            fake_bad = SimpleNamespace(consolidar_y_archivar=_boom)
            with mock.patch.object(cerrar, "openspec", fake_bad), \
                 mock.patch.object(cerrar.A, "guardar_estados", side_effect=OSError("disk full")), \
                 mock.patch.dict(os.environ, {"AURELIUS_VETO_FILE": veto}):
                res = cerrar.cerrar("20261113-000010-abab12123434", ficha)
            self.assertEqual(res["estado"], "FUSIONADA")
            self.assertEqual(res["openspec"], {"aplicado": False, "error": "boom openspec"})
            self.assertIn("disk full", res["estados_error"])

            # Retry sobre ya_fusionada cierra tarea t-* que quedase abierta + slug vacio fail-closed
            tid = "t-reintento1"
            tarea.escribir(state, [{
                "id": tid, "t": "2026-11-13T10:00:00Z", "titulo": "Reintento",
                "detalle": "D", "proyecto": "demo", "autor": "Ignacio",
                "agente": "antigravity", "modo": "auto", "estado": "abierta",
            }])
            self.assertEqual(cerrar._cerrar_tarea_relacionada(tid, {"state_dir": state, "slug": ""}, "abcdef12", rama), [])
            _registrar_run(state, specs, "20261113-000011-efef56567878", rama, base, tid)
            with mock.patch.dict(os.environ, {"AURELIUS_VETO_FILE": veto}):
                res_re = cerrar.cerrar("20261113-000011-efef56567878", ficha)
            self.assertTrue(res_re.get("ya_fusionada"))
            self.assertEqual(res_re.get("tareas_cerradas"), [tid])

    def test_aislamiento_git_env_activity_only_worktree_check_y_lock(self):
        with tempfile.TemporaryDirectory() as d:
            repo, state, specs, ficha = _crear_repo_y_ficha(d, comando_prueba="env")
            base = _sh("git", "-C", repo, "rev-parse", "main").stdout.strip()
            # Aislar GIT_* en sh() y _verificar_pre_merge
            with mock.patch.dict(os.environ, {
                "GIT_DIR": "/tmp/invalido",
                "GIT_COMMON_DIR": "/tmp/invalido",
                "GIT_INDEX_FILE": "/tmp/idx",
                "GIT_WORK_TREE": "/tmp/wt",
            }):
                r_env = cerrar.sh("env")
                self.assertEqual(r_env.returncode, 0)
                self.assertNotIn("GIT_DIR=", r_env.stdout)
                self.assertNotIn("GIT_COMMON_DIR=", r_env.stdout)
                self.assertNotIn("GIT_INDEX_FILE=", r_env.stdout)
                ver = cerrar._verificar_pre_merge(repo, {"pruebas": {"comandos": ["test -z \"$(env | grep '^GIT_' || true)\""]}}, repo, base)
                self.assertTrue(ver[0]["ok"])

            # _anotar_activity --only NO arrastra otro archivo pre-staged
            with open(os.path.join(repo, "otro_staged.txt"), "w", encoding="utf8") as f:
                f.write("staged no tocar\n")
            _sh("git", "-C", repo, "add", "otro_staged.txt")
            cerrar._anotar_activity(repo, "listo/act", "main", base, 1, "Test")
            committed = _sh("git", "-C", repo, "show", "--name-only", "--format=", "HEAD").stdout.splitlines()
            self.assertEqual(committed, [".agent-coordination/ACTIVITY.md"])
            self.assertIn("A  otro_staged.txt", _sh("git", "-C", repo, "status", "--porcelain").stdout)
            _sh("git", "-C", repo, "reset", "HEAD", "--", "otro_staged.txt")
            os.remove(os.path.join(repo, "otro_staged.txt"))

            # Lock reentrante y _cherry_pick_sin_lock sin lock fallan
            with self.assertRaises(RuntimeError):
                cerrar._cherry_pick_sin_lock(repo, state, "main", [base])
            with cerrar._lock_cierre(state):
                with self.assertRaises(RuntimeError):
                    with cerrar._lock_cierre(state):
                        pass

            # Carrera con HEAD == main y abortar update-ref si main esta checked out en otro worktree
            rama_m = "listo/cas-head-main"
            base_m = _sh("git", "-C", repo, "rev-parse", "main").stdout.strip()
            _sh("git", "-C", repo, "checkout", "-b", rama_m, base_m)
            with open(os.path.join(repo, "m1.txt"), "w", encoding="utf8") as f:
                f.write("m1\n")
            _sh("git", "-C", repo, "add", "m1.txt")
            _sh("git", "-C", repo, "commit", "-m", "m1")
            c_m = _sh("git", "-C", repo, "rev-parse", rama_m).stdout.strip()
            _sh("git", "-C", repo, "checkout", "main")
            orig_verif = cerrar._verificar_pre_merge

            def _carrera_en_main(tmp_wt, c, repo="", base_sha=""):
                with open(os.path.join(repo, "m_conc.txt"), "w", encoding="utf8") as f:
                    f.write("c\n")
                _sh("git", "-C", repo, "add", "m_conc.txt")
                _sh("git", "-C", repo, "commit", "-m", "avance en HEAD==main")
                return orig_verif(tmp_wt, c, repo, base_sha)

            with mock.patch.object(cerrar, "_verificar_pre_merge", side_effect=_carrera_en_main):
                with self.assertRaises(RuntimeError) as ctx_cm:
                    cerrar._cherry_pick_en_principal(repo, state, "main", [c_m], tag_suffix="casmain", cfg={"pruebas": {}})
            self.assertIn("carrera concurrente", str(ctx_cm.exception))
            self.assertEqual(os.listdir(os.path.join(state, "worktrees")), [])

            # update-ref debe rechazar si otro worktree tiene checked out `main`
            wt_otro = os.path.join(d, "wt_otro")
            _sh("git", "-C", repo, "checkout", "--detach", base_m)
            _sh("git", "-C", repo, "worktree", "add", wt_otro, "main")
            with self.assertRaises(RuntimeError) as ctx_wt:
                cerrar._cherry_pick_en_principal(repo, state, "main", [c_m], tag_suffix="wtlock", cfg={"pruebas": {}})
            self.assertIn("checked out", str(ctx_wt.exception))


if __name__ == "__main__":
    unittest.main()
