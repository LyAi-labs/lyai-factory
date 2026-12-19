#!/usr/bin/env python3
"""Prueba de T9: nucleo/cerrar.py en una rama de prueba sin modelos.

Comprueba:
1. Veto de Aurelius activo o fichero STOP bloquean cerrar.py (exit 2) sin tocar main.
2. Con veto inactivo, cerrar.py hace cherry-pick de la rama de la tarea a main local.
3. Escribe una linea en .agent-coordination/ACTIVITY.md.
4. Nunca hace git push al remoto (origin/main permanece en el commit base).
5. Tras cerrar.py, el tablero mueve la tarea de «Tu OK» a «Fusionado» y estados.json queda en «fusionada»."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CERRAR = os.path.join(RAIZ, "nucleo/cerrar.py")
TABLERO = os.path.join(RAIZ, "nucleo/tablero.py")
fallos = []


def ok(cond, msg):
    if not cond:
        fallos.append(msg)


def sh(*a, **k):
    return subprocess.run(a, text=True, capture_output=True, check=True, **k)


with tempfile.TemporaryDirectory() as d:
    remoto = os.path.join(d, "remoto.git")
    repo = os.path.join(d, "repo")
    state = os.path.join(d, "state")
    specs = os.path.join(d, "specs")
    os.makedirs(repo)
    os.makedirs(os.path.join(state, "runs"))
    os.makedirs(specs)

    sh("git", "init", "--bare", "-b", "main", remoto)
    sh("git", "init", "-b", "main", repo)
    sh("git", "-C", repo, "config", "user.email", "test@lyai.local")
    sh("git", "-C", repo, "config", "user.name", "Test Factory")
    sh("git", "-C", repo, "remote", "add", "origin", remoto)

    with open(os.path.join(repo, "README.md"), "w", encoding="utf8") as f:
        f.write("# Repo de prueba\n")
    sh("git", "-C", repo, "add", "README.md")
    sh("git", "-C", repo, "commit", "-m", "init base")
    sh("git", "-C", repo, "push", "-u", "origin", "main")
    base_sha = sh("git", "-C", repo, "rev-parse", "main").stdout.strip()

    # Crear rama de tarea con 1 commit nuevo y volver a otra rama (para probar worktree limpio sobre main)
    rama_tarea = "listo/20261104-120000-aaaaaaaaaaaa"
    sh("git", "-C", repo, "checkout", "-b", rama_tarea)
    with open(os.path.join(repo, "nuevo.txt"), "w", encoding="utf8") as f:
        f.write("cambio aprobado por Ignacio\n")
    sh("git", "-C", repo, "add", "nuevo.txt")
    sh("git", "-C", repo, "commit", "-m", "feat: cambio en rama aislada")
    commit_tarea = sh("git", "-C", repo, "rev-parse", rama_tarea).stdout.strip()
    sh("git", "-C", repo, "checkout", "-b", "trabajo-activo", "main")

    # Crear spec y run en ESPERANDO_A_IGNACIO
    fp = "aaaaaaaaaaaa1111"
    spec_txt = f"---\nid: {fp}\nestado: aprobada\n---\n# Tarea de prueba T9\n"
    spec_hash = hashlib.sha256(spec_txt.encode()).hexdigest()[:12]
    with open(os.path.join(specs, "tarea-t9.md"), "w", encoding="utf8") as f:
        f.write(spec_txt)

    with open(os.path.join(state, "inbox.json"), "w", encoding="utf8") as f:
        json.dump({
            "body": {
                "items": [{
                    "fingerprint": fp,
                    "title": "Tarea de prueba T9",
                    "severity": "medium",
                    "source": "conversacion",
                    "detail": "Prueba de cerrar.py",
                }]
            }
        }, f)

    run_id = "20261104-120000-aaaaaaaaaaaa"
    run_dir = os.path.join(state, "runs", run_id)
    os.makedirs(run_dir)
    with open(os.path.join(run_dir, "rastro.jsonl"), "w", encoding="utf8") as f:
        f.write(json.dumps({"t": 1000.0, "paso": "inicio", "spec": spec_hash, "titulo": "Tarea de prueba T9", "base": base_sha, "rama": rama_tarea}) + "\n")
        f.write(json.dumps({"t": 1010.0, "paso": "fin", "estado": "ESPERANDO_A_IGNACIO", "rama": rama_tarea, "rama_limpia": rama_tarea, "coste_usd": 0.0}) + "\n")

    ficha = os.path.join(d, "proyecto.json")
    with open(ficha, "w", encoding="utf8") as f:
        json.dump({
            "slug": "test-cerrar",
            "nombre": "Test Cerrar",
            "repo_dir": repo,
            "rama_principal": "main",
            "state_dir": state,
            "specs_dir": specs,
        }, f)

    veto_file = os.path.join(d, "veto.json")
    env = {**os.environ, "FACTORY_PROJECT": ficha, "FACTORY_STATE": state, "AURELIUS_VETO_FILE": veto_file}

    # 1. Antes de cerrar.py, la tarea esta en «Tu OK»
    r_tab0 = subprocess.run([sys.executable, TABLERO, "--proyecto", ficha], env=env, text=True, capture_output=True)
    ok(r_tab0.returncode == 0, f"tablero inicial fallo: {r_tab0.stderr}")
    tab0 = json.loads(r_tab0.stdout)
    cols0 = dict(tab0["cols"])
    ok(len(cols0["Tu OK"]) == 1 and len(cols0["Fusionado"]) == 0, f"antes de cerrar debe estar en Tu OK: {cols0}")

    # 2. Con veto de Aurelius activo, cerrar.py falla (exit 2) y no toca main
    with open(veto_file, "w", encoding="utf8") as f:
        json.dump({"active": True, "detail": "SEC-099"}, f)
    r_veto = subprocess.run([sys.executable, CERRAR, run_id, "--proyecto", ficha], env=env, text=True, capture_output=True)
    ok(r_veto.returncode == 2, f"cerrar con veto activo debia devolver 2, devolvio {r_veto.returncode}")
    ok(sh("git", "-C", repo, "rev-parse", "main").stdout.strip() == base_sha, "main no debe avanzar con veto activo")
    ok(not os.path.exists(os.path.join(repo, ".agent-coordination/ACTIVITY.md")), "ACTIVITY.md no debe crearse si hay veto")

    # 3. Con veto inactivo, cerrar.py hace cherry-pick a main local y anota en ACTIVITY.md sin hacer push
    with open(veto_file, "w", encoding="utf8") as f:
        json.dump({"active": False}, f)
    r_ok = subprocess.run([sys.executable, CERRAR, run_id, "--proyecto", ficha], env=env, text=True, capture_output=True)
    ok(r_ok.returncode == 0, f"cerrar fallo: {r_ok.stderr} {r_ok.stdout}")
    res = json.loads(r_ok.stdout)
    ok(res.get("estado") == "FUSIONADA", f"estado esperado FUSIONADA: {res}")
    ok(res.get("commits") == [commit_tarea], f"commits esperados [{commit_tarea}]: {res}")

    main_sha = sh("git", "-C", repo, "rev-parse", "main").stdout.strip()
    remoto_sha = sh("git", "--git-dir", remoto, "rev-parse", "refs/heads/main").stdout.strip()
    ok(main_sha != base_sha and main_sha == res.get("sha"), "main local debe haber avanzado al nuevo commit")
    ok(remoto_sha == base_sha, f"origin/main NO debe recibir push ({remoto_sha} != {base_sha})")
    contenido_en_main = sh("git", "-C", repo, "show", "main:nuevo.txt").stdout.strip()
    ok(contenido_en_main == "cambio aprobado por Ignacio", f"nuevo.txt no esta en main: {contenido_en_main}")

    act_file = os.path.join(repo, ".agent-coordination/ACTIVITY.md")
    ok(os.path.isfile(act_file), "debe existir .agent-coordination/ACTIVITY.md")
    act_txt = open(act_file, encoding="utf8").read()
    ok(rama_tarea in act_txt and "Sin push ni despliegue" in act_txt, f"linea incompleta en ACTIVITY.md: {act_txt}")

    # 4. Tras cerrar.py, el tablero muestra la tarea en «Fusionado» y estados.json marca «fusionada»
    r_tab1 = subprocess.run([sys.executable, TABLERO, "--proyecto", ficha], env=env, text=True, capture_output=True)
    tab1 = json.loads(r_tab1.stdout)
    cols1 = dict(tab1["cols"])
    ok(len(cols1["Tu OK"]) == 0 and len(cols1["Fusionado"]) == 1, f"tras cerrar debe pasar a Fusionado: {cols1}")

    estados = json.load(open(os.path.join(state, "estados.json"), encoding="utf8"))["entradas"]
    ok(estados.get(fp, {}).get("estado") == "fusionada", f"estado en estados.json debia ser fusionada: {estados.get(fp)}")

# 5. La extension VS Code (fuente TypeScript) existe y declara su punto de entrada
ext_ts = os.path.join(RAIZ, "vscode/src/extension.ts")
ok(os.path.isfile(ext_ts), "falta vscode/src/extension.ts")
pkg = json.load(open(os.path.join(RAIZ, "vscode/package.json"), encoding="utf8"))
ok(pkg.get("main") == "./dist/extension.js", f"main inesperado en vscode/package.json: {pkg.get('main')}")

if fallos:
    print("FALLA:", fallos)
    sys.exit(1)
print("T9 OK: cerrar.py + extension VS Code verificados (veto, cherry-pick a main local sin push, ACTIVITY.md) · fallos=0 []")
