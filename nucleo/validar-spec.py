#!/usr/bin/env python3
"""validar-spec · hace cumplir el contrato del Spec writer (docs/contratos/spec-writer.md).

Uso: validar-spec.py <spec-FTD.md | carpeta-SDD/>   → exit 0 si cumple; exit 1 y la lista de fallos si no.
Una spec que no pasa este validador no existe para la fábrica (constitución A1 y O5: el contrato lo
valida código, no la buena voluntad del agente). Pruebas: tests/test_validar_spec.py
"""
import os
import re
import sys

RIESGOS_SDD_HUMANO = {"datos", "critico-dominio", "seguridad", "seguridad-" + "esquiador"}
VALORES = {
    "origen": {"error", "issue", "vulnerabilidad", "tarea"},
    "carril": {"FTD", "SDD"},
    "riesgo": {"visual", "codigo", "infra"} | RIESGOS_SDD_HUMANO,
    "humano": {"si", "no"},
    "estado": {"borrador", "aprobado", "en-curso", "hecho", "bloqueado"},
}
CABECERA = ["id", "origen", "carril", "riesgo", "humano", "humano_motivo", "estado", "creado"]
SECC_FTD = ["Qué", "Alcance", "Criterios de aceptación", "Ficheros", "Brain citado", "Sin comprobar",
            "Checklist", "Evidencia", "Siguiente paso"]
SECC_SDD = ["Qué", "Alcance", "Historias (priorizadas)", "Criterios de aceptación", "Brain citado",
            "Sin comprobar", "Siguiente paso"]
SECC_PLAN = ["Enfoque", "Ficheros", "Riesgos", "Pruebas"]
HUECO = re.compile(r"<[a-záéíóúñ][^<>\n]*>")      # «<algo>» de la plantilla sin rellenar
COMANDO = re.compile(r"`[^`]+`")
SECRETO = re.compile(r"sk-ant-|AIza[0-9A-Za-z_-]{20}|ghp_[A-Za-z0-9]{20}|://[^/\s:@`]+:[^@\s/`]+@")
SIN_ESE_COMANDO = re.compile(r"\bdocker compose \S")  # en este servidor solo existe docker-compose
MUTA = re.compile(r"down -v|git (push|commit|reset|stash)|--no-verify|docker (build|tag|rm|restart|stop)\b|"
                  r"docker-compose (build|up|down|restart|rm)\b|(?<![-\w])rm -|sudo\b")
INSTALA = re.compile(r"\bpip3? (install|download)\b")
REDIRIGE = re.compile(r"(?<![0-9&])>>?\s*(?!&|/dev/null)\S")
TRIVIAL = re.compile(r"\s*(true|:|exit 0|echo\b[^|&;]*)\s*")
# Compiladores y suites de tests también aseveran: salen con código distinto de 0 si fallan (tsc --noEmit, pytest…).
ASERTA = re.compile(r"\bgrep -[a-zA-Z]*[qcx]|\btest\s+|\[\s+|\bassert\b|--exit-code|\bdiff -q"
                    r"|\btsc\b[^`|;&]*--noEmit|\bpytest\b|\bvitest run\b|\bnpm (?:run )?(?:test|build|typecheck|lint)\b"
                    r"|\beslint\b|\bnode --check\b|\bpython3? -m py_compile\b")
TOPE_CRITERIOS = {"FTD": 15, "SDD": 25}  # proporcional al carril (t-f77aba3c58); maximo vigente medido 2026-11-13: 15
VIGENCIA_DISENO = "2026-11-16"
LINEAS_DISENO = ["- Módulos:", "- Interfaz:", "- No se mezcla:"]


def leer(ruta):
    with open(ruta, encoding="utf8") as f:
        return f.read()


def cabecera(texto):
    m = re.match(r"^---\n(.*?)\n---\n", texto, re.S)
    if not m:
        return None
    h = {}
    for linea in m.group(1).splitlines():
        if ":" in linea:
            k, v = linea.split(":", 1)
            h[k.strip()] = v.strip()
    return h


def secciones(texto):
    out, actual = {}, None
    for linea in texto.splitlines():
        if linea.startswith("## "):
            actual = linea[3:].strip()
            out[actual] = []
        elif actual is not None:
            out[actual].append(linea)
    return {k: "\n".join(v).strip() for k, v in out.items()}


def comprobar_cabecera(h, carril_esperado, fallos):
    if h is None:
        fallos.append("falta la cabecera entre líneas ---")
        return
    for k in CABECERA:
        if not h.get(k):
            fallos.append(f"cabecera: falta «{k}»")
    for k, permitidos in VALORES.items():
        if h.get(k) and h[k] not in permitidos:
            fallos.append(f"cabecera: «{k}: {h[k]}» no es uno de {sorted(permitidos)}")
    if h.get("creado") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", h["creado"]):
        fallos.append("cabecera: «creado» debe ser AAAA-MM-DD")
    if h.get("carril") and h["carril"] != carril_esperado:
        fallos.append(f"cabecera: carril {h['carril']} pero la forma es de {carril_esperado}")
    if any(HUECO.search(v) for v in h.values()):
        fallos.append("cabecera: quedan huecos <…> de la plantilla")
    # reglas de riesgo (constitución A15 y O7; contrato §3)
    if h.get("riesgo") in RIESGOS_SDD_HUMANO:
        if h.get("carril") != "SDD":
            fallos.append(f"riesgo {h['riesgo']} exige carril SDD")
        if h.get("humano") != "si":
            fallos.append(f"riesgo {h['riesgo']} exige humano: si")
    if h.get("riesgo") == "infra" and h.get("humano") != "si":
        fallos.append("riesgo infra exige humano: si")


