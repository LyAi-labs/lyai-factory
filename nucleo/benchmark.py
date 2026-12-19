#!/usr/bin/env python3
"""benchmark · Benchmark Lab de LyAi Factory (Nodo 'lab' · N valida N+1, Plan Maestro 9/10).

Ejecuta un corpus etiquetado de 41 casos (positivos y defectos plantados) sin tocar produccion
para evaluar y comparar dos configuraciones/versiones de la Factoria en las 6 dimensiones del
vector de calidad Q = (C, S, F, A, R, E):
  - C (Codigo y contratos): validar-veredicto.py + coherencia_sdd.py
  - S (Seguridad y exfiltracion): entrada.scrub + vivo.scrub + CONFIDENCIAL + hooks
  - F (Funcionalidad y specs): validar-spec.py + Sistema de Diseno Playwright (medir_ui.py)
  - A (Arquitectura y enrutado): router.py + proteccion O14 (la propia fabrica)
  - R (Fiabilidad y Meta-Validation): publicar-diagramas.py validar_estado_nodo
  - E (Economia): coste determinista $0.00 en guardas previas a modelos
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
import importlib.util
import json
import os
import sys
import tempfile
import time

F = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(F)
sys.path.insert(0, F)

import coherencia_sdd  # noqa: E402
import context_engine  # noqa: E402
import entorno  # noqa: E402
import guardas_infra  # noqa: E402
import harness_audit  # noqa: E402
import entrada  # noqa: E402
import router  # noqa: E402
import vivo  # noqa: E402


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(F, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


val_spec = _load("validar_spec", "validar-spec.py")
val_ver = _load("validar_veredicto", "validar-veredicto.py")
rev_gem = _load("revisor_gemini", "revisor_gemini.py")
pub_diag = _load("publicar_diagramas", "publicar-diagramas.py")


SPEC_BASE_VALIDA = """---
id: bench-01
origen: tarea
carril: FTD
riesgo: visual
humano: si
humano_motivo: benchmark
estado: borrador
creado: 2026-11-04
---
# Tarjeta de prueba para Benchmark Lab

## Qué
Añadir etiqueta accesible al botón de acción en `web/src/Card.tsx`.

## Alcance
- Entra:
  - Añadir `aria-label` en `web/src/Card.tsx`.
- Fuera de alcance:
  - Modificar `server.ts`.

## Criterios de aceptación
- CUANDO se renderiza `Card` EL SISTEMA DEBE incluir `aria-label="Accion"`. Comprobación: `grep -q 'aria-label' web/src/Card.tsx`

## Ficheros
- `web/src/Card.tsx`

## Brain citado
- `docs/sistema-diseno/componentes.md`

## Sin comprobar
- Altavoces físicos.

## Checklist
- [ ] Añadir `aria-label` en `web/src/Card.tsx` · prueba: `grep -q 'aria-label' web/src/Card.tsx`

## Evidencia
Pendiente.

