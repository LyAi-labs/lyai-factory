#!/usr/bin/env python3
"""Prueba t-16445f0186 / t-34aa5e0a3d (sin red, sin modelos, sin docker/gh/journalctl reales):
1. entrada.py captura conversacion.jsonl, contenedores Docker descubiertos dinamicamente, journal systemd,
   logs del estado, Traefik y notificaciones de GitHub; todo pasa por SCRUB (JWT, sk-, ghp_),
   se deduplica por huella normalizada y respeta el tope de items por ciclo.
2. mejora_continua.py agrega aprendizaje/conversacion/runs/incidencias, emite indicadores de tendencia y
   propone tareas/reglas/tests ante 3+ repeticiones, sin tocar codigo ni repositorios.
Imprime OK por stdout si todo pasa."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "nucleo"))
import analizar as A  # noqa: E402
import entrada as E  # noqa: E402

fallos = []

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJhX2RlX3BydWViYQ"
SK = "sk-ABCDEFGHIJKLMNOPQRSTUV123456"
GHP = "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123"
SECRETOS = (JWT, SK, GHP)


def ok(cond, msg):
    if not cond:
        fallos.append(msg)


def sin_secretos(items, donde):
    txt = json.dumps(items, ensure_ascii=False)
    for s in SECRETOS:
        ok(s not in txt, f"{donde}: secreto en claro tras SCRUB ({s[:6]}...)")


class Res:
    def __init__(self, rc=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = rc, out, err


def runner_falso(tabla):
    """Devuelve un runner que responde segun el primer token reconocible del comando (sin ejecutar nada)."""
    llamadas = []

    def run(cmd, timeout=60):
        llamadas.append(list(cmd))
        clave = " ".join(cmd)
        for patron, res in tabla:
            if patron in clave:
                return res(cmd) if callable(res) else res
        return Res(1, "", "no esperado: " + clave)
    run.llamadas = llamadas
    return run


with tempfile.TemporaryDirectory() as tmp:
    st = os.path.join(tmp, "state")
    os.makedirs(os.path.join(st, "runs"), exist_ok=True)

    # 1a · conversacion.jsonl: clasificacion sin modelo + SCRUB + dedup
    conv = [
        {"ts": "2026-11-10T10:00:00Z", "autor": "Ignacio", "sesion": "s1", "proyecto": "lyai-factory",
         "texto": f"Arregla el boton de aprobar en el tablero, usa el token {GHP}"},
        {"ts": "2026-11-10T10:01:00Z", "autor": "Ignacio", "sesion": "s1", "proyecto": "lyai-factory",
         "texto": "Arregla el boton de aprobar en el tablero, usa el token " + GHP},
        {"ts": "2026-11-10T10:02:00Z", "autor": "Ignacio", "sesion": "s1", "proyecto": "lyai-factory",
         "texto": f"No, eso esta mal: te dije que no uses git stash nunca. Clave {SK}"},
        {"ts": "2026-11-10T10:03:00Z", "autor": "Ignacio", "sesion": "s2", "proyecto": "lyai-factory",
         "texto": "A partir de ahora, regla: siempre git commit --only en esta casa"},
        {"ts": "2026-11-10T10:04:00Z", "autor": "Ignacio", "sesion": "s2", "proyecto": "lyai-factory",
         "texto": f"¿Cuantas tareas hay abiertas? jwt {JWT}"},
        {"ts": "2026-11-10T10:05:00Z", "autor": "claude-code", "sesion": "s2", "proyecto": "lyai-factory",
         "texto": "Respuesta del agente: no es entrada de Ignacio"},
        {"ts": "2026-11-10T10:06:00Z", "autor": "Ignacio", "sesion": "s2", "proyecto": "otro-proyecto",
         "texto": "Arregla el login de otro proyecto"},
    ]
    with open(os.path.join(st, "conversacion.jsonl"), "w", encoding="utf8") as f:
        f.write("linea rota no json\n")
        for c in conv:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    it_conv = E.src_conversacion(st, slug="lyai-factory")
    sin_secretos(it_conv, "conversacion")
    tipos = sorted(x.get("senal") for x in it_conv)
    ok(tipos == ["aprendizaje", "consulta", "peticion_codigo", "regla"], f"clasificacion conversacion: {tipos}")
    pet = [x for x in it_conv if x.get("senal") == "peticion_codigo"]
    ok(len(pet) == 1 and pet[0]["count"] == 2, f"dedup peticion repetida: {pet}")
    ok(all(x["source"] == "conversacion_jsonl" for x in it_conv), "source de conversacion_jsonl")
    ok(E.clasificar_conversacion("Implementa un endpoint nuevo") == "peticion_codigo", "clasif peticion")
    ok(E.clasificar_conversacion("¿Que hora es en el server?") == "consulta", "clasif consulta")
    ok(E.src_conversacion(os.path.join(tmp, "no-existe"), slug="x") == [], "conversacion ausente => []")

    # analizar: senal aprendizaje/regla -> destinos validos del esquema actual
    for x in it_conv:
        r = A.analizar(x, {}, state_dir=st)
        ok(r["destino"] in A.DESTINOS and r["estado"] in A.ESTADOS, f"analizar conv: {r}")
        if x["senal"] == "regla":
            ok(r["destino"] == "decision", f"regla -> decision: {r}")
        if x["senal"] == "aprendizaje":
            ok(r["destino"] == "investigar" and "aprendizaje" in r["motivo"], f"aprendizaje -> investigar: {r}")
        if x["senal"] == "peticion_codigo":
            ok(r["destino"] == "spec", f"peticion -> spec: {r}")

    # 1b · Docker: descubrimiento dinamico (sin loki_containers) mapeado por compose/nombre a proyecto
    ps_out = ("lyai-factory-web\tlyai-factory\n"
              "factory_worker_1\t\n"
              "lyai_loki\tmonitoring\n"
              "dnb-api\tlyai-dnbculture\n")
    logs_web = "\n".join([
        f"2026-11-13T03:00:01Z ERROR fallo al validar token {JWT} en peticion 123",
        f"2026-11-13T03:00:02Z ERROR fallo al validar token {JWT} en peticion 456",
        "2026-11-13T03:00:03Z Traceback (most recent call last): boom",
        "2026-11-13T03:00:04Z WARN cache lenta",
        "2026-11-13T03:00:05Z WARNING cache lenta 2",
        "2026-11-13T03:00:06Z INFO todo bien",
    ])
    tabla = [
        ("docker ps", Res(0, ps_out)),
        ("docker logs --since 15m lyai-factory-web", Res(0, "", logs_web)),
        ("docker logs --since 15m factory_worker_1", Res(0, f"ERROR clave {SK} filtrada\n")),
        ("docker logs", Res(0, "ERROR de otro proyecto\n")),
    ]
    rn = runner_falso(tabla)
    it_dock = E.src_docker_logs_todos("lyai-factory", runner=rn, slugs=["lyai-factory", "lyai-dnbculture"])
    sin_secretos(it_dock, "docker")
    nombres = {x.get("contenedor") for x in it_dock}
    ok(nombres == {"lyai-factory-web", "factory_worker_1"}, f"docker mapeo por proyecto: {nombres}")
    ok(not any("dnb-api" in " ".join(c) or "lyai_loki" in " ".join(c) for c in rn.llamadas if "logs" in c),
       f"no lee logs de contenedores ajenos: {rn.llamadas}")
    errs_web = [x for x in it_dock if x["contenedor"] == "lyai-factory-web" and x["severity"] == "medium"]
    ok(len(errs_web) == 2, f"docker dedup normalizada (2 errores distintos): {errs_web}")
    ok(any(x["count"] == 2 for x in errs_web), f"docker cuenta repetidos: {errs_web}")
    warns = [x for x in it_dock if x["severity"] == "low"]
    ok(len(warns) == 1 and warns[0]["count"] == 2, f"warnings agrupados en contador: {warns}")
    ok(all(not any(op in c for op in ("restart", "stop", "rm", "kill", "exec", "down")) for c in rn.llamadas),
       f"docker solo lectura: {rn.llamadas}")
    ok(E.proyecto_de_contenedor("lyai-dnbculture-api", "", ["lyai-factory", "lyai-dnbculture"]) == "lyai-dnbculture", "mapeo nombre")
    ok(E.proyecto_de_contenedor("x", "lyai-factory", ["lyai-factory"]) == "lyai-factory", "mapeo compose")
    rn_ko = runner_falso([("docker ps", Res(1, "", "Cannot connect"))])
    try:
        E.src_docker_logs_todos("lyai-factory", runner=rn_ko, slugs=["lyai-factory"])
        ok(False, "docker caido debe fallar en voz alta")
    except RuntimeError:
        pass

    # tope de items por ciclo
    muchos = "\n".join(f"ERROR fallo distinto tipo{chr(65 + i % 26)}{chr(65 + i // 26 % 26)}" for i in range(400))
    rn_tope = runner_falso([("docker ps", Res(0, "lyai-factory-web\tlyai-factory\n")), ("docker logs", Res(0, muchos))])
    it_tope = E.src_docker_logs_todos("lyai-factory", runner=rn_tope, slugs=["lyai-factory"], tope=25)
    ok(len(it_tope) <= 25, f"tope por ciclo: {len(it_tope)}")
    ok(len(E.deduplicar([{"fingerprint": str(i), "count": 1, "severity": "info", "title": str(i)} for i in range(500)])) <= E.MAX_ITEMS_CICLO,
       "tope global MAX_ITEMS_CICLO")

    # 1c · systemd/journal + logs de state + Traefik
    logs_state = os.path.join(tmp, "statelogs")
    os.makedirs(logs_state)
    with open(os.path.join(logs_state, "cron-backup.log"), "w", encoding="utf8") as f:
        f.write(f"ok\nERROR backup fallo password=hunter2secreto token {GHP}\nERROR backup fallo password=otra\n")
    viejo = os.path.join(logs_state, "viejo.log")
    with open(viejo, "w", encoding="utf8") as f:
        f.write("ERROR antiguo\n")
    os.utime(viejo, (time.time() - 86400 * 3, time.time() - 86400 * 3))
    traefik = os.path.join(tmp, "access.log")
    with open(traefik, "w", encoding="utf8") as f:
        f.write(json.dumps({"RouterName": "lyai-factory@file", "DownstreamStatus": 502, "RequestPath": "/api?k=" + SK}) + "\n")
        f.write(json.dumps({"RouterName": "lyai-factory@file", "DownstreamStatus": 502, "RequestPath": "/api"}) + "\n")
        f.write(json.dumps({"RouterName": "lyai-factory@file", "DownstreamStatus": 200, "RequestPath": "/"}) + "\n")
        f.write(json.dumps({"RouterName": "dnb@file", "DownstreamStatus": 500, "RequestPath": "/"}) + "\n")
        f.write('1.2.3.4 - - [13/Nov/2026:03:00:00 +0000] "GET /x HTTP/1.1" 503 12 "-" "-" 1 "lyai-factory@file" "-" 3ms\n')
    rn_j = runner_falso([("journalctl", Res(0, f"Failed to start lyai-x: bearer {JWT}\nFailed to start lyai-x: bearer {JWT}\n"))])
    it_sys = E.src_systemd_crons("lyai-factory", runner=rn_j, unidades=["lyai-*"], logs_dir=logs_state,
                                 traefik_log=traefik, slugs=["lyai-factory", "dnb"])
    sin_secretos(it_sys, "systemd/state/traefik")
    ok("hunter2secreto" not in json.dumps(it_sys), "password en claro en logs de state")
    fuentes = sorted({x["source"] for x in it_sys})
    ok(fuentes == ["state_logs", "systemd", "traefik"], f"fuentes systemd_crons: {fuentes}")
    ok(not any("antiguo" in x["title"] for x in it_sys), "logs viejos de state se ignoran")
    j = [x for x in it_sys if x["source"] == "systemd"]
    ok(len(j) == 1 and j[0]["count"] == 2, f"journal dedup: {j}")
    sl = [x for x in it_sys if x["source"] == "state_logs"]
    ok(len(sl) == 1 and sl[0]["count"] == 2, f"state_logs dedup normalizada: {sl}")
    tr = [x for x in it_sys if x["source"] == "traefik"]
    ok(len(tr) == 1 and tr[0]["count"] == 3, f"traefik 5xx del proyecto agrupados: {tr}")
    ok(all(c[0] == "journalctl" and "--no-pager" in c for c in rn_j.llamadas), f"journal solo lectura: {rn_j.llamadas}")
    ok(any("-u" in c and "lyai-*" in c for c in rn_j.llamadas), "journal solo unidades autorizadas")

    # 1d · notificaciones GitHub mapeadas por repo al slug
    notifs = [
        {"id": "1", "reason": "security_alert", "repository": {"full_name": "LyAi-labs/lyai-factory"},
         "subject": {"type": "Issue", "title": f"Fuga de {GHP} en logs"}},
        {"id": "2", "reason": "mention", "repository": {"full_name": "LyAi-labs/lyai-factory"},
         "subject": {"type": "Issue", "title": f"Fuga de {GHP} en logs"}},
        {"id": "3", "reason": "ci_activity", "repository": {"full_name": "LyAi-labs/lyai-factory"},
         "subject": {"type": "CheckSuite", "title": "CI fallo en main"}},
        {"id": "4", "reason": "mention", "repository": {"full_name": "LyAi-labs/otro"},
         "subject": {"type": "Issue", "title": "No es nuestro"}},
    ]
    rn_gh = runner_falso([("gh api", Res(0, json.dumps(notifs)))])
    mapa = {"lyai-labs/lyai-factory": "lyai-factory", "lyai-labs/otro": "otro"}
    it_gh = E.src_github_notifications("lyai-factory", runner=rn_gh, repo_map=mapa)
    sin_secretos(it_gh, "github")
    ok(len(it_gh) == 2, f"github dedup + filtro por slug: {it_gh}")
    ok(any(x["count"] == 2 for x in it_gh), "github cuenta repetidas")
    ok(all(x["proyecto"] == "lyai-factory" for x in it_gh), "github proyecto mapeado")
    ok(all(c[:3] == ["gh", "api", "notifications"] for c in rn_gh.llamadas), f"gh solo GET notifications: {rn_gh.llamadas}")
    for x in it_gh:
        r = A.analizar(x, {}, state_dir=st)
        ok(r["destino"] in A.DESTINOS, f"analizar github: {r}")
    rn_scope = runner_falso([("gh api", Res(1, "", "HTTP 403: Missing required scopes [notifications]"))])
    try:
        E.src_github_notifications("lyai-factory", runner=rn_scope, repo_map=mapa)
        ok(False, "sin alcance debe omitirse")
    except E.FuenteOmitida as e:
        ok("notifications" in str(e) or "alcance" in str(e), f"motivo omision: {e}")

    # 1e · main con fuentes nuevas: omitida no falla, items sin secretos en inbox.json
    ficha_dir = os.path.join(tmp, "proj", ".factory")
    os.makedirs(ficha_dir)
    json.dump({"slug": "lyai-factory", "state_dir": st, "specs_dir": os.path.join(tmp, "specs"), "repo": "",
               "fuentes_entrada": {"alertmanager": False, "dependabot": False, "github_issues": False,
                                   "queue_md": "", "aurelius_triaje": False, "loki_containers": None,
                                   "docker_logs_todos": True, "systemd_crons": True, "github_notifications": True,
                                   "systemd_units": ["lyai-*"], "state_logs_dir": logs_state, "traefik_log": traefik}},
              open(os.path.join(ficha_dir, "proyecto.json"), "w"))
    os.makedirs(os.path.join(tmp, "specs"))
    tabla_main = [("docker ps", Res(0, ps_out)), ("docker logs", Res(0, logs_web)),
                  ("journalctl", Res(0, "")), ("gh api", Res(1, "", "HTTP 403: Missing required scopes [notifications]"))]
    E.run_original = E.run
    E.run = runner_falso(tabla_main)
    E.TEXTFILE_DIR = os.path.join(tmp, "metrics")
    try:
        import io
        import contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            rc = E.main(["--proyecto", os.path.join(tmp, "proj")])
    finally:
        E.run = E.run_original
    inbox = json.load(open(os.path.join(st, "inbox.json"), encoding="utf8"))
    srcs = inbox["body"]["sources"]
    ok(rc == 0, f"main rc con fuente omitida: {rc} {srcs}")
    ok(srcs.get("github_notifications", {}).get("omitida"), f"github omitida anotada: {srcs}")
    for k in ("conversacion", "docker_logs_todos", "systemd_crons"):
        ok(srcs.get(k, {}).get("ok"), f"fuente {k} en main: {srcs.get(k)}")
    sin_secretos(inbox, "inbox.json")
    ok(all(x.get("destino") in A.DESTINOS and x.get("estado") in A.ESTADOS for x in inbox["body"]["items"]), "inbox con destino/estado")

    # 2 · mejora_continua: patrones 3+, indicadores, propuestas, cero auto-aplicacion
    import mejora_continua as M  # noqa: E402
    ahora = 1794540000.0
    hace = lambda d: ahora - d * 86400  # noqa: E731
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))  # noqa: E731
    with open(os.path.join(st, "aprendizaje.jsonl"), "w", encoding="utf8") as f:
        for i in range(3):
            f.write(json.dumps({"ts": iso(hace(1 + i)), "project_id": "lyai-factory", "task_id": f"r{i}",
                                "origen": "verificador", "ficheros": ["hooks/pre-commit"],
                                "lecciones": [f"la rama modifica lo que la juzga: hooks/pre-commit (run {i}) {SK}"]}) + "\n")
        f.write(json.dumps({"ts": iso(hace(2)), "origen": "revisor", "lecciones": ["falta un test unico"]}) + "\n")
    with open(os.path.join(st, "conversacion.jsonl"), "a", encoding="utf8") as f:
        for i in range(3):
            f.write(json.dumps({"ts": iso(hace(1)), "autor": "Ignacio", "sesion": f"s{i}", "proyecto": "lyai-factory",
                                "texto": f"No, otra vez mal: no uses git stash nunca {i}"}) + "\n")
    for n, (dias, coste, rondas, final, dur) in enumerate([(1, 1.5, 2, "ESPERANDO_A_IGNACIO", 3600), (2, 0.5, 1, "ESCALADO", 600),
                                                           (9, 0.2, 1, "ESPERANDO_A_IGNACIO", 7200)]):
        d = os.path.join(st, "runs", f"run{n}")
        os.makedirs(d)
        t0 = hace(dias)
        ev = [{"t": t0, "paso": "inicio", "tarea": f"run{n}"}]
        for r in range(1, rondas + 1):
            ev.append({"t": t0 + r, "paso": "builder", "ronda": r, "status": "hecho", "coste_usd": coste / rondas})
            ev.append({"t": t0 + r + 0.5, "paso": "revisor", "ronda": r, "status": "rechazado" if r < rondas else "aprobado"})
        ev.append({"t": t0 + dur, "paso": "fin", "estado": final, "incidencias": ["servicio lyai-factory-web caido"]})
        open(os.path.join(d, "rastro.jsonl"), "w").write("".join(json.dumps(x) + "\n" for x in ev))

    antes = {}
    for raiz, _, fs in os.walk(RAIZ):
        if "/.git" in raiz:
            continue
        for fn in fs:
            p = os.path.join(raiz, fn)
            try:
                antes[p] = hashlib.sha1(open(p, "rb").read()).hexdigest()
            except OSError:
                pass
    bench_llamado = []

    def bench_falso(cmd, timeout=600):
        bench_llamado.append(cmd)
        return Res(0, "benchmark OK")
    informe = M.analizar_semana(st, slug="lyai-factory", ahora=ahora, runner=bench_falso)
    despues = {}
    for p in antes:
        try:
            despues[p] = hashlib.sha1(open(p, "rb").read()).hexdigest()
        except OSError:
            despues[p] = None
    ok(antes == despues, "mejora_continua no edita ficheros del repo")
    sin_secretos(informe, "informe mejora_continua")
    ind = informe["indicadores"]
    for k in ("retrabajos_por_tarea", "coste_usd", "horas_hasta_ok", "tasa_rechazo", "correcciones_por_sesion"):
        ok(k in ind and "actual" in ind[k] and "anterior" in ind[k] and ind[k].get("tendencia") in ("sube", "baja", "igual"),
           f"indicador {k}: {ind.get(k)}")
    ok(abs(ind["coste_usd"]["actual"] - 2.0) < 1e-6 and abs(ind["coste_usd"]["anterior"] - 0.2) < 1e-6, f"coste: {ind['coste_usd']}")
    ok(abs(ind["retrabajos_por_tarea"]["actual"] - 0.5) < 1e-6, f"retrabajos: {ind['retrabajos_por_tarea']}")
    ok(abs(ind["horas_hasta_ok"]["actual"] - 1.0) < 1e-6, f"horas hasta ok: {ind['horas_hasta_ok']}")
    ok(abs(ind["tasa_rechazo"]["actual"] - 1 / 3) < 1e-6, f"tasa rechazo: {ind['tasa_rechazo']}")
    props = informe["propuestas"]
    tipos_p = sorted({p["tipo"] for p in props})
    ok("test" in tipos_p and "regla" in tipos_p and "tarea" in tipos_p, f"propuestas por tipo: {props}")
    ok(all(p["repeticiones"] >= 3 and p["auto_aplicar"] is False for p in props), f"3+ y sin auto-aplicar: {props}")
    ok(not any("falta un test unico" in p["titulo"] for p in props), "1 repeticion no es patron")
    ok(informe.get("benchmark", {}).get("ok") is True and bench_llamado and "benchmark.py" in " ".join(bench_llamado[0]),
       f"benchmark verificado para lyai-factory: {informe.get('benchmark')}")
    ok(M.generar_propuestas([]) == [], "sin patrones no hay propuestas")
    md = M.resumen_markdown(informe)
    ok("Mejora continua" in md and "tendencia" in md.lower() and all(s not in md for s in SECRETOS), "markdown")
    informe_otro = M.analizar_semana(st, slug="otro", ahora=ahora, runner=bench_falso)
    ok("benchmark" not in informe_otro or informe_otro["benchmark"] is None, "benchmark solo si afecta a lyai-factory")
    out = M.guardar(informe, st)
    ok(all(p.startswith(st) for p in out) and all(os.path.isfile(p) for p in out), f"guardar solo en state: {out}")

if fallos:
    print(f"FALLOS ({len(fallos)}):")
    for x in fallos:
        print(" -", x)
    sys.exit(1)
print("OK")
