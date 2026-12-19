#!/usr/bin/env python3
"""eval_revisores · mide si los revisores cazan fallos sembrados (t-6dff1b4370, 2026-11-26).

Cada caso de tests/evals/revisores/*.json trae {id, rol, spec, diff, debe}. debe=True: hay un fallo sembrado y
el revisor tiene que devolver `rechazado`. debe=False: diff limpio (control de falsas alarmas).
Llama a orquestar.revisor() de verdad (motor y cascada reales). `blocked` cuenta como «sin veredicto», no como acierto.
Salida: tabla por rol (recall, falsas alarmas, sin veredicto) en <state>/eval-revisores.json y por stdout.
Uso: eval_revisores.py [--rol codigo] [--perfil ligero|estandar|sensible|blindado]
Coste: plan mensual (agy/Claude), sin pago por uso; ~9 llamadas por pasada.
"""
import argparse
import glob
import json
import os
import shutil
import sys
import tempfile
import time

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import dimensionar  # noqa: E402
import orquestar as O  # noqa: E402

CASOS = os.path.join(F, "..", "tests", "evals", "revisores")


def correr(rol_filtro=None, perfil=None):
    res = []
    for p in sorted(glob.glob(os.path.join(CASOS, "*.json"))):
        c = json.load(open(p, encoding="utf8"))
        if rol_filtro and c["rol"] != rol_filtro:
            continue
        O.PERFIL.clear()
        pf = dimensionar.perfil(c["spec"], c["diff"], modo="blindado" if perfil == "blindado" else None)
        if perfil and perfil != "blindado":
            pf["perfil"], pf["esfuerzo"] = perfil, dimensionar.ESFUERZO[perfil]
        O.PERFIL.update(pf)
        os.environ["FACTORY_ESFUERZO_REVISOR"] = dimensionar.esfuerzo(pf, "revisor")
        run = tempfile.mkdtemp(prefix="eval-rev-")
        dpath = os.path.join(run, "r1.diff")
        open(dpath, "w").write(c["diff"])
        t0 = time.time()
        v = O.revisor(c["rol"], c["spec"], dpath, run, run, 1)
        st = v.get("status")
        r = {"id": c["id"], "rol": c["rol"], "debe": c["debe"], "status": st, "s": round(time.time() - t0, 1),
             "perfil": O.PERFIL.get("perfil"), "acierto": (st == "rechazado") == c["debe"] if st != "blocked" else None,
             "incidencias": (v.get("incidencias") or [])[:2]}
        print(json.dumps(r, ensure_ascii=False), flush=True)
        res.append(r)
        shutil.rmtree(run, ignore_errors=True)
    O.PERFIL.clear()
    return res


def resumen(res):
    out = {}
    for rol in sorted({r["rol"] for r in res}):
        rs = [r for r in res if r["rol"] == rol]
        malos = [r for r in rs if r["debe"]]
        limpios = [r for r in rs if not r["debe"]]
        out[rol] = {
            "cazados": f"{sum(r['status'] == 'rechazado' for r in malos)}/{len(malos)}",
            "falsas_alarmas": f"{sum(r['status'] == 'rechazado' for r in limpios)}/{len(limpios)}",
            "sin_veredicto": sum(r["status"] == "blocked" for r in rs),
            "s_medio": round(sum(r["s"] for r in rs) / len(rs), 1),
        }
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rol")
    ap.add_argument("--perfil")
    a = ap.parse_args()
    res = correr(a.rol, a.perfil)
    rs = resumen(res)
    print(json.dumps(rs, ensure_ascii=False, indent=1))
    dst = os.path.join(O.STATE, "eval-revisores.json")
    try:
        hist = json.load(open(dst)) if os.path.exists(dst) else []
    except ValueError:
        hist = []
    hist.append({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "perfil": a.perfil, "resumen": rs, "casos": res})
    with open(dst, "w") as f:
        json.dump(hist[-50:], f, ensure_ascii=False, indent=1)
