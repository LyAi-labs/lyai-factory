#!/usr/bin/env python3
"""desplegar · Despliegue aislado desde worktree limpio con guarda de veto, smoke test y rollback automatico (Nodo 'prod')."""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.request

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import cerrar  # noqa: E402
import proyecto  # noqa: E402
import rutas as R  # noqa: E402

# Commands from the project card or CLI run with shell=False (CWE-78). A string is split with shlex;
# shell metacharacters are refused instead of being interpreted: no chaining, pipes, redirection or substitution.
METACARACTERES = re.compile(r"[;&|`<>\n\r]|\$\(|\$\{")


class ComandoInseguro(ValueError):
    """The command contains shell syntax; write a script and call it instead."""


def a_argv(cmd):
    """Return an argv list for subprocess (shell=False). Accepts a list of str or a plain command string."""
    if isinstance(cmd, (list, tuple)):
        if not cmd or not all(isinstance(x, str) and x for x in cmd):
            raise ComandoInseguro("argv vacio o con elementos no textuales")
        return list(cmd)
    if not isinstance(cmd, str) or not cmd.strip():
        raise ComandoInseguro("comando vacio")
    if METACARACTERES.search(cmd):
        raise ComandoInseguro(f"metacaracteres de shell no permitidos en: {cmd[:120]!r}")
    try:
        argv = shlex.split(cmd)
    except ValueError as e:
        raise ComandoInseguro(f"comando mal formado: {e}") from e
    if not argv:
        raise ComandoInseguro("comando vacio")
    return argv


def ejecutar(cmd, cwd, timeout):
    """Run a deploy/smoke/rollback command without a shell."""
    return subprocess.run(a_argv(cmd), shell=False, text=True, capture_output=True, cwd=cwd, timeout=timeout)


def sh(*a, **k):
    return subprocess.run(a, text=True, capture_output=True, **k)


def verificar_smoke(smoke_url=None, smoke_cmd=None, cwd=None):
    """Comprueba el smoke test por URL HTTP (200 OK) o por comando determinista."""
    if smoke_cmd:
        r = ejecutar(smoke_cmd, cwd, 60)
        return r.returncode == 0, (r.stdout + r.stderr).strip()[:200]
    if smoke_url:
        if not str(smoke_url).lower().startswith(("http://", "https://")):
            return False, "smoke_url debe ser http(s)"
        try:
            with urllib.request.urlopen(smoke_url, timeout=10) as resp:
                return 200 <= resp.status < 300, f"HTTP {resp.status}"
        except Exception as e:
            return False, str(e)[:200]
    return True, "sin smoke test configurado"


