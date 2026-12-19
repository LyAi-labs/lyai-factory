#!/usr/bin/env python3
"""dimensionar · orquestador de dimensionado (t-6dff1b4370, 2026-11-26).

Decide CUÁNTA fábrica merece una tarea (su INTENSIDAD), por código y sin modelos: esfuerzo por rol, si la
coherencia necesita modelo, si hace falta el revisor de premisas, qué revisores pasan, qué revisor va con otra
familia de modelo y cuántas aprobaciones de Ignacio hacen falta.

Intensidad dinámica (Ignacio, 2026-12-10): deroga «4 revisores siempre» (2026-11-05). Cada tarea usa la fábrica
con la intensidad que necesita. Ignacio puede forzarla (`--intensidad`), pero lo que toca el diff solo la SUBE,
nunca la baja. Verificador y Approver van siempre, en todas las intensidades.

Datos que lo justifican (192 ejecuciones 30-10 → 26-11, docs/estudio-dimensionado-2026-11-26.md):
- Perfil sensible (46 ejecuciones, ~200 revisiones): 5 rechazos en total; el de seguridad, 1 en toda la historia.
- Las objeciones reales se concentran en ux/ui/código sobre cambios visuales.
- 37 % de ejecuciones acaban ESCALADAS; 13 por «spec no ejecutable» detectado tarde (coherencia tras escribir la spec).
- Coherencia con modelo: mediana 372 s; builder 157 s. En una spec pequeña la coherencia cuesta más que construir.

Uso: dimensionar.py <spec.md> [diff]   → imprime el perfil en JSON.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import router  # noqa: E402

PERFILES = ("ligero", "estandar", "sensible", "blindado")  # de menos a más intensidad
# Nombres que usa Ignacio («intensidad ligera») → perfil interno.
ALIAS = {"ligera": "ligero", "ligero": "ligero", "estandar": "estandar", "estándar": "estandar",
         "sensible": "sensible", "blindada": "blindado", "blindado": "blindado"}


def normalizar(nombre):
    """Nombre de intensidad → perfil interno; None si no es válido o viene vacío."""
    return ALIAS.get((nombre or "").strip().lower())


def _max(a, b):
    return a if PERFILES.index(a) >= PERFILES.index(b) else b
# Gemini 4 Hydrogen con esfuerzo medio por defecto (Ignacio, 2026-12-10): ya no se baja a low; blindada sube a high.
ESFUERZO = {
    "ligero":   {"spec": "medium", "builder": "medium", "revisor": "medium", "approver": "medium"},
    "estandar": {"spec": "medium", "builder": "medium", "revisor": "medium", "approver": "medium"},
    "sensible": {"spec": "medium", "builder": "medium", "revisor": "medium", "approver": "medium"},
    "blindado": {"spec": "high", "builder": "high", "revisor": "high", "approver": "high"},
}


def _campo(spec, nombre):
    m = re.search(rf"^{nombre}:\s*(\S+)", spec or "", re.M)
    return m.group(1) if m else ""


def _lista(spec, seccion):
    m = re.search(rf"^## {seccion}\s*\n(.*?)(?=^## |\Z)", spec or "", re.M | re.S)
    return len(re.findall(r"^- ", m.group(1), re.M)) if m else None


def perfil(spec, diff=None, modo=None, slug=None, forzado=None):
    """Perfil de la tarea. `forzado` (Ignacio) puede subir o bajar la intensidad calculada por la spec, pero nunca
    por debajo del mínimo que exige el riesgo: SDD, riesgo de datos/seguridad o un diff con motivo sensible ⇒
    sensible; modo blindado ⇒ blindado."""
    carril = _campo(spec, "carril").upper() or "FTD"
    riesgo = _campo(spec, "riesgo") or "codigo"
    nf, nc = _lista(spec, "Ficheros"), _lista(spec, r"Criterios de aceptaci[oó]n")
    motivos = []
    if diff:
        c = router.clasificar(diff, riesgo, slug)
        motivos = [m for m in c["motivos"] if m != "fuera de lo visual"]
        nf = max(nf or 0, c["ficheros"])
    if modo == "blindado":
        p = "blindado"
    elif carril == "SDD" or riesgo in router.RIESGOS_NO_LIGEROS or motivos:
        p = "sensible"
    elif nf is not None and nc is not None and nf <= 2 and nc <= 4:
        p = "ligero"
    else:
        p = "estandar"
    minimo = p if p in ("sensible", "blindado") else "ligero"
    f = normalizar(forzado)
    if f:
        p = _max(f, minimo)
    return {
        "perfil": p,
        "forzado": f,
        "carril": carril,
        "riesgo": riesgo,
        "ficheros": nf,
        "criterios": nc,
        "motivos": motivos,
        "esfuerzo": ESFUERZO[p],
        # Coherencia con modelo solo donde aporta: SDD o sensible. En ligero/estándar basta coherencia_sdd.py (código).
        "coherencia_llm": p in ("sensible", "blindado") and carril == "SDD",
        # Revisor de premisas: la spec frente al sistema real, antes del Builder.
        "premisas": p in ("sensible", "blindado"),
        # Un revisor de otra familia distinta a la del Builder (Gemini ⇒ Claude). Plan mensual: sin coste por uso.
        "otra_familia": (["codigo", "seguridad"] if p in ("sensible", "blindado") else ["codigo"] if p == "estandar" else []),
    }


def subir(perfil_d):
    """Siguiente intensidad (tras un rechazo en ligera, la segunda vuelta va en estándar)."""
    p = perfil_d.get("perfil") or "estandar"
    return PERFILES[min(PERFILES.index(p) + 1, len(PERFILES) - 1)]


def revisores(perfil_d, diff, riesgo, slug=None, modo=None):
    """Revisores según intensidad. Ligera: código, y UI si el diff toca algo visual. Estándar: lo que pide el diff
    (router.revisores). Sensible y blindada: los 4. El Approver va siempre aparte."""
    p = (perfil_d or {}).get("perfil") or "estandar"
    if p in ("sensible", "blindado") or modo == "blindado":
        return list(router.REVISORES)
    if p == "ligero":
        _s, visual, _4 = router._reglas(slug)
        fs = router.ficheros(diff or "")
        return ["codigo"] + (["ui"] if any(visual.search(x) for x in fs) else [])
    return router.revisores(diff, riesgo, slug, modo=modo)


def aprobaciones(perfil_d):
    """Aprobaciones de Ignacio: 1 (solo al cerrar, ve spec y diff juntos) en ligera; 2 (spec y cierre) en el resto."""
    return 1 if (perfil_d or {}).get("perfil") == "ligero" else 2


def esfuerzo(perfil_d, rol):
    e = (perfil_d or {}).get("esfuerzo") or ESFUERZO["estandar"]
    return e.get(rol) or e["revisor"]


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    s = open(sys.argv[1], encoding="utf8").read()
    d = open(sys.argv[2], encoding="utf8").read() if len(sys.argv) > 2 else None
    print(json.dumps(perfil(s, d, forzado=os.environ.get("FACTORY_INTENSIDAD")), ensure_ascii=False, indent=1))
