#!/usr/bin/env python3
"""Fabrica · ANALIZADOR DE TRAZAS (harness engineering, tarea t-f442d1931b, 2026-11-20).

Lee las sesiones JSONL de Claude Code (~/.claude/projects/*/*.jsonl) de los ultimos N dias, sin
modelos ni coste, y detecta senales de fallo del harness:
  - herramientas que fallan (is_error) y cuales,
  - ficheros editados > UMBRAL veces en una misma sesion (bucles),
  - sesiones que editan codigo y terminan sin build/test (\"lo releo y lo doy por bueno\"),
Salida: informe markdown + trazas.json con `patrones` en el formato de mejora_continua.py
(tipo/titulo/repeticiones/detalle). Nunca aplica cambios.

Uso: trazas.py [--dias 7] [--proyecto <slug-dir>] [--json] [--guardar <dir>]
"""
import argparse
import collections
import glob
import json
import os
import re
import sys
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "nucleo"))
try:
    import entrada as E  # noqa: E402
    scrub = E.scrub
except Exception:  # pragma: no cover
    def scrub(t):
        return str(t)

PROYECTOS = os.path.expanduser("~/.claude/projects")
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
CODE_EXT = (".py", ".ts", ".tsx", ".js", ".jsx", ".sh", ".mjs", ".css", ".html")
VERIF_RX = re.compile(r"\b(pytest|npm (run )?(test|build|build:web)|tsc\b|jest|vitest|playwright|"
                      r"py_compile|bash -n|curl -s|desplegar-web\.sh|gradlew)", re.I)
UMBRAL_EDICIONES = 5


def analizar_sesion(path):
    usos = {}            # tool_use_id -> (name, input)
    errores = collections.Counter()
    ediciones = collections.Counter()
    edito_codigo = False
    verifico_despues = False
    ultimo_edit_idx = -1
    avisos = collections.Counter()
    idx = 0
    with open(path, encoding="utf8", errors="replace") as fh:
        for line in fh:
            try:
                ev = json.loads(line)
            except Exception:
                continue
            msg = ev.get("message") or {}
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            for c in content:
                if not isinstance(c, dict):
                    continue
                idx += 1
                if c.get("type") == "tool_use":
                    name, inp = c.get("name", "?"), c.get("input") or {}
                    usos[c.get("id")] = (name, inp)
                    if name in EDIT_TOOLS:
                        f = inp.get("file_path") or inp.get("notebook_path") or "?"
                        ediciones[f] += 1
                        if f.endswith(CODE_EXT):
                            edito_codigo = True
                            ultimo_edit_idx = idx
                            verifico_despues = False
                    elif name == "Bash" and VERIF_RX.search(inp.get("command", "")):
                        if idx > ultimo_edit_idx:
                            verifico_despues = True
                elif c.get("type") == "tool_result" and c.get("is_error"):
                    name = usos.get(c.get("tool_use_id"), ("?", {}))[0]
                    errores[name] += 1
    return {
        "errores": errores,
        "bucles": {f: n for f, n in ediciones.items() if n > UMBRAL_EDICIONES},
        "sin_verificar": edito_codigo and not verifico_despues,
        "avisos": avisos,
    }


def analizar(dias=7, proyecto=None, ahora=None):
    ahora = ahora or time.time()
    patron = os.path.join(PROYECTOS, proyecto or "*", "*.jsonl")
    sesiones = [p for p in glob.glob(patron) if os.path.getmtime(p) >= ahora - dias * 86400]
    err_tot = collections.Counter()
    bucles = []
    sin_verif = []
    avisos = collections.Counter()
    for p in sesiones:
        try:
            r = analizar_sesion(p)
        except OSError:
            continue
        err_tot.update(r["errores"])
        sid = os.path.basename(os.path.dirname(p)) + "/" + os.path.basename(p)[:8]
        for f, n in r["bucles"].items():
            bucles.append({"sesion": sid, "fichero": f, "ediciones": n})
        if r["sin_verificar"]:
            sin_verif.append(sid)
        avisos.update(r["avisos"])

    patrones = []
    for tool, n in err_tot.most_common():
        if n >= 3:
            patrones.append({"tipo": "tarea", "dimension": "INV", "destino_sugerido": "harness_factoria",
                             "titulo": f"Herramienta {tool} falla a menudo en sesiones",
                             "repeticiones": n, "detalle": f"{n} resultados is_error en {dias} días"})
    por_fichero = collections.Counter(b["fichero"] for b in bucles)
    for f, n in por_fichero.items():
        if n >= 3:
            patrones.append({"tipo": "regla", "dimension": "INV", "destino_sugerido": "harness_factoria",
                             "titulo": f"Bucle de ediciones recurrente en {f}",
                             "repeticiones": n, "detalle": f">{UMBRAL_EDICIONES} ediciones/sesión en {n} sesiones"})
    if len(sin_verif) >= 3:
        patrones.append({"tipo": "regla", "dimension": "INV", "destino_sugerido": "harness_factoria",
                         "titulo": "Sesiones que editan código y terminan sin build/test",
                         "repeticiones": len(sin_verif), "detalle": ", ".join(sin_verif[:10])})
    for a, n in avisos.items():
        if n >= 3:
            patrones.append({"tipo": "tarea", "dimension": "INV", "destino_sugerido": "harness_factoria",
                             "titulo": f"Aviso de hook repetido: {a}",
                             "repeticiones": n, "detalle": ""})

    return json.loads(scrub(json.dumps({
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ahora)),
        "dias": dias, "proyecto": proyecto or "*", "sesiones": len(sesiones),
        "errores_por_herramienta": dict(err_tot.most_common()),
        "bucles": sorted(bucles, key=lambda b: -b["ediciones"])[:30],
        "sesiones_sin_verificar": sin_verif,
        "patrones": patrones,
    }, ensure_ascii=False)))


