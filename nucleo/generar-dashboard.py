#!/usr/bin/env python3
"""Dashboard de la AI Factory. Uso: generar-dashboard.py <salida.html> [--proyecto <slug>]
Solo lee: plan.md (si existe), inbox, latido, veto, STOP y rastro de cada ejecucion. Sin modelos ni coste."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import collections
import datetime
import glob
import hashlib
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from entrada import scrub  # noqa: E402
import proyecto  # noqa: E402

_CFG = proyecto.cargar()
RAIZ = _CFG["repo_dir"]
STATE = os.environ.get("FACTORY_STATE") or _CFG["state_dir"]
VETO = R.veto_file()
LATIDO_MAX_MIN = 35
ROLES = ["builder", "seguridad", "ux", "ui", "codigo", "approver"]
SPECS = _CFG["specs_dir"]
ORDEN = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
e = html.escape


def plan(repo_dir=None):
    rdir = repo_dir or RAIZ
    fases, act = [], None
    for cand in (os.path.join(rdir, "docs/factory/plan.md"), os.path.join(rdir, "docs/plan.md")):
        if os.path.isfile(cand):
            for l in open(cand, encoding="utf8"):
                if l.startswith("## "):
                    act = {"t": l[3:].strip(), "c": []}
                    fases.append(act)
                m = re.match(r"- \[([ x])\] (.*)", l)
                if m and act is not None:
                    act["c"].append((m.group(1) == "x", m.group(2).strip()))
            break
    return fases


def lee(ruta, defecto=None):
    try:
        with open(ruta, encoding="utf8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defecto


def ejecuciones(state_dir=None):
    st = state_dir or STATE
    out = []
    for d in sorted(glob.glob(f"{st}/runs/*"), reverse=True)[:8]:
        ev = []
        try:
            with open(f"{d}/rastro.jsonl", encoding="utf8") as f:
                ev = [json.loads(x) for x in f if x.strip()]
        except (OSError, ValueError):
            pass
        if not ev:
            continue
        ver = {}
        for x in ev:
            rol = x.get("rol") or (x.get("paso") if x.get("paso") in ROLES else None)
            if rol and x.get("status"):
                ver[rol] = x["status"]
        fin = next((x for x in reversed(ev) if x.get("paso") == "fin"), None)
        out.append({"id": os.path.basename(d), "t": ev[0].get("t"), "ver": ver, "estado": fin.get("estado") if fin else "EN CURSO",
                    "ronda": max((x.get("ronda") or 0) for x in ev), "rama": ev[0].get("rama", ""), "coste": fin.get("coste_usd") if fin else None, "via": fin.get("via", "") if fin else ""})
    return out


ETAPAS = ["Inbox", "Spec", "Tu aprobación", "Builder", "Revisores", "Approver", "Tu revisión", "Escalado", "Fusionado"]


def huella(ruta):
    f = ruta if ruta and os.path.isfile(ruta) else os.path.join(ruta or "", "spec.md")
    try:
        with open(f, "rb") as x:
            return hashlib.sha256(x.read()).hexdigest()[:12]
    except OSError:
        return ""


def titulo_spec(run_dir):
    try:
        with open(f"{run_dir}/rastro.jsonl", encoding="utf8") as f:
            return json.loads(f.readline()).get("spec", "")
    except (OSError, ValueError):
        return ""


def tablero(inbox, state_dir=None, specs_dir=None):
    """Cada trabajo es una tarjeta en la etapa que indican sus ficheros de estado."""
    st = state_dir or STATE
    sp_dir = specs_dir or SPECS
    col = {x: [] for x in ETAPAS}
    specs = {}
    for g in (f"{sp_dir}/*.md", f"{sp_dir}/*/spec.md"):
        for f in glob.glob(g):
            if f.endswith("README.md"):
                continue
            with open(f, encoding="utf8") as x:
                t = x.read()
            i = re.search(r"^id:\s*(\S+)", t, re.M)
            n = re.search(r"^# (.+)", t, re.M)
            cr = re.search(r"^creado:\s*(\S+)", t, re.M)
            est = re.search(r"^estado:\s*(\S+)", t, re.M)
            sp_obj = {
                "id": i.group(1)[:12] if i else "",
                "nombre": n.group(1) if n else os.path.basename(f),
                "creado": cr.group(1) if cr else "",
                "estado": est.group(1) if est else "",
                "mtime": os.path.getmtime(f),
                "fichero": os.path.abspath(f),
            }
            sha = hashlib.sha256(t.encode()).hexdigest()[:12]
            specs[sha] = sp_obj
            if sp_obj["id"]:
                specs[sp_obj["id"]] = sp_obj
            if sp_obj["nombre"]:
                specs[sp_obj["nombre"]] = sp_obj
    corridas, ids_con_run = {}, set()
    for d in sorted(glob.glob(f"{st}/runs/*")):
        ev = []
        try:
            with open(f"{d}/rastro.jsonl", encoding="utf8") as x:
                ev = [json.loads(l) for l in x if l.strip()]
        except (OSError, ValueError):
            continue
        ev_spec = ev[0].get("spec") if ev else ""
        ev_tit = ev[0].get("titulo") if ev else ""
        sp = specs.get(ev_spec) or specs.get(ev_tit)
        if not sp:
            continue
        ids_con_run.add(sp["id"])
        ids_con_run.add(sp["nombre"])
        corridas[sp["id"]] = (d, ev, sp)
    import analizar as A  # noqa: E402
    specs_map = A.specs_existentes(sp_dir)
    desc_map = A.leer_descartadas(st)

    def _es_descartada(fp_id):
        return bool(fp_id) and (fp_id in desc_map or any(k[:8] == fp_id[:8] for k in desc_map if len(k) >= 8 and len(fp_id) >= 8))

    for d, ev, sp in corridas.values():
        if _es_descartada(sp["id"]):
            continue
        cerrar_ev = next((x for x in reversed(ev) if x.get("paso") == "cerrar"), None)
        fin = next((x for x in reversed(ev) if x.get("paso") == "fin"), None)
        pasos = {x.get("paso") for x in ev}
        if cerrar_ev and cerrar_ev.get("estado") in ("FUSIONADA", "FUSIONADA_EN_MAIN", "fusionada"):
            etapa = "Fusionado"
        elif fin:
            if fin.get("estado") in ("FUSIONADA", "FUSIONADA_EN_MAIN", "fusionada"):
                etapa = "Fusionado"
            elif fin.get("estado") == "ESPERANDO_A_IGNACIO":
                etapa = "Tu revisión"
            else:
                etapa = "Escalado"
        else:
            etapa = "Approver" if "approver" in pasos else "Revisores" if "revisor" in pasos else "Builder"
        col[etapa].append({"t": sp["nombre"], "sub": os.path.basename(d)[:15], "fin": fin or {}, "dir": d, "ev": ev, "fp": sp["id"], "fichero": sp.get("fichero", "")})
    _ESTADOS_TERMINALES = {"hecho", "fusionada", "descartada"}
    specs_unicas = {s["fichero"]: s for s in specs.values()}.values()
    for sp in sorted(specs_unicas, key=lambda s: (s.get("creado", ""), s.get("mtime", 0)), reverse=True):
        if sp["id"] not in ids_con_run and not _es_descartada(sp["id"]) and sp.get("estado", "") not in _ESTADOS_TERMINALES:
            col["Tu aprobación"].append({"t": sp["nombre"], "sub": f"/aprobar {sp['id']}", "fp": sp["id"], "destino": "spec", "estado": "spec", "creado": sp.get("creado", ""), "mtime": sp.get("mtime", 0), "fichero": sp.get("fichero", "")})
    ids = {sp["id"][:8] for sp in specs_unicas if sp.get("id")}
    for x in sorted(inbox, key=lambda v: ORDEN.get(v.get("severity"), 9)):
        fp_str = str(x.get("fingerprint", ""))
        if fp_str[:8] not in ids:
            a = A.analizar(x, specs_map, state_dir=st, descartadas=desc_map)
            col["Inbox"].append({
                "t": x.get("title", ""),
                "sub": f"{x.get('severity', '')} · {x.get('destino') or a['destino']}",
                "grav": x.get("severity"),
                "src": x.get("source", ""),
                "fp": fp_str,
                "destino": x.get("destino") or a["destino"],
                "estado": x.get("estado") or a["estado"],
            })
    return col


def vivo_link(c):
    return f'<a class="vivo" href="vivo/?run={e(os.path.basename(c["dir"]))}">en vivo →</a>' if c.get("dir") else ""


def estado_real(c):
    est = c["fin"].get("estado", "")
    if est != "ESPERANDO_A_IGNACIO":
        return est
    import tablero as T
    ev = c.get("ev") or []
    base = ev[0].get("base", "") if ev else ""
    rama = c["fin"].get("rama_limpia") or c["fin"].get("rama", "")
    return "FUSIONADA EN MAIN" if T.fusionada(rama, base) else est


def revision(c):
    d = c["dir"]
    p = [f'<details class="rev"><summary>{e(c["t"])} · {e(estado_real(c))}</summary>']
    f = c["fin"]
    p.append(f'<p class="mut">Rama {e(f.get("rama", ""))} · vía {e(str(f.get("via", "—")))} {e(", ".join(f.get("via_motivos", [])))} · equiv. API {f.get("coste_usd", "sin medir")} $ (no se factura)</p>')
    if f.get("motivo"):
        p.append(f'<p class="mal-t">{e(str(f["motivo"]))}</p>')
    for i in f.get("incidencias") or []:
        p.append(f'<p>{e(scrub(str(i)))}</p>')
    for x in sorted(glob.glob(f"{d}/r*-*.json")):
        v = lee(x, None)
        if not isinstance(v, dict):
            continue
        rol = os.path.basename(x)[:-5]
        p.append(f'<div class="f"><span>{e(rol)}</span><span class="v {e(str(v.get("status")))}">{e(str(v.get("status")))}</span></div>')
        p.extend(f'<p class="mut">{e(scrub(str(h.get("detalle"))))}</p>' for h in v.get("hallazgos", []) if h.get("bloquea"))
    dfs = sorted(glob.glob(f"{d}/r*.diff"))
    if dfs:
        with open(dfs[-1], encoding="utf8", errors="replace") as x:
            p.append(f'<pre>{e(scrub(x.read())[:4000])}</pre>')
    if f.get("estado") == "ESPERANDO_A_IGNACIO":
        p.append(f'<p class="mut">Para decidir, en la sesión: <code>/factory aprobar {e(os.path.basename(d))}</code>. Fusionar o desplegar necesita tu orden.</p>')
    p.append("</details>")
    return "".join(p)


def main(salida):
    ahora = datetime.datetime.now(datetime.timezone.utc)
    fases = plan()
    tot = sum(len(f["c"]) for f in fases)
    hechas = sum(ok for f in fases for ok, _ in f["c"])
    pendientes = [t for f in fases for ok, t in f["c"] if not ok and "espera:" in t]
    inbox = (lee(f"{STATE}/inbox.json", {}) or {}).get("body", {}).get("items", [])
    grav = collections.Counter(x.get("severity") for x in inbox)
    fuen = collections.Counter(x.get("source") for x in inbox)
    lat = lee(f"{STATE}/last-run.json", {}) or {}
    try:
        min_lat = (ahora - datetime.datetime.fromisoformat(lat["last_run"].replace("Z", "+00:00"))).total_seconds() / 60
    except (KeyError, ValueError):
        min_lat = None
    veto = lee(VETO, {"active": True, "note": "ilegible"}) or {}
    stop = os.path.exists(f"{STATE}/STOP")
    sal = [("Entrada", "ok" if min_lat is not None and min_lat <= LATIDO_MAX_MIN else "mal", f"hace {min_lat:.0f} min · {lat.get('sources_ok')}/{lat.get('sources_total')} fuentes" if min_lat is not None else "sin latido"),
           ("Veto de Aurelius", "mal" if veto.get("active") else "ok", "ACTIVO" if veto.get("active") else "sin veto"),
           ("Parada manual", "mal" if stop else "ok", "STOP puesto" if stop else "no")]
    nombre_proy = e(_CFG.get("nombre") or "LyAi")
    p = [f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><link rel="icon" type="image/svg+xml" href="../favicon.svg"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Fábrica · estado</title><style>
:root{{--n:#071C24;--p:#0E2A34;--p2:#143642;--l:#24505E;--t:#14A3A8;--c:#5FE3E0;--w:#E8F3F5;--s:#9FB9C1;--r:#F87171;--a:#FBBF24;--g:#4ADE80}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--n);color:var(--w);font:15px/1.4 system-ui,sans-serif;padding:24px}}
h1{{margin:0;font-size:26px}}.sub{{color:var(--s);margin:4px 0 20px}}h2{{font-size:16px;margin:0 0 12px;color:var(--c)}}
.g{{display:grid;grid-template-columns:repeat(12,1fr);gap:14px}}.b{{background:var(--p);border:1px solid var(--l);border-radius:14px;padding:16px;min-width:0}}
.s3{{grid-column:span 3}}.s4{{grid-column:span 4}}.s8{{grid-column:span 8}}.s12{{grid-column:span 12}}@media(max-width:900px){{.s3,.s4,.s8{{grid-column:span 12}}}}
.kan{{display:grid;grid-template-columns:repeat(8,minmax(150px,1fr));gap:8px;overflow-x:auto}}.colu{{background:var(--p2);border-radius:10px;padding:8px;min-height:120px;max-height:330px;overflow:auto}}.colu h3{{margin:0 0 8px;font-size:13px;color:var(--c)}}.card{{background:var(--p);border:1px solid var(--l);border-radius:8px;padding:8px;margin-bottom:6px;font-size:13px}}.card small{{display:block;color:var(--s);margin-top:3px}}.card.critical{{border-left:4px solid var(--r)}}.card.high{{border-left:4px solid var(--a)}}
details.rev{{background:var(--p2);border-radius:10px;padding:10px 12px;margin-bottom:8px}}pre{{white-space:pre-wrap;font-size:12px;background:var(--n);padding:10px;border-radius:8px;max-height:280px;overflow:auto}}
.big{{font-size:34px;font-weight:800}}.mut{{color:var(--s);font-size:13px}}.barra{{height:8px;background:var(--p2);border-radius:4px;overflow:hidden;margin-top:8px}}.barra i{{display:block;height:100%;background:var(--t)}}
.fases{{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:10px}}details{{background:var(--p2);border-radius:10px;padding:10px 12px}}summary{{cursor:pointer;font-weight:700;font-size:14px}}
ul{{list-style:none;padding:0;margin:8px 0 0}}li{{font-size:13px;padding:3px 0;color:var(--s)}}li.ok{{color:var(--w)}}
.pt{{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:8px}}.ok .pt,.pt.ok{{background:var(--g)}}.pt.mal{{background:var(--r)}}.mal-t{{color:var(--r);font-weight:700}}
table{{width:100%;border-collapse:collapse;font-size:13px}}th,td{{text-align:left;padding:7px 6px;border-bottom:1px solid var(--l)}}th{{color:var(--s);font-weight:600}}
.v{{padding:2px 7px;border-radius:6px;font-size:12px;background:var(--p2)}}.v.aprobado,.v.hecho{{color:var(--g)}}.v.rechazado,.v.blocked{{color:var(--r)}}.f{{display:flex;justify-content:space-between;padding:4px 0}}.scroll{{overflow-x:auto}}
</style></head><body><h1>Fábrica de {nombre_proy}</h1><div class="sub">Generado {ahora:%Y-%m-%d %H:%M} UTC, desde los ficheros de estado · <a href="vivo/">● Consola en vivo</a> · <a href="diagrama-live.html">▶ Diagrama Live</a> · <a href="diagrama-grande.html">⊞ Diagrama 9 cols</a> · <a href="agentos.html">⚡ AgentOS Pipeline</a></div><div class="g">
<div class="b s4"><h2>Plan</h2><div class="big">{hechas}/{tot}</div><div class="mut">casillas con prueba</div><div class="barra"><i style="width:{100 * hechas / max(tot, 1):.0f}%"></i></div></div>
<div class="b s4"><h2>Inbox</h2><div class="big">{len(inbox)}</div><div class="mut">{grav.get('critical', 0)} críticas · {grav.get('high', 0)} altas · {grav.get('medium', 0)} medias · {grav.get('info', 0) + grav.get('low', 0)} otras</div><div class="mut">{' · '.join(f'{e(str(k))} {v}' for k, v in fuen.most_common())}</div></div>
<div class="b s4"><h2>Salud</h2>"""]
    for n, est, txt in sal:
        p.append(f'<div class="f"><span><span class="pt {est}"></span>{n}</span><span class="{"mal-t" if est == "mal" else "mut"}">{e(txt)}</span></div>')
    col = tablero(inbox)
    p.append('</div><div class="b s12"><h2>Tablero</h2><div class="kan">')
    for et in ETAPAS:
        p.append(f'<div class="colu"><h3>{e(et)} · {len(col[et])}</h3>' + ''.join(f'<div class="card {e(str(c.get("grav", "")))}">{e(c["t"][:90])}<small>{e(c["sub"])}</small>{vivo_link(c)}</div>' for c in col[et]) + '</div>')
    p.append('</div></div><div class="b s12"><h2>Revisión humana</h2>')
    rev = col["Tu revisión"] + col["Escalado"]
    p.extend(revision(c) for c in rev)
    if not rev:
        p.append('<div class="mut">Nada que revisar.</div>')
    p.append('</div><div class="b s8"><h2>Ejecuciones</h2><div class="scroll"><table><tr><th>Ejecución</th><th>Estado</th><th>Vueltas</th>' + ''.join(f'<th>{r}</th>' for r in ROLES) + '<th>Equiv. API</th></tr>')
    for x in ejecuciones():
        p.append(f'<tr><td>{e(x["id"][:15])}</td><td>{e(x["estado"])}{" · " + e(x["via"]) if x["via"] else ""}</td><td>{x["ronda"]}</td>' + ''.join(f'<td><span class="v {e(x["ver"].get(r, ""))}">{e(x["ver"].get(r, "—"))}</span></td>' for r in ROLES) + '<td class="mut">' + (f'{x["coste"]:.2f} $' if x["coste"] else "sin medir") + '</td></tr>')
    p.append('</table></div></div><div class="b s4"><h2>Te espera a ti</h2>')
    p.extend(f'<div style="padding:5px 0;font-size:14px">{e(t)}</div>' for t in pendientes)
    if not pendientes:
        p.append('<div class="mut">Nada.</div>')
    crit = sorted((x for x in inbox if x.get("severity") in ("critical", "high")), key=lambda x: x.get("severity") != "critical")[:8]
    p.append('</div><div class="b s12"><h2>Fases</h2><div class="fases">')
    abierta = False
    for f in fases:
        h = sum(ok for ok, _ in f["c"])
        n = len(f["c"])
        ab = not abierta and h < n
        abierta = abierta or ab
        p.append(f'<details{" open" if ab else ""}><summary>{e(f["t"])} · {h}/{n}</summary><ul>' + ''.join(f'<li class="{"ok" if ok else ""}">{"☑" if ok else "☐"} {e(t)}</li>' for ok, t in f["c"]) + '</ul></details>')
    p.append('</div></div><div class="b s12"><h2>Lo más grave del inbox</h2><div class="scroll"><table><tr><th>Gravedad</th><th>Fuente</th><th>Qué</th></tr>')
    p.extend(f'<tr><td>{e(str(x.get("severity")))}</td><td>{e(str(x.get("source")))}</td><td>{e(str(x.get("title")))}</td></tr>' for x in crit)
    p.append('</table></div></div></div></body></html>')
    with open(salida, "w", encoding="utf8") as f:
        f.write("\n".join(p))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Generar dashboard HTML de la Factoría")
    ap.add_argument("salida", help="Fichero HTML de salida")
    ap.add_argument("--proyecto", "-p", default=None, help="Slug del proyecto (opcional)")
    args = ap.parse_args()
    if args.proyecto:
        try:
            _CFG = proyecto.cargar(args.proyecto)
            RAIZ = _CFG.get("repo_dir") or RAIZ
            STATE = os.environ.get("FACTORY_STATE") or _CFG.get("state_dir") or STATE
            SPECS = _CFG.get("specs_dir") or SPECS
        except Exception:
            pass
    main(args.salida)
