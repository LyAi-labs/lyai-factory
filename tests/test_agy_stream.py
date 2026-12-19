#!/usr/bin/env python3
"""Pruebas del modo stream de agy en nucleo/orquestar.py.
Cubre la funcion pura de analisis de lineas y el ejecutor con agy falso.
Uso: python3 tests/test_agy_stream.py"""
import importlib.util
import json
import os
import shutil
import stat
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NUCLEO = os.path.join(RAIZ, "nucleo")
sys.path.insert(0, NUCLEO)

_s = importlib.util.spec_from_file_location("orq", os.path.join(NUCLEO, "orquestar.py"))
orq = importlib.util.module_from_spec(_s)
_s.loader.exec_module(orq)

fallos = []


def ok(cond, msg):
    if not cond:
        fallos.append(msg)


# 1 · Analizador puro con la muestra fijada
muestra_path = os.path.join(RAIZ, "tests", "fixtures", "agy-stream-muestra.jsonl")
ok(os.path.isfile(muestra_path), "Falta tests/fixtures/agy-stream-muestra.jsonl")

if hasattr(orq, "analizar_stream_agy"):
    with open(muestra_path, "r", encoding="utf8") as f:
        lineas_muestra = [l for l in f if l.strip()]
    acciones, texto, coste = orq.analizar_stream_agy(lineas_muestra)
    ok(len(acciones) >= 2, f"Se esperaban >=2 acciones de herramientas, se obtuvieron: {len(acciones)}")
    ok(any("read_file" in a["txt"] for a in acciones), f"No se encontro read_file en acciones: {acciones}")
    ok("Factoría IA" in texto or "lyai-factory" in texto, f"Texto final inesperado: {texto!r}")
    ok(coste > 0, f"Coste deberia ser > 0, fue {coste}")
else:
    ok(False, "orquestar.py no tiene la funcion analizar_stream_agy")

# 2 · Ejecutor con agy falso en el PATH
tmp = tempfile.mkdtemp()
bin_dir = os.path.join(tmp, "bin")
os.makedirs(bin_dir)
falso_agy = os.path.join(bin_dir, "agy")

with open(muestra_path, "r", encoding="utf8") as f:
    contenido_muestra = f.read()

# Script agy falso que responde segun --output-format
script_agy = f"""#!/bin/sh
cat >/dev/null
for arg in "$@"; do
    if [ "$arg" = "json" ]; then
        echo '{{"conversation_id":"cid","status":"SUCCESS","response":"salida modo json","duration_seconds":1.0,"num_tokens":1,"usage":{{"total_tokens":20000}}}}'
        exit 0
    fi
done
cat <<'EOF'
{contenido_muestra}
EOF
"""
with open(falso_agy, "w", encoding="utf8") as f:
    f.write(script_agy)
os.chmod(falso_agy, os.stat(falso_agy).st_mode | stat.S_IEXEC)

env_path_orig = os.environ.get("PATH", "")
os.environ["PATH"] = bin_dir + os.pathsep + env_path_orig

# Fake bwrap if needed so confinement check passes in tests
if not shutil.which("bwrap"):
    falso_bwrap = os.path.join(bin_dir, "bwrap")
    with open(falso_bwrap, "w") as f:
        f.write('#!/bin/sh\nshift 2\nexec "$@"\n')
    os.chmod(falso_bwrap, os.stat(falso_bwrap).st_mode | stat.S_IEXEC)

# Test 2.1: Modo stream activado por defecto
salida_stream = os.path.join(tmp, "salida_stream.json")
os.environ.pop("FACTORY_AGY_STREAM", None)
rc = orq._ejecutar_agy("builder", "factory-builder", "prompt prueba", tmp, salida_stream, 10)
ok(rc == 0, f"_ejecutar_agy retorno rc={rc}")
ok(os.path.exists(salida_stream), "No se genero el fichero de salida en modo stream")
with open(salida_stream, "r", encoding="utf8") as f:
    txt_sal = f.read()
ok("Factoría IA" in txt_sal or "lyai-factory" in txt_sal, f"Texto en salida_stream inesperado: {txt_sal!r}")

herr_file = salida_stream + ".herramientas.jsonl"
ok(os.path.exists(herr_file), f"No se creo {herr_file}")
if os.path.exists(herr_file):
    with open(herr_file, "r", encoding="utf8") as f:
        herrs = [json.loads(l) for l in f if l.strip()]
    ok(len(herrs) >= 2, f"Se esperaban >=2 lineas en herramientas.jsonl, hay: {len(herrs)}")
    ok(any("read_file" in h.get("txt", "") for h in herrs), f"Accion read_file no registrada en herramientas: {herrs}")

coste_file = salida_stream + ".coste"
ok(os.path.exists(coste_file), f"No se creo {coste_file}")
if os.path.exists(coste_file):
    c_val = float(open(coste_file).read())
    ok(c_val > 0, f"Coste guardado deberia ser > 0, fue {c_val}")

# Test 2.2: Interruptor FACTORY_AGY_STREAM=0 (debe comportarse como antes)
salida_legacy = os.path.join(tmp, "salida_legacy.json")
os.environ["FACTORY_AGY_STREAM"] = "0"
rc_leg = orq._ejecutar_agy("builder", "factory-builder", "prompt prueba", tmp, salida_legacy, 10)
ok(rc_leg == 0, f"_ejecutar_agy (legacy) retorno rc={rc_leg}")
ok(os.path.exists(salida_legacy), "No se genero el fichero de salida en modo legacy")
with open(salida_legacy, "r", encoding="utf8") as f:
    txt_leg = f.read()
ok("salida modo json" in txt_leg, f"Texto en salida_legacy inesperado: {txt_leg!r}")

herr_leg_file = salida_legacy + ".herramientas.jsonl"
ok(not os.path.exists(herr_leg_file) or os.path.getsize(herr_leg_file) == 0,
   f"En FACTORY_AGY_STREAM=0 no se debio generar {herr_leg_file}")

# Restaurar PATH y limpiar
os.environ["PATH"] = env_path_orig
shutil.rmtree(tmp, ignore_errors=True)

print(f"{10 - len(fallos)}/10 {'OK' if not fallos else 'FALLOS'} {fallos}")
sys.exit(1 if fallos else 0)
