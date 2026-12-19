#!/usr/bin/env python3
"""Guardas de infraestructura (t-inventario-guardas-infra): reserva de puerto, preflight y relevo.

No ejecuta órdenes: solo sockets locales y lectura de ficheros. Quien despliega inyecta las acciones.
"""
import os
import re
import socket
import time

ROUTES_DEFECTO = os.environ.get("FACTORY_ROUTES_FILE", "")


class PuertoCambiado(RuntimeError):
    """El puerto comprobado dejó de estar libre antes de usarse: fallo cerrado."""


def _libre(host, puerto):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((host, puerto))
        return True
    except OSError:
        return False
    finally:
        s.close()


class ReservaPuerto:
    def __init__(self, puerto, host, sock):
        self.puerto = puerto
        self.host = host
        self._sock = sock

    def liberar(self):
        if self._sock is not None:
            self._sock.close()
            self._sock = None

    def confirmar(self):
        """Segunda comprobación justo antes del uso: suelta la reserva y verifica que sigue libre."""
        self.liberar()
        if not _libre(self.host, self.puerto):
            raise PuertoCambiado(f"{self.host}:{self.puerto} dejó de estar libre")
        return self.puerto

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.liberar()
        return False


def reservar_puerto(preferido=None, rango=(20000, 20999), host="127.0.0.1"):
    """Doble enlace real: comprueba libre y luego retiene el socket enlazado hasta confirmar()."""
    candidatos = ([preferido] if preferido else []) + [p for p in range(rango[0], rango[1] + 1) if p != preferido]
    for p in candidatos:
        if not _libre(host, p):
            continue
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind((host, p))
        except OSError:
            s.close()
            raise PuertoCambiado(f"{host}:{p} cambió entre la comprobación y la reserva")
        return ReservaPuerto(p, host, s)
    raise PuertoCambiado(f"sin puertos libres en {rango}")


def _bloque_servicio(txt, servicio):
    m = re.search(r"^  %s:\s*$" % re.escape(servicio), txt, re.M)
    if not m:
        return ""
    resto = txt[m.end():]
    fin = re.search(r"^(  \S|\S)", resto, re.M)
    return resto[:fin.start()] if fin else resto


def _redes_externas(txt):
    m = re.search(r"^networks:\s*$", txt, re.M)
    if not m:
        return []
    resto = txt[m.end():]
    fin = re.search(r"^\S", resto, re.M)
    resto = resto[:fin.start()] if fin else resto
    out, actual = [], None
    for linea in resto.splitlines():
        n = re.match(r"^  ([\w.-]+):", linea)
        if n:
            actual = n.group(1)
        if actual and re.search(r"external:\s*true", linea):
            out.append(actual)
    return out


def preflight_despliegue(compose_files, servicio, inventario=None, dominios=None, routes_path=ROUTES_DEFECTO,
                         requiere_bak=False, raiz=None):
    """Devuelve {"ok": bool, "bloqueos": [{"tipo","detalle"}]}. No modifica nada."""
    inv = inventario or {}
    bloqueos = []
    ocupados = {p.get("puerto") for p in inv.get("puertos", [])}
    redes_inv = set(inv.get("redes", []))
    raiz_abs = os.path.realpath(raiz) if raiz else None
    for cf in compose_files:
        try:
            with open(cf, encoding="utf8") as fh:
                txt = fh.read()
        except OSError as e:
            bloqueos.append({"tipo": "compose_ilegible", "detalle": f"{cf}: {e}"})
            continue
        if requiere_bak and not os.path.isfile(cf + ".bak"):
            bloqueos.append({"tipo": "sin_bak", "detalle": f"falta {cf}.bak"})
        bloque = _bloque_servicio(txt, servicio)
        for m in re.finditer(r"^\s*-\s*[\"']?(?:[\d.]+:)?(\d+):\d+", bloque, re.M):
            if int(m.group(1)) in ocupados:
                bloqueos.append({"tipo": "puerto_ocupado", "detalle": f"{servicio}: {m.group(1)}"})
        for red in _redes_externas(txt):
            if red not in redes_inv:
                bloqueos.append({"tipo": "red_inexistente", "detalle": red})
        for m in re.finditer(r"^\s*-\s*[\"']?(/[^:\"'\s]+):", bloque, re.M):
            ruta = os.path.realpath(m.group(1))
            if raiz_abs is None or not (ruta == raiz_abs or ruta.startswith(raiz_abs + os.sep)):
                bloqueos.append({"tipo": "ruta_fuera_raiz", "detalle": m.group(1)})
    if dominios:
        try:
            with open(routes_path, encoding="utf8") as fh:
                hosts = set(re.findall(r"Host\(`([^`]+)`\)", fh.read()))
        except OSError:
            hosts = set()
        for d in dominios:
            if d not in hosts:
                bloqueos.append({"tipo": "host_sin_router", "detalle": d})
    return {"ok": not bloqueos, "bloqueos": bloqueos}


def recrear_con_relevo(viejo, crear_nuevo, healthcheck, retirar, revertir, timeout=30):
    """Crea el nuevo, espera healthcheck y solo entonces retira el viejo; si no, revierte y conserva el viejo."""
    nuevo = None
    try:
        nuevo = crear_nuevo()
        limite = time.time() + timeout
        sano = False
        while True:
            if healthcheck(nuevo):
                sano = True
                break
            if time.time() >= limite:
                break
            time.sleep(min(0.5, max(0.01, timeout / 10)))
    except Exception:
        sano = False
    if not sano:
        revertir(nuevo)
        return False
    retirar(viejo)
    return True
