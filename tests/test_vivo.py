#!/usr/bin/env python3
"""Pruebas del dashboard en vivo (vivo.py + streaming de orquestar.agente) y de los cierres de T1 (Altos #1-#4).
Sin modelos ni red. Uso: python3 tests/test_vivo.py"""
import importlib.util
import json
import os
import stat
import sys
import tempfile
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NUCLEO = os.path.join(RAIZ, "nucleo")
sys.path.insert(0, NUCLEO)
import vivo  # noqa: E402
import verificador  # noqa: E402

fallos = []


def ok(cond, msg):
    if not cond:
        fallos.append(msg)


tmp = tempfile.mkdtemp()
os.environ["FACTORY_VIVO_DIR"] = os.path.join(tmp, "web")

# 1 · claude falso: dos herramientas (una con secreto) y el result con coste
bin_ = os.path.join(tmp, "bin")
os.makedirs(bin_)
falso = os.path.join(bin_, "claude")
lineas = [
    {"type": "system", "subtype": "init"},
    {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read", "input": {"file_path": "backend/requirements.txt"}}]}},
    {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "curl -H 'Authorization: Bearer abcdefghijklmnopqrstuvwxyz123456' x; export API_KEY=supersecreto"}}]}},
    {"type": "result", "subtype": "success", "result": '{"status":"hecho","evidencia":["e1"]}', "total_cost_usd": 0.42},
]
with open(falso, "w") as f:
    f.write("#!/bin/sh\ncat >/dev/null\ncat <<'EOF'\n" + "\n".join(json.dumps(l) for l in lineas) + "\nEOF\n")
os.chmod(falso, os.stat(falso).st_mode | stat.S_IEXEC)
os.environ["PATH"] = bin_ + os.pathsep + os.environ["PATH"]
os.environ.pop("FACTORY_FAKE", None)
_s = importlib.util.spec_from_file_location("orq", os.path.join(NUCLEO, "orquestar.py"))
orq = importlib.util.module_from_spec(_s)
_s.loader.exec_module(orq)

run = os.path.join(tmp, "runs", "20261104-000000-aaaaaaaaaaaa")
os.makedirs(run)
t0 = time.time()
with open(os.path.join(run, "rastro.jsonl"), "w") as f:
    f.write(json.dumps({"t": t0, "paso": "inicio", "rama": "factory/x", "titulo": "Prueba en vivo"}) + "\n")
    f.write(json.dumps({"t": t0 + 1, "paso": "empieza", "que": "builder", "ronda": 1}) + "\n")
sal = os.path.join(run, "r1-builder.json")
os.environ["FACTORY_MOTOR"] = "claude"  # esta prueba cubre el camino de Claude (rescate); el motor por defecto es Gemini
rc = orq.agente("builder", "factory-builder", "hola", tmp, sal, 30, "1")
ok(rc == 0, f"agente rc={rc}")
ok(json.load(open(sal))["status"] == "hecho", "la respuesta del result no se guardo")
ok(open(sal + ".coste").read() == "0.42", "el coste no se guardo")
herr = [json.loads(l)["txt"] for l in open(sal + ".herramientas.jsonl")]
ok(len(herr) == 2 and herr[0] == "Read backend/requirements.txt", f"herramientas: {herr}")
ok("abcdefghijklmnop" not in herr[1] and "supersecreto" not in herr[1], f"secreto sin tapar: {herr[1]}")

# 2 · a mitad del paso: Builder en curso, con su ultima herramienta y la ejecucion EN CURSO
f = vivo.foto(run)
b = [p for p in f["pasos"] if p["rol"] == "builder"][0]
ok(f["en_curso"] and f["estado"] == "EN CURSO", "no sale en curso")
ok(b["estado"] == "run" and b.get("ultima", "").startswith("Bash"), f"builder: {b['estado']} {b.get('ultima')}")
ok(f["titulo"] == "Prueba en vivo", "titulo")

