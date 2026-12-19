#!/usr/bin/env python3
"""Prueba de T10: diagramas al dia en docs/diagramas/ + validacion Archify (si esta instalado) + publicacion opcional."""
import json
import os
import subprocess
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIAG_DIR = os.path.join(RAIZ, "docs/diagramas")
PUB = os.path.join(RAIZ, "nucleo/publicar-diagramas.py")
PUBLISH = os.environ.get("FACTORY_PUBLISH_DIR", "")
DEVX = os.path.join(PUBLISH, "factory-diagrams", "index.html") if PUBLISH else ""
ARCHIFY = os.environ.get("FACTORY_ARCHIFY_DIR", os.path.expanduser("~/.claude/skills/archify"))
fallos = []


def ok(cond, msg):
    if not cond:
        fallos.append(msg)


esperados = ["esquema-unico.json", "grande.json", "0-mapa.json", "1-entrada-y-spec.json", "2-revision.json", "3-decision.json"]
for f in esperados:
    p = os.path.join(DIAG_DIR, f)
    ok(os.path.isfile(p), f"falta {p}")
    txt = open(p, encoding="utf8").read()
    ok("solo visual" not in txt.lower() and "main + deploy" not in txt.lower(), f"atajo antiguo 'main + deploy / solo visual' aun presente en {f}")

grande = json.load(open(os.path.join(DIAG_DIR, "grande.json"), encoding="utf8"))
ids_grande = {n["id"] for n in grande["nodes"]}
for req in ("mockup", "explorador", "coherencia", "verificador", "expres", "urgencia", "evidencia", "eval", "lab", "human", "main"):
    ok(req in ids_grande, f"falta nodo '{req}' en grande.json")

views = [v.get("label", "") for v in grande.get("meta", {}).get("views", [])]
ok(any("moodboard" in v.lower() for v in views), f"falta recorrido moodboard en views de grande.json: {views}")

if os.path.isfile(os.path.join(ARCHIFY, "bin", "archify.mjs")):
    r = subprocess.run([sys.executable, PUB], text=True, capture_output=True)
    ok(r.returncode == 0 and r.stdout.count("OK   ") == 6, f"publicar-diagramas.py fallo: rc={r.returncode} out={r.stdout} err={r.stderr}")
    if DEVX:
        ok(os.path.isfile(DEVX) and os.path.getsize(DEVX) > 1000, f"falta pagina publicada {DEVX}")
else:
    print(f"(sin Archify en {ARCHIFY}: se omite la renderizacion)")

if fallos:
    print("FALLA:", fallos)
    sys.exit(1)
print("T10 OK: 6/6 diagramas presentes + sin atajo visual + recorrido moodboard · fallos=0 []")
