#!/usr/bin/env python3
"""Regenera y publica los diagramas Archify de la Factoria IA de LyAi con el estado de cada nodo.
Fuente: docs/diagramas/*.json + docs/estado.json + docs/modelos.json.
Soporta valores de estado en texto ('hecho' | 'en prueba' | 'pendiente') o en diccionario ({'estado': ...}, T11)."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import proyecto  # noqa: E402

DOCS = proyecto.docs_dir()
SRC = os.path.join(DOCS, "diagramas")
ARCHIFY = os.environ.get("FACTORY_ARCHIFY_DIR", os.path.expanduser("~/.claude/skills/archify"))
OUT_MAIN = os.path.join(R.PUBLISH_DIR, "factory-diagrams") if R.PUBLISH_DIR else ""
OUT_T10 = os.path.join(R.PUBLISH_DIR, "factory-diagrams", "diagramas") if R.PUBLISH_DIR else ""
JOBS = [
    ("esquema-unico", "showcase", "index.html"),
    ("0-mapa", "showcase", "modulos/0-mapa.html"),
    ("1-entrada-y-spec", "showcase", "modulos/1-entrada-y-spec.html"),
    ("2-revision", "showcase", "modulos/2-revision.html"),
    ("3-decision", "showcase", "modulos/3-decision.html"),
    ("grande", "standard", "modulos/grande.html"),
]
ETQ = {"hecho": "HECHO", "en prueba": "EN PRUEBA", "pendiente": "PENDIENTE"}


def validar_estado_nodo(nid, v, strict_files=True):
    """Regla T11 / O14: cada nodo tiene hecho_cuando y ninguno pasa a 'hecho' sin prueba ejecutable."""
    if not isinstance(v, dict):
        raise ValueError(f"Nodo '{nid}' en estado.json debe ser un objeto con hecho_cuando y prueba")
    est = str(v.get("estado") or "").strip().lower()
    if est not in ETQ:
        raise ValueError(f"Nodo '{nid}' tiene estado invalido: {est!r}")
    if not str(v.get("hecho_cuando") or "").strip():
        raise ValueError(f"Nodo '{nid}' no define 'hecho_cuando'")
    if not str(v.get("evidencia") or "").strip():
        raise ValueError(f"Nodo '{nid}' no define 'evidencia'")
    prueba = v.get("prueba")
    if est == "hecho":
        if not isinstance(prueba, str) or not prueba.strip():
            raise ValueError(f"Nodo '{nid}' no puede pasar a 'hecho' sin 'prueba' ejecutable")
        if strict_files:
            for tok in prueba.split():
                relativa = tok.startswith(("tests/", "nucleo/")) and not os.path.exists(os.path.join(str(R.FACTORY_HOME), tok))
                if (tok.startswith(str(R.FACTORY_HOME) + "/") and not os.path.exists(tok)) or relativa:
                    raise ValueError(f"Nodo '{nid}' declara ruta inexistente en prueba: {tok}")
    return ETQ[est]


def _estado_nodo(raw, nid, strict_files=True):
    if nid not in raw:
        raise ValueError(f"Nodo '{nid}' no esta registrado en docs/estado.json")
    return validar_estado_nodo(nid, raw[nid], strict_files=strict_files)


def main():
    ruta_estado = os.environ.get("FACTORY_ESTADO_FILE") or os.path.join(DOCS, "estado.json")
    if os.path.isfile(ruta_estado):
        estado = json.load(open(ruta_estado, encoding="utf8"))
    else:  # sin registro de nodos: todos PENDIENTE (la version publica no trae el estado interno)
        estado = None
    modelos = json.load(open(os.path.join(DOCS, "modelos.json"), encoding="utf8"))
    fallos = 0
    with tempfile.TemporaryDirectory(prefix="factory-diagramas-") as tmp:
        for nombre, perfil, destino in JOBS:
            d = json.load(open(os.path.join(SRC, f"{nombre}.json"), encoding="utf8"))
            for n in d["nodes"]:
                n["tag"] = _estado_nodo(estado, n["id"]) if estado is not None else "PENDIENTE"
                if n["id"] in modelos:
                    n["sublabel"] = modelos[n["id"]]
            d["meta"]["quality_profile"] = perfil
            d["meta"]["output"] = f"{nombre}.html"
            j = os.path.join(tmp, f"{nombre}.json")
            h = os.path.join(tmp, f"{nombre}.html")
            with open(j, "w", encoding="utf8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            ncols = max((int(n.get("col", 0)) for n in d["nodes"]), default=5) + 1
            env = {
                **os.environ,
                "ARCHIFY_COLS": str(max(ncols, 6)),
                "ARCHIFY_COL_PITCH": "168" if ncols > 6 else "",
            }
            r = subprocess.run(
                ["node", f"{ARCHIFY}/bin/archify.mjs", "deliver", "workflow", j, h, "--quality", perfil, "--json"],
                capture_output=True, text=True, cwd=ARCHIFY, env=env,
            )
            ok = json.loads(r.stdout).get("ok") if r.stdout.strip().startswith("{") else False
            print(("OK   " if ok else "FALLA"), nombre)
            if ok:
                if nombre == "grande":
                    desp = os.path.join(SRC, "entradas-desplegable.html")
                    if os.path.isfile(desp):
                        html_txt = open(h, encoding="utf8").read().replace("</body>", open(desp, encoding="utf8").read() + "</body>")
                        open(h, "w", encoding="utf8").write(html_txt)
                for base_out in (OUT_MAIN, OUT_T10):
                    if base_out and os.path.isdir(os.path.dirname(base_out)):
                        dst = os.path.join(base_out, f"{nombre}.html" if base_out == OUT_T10 else destino)
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        shutil.copyfile(h, dst)
                        os.chmod(dst, 0o644)
                for e in (glob.glob(f"{os.path.dirname(OUT_MAIN)}/*-factoria-diagrama-{nombre}/index.html") if OUT_MAIN else []):
                    shutil.copyfile(h, e)
                    os.chmod(e, 0o644)
            else:
                fallos += 1
                try:
                    diags = json.loads(r.stdout).get("diagnostics") or [{}]
                    for dg in diags[:3]:
                        print("   ", dg.get("code", ""), dg.get("message", "")[:200])
                except Exception:
                    print("   ", (r.stdout + r.stderr)[:300])
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
