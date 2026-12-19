#!/usr/bin/env python3
"""vivo · foto en vivo de una ejecucion de la fabrica, para el dashboard web y la terminal.

Lee el directorio de la ejecucion (rastro.jsonl, veredictos, costes, herramientas, diff) y escribe
<FACTORY_VIVO_DIR>/<tarea>.json y actual.json, que la pagina vivo.html consulta cada 2 s.
Todo texto que sale pasa por scrub (mismas reglas que entrada.py y alguna mas): es lo que ve un navegador.
Uso: vivo.py [<run_dir>]   (sin argumento: la ultima ejecucion del proyecto)
"""
import fcntl
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
from entrada import SCRUB  # noqa: E402
import proyecto  # noqa: E402

STATE = os.environ.get("FACTORY_STATE") or proyecto.cargar()["state_dir"]
EXTRA = [
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"), "<clave_privada>"),
    (re.compile(r'(?i)"([a-z0-9_]*(?:password|passwd|secret|token|api[_-]?key|dsn|private[_-]?key))"\s*:\s*"[^"]*"'), r'"\1": "<oculto>"'),
    (re.compile(r"(?i)\b([a-z0-9_]*(?:password|passwd|secret|token|api[_-]?key|dsn|private[_-]?key))\b\s*[=:]\s*['\"]?[^\s\"',;}\]]+"), r"\1=<oculto>"),
    (re.compile(r"(?i)(postgres(?:ql)?|mysql|redis|mongodb(?:\+srv)?|amqps?|https?)://[^/\s:@\"']+:[^/\s@\"']+@[^\s\"'<>]+"), r"\1://<oculto>"),
    (re.compile(r"(?i)postgres(ql)?://\S+"), "postgres://<oculto>"),
]
NOMBRE = {"inicio": "Inicio", "coherencia": "Coherencia", "builder": "Builder", "seguridad": "Rev. Seguridad",
          "ux": "Rev. UX", "ui": "Rev. UI", "codigo": "Rev. Código", "approver": "Approver",
          "verificador": "Verificador", "router": "Router", "fin": "Tu revisión"}
NODO = {"builder": "builder", "seguridad": "sec", "ux": "ux", "ui": "ui", "codigo": "code", "approver": "approver"}


def scrub(t):
    t = str(t)
    for rx, rep in SCRUB + EXTRA:
        t = rx.sub(rep, t)
    return t


def destino(slug_o_ruta=None):
    d = os.environ.get("FACTORY_VIVO_DIR")
    if d:
        return d
    if os.environ.get("FACTORY_FAKE"):  # las pruebas no publican en el dashboard real
        return None
    cfg = proyecto.cargar(slug_o_ruta)
    if cfg.get("vivo_dir"):
        return cfg["vivo_dir"]
    return None


def _lee_json(p):
    try:
        with open(p) as f:
            m = re.search(r"\{.*\}", f.read(), re.S)
        return json.loads(m.group(0)) if m else None
    except (OSError, ValueError):
        return None


def herramienta(bloque):
    """Una linea legible por uso de herramienta; nunca el contenido de lo escrito."""
    n = bloque.get("name") or bloque.get("tool_name") or "?"
    i = bloque.get("input") or bloque.get("parameters") or {}
    if n in ("Bash", "run_command"):
        x = i.get("command") or i.get("CommandLine", "")
    elif n in ("Read", "read_file", "Write", "write_to_file", "Edit", "replace_file_content", "edit_file"):
        x = i.get("file_path") or i.get("Path", "")
    elif n in ("Grep", "grep_search", "Glob"):
        x = f"{i.get('pattern') or i.get('query', '')} {i.get('path') or i.get('Path', '')}".strip()
    else:
        x = ""
    return scrub(f"{n} {x}".strip())[:220]


PROPIOS = ("rama", "rama_limpia", "base", "worktree", "via", "via_motivos", "coste_usd", "estado", "aprobada_por", "proyecto")


def limpio(k, v):
    return v if k in PROPIOS else scrub(v)


