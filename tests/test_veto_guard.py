#!/usr/bin/env python3
"""nucleo/hooks/pre-push: auditor veto is fail-closed.
Missing file = no veto (exit 0); active = blocked (2); inactive = allowed (0); unreadable/invalid = blocked (2)."""
import json
import os
import subprocess
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(RAIZ, "nucleo", "hooks", "pre-push")


def run(contenido):
    with tempfile.TemporaryDirectory() as td:
        vf = os.path.join(td, "veto.json")
        if contenido is not None:
            with open(vf, "w", encoding="utf8") as f:
                f.write(contenido if isinstance(contenido, str) else json.dumps(contenido))
        env = {**os.environ, "AURELIUS_VETO_FILE": vf}
        return subprocess.run(["bash", HOOK], env=env, capture_output=True, text=True).returncode


CASOS = [
    (None, 0),
    ({"active": False}, 0),
    ({"active": True, "detail": "SEC-033"}, 2),
    ("{roto", 2),
    ("[]", 2),
]
mal = [(c, e, r) for c, e in CASOS if (r := run(c)) != e]
if mal:
    print("FALLA:", mal)
    sys.exit(1)
print(f"OK: {len(CASOS)} casos del veto en pre-push")
