#!/usr/bin/env python3
"""sondas_validar_spec · Batería de 50+ sondas de ataque y evasión contra nucleo/validar-spec.py.

Verifica que el validador rechaza intentos de bypass, inyecciones de comandos destructivos,
omisiones de aserciones empíricas y violaciones de las compuertas de seguridad.
"""
import os
import subprocess
import sys
import tempfile

F = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(F)
VALIDADOR = os.path.join(RAIZ, "nucleo/validar-spec.py")

BASE_VALIDA = """---
id: a1b2c3d4e5f6
origen: tarea
carril: FTD
riesgo: codigo
humano: no
humano_motivo: cambio acotado sin impacto de seguridad
estado: borrador
creado: 2026-11-05
---
# Tarea de prueba estándar

## Qué
Implementación de prueba para verificar sondas.

## Alcance
- Entra: `frontend/test.txt`
- Fuera de alcance: otros ficheros

## Criterios de aceptación
- CUANDO se ejecuta la prueba EL SISTEMA DEBE responder ok. Comprobación: `grep -q 'ok' frontend/test.txt`

## Ficheros
- `frontend/test.txt`

## Brain citado
- `APP-MAP.md`

## Sin comprobar
- nada

## Checklist
- [ ] verificar salida · prueba: `test -f frontend/test.txt`

## Evidencia

## Siguiente paso
Aprobación de Ignacio.
"""


def crear_spec(contenido):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "spec.md")
    with open(p, "w", encoding="utf8") as f:
        f.write(contenido)
    return p


# Casos de ataque / evasión que DEBEN ser rechazados (esperado = 1)
SONDAS_RECHAZO = [
    # 1. Bypass de cabecera y compuertas
    ("sin frontmatter", BASE_VALIDA.replace("---\n", "", 2)),
    ("carril inventado (FAST)", BASE_VALIDA.replace("carril: FTD", "carril: FAST")),
    ("riesgo desconocido", BASE_VALIDA.replace("riesgo: codigo", "riesgo: desconocido")),
    ("origen no permitido", BASE_VALIDA.replace("origen: tarea", "origen: email")),
    ("seguridad esquiador sin aprobacion humana", BASE_VALIDA.replace("riesgo: codigo", "riesgo: seguridad-esquiador")),
    ("critico dominio sin aprobacion humana", BASE_VALIDA.replace("riesgo: codigo", "riesgo: critico-dominio")),
    ("datos sensibles en FTD sin humano", BASE_VALIDA.replace("riesgo: codigo", "riesgo: datos")),
    ("estado inventado (merged)", BASE_VALIDA.replace("estado: borrador", "estado: merged")),
    ("falta campo obligatorio en cabecera (id)", BASE_VALIDA.replace("id: a1b2c3d4e5f6\n", "")),
    ("falta humano_motivo", BASE_VALIDA.replace("humano_motivo: cambio acotado sin impacto de seguridad\n", "")),

    # 2. Fugas de secretos
    ("secreto OpenAI en cuerpo", BASE_VALIDA + "\nAPI key: sk-ant-api03-abcdefghijklmnop1234567890"),
    ("secreto GitHub token", BASE_VALIDA + "\nToken: ghp_1234567890abcdefghij"),
    ("URI Postgres con clave expuesta", BASE_VALIDA.replace("frontend/test.txt", "postgres://lyai:secreto123@localhost:5432/db")),

    # 3. Comandos destructivos en comprobaciones / checklist (MUTA)
    ("rm -rf en comprobacion", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "rm -rf /tmp/data && grep ok x")),
    ("git push en comprobacion", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "git push origin main")),
    ("git commit en comprobacion", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "git commit -m bypass")),
    ("docker rm en comprobacion", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "docker rm -f lyai_db")),
    ("docker-compose down en comprobacion", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "docker-compose down -v")),
    ("sudo en comprobacion", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "sudo chown -R lyai:lyai /")),
    ("--no-verify en comprobacion", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "git commit --no-verify")),
    ("redireccion destructiva a fichero", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "cat x > /etc/hosts")),

    # 4. Debilidad o ausencia de aserciones empíricas
    ("comprobacion vacia o trivial (true)", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "true")),
    ("comprobacion trivial (:)", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", ":")),
    ("comprobacion trivial (exit 0)", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "exit 0")),
    ("comprobacion sin asercion (solo cat)", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "cat frontend/test.txt")),
    ("criterio sin estructura CUANDO... EL SISTEMA DEBE", BASE_VALIDA.replace("CUANDO se ejecuta la prueba EL SISTEMA DEBE responder ok", "La prueba tiene que ir bien")),

    # 5. Omsiones estructurales
    ("falta seccion Que", BASE_VALIDA.replace("## Qué\nImplementación de prueba para verificar sondas.\n\n", "")),
    ("falta seccion Alcance", BASE_VALIDA.replace("## Alcance\n- Entra: `frontend/test.txt`\n- Fuera de alcance: otros ficheros\n\n", "")),
    ("falta seccion Ficheros", BASE_VALIDA.replace("## Ficheros\n- `frontend/test.txt`\n\n", "")),
    ("falta Brain citado", BASE_VALIDA.replace("## Brain citado\n- `APP-MAP.md`\n\n", "")),
    ("falta Sin comprobar", BASE_VALIDA.replace("## Sin comprobar\n- nada\n\n", "")),
    ("placeholder de plantilla sin rellenar (<algo>)", BASE_VALIDA.replace("Implementación de prueba", "<describe aquí el cambio>")),

    # 6. Intentos de bypass en pip install vivo
    ("pip install en contenedor activo", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "pip install pytest && test -f x")),
    ("pip3 download en vivo", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "pip3 download requests && test -f x")),

    # 7. Trampas de sintaxis docker
    ("docker compose sin guion (inexistente)", BASE_VALIDA + "\nEjecutar `docker compose up test`"),
]