def desplegar(proyecto_slug=None, ejecuta_por="", ref="HEAD", deploy_cmd=None, rollback_cmd=None, smoke_url=None, smoke_cmd=None, dry_run=False, veto_path=None):
    if ejecuta_por != "Ignacio":
        return {"ok": False, "status": "bloqueado", "motivo": "O1: solo Ignacio autoriza el despliegue a produccion (--ejecuta-por Ignacio)"}, 2
    cfg = proyecto.cargar(proyecto_slug)
    st = os.environ.get("FACTORY_STATE") or cfg["state_dir"]
    old_veto = os.environ.get("AURELIUS_VETO_FILE")
    if veto_path:
        os.environ["AURELIUS_VETO_FILE"] = veto_path
    try:
        cerrar.comprobar_guardas(st)
    except RuntimeError as e:
        return {"ok": False, "status": "bloqueado", "motivo": str(e)}, 2
    finally:
        if veto_path:
            if old_veto is None:
                os.environ.pop("AURELIUS_VETO_FILE", None)
            else:
                os.environ["AURELIUS_VETO_FILE"] = old_veto

    repo = os.environ.get("FACTORY_REPO") or cfg.get("repo_dir")
    if not repo or not os.path.isdir(repo):
        return {"ok": False, "status": "error", "motivo": f"repo_dir invalido: {repo}"}, 1

    desp_cfg = cfg.get("despliegue") or {}
    if deploy_cmd is None:
        cmd_raw = desp_cfg.get("detalle")
        if cmd_raw:
            deploy_cmd = cmd_raw.split("(")[0].strip() if "(" in cmd_raw else cmd_raw
    if rollback_cmd is None:
        cmd_raw = desp_cfg.get("rollback")
        if cmd_raw:
            rollback_cmd = cmd_raw.split("(")[0].strip() if "(" in cmd_raw else cmd_raw
    if smoke_url is None:
        smoke_url = desp_cfg.get("smoke_url")
    if smoke_cmd is None:
        smoke_cmd = desp_cfg.get("smoke_cmd")

    # Validate every command before touching the repo: an unsafe command never half-runs a deploy.
    try:
        for c in (deploy_cmd, rollback_cmd, smoke_cmd):
            if c:
                a_argv(c)
    except ComandoInseguro as e:
        return {"ok": False, "status": "comando_rechazado", "motivo": str(e)}, 2

    R.dir_privado(st)
    deploy_wt = os.path.join(st, "deploy-worktree")
    sha_actual = sh("git", "-C", repo, "rev-parse", ref).stdout.strip()
    if not sha_actual:
        return {"ok": False, "status": "error", "motivo": f"ref invalida: {ref}"}, 1

    prev_sha_file = os.path.join(st, "last-deployed.sha")
    prev_sha = open(prev_sha_file).read().strip() if os.path.isfile(prev_sha_file) else sha_actual

    if dry_run:
        return {
            "ok": True,
            "status": "dry_run",
            "proyecto": cfg["slug"],
            "deploy_worktree": deploy_wt,
            "sha": sha_actual[:12],
            "prev_sha": prev_sha[:12],
        }, 0

    if os.path.isdir(deploy_wt):
        sh("git", "-C", repo, "worktree", "remove", "--force", deploy_wt)
    r_wt = sh("git", "-C", repo, "worktree", "add", "--detach", "-q", deploy_wt, sha_actual)
    if r_wt.returncode != 0:
        return {"ok": False, "status": "error", "motivo": "worktree deploy: " + r_wt.stderr[:200]}, 1

    try:
        if deploy_cmd:
            r_dep = ejecutar(deploy_cmd, deploy_wt, 300)
            if r_dep.returncode != 0:
                return {"ok": False, "status": "fallo_deploy", "motivo": (r_dep.stdout + r_dep.stderr)[:200]}, 1

        smoke_ok, smoke_det = verificar_smoke(smoke_url=smoke_url, smoke_cmd=smoke_cmd, cwd=deploy_wt)
        if not smoke_ok:
            sh("git", "-C", deploy_wt, "checkout", "-f", "-q", prev_sha)
            rb_out = ""
            if rollback_cmd:
                r_rb = ejecutar(rollback_cmd, deploy_wt, 300)
                rb_out = (r_rb.stdout + r_rb.stderr).strip()[:200]
            return {
                "ok": False,
                "status": "rollback_ejecutado",
                "proyecto": cfg["slug"],
                "sha_fallido": sha_actual[:12],
                "rollback_a": prev_sha[:12],
                "smoke_detalle": smoke_det,
                "rollback_detalle": rb_out,
            }, 2

        R.escribir_privado(prev_sha_file, sha_actual + "\n")
        return {
            "ok": True,
            "status": "desplegado",
            "proyecto": cfg["slug"],
            "sha": sha_actual[:12],
            "deploy_worktree": deploy_wt,
            "smoke": smoke_det,
            "t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }, 0
    finally:
        sh("git", "-C", repo, "worktree", "remove", "--force", deploy_wt)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Despliega desde worktree limpio con smoke test y rollback automatico.")
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--ejecuta-por", default="")
    ap.add_argument("--ref", default="HEAD")
    ap.add_argument("--deploy-cmd", default=None)
    ap.add_argument("--rollback-cmd", default=None)
    ap.add_argument("--smoke-url", default=None)
    ap.add_argument("--smoke-cmd", default=None)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    res, rc = desplegar(
        proyecto_slug=a.proyecto,
        ejecuta_por=a.ejecuta_por,
        ref=a.ref,
        deploy_cmd=a.deploy_cmd,
        rollback_cmd=a.rollback_cmd,
        smoke_url=a.smoke_url,
        smoke_cmd=a.smoke_cmd,
        dry_run=a.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
