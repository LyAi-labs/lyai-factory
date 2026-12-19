#!/usr/bin/env python3
"""Fabrica · nodo MEJORA CONTINUA.
Agregador semanal de metricas y propuestas a partir de aprendizaje.jsonl,
conversacion.jsonl, runs e incidencias.
Detecta patrones con 3+ repeticiones para proponer tests, reglas o tareas,
sin auto-aplicar cambios en codigo ni repositorios."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import glob
import json
import os
import re
import subprocess
import sys
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "nucleo"))
import entrada as E  # noqa: E402


def scrub_obj(obj):
    if isinstance(obj, str):
        return E.scrub(obj)
    if isinstance(obj, list):
        return [scrub_obj(x) for x in obj]
    if isinstance(obj, dict):
        return {k: scrub_obj(v) for k, v in obj.items()}
    return obj


def parse_ts(val):
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        try:
            return time.mktime(time.strptime(val[:19], "%Y-%m-%dT%H:%M:%S"))
        except Exception:
            pass
    return 0.0


def calcular_tendencia(actual, anterior):
    if actual > anterior + 1e-6:
        return "sube"
    if actual < anterior - 1e-6:
        return "baja"
    return "igual"


_RX_INV = re.compile(
    r"\b(herramienta|bucle|hook|verificador|worktree|build/test|pytest|vitest|tsc|playwright|"
    r"git\s+(?:stash|push|commit)|salvaguarda|skill|frontmatter|factor[ií]a|bwrap|scrub|timeout)\b",
    re.I,
)
_VEREDICTOS_BLOQUEADOS = frozenset({"confounded", "no observed effect"})


def clasificar_dimension(patron):
    """Separacion ortogonal INV vs DOM (patron harness2):
    - INV: como trabaja el agente/harness (herramientas, bucles, hooks, verificacion, git).
    - DOM: conocimiento/reglas del dominio del proyecto (negocio, UX, servicios, contratos).
    """
    dim = str((patron or {}).get("dimension") or "").strip().upper()
    if dim not in ("INV", "DOM"):
        tipo = str((patron or {}).get("tipo") or "").lower()
        texto = f"{(patron or {}).get('titulo', '')} {(patron or {}).get('detalle', '')}"
        if tipo == "test" or _RX_INV.search(texto):
            dim = "INV"
        else:
            dim = "DOM"
    destino = (patron or {}).get("destino_sugerido") or (
        "harness_factoria" if dim == "INV" else "skill_o_claude_proyecto"
    )
    return dim, destino


def generar_propuestas(patrones):
    if not patrones:
        return []
    propuestas = []
    for pat in patrones:
        rep = pat.get("repeticiones", 0)
        if rep < 3:
            continue
        tipo = pat.get("tipo", "tarea")
        dim, destino = clasificar_dimension(pat)
        propuestas.append({
            "tipo": tipo,
            "dimension": dim,
            "destino_sugerido": destino,
            "titulo": E.scrub(pat.get("titulo", "")),
            "repeticiones": rep,
            "auto_aplicar": False,
            "detalle": E.scrub(pat.get("detalle", "")),
        })
    return propuestas


def analizar_semana(state_dir, slug="lyai-factory", ahora=None, runner=None):
    ahora = float(ahora) if ahora is not None else time.time()
    runner = runner or (lambda cmd, timeout=600: subprocess.run(cmd, capture_output=True, text=True, timeout=timeout))

    t_actual = ahora - 7 * 86400
    t_anterior = ahora - 14 * 86400

    # 1. Runs (coste, retrabajos, horas hasta Tu OK, tasa rechazo, incidencias)
    runs_dir = os.path.join(state_dir, "runs")
    act_runs = []
    ant_runs = []
    todas_incidencias = []

    if os.path.isdir(runs_dir):
        for d in sorted(glob.glob(os.path.join(runs_dir, "*"))):
            rastro_p = os.path.join(d, "rastro.jsonl")
            if not os.path.isfile(rastro_p):
                continue
            evs = []
            try:
                for line in open(rastro_p, encoding="utf8"):
                    line = line.strip()
                    if line:
                        evs.append(json.loads(line))
            except Exception:
                continue
            if not evs:
                continue
            t0 = parse_ts(evs[0].get("t"))
            fin = next((x for x in reversed(evs) if x.get("paso") == "fin"), {})
            dur = (parse_ts(fin.get("t")) - t0) if fin.get("t") else 0.0
            final_st = fin.get("estado", "")
            incids = fin.get("incidencias", [])
            for inc in incids:
                todas_incidencias.append(inc)

            coste = 0.0
            rondas = 0
            rechazos = 0
            aprobados = 0
            for ev in evs:
                if ev.get("paso") == "builder":
                    coste += float(ev.get("coste_usd", 0.0))
                    ronda = int(ev.get("ronda", 1))
                    if ronda > rondas:
                        rondas = ronda
                elif ev.get("paso") == "revisor":
                    st = ev.get("status")
                    if st == "rechazado":
                        rechazos += 1
                    elif st == "aprobado":
                        aprobados += 1

            run_data = {
                "t0": t0,
                "coste": coste,
                "rondas": rondas,
                "retrabajos": max(0, rondas - 1),
                "rechazos": rechazos,
                "reviews": rechazos + aprobados,
                "estado_final": final_st,
                "dur": dur,
            }

            if t_actual <= t0 <= ahora:
                act_runs.append(run_data)
            elif t_anterior <= t0 < t_actual:
                ant_runs.append(run_data)

    coste_act = sum(r["coste"] for r in act_runs)
    coste_ant = sum(r["coste"] for r in ant_runs)

    retrabajos_act = (sum(r["retrabajos"] for r in act_runs) / len(act_runs)) if act_runs else 0.0
    retrabajos_ant = (sum(r["retrabajos"] for r in ant_runs) / len(ant_runs)) if ant_runs else 0.0

    ok_act = [r["dur"] for r in act_runs if r["estado_final"] == "ESPERANDO_A_IGNACIO"]
    ok_ant = [r["dur"] for r in ant_runs if r["estado_final"] == "ESPERANDO_A_IGNACIO"]
    horas_ok_act = (sum(ok_act) / len(ok_act) / 3600.0) if ok_act else 0.0
    horas_ok_ant = (sum(ok_ant) / len(ok_ant) / 3600.0) if ok_ant else 0.0

    revs_act = sum(r["reviews"] for r in act_runs)
    rechs_act = sum(r["rechazos"] for r in act_runs)
    tasa_rechazo_act = (rechs_act / revs_act) if revs_act else 0.0

    revs_ant = sum(r["reviews"] for r in ant_runs)
    rechs_ant = sum(r["rechazos"] for r in ant_runs)
    tasa_rechazo_ant = (rechs_ant / revs_ant) if revs_ant else 0.0

    # 2. Conversacion (correcciones por sesion)
    conv_p = os.path.join(state_dir, "conversacion.jsonl")
    act_corrs, act_ses = 0, set()
    ant_corrs, ant_ses = 0, set()
    corr_textos = []

    if os.path.isfile(conv_p):
        for line in open(conv_p, encoding="utf8"):
            line = line.strip()
            if not line:
                continue
            try:
                c = json.loads(line)
            except Exception:
                continue
            if c.get("autor") != "Ignacio":
                continue
            if slug and c.get("proyecto") and c.get("proyecto") != slug:
                continue
            t = parse_ts(c.get("ts"))
            ses = c.get("sesion") or "default"
            texto = c.get("texto", "")
            es_corr = E.clasificar_conversacion(texto) == "aprendizaje"
            if es_corr:
                corr_textos.append(texto)

            if t_actual <= t <= ahora:
                act_ses.add(ses)
                if es_corr:
                    act_corrs += 1
            elif t_anterior <= t < t_actual:
                ant_ses.add(ses)
                if es_corr:
                    ant_corrs += 1

    corrs_act = (act_corrs / len(act_ses)) if act_ses else 0.0
    corrs_ant = (ant_corrs / len(ant_ses)) if ant_ses else 0.0

    indicadores = {
        "coste_usd": {
            "actual": coste_act,
            "anterior": coste_ant,
            "tendencia": calcular_tendencia(coste_act, coste_ant),
        },
        "retrabajos_por_tarea": {
            "actual": retrabajos_act,
            "anterior": retrabajos_ant,
            "tendencia": calcular_tendencia(retrabajos_act, retrabajos_ant),
        },
        "horas_hasta_ok": {
            "actual": horas_ok_act,
            "anterior": horas_ok_ant,
            "tendencia": calcular_tendencia(horas_ok_act, horas_ok_ant),
        },
        "tasa_rechazo": {
            "actual": tasa_rechazo_act,
            "anterior": tasa_rechazo_ant,
            "tendencia": calcular_tendencia(tasa_rechazo_act, tasa_rechazo_ant),
        },
        "correcciones_por_sesion": {
            "actual": corrs_act,
            "anterior": corrs_ant,
            "tendencia": calcular_tendencia(corrs_act, corrs_ant),
        },
    }

    # 3. Deteccion de patrones (3+ repeticiones)
    patrones = []

    # a) Aprendizaje (patrones de test)
    apren_p = os.path.join(state_dir, "aprendizaje.jsonl")
    lecciones_map = {}
    if os.path.isfile(apren_p):
        for line in open(apren_p, encoding="utf8"):
            line = line.strip()
            if not line:
                continue
            try:
                a = json.loads(line)
            except Exception:
                continue
            if slug and a.get("project_id") and a.get("project_id") != slug:
                continue
            if a.get("no_entry") or str(a.get("verdict") or "").strip().lower() in _VEREDICTOS_BLOQUEADOS:
                continue
            for lec in a.get("lecciones", []):
                norm = re.sub(r"\(run\s*\d+\)", "", lec)
                norm = re.sub(r"\b\d+\b", "", norm)
                norm = E.scrub(norm).strip()
                lecciones_map.setdefault(norm, {"count": 0, "sample": lec, "ficheros": a.get("ficheros", [])})
                lecciones_map[norm]["count"] += 1

    for norm, data in lecciones_map.items():
        if data["count"] >= 3:
            patrones.append({
                "tipo": "test",
                "titulo": f"Añadir prueba de salvaguarda: {norm[:120]}",
                "repeticiones": data["count"],
                "detalle": f"Repetido {data['count']} veces en verificador: {data['sample']}",
            })

    # b) Conversacion (patrones de regla)
    reglas_map = {}
    for txt in corr_textos:
        norm = re.sub(r"\b\d+\b", "", txt)
        norm = re.sub(r"^No,\s*otra\s*vez\s*mal:\s*", "", norm, flags=re.IGNORECASE)
        norm = re.sub(r"^No,\s*eso\s*esta\s*mal:\s*", "", norm, flags=re.IGNORECASE)
        norm = E.scrub(norm).strip()
        reglas_map.setdefault(norm, 0)
        reglas_map[norm] += 1

    for norm, count in reglas_map.items():
        if count >= 3:
            patrones.append({
                "tipo": "regla",
                "titulo": f"Regla propuesta: {norm[:120]}",
                "repeticiones": count,
                "detalle": f"Detectada corrección recurrente ({count} veces)",
            })

    # c) Incidencias (patrones de tarea)
    incid_map = {}
    for inc in todas_incidencias:
        norm = E.scrub(inc).strip()
        incid_map.setdefault(norm, 0)
        incid_map[norm] += 1

    for norm, count in incid_map.items():
        if count >= 3:
            patrones.append({
                "tipo": "tarea",
                "titulo": f"Resolver fallo recurrente: {norm[:120]}",
                "repeticiones": count,
                "detalle": f"Fallo en {count} ejecuciones",
            })

    # d) Trazas de sesiones (nucleo/trazas.py --guardar <state_dir>), t-f442d1931b
    trazas_p = os.path.join(state_dir, "trazas.json")
    if os.path.isfile(trazas_p):
        try:
            patrones.extend(json.load(open(trazas_p, encoding="utf8")).get("patrones", []))
        except Exception:
            pass

    propuestas = generar_propuestas(patrones)

    informe = {
        "slug": slug,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ahora)),
        "indicadores": indicadores,
        "propuestas": propuestas,
    }

    if slug == "lyai-factory":
        bench_script = os.path.join(RAIZ, "nucleo", "benchmark.py")
        res = runner(["python3", bench_script])
        informe["benchmark"] = {
            "ok": (res.returncode == 0),
            "salida": E.scrub((res.stdout or res.stderr or "")[:400]),
        }

    return scrub_obj(informe)


def resumen_markdown(informe):
    inf = scrub_obj(informe)
    ind = inf.get("indicadores", {})
    props = inf.get("propuestas", [])

    lineas = [
        f"# Mejora continua · Informe semanal ({inf.get('slug')})",
        "",
        "## Indicadores de tendencia",
        "",
        "| Indicador | Actual | Anterior | Tendencia |",
        "| --- | --- | --- | --- |",
    ]
    for k, v in ind.items():
        lineas.append(f"| {k} | {v.get('actual')} | {v.get('anterior')} | {v.get('tendencia')} |")

    lineas.extend([
        "",
        "## Propuestas de mejora (sin auto-aplicación)",
        "",
    ])
    if not props:
        lineas.append("Sin propuestas en este ciclo.")
    else:
        for p in props:
            dim = p.get("dimension") or "DOM"
            dest = p.get("destino_sugerido") or ""
            suf = f" · destino: `{dest}`" if dest else ""
            lineas.append(f"- **[{p.get('tipo', '').upper()}·{dim}]** {p.get('titulo')} ({p.get('repeticiones')} repeticiones{suf})")
            if p.get("detalle"):
                lineas.append(f"  _{p.get('detalle')}_")

    return "\n".join(lineas) + "\n"


def guardar(informe, state_dir):
    R.dir_privado(state_dir)
    json_path = os.path.join(state_dir, "mejora_continua.json")
    md_path = os.path.join(state_dir, "mejora_continua.md")

    with open(json_path, "w", encoding="utf8") as f:
        json.dump(scrub_obj(informe), f, ensure_ascii=False, indent=2)

    with open(md_path, "w", encoding="utf8") as f:
        f.write(resumen_markdown(informe))

    return [json_path, md_path]
