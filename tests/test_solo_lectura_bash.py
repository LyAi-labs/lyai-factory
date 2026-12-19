#!/usr/bin/env python3
"""Pruebas del hook solo-lectura-bash.py (2026-10-30). Uso: python3 test_solo_lectura_bash.py → exit 0 si todo bien.
Los casos de rechazo incluyen lo que el rol hizo de verdad en su primera ejecución."""
import json
import os
import subprocess
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "nucleo")); import rutas as R  # noqa: E402,E702
HOOK = os.path.join(RAIZ, "nucleo/hooks/solo-lectura-bash.py")

ACEPTA = [
    f"ls -la docs 2>&1; cd {R.APP_ROOT}/demo; grep -rnE 'anyio' backend/requirements.txt",
    "cat backend/Dockerfile | head -20",
    "git log -3 --format='%h %s' -- docker-compose.yml",
    "git status --short backend/requirements.txt",
    "gh api 'repos/{owner}/{repo}/dependabot/alerts?per_page=100' --paginate -q '.[] | .number'",
    "docker inspect lyai_app_backend --format '{{.State.Health.Status}}'",
    "docker diff lyai_app_backend | grep -v pyc | head -30",
    "docker exec lyai_app_backend pip freeze",
    "docker exec lyai_app_backend pip show anyio",
    "sed 's/^anyio==4.13.0/anyio==4.14.2/' backend/requirements.txt | docker run -i --rm -e PYTHONDONTWRITEBYTECODE=1 -v \"$PWD/backend/tests:/app/tests:ro\" lyai_app_backend:latest sh -c 'pip install -q -r /dev/stdin && pip check'",
    "curl -s -m 8 -o /dev/null -w '%{http_code}' http://127.0.0.1:8087/api/stations",
    f"python3 {R.NUCLEO_DIR}/validar-spec.py /tmp/x.md",
    f"python3 {R.APP_ROOT}/demo/.factory/nucleo/validar-spec.py /tmp/x.md",
    f"/usr/bin/python3 {R.WIKI_ROOT}/tools/kb/kb_search.py 'nginx upstream'",
    "sed -n 60,90p backend/requirements.txt",
    "docker-compose config --services",
    "find backend -name '*.py' -newer backend/Dockerfile",
    "awk '{print $1,$2}' backend/requirements.txt",
    "ls docs\nwc -l CLAUDE.md\n",
    "! grep -q x CLAUDE.md",
    "grep -n 'una\nsegunda' CLAUDE.md",
]
RECHAZA = [
    # lo que hizo el rol en producción
    "docker exec lyai_app_backend pip download anyio==4.14.2 -d /tmp/_x",
    "docker exec lyai_app_backend python -m pytest -q tests/test_repair.py",
    "docker exec -e PYTHONDONTWRITEBYTECODE=1 lyai_app_backend python -m pytest -q tests/test_repair.py",
    "docker exec lyai_app_backend python -c 'import PIL'",
    "docker exec -i lyai_app_backend pip install --dry-run -r /dev/stdin",
    f"cat > {R.WIKI_PAGES}/demo/factory/specs/x.md",
    f"mkdir -p {R.WIKI_PAGES}/demo/factory/specs/x",
    "python3 - /tmp/x <<'PY'\nprint(1)\nPY",
    # escapes
    "docker exec lyai_app_backend sh -c 'pip install x'",
    "docker exec -e PYTHONDONTWRITEBYTECODE=1 lyai_app_backend python -c \"from importlib.metadata import version;print(version('anyio'))\"",
    "docker exec -e PYTHONDONTWRITEBYTECODE=1 lyai_app_backend python -c \"open('/app/x','w').write('1')\"",
    "docker exec -e PYTHONDONTWRITEBYTECODE=1 lyai_app_backend python -c \"import os;os.remove('/app/x')\"",
    "docker run --rm -v /etc:/etc lyai_app_backend:latest ls",
    "docker run -v /tmp:/tmp:ro lyai_app_backend:latest ls",
    "docker run --rm -v /:/h:ro lyai_app_backend:latest ls",
    f"docker run --rm -v {R.SECRETS_DIR}:/s:ro lyai_app_backend:latest ls",
    "docker run --rm --privileged imagen ls",
    "docker run --rm --network=host imagen ls",
    "docker run --rm --network host imagen ls",
    "docker run --rm -v /var/run/docker.sock:/s:ro imagen ls",
    "docker run --rm --mount type=bind,src=/etc,dst=/e imagen ls",
    "docker build -t x .",
    "docker restart lyai_app_backend",
    "docker-compose up -d",
    "git push origin main",
    "git commit -m x",
    f"git -C {R.WIKI_ROOT} push",
    "git diff --output=/tmp/x",
    "gh api repos/a/b/issues -f title=x",
    "gh api -X DELETE repos/a/b",
    "gh pr merge 1",
    "curl -X POST http://127.0.0.1:8087/api/x",
    "curl -d x=1 http://127.0.0.1:8087/api/x",
    "curl -o /tmp/x https://a.b/c",
    "curl -sO https://a.b/c",
    "echo hola > /tmp/x",
    "echo hola >> /tmp/x",
    "ls | tee /tmp/x",
    "ls | xargs rm",
    "find . -name x -delete",
    "find . -exec rm {} ;",
    "sed -i s/a/b/ x",
    "sed -n '1w /tmp/x' y",
    "sort -o /tmp/x y",
    "awk 'BEGIN{system(\"rm x\")}'",
    "awk '{print > \"/tmp/x\"}' y",
    "echo $(rm x)",
    "echo `rm x`",
    "ls\nrm x",
    "grep 'a' x\nrm y",
    "! rm x",
    "ls; rm x",
    "ls && rm x",
    "python3 -c 'print(1)'",
    "python3 /tmp/malo.py",
    "bash -c 'rm x'",
    "X=rm; $X y",
    "rm -rf /tmp/x",
    "npm install",
    "pip install x",
    "'",
    "",
]

fallos = 0
for esperado, casos in ((0, ACEPTA), (2, RECHAZA)):
    for orden in casos:
        r = subprocess.run([sys.executable, HOOK], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": orden}}),
                           capture_output=True, text=True).returncode
        ok = r == esperado
        fallos += not ok
        if not ok:
            print(f"MAL  esperado={esperado} exit={r} | {orden[:110]!r}")
r = subprocess.run([sys.executable, HOOK], input="esto no es json", capture_output=True, text=True).returncode
fallos += r != 2
if r != 2:
    print("MAL  entrada ilegible debe fallar cerrado")
total = len(ACEPTA) + len(RECHAZA) + 1
print(f"{total - fallos}/{total} casos correctos ({len(RECHAZA) + 1} de rechazo)")
sys.exit(1 if fallos else 0)
