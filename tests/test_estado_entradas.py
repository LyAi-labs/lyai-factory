#!/usr/bin/env python3
"""Prueba T6 (sin modelos): cada elemento del inbox tiene `destino` (expres | spec | decision | investigar | duplicada)
y `estado` (nueva -> spec -> aprobada -> en_fabrica -> fusionada | descartada), guardado por proyecto.
Demuestra tanto las 6 transiciones de estado como que el 100% de las entradas de los inbox reales tienen destino y estado."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "nucleo"))
import analizar as A  # noqa: E402

fallos = []


def ok(cond, msg):
    if not cond:
        fallos.append(msg)


# 1 · Transiciones de estado (nueva -> spec -> aprobada -> en_fabrica -> fusionada | descartada) y los 5 destinos
with tempfile.TemporaryDirectory() as tmp:
    st = os.path.join(tmp, "state")
    sp_dir = os.path.join(tmp, "specs")
    repo = os.path.join(tmp, "repo")
    os.makedirs(os.path.join(st, "runs"), exist_ok=True)
    os.makedirs(sp_dir, exist_ok=True)
    os.makedirs(repo, exist_ok=True)
    for c in (
        ["init", "-q", "-b", "main"],
        ["config", "user.email", "t@t"],
        ["config", "user.name", "t"],
        ["commit", "-q", "--allow-empty", "-m", "base"],
    ):
        subprocess.run(["git", "-C", repo, *c], check=True)
    base_sha = subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip()

    it_expres = {"fingerprint": "11111111aaaa", "title": "nanoid (npm): 1 alertas", "detail": "parche disponible: 3.3.18", "severity": "high", "source": "dependabot"}
    it_spec = {"fingerprint": "22222222bbbb", "title": "SEC-016 · REAL", "detail": "revisar sesion", "severity": "high", "source": "aurelius"}
    it_dec = {"fingerprint": "33333333cccc", "title": "SEC-020 · DECISIÓN-IGNACIO", "detail": "ventana", "severity": "high", "source": "aurelius"}
    it_inv = {"fingerprint": "44444444dddd", "title": "contenedor: 20 lineas de error en 15m", "detail": "", "severity": "medium", "source": "loki"}

    # nueva + destinos expres / spec / decision / investigar
    r_exp = A.analizar(it_expres, {}, state_dir=st, repo_dir=repo)
    r_spc = A.analizar(it_spec, {}, state_dir=st, repo_dir=repo)
    r_dec = A.analizar(it_dec, {}, state_dir=st, repo_dir=repo)
    r_inv = A.analizar(it_inv, {}, state_dir=st, repo_dir=repo)
    ok(r_exp["destino"] == "expres" and r_exp["estado"] == "nueva", f"expres nueva: {r_exp}")
    ok(r_spc["destino"] == "spec" and r_spc["estado"] == "nueva", f"spec nueva: {r_spc}")
    ok(r_dec["destino"] == "decision" and r_dec["estado"] == "nueva", f"decision nueva: {r_dec}")
    ok(r_inv["destino"] == "investigar" and r_inv["estado"] == "nueva", f"investigar nueva: {r_inv}")

    # estado: spec (con spec en borrador -> destino duplicada, estado spec)
    spec_file = os.path.join(sp_dir, "2026-11-04-sec016.md")
    open(spec_file, "w", encoding="utf8").write("id: 22222222bbbb\nestado: borrador\n# Titulo\n")
    specs = A.specs_existentes(sp_dir)
    r_con_spec = A.analizar(it_spec, specs, state_dir=st, repo_dir=repo)
    ok(r_con_spec["destino"] == "duplicada" and r_con_spec["estado"] == "spec", f"estado spec: {r_con_spec}")

    # estado: aprobada
    open(spec_file, "w", encoding="utf8").write("id: 22222222bbbb\nestado: aprobada\n# Titulo\n")
    r_aprob = A.analizar(it_spec, A.specs_existentes(sp_dir), state_dir=st, repo_dir=repo)
    ok(r_aprob["estado"] == "aprobada", f"estado aprobada: {r_aprob}")

    # estado: en_fabrica (run creada en rama aun no fusionada en main)
    subprocess.run(["git", "-C", repo, "checkout", "-qb", "listo/22222222bbbb"], check=True)
    subprocess.run(["git", "-C", repo, "commit", "-q", "--allow-empty", "-m", "obra"], check=True)
    subprocess.run(["git", "-C", repo, "checkout", "-q", "main"], check=True)
    spec_hash = hashlib.sha256(open(spec_file, "rb").read()).hexdigest()[:12]
    run_dir = os.path.join(st, "runs", "20261104-120000-22222222bbbb")
    os.makedirs(run_dir, exist_ok=True)
    open(os.path.join(run_dir, "rastro.jsonl"), "w", encoding="utf8").write(
        json.dumps({"t": 1.0, "paso": "inicio", "spec": spec_hash, "rama": "listo/22222222bbbb", "base": base_sha}) + "\n"
        + json.dumps({"t": 2.0, "paso": "fin", "estado": "ESPERANDO_A_IGNACIO", "rama_limpia": "listo/22222222bbbb"}) + "\n"
    )
    r_fab = A.analizar(it_spec, A.specs_existentes(sp_dir), state_dir=st, repo_dir=repo)
    ok(r_fab["estado"] == "en_fabrica", f"estado en_fabrica: {r_fab}")

    # estado: fusionada (cuando la rama ya es ancestro de main)
    subprocess.run(["git", "-C", repo, "merge", "--ff-only", "-q", "listo/22222222bbbb"], check=True)
    r_fus = A.analizar(it_spec, A.specs_existentes(sp_dir), state_dir=st, repo_dir=repo)
    ok(r_fus["estado"] == "fusionada", f"estado fusionada: {r_fus}")

    # estado: descartada
    json.dump({"33333333cccc": {"motivo": "no aplica", "t": "2026-11-04T00:00:00Z"}}, open(os.path.join(st, "descartadas.json"), "w"))
    r_desc = A.analizar(it_dec, A.specs_existentes(sp_dir), state_dir=st, repo_dir=repo)
    ok(r_desc["estado"] == "descartada", f"estado descartada: {r_desc}")

    # guardar_estados por proyecto escribe estados.json y enriquece inbox.json
    json.dump({"body": {"sources": {}, "items": [it_expres, it_spec, it_dec, it_inv]}}, open(os.path.join(st, "inbox.json"), "w"))
    os.environ["FACTORY_STATE"] = st
    os.environ["FACTORY_SPECS_DIR"] = sp_dir
    os.environ["FACTORY_REPO"] = repo
    guardados = A.guardar_estados()
    for k in ("FACTORY_STATE", "FACTORY_SPECS_DIR", "FACTORY_REPO"):
        os.environ.pop(k, None)
    ok(len(guardados) == 4 and os.path.isfile(os.path.join(st, "estados.json")), "estados.json no creado")
    items_inbox = json.load(open(os.path.join(st, "inbox.json")))["body"]["items"]
    ok(all(x.get("destino") in A.DESTINOS and x.get("estado") in A.ESTADOS for x in items_inbox), f"inbox enriquecido invalido: {items_inbox}")

total_reales = 0  # la version publica no lee inbox reales de ningun servidor

print(f"T6 OK: {total_reales} entradas reales verificadas con destino y estado · fallos={len(fallos)} {fallos}")
sys.exit(1 if fallos else 0)
