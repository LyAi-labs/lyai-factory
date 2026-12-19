#!/usr/bin/env python3
"""Pruebas del validador de specs (2026-10-30). Uso: python3 test_validar_spec.py → exit 0 si todo bien.
Cada caso dice si el validador debe aceptar o rechazar; los rechazos prueban que sabe fallar."""
import os
import subprocess
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VALIDADOR = os.path.join(RAIZ, "nucleo/validar-spec.py")
PLANTILLAS = os.path.join(RAIZ, "docs/plantillas")

FTD_BUENA = """---
id: 3f2a9c1d0b7e
origen: vulnerabilidad
carril: FTD
riesgo: codigo
humano: no
humano_motivo: parche menor sin cambio de API; lo revisan los 4 revisores
estado: borrador
creado: 2026-10-30
---
# Subir anyio a 4.14.2

## Qué
Cerrar la alerta crítica de Dependabot de anyio subiendo a la versión con parche.

## Alcance
- Entra: backend/requirements.txt
- Fuera de alcance: otras dependencias

## Criterios de aceptación
- CUANDO se instala el backend EL SISTEMA DEBE usar anyio 4.14.2. Comprobación: `docker exec lyai_app_backend pip show anyio | grep -qx 'Version: 4.14.2'`

## Ficheros
- `backend/requirements.txt`

## Brain citado
- `frontend/DEPENDENCIAS.md`

## Sin comprobar
- nada

## Checklist
- [ ] subir la versión · prueba: `grep -c anyio==4.14.2 backend/requirements.txt`

## Evidencia

## Siguiente paso
Aprobación de Ignacio.
"""


def ftd(texto):
    d = tempfile.mkdtemp()
    p = os.path.join(d, "2026-10-30-prueba.md")
    with open(p, "w", encoding="utf8") as f:
        f.write(texto)
    return p


def sdd(spec, plan=True, tasks=True, hecho=False):
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "spec.md"), "w", encoding="utf8") as f:
        f.write(spec)
    if plan:
        with open(os.path.join(d, "plan.md"), "w", encoding="utf8") as f:
            f.write("## Enfoque\nMover la consola.\n\n## Ficheros\n- `frontend/app/live.tsx`\n\n"
                    "## Riesgos\n- regresión en vista · rollback del web\n\n## Pruebas\n- test del flujo, visto fallar antes\n")
    if tasks:
        with open(os.path.join(d, "tasks.md"), "w", encoding="utf8") as f:
            f.write(f"- [{'x' if hecho else ' '}] 1 · mover la consola · Prueba: `grep -c OwnerInlineConsole frontend/app/live.tsx`\n")
    return d


SDD_SPEC = FTD_BUENA.replace("carril: FTD", "carril: SDD").replace("riesgo: codigo", "riesgo: datos") \
    .replace("humano: no", "humano: si").split("## Ficheros")[0] \
    .replace("## Criterios de aceptación", "## Historias (priorizadas)\n- P1 · subir anyio · criterio 1\n\n## Criterios de aceptación") + \
    "## Brain citado\n- `APP-MAP.md`\n\n## Sin comprobar\n- nada\n\n## Siguiente paso\nAprobación de Ignacio.\n"

