"""Tests deterministas de router.skills_para() y su inyección en _cargar_papel (revisión agy 2026-11-26)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "nucleo"))
import router  # noqa: E402
import orquestar  # noqa: E402

fallos = []


def check(nombre, cond):
    print(("OK  " if cond else "FALLO ") + nombre)
    if not cond:
        fallos.append(nombre)


with tempfile.TemporaryDirectory() as d:
    for sk, cuerpo in {"lyai-secreto": "SECRETO-X", "lyai-verificar-causa": "VERIFICA-Y" * 10}.items():
        os.makedirs(os.path.join(d, sk))
        with open(os.path.join(d, sk, "SKILL.md"), "w", encoding="utf8") as f:
            f.write(f"---\nname: {sk}\ndescription: x\n---\n{cuerpo}\n")
    router.SKILLS_DIR = d

    t = router.skills_para("factory-builder")
    check("builder recibe sus skills", "SECRETO-X" in t and "VERIFICA-Y" in t)
    check("sin frontmatter", "description: x" not in t)
    check("cabecera de precedencia", "Prevalecen" in t)
    check("rol sin skills -> vacío", router.skills_para("factory-rev-ui") == "")
    check("nombre desconocido -> vacío", router.skills_para("otro") == "" and router.skills_para(None) == "")
    check("skill que no existe se omite", "lyai-exposicion-publica" not in router.skills_para("factory-rev-seguridad"))

    router.SKILLS_MAX_CHARS = 60
    t = router.skills_para("factory-builder")
    check("truncado nunca deja <skill> abierta", t.count("<skill") == t.count("</skill>"))
    check("truncado omite la que no cabe", "VERIFICA-Y" not in t and "SECRETO-X" in t)
    router.SKILLS_MAX_CHARS = 12000

    orquestar.proyecto.docs_dir = lambda: d  # sin agents/<nombre>.md -> camino fallback
    p = orquestar._cargar_papel("factory-builder", "ORDEN-FINAL")
    check("fallback: skills ANTES del prompt", p.index("SECRETO-X") < p.index("ORDEN-FINAL"))
    check("fallback sin skills = prompt tal cual", orquestar._cargar_papel("factory-rev-ui", "P") == "P")
    os.makedirs(os.path.join(d, "agents"))
    with open(os.path.join(d, "agents", "factory-builder.md"), "w", encoding="utf8") as f:
        f.write("---\nname: b\n---\nPAPEL-Z\n")
    p = orquestar._cargar_papel("factory-builder", "ORDEN-FINAL")
    check("con papel: papel < skills < prompt", p.index("PAPEL-Z") < p.index("SECRETO-X") < p.index("ORDEN-FINAL"))

    check("skills_texto([]) vacío", router.skills_texto([]) == "")

# Revisores Gemini: sin skills (solo leen el diff; A7, revisión agy 2026-11-28).
import revisor_gemini  # noqa: E402
check("revisor_gemini no inyecta skills", "skills_" not in open(revisor_gemini.__file__, encoding="utf8").read())

# Sin PyYAML: igualdad estructural con PyYAML en TODOS los agentes y fallo cerrado (2026-11-28).
import glob  # noqa: E402
_y = router.yaml
_agentes = sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "agents", "*.md")))
try:
    for _f in _agentes:
        _raw = open(_f, encoding="utf8").read()
        router.yaml = None
        _sin, _ = router._parse_frontmatter(_raw)
        router.yaml = _y
        if _y is not None:
            _con, _ = router._parse_frontmatter(_raw)
            check(f"hooks iguales con/sin PyYAML: {os.path.basename(_f)}", _sin.get("hooks") == _con.get("hooks"))
        if "\nhooks:" in _raw.split("\n---", 2)[0]:
            check(f"sin PyYAML conserva hooks: {os.path.basename(_f)}", "/nucleo/hooks/" in str(_sin.get("hooks")))
    router.yaml = None
    _H = ["PreToolUse:", "  - matcher: \"Bash\"", "    hooks:", "      - type: command", "        command: /x/a.py"]
    check("mini_yaml válido", router._mini_yaml(_H) == {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "/x/a.py"}]}]})
    check("mini_yaml: 2.º hook mal sangrado -> None", router._mini_yaml(_H + ["         command: /x/b.py"]) is None)
    check("mini_yaml: lista compacta -> None", router._mini_yaml(["PreToolUse:", "- matcher: Bash"]) is None)
    check("mini_yaml: dos espacios tras '-' -> None", router._mini_yaml(["PreToolUse:", "  -  matcher: Bash"]) is None)
    check("mini_yaml: tab -> None", router._mini_yaml(["PreToolUse:", "\t- matcher: Bash"]) is None)
    with tempfile.TemporaryDirectory() as d2:
        os.makedirs(os.path.join(d2, "agents"))
        with open(os.path.join(d2, "agents", "factory-rev-x.md"), "w", encoding="utf8") as f:
            f.write("---\nname: x\nhooks:\n- matcher: Bash\n---\ncuerpo\n")
        try:
            router.agente_json_doc("factory-rev-x", docs_dir=d2)
            check("hooks ilegibles -> no arranca", False)
        except RuntimeError:
            check("hooks ilegibles -> no arranca", True)
finally:
    router.yaml = _y

print(f"fallos {len(fallos)}")
sys.exit(1 if fallos else 0)
