#!/usr/bin/env python3
"""Hook PreToolUse (Write|Edit|MultiEdit|NotebookEdit) del rol Spec writer: solo puede escribir specs.

POR QUE (2026-10-30): constitución O6, mínimo privilegio por rol. El Spec writer lee el código pero
no lo toca; su única salida es una spec en la wiki. Que lo diga su prompt no basta: esto lo impone.
Bloquea (exit 2) cualquier escritura fuera de la carpeta de specs del proyecto.
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import rutas as R  # noqa: E401,E402
import json
import os
import re
import sys

F = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, F)
try:
    import proyecto as P
    PERMITIDO = os.path.realpath(P.cargar()["specs_dir"]) + os.sep
except Exception:
    PERMITIDO = ""

PATRON_WIKI = re.compile(r"^" + re.escape(str(R.WIKI_PAGES)) + r"/[a-z0-9_-]+/factory/specs/.+\.md$")

try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(2)  # este guarda falla CERRADO: sin entrada legible no se escribe nada
ti = d.get("tool_input") or {}
ruta = ti.get("file_path") or ti.get("notebook_path") or ""
real = os.path.realpath(ruta) if ruta else ""
if real.endswith(".md") and ((PERMITIDO and real.startswith(PERMITIDO)) or PATRON_WIKI.match(real)):
    sys.exit(0)
sys.stderr.write(f"🔒 Spec writer: solo puede escribir specs (.md) en {PERMITIDO or str(R.WIKI_PAGES) + '/<proyecto>/factory/specs/'}. Bloqueado: {ruta or '(sin ruta)'}\n")
sys.exit(2)