CASOS = [
    ("FTD bien escrita", ftd(FTD_BUENA), 0),
    ("plantilla FTD sin rellenar", os.path.join(PLANTILLAS, "spec-ftd.md"), 1),
    ("criterio sin comprobación", ftd(FTD_BUENA.replace(". Comprobación: `docker exec lyai_app_backend pip show anyio | grep -qx 'Version: 4.14.2'`", ".")), 1),
    ("criterio sin CUANDO/DEBE", ftd(FTD_BUENA.replace("CUANDO se instala el backend EL SISTEMA DEBE usar", "Usar")), 1),
    ("riesgo datos en carril FTD", ftd(FTD_BUENA.replace("riesgo: codigo", "riesgo: datos")), 1),
    ("seguridad crítica sin humano", ftd(FTD_BUENA.replace("riesgo: codigo", "riesgo: seguridad-usuario")), 1),
    ("hecho con tareas sin marcar", ftd(FTD_BUENA.replace("estado: borrador", "estado: hecho")), 1),
    ("sin fuera de alcance", ftd(FTD_BUENA.replace("- Fuera de alcance: otras dependencias\n", "")), 1),
    ("comprobación trivial", ftd(FTD_BUENA.replace("docker exec lyai_app_backend pip show anyio | grep -qx 'Version: 4.14.2'", "true")), 1),
    ("comprobación sin aserción", ftd(FTD_BUENA.replace(" | grep -qx 'Version: 4.14.2'", "")), 1),
    ("prueba que recrea producción", ftd(FTD_BUENA.replace("prueba: `grep -c anyio==4.14.2 backend/requirements.txt`", "prueba: `docker-compose up -d x && test -n y`")), 1),
    ("prueba con down -v", ftd(FTD_BUENA.replace("prueba: `grep -c anyio==4.14.2 backend/requirements.txt`", "prueba: `docker-compose down -v && test -n y`")), 1),
    ("comprobación con git push", ftd(FTD_BUENA.replace("docker exec lyai_app_backend pip show anyio | grep -qx 'Version: 4.14.2'", "git push origin main && test -n y")), 1),
    ("pip install en el contenedor vivo", ftd(FTD_BUENA.replace("docker exec lyai_app_backend pip show anyio", "docker exec lyai_app_backend pip install anyio && pip show anyio")), 1),
    ("pip install en desechable sí", ftd(FTD_BUENA.replace("docker exec lyai_app_backend pip show anyio", "docker run --rm img sh -c 'pip install -q anyio && pip show anyio'")), 0),
    ("comprobación que escribe fichero", ftd(FTD_BUENA.replace("docker exec lyai_app_backend pip show anyio", "pip show anyio > /tmp/x; cat /tmp/x")), 1),
    ("redirigir a /dev/null sí", ftd(FTD_BUENA.replace("docker exec lyai_app_backend pip show anyio", "docker exec lyai_app_backend pip show anyio 2>/dev/null")), 0),
    ("docker compose inexistente", ftd(FTD_BUENA.replace("## Ficheros\n", "## Ficheros\n- reconstruir con `docker compose build x`\n")), 1),
    ("secreto en el texto", ftd(FTD_BUENA.replace("## Ficheros\n", "## Ficheros\n- postgres://lyai:clave@db/x\n")), 1),
    ("infra sin EJECUTA", ftd(FTD_BUENA.replace("riesgo: codigo", "riesgo: infra").replace("humano: no", "humano: si")), 1),
    ("infra con EJECUTA", ftd(FTD_BUENA.replace("riesgo: codigo", "riesgo: infra").replace("humano: no", "humano: si").replace("Aprobación de Ignacio.", "Pedir EJECUTA a Ignacio.")), 0),
    ("SDD hecho sin evidencia", sdd(SDD_SPEC.replace("estado: borrador", "estado: hecho"), hecho=True), 1),
    ("--rm no es rm", ftd(FTD_BUENA.replace("docker exec lyai_app_backend pip show anyio", "docker run --rm -v a:b:ro img pip show anyio")), 0),
    ("rm de verdad en una prueba", ftd(FTD_BUENA.replace("docker exec lyai_app_backend pip show anyio", "rm -rf /tmp/x; pip show anyio")), 1),
    ("avisar de que docker compose no existe sí", ftd(FTD_BUENA.replace("## Ficheros\n", "## Ficheros\n- aquí `docker compose` no existe\n")), 0),
    ("SDD completa", sdd(SDD_SPEC), 0),
    ("SDD sin plan.md", sdd(SDD_SPEC, plan=False), 1),
    ("plantilla SDD sin rellenar", os.path.join(PLANTILLAS, "sdd"), 1),
    ("FTD varios ficheros sin sección Diseño", ftd(FTD_BUENA.replace("creado: 2026-10-30", "creado: 2026-11-16").replace("## Ficheros\n- `backend/requirements.txt`\n", "## Ficheros\n- `backend/requirements.txt`\n- `backend/server.py`\n")), 1),
    ("FTD sin Diseño con fichero nuevo", ftd(FTD_BUENA.replace("creado: 2026-10-30", "creado: 2026-11-16").replace("## Ficheros\n- `backend/requirements.txt`\n", "## Ficheros\n- `backend/requirements.txt` (nuevo)\n")), 1),
    ("FTD con sección Diseño incompleta", ftd(FTD_BUENA.replace("creado: 2026-10-30", "creado: 2026-11-16").replace("## Ficheros\n- `backend/requirements.txt`\n", "## Ficheros\n- `backend/requirements.txt`\n- `backend/server.py`\n").replace("## Criterios de aceptación", "## Diseño\n- Módulos: módulo A\n- Interfaz: interfaz B\n\n## Criterios de aceptación")), 1),
    ("FTD con sección Diseño vacía", ftd(FTD_BUENA.replace("creado: 2026-10-30", "creado: 2026-11-16").replace("## Ficheros\n- `backend/requirements.txt`\n", "## Ficheros\n- `backend/requirements.txt`\n- `backend/server.py`\n").replace("## Criterios de aceptación", "## Diseño\n\n## Criterios de aceptación")), 1),
    ("FTD con sección Diseño completa", ftd(FTD_BUENA.replace("creado: 2026-10-30", "creado: 2026-11-16").replace("## Ficheros\n- `backend/requirements.txt`\n", "## Ficheros\n- `backend/requirements.txt`\n- `backend/server.py`\n").replace("## Criterios de aceptación", "## Diseño\n- Módulos: módulo A\n- Interfaz: interfaz B\n- No se mezcla: regla C\n\n## Criterios de aceptación")), 0),
    ("FTD un solo fichero sin Diseño acepta", ftd(FTD_BUENA.replace("creado: 2026-10-30", "creado: 2026-11-16")), 0),
    ("FTD varios ficheros anterior a la vigencia sin Diseño", ftd(FTD_BUENA.replace("## Ficheros\n- `backend/requirements.txt`\n", "## Ficheros\n- `backend/requirements.txt`\n- `backend/server.py`\n")), 0),
]

fallos = 0
for nombre, ruta, esperado in CASOS:
    p = subprocess.run([sys.executable, VALIDADOR, ruta], capture_output=True, text=True)
    r = p.returncode
    ok = r == esperado and (esperado == 0 or p.stdout.startswith("NO CUMPLE"))
    fallos += not ok
    print(("ok   " if ok else "MAL  ") + f"{'acepta ' if esperado == 0 else 'rechaza'} (exit={r}) | {nombre}")
print(f"\n{len(CASOS) - fallos}/{len(CASOS)} casos correctos")
sys.exit(1 if fallos else 0)
