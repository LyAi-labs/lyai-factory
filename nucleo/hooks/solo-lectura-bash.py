#!/usr/bin/env python3
"""Hook PreToolUse (Bash) del rol Spec writer: lista blanca de órdenes que no modifican nada.

POR QUE (2026-10-30): constitución O6. El rol tenía «solo lectura» solo en su prompt y, en su primera
ejecución real, hizo `pip download` y `pytest` dentro del contenedor de producción y reescribió una spec
por Bash. Bloquea (exit 2) todo lo que no esté en la lista; falla CERRADO si no entiende la orden.
Para probar instalaciones o tests: `docker run --rm` con todos los montajes `:ro`.

NO es una frontera de seguridad (SEC-004): evita accidentes y obediencia a datos no confiables, no a un
atacante decidido. El guarda global secrets-read-guard.py sigue vigilando los secretos.
Pruebas: tests/test_solo_lectura_bash.py
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.dirname(_o.path.abspath(__file__)))); import rutas as R  # noqa: E401,E402
import json
import re
import shlex
import sys

SIMPLES = {"ls", "cat", "head", "tail", "grep", "rg", "wc", "uniq", "cut", "tr", "diff", "stat", "test",
           "date", "echo", "printf", "which", "jq", "file", "cd", "true", "basename", "dirname", "realpath"}
GIT = {"status", "diff", "log", "show", "blame", "ls-files", "grep", "rev-parse", "remote", "check-ignore"}
DOCKER = {"ps", "inspect", "images", "logs", "diff", "version"}
PY_SCRIPTS_EXACT = {str(R.NUCLEO_DIR / "validar-spec.py"), str(R.WIKI_ROOT / "tools/kb/kb_search.py")}
PY_SCRIPTS_SUFFIX = ("/.factory/nucleo/validar-spec.py", "/scripts/factory/validar-spec.py")
PY_PELIGRO = re.compile(r"open\(|\bwrite|\bos\b|subprocess|shutil|pathlib|socket|exec\(|eval\(|__import__|\.system")
SEPARADORES = {"&&", "||", ";", "|"}


class No(Exception):
    pass


def saltos_a_separador(orden):
    """Un salto de línea fuera de comillas separa comandos: shlex lo trataría como un espacio y `ls\\nrm x` pasaría por un solo `ls`."""
    out, comilla = [], None
    for ch in orden:
        if comilla:
            comilla = None if ch == comilla else comilla
        elif ch in "'\"":
            comilla = ch
        elif ch == "\n":
            ch = " ; "
        out.append(ch)
    return "".join(out)


def trocear(orden):
    """Parte la orden en comandos. Rechaza lo que no se puede analizar con seguridad."""
    if "$(" in orden or "`" in orden or "<(" in orden or ">(" in orden or "<<" in orden:
        raise No("sustitución de órdenes y heredocs no están permitidos")
    lx = shlex.shlex(saltos_a_separador(orden), posix=True, punctuation_chars=True)
    lx.whitespace_split = True
    lx.commenters = ""
    comandos, actual = [], []
    toks = list(lx)
    i = 0
    while i < len(toks):
        t = toks[i]
        if t in SEPARADORES:
            comandos.append(actual)
            actual = []
        elif set(t) <= set("<>&|;()"):
            # Solo se admite tirar la salida: 2>/dev/null, >/dev/null, 2>&1
            sig = toks[i + 1] if i + 1 < len(toks) else ""
            if t == ">" and sig == "/dev/null":
                i += 1
            elif t == ">&" and sig == "1":
                i += 1
            else:
                raise No(f"redirección u operador no permitido: {t} {sig}")
            if actual and actual[-1] == "2":
                actual.pop()
        else:
            actual.append(t)
        i += 1
    comandos.append(actual)
    comandos = [c[1:] if c[:1] == ["!"] else c for c in comandos if c]
    if not comandos or any(not c for c in comandos):
        raise No("orden vacía o mal formada")
    return comandos


def revisar_find(a):
    malo = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}
    if malo & set(a):
        raise No("find solo para listar (sin -delete ni -exec)")


def revisar_sed(a):
    if any(x.startswith("-") and x != "-n" and x != "-E" for x in a):
        raise No("sed solo con -n o -E (nada de -i)")
    guiones = [x for x in a if not x.startswith("-")]
    guion = guiones[0] if guiones else ""
    if not re.fullmatch(r"\d+(,\d+)?p|/[^/]*/(,/[^/]*/)?p|s/[^/]*/[^/]*/g?", guion):
        raise No("sed: solo imprimir rangos o sustituir hacia la salida")


def revisar_awk(a):
    if any(x.startswith("-") for x in a):
        raise No("awk sin opciones")
    if a and re.search(r"system|getline|>|\|", a[0]):
        raise No("awk sin system, getline ni redirecciones")


def revisar_sort(a):
    if any(re.fullmatch(r"-[a-zA-Z]*o.*", x) or x.startswith("--output") or x.startswith("--compress") for x in a):
        raise No("sort sin -o")


def revisar_python(a):
    if not a:
        raise No("python solo para validar-spec.py y kb_search.py (con Python del sistema)")
    script = a[0]
    if script not in PY_SCRIPTS_EXACT and not script.endswith(PY_SCRIPTS_SUFFIX):
        raise No("python solo para validar-spec.py y kb_search.py (con Python del sistema)")


def revisar_git(a):
    if not a or a[0] not in GIT:
        raise No(f"git solo de lectura: {sorted(GIT)}")
    if a[0] == "grep" and any(x.startswith(("-O", "--open-files-in-pager")) for x in a):
        raise No("git grep sin abrir paginador")
    if a[0] == "remote" and a[1:2] not in (["-v"], ["get-url"], []):
        raise No("git remote solo para ver")
    if any(x == "--output" or x.startswith("--output=") or x == "--ext-diff" for x in a):
        raise No("git sin --output ni --ext-diff")


def revisar_gh(a):
    if a[:1] == ["api"]:
        for x in a[1:]:
            if x in ("-f", "-F", "--input", "-X", "--method") or x.startswith(("--method=", "--input=", "-X", "--field", "--raw-field")):
                raise No("gh api solo GET")
        return
    if a[:2] in (["run", "list"], ["run", "view"], ["issue", "view"], ["issue", "list"], ["pr", "view"], ["pr", "list"]):
        return
    raise No("gh solo de lectura")


def revisar_curl(a):
    """Lista blanca: GET http(s), sin escribir nada. Lo no listado (-so, -D, -c, --trace, file://…) se rechaza."""
    urls, i = 0, 0
    while i < len(a):
        x = a[i]
        if x in ("-o", "--output"):
            if a[i + 1:i + 2] != ["/dev/null"]:
                raise No("curl solo con -o /dev/null")
            i += 2
            continue
        if x in ("-w", "--write-out", "-m", "--max-time", "--connect-timeout"):
            i += 2
            continue
        if x in ("--head", "--silent", "--show-error", "--location", "--fail"):
            i += 1
            continue
        if x.startswith("-"):
            if not re.fullmatch(r"-[sSILfk]+", x):
                raise No(f"curl: opción no permitida {x}")
            i += 1
            continue
        if not re.match(r"https?://", x, re.I):
            raise No("curl solo a http(s)")
        urls += 1
        i += 1
    if not urls:
        raise No("curl sin URL")


def revisar_docker_exec(a):
    if len(a) < 3 or a[0].startswith("-"):
        raise No("docker exec sin opciones")
    if a[1:3] in (["pip", "show"], ["pip", "freeze"], ["pip", "check"]):
        return
    raise No("en un contenedor vivo solo `pip show|freeze|check`; para probar: `docker run --rm` con montajes :ro")


def revisar_docker_run(a):
    """Lista blanca de opciones hasta la imagen. --mount, --volumes-from, --device, -u… quedan fuera."""
    if "--rm" not in a:
        raise No("docker run exige --rm")
    i = 0
    while i < len(a) and a[i].startswith("-"):
        x = a[i]
        if x == "--rm":
            i += 1
        elif x in ("-v", "--volume"):
            v = a[i + 1] if i + 1 < len(a) else ""
            origen = v.split(":", 1)[0].rstrip("/")
            if not v.endswith(":ro") or "docker.sock" in v or origen in ("", "/", "/etc", "/root", "/home", _o.path.expanduser("~"), str(R.STATE_DIR.parent), str(R.STATE_DIR), str(R.SECRETS_DIR)) or "secrets" in origen:
                raise No("docker run: todos los montajes :ro, dentro del proyecto y nunca docker.sock ni secretos")
            i += 2
        elif x in ("-w", "--workdir"):
            i += 2
        elif x in ("-i", "--interactive"):
            i += 1
        elif x in ("-e", "--env") and re.fullmatch(r"[A-Z0-9_]+=[\w.:/-]*", (a[i + 1:i + 2] or [""])[0]):
            i += 2
        elif x == "--network":
            if a[i + 1:i + 2] not in (["none"], ["bridge"]):
                raise No("docker run: red none o bridge")
            i += 2
        else:
            raise No(f"docker run: opción no permitida {x}")
    if i >= len(a):
        raise No("docker run sin imagen")


def revisar_docker(a):
    if a[:2] == ["image", "inspect"]:
        return
    if a[:1] == ["exec"]:
        return revisar_docker_exec(a[1:])
    if a[:1] == ["run"]:
        return revisar_docker_run(a[1:])
    if a[:1] and a[0] in DOCKER:
        return
    raise No(f"docker solo de lectura: {sorted(DOCKER)}, exec limitado y run --rm")


def revisar_comando(c):
    prog, args = c[0], c[1:]
    if prog in SIMPLES:
        if prog == "tail" and any(re.fullmatch(r"-[a-zA-Z0-9]*[fF][a-zA-Z0-9]*", x) or x.startswith("--follow") or x.startswith("--retry") for x in args):
            raise No("tail -f no termina")
        if prog == "date" and any(x.startswith(("-s", "--set")) for x in args):
            raise No("date no cambia la hora")
        if prog == "uniq" and len([x for x in args if not x.startswith("-")]) > 1:
            raise No("uniq sin fichero de salida")
        if prog == "rg" and any(x.startswith(("--pre", "--hostname-bin")) for x in args):
            raise No("rg sin ejecutar preprocesadores")
        if prog == "file" and any(x.startswith(("-C", "--compile")) for x in args):
            raise No("file sin compilar")
        return
    revisores = {"find": revisar_find, "sed": revisar_sed, "awk": revisar_awk, "sort": revisar_sort,
                 "/usr/bin/python3": revisar_python, "python3": revisar_python, "git": revisar_git,
                 "gh": revisar_gh, "curl": revisar_curl, "docker": revisar_docker}
    if prog in revisores:
        return revisores[prog](args)
    if prog == "docker-compose" and args[:1] in (["config"], ["version"], ["ps"]):
        return
    raise No(f"orden fuera de la lista de solo lectura: {prog}")


def veredicto(orden):
    """None si se permite; texto con el motivo si se rechaza."""
    try:
        for c in trocear(orden):
            revisar_comando(c)
    except No as e:
        return str(e)
    except Exception as e:
        return f"no se pudo analizar la orden ({e})"
    return None


if __name__ == "__main__":
    try:
        d = json.load(sys.stdin)
        orden = (d.get("tool_input") or {}).get("command") or ""
    except Exception:
        sys.stderr.write("🔒 Spec writer: entrada ilegible, Bash bloqueado\n")
        sys.exit(2)
    motivo = veredicto(orden) if orden else "orden vacía"
    if motivo:
        sys.stderr.write(f"🔒 Spec writer solo lee ({motivo}). Bloqueado: {orden[:200]}\n")
        sys.exit(2)
    sys.exit(0)
