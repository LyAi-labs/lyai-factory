#!/usr/bin/env python3
"""Prueba t-80987590f1 (sin red, sin gh real): src_dependabot_prs ingiere los PRs
abiertos de Dependabot con runner simulado. Cubre:
1. clasificacion semver por el titulo: major -> medium (revision humana), minor/patch -> low;
2. scrub aplicado al titulo antes de salir (ghp_, sk-);
3. gate por repo vacio -> []; returncode != 0 -> RuntimeError;
4. forma del item (kind/source/severity/count) y fingerprint estable con prefijo propio.
Imprime OK por stdout si todo pasa; sale con codigo != 0 si algo falla."""
import json
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "nucleo"))
import entrada as E  # noqa: E402

fallos = []


def ok(cond, msg):
    if not cond:
        fallos.append(msg)


class _R:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


def runner_con(prs):
    return lambda cmd, timeout=60: _R(stdout=json.dumps(prs))


GHP = "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123"

PRS = [
    {"number": 25, "title": "build(deps): bump litellm from 1.80.0 to 1.83.0 in /backend"},   # minor
    {"number": 24, "title": "build(deps): bump cryptography from 46.0.5 to 46.0.7 in /backend"},  # patch
    {"number": 10, "title": "build(deps): bump pydantic from 1.10.2 to 2.0.0 in /backend"},     # major
    {"number": 11, "title": "build(deps): bump foo from v4 to v5"},                             # major (prefijo v)
    {"number": 12, "title": f"build(deps): bump leak from 1.0.0 to 1.0.1 {GHP}"},               # scrub
]

items = E.src_dependabot_prs("LyAi-labs/lyai-ski", runner=runner_con(PRS))
porn = {it["title"].split()[1].lstrip("#"): it for it in items}  # por numero de PR

ok(len(items) == 5, f"esperaba 5 items, hubo {len(items)}")
ok(all(it["kind"] == "dependabot_pr" for it in items), "kind != dependabot_pr")
ok(all(it["source"] == "github" for it in items), "source != github")
ok(porn["25"]["severity"] == "low", "minor deberia ser low")
ok(porn["24"]["severity"] == "low", "patch deberia ser low")
ok(porn["10"]["severity"] == "medium", "major (1->2) deberia ser medium")
ok(porn["11"]["severity"] == "medium", "major con prefijo v (v4->v5) deberia ser medium")

# scrub: el token no debe salir en claro en ningun titulo
ok(GHP not in json.dumps(items, ensure_ascii=False), "secreto en claro tras SCRUB (ghp_)")

# fingerprint estable y con prefijo propio
ok(porn["25"]["fingerprint"] == E.fp("dependabot_pr", 25), "fingerprint inestable/erroneo")
ok(all(it["count"] == 1 for it in items), "count != 1")

# gate: repo vacio -> [] sin llamar al runner
def _boom(*a, **k):
    raise AssertionError("no debio invocar runner con repo vacio")
ok(E.src_dependabot_prs("", runner=_boom) == [], "repo vacio deberia devolver []")

# error del runner -> RuntimeError
try:
    E.src_dependabot_prs("x/y", runner=lambda cmd, timeout=60: _R(returncode=1, stderr="boom"))
    fallos.append("returncode!=0 deberia lanzar RuntimeError")
except RuntimeError:
    pass

if fallos:
    print("FALLOS:")
    for f in fallos:
        print(" -", f)
    sys.exit(1)
print("OK")