# 3 · paso terminado y fin: estados, duracion y coste
with open(os.path.join(run, "rastro.jsonl"), "a") as fh:
    fh.write(json.dumps({"t": t0 + 5, "paso": "builder", "ronda": 1, "status": "hecho"}) + "\n")
    fh.write(json.dumps({"t": t0 + 6, "paso": "fin", "estado": "ESCALADO", "motivo": "token=abc123456"}) + "\n")
f = vivo.foto(run)
b = [p for p in f["pasos"] if p["rol"] == "builder"][0]
ok(b["estado"] == "ok" and b["fin"] - b["t"] == 4.0 and b["coste"] == 0.42, f"builder fin: {b}")
ok(b["evidencia"] == ["e1"], "evidencia")
ok(not f["en_curso"] and f["estado"] == "ESCALADO", "fin")
ok("abc123456" not in json.dumps(f), "secreto en el motivo del fin")

# 4 · publicar escribe la pagina y las dos fotos; en modo prueba sin carpeta no publica
vivo.publicar(run)
web = os.environ["FACTORY_VIVO_DIR"]
ok(sorted(os.listdir(web)) == ["20261104-000000-aaaaaaaaaaaa.json", "actual.json", "index.html"], f"web: {os.listdir(web)}")
os.environ.pop("FACTORY_VIVO_DIR")
os.environ["FACTORY_FAKE"] = "x"
ok(vivo.destino() is None, "en pruebas publicaria en el dashboard real")

# 5 · T1 Alto #2 (SEC-PROPOSED-lyai-factory-scrub-incompleto-json-jwt-pem-prefijos):
# Todos estos formatos de secretos deben quedar enmascarados por vivo.scrub() y entrada.scrub()
muestras_secretos = [
    ('{"api_key": "secreto1234567890"}', "secreto1234567890"),
    ("DB_PASSWORD=miclavesecreta99", "miclavesecreta99"),
    ("GEMINI_API_KEY=AIzaSyDummyKeyValue1234567890123456789", "AIzaSyDummyKeyValue1234567890123456789"),
    ("token github ghp_1234567890abcdefghijklmnopqrstuvwxyzABCD", "ghp_1234567890abcdefghijklmnopqrstuvwxyzABCD"),
    ("slack xoxb-123456789012-123456789012-abcdef1234567890abcdef", "xoxb-123456789012"),
    ("jwt eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c", "eyJzdWIiOiIxMjM0NTY3ODkwIn0"),
    ("-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA1234567890\n-----END RSA PRIVATE KEY-----", "MIIEowIBAAKCAQEA1234567890"),
    ("mysql://admin:superpass123@db.internal:3306/prod", "superpass123"),
]
for muestra, aguja in muestras_secretos:
    limpio = vivo.scrub(muestra)
    ok(aguja not in limpio, f"Alto #2 vivo.scrub no tapo {aguja!r} -> {limpio!r}")

# 6 · T1 Alto #3 (SEC-PROPOSED-lyai-factory-verificador-docker-con-red-y-symlinks):
wt_root = os.path.join(tmp, "wt_test")
wt_dir = os.path.join(wt_root, "backend")
os.makedirs(wt_dir)
enlace_malo = os.path.join(wt_dir, "escape_link")
os.symlink("/etc/hosts", enlace_malo)
rechazado_wt = False
try:
    verificador.validar_ruta_wt(wt_root, wt_dir)
except ValueError as e:
    rechazado_wt = "symlink" in str(e)
ok(rechazado_wt, "Alto #3 verificador debio rechazar symlink externo")

# 7 · T1 Alto #4 (SEC-PROPOSED-lyai-factory-solo-worktree-evadible-git-c-python):
_sw = importlib.util.spec_from_file_location("sw", os.path.join(NUCLEO, "hooks", "solo-worktree.py"))
sw = importlib.util.module_from_spec(_sw)
_sw.loader.exec_module(sw)
for cmd_malo in (
    "git -c http.extraHeader=x push origin HEAD:main",
    "git -C /tmp merge origin/main",
    "echo $(id)",
    "nc 127.0.0.1 8080",
    "python3 -c 'import subprocess; subprocess.run([\"id\"])'",
):
    permitido, _ = sw.verificar_evento({"tool_name": "Bash", "tool_input": {"command": cmd_malo}}, tmp)
    ok(not permitido, f"Alto #4 solo-worktree debio bloquear: {cmd_malo}")

