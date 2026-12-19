#!/usr/bin/env python3
"""tarea · registra en la Factoria lo que Ignacio pide en una conversacion (Entrada «Tareas · conversacion»).

Regla de Ignacio (2026-11-04): «Lo que yo escribo aqui se considera tarea». El agente que recibe la peticion
la registra antes de trabajar, y la Entrada la mete en el inbox.
Uso:  tarea.py "titulo corto" [--detalle "texto literal de Ignacio"] [--proyecto <slug>] [--agente <nombre>]
                [--intensidad auto|ligera|estandar|sensible|blindada]
      Intensidad ligera con aprobacion unica (sin Spec writer): nucleo/ligera.py
      tarea.py --cerrar <id> [--motivo "hecha en <commit>"] [--proyecto <slug>]
      tarea.py --lista [--proyecto <slug>]
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
import sys
import time

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import analizar as A  # noqa: E402
import entrada  # noqa: E402
import proyecto  # noqa: E402


def ruta_tareas(state_dir):
    return os.path.join(state_dir, "tareas.jsonl")


@contextmanager
def lock_tareas(state_dir):
    """Exclusion mutua por state_dir para lecturas/escrituras atomicas de tareas.jsonl."""
    R.dir_privado(state_dir)
    with open(os.path.join(state_dir, "tareas.lock"), "w", encoding="utf8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        yield


def leer(state_dir):
    p = ruta_tareas(state_dir)
    if not os.path.exists(p):
        return []
    return [json.loads(l) for l in open(p, encoding="utf8") if l.strip()]


def escribir(state_dir, xs):
    R.dir_privado(state_dir)
    p = ruta_tareas(state_dir)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf8") as f:
        f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in xs)
    os.replace(tmp, p)


def marcar_etapa(cfg, tarea_id, etapa):
    """Guarda en tareas.jsonl la caja de la Factoria en la que esta la tarea (campo «etapa»). Solo tareas abiertas del proyecto."""
    if not tarea_id or not str(tarea_id).startswith("t-"):
        return False
    st = cfg["state_dir"]
    with lock_tareas(st):
        xs = leer(st)
        n = 0
        for x in xs:
            if x.get("id") == tarea_id and x.get("estado", "abierta") == "abierta" and x.get("proyecto") == cfg["slug"]:
                x["etapa"] = etapa
                n += 1
        if n:
            escribir(st, xs)
    return n > 0


def sincronizar_inbox_local(cfg):
    """Actualiza las tareas de conversacion en inbox.json sin requerir red externa si entrada.main no se invoca."""
    st = cfg["state_dir"]
    R.dir_privado(st)
    inbox_path = os.path.join(st, "inbox.json")
    if os.path.exists(inbox_path):
        try:
            raw = json.load(open(inbox_path, encoding="utf8"))
        except (OSError, ValueError):
            raw = {}
    else:
        raw = {}
    body = raw.get("body") or {"sources": {}, "items": []}
    otros = [x for x in body.get("items", []) if x.get("source") != "conversacion"]
    abiertas = []
    desc = A.leer_descartadas(st)
    for x in leer(st):
        if x.get("estado", "abierta") != "abierta":
            continue
        fid = x.get("id") or entrada.fp("c", x.get("titulo", ""))
        if fid in desc or any(k[:8] == fid[:8] for k in desc if len(k) >= 8 and len(fid) >= 8):
            continue
        abiertas.append({
            "kind": "tarea",
            "source": "conversacion",
            "severity": "critical" if x.get("modo") == "blindado" else ("low" if x.get("modo") == "express" else "high"),
            "title": entrada.scrub(x.get("titulo", ""))[:160],
            "detail": entrada.scrub(x.get("detalle", ""))[:400],
            "count": 1,
            "fingerprint": fid,
            "proyecto": x.get("proyecto", cfg["slug"]),
            "modo": x.get("modo", "auto"),
            "t": x.get("t", ""),
        })
    items = otros + abiertas
    items.sort(key=lambda x: (entrada.SEV_ORDER.get(x["severity"], 9), -x["count"], x["title"]))
    items = A.enriquecer_items(items, cfg=cfg, state_dir=st, specs_dir=cfg["specs_dir"])
    body["items"] = items
    raw["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    raw["proyecto"] = cfg["slug"]
    raw["body"] = body
    tmp = inbox_path + ".tmp"
    with open(tmp, "w", encoding="utf8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=1)
    os.replace(tmp, inbox_path)
    A.guardar_estados(cfg["slug"])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("titulo", nargs="?")
    ap.add_argument("--detalle", default="")
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--agente", default="antigravity")
    ap.add_argument("--modo", choices=["auto", "visual", "express", "factoria", "blindado"], default="auto")
    ap.add_argument("--intensidad", choices=["auto", "ligera", "estandar", "sensible", "blindada"], default="auto",
                    help="Intensidad de Factoria para esta tarea (Ignacio, 2026-12-10). El diff solo la sube.")
    ap.add_argument("--cerrar")
    ap.add_argument("--motivo", default="")
    ap.add_argument("--lista", action="store_true")
    a = ap.parse_args(argv)
    if a.titulo and not a.cerrar and not a.lista:
        import interruptor  # interruptor general (Ignacio 2026-11-29)
        if interruptor.apagada():
            print(interruptor.linea() + " La tarea NO se registra.")
            return 0
    cfg = proyecto.cargar(a.proyecto)
    st = cfg["state_dir"]
    if a.lista:
        for x in leer(st):
            print(f'{x["id"]}  {x["estado"]:10}  {x.get("proyecto", cfg["slug"]):16} {x["titulo"]}')
        return 0
    with lock_tareas(st):
        xs = leer(st)
        if a.cerrar:
            n = 0
            for x in xs:
                if x["id"].startswith(a.cerrar) and x["estado"] == "abierta":
                    x.update(estado="cerrada", cerrada=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), motivo=a.motivo)
                    n += 1
            if n != 1:
                sys.exit(f"--cerrar {a.cerrar}: {n} coincidencias (debe ser 1)")
            escribir(st, xs)
        else:
            if not a.titulo:
                ap.error("falta el titulo")
            t = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            i = "t-" + hashlib.sha1(f"{t}|{a.titulo}".encode()).hexdigest()[:10]
            xs.append({"id": i, "t": t, "titulo": a.titulo.strip(), "detalle": a.detalle.strip(), "proyecto": cfg["slug"],
                       "autor": "Ignacio", "agente": a.agente, "modo": a.modo, "intensidad": a.intensidad, "estado": "abierta", "etapa": "Entradas"})
            escribir(st, xs)
            print(i)
        sincronizar_inbox_local(cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