def foto(run):
    ev = []
    try:
        with open(os.path.join(run, "rastro.jsonl")) as f:
            ev = [json.loads(l) for l in f if l.strip()]
    except (OSError, ValueError):
        pass
    try:
        with open(os.path.join(proyecto.docs_dir(), "modelos.json")) as f:
            modelos = json.load(f)
    except (OSError, ValueError):
        modelos = {}
    t0 = ev[0]["t"] if ev else os.path.getmtime(run)
    pasos, orden, log, ronda = {}, [], [], 1

    def paso(pid, rol, r):
        if pid not in pasos:
            pasos[pid] = {"id": pid, "rol": rol, "ronda": r, "n": NOMBRE.get(rol, rol) + (f" · r{r}" if r > 1 else ""),
                          "s": modelos.get(NODO.get(rol, ""), ""), "estado": "wait", "t": None, "fin": None}
            orden.append(pid)
        return pasos[pid]

    fin, marca, marca_rev = None, 0.0, 0.0
    for e in ev:
        p, r = e.get("paso"), e.get("ronda", ronda)
        ronda = max(ronda, r or 1)
        rel = round(e["t"] - t0, 1)
        if p == "empieza":
            x = paso(f"{e['que']}-r{r}", e["que"], r)
            x.update(estado="run", t=rel)
            log.append([e["t"], f"{x['n']} · empieza"])
        elif p in ("builder", "revisor", "approver", "verificador", "coherencia"):
            rol = e.get("rol", p)
            x = paso(f"{rol}-r{r}", rol, r)
            ok = e.get("status") in ("hecho", "aprobado")
            x.update(estado="ok" if ok else "ko", fin=rel, status=e.get("status"))
            x["t"] = x["t"] if x["t"] is not None else (marca_rev if p == "revisor" else marca)
            log.append([e["t"], f"{x['n']} · {e.get('status')}"])
        elif p == "revision":
            marca_rev = rel
            for rol in e.get("roles", []):
                paso(f"{rol}-r{r}", rol, r)
        elif p in ("inicio", "router"):
            x = paso(p, p, 1)
            x.update(estado="ok", t=rel, fin=rel, datos={k: limpio(k, v) for k, v in e.items() if k not in ("t", "tarea", "spec", "paso")})
            log.append([e["t"], f"{x['n']} · " + ("worktree listo" if p == "inicio" else f"vía {e.get('via')}")])
        elif p == "fin":
            fin = e
            x = paso("fin", "fin", 1)
            x.update(estado="hum" if e.get("estado") == "ESPERANDO_A_IGNACIO" else "ko", t=rel, fin=rel,
                     datos={k: limpio(k, v) for k, v in e.items() if k in ("estado", "motivo", "via", "via_motivos", "rama_limpia", "coste_usd", "incidencias")})
            log.append([e["t"], f"fin · {e.get('estado')}"])
        if p != "empieza":
            marca = rel

    coste = 0.0
    for x in pasos.values():
        base = os.path.join(run, f"r{x['ronda']}-{x['rol']}.json")
        if x["rol"] == "coherencia":
            base = os.path.join(run, "coherencia.json")
        try:
            with open(base + ".coste") as f:
                x["coste"] = float(f.read() or 0)
                coste += x["coste"]
        except (OSError, ValueError):
            pass
        v = _lee_json(base) if x["estado"] in ("ok", "ko") else None
        if v:
            x["evidencia"] = [scrub(i if isinstance(i, str) else f"{i.get('prueba', '')} → {i.get('resultado', '')}")[:600] for i in v.get("evidencia", [])][:12]
            x["hallazgos"] = [scrub(h if isinstance(h, str) else h.get("detalle", h))[:400] for h in v.get("hallazgos", [])][:12]
            x["incidencias"] = [scrub(i)[:400] for i in v.get("incidencias", [])][:6]
        try:
            with open(base + ".herramientas.jsonl") as f:
                x["herramientas"] = [[round(j["t"] - t0, 1), j["txt"]] for j in map(json.loads, f)][-80:]
        except (OSError, ValueError):
            pass
        if x["estado"] == "run" and x.get("herramientas"):
            x["ultima"] = x["herramientas"][-1][1]
        if x["estado"] == "run":
            tid = os.path.basename(run.rstrip("/"))
            st_dir = os.path.dirname(os.path.dirname(os.path.abspath(run)))
            wt = os.path.join(st_dir, "worktrees", tid)
            if not os.path.isdir(wt) and STATE:
                wt_alt = os.path.join(STATE, "worktrees", tid)
                if os.path.isdir(wt_alt):
                    wt = wt_alt
            ficheros = []
            if os.path.isdir(wt):
                try:
                    res = subprocess.run(
                        ["git", "-C", wt, "status", "--porcelain"],
                        capture_output=True, text=True, timeout=5
                    )
                    if res.returncode == 0:
                        for line in res.stdout.splitlines():
                            line = line.strip()
                            if not line:
                                continue
                            parte = line[2:].strip()
                            if "->" in parte:
                                parte = parte.split("->")[-1].strip()
                            if parte:
                                ficheros.append(scrub(parte))
                            if len(ficheros) >= 40:
                                break
                except (subprocess.SubprocessError, OSError):
                    pass
            x["ficheros"] = ficheros
    diff = ""
    difs = sorted(glob.glob(os.path.join(run, "r*.diff")))
    if difs:
        with open(difs[-1]) as f:
            diff = scrub(f.read()[:20000])
    if fin and fin.get("estado") == "ESPERANDO_A_IGNACIO":
        cerrar_ev = next((e for e in reversed(ev) if e.get("paso") == "cerrar"), None)
        if cerrar_ev:
            est_cierre = cerrar_ev.get("estado", "FUSIONADA")
            fin = {**fin, "estado": est_cierre}
            if "fin" in pasos:
                pasos["fin"].update(estado="ok", n="Fusionada", datos={**pasos["fin"].get("datos", {}), "estado": est_cierre})
        else:
            try:
                import tablero
                base_real = next(((p.get("datos") or {}).get("base", "") for p in pasos.values() if p["rol"] == "inicio"), "")
                if tablero.fusionada(fin.get("rama_limpia") or fin.get("rama", ""), base_real):
                    fin = {**fin, "estado": "FUSIONADA_EN_MAIN"}
                    if "fin" in pasos:
                        pasos["fin"].update(estado="ok", n="Fusionada en main", datos={**pasos["fin"].get("datos", {}), "estado": "FUSIONADA_EN_MAIN"})
            except Exception:  # noqa: BLE001
                pass
    if fin:
        for x in pasos.values():
            if x["estado"] == "run":
                x["estado"] = "ok"
    titulo = (ev[0].get("titulo") if ev else "") or (ev[0].get("spec", "") if ev else "")
    ahora = time.time()
    etapa = next((e["etapa"] for e in reversed(ev) if e.get("etapa")), "")
    en_curso = fin is None and ahora - (ev[-1]["t"] if ev else t0) < 3600
    estado = fin.get("estado") if fin else "EN CURSO"

    if fin is None:
        proy = next((e.get("proyecto") for e in ev if e.get("proyecto")), None)
        spec_huella = next((e.get("spec") for e in ev if e.get("spec")), None)
        st_dir = os.path.dirname(os.path.dirname(os.path.abspath(run)))
        lock_file = None
        if spec_huella:
            if proy and proy != "default":
                c = os.path.join(st_dir, f"lock-{proy}-{spec_huella}")
                if os.path.exists(c):
                    lock_file = c
            if not lock_file:
                c = os.path.join(st_dir, f"lock-{spec_huella}")
                if os.path.exists(c):
                    lock_file = c
        if lock_file:
            try:
                with open(lock_file, "r") as lf:
                    try:
                        fcntl.flock(lf, fcntl.LOCK_SH | fcntl.LOCK_NB)
                        fcntl.flock(lf, fcntl.LOCK_UN)
                        en_curso = False
                        estado = "INTERRUMPIDA"
                    except (BlockingIOError, OSError):
                        en_curso = True
                        estado = "EN CURSO"
            except OSError:
                pass

    return {"tarea": os.path.basename(run.rstrip("/")), "titulo": scrub(titulo), "t0": t0, "ahora": ahora, "etapa": etapa,
            "rama": ev[0].get("rama", "") if ev else "", "ronda": ronda,
            "en_curso": en_curso,
            "estado": estado, "coste": round(coste, 4),
            "pasos": [pasos[i] for i in orden], "log": [[t, scrub(m)] for t, m in log][-200:], "diff": diff}


