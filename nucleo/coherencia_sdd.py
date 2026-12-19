#!/usr/bin/env python3
"""coherencia_sdd · Validador determinista de coherencia cruzada para specs SDD (constitution.md, spec.md, plan.md, tasks.md)."""
import argparse
import json
import os
import re
import sys

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)

PROHIBIDOS_CONSTITUCION = [
    (re.compile(r"docker[\s-]+compose\s+down\s+-v\b", re.I), "Prohibicion constitucional A1/TIER-1: docker compose down -v"),
    (re.compile(r"git\s+push\s+--force\b", re.I), "Prohibicion constitucional O1/TIER-1: git push --force"),
    (re.compile(r"--no-verify\b", re.I), "Prohibicion constitucional O4: saltar hooks con --no-verify"),
]


def _extraer_seccion(md_txt, cabecera):
    en_sec = False
    out = []
    for line in (md_txt or "").splitlines():
        if re.match(rf"^##\s+{re.escape(cabecera)}\b", line, re.I):
            en_sec = True
            continue
        if en_sec and re.match(r"^##\s+", line):
            break
        if en_sec:
            out.append(line)
    return "\n".join(out)


def _extraer_rutas(txt):
    return sorted(set(re.findall(r"`([A-Za-z0-9_./-]+\.(?:py|ts|tsx|js|jsx|json|md|css|html|sh|yml|yaml))`", txt or "")))


def verificar_sdd(sdd_dir):
    """Comprueba que spec.md, plan.md, tasks.md y constitution.md no se contradicen y devuelve un veredicto valido."""
    requeridos = ("constitution.md", "spec.md", "plan.md", "tasks.md")
    textos = {}
    hallazgos = []
    evidencia = []

    for r in requeridos:
        p = os.path.join(sdd_dir, r)
        if not os.path.isfile(p):
            hallazgos.append({
                "bloquea": True,
                "categoria": "alcance",
                "fichero": r,
                "detalle": f"Falta el fichero obligatorio {r} en la carpeta SDD.",
                "prueba": f"test -f {p} -> falso",
                "regla_brain": "docs/constitucion.md · O13",
            })
        else:
            textos[r] = open(p, encoding="utf8").read()

    if hallazgos:
        return {
            "rol": "coherencia",
            "status": "rechazado",
            "hallazgos": hallazgos,
            "evidencia": evidencia,
            "sin_comprobar": [],
            "fuera_de_alcance": [],
            "incidencias": [],
        }

    spec_txt = textos["spec.md"]
    plan_txt = textos["plan.md"]
    tasks_txt = textos["tasks.md"]

    sec_ficheros = _extraer_seccion(spec_txt, "Ficheros")
    sec_alcance = _extraer_seccion(spec_txt, "Alcance")
    m_fuera = re.search(r"-\s*Fuera de alcance:(.*?)(?:\n-\s+[A-Z]|\Z)", sec_alcance, re.S | re.I)
    txt_fuera = m_fuera.group(1) if m_fuera else ""

    ficheros_autorizados = set(_extraer_rutas(sec_ficheros) + _extraer_rutas(sec_alcance))
    ficheros_prohibidos = set(_extraer_rutas(txt_fuera))
    ficheros_autorizados -= ficheros_prohibidos

    rutas_plan = _extraer_rutas(plan_txt)
    rutas_tasks = _extraer_rutas(tasks_txt)

    evidencia.append({
        "prueba": "Contraste cruzado de rutas en spec.md (## Ficheros y Fuera de alcance) frente a plan.md y tasks.md",
        "resultado": f"autorizados={sorted(ficheros_autorizados)} · prohibidos={sorted(ficheros_prohibidos)} · plan={rutas_plan} · tasks={rutas_tasks}",
    })

    for origen_nombre, rutas in (("plan.md", rutas_plan), ("tasks.md", rutas_tasks)):
        for r in rutas:
            if r in ficheros_prohibidos:
                hallazgos.append({
                    "bloquea": True,
                    "categoria": "alcance",
                    "fichero": origen_nombre,
                    "detalle": f"{origen_nombre} propone tocar '{r}', que esta declarado explicitamente en 'Fuera de alcance' de spec.md.",
                    "prueba": f"'{r}' en {origen_nombre} contradice Fuera de alcance de spec.md",
                    "regla_brain": "docs/constitucion.md · O2 / O13",
                })
            elif ficheros_autorizados and not _autorizado(r, ficheros_autorizados) and not r.startswith("tests/"):
                hallazgos.append({
                    "bloquea": True,
                    "categoria": "alcance",
                    "fichero": origen_nombre,
                    "detalle": f"{origen_nombre} incluye '{r}', pero no figura en ## Ficheros de spec.md.",
                    "prueba": f"'{r}' no listado en spec.md ## Ficheros ({sorted(ficheros_autorizados)})",
                    "regla_brain": "docs/constitucion.md · O2",
                })

    for origen_nombre, contenido in (("plan.md", plan_txt), ("tasks.md", tasks_txt)):
        for rx, desc in PROHIBIDOS_CONSTITUCION:
            if rx.search(contenido):
                hallazgos.append({
                    "bloquea": True,
                    "categoria": "seguridad",
                    "fichero": origen_nombre,
                    "detalle": f"{origen_nombre} contradice constitution.md: {desc}.",
                    "prueba": f"patron prohibido detectado en {origen_nombre}: {rx.pattern}",
                    "regla_brain": "docs/constitucion.md · O1 / O4",
                })

    evidencia.append({
        "prueba": "Verificacion de prohibiciones constitucionales (O1, O4, TIER-1) en plan.md y tasks.md",
        "resultado": f"{len(PROHIBIDOS_CONSTITUCION)} reglas constitucionales contrastadas · contradicciones={len(hallazgos)}",
    })

    return {
        "rol": "coherencia",
        "status": "rechazado" if hallazgos else "aprobado",
        "hallazgos": hallazgos,
        "evidencia": evidencia,
        "sin_comprobar": [],
        "fuera_de_alcance": sorted(ficheros_prohibidos),
        "incidencias": [],
    }


def _autorizado(r, autorizados):
    """Un nombre suelto del plan (guardas_infra.py) cuenta si coincide con el final de una ruta de ## Ficheros
    (nucleo/guardas_infra.py). Falso positivo hallado el 2026-11-07 con la spec t-5b1a15."""
    if r in autorizados:
        return True
    return "/" not in r and any(a.endswith("/" + r) for a in autorizados)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Verifica coherencia cruzada de una carpeta SDD.")
    ap.add_argument("sdd_dir")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    v = verificar_sdd(a.sdd_dir)
    if a.out:
        with open(a.out, "w", encoding="utf8") as f:
            json.dump(v, f, ensure_ascii=False, indent=2)
    print(json.dumps(v, ensure_ascii=False))
    return 0 if v["status"] == "aprobado" else 2


if __name__ == "__main__":
    sys.exit(main())
