#!/usr/bin/env python3
"""Orquestador con ejecutores falsos: 4/4 espera a Ignacio; rechazo y vuelta; 2 vueltas escala; revisor mudo deja la tarea en espera (infraestructura, no objecion); STOP y veto paran; otro aprobador no arranca. main nunca cambia."""
import json, os, subprocess, sys, tempfile
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NUCLEO = os.path.join(RAIZ, "nucleo")
SPEC = os.environ.get("SPEC") or os.path.join(RAIZ, "tests/fixture-spec.md")
FAKE = r'''#!/bin/bash
rol=$1; sal=$2; ok='{"status":"aprobado","hallazgos":[],"evidencia":[{"prueba":"p","resultado":"r"}],"sin_comprobar":[],"fuera_de_alcance":[],"incidencias":[]}'
no='{"status":"rechazado","hallazgos":[{"bloquea":true,"categoria":"correccion","prueba":"p","regla_brain":"b"}],"evidencia":[],"sin_comprobar":[],"fuera_de_alcance":[],"incidencias":[]}'
if [ "$rol" = builder ]; then n=$(ls | grep -c obra); echo $n > obra-$n.txt; git add obra-$n.txt; git commit -qm obra; echo '{"status":"hecho","evidencia":[]}' > "$sal"; exit; fi
case "$MODO:$rol" in
 rechazaSiempre:codigo) echo "$no" > "$sal";;
 mudo:codigo) : > "$sal";;
 unaVuelta:codigo) if [ "$(ls | grep -c obra)" -ge 2 ]; then echo "$ok" > "$sal"; else echo "$no" > "$sal"; fi;;
 *) echo "$ok" > "$sal";;
esac
'''
def corre(modo, stop=False, veto=False, quien="Ignacio"):
    with tempfile.TemporaryDirectory() as t:
        repo = t + "/repo"; os.makedirs(repo)
        for c in (["init", "-q", "-b", "main"], ["config", "user.email", "t@t"], ["config", "user.name", "t"], ["commit", "-q", "--allow-empty", "-m", "b"]):
            subprocess.run(["git", "-C", repo, *c], check=True)
        fk = t + "/fake.sh"; open(fk, "w").write(FAKE); os.chmod(fk, 0o755)
        st = t + "/st"; os.makedirs(st)
        if stop: open(st + "/STOP", "w").close()
        vf = t + "/veto.json"; json.dump({"active": veto}, open(vf, "w"))
        e = {**os.environ, "FACTORY_FAKE": fk, "FACTORY_STATE": st, "FACTORY_REPO": repo, "MODO": modo, "AURELIUS_VETO_FILE": vf}
        r = subprocess.run([sys.executable, NUCLEO + "/orquestar.py", SPEC, "--aprobada-por", quien], env=e, text=True, capture_output=True)
        main = subprocess.run(["git", "-C", repo, "rev-list", "--count", "main"], text=True, capture_output=True).stdout.strip()
        return r.stdout + r.stderr, main
os.environ["FACTORY_TOPE_DIA"] = "0"
o, _ = corre("ok")
if "tope diario" not in o: print("MAL tope", o[:200]); sys.exit(1)
os.environ["FACTORY_TOPE_DIA"] = "5"
C = [("ok", {}, "ESPERANDO_A_IGNACIO"), ("unaVuelta", {}, "ESPERANDO_A_IGNACIO"), ("rechazaSiempre", {}, "ESCALADO"), ("mudo", {}, "EN_ESPERA_INFRA"), ("ok", {"stop": True}, "PARADO"), ("ok", {"veto": True}, "PARADO"), ("ok", {"quien": "Claude"}, "solo Ignacio")]
mal = []
for m, k, esp in C:
    o, main = corre(m, **k)
    if esp not in o or main != "1": mal.append((m, k, o[:300], main))
print(f"{len(C)-len(mal)}/{len(C)}", mal); sys.exit(1 if mal else 0)