def renderizar_trayectoria(path, max_eventos=200, max_obs=800):
    """Renderiza una sesion JSONL en gramatica unificada [ACTION]/[OBSERVATION]/[OBSERVATION ERROR]
    con secretos limpiados (sin modelos, para diagnostico contrastivo en disco)."""
    usos = {}
    lineas = []
    with open(path, encoding="utf8", errors="replace") as fh:
        for raw in fh:
            try:
                ev = json.loads(raw)
            except Exception:
                continue
            msg = ev.get("message") or {}
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            for c in content:
                if not isinstance(c, dict):
                    continue
                ctype = c.get("type")
                if ctype == "tool_use":
                    name = c.get("name", "?")
                    inp = c.get("input") or {}
                    usos[c.get("id")] = name
                    arg = scrub(json.dumps(inp, ensure_ascii=False, default=str))[:300]
                    lineas.append(f"[ACTION] {name}({arg})")
                elif ctype == "tool_result":
                    tag = "OBSERVATION ERROR" if c.get("is_error") else "OBSERVATION"
                    body = c.get("content", "")
                    if isinstance(body, list):
                        body = " ".join(str(x.get("text") or x) if isinstance(x, dict) else str(x) for x in body)
                    txt = scrub(str(body or "")).replace("\n", " ")[:max_obs]
                    lineas.append(f"[{tag}] {txt}")
                if len(lineas) >= max_eventos:
                    return "\n".join(lineas)
    return "\n".join(lineas)


def markdown(inf):
    L = [f"# Trazas · {inf['ts']} · {inf['sesiones']} sesiones · {inf['dias']} días · {inf['proyecto']}", ""]
    L.append("## Errores por herramienta")
    L += [f"- {k}: {v}" for k, v in inf["errores_por_herramienta"].items()] or ["- ninguno"]
    L += ["", f"## Bucles (> {UMBRAL_EDICIONES} ediciones del mismo fichero en una sesión)"]
    L += [f"- {b['ediciones']}× {b['fichero']} ({b['sesion']})" for b in inf["bucles"]] or ["- ninguno"]
    L += ["", f"## Sesiones que editan código sin verificar después: {len(inf['sesiones_sin_verificar'])}"]
    L += [f"- {s}" for s in inf["sesiones_sin_verificar"][:20]]
    L += ["", "## Patrones (≥3, propuestas — no se aplican)"]
    L += [f"- [{p['tipo']}·{p.get('dimension', 'INV')}] {p['titulo']} ({p['repeticiones']})" for p in inf["patrones"]] or ["- ninguno"]
    return "\n".join(L) + "\n"


RUIDO = {"AskUserQuestion", "TaskStop"}  # su "error" suele ser un rechazo de Ignacio, no un fallo


def registrar_tareas(inf, estado_dir, runner=None):
    """Convierte cada patron en tarea de la Factoria (tarea.py), una sola vez por titulo."""
    import subprocess
    runner = runner or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, timeout=60))
    os.makedirs(estado_dir, exist_ok=True)
    hechas_p = os.path.join(estado_dir, "tareas_registradas.json")
    hechas = json.load(open(hechas_p, encoding="utf8")) if os.path.isfile(hechas_p) else {}
    nuevas = []
    for pat in inf["patrones"]:
        tit = pat["titulo"]
        if tit in hechas or any(f"Herramienta {r} " in tit for r in RUIDO):
            continue
        cmd = ["python3", os.path.join(RAIZ, "nucleo", "tarea.py"), "Trazas: " + tit,
               "--detalle", f"{pat['detalle']} · {pat['repeticiones']} repeticiones ({inf['ts']}, trazas.py)",
               "--proyecto", "lyai-factory", "--agente", "trazas.py"]
        r = runner(cmd)
        if r.returncode == 0:
            tid = (r.stdout or "").strip().splitlines()[-1:] or [""]
            hechas[tit] = tid[0]
            nuevas.append((tid[0], tit))
    with open(hechas_p, "w", encoding="utf8") as fh:
        json.dump(hechas, fh, ensure_ascii=False, indent=1)
    return nuevas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=int, default=7)
    ap.add_argument("--proyecto")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--guardar", metavar="DIR")
    ap.add_argument("--tareas", action="store_true", help="registra los patrones como tareas (requiere --guardar)")
    a = ap.parse_args()
    inf = analizar(a.dias, a.proyecto)
    if a.guardar:
        os.makedirs(a.guardar, exist_ok=True)
        with open(os.path.join(a.guardar, "trazas.json"), "w", encoding="utf8") as fh:
            json.dump(inf, fh, ensure_ascii=False, indent=1)
        with open(os.path.join(a.guardar, "trazas.md"), "w", encoding="utf8") as fh:
            fh.write(markdown(inf))
    if a.tareas and a.guardar:
        for tid, tit in registrar_tareas(inf, a.guardar):
            print(f"tarea {tid}: {tit}", file=sys.stderr)
    print(json.dumps(inf, ensure_ascii=False, indent=1) if a.json else markdown(inf))


if __name__ == "__main__":
    main()
