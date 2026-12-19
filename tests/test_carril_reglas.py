#!/usr/bin/env python3
"""Prueba de nucleo/validar-spec.py, nucleo/analizar.py y nucleo/router.py:
Verifica que el carril se elige por reglas y que seguridad exige carril SDD."""
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nucleo"))
import analizar  # noqa: E402
import router  # noqa: E402

PLANTILLAS = os.path.join(os.path.dirname(__file__), "..", "docs", "plantillas")
VALIDAR = os.path.join(os.path.dirname(__file__), "..", "nucleo", "validar-spec.py")


def test_analizar_reglas_seguridad():
    it_sec = {
        "title": "SEC-025: CVE-2026-9999 critical remote exploit",
        "severity": "critical",
        "source": "aurelius_triaje"
    }
    res = analizar.analizar(it_sec, {})
    assert res["carril"] == "SDD", f"Esperado SDD, obtenido {res['carril']}"
    assert res["riesgo"] == "seguridad", f"Esperado seguridad, obtenido {res['riesgo']}"

    it_normal = {
        "title": "Actualizar color de boton",
        "severity": "low",
        "source": "github_issues"
    }
    res_norm = analizar.analizar(it_normal, {})
    assert res_norm["carril"] == "FTD", f"Esperado FTD, obtenido {res_norm['carril']}"


def test_router_revisores_seguridad():
    revs = router.revisores("", "seguridad")
    assert revs == router.REVISORES, f"Esperado todos los revisores para seguridad, obtenido {revs}"


def test_validar_spec_seguridad_exige_sdd():
    base_ftd = open(os.path.join(os.path.dirname(__file__), "fixture-spec.md"), encoding="utf8").read() if os.path.isfile(os.path.join(os.path.dirname(__file__), "fixture-spec.md")) else None
    if not base_ftd:
        # Usar plantilla FTD rellenada
        base_ftd = """---
id: 1234567890ab
origen: vulnerabilidad
carril: FTD
riesgo: seguridad
humano: si
humano_motivo: seguridad crítica
estado: borrador
creado: 2026-11-05
---

# Titulo

## Contexto
Parche de seguridad.

## Alcance
- Entra: `frontend/src/A.tsx`
- Fuera de alcance: nada mas

## Ficheros
- `frontend/src/A.tsx`

## Criterios de aceptación
- CUANDO se parchea EL SISTEMA DEBE estar protegido. Comprobación: `test -f frontend/src/A.tsx`

## Checklist
- [ ] Builder: aplicar parche. Comprobación: `test -f frontend/src/A.tsx`
"""
    else:
        base_ftd = base_ftd.replace("riesgo: codigo", "riesgo: seguridad")

    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
        f.write(base_ftd)
        tmp_path = f.name

    try:
        r = subprocess.run([sys.executable, VALIDAR, tmp_path], capture_output=True, text=True)
        assert r.returncode != 0, "validar-spec debería rechazar riesgo seguridad en carril FTD"
        assert "exige carril SDD" in r.stdout or "exige carril SDD" in r.stderr, f"Mensaje esperado de fallo no encontrado: {r.stdout}"
    finally:
        os.unlink(tmp_path)


def test_validar_sdd_seguridad_exige_humano():
    with tempfile.TemporaryDirectory() as td:
        spec_sdd = f"""---
id: 1234567890ab
origen: vulnerabilidad
carril: SDD
riesgo: seguridad
humano: no
humano_motivo: automatico
estado: borrador
creado: 2026-11-05
---

# Titulo

## Contexto
Contexto.

## Alcance
- Entra: `frontend/src/A.tsx`
- Fuera de alcance: nada mas

## Ficheros
- `frontend/src/A.tsx`

## Criterios de aceptación
- CUANDO se parchea EL SISTEMA DEBE proteger. Comprobación: `test -f frontend/src/A.tsx`
"""
        plan_sdd = """# Plan

## Arquitectura
Cambio de seguridad.

## Pasos
1. Parchear

## Riesgos y mitigación
Ninguno.

## Verificación
test.
"""
        tasks_sdd = """# Tareas

## Tareas
- [ ] Tarea 1. Prueba: `test -f frontend/src/A.tsx`
"""
        with open(os.path.join(td, "spec.md"), "w") as f:
            f.write(spec_sdd)
        with open(os.path.join(td, "plan.md"), "w") as f:
            f.write(plan_sdd)
        with open(os.path.join(td, "tasks.md"), "w") as f:
            f.write(tasks_sdd)

        r = subprocess.run([sys.executable, VALIDAR, td], capture_output=True, text=True)
        assert r.returncode != 0, "validar-spec debería rechazar riesgo seguridad con humano: no"
        assert "exige humano: si" in r.stdout or "exige humano: si" in r.stderr, f"Mensaje esperado no encontrado: {r.stdout}"


if __name__ == "__main__":
    test_analizar_reglas_seguridad()
    print("OK test_analizar_reglas_seguridad")
    test_router_revisores_seguridad()
    print("OK test_router_revisores_seguridad")
    test_validar_spec_seguridad_exige_sdd()
    print("OK test_validar_spec_seguridad_exige_sdd")
    test_validar_sdd_seguridad_exige_humano()
    print("OK test_validar_sdd_seguridad_exige_humano")
    print("TODAS LAS PRUEBAS DE CARRIL POR REGLAS PASADAS CON ÉXITO")
