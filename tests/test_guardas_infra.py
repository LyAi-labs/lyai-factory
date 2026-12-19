#!/usr/bin/env python3
"""Prueba de nucleo/guardas_infra.py (sockets efímeros locales, sin docker)."""
import os
import socket
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nucleo"))
import guardas_infra as g  # noqa: E402


def main():
    fallos = []
    # 1. reservar_puerto devuelve un puerto enlazable en 127.0.0.1
    with g.reservar_puerto() as r:
        if not (20000 <= r.puerto <= 20999):
            fallos.append(f"fuera de rango: {r.puerto}")
        p = r.puerto
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", p))
    except OSError:
        fallos.append(f"puerto {p} no enlazable tras liberar")
    finally:
        s.close()

    # 2. preferido ocupado -> otro puerto
    ocup = socket.socket()
    ocup.bind(("127.0.0.1", 0))
    ocup.listen(1)
    po = ocup.getsockname()[1]
    with g.reservar_puerto(preferido=po) as r2:
        if r2.puerto == po:
            fallos.append("devolvió puerto ocupado")

    # 3. PuertoCambiado si el puerto cambia entre comprobación y uso
    r3 = g.reservar_puerto()
    p3 = r3.puerto
    r3.liberar()
    tomado = socket.socket()
    tomado.bind(("127.0.0.1", p3))
    tomado.listen(1)
    try:
        r3.confirmar()
        fallos.append("no lanzó PuertoCambiado")
    except g.PuertoCambiado:
        pass
    tomado.close()

    # 4. preflight_despliegue
    with tempfile.TemporaryDirectory() as td:
        comp = os.path.join(td, "docker-compose.yml")
        with open(comp, "w") as fh:
            fh.write("services:\n  web:\n    image: x\n    ports:\n      - \"127.0.0.1:%d:80\"\n"
                     "    volumes:\n      - /srv/ajeno:/data\n    networks:\n      - redfantasma\n"
                     "networks:\n  redfantasma:\n    external: true\n" % po)
        routes = os.path.join(td, "routes.yml")
        with open(routes, "w") as fh:
            fh.write("http:\n  routers:\n    a:\n      rule: \"Host(`ok.example.com`)\"\n")
        inv = {"puertos": [{"puerto": po}], "redes": ["traefik-public"]}
        res = g.preflight_despliegue([comp], "web", inventario=inv, dominios=["nuevo.example.com", "ok.example.com"],
                                     routes_path=routes, requiere_bak=True, raiz=td)
        tipos = {b["tipo"] for b in res["bloqueos"]}
        for t in ("puerto_ocupado", "red_inexistente", "host_sin_router", "ruta_fuera_raiz", "sin_bak"):
            if t not in tipos:
                fallos.append(f"preflight no detectó {t}: {res}")
        if res["ok"]:
            fallos.append("preflight ok con bloqueos")
        with open(comp + ".bak", "w") as fh:
            fh.write("x")
        with open(comp, "w") as fh:
            fh.write("services:\n  web:\n    image: x\n    volumes:\n      - ./data:/data\n")
        res2 = g.preflight_despliegue([comp], "web", inventario={"puertos": [], "redes": []},
                                      dominios=["ok.example.com"], routes_path=routes, requiere_bak=True, raiz=td)
        if not res2["ok"]:
            fallos.append(f"preflight limpio bloqueado: {res2}")
    ocup.close()

    # 5. recrear_con_relevo
    log = []
    ok = g.recrear_con_relevo("v1", lambda: log.append("crear") or "v2", lambda n: False,
                              lambda v: log.append("retirar"), lambda n: log.append("revertir"), timeout=0.2)
    if ok or "retirar" in log or "revertir" not in log:
        fallos.append(f"relevo sin rollback: {log}")
    log2 = []
    ok2 = g.recrear_con_relevo("v1", lambda: "v2", lambda n: True,
                               lambda v: log2.append(("retirar", v)), lambda n: log2.append("revertir"), timeout=1)
    if not ok2 or log2 != [("retirar", "v1")]:
        fallos.append(f"relevo sano falló: {log2}")

    print(f"GUARDAS INFRA {'OK' if not fallos else 'FALLO'}: fallos={len(fallos)} {fallos}")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
