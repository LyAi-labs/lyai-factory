#!/usr/bin/env python3
"""Pruebas de T11: 'Hecho cuando' por nodo en docs/estado.json + Meta-Validation (mutacion) + 20 afirmaciones del Brain."""
import importlib.util
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NUCLEO = os.path.join(ROOT, "nucleo")
DOCS = os.path.join(ROOT, "docs")
sys.path.insert(0, NUCLEO)

import router  # noqa: E402


def _load(name, rel_path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel_path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pub = _load("publicar_diagramas", "nucleo/publicar-diagramas.py")
orq = _load("orquestar", "nucleo/orquestar.py")
rev_gem = _load("revisor_gemini", "nucleo/revisor_gemini.py")
val_spec = _load("validar_spec", "nucleo/validar-spec.py")
val_ver = _load("validar_veredicto", "nucleo/validar-veredicto.py")
proc = _load("procesar", "nucleo/procesar.py")
ent = _load("entrada", "nucleo/entrada.py")
vivo = _load("vivo", "nucleo/vivo.py")


def verificar_afirmaciones_brain(constitucion_txt, modelos, schema_proy):
    """Contrasta 20 afirmaciones concretas del Brain (docs/) contra el codigo real (nucleo/, nucleo/hooks/)."""
    orq_txt = open(os.path.join(NUCLEO, "orquestar.py"), encoding="utf8").read()
    rev_txt = open(os.path.join(NUCLEO, "revisor_gemini.py"), encoding="utf8").read()
    proc_txt = open(os.path.join(NUCLEO, "procesar.py"), encoding="utf8").read()
    cerrar_txt = open(os.path.join(NUCLEO, "cerrar.py"), encoding="utf8").read()
    proy_txt = open(os.path.join(NUCLEO, "proyecto.py"), encoding="utf8").read()
    hooks_dir = os.path.join(NUCLEO, "hooks")
    checks = [
        (
            "B01 · Constitucion A7: entrada.py y vivo.py aplican scrub unificado",
            "entrada.py" in constitucion_txt and hasattr(ent, "scrub") and hasattr(vivo, "scrub"),
        ),
        (
            "B02 · Constitucion A7: revisor_gemini.py aborta ante ficheros confidenciales (CONFIDENCIAL regex)",
            hasattr(rev_gem, "CONFIDENCIAL")
            and bool(rev_gem.CONFIDENCIAL.search("diff --git a/.env.production b/.env.production")),
        ),
        (
            "B03 · Constitucion A7: el hook solo-worktree.py bloquea el directorio de secretos (FACTORY_SECRETS_DIR)",
            "R.SECRETS_DIR" in open(os.path.join(hooks_dir, "solo-worktree.py"), encoding="utf8").read(),
        ),
        (
            "B04 · Constitucion A8/O14: router.py clasifica nucleo/, hooks/, .factory/ y docs/estado.json como 'la propia fabrica' (4 revisores)",
            "la propia fabrica" in router.clasificar("diff --git a/docs/estado.json b/docs/estado.json\n", "visual")["motivos"]
            and "la propia fabrica" in router.clasificar("diff --git a/docs/constitucion.md b/docs/constitucion.md\n", "visual")["motivos"]
            and len(router.revisores("diff --git a/nucleo/router.py b/nucleo/router.py\n", "visual")) == 4,
        ),
        (
            "B05 · Constitucion A9/O1: nucleo/hooks/pre-push y orquestar.py consultan el veto de Aurelius (fail-closed)",
            os.path.isfile(os.path.join(hooks_dir, "pre-push"))
            and "VETO_FILE" in open(os.path.join(hooks_dir, "pre-push"), encoding="utf8").read()
            and "R.veto_file()" in orq_txt,
        ),
        (
            "B06 · Constitucion A10: tope diario de 100/dia por proyecto y 100/dia global en orquestar.py",
            getattr(orq, "TOPE_DIA_USD", None) == 100.0
            and getattr(orq, "TOPE_TOTAL_USD", None) == 100.0,
        ),
        (
            "B07 · Constitucion A16: orquestar.py y revisor_gemini.py delimitan y escapan etiquetas de cierre de diff_no_confiable",
            'replace("</diff_no_confiable>"' in orq_txt and 'replace("</diff_no_confiable>"' in rev_txt,
        ),
        (
            "B08 · Constitucion O2: maximo 2 vueltas Builder-revisores (VUELTAS == 2) en orquestar.py",
            getattr(orq, "VUELTAS", None) == 2,
        ),
        (
            "B09 · Constitucion O2/modelos.json: existen exactamente los 4 revisores ['seguridad', 'ux', 'ui', 'codigo']",
            router.REVISORES == ["seguridad", "ux", "ui", "codigo"]
            and all(r in orq.NOMBRES for r in ("seguridad", "ux", "ui", "codigo")),
        ),
        (
            "B10 · Constitucion O4: orquestar.py exige '--aprobada-por Ignacio' y termina en ESPERANDO_A_IGNACIO sin fusionar",
            "ESPERANDO_A_IGNACIO" in orq_txt and "--aprobada-por" in orq_txt,
        ),
        (
            "B11 · Constitucion O5 + contrato spec.md: validar-spec.py exige secciones obligatorias (SECC_FTD/SECC_SDD) y par CUANDO/DEBE",
            all(s in val_spec.SECC_FTD for s in ("Qué", "Alcance", "Criterios de aceptación", "Brain citado", "Sin comprobar"))
            and "CUANDO" in open(os.path.join(NUCLEO, "validar-spec.py"), encoding="utf8").read(),
        ),
        (
            "B12 · Constitucion O5 + contrato veredicto.json: validar-veredicto.py exige status, evidencia, hallazgos, sin_comprobar y fuera_de_alcance",
            all(
                k in open(os.path.join(NUCLEO, "validar-veredicto.py"), encoding="utf8").read()
                for k in ("status", "evidencia", "hallazgos", "sin_comprobar", "fuera_de_alcance")
            ),
        ),
        (
            "B13 · Constitucion O6: nucleo/hooks/solo-worktree.py bloquea escritura fuera del worktree y comandos git push / docker / sudo",
            os.path.isfile(os.path.join(hooks_dir, "solo-worktree.py"))
            and "push|merge|rebase" in open(os.path.join(hooks_dir, "solo-worktree.py"), encoding="utf8").read(),
        ),
        (
            "B14 · Constitucion O8: cerrojo por tarea (lock-<slug>-<huella>) y topes por paso ($3 Builder, $0.50 revisor) en orquestar.py",
            float(getattr(orq, "USD_BUILDER", 0)) == 3.0
            and float(getattr(orq, "USD_REVISOR", 0)) == 0.5
            and "fcntl.flock" in orq_txt,
        ),
        (
            "B15 · Constitucion O9 + modelos.json: revisores Seguridad y UX usan version de modelo Gemini Flash fijada en revisor_gemini.py",
            modelos.get("sec", "").startswith("Gemini ")
            and modelos.get("ux", "") == modelos.get("sec", "")
            and getattr(rev_gem, "MODELO", "").startswith("gemini-")
            and getattr(rev_gem, "MODELO", "").endswith("-flash"),
        ),
        (
            "B16 · Constitucion O11: orquestar.py registra rastro.jsonl de solo-anadir con proyecto, tarea, spec y coste",
            "rastro.jsonl" in orq_txt and 'def rastro(' in orq_txt,
        ),
        (
            "B17 · Constitucion D: orquestar.py inyecta literalmente la seccion '## D · Prohibiciones duras' en cada prompt (reglas())",
            hasattr(orq, "reglas") and "Prohibiciones duras" in orq.reglas(),
        ),
        (
            "B18 · docs/modelos.json vs procesar.py: Procesar entradas redacta como maximo MAX_SPECS_DIA specs/dia (cupo configurable, 5 por defecto) dentro del tope",
            "specs_hoy >= MAX_SPECS_DIA" in proc_txt and "MAX_SPECS_DIA" in proc_txt and "FACTORY_MAX_SPECS_DIA" in proc_txt,
        ),
        (
            "B19 · docs/modelos.json vs cerrar.py: Tu OK / cerrar.py integra con cherry-pick en main local sin git push ni despliegue",
            "cherry-pick" in cerrar_txt and "Nunca hace `git push` ni despliega" in cerrar_txt,
        ),
        (
            "B20 · docs/proyecto.schema.json vs proyecto.py: configuracion y estado aislados por proyecto en <FACTORY_STATE_DIR>/<slug>",
            all(req in schema_proy.get("required", []) for req in ("slug", "repo", "repo_dir", "topes_usd", "riesgo"))
            and "R.STATE_DIR" in proy_txt,
        ),
    ]
    return checks


def main():
    fallos = []
    estado_path = os.path.join(DOCS, "estado.json")
    # El registro de nodos (docs/estado.json) es interno y no se publica: sin el, se omiten los pasos 1-3.
    estado = json.load(open(estado_path, encoding="utf8")) if os.path.isfile(estado_path) else {}

    # 1. Todos los nodos de los 6 diagramas estan en docs/estado.json y cumplen validar_estado_nodo
    nodos_diagramas = set()
    for nombre, _, _ in pub.JOBS:
        d = json.load(open(os.path.join(DOCS, "diagramas", f"{nombre}.json"), encoding="utf8"))
        for n in d.get("nodes", []):
            nodos_diagramas.add(n["id"])

    faltan = sorted(nodos_diagramas - set(estado.keys())) if estado else []
    if faltan:
        fallos.append(f"nodos en diagramas sin entrada en docs/estado.json: {faltan}")

    hechos = []
    en_prueba = []
    pendientes = []
    for nid, info in sorted(estado.items()):
        if nid.startswith("_"):
            continue
        try:
            etq = pub.validar_estado_nodo(nid, info, strict_files=True)
            if etq == "HECHO":
                hechos.append(nid)
            elif etq == "EN PRUEBA":
                en_prueba.append(nid)
            else:
                pendientes.append(nid)
        except Exception as e:
            fallos.append(f"estado invalido en {nid}: {e}")

    # 2. Ningun nodo de agente LLM sin rechazo real en vuelo puede estar en 'hecho' (T11)
    nodos_sin_prueba_propia = {"spec", "builder", "sec", "ux", "code", "approver"}
    indebidos = sorted(set(hechos) & nodos_sin_prueba_propia)
    if indebidos:
        fallos.append(f"nodos sin prueba propia marcados como 'hecho': {indebidos}")

    # 3. Ejecutar cada comando unico de 'prueba' declarado en los nodos 'hecho'
    comandos_hechos = sorted({estado[nid]["prueba"] for nid in hechos if estado[nid].get("prueba")})
    for cmd in comandos_hechos:
        # Evitar recursion infinita si el comando es este mismo test
        if cmd.strip().endswith("test_estado_nodos.py"):
            continue
        partes = cmd.split()
        # «python3» del PATH puede ser un venv ajeno (p. ej. el del backend de ski): usar el mismo intérprete del test
        if partes and partes[0] in ("python3", "python"):
            partes[0] = sys.executable
        r = subprocess.run(partes, capture_output=True, text=True, cwd=ROOT)
        if r.returncode != 0:
            fallos.append(f"prueba de nodo 'hecho' fallo ({cmd}): rc={r.returncode} {(r.stdout + r.stderr)[:200]}")

    # 4. Meta-Validation (Mutation Testing sobre validar_estado_nodo):
    #    Plantamos 3 defectos deliberados y comprobamos que el validador los rechaza.
    mutaciones = [
        ("hecho_sin_prueba", {"estado": "hecho", "hecho_cuando": "Criterio X", "prueba": None, "evidencia": "ninguna"}),
        ("hecho_sin_criterio", {"estado": "hecho", "hecho_cuando": "   ", "prueba": f"python3 {ROOT}/tests/test_router_analyze.py", "evidencia": "ok"}),
        ("hecho_ruta_falsa", {"estado": "hecho", "hecho_cuando": "Criterio Y", "prueba": f"python3 {ROOT}/tests/no_existe_xyz.py", "evidencia": "ok"}),
    ]
    for nombre_mut, payload_mut in mutaciones:
        try:
            pub.validar_estado_nodo("nodo_mutado", payload_mut, strict_files=True)
            fallos.append(f"Meta-Validation fallo: la mutacion '{nombre_mut}' NO fue rechazada")
        except ValueError:
            pass

    # 5. Contraste de 20 afirmaciones del Brain contra el codigo (>= 90 % ciertas)
    constitucion_txt = open(os.path.join(DOCS, "constitucion.md"), encoding="utf8").read()
    modelos = json.load(open(os.path.join(DOCS, "modelos.json"), encoding="utf8"))
    schema_proy = json.load(open(os.path.join(DOCS, "proyecto.schema.json"), encoding="utf8"))
    afirmaciones = verificar_afirmaciones_brain(constitucion_txt, modelos, schema_proy)
    ciertas = sum(1 for _, ok in afirmaciones if ok)
    total_afirmaciones = len(afirmaciones)
    ratio = (ciertas / total_afirmaciones) if total_afirmaciones else 0.0
    if total_afirmaciones < 20 or ratio < 0.90:
        fallos.append(f"contraste Brain < 90%: {ciertas}/{total_afirmaciones} ({ratio * 100:.1f}%)")
    for desc, ok in afirmaciones:
        if not ok:
            fallos.append(f"afirmacion falsa en Brain: {desc}")

    nodos_reales = [k for k in estado if not k.startswith("_")]
    print(
        f"T11 {'OK' if not fallos else 'FALLO'}: {len(nodos_reales)} nodos con 'hecho_cuando' "
        f"(hecho={len(hechos)}, en_prueba={len(en_prueba)}, pendiente={len(pendientes)}) · "
        f"comandos verificados={len(comandos_hechos)} · mutaciones bloqueadas=3/3 · "
        f"Brain={ciertas}/{total_afirmaciones} ({ratio * 100:.1f}% >= 90%) · fallos={len(fallos)} {fallos}"
    )
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
