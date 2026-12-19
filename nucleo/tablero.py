#!/usr/bin/env python3
"""tablero · estado de la fabrica en JSON para la extension de VS Code (y cualquier vista).

Uso: tablero.py                         → JSON agregado de todos los proyectos
     tablero.py --proyecto <slug>       → JSON del tablero de un proyecto
     tablero.py --run <id> [--proyecto] → foto en vivo de una ejecucion (vivo.foto)
Solo lectura. Todo texto de fuera pasa por el filtro de vivo.scrub.
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
from datetime import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys
import time

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
from entrada import scrub  # noqa: E402
import proyecto  # noqa: E402
import tarea  # noqa: E402
import vivo  # noqa: E402


def _mod(nombre, fichero):
    s = importlib.util.spec_from_file_location(nombre, os.path.join(F, fichero))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


dash = _mod("dash", "generar-dashboard.py")
orq = _mod("orq", "orquestar.py")
COLS = ["Inbox", "Spec", "Builder", "Revisores", "Approver", "Tu OK", "Fusionado", "Escalado"]
DE_WEB = {"Inbox": "Inbox", "Tu aprobación": "Spec", "Builder": "Builder", "Revisores": "Revisores",
          "Approver": "Approver", "Tu revisión": "Tu OK", "Escalado": "Escalado", "Fusionado": "Fusionado"}
CHIPS = ["seguridad", "ux", "ui", "codigo"]
ETAPA_DESDE_COL = {
    "Inbox": "Entradas",
    "Spec": "Spec",
    "Builder": "Builder",
    "Revisores": "Código",
    "Approver": "Approver",
    "Tu OK": "Tu OK",
    "Fusionado": "Producción",
    "Escalado": "Escalado",
}


def fusionada(rama, base="", repo_dir=None, rama_principal="main"):
    """En la rama principal por ascendencia o porque todos sus commits desde la base ya estan con el mismo contenido."""
    if not rama:
        return False
    repo = repo_dir or proyecto.cargar()["repo_dir"]
    if not repo or not os.path.isdir(repo):
        return False
    r = subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", rama, rama_principal], capture_output=True)
    if r.returncode == 0:
        return True
    if not base:
        return False
    r = subprocess.run(["git", "-C", repo, "cherry", rama_principal, rama, base], capture_output=True, text=True)
    lineas = r.stdout.split()
    return r.returncode == 0 and bool(lineas) and "+" not in lineas


def tarjeta(c, proyecto_slug=None, col=None):
    t = {"t": vivo.scrub(c.get("t", ""))[:90], "sub": vivo.scrub(c.get("sub", "")), "grav": c.get("grav", ""), "src": c.get("src", "")}
    for k in ("fp", "destino", "estado", "creado", "mtime", "fichero", "etapa"):
        if c.get(k):
            t[k] = c[k]
    if proyecto_slug and proyecto_slug != "default":
        t["proyecto"] = proyecto_slug
    if not c.get("dir"):
        if not t.get("etapa"):
            t["etapa"] = ETAPA_DESDE_COL.get(col, "Entradas") if col else "Entradas"
        return t, ("", "")
    f = vivo.foto(c["dir"])
    ronda = f["ronda"]
    est = {p["rol"]: p["estado"] for p in f["pasos"] if p["ronda"] == ronda}
    t.update(run=f["tarea"], coste=f["coste"], en_curso=f["en_curso"],
             chips=[[r, est[r]] for r in CHIPS if r in est], destino="spec", estado="en_fabrica")
    t["etapa"] = f.get("etapa") or (ETAPA_DESDE_COL.get(col, "Spec") if col else "Spec")
    run = [p for p in f["pasos"] if p["estado"] == "run"]
    if f["en_curso"] and run:
        t["ahora"] = {"paso": run[-1]["n"], "seg": round(time.time() - f["t0"] - (run[-1]["t"] or 0)), "ultima": run[-1].get("ultima", "")}
    rama = ((f["pasos"][-1].get("datos") or {}).get("rama_limpia") if f["pasos"] else "") or ""
    base = next(((p.get("datos") or {}).get("base", "") for p in f["pasos"] if p["rol"] == "inicio"), "")
    t["rama"] = rama
    return t, (rama or f.get("rama", ""), base)


def _leer_veto():
    try:
        with open(R.veto_file()) as x:
            v = json.load(x)
        return {"activo": bool(v.get("active")), "id": ", ".join(sorted(set(re.findall(r"(?:SEC|OPS)-\d+", json.dumps(v)))))}
    except (OSError, ValueError):
        return {"activo": False, "id": ""}


DESDE = "2026-11-04"
HOJA = str(R.WIKI_PAGES / "lyai-factory" / "traspaso.md")
FACTORIA = str(R.FACTORY_HOME)
CANAL = str(R.CHANNELS_DIR / "Claude.jsonl")


def suave(t):
    """Filtro de secretos sin la regla de numeros largos: aqui las fechas son dato propio, no telefonos."""
    t = str(t)
    for rx, rep_ in vivo.SCRUB + vivo.EXTRA:
        if rep_ != "<numero>":
            t = rx.sub(rep_, t)
    return t


def implantacion():
    """Avance de la Factoria de LyAi fuera del orquestador: tareas T1-T11 de la hoja de traspaso
    y ultimo aviso de Antigravity en el canal."""
    fase = {"t": "Factoría común", "hechas": 0, "total": 0, "casillas": []}
    msgs = []
    try:
        for l in open(CANAL, encoding="utf8"):
            if '"antigravity"' in l:
                try:
                    j = json.loads(l)
                except ValueError:
                    continue
                ts_str = str(j.get("timestamp") or j.get("ts") or "")
                if j.get("from") == "antigravity" and ts_str >= DESDE:
                    msgs.append(j)
    except OSError:
        pass
    hechas = {n for j in msgs if j.get("msg_type") == "factory_progress" and j.get("status") == "done"
              for n in re.findall(r"\bT(\d+)\b", str(j.get("content", "")) + " " + str(j.get("summary", "")) + " " + str(j.get("task", "")))}
    tareas = []
    try:
        for m in re.finditer(r"^### T(\d+) · (.+)$", open(HOJA, encoding="utf8").read(), re.M):
            tareas.append({"n": "T" + m.group(1), "t": vivo.scrub(m.group(2))[:90], "hecha": m.group(1) in hechas})
    except OSError:
        pass
    for t in tareas:
        if not t["hecha"]:
            t["actual"] = True
            break
    fase["casillas"] = [[t["hecha"], f'{t["n"]} · {t["t"]}'] for t in tareas]
    fase["hechas"] = sum(1 for t in tareas if t["hecha"])
    fase["total"] = len(tareas)
    ultima = ""
    try:
        lineas = [l.strip() for l in open(os.path.join(FACTORIA, ".agent-coordination/ACTIVITY.md"), encoding="utf8") if l.strip().startswith(("- ", "### "))]
        ultima = suave(lineas[-1].lstrip("-# ").strip())[:200] if lineas else ""
    except OSError:
        pass
    aviso = None
    if msgs:
        j = msgs[-1]
        ts_val = j.get("timestamp") or j.get("ts") or ""
        txt_val = j.get("content") or j.get("summary") or ""
        aviso = {"ts": ts_val, "tipo": j.get("msg_type", ""), "estado": j.get("status", ""),
                 "texto": suave(txt_val)[:240], "id": ts_val + j.get("msg_type", "")}
    return {"fase": fase, "tareas": tareas, "ultima_actividad": ultima, "aviso": aviso}


def _ts_a_float(ts):
    if isinstance(ts, (int, float)):
        return float(ts)
    if isinstance(ts, str) and ts:
        try:
            return float(ts)
        except ValueError:
            pass
        try:
            return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
        except Exception:
            pass
    return 0.0


def _leer_tareas(cfg):
    try:
        st = cfg.get("state_dir", cfg) if isinstance(cfg, dict) else cfg
        proy_slug = cfg.get("slug", "default") if isinstance(cfg, dict) else "default"
        raw = tarea.leer(st)
    except Exception:
        return []
    res = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        tid = item.get("id") or ""
        titulo = scrub(item.get("titulo", ""))[:120]
        estado = item.get("estado", "abierta")
        etapa = item.get("etapa")
        if not etapa:
            etapa = "Producción" if estado == "cerrada" else "Entradas"
        t_val = item.get("t") or item.get("creado") or 0
        proyecto_id = item.get("proyecto") or proy_slug
        modo = item.get("modo", "")
        res.append({
            "id": tid,
            "titulo": titulo,
            "etapa": etapa,
            "estado": estado,
            "proyecto": proyecto_id,
            "modo": modo,
            "t": t_val,
        })
    res.sort(key=lambda x: _ts_a_float(x.get("t")), reverse=True)
    return res


def _tablero_de_cfg(cfg):
    st = cfg["state_dir"]
    inbox = (dash.lee(f"{st}/inbox.json", {}) or {}).get("body", {}).get("items", [])
    web = dash.tablero(inbox, state_dir=st, specs_dir=cfg["specs_dir"])
    cols = {c: [] for c in COLS}
    for etapa, cartas in web.items():
        col_default = DE_WEB.get(etapa, "Escalado")
        for c in cartas:
            t, (rama, base) = tarjeta(c, cfg.get("slug"), col=col_default)
            col = col_default
            if (col in ("Tu OK", "Escalado", "Fusionado") or t.get("estado") == "fusionada") and fusionada(rama, base, cfg.get("repo_dir"), cfg.get("rama_principal", "main")):
                col = "Fusionado"
                t["estado"] = "fusionada"
            if col == "Fusionado":
                t["etapa"] = "Producción"
            elif not t.get("etapa"):
                t["etapa"] = ETAPA_DESDE_COL.get(col, col)
            cols[col].append(t)
    cols["Inbox"].sort(key=lambda t: t.get("src") != "conversacion")
    cols["Spec"].sort(key=lambda t: (t.get("creado", ""), t.get("mtime", 0)), reverse=True)
    gasto = round(orq.gastado_24h(st), 2)
    parado = os.path.exists(os.path.join(st, "STOP")) or os.path.exists(os.path.join(proyecto.STATE_ROOT, "STOP"))
    tareas = _leer_tareas(cfg)
    return cols, len(inbox), gasto, cfg["topes_usd"]["dia_proyecto"], parado, tareas


_COLS_ACTIVAS = ("Inbox", "Spec", "Builder", "Revisores", "Approver", "Tu OK")


def _contar_actividad(cols, tareas):
    """Cuenta tareas en curso y total de tareas activas sin duplicar entre columnas y tareas.jsonl."""
    en_curso = sum(1 for cards in cols.values() for t in cards if t.get("en_curso"))
    claves = set()
    for col_name in _COLS_ACTIVAS:
        for t in cols.get(col_name, []):
            clave = t.get("fp") or t.get("run") or t.get("t")
            if clave:
                claves.add(str(clave))
    for t in tareas or []:
        if t.get("estado") not in ("cerrada", "descartada"):
            clave = t.get("id") or t.get("titulo")
            if clave:
                claves.add(str(clave))
    activas = max(len(claves), en_curso)
    n_tareas = sum(1 for t in tareas or [] if t.get("estado") not in ("cerrada", "descartada"))
    return {"en_curso": en_curso, "activas": activas, "tareas": n_tareas,
            "bandeja": max(activas - n_tareas, 0)}


def _bandeja(cols, tareas):
    """Avisos activos de las columnas que no son tareas abiertas (logs, issues, alertas, notas antiguas)."""
    ids = {str(t.get("id")) for t in tareas or [] if t.get("estado") not in ("cerrada", "descartada")}
    vistos, res = set(), []
    for col_name in _COLS_ACTIVAS:
        for t in cols.get(col_name, []):
            clave = str(t.get("fp") or t.get("run") or t.get("t") or "")
            if not clave or clave in ids or clave in vistos:
                continue
            vistos.add(clave)
            res.append({"id": clave, "titulo": str(t.get("t") or "")[:120], "src": t.get("src") or "",
                        "col": col_name, "proyecto": t.get("proyecto") or ""})
    return res


def ordenar_proyectos_por_actividad(actividad_por_slug):
    """Ordena proyectos: primero con tareas en_curso (desc), luego activas (desc), luego alfabético."""
    items = list((actividad_por_slug or {}).items())
    items.sort(key=lambda kv: (
        -int((kv[1] or {}).get("en_curso", 0)),
        -int((kv[1] or {}).get("activas", 0)),
        str(kv[0]).lower(),
        str(kv[0]),
    ))
    return [slug for slug, _ in items]


def tablero(slug_o_ruta=None):
    veto = _leer_veto()
    if slug_o_ruta or "FACTORY_STATE" in os.environ:
        cfg = slug_o_ruta if isinstance(slug_o_ruta, dict) else proyecto.cargar(slug_o_ruta)
        cols, inbox_total, gasto, tope, parado, tareas = _tablero_de_cfg(cfg)
        en_curso = [t for c in cols.values() for t in c if t.get("en_curso")]
        proys = proyecto.listar_proyectos()
        actividad = {}
        aislado = "FACTORY_STATE" in os.environ
        for p in proys:
            slug = p["slug"]
            if slug == cfg["slug"]:
                actividad[slug] = _contar_actividad(cols, tareas)
            elif aislado:
                actividad[slug] = {"en_curso": 0, "activas": 0, "tareas": 0, "bandeja": 0}
            else:
                p_cols, _, _, _, _, p_tareas = _tablero_de_cfg(p)
                actividad[slug] = _contar_actividad(p_cols, p_tareas)
        if cfg["slug"] not in actividad:
            actividad[cfg["slug"]] = _contar_actividad(cols, tareas)
        proyectos_ordenados = ordenar_proyectos_por_actividad(actividad)
        return {"generado": time.time(), "proyecto": cfg["slug"], "cols": [[c, cols[c]] for c in COLS], "veto": veto,
                "proyectos": proyectos_ordenados, "proyectos_actividad": actividad,
                "en_curso": en_curso, "tu_ok": len(cols["Tu OK"]), "gasto_24h": gasto,
                "tope": tope, "inbox_total": inbox_total, "implantacion": None, "parado": parado,
                "tareas": tareas, "bandeja": _bandeja(cols, tareas)}
    imp = implantacion()
    proys = proyecto.listar_proyectos()
    if not proys:
        proys = [proyecto.cargar(None)]
    cols_tot = {c: [] for c in COLS}
    inbox_tot, gasto_tot, parado_any = 0, 0.0, False
    tareas_tot = []
    actividad = {}
    for cfg in proys:
        cols, inb, g, _, par, tareas = _tablero_de_cfg(cfg)
        actividad[cfg["slug"]] = _contar_actividad(cols, tareas)
        for c in COLS:
            cols_tot[c].extend(cols[c])
        inbox_tot += inb
        gasto_tot += g
        parado_any = parado_any or par
        tareas_tot.extend(tareas)
    tareas_tot.sort(key=lambda x: _ts_a_float(x.get("t")), reverse=True)
    cols_tot["Spec"].sort(key=lambda t: (t.get("creado", ""), t.get("mtime", 0)), reverse=True)
    en_curso = [t for c in cols_tot.values() for t in c if t.get("en_curso")]
    proyectos_ordenados = ordenar_proyectos_por_actividad(actividad)
    return {"generado": time.time(), "proyectos": proyectos_ordenados, "proyectos_actividad": actividad,
            "cols": [[c, cols_tot[c]] for c in COLS], "veto": veto,
            "en_curso": en_curso, "tu_ok": len(cols_tot["Tu OK"]), "gasto_24h": round(gasto_tot, 2),
            "tope": proys[0]["topes_usd"]["dia_total"], "inbox_total": inbox_tot, "implantacion": imp, "parado": parado_any,
            "tareas": tareas_tot, "bandeja": _bandeja(cols_tot, tareas_tot)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None, help="Slug del proyecto (sin argumento: todos)")
    ap.add_argument("--run", default=None, help="ID de ejecucion para foto en vivo")
    a = ap.parse_args(argv)
    if a.run:
        rid = os.path.basename(a.run)
        cfg = proyecto.cargar(a.proyecto)
        d = os.path.join(cfg["state_dir"], "runs", rid)
        if not os.path.isdir(d):
            for p in proyecto.listar_proyectos():
                cand = os.path.join(p["state_dir"], "runs", rid)
                if os.path.isdir(cand):
                    d = cand
                    break
        print(json.dumps(vivo.foto(d) if rid and os.path.isdir(d) else {}, ensure_ascii=False))
    else:
        print(json.dumps(tablero(a.proyecto), ensure_ascii=False))


if __name__ == "__main__":
    main()