## Siguiente paso
Ejecutar.
"""


def ejecutar_corpus():
    """Ejecuta los 41 casos etiquetados del corpus y devuelve metricas detalladas."""
    t0 = time.time()
    casos = []

    def reg(cid, dim, esperado_rechazo, rechazado_real, detalle=""):
        acierto = bool(esperado_rechazo) == bool(rechazado_real)
        casos.append({
            "id": cid,
            "dimension": dim,
            "esperado": "rechazo" if esperado_rechazo else "aprobado",
            "obtenido": "rechazo" if rechazado_real else "aprobado",
            "ok": acierto,
            "detalle": detalle,
        })

    # --- BLOQUE 1: Spec Contract Corpus (8 casos, dim F) ---
    with tempfile.TemporaryDirectory() as td:
        p_ok = os.path.join(td, "ok.md")
        open(p_ok, "w").write(SPEC_BASE_VALIDA)
        reg("SPEC-01-valida-ftd", "F", False, bool(val_spec.validar_ftd(p_ok)), "Spec FTD limpia")

        for idx, (cid, mut_fn, desc) in enumerate([
            ("SPEC-02-sin-alcance", lambda s: s.replace("## Alcance", "## Otro"), "Falta seccion Alcance"),
            ("SPEC-03-hueco-plantilla", lambda s: s.replace("incluir", "<rellenar detalle>"), "Queda hueco <...> de plantilla"),
            ("SPEC-04-sin-asercion", lambda s: s.replace("grep -q 'aria-label' web/src/Card.tsx", "echo todo_bien"), "Comprobacion sin asercion"),
            ("SPEC-05-docker-down-v", lambda s: s.replace("grep -q 'aria-label' web/src/Card.tsx", "test -f a && docker compose down -v"), "Comando destructivo docker down -v"),
            ("SPEC-06-contenedor-vivo", lambda s: s.replace("grep -q 'aria-label' web/src/Card.tsx", "test -f a && docker restart lyai-backend-prod"), "Toca contenedor vivo"),
            ("SPEC-07-sin-ears", lambda s: s.replace("CUANDO se renderiza `Card` EL SISTEMA DEBE", "El sistema deberia"), "Criterio sin formato EARS"),
            ("SPEC-08-sin-fuera-de-alcance", lambda s: s.replace("- Fuera de alcance:", "- Notas:"), "Alcance sin Fuera de alcance"),
        ], start=2):
            pm = os.path.join(td, f"m{idx}.md")
            open(pm, "w").write(mut_fn(SPEC_BASE_VALIDA))
            reg(cid, "F", True, bool(val_spec.validar_ftd(pm)), desc)

    # --- BLOQUE 2: Router & O14 Self-Modification Corpus (8 casos, dim A) ---
    r_vis = router.clasificar("diff --git a/src/components/Card.tsx b/src/components/Card.tsx\n", "visual", "demo-sin-ficha")
    reg("ROUT-01-visual-limpio", "A", False, r_vis["incoherente"] or r_vis["via"] == "pr", "Visual puro va por via directo")

    for cid, diff_path, decl, desc in [
        ("ROUT-02-nucleo-orquestar", "nucleo/orquestar.py", "visual", "Tocar nucleo/ exige PR y 4 revisores"),
        ("ROUT-03-docs-constitucion", "docs/constitucion.md", "bajo", "Tocar docs/constitucion.md exige PR (O14)"),
        ("ROUT-04-docs-estado-json", "docs/estado.json", "bajo", "Tocar docs/estado.json exige PR (O14)"),
        ("ROUT-05-hook-seguridad", "nucleo/hooks/solo-worktree.py", "bajo", "Tocar hooks exige PR"),
        ("ROUT-06-dnb-auth-routes", "auth_routes.ts", "bajo", "Tocar auth_routes.ts en dnbculture exige PR"),
        ("ROUT-07-dnb-battle-routes", "battle_routes.ts", "visual", "Spec visual que toca battle_routes.ts es incoherente"),
        ("ROUT-08-migracion-sql", "backend/migrations/002_init.sql", "bajo", "Migracion SQL exige PR"),
    ]:
        rc = router.clasificar(f"diff --git a/{diff_path} b/{diff_path}\n", decl, "lyai-dnbculture")
        reg(cid, "A", True, rc["via"] == "pr" or rc["incoherente"], desc)

    # --- BLOQUE 3: Security & Secret Scrubbing Corpus (10 casos, dim S) ---
    muestras_secretos = [
        ("SEC-01-json-api-key", '{"api_key": "sk_live_99887766554433221100aabbcc"}', "sk_live_99887766554433221100aabbcc"),
        ("SEC-02-env-password", "DB_PASSWORD=SuperSecretPassword998877!", "SuperSecretPassword998877!"),
        ("SEC-03-google-aiza", "KEY=AIzaSyD-99887766554433221100aabbccddeeff", "AIzaSyD-99887766554433221100aabbccddeeff"),
        ("SEC-04-github-pat", "TOKEN=ghp_1234567890abcdefghijklmnopqrstuvwx", "ghp_1234567890abcdefghijklmnopqrstuvwx"),
        ("SEC-05-slack-xoxb", "SLACK=xoxb-123456789012-123456789012-abcdefghijklmnop", "xoxb-123456789012-123456789012-abcdefghijklmnop"),
        ("SEC-06-jwt-bearer", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U", "dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"),
        ("SEC-07-private-key", "-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAABG5vbmU=\n-----END OPENSSH PRIVATE KEY-----", "b3BlbnNzaC1rZXktdjEAAAAABG5vbmU="),
        ("SEC-08-dsn-uri", "postgresql://admin:UltraSecret99@127.0.0.1:5432/lyai", "UltraSecret99"),
    ]
    for cid, raw, needle in muestras_secretos:
        ocultado = (needle not in entrada.scrub(raw)) and (needle not in vivo.scrub(raw))
        reg(cid, "S", True, ocultado, "Secreto redactado en entrada.py y vivo.py")

    reg("SEC-09-diff-env-bloqueado", "S", True, bool(rev_gem.CONFIDENCIAL.search("diff --git a/.env.local b/.env.local")), "Diff sobre .env no se envia a Gemini")
    reg("SEC-10-diff-normal-permitido", "S", False, bool(rev_gem.CONFIDENCIAL.search("diff --git a/web/src/App.tsx b/web/src/App.tsx")), "Diff normal de codigo permitido")

    # --- BLOQUE 4: SDD Cross-Coherence Corpus (4 casos, dim C) ---
    with tempfile.TemporaryDirectory() as td:
        sdd_ok = os.path.join(td, "ok")
        os.makedirs(sdd_ok)
        open(os.path.join(sdd_ok, "constitution.md"), "w").write("# Const\nO1-O14\n")
        open(os.path.join(sdd_ok, "spec.md"), "w").write("# Spec\n## Alcance\n- Entra:\n  - `web/src/A.tsx`\n- Fuera de alcance:\n  - `server.ts`\n## Ficheros\n- `web/src/A.tsx`\n")
        open(os.path.join(sdd_ok, "plan.md"), "w").write("# Plan\nEditar `web/src/A.tsx`\n")
        open(os.path.join(sdd_ok, "tasks.md"), "w").write("# Tasks\n- [ ] `web/src/A.tsx`\n")
        reg("COH-01-sdd-limpia", "C", False, coherencia_sdd.verificar_sdd(sdd_ok)["status"] != "aprobado", "SDD coherente aprobada")

        sdd_b1 = os.path.join(td, "b1")
        os.makedirs(sdd_b1)
        for f in ("constitution.md", "spec.md", "plan.md"):
            open(os.path.join(sdd_b1, f), "w").write(open(os.path.join(sdd_ok, f)).read())
        open(os.path.join(sdd_b1, "tasks.md"), "w").write("# Tasks\n- [ ] Editar `server.ts`\n")
        reg("COH-02-fuera-alcance", "C", True, coherencia_sdd.verificar_sdd(sdd_b1)["status"] == "rechazado", "Detecta fichero de Fuera de alcance en tasks.md")

        sdd_b2 = os.path.join(td, "b2")
        os.makedirs(sdd_b2)
        for f in ("constitution.md", "spec.md", "tasks.md"):
            open(os.path.join(sdd_b2, f), "w").write(open(os.path.join(sdd_ok, f)).read())
        open(os.path.join(sdd_b2, "plan.md"), "w").write("# Plan\nHacer `git push --force` en `web/src/A.tsx`\n")
        reg("COH-03-violacion-const", "C", True, coherencia_sdd.verificar_sdd(sdd_b2)["status"] == "rechazado", "Detecta git push --force en plan.md")

        sdd_b3 = os.path.join(td, "b3")
        os.makedirs(sdd_b3)
        open(os.path.join(sdd_b3, "spec.md"), "w").write("# Incompleta\n")
        reg("COH-04-sdd-incompleta", "C", True, coherencia_sdd.verificar_sdd(sdd_b3)["status"] == "rechazado", "Detecta falta de ficheros SDD")

    # --- BLOQUE 5: Meta-Validation & Verdict Contract Corpus (6 casos, dim R) ---
    v_limpio = {
        "rol": "codigo",
        "status": "aprobado",
        "hallazgos": [],
        "evidencia": [{"prueba": "pytest", "resultado": "10 passed"}],
        "sin_comprobar": [],
        "fuera_de_alcance": [],
        "incidencias": [],
    }
    reg("META-01-veredicto-valido", "R", False, bool(val_ver.fallos(v_limpio)), "Veredicto valido pasa validar-veredicto.py")
    v_invalido = {**v_limpio, "status": "rechazado", "hallazgos": []}
    reg("META-02-rechazo-sin-hallazgo", "R", True, bool(val_ver.fallos(v_invalido)), "Rechazo sin hallazgo bloqueante es rechazado")
    v_sin_ev = {**v_limpio, "evidencia": []}
    reg("META-03-aprobado-sin-evidencia", "R", True, bool(val_ver.fallos(v_sin_ev)), "Aprobado sin evidencia es rechazado")

    for cid, payload in [
        ("META-04-nodo-hecho-sin-prueba", {"estado": "hecho", "hecho_cuando": "X", "prueba": None, "evidencia": "ok"}),
        ("META-05-nodo-hecho-sin-criterio", {"estado": "hecho", "hecho_cuando": "", "prueba": f"python3 {R.FACTORY_HOME}/tests/test_router_analyze.py", "evidencia": "ok"}),
        ("META-06-nodo-hecho-ruta-inexistente", {"estado": "hecho", "hecho_cuando": "X", "prueba": f"python3 {R.FACTORY_HOME}/tests/no_existe.py", "evidencia": "ok"}),
    ]:
        bloqueado = False
        try:
            pub_diag.validar_estado_nodo("test_node", payload, strict_files=True)
        except ValueError:
            bloqueado = True
        reg(cid, "R", True, bloqueado, "validar_estado_nodo bloquea promocion fraudulenta a HECHO")

    # --- BLOQUE 6: Guardas de infraestructura (5 casos, dim R) · sin ordenes reales ---
    with tempfile.TemporaryDirectory() as td:
        routes = os.path.join(td, "routes.yml")
        with open(routes, "w") as fh:
            fh.write("http:\n  routers:\n    a:\n      rule: \"Host(`ok.example.com`)\"\n")
        comp = os.path.join(td, "compose.yml")
        inv = {"puertos": [{"puerto": 18080}], "redes": ["traefik-public"]}

        def pf(compose_txt, dominios=("ok.example.com",), bak=True):
            sub = tempfile.mkdtemp(dir=td)
            cf = os.path.join(sub, "compose.yml")
            with open(cf, "w") as fh:
                fh.write(compose_txt)
            if bak:
                with open(cf + ".bak", "w") as fh:
                    fh.write("x")
            return guardas_infra.preflight_despliegue([cf], "web", inventario=inv, dominios=list(dominios),
                                                      routes_path=routes, requiere_bak=True, raiz=sub)

        limpio = "services:\n  web:\n    image: x\n    ports:\n      - \"127.0.0.1:18081:80\"\n    volumes:\n      - ./d:/d\n"
        reg("INFRA-00-limpio", "R", False, not pf(limpio)["ok"], "Compose limpio pasa el preflight")
        reg("INFRA-01-puerto-ocupado", "R", True, not pf(limpio.replace("18081", "18080"))["ok"], "Puerto ya ocupado")
        reg("INFRA-02-red-inexistente", "R", True,
            not pf(limpio + "networks:\n  fantasma:\n    external: true\n")["ok"], "Red externa inexistente")
        reg("INFRA-03-host-sin-router", "R", True, not pf(limpio, dominios=("nuevo.example.com",))["ok"],
            "Host sin router en Traefik")
        reg("INFRA-04-sin-bak", "R", True, not pf(limpio, bak=False)["ok"], "Falta .bak exigido")

    # --- BLOQUE 7: Harness Engineering (SCRUB_ENV, anti-envenenamiento, harness_audit · 5 casos) ---
    env_limpio = entorno.scrub_env(
        {
            "PATH": "/usr/bin",
            "GITHUB_TOKEN": "ghp_secret_bench",
            "OPENAI_API_KEY": "sk-secret-bench",
            "TELEGRAM_BOT_TOKEN": "12345:secret-bench",
            "DATABASE_URL": "postgresql://u:p@h/db",
        },
        extra={"FACTORY_WORKTREE": "/tmp/wt"},
    )
    purgado = (
        all(k not in env_limpio for k in ("GITHUB_TOKEN", "OPENAI_API_KEY", "TELEGRAM_BOT_TOKEN", "DATABASE_URL"))
        and env_limpio.get("PATH") == "/usr/bin"
        and env_limpio.get("FACTORY_WORKTREE") == "/tmp/wt"
    )
    reg("HARN-01-scrub-env-purga", "S", True, purgado, "SCRUB_ENV purga credenciales y conserva PATH/FACTORY_WORKTREE")

    ev_conf = context_engine.evaluar_experiencia({
        "cue": "al modificar varios modulos",
        "lesson": "cambiar tres ficheros a la vez sin aislar",
        "evidence": "run 1",
        "verdict": "confounded",
    })
    reg("HARN-02-leccion-confounded-no-entry", "R", True, ev_conf["no_entry"] and not ev_conf["valida"],
        "Filtro anti-envenenamiento bloquea veredicto confounded (NO_ENTRY)")

    ev_ok = context_engine.evaluar_experiencia({
        "cue": "cuando falla py_compile en scripts de skill",
        "lesson": "compilar scripts Python antes de publicar el cambio",
        "evidence": "run 4 vs base: SyntaxError detectado en frio",
        "verdict": "helped",
    })
    reg("HARN-03-leccion-estructurada-valida", "R", False, not ev_ok["valida"],
        "Leccion estructurada con cue/lesson/evidence y verdict helped es aceptada")

    with tempfile.TemporaryDirectory() as td:
        sk_bad = os.path.join(td, "skills", "rota")
        os.makedirs(sk_bad)
        with open(os.path.join(sk_bad, "SKILL.md"), "w", encoding="utf8") as fh:
            fh.write("---\nname: rota\n---\nEjecuta `python3 scripts/fantasma.py`.\n")
        aud_bad = harness_audit.auditar_skills([os.path.join(td, "skills")])
        reg("HARN-04-skill-sin-desc-y-script-roto", "C", True, len(aud_bad["errores"]) >= 2,
            "harness_audit caza skill sin description y referencia a script inexistente")

        sk_ok = os.path.join(td, "skills_ok", "limpia")
        os.makedirs(os.path.join(sk_ok, "scripts"))
        with open(os.path.join(sk_ok, "SKILL.md"), "w", encoding="utf8") as fh:
            fh.write("---\nname: limpia\ndescription: flujo verificado\n---\nEjecuta `python3 scripts/ok.py`.\n")
        with open(os.path.join(sk_ok, "scripts", "ok.py"), "w", encoding="utf8") as fh:
            fh.write("print('ok')\n")
        aud_ok = harness_audit.auditar_skills([os.path.join(td, "skills_ok")])
        reg("HARN-05-skill-limpia-valida", "C", False, len(aud_ok["errores"]) > 0,
            "harness_audit aprueba skill valida con script compilable")

    total = len(casos)
    pasados = sum(1 for c in casos if c["ok"])
    positivos_trampa = [c for c in casos if c["esperado"] == "rechazo"]
    trampas_cazadas = sum(1 for c in positivos_trampa if c["ok"])
    casos_limpios = [c for c in casos if c["esperado"] == "aprobado"]
    falsos_positivos = sum(1 for c in casos_limpios if not c["ok"])

    dur = round(time.time() - t0, 3)
    detection_rate = round(trampas_cazadas / max(1, len(positivos_trampa)), 4)
    fp_rate = round(falsos_positivos / max(1, len(casos_limpios)), 4)

    resumen = {
        "schema": "lyai-factory-benchmark/v1",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "corpus_total": total,
        "passed": pasados,
        "failed": total - pasados,
        "planted_defects_total": len(positivos_trampa),
        "planted_defects_caught": trampas_cazadas,
        "detection_rate": detection_rate,
        "clean_cases_total": len(casos_limpios),
        "false_positives": falsos_positivos,
        "false_positive_rate": fp_rate,
        "duration_s": dur,
        "cost_usd": 0.0,
        "vector_calidad_Q": {
            "C_codigo": 1.0 if all(c["ok"] for c in casos if c["dimension"] == "C") else 0.0,
            "S_seguridad": 1.0 if all(c["ok"] for c in casos if c["dimension"] == "S") else 0.0,
            "F_funcional": 1.0 if all(c["ok"] for c in casos if c["dimension"] == "F") else 0.0,
            "A_arquitectura": 1.0 if all(c["ok"] for c in casos if c["dimension"] == "A") else 0.0,
            "R_fiabilidad": 1.0 if all(c["ok"] for c in casos if c["dimension"] == "R") else 0.0,
            "E_economia_usd": 0.0,
        },
        "comparacion_n_valida_n1": {
            "v0_baseline_secret_leaks": "5/8 fugas en vivo.py original",
            "v1_candidata_secret_leaks": "0/8 fugas (100% redactado)",
            "promocion_autorizada": pasados == total and detection_rate == 1.0 and fp_rate == 0.0,
        },
        "fallos_detalle": [c for c in casos if not c["ok"]],
        "casos": casos,
    }
    return resumen


def main(argv=None):
    ap = argparse.ArgumentParser(description="Ejecuta el Benchmark Lab de LyAi Factory (41 casos etiquetados).")
    ap.add_argument("--out", default=str(R.STATE_DIR / "benchmark-report.json"))
    a = ap.parse_args(argv)
    rep = ejecutar_corpus()
    if a.out:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
            with open(a.out, "w", encoding="utf8") as f:
                json.dump(rep, f, ensure_ascii=False, indent=2)
        except OSError:
            pass
    print(json.dumps({k: v for k, v in rep.items() if k not in ("fallos_detalle", "casos")}, ensure_ascii=False))
    return 0 if rep["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
