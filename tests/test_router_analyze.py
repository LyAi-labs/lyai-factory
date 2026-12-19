#!/usr/bin/env python3
"""Router y Analyze, sin modelos."""
import os, sys
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "nucleo"))
import analizar as A, router as R
d = lambda *fs: "".join(f"diff --git a/{f} b/{f}\n" for f in fs)
mal = 0
def ok(c, t):
    global mal
    mal += not c
    print("OK " if c else "MAL", t)
C = [(d("frontend/src/components/Boton.tsx"), "visual", "directo", False), (d("frontend/assets/a.png"), "visual", "directo", False),
     (d("backend/server.py"), "visual", "pr", True), (d("frontend/src/components/Boton.tsx", "backend/server.py"), "visual", "pr", True),
     (d("frontend/src/components/AlertAnnouncements.tsx"), "visual", "pr", True),
     (d("infra/traefik/routes.yml"), "visual", "pr", True), (d("frontend/package.json"), "visual", "pr", True), (d("backend/requirements.txt"), "infra", "pr", False),
     (d("docker-compose.yml"), "visual", "pr", True), (d(".github/workflows/x.yml"), "visual", "pr", True), (d("frontend/src/utils/api.ts"), "visual", "pr", True),
     (d("frontend/src/components/Boton.tsx"), "codigo", "pr", False), ("", "visual", "pr", True)]
for diff, rg, via, inc in C:
    r = R.clasificar(diff, rg)
    ok(r["via"] == via and r["incoherente"] == inc, f"{R.ficheros(diff)} {rg} -> {r['via']} {r['motivos']}")
S = {"2dad3fdf20f8": "x.md"}
for it, esp in (({"title": "anyio (pip): 2", "fingerprint": "2dad3fdf9999", "severity": "critical", "source": "dependabot"}, "duplicada"),
                ({"title": "SEC-023 · DECISIÓN-IGNACIO", "fingerprint": "a", "severity": "critical", "source": "aurelius"}, "decision"),
                ({"title": "errores x", "fingerprint": "b", "severity": "medium", "source": "loki"}, "investigar"),
                ({"title": "", "fingerprint": "c", "severity": "low", "source": "github"}, "investigar"),
                ({"title": "shell-quote (npm): 3", "fingerprint": "d", "severity": "critical", "source": "dependabot"}, "spec")):
    r = A.analizar(it, S)
    ok(r["decision"] == esp, f"{it['title'] or 'vacio'} -> {r['decision']}")
for fs, rg, esp in ((["frontend/package-lock.json"], "codigo", 2), (["backend/requirements.txt"], "infra", 2), (["frontend/src/components/Boton.tsx"], "visual", 3),
                   (["backend/server.py"], "codigo", 2), (["frontend/src/components/AlertAnnouncements.tsx"], "visual", 4), (["backend/x.py"], "datos", 4),
                   (["frontend/src/utils/api.ts"], "codigo", 4), ([], "codigo", 4)):
    ok(len(R.revisores(d(*fs), rg)) == esp, f"revisores {fs} {rg} -> {R.revisores(d(*fs), rg)}")
ok("seguridad" not in R.revisores(d("frontend/src/components/Boton.tsx"), "visual"), "visual sin seguridad")
print("fallos", mal); sys.exit(1 if mal else 0)
