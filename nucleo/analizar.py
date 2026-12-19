#!/usr/bin/env python3
"""Analyze: mira cada entrada del inbox ANTES del Spec writer, sin modelos ni coste, para no gastar en specs inutiles.
Uso: analizar.py [--proyecto <slug>] [--json] [--guardar].
Asigna a cada entrada su `destino` (expres | spec | decision | investigar | duplicada) y su `estado`
(nueva -> spec -> aprobada -> en_fabrica -> fusionada | descartada), guardados por proyecto."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proyecto  # noqa: E402
import router  # noqa: E402
try:
    import gateway_local  # noqa: E402
except ImportError:
    gateway_local = None

_CFG = proyecto.cargar()
INBOX = os.path.join(_CFG["state_dir"], "inbox.json")
SPECS = _CFG["specs_dir"]
ORDEN = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
ZONAS = [(r"\(pip\)", "backend"), (r"\(npm\)", "frontend"), (r"^SEC-|SLO", "seguridad"), (r"", "sin determinar")]
DESTINOS = ("expres", "spec", "decision", "investigar", "duplicada")
ESTADOS = ("nueva", "spec", "aprobada", "en_fabrica", "fusionada", "descartada")
VIGILADOS_BASE = {"image-size", "uuid", "postcss"}


def specs_existentes(raiz=None):
    raiz = raiz or SPECS
    out = {}
    for f in glob.glob(f"{raiz}/*.md") + glob.glob(f"{raiz}/*/spec.md"):
        if f.endswith("README.md"):
            continue
        try:
            with open(f, encoding="utf8") as x:
                m = re.search(r"^id:\s*(\S+)", x.read(), re.M)
            if m:
                out[m.group(1)] = f
        except OSError:
            continue
    return out


def leer_descartadas(state_dir=None):
    st = state_dir or os.environ.get("FACTORY_STATE") or _CFG["state_dir"]
    p = os.path.join(st, "descartadas.json")
    try:
        with open(p, encoding="utf8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _fusionada_en_repo(rama, base="", repo_dir=None, rama_principal="main"):
    if not rama or not repo_dir or not os.path.isdir(repo_dir):
        return False
    r = subprocess.run(["git", "-C", repo_dir, "merge-base", "--is-ancestor", rama, rama_principal], capture_output=True)
    if r.returncode == 0:
        return True
    if not base:
        return False
    r = subprocess.run(["git", "-C", repo_dir, "cherry", rama_principal, rama, base], capture_output=True, text=True)
    lineas = r.stdout.split()
    return r.returncode == 0 and bool(lineas) and "+" not in lineas


def calcular_estado(fp, ruta_spec=None, state_dir=None, repo_dir=None, rama_principal="main", descartadas=None):
    """Devuelve el estado de una entrada: nueva -> spec -> aprobada -> en_fabrica -> fusionada | descartada."""
    fp = str(fp or "")
    st = state_dir or os.environ.get("FACTORY_STATE") or _CFG["state_dir"]
    desc = descartadas if descartadas is not None else leer_descartadas(st)
    if fp and (fp in desc or any(k[:8] == fp[:8] for k in desc if len(k) >= 8 and len(fp) >= 8)):
        return "descartada"
    if not ruta_spec or not os.path.exists(ruta_spec):
        return "nueva"
    fichero_spec = os.path.join(ruta_spec, "spec.md") if os.path.isdir(ruta_spec) else ruta_spec
    try:
        contenido = open(fichero_spec, encoding="utf8").read()
    except OSError:
        return "nueva"
    m_est = re.search(r"^estado:\s*(\S+)", contenido, re.M)
    est_yaml = (m_est.group(1).strip().lower() if m_est else "borrador")
    if est_yaml == "descartada":
        return "descartada"
    spec_hash = hashlib.sha256(contenido.encode()).hexdigest()[:12]
    runs_match = []
    for d in sorted(glob.glob(os.path.join(st, "runs", "*"))):
        rastro = os.path.join(d, "rastro.jsonl")
        if not os.path.isfile(rastro):
            continue
        try:
            ev = [json.loads(l) for l in open(rastro, encoding="utf8") if l.strip()]
        except (OSError, ValueError):
            continue
        if not ev:
            continue
        if ev[0].get("spec") == spec_hash or (fp and os.path.basename(d).endswith(fp[:12])):
            runs_match.append((d, ev))
    if runs_match:
        _, ev = runs_match[-1]
        fin = next((x for x in reversed(ev) if x.get("paso") == "fin"), None)
        rama = ((fin.get("rama_limpia") or fin.get("rama", "")) if fin else "") or ev[0].get("rama", "")
        base = ev[0].get("base", "")
        if est_yaml in ("hecho", "fusionada") or _fusionada_en_repo(rama, base, repo_dir, rama_principal):
            return "fusionada"
        return "en_fabrica"
    if est_yaml in ("hecho", "fusionada"):
        return "fusionada"
    carpeta_spec = os.path.dirname(fichero_spec)
    aprobadas_file = os.path.join(st, "aprobadas.json")
    aprobadas_set = set()
    if os.path.isfile(aprobadas_file):
        try:
            aprobadas_set = set(json.load(open(aprobadas_file, encoding="utf8")))
        except (OSError, ValueError):
            pass
    if (est_yaml == "aprobada"
            or os.path.exists(os.path.join(carpeta_spec, ".spec-aprobada"))
            or os.path.exists(fichero_spec + ".aprobada")
            or fp in aprobadas_set
            or (len(fp) >= 8 and any(x[:8] == fp[:8] for x in aprobadas_set))):
        return "aprobada"
    return "spec"


def analizar(it, specs, state_dir=None, repo_dir=None, rama_principal="main", vigilados=None, descartadas=None):
    t, fp = it.get("title", ""), str(it.get("fingerprint", ""))
    zona = next(z for p, z in ZONAS if re.search(p, t))
    vig = set(vigilados) if vigilados is not None else VIGILADOS_BASE
    carril_sug = "SDD" if (zona == "seguridad" or it.get("source") == "aurelius_triaje" or it.get("severity") == "critical") else "FTD"
    riesgo_sug = "seguridad" if (zona == "seguridad" or it.get("source") == "aurelius_triaje") else ("datos" if "datos" in t.lower() else "codigo")
    existente = next((f for i, f in specs.items() if i == fp or (len(i) >= 8 and len(fp) >= 8 and i[:8] == fp[:8])), None)
    estado = calcular_estado(fp, existente, state_dir=state_dir, repo_dir=repo_dir, rama_principal=rama_principal, descartadas=descartadas)
    modo_resuelto = it.get("modo") if it.get("modo") in ("visual", "express", "factoria", "blindado") else router.resolver_modo(it.get("modo", "auto"), riesgo=riesgo_sug, titulo=t)
    r = {"fingerprint": fp, "titulo": t, "gravedad": it.get("severity"), "fuente": it.get("source"), "zona": zona, "estado": estado, "carril": carril_sug, "riesgo": riesgo_sug, "modo": modo_resuelto}
    if existente:
        return {**r, "destino": "duplicada", "decision": "duplicada", "motivo": existente}
    if "DECISI" in t.upper() or it.get("senal") == "regla":
        return {**r, "destino": "decision", "decision": "decision", "motivo": "Aurelio la adjudica como decision de Ignacio" if "DECISI" in t.upper() else "regla de conversacion para decision de Ignacio"}
    if it.get("senal") == "aprendizaje":
        return {**r, "destino": "investigar", "decision": "investigar", "motivo": "senal de aprendizaje para investigar"}
    if it.get("senal") == "peticion_codigo":
        return {**r, "destino": "spec", "decision": "spec", "motivo": "peticion de codigo lista para el Spec writer"}
    if it.get("senal") == "consulta":
        return {**r, "destino": "investigar", "decision": "investigar", "motivo": "consulta conversacional"}
    if it.get("source") == "loki":
        return {**r, "destino": "investigar", "decision": "investigar", "motivo": "un error de logs necesita causa antes de escribir la spec"}
    if not t.strip():
        return {**r, "destino": "investigar", "decision": "investigar", "motivo": "entrada sin titulo"}
    detalle = str(it.get("detail") or "")
    if it.get("source") == "dependabot" and "parche disponible" in detalle.lower():
        paquete = t.split(" (")[0].strip()
        if paquete not in vig:
            return {**r, "destino": "expres", "decision": "expres", "motivo": f"carril expres sin modelos ({detalle})"}

    # Enriquecimiento asistido por inferencia local (CPU) si está habilitado explícitamente
    if os.environ.get("FACTORY_ENABLE_LOCAL_LLM") == "1" and gateway_local and gateway_local.esta_disponible(timeout=0.4):
        try:
            clasif_local = gateway_local.clasificar_intake(t, origen=str(it.get("source") or "desconocido"), detalle=detalle)
            if isinstance(clasif_local, dict) and "complejidad" in clasif_local:
                r["complejidad_local"] = clasif_local.get("complejidad")
        except Exception:
            pass

    return {**r, "destino": "spec", "decision": "spec", "motivo": "lista para el Spec writer"}


def enriquecer_items(items, cfg=None, state_dir=None, specs_dir=None):
    cfg = cfg or proyecto.cargar()
    st = state_dir or cfg["state_dir"]
    sp_dir = specs_dir or cfg["specs_dir"]
    specs = specs_existentes(sp_dir)
    desc = leer_descartadas(st)
    vig = set((cfg.get("riesgo") or {}).get("paquetes_vigilados") or []) | VIGILADOS_BASE
    out = []
    for it in items:
        a = analizar(it, specs, state_dir=st, repo_dir=cfg.get("repo_dir"), rama_principal=cfg.get("rama_principal", "main"), vigilados=vig, descartadas=desc)
        out.append({**it, "destino": a["destino"], "estado": a["estado"], "modo": a["modo"]})
    return out


def guardar_estados(slug_o_ruta=None):
    """Analiza el inbox del proyecto, guarda <state_dir>/estados.json y asegura destino+estado en <state_dir>/inbox.json."""
    cfg = proyecto.cargar(slug_o_ruta)
    st = cfg["state_dir"]
    R.dir_privado(st)
    inbox_path = os.path.join(st, "inbox.json")
    raw = json.load(open(inbox_path, encoding="utf8")) if os.path.exists(inbox_path) else {}
    items = (raw.get("body") or {}).get("items", [])
    specs = specs_existentes(cfg["specs_dir"])
    desc = leer_descartadas(st)
    vig = set((cfg.get("riesgo") or {}).get("paquetes_vigilados") or []) | VIGILADOS_BASE
    analisis = []
    items_enriq = []
    for it in items:
        a = analizar(it, specs, state_dir=st, repo_dir=cfg.get("repo_dir"), rama_principal=cfg.get("rama_principal", "main"), vigilados=vig, descartadas=desc)
        analisis.append(a)
        items_enriq.append({**it, "destino": a["destino"], "estado": a["estado"], "modo": a["modo"]})
    estados_map = {a["fingerprint"]: {**a, "actualizado": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())} for a in analisis}
    for fp_desc, meta in desc.items():
        if fp_desc not in estados_map:
            estados_map[fp_desc] = {
                "fingerprint": fp_desc,
                "titulo": meta.get("titulo", "") if isinstance(meta, dict) else "",
                "destino": meta.get("destino", "spec") if isinstance(meta, dict) else "spec",
                "decision": meta.get("destino", "spec") if isinstance(meta, dict) else "spec",
                "estado": "descartada",
                "modo": (meta.get("modo") if isinstance(meta, dict) else None) or "factoria",
                "motivo": meta.get("motivo", "") if isinstance(meta, dict) else str(meta),
                "actualizado": meta.get("t", "") if isinstance(meta, dict) else "",
            }
    est_path = os.path.join(st, "estados.json")
    tmp_e = est_path + ".tmp"
    try:
        with open(tmp_e, "w", encoding="utf8") as f:
            json.dump({"proyecto": cfg["slug"], "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "entradas": estados_map}, f, ensure_ascii=False, indent=1)
        os.replace(tmp_e, est_path)
    except OSError:
        pass
    if os.path.exists(inbox_path) and raw.get("body") is not None:
        raw["body"]["items"] = items_enriq
        tmp_i = inbox_path + ".tmp"
        try:
            with open(tmp_i, "w", encoding="utf8") as f:
                json.dump(raw, f, ensure_ascii=False, indent=1)
            os.replace(tmp_i, inbox_path)
        except OSError:
            pass
    return analisis


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--guardar", action="store_true")
    a = ap.parse_args(argv)
    if a.guardar:
        res = guardar_estados(a.proyecto)
    else:
        cfg = proyecto.cargar(a.proyecto)
        st = cfg["state_dir"]
        inbox_path = os.path.join(st, "inbox.json")
        items = (json.load(open(inbox_path, encoding="utf8")).get("body") or {}).get("items", []) if os.path.exists(inbox_path) else []
        specs = specs_existentes(cfg["specs_dir"])
        desc = leer_descartadas(st)
        vig = set((cfg.get("riesgo") or {}).get("paquetes_vigilados") or []) | VIGILADOS_BASE
        res = [analizar(i, specs, state_dir=st, repo_dir=cfg.get("repo_dir"), rama_principal=cfg.get("rama_principal", "main"), vigilados=vig, descartadas=desc) for i in items]
    res.sort(key=lambda x: (x["destino"] not in ("expres", "spec"), ORDEN.get(x["gravedad"], 9)))
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        for x in res:
            print(f'{x["destino"]:10} {x["estado"]:12} {str(x["gravedad"]):8} {x["zona"]:14} {x["titulo"][:65]}')


if __name__ == "__main__":
    main()
