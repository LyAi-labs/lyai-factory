#!/usr/bin/env python3
"""Verificador: prueba las dependencias en un contenedor desechable, sin modelos. Lo que el Builder no puede hacer (no tiene docker).
Uso: verificador.py <worktree> [fichero.diff]. Solo montajes :ro verificados dentro del worktree y --rm."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import entorno  # noqa: E402
import proyecto  # noqa: E402

RESUMEN = re.compile(r"\d+ (?:failed|passed|skipped|error)[^\n]*")
HARDENING = ["--cap-drop=ALL", "--security-opt=no-new-privileges", "--pids-limit=256", "--memory=1g"]


def validar_ruta_wt(wt, ruta):
    """Impide que un symlink en el worktree monte un secreto del host dentro del contenedor."""
    real_wt = os.path.realpath(wt)
    if os.path.islink(ruta):
        raise ValueError(f"symlink no permitido en montaje de verificador: {ruta}")
    real_p = os.path.realpath(ruta)
    if real_p != real_wt and not real_p.startswith(real_wt + os.sep):
        raise ValueError(f"ruta fuera del worktree ({real_wt}): {ruta} -> {real_p}")
    for raiz, dirs, fs in os.walk(ruta) if os.path.isdir(ruta) else []:
        for n in dirs + fs:
             cand = os.path.join(raiz, n)
             if os.path.islink(cand):
                 dest = os.path.realpath(cand)
                 if dest != real_wt and not dest.startswith(real_wt + os.sep):
                     raise ValueError(f"symlink interno apunta fuera del worktree: {cand} -> {dest}")
    return real_p


def cuenta(txt):
    m = RESUMEN.findall(txt)
    linea = m[-1] if m else ""
    n = lambda k: int((re.search(rf"(\d+) {k}", linea) or [0, 0])[1])
    return {"resumen": linea, "failed": n("failed") + n("error"), "passed": n("passed")}


def docker(wt, imagen, dentro, red="none", t=420):
    b = os.path.join(wt, "backend")
    for sub in ("requirements.txt", "services", "tests"):
        p = os.path.join(b, sub)
        if os.path.exists(p) or os.path.islink(p):
            validar_ruta_wt(wt, p)
    c = ["docker", "run", "--rm", *HARDENING, f"--network={red}", "-e", "PYTHONDONTWRITEBYTECODE=1",
         "-v", f"{b}/requirements.txt:/tmp/r.txt:ro", "-v", f"{b}/services:/app/services:ro",
         "-v", f"{b}/tests:/app/tests:ro", imagen, "sh", "-c", dentro]
    return subprocess.run(c, capture_output=True, text=True, timeout=t)


def backend(wt, cfg=None):
    cfg = cfg or proyecto.cargar(wt)
    pruebas_cfg = cfg.get("pruebas") or {}
    imagen = pruebas_cfg.get("imagen_backend")
    tests_list = " ".join(pruebas_cfg.get("tests_backend") or [])
    if not imagen:
        return {"prueba": "backend", "ok": True, "pip_check": True, "antes": "sin imagen_backend configurada", "despues": "", "detalle": ""}
    py = f"python -m pytest -q -p no:cacheprovider {tests_list} 2>&1 | tail -1"
    base = cuenta(docker(wt, imagen, py, red="none").stdout)
    r = docker(wt, imagen, f"pip install -q --no-cache-dir -r /tmp/r.txt 2>&1 | tail -2; pip check; echo PIPCHECK=$?; {py}", red="bridge")
    t = r.stdout + r.stderr
    nuevo = cuenta(t)
    ok_pip = "PIPCHECK=0" in t
    ok = ok_pip and nuevo["passed"] >= base["passed"] and nuevo["failed"] <= base["failed"] and bool(nuevo["resumen"])
    return {"prueba": "backend", "ok": ok, "pip_check": ok_pip, "antes": base["resumen"], "despues": nuevo["resumen"], "detalle": "" if ok else t[-500:]}


def frontend(wt, lock, cfg=None):
    cfg = cfg or proyecto.cargar(wt)
    imagen_node = (cfg.get("pruebas") or {}).get("imagen_node") or "node:22-slim"
    d = os.path.dirname(os.path.join(wt, lock))
    validar_ruta_wt(wt, d)
    for f in ("package.json", "package-lock.json"):
        pf = os.path.join(d, f)
        if os.path.exists(pf) or os.path.islink(pf):
            validar_ruta_wt(wt, pf)
    r = subprocess.run(["docker", "run", "--rm", *HARDENING, "-v", f"{d}:/src:ro", imagen_node, "sh", "-c",
                        "mkdir /w && cp /src/package.json /src/package-lock.json /w/ && cd /w && npm ci --ignore-scripts --no-audit --no-fund --silent; echo NPM=$?"],
                       capture_output=True, text=True, timeout=420)
    t = r.stdout + r.stderr
    return {"prueba": lock, "ok": "NPM=0" in t, "detalle": "" if "NPM=0" in t else t[-500:]}


PROTEGIDAS_DEFECTO = [".factory/", "scripts/factory/", ".claude/agents/", ".claude/settings", ".git/hooks/",
                      "docs/factory/constitucion.md", "docs/allowed_signers_ignacio", "checks.sh",
                      "aurelius-veto-guard.py", "nucleo/", "tests/"]
COMPROBACION = re.compile(r"Comprobaci[oó]n:\s*`([^`]+)`")
T_COMANDO = 900


def protegidas_tocadas(fs, cfg):
    """La rama no puede tocar lo que la juzga (idea de zazencodes v2, ampliada): Factoria, agentes, hooks, firmas."""
    pats = list(cfg.get("protegidas") or PROTEGIDAS_DEFECTO)
    return [f for f in fs if any(f == p or f.startswith(p) for p in pats)]


def comandos_spec(spec_txt):
    """Comandos de los criterios de aceptacion de la spec APROBADA (vive fuera del worktree: la rama no la cambia)."""
    out = []
    for c in COMPROBACION.findall(spec_txt or ""):
        if c not in out:
            out.append(c)
    return out


def en_worktree(cmd, cfg, wt):
    """Las specs citan rutas absolutas del repo (cd <FACTORY_APP_ROOT>/<p> && ...). Sin esto la comprobacion mide la copia
    principal y no la rama: falso rechazo, o falso aprobado si main ya cumple (E2E banco 2026-11-07)."""
    repo = os.path.realpath(cfg.get("repo_dir") or "")
    if not repo or repo == "/" or os.path.realpath(wt) == repo:
        return cmd
    return re.sub(re.escape(repo) + r"(?=/|\s|$|[\"'`;&|)])", lambda _m: wt, cmd)


def ejecutar(wt, cmd, origen):
    try:
        r = subprocess.run(
            ["bash", "-c", cmd],
            cwd=wt,
            capture_output=True,
            text=True,
            timeout=T_COMANDO,
            env=entorno.scrub_env(
                motor="verificador",
                extra={"CI": "1", "PATH": "/opt/node24/bin:/usr/bin:/bin:" + os.environ.get("PATH", "")},
            ),
        )  # python3 del sistema y node24 primero (2026-11-08) + SCRUB_ENV (2026-11-26)
        ok, cola = r.returncode == 0, (r.stdout + r.stderr)[-600:]
        rc = r.returncode
    except subprocess.TimeoutExpired:
        ok, cola, rc = False, f"timeout {T_COMANDO}s", -1
    return {"prueba": f"{origen}: {cmd[:160]}", "ok": ok, "rc": rc, "detalle": "" if ok else cola}


def verificar(wt, diff, cfg=None, spec_txt=None):
    """Puerta determinista antes de cualquier revisor: zonas protegidas, comandos de la ficha, Comprobacion: de la spec
    y, si cambian dependencias, su prueba en contenedor. Si el diff toca codigo y no hay nada que ejecutar, NO aprueba."""
    cfg = cfg or proyecto.cargar(wt)
    fs = re.findall(r"^diff --git a/(\S+) b/", diff, re.M)
    res = []
    prot = protegidas_tocadas(fs, cfg)
    if prot:
        res.append({"prueba": "zonas protegidas", "ok": False, "detalle": "la rama modifica lo que la juzga: " + ", ".join(prot[:5])})
    if any(f == "backend/requirements.txt" for f in fs):
        res.append(backend(wt, cfg))
    res += [frontend(wt, f, cfg) for f in fs if f.endswith("package-lock.json")]
    if fs:
        cmds = [("ficha", c) for c in (cfg.get("pruebas") or {}).get("comandos", [])]
        chk_sh = os.path.join(wt, "checks.sh")
        if os.path.isfile(chk_sh) and ("checks.sh", "./checks.sh") not in cmds:
            cmds.append(("checks.sh", "./checks.sh" if os.access(chk_sh, os.X_OK) else "bash ./checks.sh"))
        cmds += [("spec", c) for c in comandos_spec(spec_txt) if c not in [x for _, x in cmds]]
        res += [ejecutar(wt, en_worktree(c, cfg, wt), o) for o, c in cmds]
        if not res:
            res.append({"prueba": "puerta", "ok": False, "detalle": "el diff toca codigo y no hay ninguna comprobacion que ejecutar"})
    return {"ok": all(x["ok"] for x in res), "aplica": bool(res), "pruebas": res}


if __name__ == "__main__":
    wt = sys.argv[1]
    if len(sys.argv) > 2:
        diff = open(sys.argv[2]).read()
    else:
        r = subprocess.run(["git", "-C", wt, "diff", "main...HEAD"], capture_output=True, text=True)
        diff = r.stdout if r.returncode == 0 and r.stdout.strip() else subprocess.run(["git", "-C", wt, "diff", "HEAD~1"], capture_output=True, text=True).stdout
    v = verificar(wt, diff)
    print(json.dumps(v, ensure_ascii=False, indent=1))
    sys.exit(0 if v["ok"] else 1)