def comprobar_secciones(s, requeridas, estado, fallos):
    for nombre in requeridas:
        if nombre not in s:
            fallos.append(f"falta la sección «{nombre}»")
        elif not s[nombre] and not (nombre == "Evidencia" and estado != "hecho"):
            fallos.append(f"la sección «{nombre}» está vacía")
    for nombre, cuerpo in s.items():
        if HUECO.search(cuerpo):
            fallos.append(f"«{nombre}»: quedan huecos <…> de la plantilla")
    if "Alcance" in s and "fuera de alcance" not in s["Alcance"].lower():
        fallos.append("«Alcance» debe decir qué queda fuera de alcance")
    for l in s.get("Checklist", "").splitlines():  # lo que solo-worktree.py le impediria: la spec seria imposible
        if re.match(r"\s*- \[.\] Builder:", l) and re.search(r"\b(docker|sudo|ssh|scp|curl|wget)\b", l):
            fallos.append(f"paso del Builder con una orden que su guarda bloquea: {l.strip()[:70]}")
    criterios = [l for l in s.get("Criterios de aceptación", "").splitlines() if l.strip().startswith("- ")]
    if not criterios:
        fallos.append("no hay ningún criterio de aceptación")
    for c in criterios:
        if not ("CUANDO" in c and "DEBE" in c):
            fallos.append(f"criterio sin la forma «CUANDO … DEBE …»: {c.strip()[:60]}")
        if "Comprobación:" not in c or not COMANDO.search(c.split("Comprobación:", 1)[-1]):
            fallos.append(f"criterio sin comprobación ejecutable entre `…`: {c.strip()[:60]}")
        else:
            comprobar_prueba(c, r"Comprobación:", fallos)


def sin_comillas(cmd):
    return re.sub(r"'[^']*'" + r'|"(?:[^"\\]|\\.)*"', "''", cmd)


def comprobar_prueba(linea, marca, fallos):
    """Lo que sigue a «Comprobación:»/«Prueba:» debe poder fallar y no modificar nada: lo reejecuta el orquestador (A1)."""
    resto = re.split(marca, linea, maxsplit=1, flags=re.I)[-1]
    corto = linea.strip()[:60]
    for cmd in COMANDO.findall(resto):
        cmd = cmd.strip("`")
        limpio = sin_comillas(cmd)
        if TRIVIAL.fullmatch(cmd):
            fallos.append(f"comprobación trivial, no puede fallar: {corto}")
        elif not ASERTA.search(cmd):
            fallos.append(f"comprobación sin aserción (test, grep -q, assert…), siempre daría bien: {corto}")
        if MUTA.search(limpio):
            fallos.append(f"una comprobación no puede modificar nada; separa acción y prueba: {corto}")
        if INSTALA.search(cmd) and "docker run --rm" not in cmd:
            fallos.append(f"instalar solo en un contenedor desechable (docker run --rm): {corto}")
        if REDIRIGE.search(limpio):
            fallos.append(f"una comprobación no escribe ficheros: {corto}")


def contar_criterios(s):
    return sum(1 for l in s.get("Criterios de aceptación", "").splitlines() if l.strip().startswith("- "))


def fallos_tope(carril, n):
    """Falla cerrado: un carril sin tope conocido tambien es un fallo."""
    tope = TOPE_CRITERIOS.get(carril)
    if tope is None:
        return [f"tope de criterios: carril «{carril}» sin tope conocido"]
    if n > tope:
        return [f"tope de criterios: {n} criterios en {carril} (máximo {tope}); parte la spec"]
    return []


def comprobar_texto(texto, h, fallos):
    if SECRETO.search(texto):
        fallos.append("hay algo con forma de secreto en el texto; la spec se versiona en la wiki")
    if any(SIN_ESE_COMANDO.search(cmd) for cmd in COMANDO.findall(texto)):
        fallos.append("`docker compose` no existe en este servidor; usa `docker-compose`")
    if (h or {}).get("riesgo") == "infra" and "EJECUTA" not in texto:
        fallos.append("riesgo infra exige pedir la orden literal EJECUTA para tocar producción")