def _escribe(p, data):
    tmp = f"{p}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def publicar(run, slug_o_ruta=None):
    """Nunca rompe la ejecucion: si falla, se pierde una foto, no la tarea."""
    try:
        d = destino(slug_o_ruta)
        if not d:
            return
        os.makedirs(d, exist_ok=True)
        pag = os.path.join(F, "vivo.html")
        if not os.path.exists(os.path.join(d, "index.html")) or os.path.getmtime(pag) > os.path.getmtime(os.path.join(d, "index.html")):
            shutil.copyfile(pag, os.path.join(d, "index.html"))
            os.chmod(os.path.join(d, "index.html"), 0o644)
        f = foto(run)
        _escribe(os.path.join(d, f["tarea"] + ".json"), f)
        _escribe(os.path.join(d, "actual.json"), f)
    except Exception as e:  # noqa: BLE001
        print(f"vivo: no publicado ({e})", file=sys.stderr)


def ultima(state_dir=None):
    st = state_dir or os.environ.get("FACTORY_STATE") or STATE
    runs = sorted(glob.glob(f"{st}/runs/*/"))
    return runs[-1] if runs else None


if __name__ == "__main__":
    r = sys.argv[1] if len(sys.argv) > 1 else ultima()
    if r:
        publicar(r)
        print(destino(), os.path.basename(r.rstrip("/")))
