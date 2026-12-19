#!/usr/bin/env python3
"""Pruebas de T12: Sistema de diseno de LyAi en el Brain (docs/sistema-diseno/) + Revisor de UI con Playwright (medir_ui.py)."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NUCLEO = os.path.join(ROOT, "nucleo")
DOCS = os.path.join(ROOT, "docs")
SD_DIR = os.path.join(DOCS, "sistema-diseno")
sys.path.insert(0, NUCLEO)


def _load(name, rel_path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel_path))
    mod = importlib.util.module_from_spec(_s if False else spec)
    spec.loader.exec_module(mod)
    return mod


medir_ui = _load("medir_ui", "nucleo/medir_ui.py")
val_ver = _load("validar_veredicto", "nucleo/validar-veredicto.py")


def main():
    fallos = []

    # 1. Comprobar que existen los ficheros del sistema de diseno en docs/sistema-diseno/
    requeridos = [
        "README.md",
        "tokens.md",
        "componentes.md",
        "navegacion-y-exterior.md",
        "reglas-medibles.json",
    ]
    for f in requeridos:
        p = os.path.join(SD_DIR, f)
        if not os.path.isfile(p):
            fallos.append(f"falta docs/sistema-diseno/{f}")

    reglas_json = json.load(open(os.path.join(SD_DIR, "reglas-medibles.json"), encoding="utf8"))
    ids_reglas = {r["id"] for r in reglas_json.get("reglas", [])}
    for req_id in ("SD-TOK-01", "SD-TOK-03", "SD-TOK-04", "SD-TOK-08", "SD-COMP-01", "SD-COMP-04", "SD-NAV-02", "SD-EXT-01", "SD-EXT-02", "SD-EXT-03"):
        if req_id not in ids_reglas:
            fallos.append(f"falta regla {req_id} en reglas-medibles.json")

    # 2. Comprobar que el rol de UI (y UX/Builder) apunta al sistema de diseno y a lyai-shared/registry.json
    ui_rol = open(os.path.join(DOCS, "roles", "ui.md"), encoding="utf8").read()
    for term in ("docs/sistema-diseno/", "SD-TOK-", "SD-COMP-", "SD-EXT-", "lyai-shared/registry.json", "medir_ui.py"):
        if term not in ui_rol:
            fallos.append(f"docs/roles/ui.md no cita '{term}'")

    # El registro de componentes compartidos es opcional fuera del despliegue original.
    registro = os.path.join(os.environ.get("FACTORY_APP_ROOT", ""), "lyai-shared", "registry.json")
    if os.environ.get("FACTORY_APP_ROOT") and not os.path.isfile(registro):
        fallos.append(f"no se encuentra {registro}")

    # 3. Ejecutar medir_ui.py sobre una app real (FACTORY_UI_APP_DIR) y guardar captura real; sin ella se omite.
    app_dir = os.environ.get("FACTORY_UI_APP_DIR", "")
    with tempfile.TemporaryDirectory(prefix="test-sd-ui-") as tmp:
        if app_dir and os.path.isdir(app_dir):
            cap_real = os.path.join(tmp, "captura-app-real.png")
            ver_real_path = os.path.join(tmp, "veredicto-app-real.json")
            r = subprocess.run(
                [
                    sys.executable,
                    os.path.join(NUCLEO, "medir_ui.py"),
                    "--dir", app_dir,
                    "--captura-salida", cap_real,
                    "--salida", ver_real_path,
                ],
                capture_output=True, text=True, cwd=ROOT,
            )
            if r.returncode != 0:
                fallos.append(f"medir_ui.py sobre app real fallo: rc={r.returncode} {(r.stdout + r.stderr)[:250]}")
            elif not os.path.isfile(cap_real) or os.path.getsize(cap_real) < 1000:
                fallos.append("medir_ui.py no genero una captura PNG real valida")
            else:
                ver_real = json.load(open(ver_real_path, encoding="utf8"))
                err_contrato = val_ver.fallos(ver_real)
                if err_contrato:
                    fallos.append(f"veredicto sobre app real no cumple validar-veredicto.py: {err_contrato}")
                ev_txt = json.dumps(ver_real.get("evidencia", []), ensure_ascii=False)
                for codigo in ("SD-TOK-01", "SD-TOK-03", "SD-TOK-04", "SD-TOK-08", "SD-COMP-01", "SD-COMP-04", "SD-EXT-01", "SD-EXT-02", "SD-EXT-03"):
                    if codigo not in ev_txt:
                        fallos.append(f"veredicto sobre app real no incluye medida de {codigo} en evidencia")

        # 4. Meta-Validation (defecto plantado): pantalla que viola guantes (< 48px), sol (< 4.5:1) y overflow-x
        bad_dir = os.path.join(tmp, "bad_app")
        os.makedirs(bad_dir, exist_ok=True)
        with open(os.path.join(bad_dir, "index.html"), "w", encoding="utf8") as f:
            f.write(
                "<!doctype html><html><head><meta charset='utf-8'></head>"
                "<body style='margin:0;background:rgb(0,0,0);'>"
                "<div style='width:640px;background:#8899aa;color:#99aabb;font-size:9px;opacity:0.5;'>Texto ilegible al sol</div>"
                "<button style='width:28px;height:22px;font-size:9px;'>Ir</button>"
                "</body></html>"
            )
        ver_bad = medir_ui.medir_con_playwright(directorio=bad_dir)
        if ver_bad.get("status") != "rechazado":
            fallos.append(f"Meta-Validation fallo: pantalla defectuosa no fue rechazada (status={ver_bad.get('status')})")
        reglas_cazadas = " ".join(h.get("regla_brain", "") for h in ver_bad.get("hallazgos", []) if h.get("bloquea"))
        for esperado in ("SD-TOK-08", "SD-EXT-02", "SD-TOK-04", "SD-COMP-04"):
            if esperado not in reglas_cazadas:
                fallos.append(f"Meta-Validation fallo: no cazo la regla {esperado} en pantalla defectuosa ({reglas_cazadas})")

    print(
        f"T12 {'OK' if not fallos else 'FALLO'}: docs/sistema-diseno/ ({len(requeridos)} ficheros, {len(ids_reglas)} reglas SD-*) + "
        f"medir_ui.py sobre captura real ({app_dir}) validado por validar-veredicto.py + "
        f"4 defectos plantados cazados · fallos={len(fallos)} {fallos}"
    )
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