def comprobar_casillas(texto, palabra, estado, evidencia, fallos):
    casillas = [l for l in texto.splitlines() if re.match(r"^\s*- \[[ x]\]", l)]
    if not casillas:
        fallos.append("no hay casillas de tareas (- [ ] …)")
    for c in casillas:
        if palabra.lower() not in c.lower() or not COMANDO.search(c):
            fallos.append(f"tarea sin su {palabra} ejecutable: {c.strip()[:60]}")
        else:
            comprobar_prueba(c, palabra + ":", fallos)
    if estado == "hecho":
        if any(re.match(r"^\s*- \[ \]", c) for c in casillas):
            fallos.append("estado «hecho» con tareas sin marcar")
        if evidencia is not None and not evidencia:
            fallos.append("estado «hecho» sin evidencia escrita")


def rutas_ficheros(texto):
    rutas = []
    tiene_nuevo = False
    for l in (texto or "").splitlines():
        l = l.strip()
        if not l.startswith(("-", "*")):
            continue
        if "(nuevo)" in l.lower():
            tiene_nuevo = True
        backticks = re.findall(r"`([^`]+)`", l)
        if backticks:
            for b in backticks:
                b = b.strip()
                if b and not re.search(r"\bningun[oa]s?\b|«ninguno»", b, re.I):
                    rutas.append(b)
        else:
            resto = l.lstrip("-* ").strip()
            resto = re.sub(r"\(nuevo\)", "", resto, flags=re.I).strip()
            ruta = resto.split()[0] if resto else ""
            if ruta and not re.search(r"\bningun[oa]s?\b|«ninguno»", ruta, re.I):
                rutas.append(ruta)
    return rutas, tiene_nuevo


def exige_diseno(secciones, cabecera):
    creado = (cabecera or {}).get("creado", "")
    if creado < VIGENCIA_DISENO:
        return False
    rutas, tiene_nuevo = rutas_ficheros(secciones.get("Ficheros", ""))
    return len(rutas) > 1 or tiene_nuevo


def comprobar_diseno(secciones, cabecera, fallos):
    if exige_diseno(secciones, cabecera):
        if "Diseño" not in secciones:
            fallos.append("falta la sección «Diseño»")
            return
    if "Diseño" in secciones:
        cuerpo = secciones["Diseño"].strip()
        if not cuerpo:
            fallos.append("la sección «Diseño» está vacía")
            return
        for prefijo in LINEAS_DISENO:
            clave = prefijo.lstrip("- ").rstrip(":")
            m = re.search(r"^\s*[-*]\s*" + re.escape(clave) + r":\s*(.*)$", cuerpo, re.M)
            if not m:
                fallos.append(f"«Diseño»: falta «{prefijo}»")
            elif not m.group(1).strip():
                fallos.append(f"«Diseño»: «{prefijo}» no tiene texto")


def validar_ftd(ruta):
    fallos = []
    texto = leer(ruta)
    h = cabecera(texto)
    comprobar_cabecera(h, "FTD", fallos)
    s = secciones(texto)
    estado = (h or {}).get("estado")
    comprobar_secciones(s, SECC_FTD, estado, fallos)
    comprobar_diseno(s, h, fallos)
    fallos.extend(fallos_tope("FTD", contar_criterios(s)))
    comprobar_casillas(s.get("Checklist", ""), "prueba", estado, s.get("Evidencia", ""), fallos)
    comprobar_texto(texto, h, fallos)
    return fallos


def validar_sdd(carpeta):
    fallos = []
    rutas = {n: os.path.join(carpeta, n) for n in ("spec.md", "plan.md", "tasks.md")}
    for n, r in rutas.items():
        if not os.path.isfile(r):
            fallos.append(f"falta {n} en la carpeta SDD")
    if fallos:
        return fallos
    texto = leer(rutas["spec.md"])
    h = cabecera(texto)
    comprobar_cabecera(h, "SDD", fallos)
    estado = (h or {}).get("estado")
    s = secciones(texto)
    comprobar_secciones(s, SECC_SDD, estado, fallos)
    fallos.extend(fallos_tope("SDD", contar_criterios(s)))
    plan = secciones(leer(rutas["plan.md"]))
    for nombre in SECC_PLAN:
        if not plan.get(nombre):
            fallos.append(f"plan.md: falta o está vacía «{nombre}»")
    if any(HUECO.search(c) for c in plan.values()):
        fallos.append("plan.md: quedan huecos <…> de la plantilla")
    tareas = leer(rutas["tasks.md"])
    if HUECO.search(tareas):
        fallos.append("tasks.md: quedan huecos <…> de la plantilla")
    comprobar_casillas(tareas, "Prueba", estado, secciones(tareas).get("Evidencia", ""), fallos)
    comprobar_texto(texto + leer(rutas["plan.md"]) + tareas, h, fallos)
    return fallos


def main(argv):
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[2])
        return 2
    ruta = argv[1].rstrip("/")
    fallos = validar_sdd(ruta) if os.path.isdir(ruta) else validar_ftd(ruta)
    if fallos:
        print(f"NO CUMPLE el contrato ({len(fallos)}): {ruta}")
        for f in fallos:
            print(f"  - {f}")
        return 1
    print(f"cumple el contrato: {ruta}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
