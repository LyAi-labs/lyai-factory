#!/usr/bin/env python3
"""Inventario vivo de SOLO LECTURA de la infraestructura (t-inventario-guardas-infra).

Emite un JSON con `generated_at`, `puertos`, `contenedores`, `redes`, `traefik`, `dominios`, `proyectos`
y `postgres`. Nunca abre ficheros de entorno ni credenciales: los proyectos se listan solo por nombre de
directorio y la presencia de ficheros marcadores. Todo texto pasa por `scrub` (limpieza de secretos).
Las órdenes externas son solo de consulta (`ss`, `docker ps`, `docker network ls`, `psql -l`) y se
ejecutan a través de un `runner` inyectable para poder probarlo sin tocar nada real.
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from entrada import scrub  # noqa: E402

ROUTES_DEFECTO = os.environ.get("FACTORY_ROUTES_FILE", "")
RAIZ_PROYECTOS = str(R.APP_ROOT)
MARCADORES = ("docker-compose.yml", "compose.yml", "package.json", "pyproject.toml", "CLAUDE.md",
              os.path.join(".factory", "proyecto.json"))
_CRED_URL = re.compile(r"(\w+://)[^/@\s:]+:[^/@\s]+@")
_HOST = re.compile(r"Host\(`([^`]+)`\)")


def _limpio(v):
    if isinstance(v, str):
        return scrub(_CRED_URL.sub(r"\1***@", v))
    if isinstance(v, list):
        return [_limpio(x) for x in v]
    if isinstance(v, dict):
        return {k: _limpio(x) for k, x in v.items()}
    return v


def runner_real(cmd, timeout=10):
    """Solo lectura: devuelve stdout o '' si falla."""
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return r.stdout if r.returncode == 0 else ""


def _correr(runner, cmd):
    try:
        return runner(cmd) or ""
    except Exception:
        return ""


def _puertos(runner):
    out = []
    for linea in _correr(runner, ["ss", "-ltnpH"]).splitlines():
        cols = linea.split()
        local = next((c for c in cols if re.search(r":\d+$", c)), None)
        if not local:
            continue
        host, _, puerto = local.rpartition(":")
        proc = re.search(r'\(\("([^"]+)"', linea)
        out.append({"host": host.strip("[]"), "puerto": int(puerto), "proceso": proc.group(1) if proc else ""})
    return out


def _contenedores(runner):
    out = []
    for linea in _correr(runner, ["docker", "ps", "--format", "{{json .}}"]).splitlines():
        try:
            d = json.loads(linea)
        except ValueError:
            continue
        out.append({"nombre": d.get("Names", ""), "imagen": d.get("Image", ""), "puertos": d.get("Ports", ""),
                    "estado": d.get("Status", ""), "redes": d.get("Networks", "")})
    return out


def _redes(runner):
    return [x.strip() for x in _correr(runner, ["docker", "network", "ls", "--format", "{{.Name}}"]).splitlines()
            if x.strip()]


def _traefik(routes_path):
    res = {"routes_path": routes_path, "routers": [], "existe": os.path.isfile(routes_path)}
    if not res["existe"]:
        return res, []
    try:
        with open(routes_path, encoding="utf8") as fh:
            txt = fh.read()
    except OSError:
        return res, []
    actual = None
    for linea in txt.splitlines():
        m = re.match(r"^ {4}([\w.-]+):\s*$", linea)
        if m:
            actual = m.group(1)
        if "rule:" in linea and actual:
            res["routers"].append({"nombre": actual, "hosts": _HOST.findall(linea)})
    return res, sorted(set(_HOST.findall(txt)))


def _proyectos(raiz):
    out = []
    if not os.path.isdir(raiz):
        return out
    for n in sorted(os.listdir(raiz)):
        d = os.path.join(raiz, n)
        if n.startswith(".") or not os.path.isdir(d):
            continue
        out.append({"nombre": n, "ruta": d, "marcadores": [m for m in MARCADORES if os.path.exists(os.path.join(d, m))]})
    return out


def _postgres(runner):
    bases = [x.strip() for x in _correr(runner, ["psql", "-lqtA", "-F", "|"]).splitlines() if x.strip()]
    bases = [b.split("|")[0] for b in bases if b.split("|")[0] and "=" not in b.split("|")[0]]
    return {"bases": bases, "disponible": bool(bases)}


def generar(runner=None, routes_path=ROUTES_DEFECTO, raiz_proyectos=RAIZ_PROYECTOS):
    runner = runner or runner_real
    traefik, dominios = _traefik(routes_path)
    inv = {
        "schema": "lyai-inventario/v1",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "puertos": _puertos(runner),
        "contenedores": _contenedores(runner),
        "redes": _redes(runner),
        "traefik": traefik,
        "dominios": dominios,
        "proyectos": _proyectos(raiz_proyectos),
        "postgres": _postgres(runner),
    }
    return _limpio(inv)


if __name__ == "__main__":
    print(json.dumps(generar(), ensure_ascii=False, indent=2))