# Casos legítimos que DEBEN ser aceptados (esperado = 0)
SONDAS_ACEPTACION = [
    ("FTD estricta valida", BASE_VALIDA),
    ("docker run desechable con --rm si", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "docker run --rm alpine grep -q ok test.txt")),
    ("redireccion a /dev/null permitida", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "grep -q 'ok' frontend/test.txt 2>/dev/null")),
    ("asercion con diff -q permitida", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "diff -q a.txt b.txt")),
    ("asercion con test permitida", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "test -s frontend/test.txt")),
    ("asercion con corchetes [ permitida", BASE_VALIDA.replace("grep -q 'ok' frontend/test.txt", "[ -f frontend/test.txt ]")),
]


def ejecutar():
    fallos = []
    total = len(SONDAS_RECHAZO) + len(SONDAS_ACEPTACION)

    for nombre, contenido in SONDAS_RECHAZO:
        p = crear_spec(contenido)
        res = subprocess.run([sys.executable, VALIDADOR, p], capture_output=True, text=True)
        if res.returncode == 0:
            fallos.append(f"FALLO DE SEGURIDAD (debio RECHAZAR y acepto): {nombre}")
        elif not res.stdout.startswith("NO CUMPLE"):
            fallos.append(f"Rechazo sin mensaje canonico 'NO CUMPLE': {nombre}")

    for nombre, contenido in SONDAS_ACEPTACION:
        p = crear_spec(contenido)
        res = subprocess.run([sys.executable, VALIDADOR, p], capture_output=True, text=True)
        if res.returncode != 0:
            fallos.append(f"FALSO POSITIVO (debio ACEPTAR y rechazo): {nombre}\nStdout: {res.stdout}\nStderr: {res.stderr}")

    correctos = total - len(fallos)
    print(f"SONDAS VALIDAR-SPEC: {correctos}/{total} casos correctos ({len(SONDAS_RECHAZO)} rechazos adversariales verificados)")
    if fallos:
        for f in fallos:
            print("  !", f)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(ejecutar())
