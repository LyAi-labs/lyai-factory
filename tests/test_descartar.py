#!/usr/bin/env python3
"""Prueba T7 (sin modelos): `nucleo/tarea.py --cerrar` y `nucleo/descartar.py <fingerprint> --motivo`.
Demuestra que al descartar una entrada o cerrar una tarea y regenerar la Entrada (`entrada.py`), no vuelve a aparecer en el inbox."""
import json
import os
import subprocess
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NUCLEO = os.path.join(RAIZ, "nucleo")
fallos = []


def ok(cond, msg):
    if not cond:
        fallos.append(msg)


with tempfile.TemporaryDirectory() as tmp:
    proy_dir = os.path.join(tmp, "demo-app")
    st_dir = os.path.join(tmp, "state")
    sp_dir = os.path.join(tmp, "specs")
    queue_md = os.path.join(tmp, "queue.md")
    os.makedirs(os.path.join(proy_dir, ".factory"), exist_ok=True)
    os.makedirs(st_dir, exist_ok=True)
    os.makedirs(sp_dir, exist_ok=True)

    open(queue_md, "w", encoding="utf8").write(
        "- 🔴 PENDIENTE: revisar indice de eventos A\n"
        "- 🔴 PENDIENTE: limpiar coleccion temporal B\n"
    )
    ficha = {
        "slug": "demo-app",
        "nombre": "Demo App",
        "repo": "",
        "repo_dir": proy_dir,
        "rama_principal": "main",
        "specs_dir": sp_dir,
        "state_dir": st_dir,
        "vivo_dir": None,
        "profundidad": "ligera",
        "topes_usd": {"dia_proyecto": 5, "dia_total": 15},
        "fuentes_entrada": {
            "dependabot": False,
            "github_issues": False,
            "loki_containers": None,
            "alertmanager": False,
            "aurelius_triaje": False,
            "queue_md": queue_md,
        },
        "pruebas": {"comandos": []},
        "despliegue": {"modo": "a mano"},
        "riesgo": {"sensible": [], "siempre_4": []},
    }
    ficha_path = os.path.join(proy_dir, ".factory", "proyecto.json")
    json.dump(ficha, open(ficha_path, "w", encoding="utf8"))

    # 1 · Generar Entrada inicial y anadir una tarea de conversacion
    r_ent = subprocess.run([sys.executable, os.path.join(NUCLEO, "entrada.py"), "--proyecto", ficha_path], capture_output=True, text=True)
    ok(r_ent.returncode == 0, f"entrada inicial fallo: {r_ent.stdout} {r_ent.stderr}")

    r_tar = subprocess.run([sys.executable, os.path.join(NUCLEO, "tarea.py"), "Tarea de prueba en chat", "--detalle", "pedida por Ignacio", "--proyecto", ficha_path], capture_output=True, text=True)
    tid = r_tar.stdout.strip()
    ok(r_tar.returncode == 0 and tid.startswith("t-"), f"tarea.py alta fallo: {r_tar.stdout} {r_tar.stderr}")

    inbox_path = os.path.join(st_dir, "inbox.json")
    items_1 = json.load(open(inbox_path, encoding="utf8"))["body"]["items"]
    fps_1 = [x["fingerprint"] for x in items_1]
    ok(len(items_1) == 3 and tid in fps_1, f"esperaba 3 items (2 queue + 1 tarea), hay: {fps_1}")

    # 2 · Sin --motivo, descartar.py debe fallar (exit 2)
    fp_a_descartar = [x["fingerprint"] for x in items_1 if x["source"] == "queue.md"][0]
    r_sin_motivo = subprocess.run([sys.executable, os.path.join(NUCLEO, "descartar.py"), fp_a_descartar[:8], "--proyecto", ficha_path], capture_output=True, text=True)
    ok(r_sin_motivo.returncode == 2, f"descartar sin motivo debio fallar con 2, dio {r_sin_motivo.returncode}")

    # 3 · Descartar con motivo y cerrar la tarea de conversacion con tarea.py --cerrar
    r_desc = subprocess.run([sys.executable, os.path.join(NUCLEO, "descartar.py"), fp_a_descartar[:8], "--motivo", "falso positivo ya resuelto", "--proyecto", ficha_path], capture_output=True, text=True)
    ok(r_desc.returncode == 0 and json.loads(r_desc.stdout).get("estado") == "descartada", f"descartar.py fallo: {r_desc.stdout} {r_desc.stderr}")

    r_cer = subprocess.run([sys.executable, os.path.join(NUCLEO, "tarea.py"), "--cerrar", tid[:8], "--motivo", "hecho en commit 1234567", "--proyecto", ficha_path], capture_output=True, text=True)
    ok(r_cer.returncode == 0, f"tarea.py --cerrar fallo: {r_cer.stdout} {r_cer.stderr}")

    # 4 · Regenerar la Entrada desde las fuentes (queue.md sigue teniendo ambas lineas!) y comprobar que NO reaparecen
    r_ent2 = subprocess.run([sys.executable, os.path.join(NUCLEO, "entrada.py"), "--proyecto", ficha_path], capture_output=True, text=True)
    ok(r_ent2.returncode == 0, f"segunda entrada fallo: {r_ent2.stdout} {r_ent2.stderr}")

    items_2 = json.load(open(inbox_path, encoding="utf8"))["body"]["items"]
    fps_2 = [x["fingerprint"] for x in items_2]
    ok(fp_a_descartar not in fps_2, f"la entrada descartada ({fp_a_descartar}) reaparecio tras regenerar: {fps_2}")
    ok(tid not in fps_2, f"la tarea cerrada ({tid}) reaparecio tras regenerar: {fps_2}")
    ok(len(items_2) == 1, f"debe quedar exactamente 1 entrada activa, quedan: {fps_2}")

    # 5 · Comprobar que en estados.json figura como descartada con su motivo
    estados = json.load(open(os.path.join(st_dir, "estados.json"), encoding="utf8"))["entradas"]
    ok(estados.get(fp_a_descartar, {}).get("estado") == "descartada", f"no consta descartada en estados.json: {estados.get(fp_a_descartar)}")

print(f"T7 OK: descarte + cierre verificados tras regenerar Entrada · fallos={len(fallos)} {fallos}")
sys.exit(1 if fallos else 0)
