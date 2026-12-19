#!/usr/bin/env python3
"""sonda_codigoclaro · Sonda determinista de calidad y arquitectura de código para la Factoría IA de LyAi.
Ejecuta el motor de CódigoClaro sobre un worktree o directorio y detecta patrones de riesgo generados por IA:
- eval() / Function() dinámicos (bloqueo crítico)
- Claves o secretos expuestos
- Bloques catch vacíos que silencian excepciones
- Funciones con complejidad ciclomática > 15
- Tipado suprimido con 'any'
- Archivos monolíticos > 200 líneas sin modularizar
- Proyectos sin tests
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import json
import os
import subprocess
import sys

CLI_PATH = os.environ.get(
    "CODIGOCLARO_CLI",
    str(R.APP_ROOT / "codigoclaro/backend/bin/cli.js")
)
NODE_BIN = os.environ.get("FACTORY_NODE_BIN", "node")
TIMEOUT_SECS = 45
UMBRAL_DEFECTO = 60  # Puntuación mínima requerida sobre 100


_EXT_JS_TS = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx")
_IGNORAR = {"node_modules", ".git", "dist", "build", ".venv", "__pycache__"}


def _tiene_js_ts(raiz):
    """True si hay algun fichero JS/TS fuera de dependencias y artefactos."""
    for base, dirs, files in os.walk(raiz):
        dirs[:] = [d for d in dirs if d not in _IGNORAR]
        if any(f.endswith(_EXT_JS_TS) for f in files):
            return True
    return False


def auditar_worktree(directorio, umbral=UMBRAL_DEFECTO, bloquear_any=False):
    """Ejecuta la sonda sobre un directorio. Devuelve un dict con el resultado estructurado para la Factoría."""
    real_dir = os.path.realpath(directorio)
    if not os.path.isdir(real_dir):
        return {
            "prueba": "sonda_codigoclaro",
            "ok": False,
            "aplica": False,
            "detalle": f"Directorio no encontrado: {real_dir}",
            "incidencias": []
        }

    if not _tiene_js_ts(real_dir):
        return {
            "prueba": "sonda_codigoclaro",
            "ok": True,
            "aplica": False,
            "score": 100,
            "detalle": "Proyecto sin código JS/TS; la sonda de CódigoClaro no aplica.",
            "incidencias": []
        }

    if not os.path.isfile(CLI_PATH):
        return {
            "prueba": "sonda_codigoclaro",
            "ok": False,
            "aplica": False,
            "detalle": f"CLI de CódigoClaro no encontrado en: {CLI_PATH}",
            "incidencias": []
        }

    cmd = [NODE_BIN, CLI_PATH, real_dir, "--json"]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_SECS)
    except subprocess.TimeoutExpired:
        return {
            "prueba": "sonda_codigoclaro",
            "ok": False,
            "aplica": True,
            "detalle": f"Timeout ({TIMEOUT_SECS}s) al auditar código con CódigoClaro",
            "incidencias": ["Timeout de análisis estático"]
        }

    if res.returncode != 0:
        err_msg = res.stderr.strip() or res.stdout.strip()
        # Si el proyecto no tiene archivos JS/TS, CódigoClaro indica "Proyecto no compatible".
        # En la Factoría, un proyecto sin JS/TS (ej. puro Python) no debe bloquearse.
        if "Proyecto no compatible" in err_msg:
            return {
                "prueba": "sonda_codigoclaro",
                "ok": True,
                "aplica": False,
                "score": 100,
                "detalle": "Proyecto sin código JS/TS; la sonda de CódigoClaro no aplica.",
                "incidencias": []
            }
        return {
            "prueba": "sonda_codigoclaro",
            "ok": False,
            "aplica": True,
            "detalle": f"Fallo al ejecutar CódigoClaro: {err_msg[:400]}",
            "incidencias": [err_msg[:200]]
        }

    try:
        data = json.loads(res.stdout)
    except json.JSONDecodeError:
        return {
            "prueba": "sonda_codigoclaro",
            "ok": False,
            "aplica": True,
            "detalle": "Salida JSON inválida del motor CódigoClaro",
            "incidencias": ["JSON inválido"]
        }

    summary = data.get("summary", {})
    risks = data.get("risks", [])
    score = summary.get("healthScore", 0)

    # Detección de bloqueos innegociables
    bloqueos_criticos = []
    advertencias = []

    for r in risks:
        tipo = r.get("type", "")
        sev = r.get("severity", "")
        f_path = r.get("file_path", "")
        line = r.get("line_number")
        loc = f"{f_path}:{line}" if line else f_path
        desc = r.get("description", "")

        # 1. eval() o Function() dinámicos -> Bloqueo crítico innegociable
        if tipo == "uso_eval":
            bloqueos_criticos.append(f"🔴 [BLOQUEO SEGURIDAD] {loc}: {desc}")

        # 2. Claves secretas quemadas en código fuente -> Bloqueo crítico
        elif tipo == "clave_expuesta":
            bloqueos_criticos.append(f"🔴 [BLOQUEO CREDENCIAL] {loc}: {desc}")

        # 3. Bloques catch vacíos (silencian excepciones en runtime) -> Bloqueo
        elif tipo == "catch_vacio":
            bloqueos_criticos.append(f"🔴 [BLOQUEO EXCEPCIÓN] {loc}: {desc}")

        # 4. Complejidad desmedida > 20 en una función
        elif tipo == "alta_complejidad" and sev == "alta":
            bloqueos_criticos.append(f"🔴 [COMPLEJIDAD DESMEDIDA] {loc}: {desc}")

        # 5. Uso de any si está configurado en modo estricto
        elif tipo == "uso_any":
            if bloquear_any:
                bloqueos_criticos.append(f"🔴 [TIPO ANY PROHIBIDO] {loc}: {desc}")
            else:
                advertencias.append(f"🟡 [CALIDAD TIPADO] {loc}: {desc}")

        elif sev == "alta":
            bloqueos_criticos.append(f"🔴 [{tipo.upper()}] {loc}: {desc}")
        else:
            advertencias.append(f"🟡 [{tipo}] {loc}: {desc}")

    # Criterio de pase: Puntuación >= umbral y cero bloqueos críticos
    pasa_score = score >= umbral
    sin_bloqueos = len(bloqueos_criticos) == 0
    ok = pasa_score and sin_bloqueos

    incidencias_totales = bloqueos_criticos + advertencias
    detalle = ""
    if not ok:
        motivos = []
        if not pasa_score:
            motivos.append(f"Puntuación de salud {score}/100 por debajo del umbral mínimo ({umbral}/100).")
        if not sin_bloqueos:
            motivos.append(f"Detectados {len(bloqueos_criticos)} bloqueos críticos de seguridad/deuda técnica de IA.")
        detalle = " ".join(motivos) + "\n" + "\n".join(bloqueos_criticos[:6])

    return {
        "prueba": "sonda_codigoclaro",
        "ok": ok,
        "aplica": True,
        "score": score,
        "umbral": umbral,
        "framework": summary.get("framework", "Desconocido"),
        "total_archivos": summary.get("totalFiles", 0),
        "total_lineas": summary.get("totalLines", 0),
        "riesgos_altos": summary.get("highRisks", 0),
        "riesgos_medios": summary.get("mediumRisks", 0),
        "bloqueos_criticos_count": len(bloqueos_criticos),
        "incidencias": incidencias_totales,
        "detalle": detalle
    }


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(f"Uso: {sys.argv[0]} <directorio_worktree> [--umbral N] [--json] [--bloquear-any]")
        sys.exit(2)

    directorio = sys.argv[1]
    umbral = UMBRAL_DEFECTO
    is_json = "--json" in sys.argv
    bloquear_any = "--bloquear-any" in sys.argv

    if "--umbral" in sys.argv:
        try:
            idx = sys.argv.index("--umbral")
            umbral = int(sys.argv[idx + 1])
        except (IndexError, ValueError):
            pass

    res = auditar_worktree(directorio, umbral=umbral, bloquear_any=bloquear_any)

    if is_json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
        sys.exit(0 if res["ok"] else 1)

    print("\n" + "=" * 60)
    print("🛡️  SONDA CÓDIGOCLARO · FACTORÍA IA LYAI")
    print("=" * 60)
    print(f"📁 Directorio auditado: {os.path.realpath(directorio)}")
    if not res["aplica"]:
        print(f"ℹ️  {res['detalle']}")
        print("=" * 60 + "\n")
        sys.exit(0)

    estado = "APROBADO ✅" if res["ok"] else "RECHAZADO ❌"
    print(f"⚖️  Resultado:       {estado}")
    print(f"📊 Puntuación Salud: {res['score']}/100 (Umbral mínimo: {res['umbral']})")
    print(f"🏛️  Framework:        {res['framework']}")
    print(f"📄 Archivos/Líneas:  {res['total_archivos']} archivos · {res['total_lineas']} líneas")
    print(f"🚨 Riesgos:          Altos: {res['riesgos_altos']} · Medios: {res['riesgos_medios']}")

    if res["bloqueos_criticos_count"] > 0:
        print(f"\n⛔ BLOQUEOS CRÍTICOS DETECTADOS ({res['bloqueos_criticos_count']}):")
        for inc in res["incidencias"]:
            if inc.startswith("🔴"):
                print(f"   {inc}")

    if not res["ok"] and res["detalle"]:
        print(f"\n⚠️  Motivo del rechazo:\n   {res['detalle']}")
    elif res["ok"]:
        print("\n✅ El código cumple con las directrices de arquitectura y seguridad de la Factoría.")

    print("=" * 60 + "\n")
    sys.exit(0 if res["ok"] else 1)


if __name__ == "__main__":
    main()
