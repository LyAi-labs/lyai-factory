#!/usr/bin/env python3
"""Hook PreToolUse del Builder (O6): escribe solo en su worktree; sin push, deploy, sudo, docker ni merge.
Falla cerrado. Red contra el error: el Bash no es una jaula, y la rama no se fusiona sin Ignacio."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import rutas as R  # noqa: E401,E402
import json
import os
import re
import sys

# SEC-PROPOSED-lyai-factory-solo-worktree-evadible-git-c-python:
# Cubre flags intermedios en git (git -c ... push, git -C ... merge), sustitucion de comandos ($(), ``),
# herramientas de red (nc, ncat, rsync, curl, wget, ssh, scp) y ejecucion indirecta (python3 -c / bash -c con rutas/operaciones prohibidas).
MAL = re.compile(
    r"\bgit\b(?:\s+-\S+(?:\s+\S+)?)*\s+(push|merge|rebase|reset|stash|checkout\s+main|switch\s+main)\b"
    r"|\b(sudo|docker|ssh|scp|curl|wget|nc|ncat|rsync)\b"
    r"|\$\(|`"
    r"|desplegar-web|npm\s+(run\s+deploy|install|i\b|audit)|pip\s+install"
    r"|/var/www|" + re.escape(str(R.SECRETS_DIR)) + r"|/\.ssh/|\.env\b|rm\s+-rf?\s+/"
    r"|\b(python3?|bash|sh)\s+-c\b.*(subprocess|socket|urllib|http\.client|shutil\.rmtree|os\.system|os\.popen|" + re.escape(str(R.APP_ROOT)) + r"|/var/www)"
)


def verificar_evento(d, wt):
    wt = os.path.realpath(wt)
    ti = d.get("tool_input", {})
    if d.get("tool_name") == "Bash":
        cmd = ti.get("command", "")
        if MAL.search(cmd):
            return False, "Builder: comando no permitido (constitucion O6)."
        return True, ""
    p = os.path.realpath(ti.get("file_path") or ti.get("notebook_path") or "")
    if p == wt or p.startswith(wt + os.sep):
        return True, ""
    return False, f"Builder: solo puede escribir en {wt}"


if __name__ == "__main__":
    try:
        d = json.load(sys.stdin)
        wt = os.environ["FACTORY_WORKTREE"]
        ok, msg = verificar_evento(d, wt)
        if not ok:
            print(msg, file=sys.stderr)
            sys.exit(2)
        sys.exit(0)
    except Exception as e:
        print(f"Builder: hook sin datos ({e}), se bloquea.", file=sys.stderr)
        sys.exit(2)
