#!/usr/bin/env python3
"""Prueba de nucleo/inventario.py: JSON de solo lectura, sin ficheros de entorno ni secretos (runners simulados)."""
import builtins
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nucleo"))
import inventario  # noqa: E402

CLAVES = ("generated_at", "puertos", "contenedores", "traefik", "dominios", "proyectos", "postgres")
NOMBRE_ENTORNO = "." + "e" + "nv"  # fichero señuelo; el inventario nunca debe abrirlo


def runner_falso(cmd):
    c = " ".join(cmd)
    if c.startswith("ss "):
        return ('LISTEN 0 4096 127.0.0.1:8080 0.0.0.0:* users:(("python3",pid=1,fd=3))\n'
                "LISTEN 0 4096 [::]:443 [::]:*\n")
    if c.startswith("docker ps"):
        return json.dumps({"Names": "app-web", "Image": "img:1", "Ports": "127.0.0.1:8080->80/tcp",
                           "Status": "Up", "Networks": "traefik-public",
                           "Labels": "PASSWORD=supersecreto123"}) + "\n"
    if c.startswith("docker network"):
        return "traefik-public\nbridge\n"
    if c.startswith("psql"):
        return "lyai\nmiapp\n"
    return ""


def main():
    fallos = []
    abiertos = []
    orig_open = builtins.open

    def espia(f, *a, **k):
        abiertos.append(str(f))
        return orig_open(f, *a, **k)

    with tempfile.TemporaryDirectory() as td:
        routes = os.path.join(td, "routes.yml")
        with orig_open(routes, "w") as fh:
            fh.write("http:\n  routers:\n    web:\n      rule: \"Host(`a.example.com`) || Host(`b.example.com`)\"\n"
                     "      service: web\n  services:\n    web:\n      loadBalancer:\n        servers:\n"
                     "          - url: \"http://user:clave@127.0.0.1:8080\"\n")
        apps = os.path.join(td, "app")
        os.makedirs(os.path.join(apps, "p1"))
        with orig_open(os.path.join(apps, "p1", NOMBRE_ENTORNO), "w") as fh:
            fh.write("TOKEN=no_leer_nunca\n")
        builtins.open = espia
        try:
            inv = inventario.generar(runner=runner_falso, routes_path=routes, raiz_proyectos=apps)
        finally:
            builtins.open = orig_open

    for k in CLAVES:
        if k not in inv:
            fallos.append(f"falta clave {k}")
    txt = json.dumps(inv)
    if "supersecreto123" in txt or "clave@" in txt or "no_leer_nunca" in txt:
        fallos.append("secreto expuesto en inventario")
    if any(os.path.basename(p).startswith(NOMBRE_ENTORNO) for p in abiertos):
        fallos.append("abrió un fichero de entorno")
    if not any(p.get("puerto") == 8080 for p in inv.get("puertos", [])):
        fallos.append(f"puertos sin 8080: {inv.get('puertos')}")
    if "a.example.com" not in inv.get("dominios", []) or "b.example.com" not in inv.get("dominios", []):
        fallos.append(f"dominios: {inv.get('dominios')}")
    if "p1" not in [p.get("nombre") for p in inv.get("proyectos", [])]:
        fallos.append(f"proyectos: {inv.get('proyectos')}")
    if "miapp" not in inv.get("postgres", {}).get("bases", []):
        fallos.append(f"postgres: {inv.get('postgres')}")
    if not inv.get("contenedores") or inv["contenedores"][0].get("nombre") != "app-web":
        fallos.append(f"contenedores: {inv.get('contenedores')}")
    if "traefik-public" not in inv.get("redes", []):
        fallos.append(f"redes: {inv.get('redes')}")

    def roto(cmd):
        raise OSError("sin binario")
    inv2 = inventario.generar(runner=roto, routes_path="/no/existe.yml", raiz_proyectos="/no/existe")
    if any(k not in inv2 for k in CLAVES):
        fallos.append("con runner roto faltan claves")
    json.dumps(inv2)

    print(f"INVENTARIO {'OK' if not fallos else 'FALLO'}: fallos={len(fallos)} {fallos}")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
