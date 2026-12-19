#!/usr/bin/env python3
"""--reanudar: sin ejecucion previa avisa; tras EN_ESPERA_INFRA reanuda la MISMA ejecucion (mismo run dir) y llega a
Tu OK; una ejecucion ya terminada no se reanuda; --reanudar y --run-dir son excluyentes. main nunca cambia."""
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NUCLEO = os.path.join(RAIZ, "nucleo")
SPEC = os.path.join(RAIZ, "tests/fixture-spec.md")
FAKE = r'''#!/bin/bash
rol=$1; sal=$2; ok='{"status":"aprobado","hallazgos":[],"evidencia":[{"prueba":"p","resultado":"r"}],"sin_comprobar":[],"fuera_de_alcance":[],"incidencias":[]}'
if [ "$rol" = builder ]; then n=$(ls | grep -c obra); echo $n > obra-$n.txt; git add obra-$n.txt; git commit -qm obra; echo '{"status":"hecho","evidencia":[]}' > "$sal"; exit; fi
case "$MODO:$rol" in
 mudo:codigo) : > "$sal";;
 *) echo "$ok" > "$sal";;
esac
'''
mal = []
with tempfile.TemporaryDirectory() as t:
    repo = t + "/repo"; os.makedirs(repo)
    for c in (["init", "-q", "-b", "main"], ["config", "user.email", "t@t"], ["config", "user.name", "t"], ["commit", "-q", "--allow-empty", "-m", "b"]):
        subprocess.run(["git", "-C", repo, *c], check=True)
    fk = t + "/fake.sh"; open(fk, "w").write(FAKE); os.chmod(fk, 0o755)
    st = t + "/st"; os.makedirs(st)
    vf = t + "/veto.json"; json.dump({"active": False}, open(vf, "w"))

    def corre(modo, *extra):
        e = {**os.environ, "FACTORY_FAKE": fk, "FACTORY_STATE": st, "FACTORY_REPO": repo, "MODO": modo,
             "AURELIUS_VETO_FILE": vf, "FACTORY_TOPE_DIA": "5"}
        r = subprocess.run([sys.executable, NUCLEO + "/orquestar.py", SPEC, "--aprobada-por", "Ignacio", *extra], env=e, text=True, capture_output=True)
        return r.stdout + r.stderr

    o = corre("ok", "--reanudar")
    if "no hay ejecuciones previas" not in o: mal.append(("sin previa", o[-300:]))
    o = corre("mudo")
    if "EN_ESPERA_INFRA" not in o: mal.append(("mudo", o[-300:]))
    runs = os.listdir(st + "/runs")
    o = corre("ok", "--reanudar")
    if "ESPERANDO_A_IGNACIO" not in o or "reanudando" not in o: mal.append(("reanuda", o[-300:]))
    if os.listdir(st + "/runs") != runs: mal.append(("mismo run dir", runs, os.listdir(st + "/runs")))
    o = corre("ok", "--reanudar")
    if "ya termino" not in o: mal.append(("terminada", o[-300:]))
    o = corre("ok", "--reanudar", "--run-dir", t)
    if "excluyentes" not in o: mal.append(("excluyentes", o[-300:]))
    main = subprocess.run(["git", "-C", repo, "rev-list", "--count", "main"], text=True, capture_output=True).stdout.strip()
    if main != "1": mal.append(("main cambio", main))
print("5/5" if not mal else mal); sys.exit(1 if mal else 0)
