#!/usr/bin/env python3
"""harness_audit · Validador determinista de la superficie de harness (sin modelos, coste $0).

Audita ficheros always-on (CLAUDE.md, AGENTS.md, GEMINI.md, RULES-*.md), skills (SKILL.md),
scripts de soporte (*.py) y configuracion de hooks (*.json):
  - presupuesto de caracteres always-on (evita inflar contexto en cada turno),
  - frontmatter YAML obligatorio en skills (name/description) y deteccion de skills sin trigger,
  - referencias rotas a scripts Python/Bash invocados desde instrucciones o skills,
  - compilacion sintactica (`compile`) de scripts Python,
  - validez de ficheros JSON de hooks y existencia de comandos referenciados.

Solo lectura: nunca modifica ficheros ni ejecuta codigo externo.
Uso: harness_audit.py [--repo DIR] [--skills DIR ...] [--always-on F ...] [--hooks F ...] [--json] [--estricto]
"""
import argparse
import json
import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "nucleo"))
try:
    from entrada import scrub  # noqa: E402
except Exception:  # pragma: no cover
    def scrub(t):
        return str(t)

TOPE_ALWAYS_ON_REPO = 16_000
TOPE_ALWAYS_ON_GLOBAL = 36_000
TOPE_FICHERO_AGENTS = 10_000

_RX_FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---(?:\s*\n|\Z)", re.S)
_RX_NAME = re.compile(r"^name:\s*['\"]?([^\s'\"]+)['\"]?\s*$", re.M)
_RX_DESC = re.compile(r"^description:\s*\S", re.M)
_RX_SCRIPT_REF = re.compile(
    r"(?:python3?|bash|sh)\s+(?:-u\s+)?([~/A-Za-z0-9_.\-/]+\.(?:py|sh))\b"
)
_RX_PLACEHOLDER = re.compile(r"[<{\[]|\$\{|%\(|example|ejemplo|tu_|your_|<ruta>|script\.py", re.I)