# 8 · Ejecuciones caidas (INTERRUMPIDA / cerrojo libre vs mantenido) y ficheros tocados
import fcntl
import subprocess

run_caida = os.path.join(tmp, "runs", "20261115-095112-d62d3ae495a7")
os.makedirs(run_caida, exist_ok=True)
tid_caida = "20261115-095112-d62d3ae495a7"
huella_caida = "d62d3ae495a7"
t_caida = time.time()
with open(os.path.join(run_caida, "rastro.jsonl"), "w") as f:
    f.write(json.dumps({"t": t_caida, "paso": "inicio", "proyecto": "lyai-factory", "spec": huella_caida, "tarea": tid_caida, "titulo": "Caida test"}) + "\n")
    f.write(json.dumps({"t": t_caida + 1, "paso": "empieza", "que": "builder", "ronda": 1}) + "\n")

lock_caida = os.path.join(tmp, f"lock-lyai-factory-{huella_caida}")
with open(lock_caida, "w") as f:
    f.write("")

# 8.1: Cerrojo libre -> nadie lo mantiene -> INTERRUMPIDA y en_curso = False
f_libre = vivo.foto(run_caida)
ok(not f_libre["en_curso"], f"cerrojo libre debio dar en_curso=False: {f_libre['en_curso']}")
ok(f_libre["estado"] == "INTERRUMPIDA", f"cerrojo libre debio dar estado=INTERRUMPIDA: {f_libre['estado']}")

# 8.2: Cerrojo mantenido (LOCK_EX) -> EN CURSO y en_curso = True
fd_lock = open(lock_caida, "w")
fcntl.flock(fd_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
f_mantenido = vivo.foto(run_caida)
ok(f_mantenido["en_curso"], f"cerrojo mantenido debio dar en_curso=True: {f_mantenido['en_curso']}")
ok(f_mantenido["estado"] == "EN CURSO", f"cerrojo mantenido debio dar estado=EN CURSO: {f_mantenido['estado']}")
fcntl.flock(fd_lock, fcntl.LOCK_UN)
fd_lock.close()

# 8.3: Sin cerrojo -> conserva comportamiento anterior (regla de la hora: en_curso=True, EN CURSO)
os.remove(lock_caida)
f_sin_cerrojo = vivo.foto(run_caida)
ok(f_sin_cerrojo["en_curso"], f"sin cerrojo reciente debio dar en_curso=True: {f_sin_cerrojo['en_curso']}")
ok(f_sin_cerrojo["estado"] == "EN CURSO", f"sin cerrojo debio dar estado=EN CURSO: {f_sin_cerrojo['estado']}")

# 8.4: Ficheros tocados en paso en marcha
wt_caida = os.path.join(tmp, "worktrees", tid_caida)
os.makedirs(wt_caida, exist_ok=True)
subprocess.run(["git", "init", "-q", wt_caida], check=True)
subprocess.run(["git", "-C", wt_caida, "config", "user.name", "test"], check=True)
subprocess.run(["git", "-C", wt_caida, "config", "user.email", "test@test.com"], check=True)
subprocess.run(["git", "-C", wt_caida, "commit", "-q", "--allow-empty", "-m", "init"], check=True)
with open(os.path.join(wt_caida, "archivo_modificado.py"), "w") as f:
    f.write("print('modificado')\n")

f_ficheros = vivo.foto(run_caida)
paso_run = next((p for p in f_ficheros["pasos"] if p["rol"] == "builder"), None)
ok(paso_run is not None, "no se encontro paso builder en ejecucion")
if paso_run:
    ok("ficheros" in paso_run, f"paso en marcha no tiene campo 'ficheros': {paso_run.keys()}")
    ok("archivo_modificado.py" in paso_run.get("ficheros", []), f"archivo_modificado.py no esta en ficheros: {paso_run.get('ficheros')}")

total_tests = 15 + 7
print(f"{total_tests - len(fallos)}/{total_tests} {'OK' if not fallos else 'FALLOS'} {fallos}")
sys.exit(1 if fallos else 0)
