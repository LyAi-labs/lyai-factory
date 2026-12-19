#!/usr/bin/env python3
"""Router de riesgo: por codigo, sin modelos. Decide la via segun lo que TOCA el diff, no segun lo que dice la spec.
Las reglas especificas de cada proyecto se cargan desde .factory/proyecto.json (seccion riesgo)."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import os
import time
import shutil
import json
import re
import sys
try:
    import yaml  # noqa: E402
except ImportError:
    yaml = None

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proyecto  # noqa: E402
try:
    import gateway_local  # noqa: E402
except ImportError:
    gateway_local = None

# Lo que siempre exige PR en cualquier proyecto (constitucion A8 y A15)
SENSIBLE_BASE = [
    (r"^backend/|^server/|^src/server/", "backend"),
    (r"(^|/)docker-compose|(^|/)Dockerfile", "infra"),
    (r"^\.github/", "CI"),
    (r"(^|/)\.env|secret|\.(pem|key|p12|pfx)$|(^|/)id_(rsa|ed25519)|credentials", "secretos"),
    (r"^infra/|traefik|routes\.yml", "routing"),
    (r"\.(sql)$|migrat", "datos"),
    (r"package(-lock)?\.json$|requirements.*\.txt$", "dependencias"),
    (r"[Aa]lert", "alertas oficiales"),
    (r"^((\.factory|nucleo|hooks|bin|scripts/factory|docs/(factory|contratos|roles)|\.claude)/|docs/(constitucion\.md|estado\.json|modelos\.json|proyecto\.schema\.json)$)", "la propia fabrica"),
]
VISUAL_DEFAULT = r"^(frontend/|apps/web/|factory-os/apps/web/)?(app|src/(components|ui|screens|views|utils/i18n\.ts)|assets|public)/|\.(png|jpe?g|webp|svg|css)$"
REVISORES = ["seguridad", "ux", "ui", "codigo"]
# Documentacion que acompana un cambio visual (README de un catalogo de iconos, notas): no cambia lo que ve el usuario.
# Los .md de reglas (CLAUDE/AGENTS/GEMINI/APP-MAP/RUNBOOK) NO son neutros. Las zonas protegidas ya las rechaza el verificador.
NEUTRO = re.compile(r"\.md$")
REGLAS_MD = re.compile(r"(^|/)(CLAUDE|AGENTS|GEMINI|APP-MAP|RUNBOOK[^/]*)\.md$")
LOCK = re.compile(r"(package-lock\.json|requirements.*\.txt)$")
SIEMPRE_4_BASE = {"alertas oficiales", "datos", "secretos", "routing", "infra", "la propia fabrica"}


def _reglas(slug_o_ruta=None):
    cfg = proyecto.cargar(slug_o_ruta)
    r = cfg.get("riesgo") or {}
    extra = [(x["patron"], x["motivo"]) for x in r.get("sensible", []) if isinstance(x, dict) and x.get("patron") and x.get("motivo")]
    vis = re.compile(r.get("visual_regex") or VISUAL_DEFAULT)
    s4 = SIEMPRE_4_BASE | set(r.get("siempre_4", []))
    return SENSIBLE_BASE + extra, vis, s4


# Los patrones sensibles miran codigo y datos, no imagenes: un icono «boton-alertas.png» no toca alertas oficiales.
BINARIO = re.compile(r"\.(png|jpe?g|webp|gif|svg|ico|mp4|woff2?|ttf|otf)$", re.I)


def ficheros(diff):
    return sorted(set(re.findall(r"^diff --git a/(\S+) b/", diff, re.M)))


def clasificar(diff, riesgo_declarado, slug_o_ruta=None):
    """Devuelve {via, motivos, incoherente}. Incoherente: la spec declara visual y el diff toca algo sensible."""
    sensible, visual, _ = _reglas(slug_o_ruta)
    fs = ficheros(diff)
    motivos = sorted({n for f in fs if not BINARIO.search(f) for pat, n in sensible if re.search(pat, f)})
    if any(not visual.search(f) and not (NEUTRO.search(f) and not REGLAS_MD.search(f)) for f in fs) and "no visual" not in motivos and not motivos:
        motivos = ["fuera de lo visual"]
    if not fs:
        motivos = ["diff vacio"]
    return {"via": "pr" if motivos or riesgo_declarado != "visual" else "directo", "motivos": motivos,
            "incoherente": riesgo_declarado == "visual" and bool(motivos), "ficheros": len(fs)}


# Autoaprobado con controles (t-af14768fa3): guardas de volumen y rutas sensibles. No cambia clasificar ni revisores (A8).
MAX_FICHEROS_AUTO = 5
MAX_LINEAS_AUTO = 150
SENSIBLE_AUTO = [
    (r"(?i)(^|/)codeowners$", "CODEOWNERS"),
    (r"(?i)^nucleo/", "nucleo de la fabrica"),
    (r"(?i)(^|/)hooks/", "carpeta hooks"),
    (r"(?i)^\.factory/", "ficha .factory"),
    (r"(?i)(^|/)([^/]*\.)?env(\.[^/]*)?$", "variables de entorno"),
    (r"(?i)(^|/)docs/constitucion\.md$", "constitucion"),
    (r"(?i)(^|/)docs/autoaprobado\.json$", "vigencia del autoaprobado"),
    (r"(?i)(^|/)(estados?|aprobadas|intentadas|descartadas)\.json$|(^|/)(rastro|tareas)\.jsonl$|(^|/)autoaprobado-[^/]*$|^state/",
     "estado de la fabrica"),
]


def lineas_cambiadas(diff):
    """Lineas añadidas mas borradas (sin contar las cabeceras +++/---)."""
    return sum(1 for l in (diff or "").splitlines()
               if l[:1] in ("+", "-") and not l.startswith(("+++ ", "--- ")))


def autoaprobable(diff=None, rutas=None, slug_o_ruta=None):
    """(bool, motivos). Falla cerrado: sin ficheros no es autoaprobable. `rutas` = ficheros declarados en una spec
    (sin diff aun no se cuentan lineas). Tambien bloquea lo que ya exige los 4 revisores (SIEMPRE_4_BASE)."""
    fs = sorted(set(ficheros(diff or "")) | set(rutas or []))
    motivos = []
    if not fs:
        motivos.append("sin ficheros que juzgar")
    if len(fs) > MAX_FICHEROS_AUTO:
        motivos.append(f"toca {len(fs)} ficheros (maximo {MAX_FICHEROS_AUTO})")
    n = lineas_cambiadas(diff)
    if diff and n > MAX_LINEAS_AUTO:
        motivos.append(f"cambia {n} lineas (maximo {MAX_LINEAS_AUTO})")
    sensible, _, s4 = _reglas(slug_o_ruta)
    for f in fs:
        for pat, nombre in SENSIBLE_AUTO:
            if re.search(pat, f):
                motivos.append(f"ruta sensible ({nombre}): {f}")
        if not BINARIO.search(f):
            for pat, nombre in sensible:
                if nombre in s4 and re.search(pat, f):
                    motivos.append(f"ruta sensible ({nombre}): {f}")
    return (not motivos, sorted(set(motivos)))


MODOS_DOBLE_VIA = ["auto", "visual", "express", "factoria", "blindado"]


def resolver_modo(modo_solicitado="auto", diff="", riesgo="", titulo=""):
    """Resuelve el modo operativo definitivo de la tarea respetando la Doble Vía de LyAi:
    1. 'visual': Mockup dev-xplain HTML antes vs después, espera 'aplica' de Ignacio, deploy directo.
    2. 'express': Fast-Track Development (FTD), <= 2 ficheros, diff <= 50 líneas, puerta unitaria, 0.00$.
    3. 'factoria': Spec-Driven Development (SDD), ciclo formal de 7 fases, revisores proporcionales.
    4. 'blindado': Crítico (DB, migrations, secrets, Traefik, tokens), backup obligatorio, revisión adversarial.
    Si modo_solicitado es 'auto' o vacío, se clasifica automáticamente por contenido/riesgo."""
    if modo_solicitado and modo_solicitado in ("visual", "express", "factoria", "blindado"):
        return modo_solicitado

    # Clasificación automática predictiva
    txt = f"{titulo} {riesgo}".lower()
    fs = ficheros(diff) if diff else []

    if any(k in txt for k in ("secret", "token", "traefik", "auth", "migrat", "backup", "base de datos", "postgres", "mysql", "puerto")) \
            or any(re.search(r"(\.env|secret|credentials|traefik|\.sql$|migrat)", f, re.I) for f in fs) \
            or riesgo in ("datos", "seguridad", "critico-dominio", "infra"):
        return "blindado"

    if any(k in txt for k in ("visual", "mockup", "pantalla", "diseño", "diseno", "css", "estilo", "dev-xplain", "color", "icono")) \
            or (diff and all(re.search(r"\.(png|jpe?g|webp|svg|css|ico)$|/(components|ui|views)/", f, re.I) for f in fs)) \
            or riesgo == "visual":
        return "visual"

    if diff and len(fs) <= 2 and len(diff.splitlines()) <= 50 and not any(re.search(r"(\.sql|secret|auth|traefik)", f) for f in fs):
        return "express"

    return "factoria"


def _modo_de_spec(spec_txt):
    m = re.search(r"^modo:\s*(\S+)", spec_txt or "", re.M)
    return m.group(1).strip().lower() if m else ""


def modo_efectivo(modo_cli="auto", spec_txt="", diff="", modo_entrada=None):
    """Modo de la Doble Via para una ejecucion: --modo explicito > `modo:` de la spec > modo de la entrada > auto.
    Un diff que el clasificador automatico ve como blindado (secretos, migraciones, routing) nunca baja de blindado."""
    validos = ("visual", "express", "factoria", "blindado")
    t = spec_txt or ""
    riesgo = re.search(r"^riesgo:\s*(\S+)", t, re.M)
    riesgo = riesgo.group(1) if riesgo else ""
    titulo = re.search(r"^#\s+(.+)", t, re.M)
    titulo = titulo.group(1) if titulo else ""
    elegido = next((m for m in (modo_cli, _modo_de_spec(t), modo_entrada) if m in validos), None)
    if diff and resolver_modo("auto", diff=diff, riesgo=riesgo) == "blindado":
        return "blindado"
    return elegido or resolver_modo("auto", diff=diff, riesgo=riesgo, titulo=titulo)


def diff_pequeno(diff, max_ficheros=2, max_lineas=50):
    fs = ficheros(diff or "")
    return bool(fs) and len(fs) <= max_ficheros and len((diff or "").splitlines()) <= max_lineas


def revisores(diff, riesgo, slug_o_ruta=None, modo=None):
    """Revision proporcional por codigo. Ante la duda, los 4; Approver va siempre. Modo blindado: siempre los 4.
    Ningun otro modo recorta revisores: la proporcionalidad la decide lo que toca el diff."""
    if modo == "blindado":
        return list(REVISORES)
    sensible, visual, siempre_4 = _reglas(slug_o_ruta)
    fs = ficheros(diff)
    motivos = {n for f in fs if not BINARIO.search(f) for pat, n in sensible if re.search(pat, f)}
    if riesgo in ("datos", "critico-dominio", "seguridad", "seguridad-" + "esquiador") or motivos & siempre_4 or not fs:
        return REVISORES
    if all(LOCK.search(f) for f in fs):
        return ["seguridad", "codigo"]
    if riesgo == "visual" and not motivos and all(visual.search(f) for f in fs):
        return ["ux", "ui", "codigo"]
    if fs and all(f.startswith(("backend/", "server/", "src/server/")) for f in fs):
        return ["seguridad", "codigo"]
    return REVISORES

def _estado_cuota():
    return os.environ.get("FACTORY_CLAUDE_CUOTA_FILE", str(R.STATE_DIR / "claude-cuota.json"))


PAUSA_CUOTA_S = int(os.environ.get("FACTORY_CLAUDE_PAUSA_CUOTA_S", 18000))
RX_CLAUDE_CUOTA = re.compile(r"session limit|hit your|weekly limit|rate.?limit|credit balance|quota", re.I)


def claude_en_pausa():
    """Disyuntor: True si Claude devolvio el limite de cuota hace menos de PAUSA_CUOTA_S (no se reintenta en cada paso)."""
    try:
        with open(_estado_cuota(), encoding="utf8") as f:
            return time.time() - float(json.load(f).get("t", 0)) < PAUSA_CUOTA_S
    except (OSError, ValueError):
        return False


def marcar_claude_sin_cuota(motivo=""):
    try:
        os.makedirs(os.path.dirname(_estado_cuota()), exist_ok=True)
        with open(_estado_cuota(), "w", encoding="utf8") as f:
            json.dump({"t": time.time(), "motivo": str(motivo)[:200]}, f)
    except OSError:
        pass


def _normalizar_motor(nombre):
    m = str(nombre or "").strip().lower()
    return "qwen" if m == "local" else m


def motor_disponible(nombre, rol=None):
    """True si el motor indicado tiene binario/servicio accesible y no esta en pausa o cuarentena."""
    m = _normalizar_motor(nombre)
    if m == "gemini":
        return bool(shutil.which("agy")) and bool(candidatos_agy(rol))
    if m == "claude":
        if os.environ.get("FACTORY_SIN_CLAUDE") == "1":
            return False
        return bool(shutil.which("claude")) and not claude_en_pausa()
    if m == "qwen":
        return bool(gateway_local and gateway_local.esta_disponible(timeout=1.5))
    return False


def cadena_motores(forzar=None):
    """Lista ordenada de motores a intentar segun FACTORY_MOTOR y FACTORY_MOTOR_CADENA (defecto: gemini,claude,qwen)."""
    raw_cad = os.environ.get("FACTORY_MOTOR_CADENA", "gemini,claude,qwen")
    base = []
    for item in raw_cad.split(","):
        nm = _normalizar_motor(item)
        if nm in ("gemini", "claude", "qwen") and nm not in base:
            base.append(nm)
    if not base:
        base = ["gemini", "claude", "qwen"]
    elegido = _normalizar_motor(forzar if forzar is not None else os.environ.get("FACTORY_MOTOR", "auto"))
    if elegido in ("gemini", "claude", "qwen"):
        if elegido == "qwen":
            return ["qwen"]
        return [elegido] + [x for x in base if x != elegido and motor_disponible(x)]
    return [x for x in base if motor_disponible(x)]


def motor():
    """Motor de TODOS los roles. Unica lectura de FACTORY_MOTOR.
    auto (por defecto): primer motor disponible de cadena_motores() (gemini -> claude -> qwen).
    gemini / claude / qwen (o local): fuerzan el motor indicado."""
    m = _normalizar_motor(os.environ.get("FACTORY_MOTOR", "auto"))
    if m in ("gemini", "claude", "qwen"):
        return m
    cad = cadena_motores()
    return cad[0] if cad else "qwen"


def modelo_qwen(rol=None):
    """Modelo local de Qwen Coder para ejecucion agentica."""
    return os.environ.get("FACTORY_LOCAL_CODER_MODEL", "qwen2.5-coder:7b")


# Esfuerzo por rol (medido 2026-11-06, tarea trivial: low 6 s · medium 12-15 s · high 76 s). Gemini 4 Argon: cuota agotada (429, repone en 120 h).
# Gemini 4 Hydrogen con esfuerzo medio por defecto en todos los nodos Gemini (Ignacio, 2026-12-10). El perfil de
# intensidad reescribe el sufijo (-low/-medium/-high). Ids validos: `agy models`.
MODELO_ROL = {}
MODELO_DEFECTO = "gemini-4-hydrogen-medium"


_BUILDER_LIGERO = False
MODELO_BUILDER_LIGERO = "gemini-4-hydrogen-medium"
RIESGOS_NO_LIGEROS = ("datos", "critico-dominio", "seguridad", "seguridad-" + "esquiador")


def spec_pequena(spec_txt):
    """Spec FTD pequena: hasta 2 ficheros, 4 criterios y riesgo no sensible. Entonces el Builder usa esfuerzo bajo (medido: 6 s frente a 12-15 s)."""
    t = spec_txt or ""
    riesgo = re.search(r"^riesgo:\s*(\S+)", t, re.M)
    if (riesgo and riesgo.group(1) in RIESGOS_NO_LIGEROS) or re.search(r"^carril:\s*SDD", t, re.M):
        return False
    m = re.search(r"^## Ficheros\s*\n(.*?)(?=^## |\Z)", t, re.M | re.S)
    ficheros_n = len(re.findall(r"^- ", m.group(1), re.M)) if m else 99
    c = re.search(r"^## Criterios de aceptaci[oó]n\s*\n(.*?)(?=^## |\Z)", t, re.M | re.S)
    criterios_n = len(re.findall(r"^- ", c.group(1), re.M)) if c else 99
    return ficheros_n <= 2 and criterios_n <= 4


def builder_ligero(activo):
    global _BUILDER_LIGERO
    _BUILDER_LIGERO = bool(activo)


_MODO = [None]  # modo de la Doble Via de la ejecucion en curso (lo fija orquestar.py)


def fijar_modo(modo):
    _MODO[0] = modo if modo in ("visual", "express", "factoria", "blindado") else None


def ligero_por_modo(modo, riesgo="", diff=""):
    """Builder con esfuerzo bajo: modo express o diff pequeno, nunca en blindado ni con riesgo sensible."""
    if modo == "blindado" or riesgo in RIESGOS_NO_LIGEROS:
        return False
    return modo == "express" or diff_pequeno(diff)


MODELOS_GEMINI_FALLBACK = [
    "gemini-4-hydrogen-medium",
    "gemini-4-neon-medium",
    "gemini-4-carbon-medium",
]

# agy responde rc=0 con un modelo que no existe (medido 2026-12-10): hay que leer stderr.
RX_AGY_MODELO_INVALIDO = re.compile(r"invalid model selection|not recognized as a known model", re.I)


def modelos_agy_validos(timeout=30):
    """Ids que `agy models` acepta hoy; None si no se puede consultar."""
    import subprocess
    try:
        out = subprocess.run(["agy", "models"], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    ids = {l.split()[0] for l in out.splitlines() if l.strip() and not l.startswith("Fetching")}
    return ids or None


def _cuotas_file():
    return os.environ.get("FACTORY_CUOTAS_FILE", str(R.STATE_DIR / "cuotas-estado.json"))


TTL_CUARENTENA_S = 900


def _base_modelo(modelo):
    """gemini-4-hydrogen-medium -> gemini-4-hydrogen: la cuota es del modelo, no del esfuerzo."""
    return re.sub(r"-(low|medium|high|xhigh)$", "", str(modelo or ""))


def _leer_cuotas():
    try:
        with open(_cuotas_file(), encoding="utf8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def modelo_gemini_en_cuarentena(modelo):
    """Devuelve True si el modelo de Gemini (por su nombre base) devolvió 429 hace menos de su TTL."""
    try:
        return time.time() < float((_leer_cuotas().get("modelos") or {}).get(_base_modelo(modelo), 0))
    except (TypeError, ValueError):
        return False


def marcar_modelo_sin_cuota(modelo, ttl_segundos=TTL_CUARENTENA_S):
    """Cuarentena por modelo base en cuotas-estado.json (escritura atomica; purga las vencidas)."""
    try:
        os.makedirs(os.path.dirname(_cuotas_file()) or ".", exist_ok=True)
        data = _leer_cuotas()
        ahora = time.time()
        mods = {k: v for k, v in (data.get("modelos") or {}).items() if isinstance(v, (int, float)) and v > ahora}
        mods[_base_modelo(modelo)] = ahora + ttl_segundos
        data["modelos"] = mods
        tmp = _cuotas_file() + ".tmp"
        with open(tmp, "w", encoding="utf8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, _cuotas_file())
    except OSError:
        pass


def candidatos_gemini(primario):
    """Primario y despues la cascada MODELOS_GEMINI_FALLBACK, sin repetir modelo base ni los que estan en cuarentena."""
    out, vistos = [], set()
    for m in [primario] + MODELOS_GEMINI_FALLBACK:
        b = _base_modelo(m)
        if not m or b in vistos:
            continue
        vistos.add(b)
        if not modelo_gemini_en_cuarentena(b):
            out.append(m)
    return out


def _primario_agy(rol):
    if rol == "builder" and (_BUILDER_LIGERO or _MODO[0] == "express"):
        return MODELO_BUILDER_LIGERO
    return MODELO_ROL.get(rol, MODELO_DEFECTO)


def candidatos_agy(rol=None):
    """Orden de modelos agy para un rol. FACTORY_AGY_MODEL manda (sin cascada). Lista vacia = todos en cuarentena."""
    forzado = os.environ.get("FACTORY_AGY_MODEL")
    if forzado:
        return [forzado]
    return candidatos_gemini(_primario_agy(rol))


def modelo_agy(rol=None):
    """Modelo de Gemini por agy para un rol. FACTORY_AGY_MODEL manda sobre todos (pruebas o rescate).
    Si el modelo primario está en cuarentena por 429, conmuta automáticamente al siguiente en la cascada."""
    c = candidatos_agy(rol)
    return c[0] if c else _primario_agy(rol)


def modelo_builder(carril="FTD", riesgo="codigo"):
    """Modelo del Builder. Gemini por agy en todos los carriles (Ignacio, 2026-11-06); la asignacion
    antigua por carril solo se conserva con FACTORY_MOTOR=claude."""
    if motor() == "claude":
        return "claude-opus-5-5" if carril == "SDD" or riesgo in ("datos", "critico-dominio", "seguridad") else "claude-sonnet-5-5"
    return modelo_agy("builder")


def _claude_es_opus(carril="FTD", riesgo="codigo"):
    """Opus en Claude solo se habilita en SDD con riesgo sensible o mediante FACTORY_CLAUDE_OPUS=1."""
    if os.environ.get("FACTORY_CLAUDE_OPUS") == "1":
        return True
    return str(carril or "").upper() == "SDD" and riesgo in RIESGOS_NO_LIGEROS


def _mini_escalar(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return {"true": True, "false": False}.get(v.lower(), int(v) if re.fullmatch(r"-?\d+", v) else v)


def _mini_yaml(lineas):
    """Subconjunto YAML estricto (mapas, listas de mapas/escalares, sangrado por espacios).
    Falla CERRADO: ante cualquier línea que no encaje (sangrado raro, lista compacta, tabs, texto
    sobrante) devuelve None, nunca un resultado parcial (revisión agy 2026-11-28)."""
    ls = [l.rstrip() for l in lineas if l.strip() and not l.lstrip().startswith("#")]
    if not ls or any("\t" in l for l in ls):
        return None

    def ind(l):
        return len(l) - len(l.lstrip(" "))

    def bloque(i, nivel):
        # devuelve (valor, siguiente_i); todas las líneas del bloque tienen sangrado == nivel en su cabeza
        if ls[i].lstrip().startswith("-"):
            out = []
            while i < len(ls) and ind(ls[i]) == nivel and ls[i].lstrip().startswith("-"):
                m = re.match(r"^( *)- (\S.*)$", ls[i])
                if not m:
                    raise ValueError(ls[i])
                resto, sub = m.group(2), nivel + 2
                if re.match(r"^[\w.-]+:( |$)", resto):
                    ls[i] = " " * sub + resto
                    v, i = mapa(i, sub)
                    out.append(v)
                else:
                    out.append(_mini_escalar(resto))
                    i += 1
            return out, i
        return mapa(i, nivel)

    def mapa(i, nivel):
        d = {}
        while i < len(ls) and ind(ls[i]) == nivel and not ls[i].lstrip().startswith("-"):
            m = re.match(r"^ *([\w.-]+):(?: (.*))?$", ls[i])
            if not m:
                raise ValueError(ls[i])
            k, v = m.group(1), (m.group(2) or "").strip()
            i += 1
            if v:
                d[k] = _mini_escalar(v)
            elif i < len(ls) and ind(ls[i]) > nivel:
                d[k], i = bloque(i, ind(ls[i]))
            else:
                raise ValueError(f"{k} sin valor")  # p. ej. lista compacta al mismo sangrado
        return d, i

    try:
        v, i = bloque(0, ind(ls[0]))
    except (ValueError, IndexError):
        return None
    return v if i == len(ls) else None


def _parse_frontmatter(raw):
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", raw or "", re.S)
    if not m:
        return {}, (raw or "").strip()
    meta_txt, body = m.group(1), m.group(2).strip()
    if yaml is not None:
        try:
            loaded = yaml.safe_load(meta_txt)
            if isinstance(loaded, dict):
                return loaded, body
        except yaml.YAMLError:
            pass
    meta, block_key, block_lines = {}, None, []

    def _flush_block():
        nonlocal block_key, block_lines
        if not block_key:
            return
        if yaml is not None:
            try:
                blk = yaml.safe_load(f"{block_key}:\n" + "\n".join(block_lines))
                if isinstance(blk, dict) and block_key in blk:
                    meta[block_key] = blk[block_key]
            except yaml.YAMLError:
                pass
        else:
            # Sin PyYAML el bloque anidado (p. ej. hooks de solo lectura) se perdía y el nodo arrancaba
            # sin su guarda (2026-11-28): mini-parser de mapas/listas por sangrado.
            val = _mini_yaml([l for l in block_lines if l.strip() and not l.strip().startswith("#")])
            if val is not None:
                meta[block_key] = val
        block_key, block_lines = None, []

    for linea in meta_txt.splitlines():
        if block_key and (linea.startswith((" ", "\t")) or not linea.strip()):
            block_lines.append(linea)
            continue
        _flush_block()
        if ":" in linea and not linea.startswith((" ", "\t", "-")):
            k, v = linea.split(":", 1)
            k, v = k.strip(), v.strip()
            if not v:
                block_key, block_lines = k, []
            else:
                meta[k] = v.strip("\"'")
    _flush_block()
    return meta, body


# Skills de LyAi que cada nodo recibe inyectadas en su prompt (Ignacio 2026-11-26, «los nodos de la
# factoria no usan skills?» → aplica). Los nodos corren con --setting-sources "" y --disable-slash-commands,
# así que no ven ~/.claude/skills: se les pasa SOLO el cuerpo de las suyas, para no meter ruido.
SKILLS_DIR = os.path.expanduser("~/.claude/skills")
SKILLS_POR_ROL = {
    # Solo skills de criterio; las que enseñan gestos de sesión interactiva (commit con «commit»,
    # tocar contenedores, escribir en /var/www o canales) chocan con el nodo confinado (revisión agy 2026-11-26).
    "builder": ["lyai-secreto", "lyai-verificar-causa"],
    "premisas": ["lyai-verificar-causa", "lyai-quien-puede"],
    "explorador": ["lyai-verificar-causa", "lyai-quien-puede", "lyai-agendado-y-silencio"],
    "rev-codigo": ["lyai-secreto", "lyai-verificar-causa"],
    "rev-seguridad": ["lyai-secreto", "lyai-exposicion-publica"],
    "spec": ["lyai-verificar-causa", "lyai-quien-puede"],
    "coherencia": ["lyai-verificar-causa"],
    "approver": ["lyai-verificar-causa"],
}
SKILLS_MAX_CHARS = 12000
SKILLS_CABECERA = (
    "\n\n## Skills de LyAi para tu rol (criterio probado)\n\n"
    "Prevalecen sobre ellas tu contrato de salida (JSON si te lo piden), tus límites de solo lectura o de "
    "worktree aislado y, en el Builder, la obligación de commitear en su rama. Ignora de las skills cualquier "
    "gesto de sesión interactiva («aplica», «commit», editar /var/www, tocar contenedores, escribir en canales).\n\n"
)


def skills_para(nombre):
    """Texto de las skills asignadas al nodo (sin frontmatter), o "" si no tiene / no existen.
    Nunca corta una skill a medias: si no cabe entera en SKILLS_MAX_CHARS, se omite."""
    rol = next((k for k in SKILLS_POR_ROL if k in (nombre or "")), None)
    return skills_texto(SKILLS_POR_ROL[rol]) if rol else ""


def skills_texto(lista):
    """Bloques <skill> de una lista de skills con la cabecera de precedencia, o ""."""
    trozos, total = [], 0
    for sk in lista:
        ruta = os.path.join(SKILLS_DIR, sk, "SKILL.md")
        try:
            with open(ruta, encoding="utf8") as f:
                _, cuerpo = _parse_frontmatter(f.read())
        except OSError:
            continue
        bloque = f"<skill name=\"{sk}\">\n{cuerpo.strip()}\n</skill>"
        if total + len(bloque) > SKILLS_MAX_CHARS:
            continue
        trozos.append(bloque)
        total += len(bloque) + 2
    return (SKILLS_CABECERA + "\n\n".join(trozos)) if trozos else ""


def agente_json_doc(nombre, carril="FTD", riesgo="codigo", docs_dir=None):
    """Carga un agente de docs/agents/{nombre}.md para --agents JSON, preservando sus hooks
    de seguridad y bajando modelo/turnos fuera de SDD+riesgo sensible."""
    base_docs = docs_dir or proyecto.docs_dir()
    ruta = os.path.join(base_docs, "agents", f"{nombre}.md")
    if not os.path.isfile(ruta):
        alt = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "agents", f"{nombre}.md")
        ruta = alt if os.path.isfile(alt) else ""
    if not ruta:
        return None, ""
    with open(ruta, encoding="utf8") as f:
        raw = f.read()
    meta, body = _parse_frontmatter(raw)
    if re.search(r"(?m)^hooks:", raw.split("\n---", 2)[0] if raw.startswith("---") else "") and not meta.get("hooks"):
        # Fallo cerrado: un agente con guarda declarada que no se ha podido leer no arranca sin ella.
        raise RuntimeError(f"{nombre}: hooks declarados pero ilegibles; no se lanza sin su guarda")
    es_opus = _claude_es_opus(carril, riesgo)
    modelo = "claude-opus-5-5" if es_opus else "claude-sonnet-5-5"
    tools_raw = meta.get("tools")
    if isinstance(tools_raw, str):
        tools = [t.strip() for t in tools_raw.split(",") if t.strip()]
    elif isinstance(tools_raw, list):
        tools = [str(t).strip() for t in tools_raw if str(t).strip()]
    else:
        tools = None
    max_turns_orig = meta.get("maxTurns")
    try:
        max_turns_orig = int(max_turns_orig) if max_turns_orig is not None else 40
    except (TypeError, ValueError):
        max_turns_orig = 40
    max_turns = max_turns_orig if es_opus else (min(max_turns_orig, 25) if "builder" in nombre else min(max_turns_orig, 15))
    doc = {
        "description": str(meta.get("description") or f"Agente {nombre}"),
        "prompt": body + skills_para(nombre),
        "model": modelo,
        "maxTurns": max_turns,
    }
    if tools:
        doc["tools"] = tools
    if meta.get("disallowedTools"):
        doc["disallowedTools"] = meta["disallowedTools"]
    if meta.get("hooks"):
        doc["hooks"] = meta["hooks"]
    return doc, body


def cmd_claude_ligero(
    nombre=None,
    rol="revisor",
    carril="FTD",
    riesgo="codigo",
    output_format="json",
    usd="1.0",
    allowed_tools=None,
    permission_mode="acceptEdits",
    no_session_persistence=None,
    effort=None,
    safe_mode=False,
    reanudar=None,
    exclude_dynamic=False,
    verbose=False,
    docs_dir=None,
):
    """Construye la linea de comandos ligera para claude -p sin --bare (preserva OAuth) y
    aislando MCPs externos, skills y CLAUDE.md globales mientras conserva los hooks de rol."""
    es_opus = _claude_es_opus(carril, riesgo)
    modelo = "claude-opus-5-5" if es_opus else "claude-sonnet-5-5"
    cmd = ["claude", "-p"]
    if nombre:
        doc, _ = agente_json_doc(nombre, carril=carril, riesgo=riesgo, docs_dir=docs_dir)
        cmd += ["--agent", nombre]
        if doc:
            modelo = doc.get("model") or modelo
            cmd += ["--agents", json.dumps({nombre: doc}, ensure_ascii=False)]
    elif safe_mode:
        cmd.append("--safe-mode")
    cmd += [
        "--model", modelo,
        "--setting-sources", "",
        "--disable-slash-commands",
        "--strict-mcp-config",
    ]
    ef = effort if effort is not None else (None if es_opus else "low")
    if ef:
        cmd += ["--effort", ef]
    sin_sesion = (rol != "builder") if no_session_persistence is None else bool(no_session_persistence)
    if sin_sesion and not reanudar:
        cmd.append("--no-session-persistence")
    if output_format:
        cmd += ["--output-format", output_format]
    if usd is not None and str(usd) != "":
        cmd += ["--max-budget-usd", str(usd)]
    if permission_mode:
        cmd += ["--permission-mode", permission_mode]
    if allowed_tools:
        cmd += ["--allowedTools", allowed_tools]
    if exclude_dynamic:
        cmd.append("--exclude-dynamic-system-prompt-sections")
    if reanudar:
        cmd += ["--resume", reanudar]
    if verbose:
        cmd.append("--verbose")
    return cmd