def _leer(path):
    try:
        with open(path, encoding="utf8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def auditar_always_on(rutas, *, tope_chars=TOPE_ALWAYS_ON_REPO, etiqueta="always_on"):
    """Mide presupuesto always-on y detecta ficheros vacios o ausentes."""
    errores = []
    avisos = []
    ficheros = []
    total = 0
    texto_combinado = []

    for r in rutas:
        ruta = os.path.expanduser(str(r))
        if not os.path.isfile(ruta):
            continue
        txt = _leer(ruta)
        if txt is None:
            errores.append(f"{etiqueta}: no se pudo leer {ruta}")
            continue
        n = len(txt)
        total += n
        texto_combinado.append(txt)
        ficheros.append({"ruta": ruta, "chars": n, "lineas": txt.count("\n") + (1 if txt else 0)})
        if not txt.strip():
            errores.append(f"{etiqueta}: fichero always-on vacio ({ruta})")
        elif os.path.basename(ruta) == "AGENTS.md" and n > TOPE_FICHERO_AGENTS:
            avisos.append(
                f"{etiqueta}: {ruta} tiene {n:,} chars (>{TOPE_FICHERO_AGENTS:,}; conviene mantener AGENTS.md compacto)"
            )

    if total > tope_chars:
        avisos.append(
            f"{etiqueta}: presupuesto always-on excedido ({total:,} chars > tope {tope_chars:,})"
        )

    return {
        "etiqueta": etiqueta,
        "total_chars": total,
        "tope_chars": tope_chars,
        "excede_tope": total > tope_chars,
        "ficheros": ficheros,
        "texto": "\n\n".join(texto_combinado),
        "errores": errores,
        "avisos": avisos,
    }


def _comprobar_compilacion_py(ruta_py):
    src = _leer(ruta_py)
    if src is None:
        return f"no se pudo leer {ruta_py}"
    try:
        compile(src, ruta_py, "exec")
    except (SyntaxError, ValueError) as exc:
        if isinstance(exc, SyntaxError):
            return f"{ruta_py} no compila: SyntaxError {exc.msg} (linea {exc.lineno})"
        return f"{ruta_py} no compila: {type(exc).__name__}: {exc}"
    return ""


def _refs_scripts_rotas(texto, base_dir, *, raiz_extra=None):
    """Detecta referencias a scripts locales (.py/.sh) inexistentes, ignorando placeholders de ejemplo."""
    rotas = []
    vistos = set()
    for m in _RX_SCRIPT_REF.finditer(texto or ""):
        ref = m.group(1).strip()
        if ref in vistos or _RX_PLACEHOLDER.search(ref):
            continue
        vistos.add(ref)
        if ref.startswith(("~/", "/")):
            cand = os.path.expanduser(ref)
            if not os.path.exists(cand):
                rotas.append(ref)
        else:
            cands = [os.path.join(base_dir, ref)]
            if raiz_extra:
                cands.append(os.path.join(raiz_extra, ref))
            if not any(os.path.exists(c) for c in cands):
                rotas.append(ref)
    return rotas


def auditar_skills(skills_dirs, *, always_on_texto="", comprobar_triggers=False):
    """Audita directorios de skills (<dir>/<skill>/SKILL.md y sus scripts/*.py)."""
    errores = []
    avisos = []
    skills = []

    for sdir_raw in skills_dirs:
        sdir = os.path.expanduser(str(sdir_raw))
        if not os.path.isdir(sdir):
            continue
        for nombre in sorted(os.listdir(sdir)):
            sub = os.path.join(sdir, nombre)
            if not os.path.isdir(sub):
                continue
            skill_md = os.path.join(sub, "SKILL.md")
            if not os.path.isfile(skill_md):
                continue
            txt = _leer(skill_md) or ""
            fm_m = _RX_FRONTMATTER.search(txt[:2000])
            fm = fm_m.group(1) if fm_m else ""
            tiene_desc = bool(_RX_DESC.search(fm))
            m_name = _RX_NAME.search(fm)
            fm_name = m_name.group(1) if m_name else ""

            if not fm_m:
                errores.append(f"skill {nombre} ({skill_md}): falta frontmatter YAML ---")
            else:
                if not tiene_desc:
                    errores.append(f"skill {nombre} ({skill_md}): falta `description:` en frontmatter")
                if not fm_name:
                    avisos.append(f"skill {nombre} ({skill_md}): falta `name:` en frontmatter")

            sin_trigger = False
            if comprobar_triggers and always_on_texto:
                claves = {nombre, fm_name} - {""}
                if not any(c in always_on_texto for c in claves):
                    sin_trigger = True
                    avisos.append(
                        f"skill `{nombre}` no aparece nombrada en texto always-on (posible peso muerto si no hay catalogo dinamico)"
                    )

            rotas = _refs_scripts_rotas(txt, sub, raiz_extra=os.path.dirname(sdir))
            for ref in rotas:
                errores.append(f"skill {nombre} ({skill_md}): referencia a script inexistente `{ref}`")

            scripts_dir = os.path.join(sub, "scripts")
            n_scripts = 0
            if os.path.isdir(scripts_dir):
                for raiz_s, dirs_s, fs in os.walk(os.path.realpath(scripts_dir)):
                    dirs_s[:] = [x for x in dirs_s if x not in ("__pycache__", ".git", "node_modules", ".venv")]
                    for fn in sorted(fs):
                        if fn.endswith(".py"):
                            n_scripts += 1
                            err = _comprobar_compilacion_py(os.path.join(raiz_s, fn))
                            if err:
                                errores.append(err)

            skills.append({
                "nombre": nombre,
                "frontmatter_name": fm_name,
                "ruta": skill_md,
                "chars": len(txt),
                "tiene_description": tiene_desc,
                "sin_trigger": sin_trigger,
                "scripts_py": n_scripts,
                "refs_rotas": rotas,
            })

    return {
        "total": len(skills),
        "skills": skills,
        "errores": errores,
        "avisos": avisos,
    }


def _extraer_comandos_hooks(obj):
    """Extrae strings `command` de esquemas de hooks estilo Claude Code / Gemini / Codex."""
    cmds = []
    if isinstance(obj, dict):
        if isinstance(obj.get("command"), str):
            cmds.append(obj["command"])
        for v in obj.values():
            cmds.extend(_extraer_comandos_hooks(v))
    elif isinstance(obj, list):
        for it in obj:
            cmds.extend(_extraer_comandos_hooks(it))
    return cmds


def auditar_hooks(rutas_json):
    """Valida JSON de hooks y verifica que los ejecutables con ruta absoluta existan."""
    errores = []
    avisos = []
    ficheros = []

    for r in rutas_json:
        ruta = os.path.expanduser(str(r))
        if not os.path.isfile(ruta):
            continue
        txt = _leer(ruta)
        if txt is None:
            errores.append(f"hooks: no se pudo leer {ruta}")
            continue
        try:
            doc = json.loads(txt)
        except json.JSONDecodeError as exc:
            errores.append(f"hooks: JSON invalido en {ruta}: {exc}")
            ficheros.append({"ruta": ruta, "valido": False, "comandos": 0})
            continue
        if not isinstance(doc, dict):
            errores.append(f"hooks: raiz no es objeto JSON en {ruta}")
            ficheros.append({"ruta": ruta, "valido": False, "comandos": 0})
            continue

        hooks_root = doc.get("hooks", doc)
        cmds = _extraer_comandos_hooks(hooks_root)
        for cmd in cmds:
            partes = cmd.strip().split()
            if not partes:
                errores.append(f"hooks ({ruta}): comando vacio")
                continue
            for tok in partes[:2]:
                tok_clean = tok.strip("'\"")
                if tok_clean.startswith(("~/", "/")):
                    cand = os.path.expanduser(tok_clean)
                    if not os.path.exists(cand):
                        errores.append(f"hooks ({ruta}): objetivo inexistente `{tok_clean}`")
                    elif cand.endswith((".py",)) and os.path.isfile(cand):
                        err = _comprobar_compilacion_py(cand)
                        if err:
                            errores.append(f"hooks ({ruta}): {err}")
        ficheros.append({"ruta": ruta, "valido": True, "comandos": len(cmds)})

    return {"ficheros": ficheros, "errores": errores, "avisos": avisos}


def auditar_scripts_dir(dirs):
    """Compila todos los .py bajo los directorios de scripts indicados."""
    errores = []
    total = 0
    for d_raw in dirs:
        d = os.path.expanduser(str(d_raw))
        if not os.path.isdir(d):
            continue
        for raiz_s, dirs_s, fs in os.walk(d):
            dirs_s[:] = [x for x in dirs_s if x not in ("__pycache__", ".git", "node_modules", ".venv")]
            for fn in sorted(fs):
                if not fn.endswith(".py"):
                    continue
                total += 1
                err = _comprobar_compilacion_py(os.path.join(raiz_s, fn))
                if err:
                    errores.append(err)
    return {"total_py": total, "errores": errores}


def auditar_superficie(
    *,
    repo_dir=None,
    always_on_paths=None,
    skills_dirs=None,
    hooks_files=None,
    scripts_dirs=None,
    tope_always_on=TOPE_ALWAYS_ON_REPO,
    comprobar_triggers=False,
):
    """Auditoria completa de una superficie de harness (repo concreto o configuracion global)."""
    ao_rutas = list(always_on_paths or [])
    sk_dirs = list(skills_dirs or [])
    hk_files = list(hooks_files or [])
    sc_dirs = list(scripts_dirs or [])

    if repo_dir:
        rdir = os.path.abspath(os.path.expanduser(str(repo_dir)))
        for fn in ("AGENTS.md", "CLAUDE.md", "GEMINI.md"):
            p = os.path.join(rdir, fn)
            if os.path.isfile(p) and p not in ao_rutas:
                ao_rutas.append(p)
        for rel_sk in (".claude/skills", ".agents/skills", "skills"):
            p = os.path.join(rdir, rel_sk)
            if os.path.isdir(p) and p not in sk_dirs:
                sk_dirs.append(p)
        for rel_hk in (".claude/settings.json", ".codex/hooks.json"):
            p = os.path.join(rdir, rel_hk)
            if os.path.isfile(p) and p not in hk_files:
                hk_files.append(p)
        for rel_sc in ("scripts", "nucleo"):
            p = os.path.join(rdir, rel_sc)
            if os.path.isdir(p) and p not in sc_dirs:
                sc_dirs.append(p)

    ao = auditar_always_on(ao_rutas, tope_chars=tope_always_on, etiqueta="always_on")
    sk = auditar_skills(sk_dirs, always_on_texto=ao["texto"], comprobar_triggers=comprobar_triggers)
    hk = auditar_hooks(hk_files)
    sc = auditar_scripts_dir(sc_dirs)

    errores = ao["errores"] + sk["errores"] + hk["errores"] + sc["errores"]
    avisos = ao["avisos"] + sk["avisos"] + hk["avisos"]

    ao_res = {k: v for k, v in ao.items() if k != "texto"}
    return {
        "ok": len(errores) == 0,
        "errores": [scrub(e) for e in errores],
        "avisos": [scrub(a) for a in avisos],
        "always_on": ao_res,
        "skills": {k: v for k, v in sk.items() if k not in ("errores", "avisos")},
        "hooks": {k: v for k, v in hk.items() if k not in ("errores", "avisos")},
        "scripts": sc,
    }


def markdown(informe):
    estado = "OK" if informe.get("ok") else "CON ERRORES"
    ao = informe.get("always_on") or {}
    sk = informe.get("skills") or {}
    hk = informe.get("hooks") or {}
    sc = informe.get("scripts") or {}
    L = [
        f"# Auditoría determinista de harness · {estado}",
        "",
        f"- **Always-on**: {ao.get('total_chars', 0):,} / {ao.get('tope_chars', 0):,} chars ({len(ao.get('ficheros', []))} ficheros)",
        f"- **Skills**: {sk.get('total', 0)} inspeccionadas",
        f"- **Hooks JSON**: {len(hk.get('ficheros', []))} ficheros",
        f"- **Scripts Python compilados**: {sc.get('total_py', 0)}",
        "",
        f"## Errores ({len(informe.get('errores', []))})",
    ]
    L += [f"- {e}" for e in informe.get("errores", [])] or ["- ninguno"]
    L += ["", f"## Avisos ({len(informe.get('avisos', []))})"]
    L += [f"- {a}" for a in informe.get("avisos", [])] or ["- ninguno"]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Auditoria determinista de superficie de harness (sin modelos, $0).")
    ap.add_argument("--repo", help="Directorio del repositorio a auditar")
    ap.add_argument("--always-on", action="append", default=[], help="Fichero always-on adicional")
    ap.add_argument("--skills", action="append", default=[], help="Directorio de skills a auditar")
    ap.add_argument("--hooks", action="append", default=[], help="Fichero JSON de hooks a validar")
    ap.add_argument("--scripts", action="append", default=[], help="Directorio de scripts .py a compilar")
    ap.add_argument("--tope", type=int, default=TOPE_ALWAYS_ON_REPO, help="Tope de caracteres always-on")
    ap.add_argument("--comprobar-triggers", action="store_true", help="Avisar si una skill no se nombra en always-on")
    ap.add_argument("--json", action="store_true", help="Salida JSON")
    ap.add_argument("--estricto", action="store_true", help="Exit 1 si hay errores")
    a = ap.parse_args(argv)

    inf = auditar_superficie(
        repo_dir=a.repo,
        always_on_paths=a.always_on,
        skills_dirs=a.skills,
        hooks_files=a.hooks,
        scripts_dirs=a.scripts,
        tope_always_on=a.tope,
        comprobar_triggers=a.comprobar_triggers,
    )
    print(json.dumps(inf, ensure_ascii=False, indent=2) if a.json else markdown(inf))
    return 1 if (a.estricto and not inf["ok"]) else 0


if __name__ == "__main__":
    sys.exit(main())
