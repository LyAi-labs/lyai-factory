#!/usr/bin/env python3
"""Prueba de nucleo/context_engine.py (LyAi Context Engine v2)."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nucleo"))
import context_engine  # noqa: E402
import proyecto  # noqa: E402


def main():
    os.environ.setdefault("FACTORY_SIN_INVENTARIO", "1")
    fallos = []
    cfg = proyecto.cargar("lyai-dnbculture")
    spec_path = ""  # spec sintetica: la version publica no lee specs reales
    spec_txt = open(spec_path, encoding="utf8").read() if os.path.isfile(spec_path) else "# ArenaTrackCard\nriesgo: visual\n## Ficheros\n- `web/src/components/ArenaTrackCard.tsx`\n"
    pack, prompt_txt = context_engine.ensamblar(cfg, spec_txt, tid="test-cp", huella="3c9d9624ad1b")

    if pack.get("schema") != "lyai-os-context-pack/v2":
        fallos.append(f"schema inesperado: {pack.get('schema')}")
    for plano in ("plano_1_governance", "plano_2_knowledge_memory", "plano_3_devops", "plano_4_factory"):
        if not isinstance(pack.get(plano), dict) or not pack[plano]:
            fallos.append(f"falta {plano}")
    p1 = pack["plano_1_governance"]
    if not p1.get("constitucion_factory_md"):
        fallos.append(f"hashes TIER 1 / Constitucion vacios: {p1}")
    if "inventario" not in pack["plano_3_devops"]:
        fallos.append("falta inventario en plano_3_devops")
    p2 = pack["plano_2_knowledge_memory"]
    if "web/src/components/ArenaTrackCard.tsx" not in p2.get("ficheros_objetivo", []):
        fallos.append(f"no extrajo ficheros_objetivo: {p2.get('ficheros_objetivo')}")
    if len(p2.get("reglas_diseno_aplicables", [])) < 10:
        fallos.append(f"esperaba >=10 reglas SD aplicables en tarea visual, obtuvo {len(p2.get('reglas_diseno_aplicables', []))}")
    if "<context_pack_lyai_os" not in prompt_txt or "[Plano 2 · Sistema de Diseno LyAi]" not in prompt_txt:
        fallos.append("formatear_prompt no incluyo las secciones esperadas")

    import tempfile
    with tempfile.TemporaryDirectory() as td:
        context_engine.registrar_aprendizaje(
            td, "lyai-dnbculture", "t-1", "ui",
            ["SD-03: boton mute de 32px (< 48px)"],
            "diff --git a/web/src/components/ArenaTrackCard.tsx b/web/src/components/ArenaTrackCard.tsx\n"
        )
        ap = context_engine.leer_aprendizaje_continuo(td, ficheros_objetivo=["web/src/components/ArenaTrackCard.tsx"])
        if not ap or "SD-03" not in ap[0]:
            fallos.append(f"aprendizaje_continuo no recupero leccion previa: {ap}")

    print(
        f"CONTEXT ENGINE {'OK' if not fallos else 'FALLO'}: schema={pack.get('schema')} · "
        f"ficheros={len(p2.get('ficheros_objetivo', []))} · lecciones={len(p2.get('lecciones_wiki', []))} · "
        f"reglas_sd={len(p2.get('reglas_diseno_aplicables', []))} · fallos={len(fallos)} {fallos}"
    )
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
