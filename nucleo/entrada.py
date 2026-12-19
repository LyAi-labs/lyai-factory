#!/usr/bin/env python3
"""Fabrica · nodo ENTRADA. Solo lectura, sin modelos, sin coste.

Recoge errores (Alertmanager + Loki), vulnerabilidades (Dependabot), issues y tareas
(queue.md), las agrupa por huella, aplica un umbral y limpia datos sensibles ANTES de que
nada llegue a un modelo. Escribe <STATE>/inbox.json SOLO si algo cambio, y
siempre <STATE>/last-run.json (latido: que el silencio no pase por calma).
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proyecto  # noqa: E402

QUEUE = str(R.STATE_DIR / "queue.md")
AURELIUS_TRIAJE = os.environ.get("FACTORY_AUDITOR_DIGEST", str(R.STATE_DIR / "auditor-digest.md"))
ALERTMANAGER = "http://127.0.0.1:9094/api/v2/alerts"
TEXTFILE_DIR = os.environ.get("FACTORY_METRICS_DIR", str(R.STATE_DIR / "metrics-textfile"))
LOKI_CONTAINER = "lyai_loki"
LOKI_WINDOW = "15m"
LOKI_MIN = 5  # umbral: menos errores que esto en la ventana no es entrada
SEV_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}

SCRUB = [
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"), "<clave_privada>"),
    (re.compile(r"AIza[0-9A-Za-z_\-]{20,}"), "<clave>"),
    (re.compile(r"\bAQ\.[0-9A-Za-z_\-]{20,}"), "<clave>"),
    (re.compile(r"\bsk-[0-9A-Za-z_\-]{16,}"), "<clave>"),
    (re.compile(r"\bghp_[0-9A-Za-z]{20,}"), "<clave>"),
    (re.compile(r"\bgithub_pat_[0-9A-Za-z_]{20,}"), "<clave>"),
    (re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{16,}"), "<clave>"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"), "<jwt>"),
    (re.compile(r"(?i)bearer\s+[0-9A-Za-z._\-]{16,}"), "Bearer <token>"),
    (re.compile(r"(?i)(postgres(?:ql)?|mysql|redis|mongodb(?:\+srv)?|amqps?|https?)://[^/\s:@\"']+:[^/\s@\"']+@[^\s\"'<>]+"), r"\1://<oculto>"),
    (re.compile(r'(?i)"([a-z0-9_]*(?:password|passwd|secret|token|api[_-]?key|dsn|private[_-]?key))"\s*:\s*"[^"]*"'), r'"\1": "<oculto>"'),
    (re.compile(r"(?i)\b([a-z0-9_]*(?:password|passwd|secret|token|api[_-]?key|dsn|private[_-]?key))\b\s*[=:]\s*['\"]?[^\s\"',;}\]]+"), r"\1=<oculto>"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "<correo>"),
    (re.compile(r"(?<!\w)\+?\d[\d \-]{8,}\d(?!\w)"), "<numero>"),
    (re.compile(r"\b[0-9a-fA-F]{32,}\b"), "<hex>"),
]


def scrub(text):
    text = str(text)
    for rx, rep in SCRUB:
        text = rx.sub(rep, text)
    return text


def fp(*parts):
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:12]


def run(cmd, timeout=60):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


MAX_ITEMS_CICLO = 200


class FuenteOmitida(Exception):
    pass


def deduplicar(items, tope=MAX_ITEMS_CICLO):
    grupos = {}
    for it in items:
        k = it.get("fingerprint") or fp(it.get("title", ""), it.get("source", ""))
        if k in grupos:
            grupos[k]["count"] = grupos[k].get("count", 1) + it.get("count", 1)
            if SEV_ORDER.get(it.get("severity", "info"), 9) < SEV_ORDER.get(grupos[k].get("severity", "info"), 9):
                grupos[k]["severity"] = it.get("severity")
        else:
            grupos[k] = dict(it)
    res = list(grupos.values())
    if tope is not None and len(res) > tope:
        res.sort(key=lambda x: (SEV_ORDER.get(x.get("severity", "info"), 9), -x.get("count", 1)))
        res = res[:tope]
    return res


def clasificar_conversacion(texto):
    t = (texto or "").strip()
    if re.search(r"\b(regla|a partir de ahora|norma|politica|mandato|constitucion)\b", t, re.IGNORECASE):
        return "regla"
    if re.search(r"\b(no,\s*eso\s*esta\s*mal|esta\s*mal|te dije|no era asi|fallo|aprende|leccion|recalca|cuidado con|no uses git stash|no hagas|otra vez mal)\b", t, re.IGNORECASE):
        return "aprendizaje"
    if re.search(r"^[¿?]|(\b(cuant[oa]s?|qu[eé]|c[oó]mo|d[oó]nde|cu[aá]l(es)?|por\s*qu[eé])\b.*\?)|(^\s*[¿?])|(\?\s*$)", t, re.IGNORECASE) or "¿" in t or t.endswith("?"):
        return "consulta"
    if re.search(r"\b(arregla|corrige|implementa|a[ñn]ade|crea|cambia|modifica|refactoriza|haz|pon|quita|elimina|actualiza|agrega|desarrolla|endpoint|boton|fix|add|update)\b", t, re.IGNORECASE):
        return "peticion_codigo"
    return "peticion_codigo"


def src_conversacion(state_dir, slug=None):
    conv_p = os.path.join(state_dir, "conversacion.jsonl")
    if not os.path.isfile(conv_p):
        return []
    items = []
    try:
        with open(conv_p, encoding="utf8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    c = json.loads(line)
                except Exception:
                    continue
                if not isinstance(c, dict):
                    continue
                if c.get("autor") != "Ignacio":
                    continue
                if slug and slug != "default" and c.get("proyecto") and c.get("proyecto") != slug:
                    continue
                texto_raw = c.get("texto") or ""
                texto_scrub = scrub(texto_raw)
                senal = clasificar_conversacion(texto_scrub)
                norm = re.sub(r"\s+", " ", texto_scrub).strip()
                sev = "high" if senal == "regla" else ("medium" if senal == "aprendizaje" else "info")
                items.append({
                    "kind": "conversacion",
                    "source": "conversacion_jsonl",
                    "senal": senal,
                    "severity": sev,
                    "title": texto_scrub[:160],
                    "detail": texto_scrub[:400],
                    "count": 1,
                    "fingerprint": fp("conv", slug or "", senal, norm),
                    "proyecto": c.get("proyecto", slug or ""),
                    "ts": c.get("ts", ""),
                })
    except OSError:
        return []
    return deduplicar(items)


def proyecto_de_contenedor(nombre, compose_proj, slugs=None):
    slugs = list(slugs or [])
    if compose_proj:
        cp = compose_proj.strip().lower()
        for s in sorted(slugs, key=len, reverse=True):
            if cp == s or cp == s.replace("-", "_"):
                return s
            if s.startswith("lyai-") and cp == s[5:]:
                return s
    nb = (nombre or "").strip().lower()
    for s in sorted(slugs, key=len, reverse=True):
        aliases = [s, s.replace("-", "_")]
        if s.startswith("lyai-"):
            short = s[5:]
            aliases.extend([short, short.replace("-", "_")])
            if "dnb" in short:
                aliases.append("dnb")
        for a in aliases:
            if a and (a in nb or a == nb):
                return s
    return compose_proj or None


def src_docker_logs_todos(slug, runner=run, slugs=None, tope=MAX_ITEMS_CICLO):
    r_ps = runner(["docker", "ps", "--format", "{{.Names}}\t{{.Label \"com.docker.compose.project\"}}"])
    if r_ps.returncode != 0:
        raise RuntimeError("docker ps: " + scrub((r_ps.stderr or r_ps.stdout or "").strip()[:120]))

    conts = []
    slugs_list = list(slugs or ([slug] if slug else []))
    for line in (r_ps.stdout or "").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("\t")
        name = parts[0].strip()
        compose = parts[1].strip() if len(parts) > 1 else ""
        if proyecto_de_contenedor(name, compose, slugs_list) == slug:
            conts.append(name)

    items = []
    for c in conts:
        r_log = runner(["docker", "logs", "--since", "15m", c])
        raw_log = ((r_log.stdout or "") + "\n" + (r_log.stderr or "")).strip()
        if not raw_log:
            continue

        warn_count = 0
        first_warn = ""
        c_errors = []
        for line in raw_log.splitlines():
            line = line.strip()
            if not line:
                continue
            is_warn = bool(re.search(r"\b(warn|warning)\b", line, re.IGNORECASE) and not re.search(r"\b(error|fatal|exception|traceback)\b", line, re.IGNORECASE))
            is_err = bool(re.search(r"\b(error|fatal|exception|traceback)\b", line, re.IGNORECASE))
            if is_warn:
                warn_count += 1
                if not first_warn:
                    first_warn = scrub(line)
            elif is_err:
                line_scrub = scrub(line)
                norm = re.sub(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[^\s]*\s*", "", line_scrub)
                norm = re.sub(r"\b\d+\b", "<n>", norm).strip()
                c_errors.append({
                    "kind": "error",
                    "source": "docker",
                    "severity": "medium",
                    "contenedor": c,
                    "title": line_scrub[:160],
                    "detail": line_scrub[:400],
                    "count": 1,
                    "fingerprint": fp("dock_err", c, norm),
                    "proyecto": slug,
                })

        items.extend(deduplicar(c_errors, tope=None))
        if warn_count > 0:
            items.append({
                "kind": "warning",
                "source": "docker",
                "severity": "low",
                "contenedor": c,
                "title": scrub(f"{c}: {warn_count} warnings en logs"),
                "detail": first_warn[:400],
                "count": warn_count,
                "fingerprint": fp("dock_warn", c),
                "proyecto": slug,
            })

    return deduplicar(items, tope=tope)


def src_systemd_crons(slug, runner=run, unidades=None, logs_dir=None, traefik_log=None, slugs=None):
    items = []
    slugs_list = list(slugs or ([slug] if slug else []))

    for u in (unidades or ["lyai-*"]):
        r_j = runner(["journalctl", "--no-pager", "-u", u, "--since", "15m"])
        if r_j.returncode == 0:
            raw = (r_j.stdout or "").strip()
            for line in raw.splitlines():
                line = line.strip()
                if not line:
                    continue
                if re.search(r"\b(failed|error|fail)\b", line, re.IGNORECASE):
                    line_scrub = scrub(line)
                    norm = re.sub(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[^\s]*\s*", "", line_scrub)
                    norm = re.sub(r"(?i)\b(password|passwd|token|api[_-]?key|secret|key|bearer)[=:\s]\S+", "", norm)
                    norm = re.sub(r"\b\d+\b", "<n>", norm).strip()
                    items.append({
                        "kind": "error",
                        "source": "systemd",
                        "severity": "medium",
                        "title": line_scrub[:160],
                        "detail": line_scrub[:400],
                        "count": 1,
                        "fingerprint": fp("sysd", u, norm),
                        "proyecto": slug,
                    })

    if logs_dir and os.path.isdir(logs_dir):
        now = time.time()
        for fn in sorted(os.listdir(logs_dir)):
            if not fn.endswith(".log"):
                continue
            p = os.path.join(logs_dir, fn)
            try:
                st = os.stat(p)
                if now - st.st_mtime > 86400:
                    continue
                with open(p, encoding="utf8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        if re.search(r"\b(error|fallo|fail|exception)\b", line, re.IGNORECASE):
                            line_scrub = scrub(line)
                            norm = re.sub(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[^\s]*\s*", "", line_scrub)
                            norm = re.sub(r"(?i)\b(password|passwd|token|api[_-]?key|secret|key)[=:\s]\S+", "", norm)
                            norm = re.sub(r"\b\d+\b", "<n>", norm).strip()
                            items.append({
                                "kind": "error",
                                "source": "state_logs",
                                "severity": "medium",
                                "title": line_scrub[:160],
                                "detail": line_scrub[:400],
                                "count": 1,
                                "fingerprint": fp("statelog", fn, norm),
                                "proyecto": slug,
                            })
            except OSError:
                continue

    if traefik_log and os.path.isfile(traefik_log):
        traefik_5xx_count = 0
        sample_detail = ""
        try:
            with open(traefik_log, encoding="utf8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    status_code = None
                    router_name = ""
                    if line.startswith("{"):
                        try:
                            j = json.loads(line)
                            status_code = int(j.get("DownstreamStatus", 0))
                            router_name = str(j.get("RouterName", ""))
                        except Exception:
                            pass
                    else:
                        m = re.search(r'"\s+(\d{3})\s+.*?"([^"]*@[^"]*)"', line)
                        if m:
                            status_code = int(m.group(1))
                            router_name = m.group(2)
                    r_clean = router_name.split("@")[0].strip()
                    if status_code and 500 <= status_code <= 599 and proyecto_de_contenedor(r_clean, r_clean, slugs_list) == slug:
                        traefik_5xx_count += 1
                        if not sample_detail:
                            sample_detail = scrub(line)[:160]
            if traefik_5xx_count > 0:
                items.append({
                    "kind": "error",
                    "source": "traefik",
                    "severity": "medium",
                    "title": scrub(f"traefik: {traefik_5xx_count} respuestas 5xx para {slug}"),
                    "detail": sample_detail,
                    "count": traefik_5xx_count,
                    "fingerprint": fp("traefik", slug, "5xx"),
                    "proyecto": slug,
                })
        except OSError:
            pass

    return deduplicar(items)


def src_github_notifications(slug, runner=run, repo_map=None):
    r = runner(["gh", "api", "notifications"])
    if r.returncode != 0:
        err = (r.stderr or r.stdout or "").strip()
        if "missing required scopes" in err.lower() or "403" in err or "scope" in err.lower() or "notifications" in err.lower():
            raise FuenteOmitida(f"GitHub notifications omitida por falta de alcance/permisos: {err}")
        raise RuntimeError("gh api notifications: " + scrub(err[:120]))

    try:
        data = json.loads(r.stdout)
    except Exception as e:
        raise RuntimeError("gh api notifications respuesta invalida: " + str(e))

    repo_map = repo_map or {}
    items = []
    for n in (data if isinstance(data, list) else []):
        repo_fn = ((n.get("repository", {}) or {}).get("full_name") or "").strip().lower()
        proj = repo_map.get(repo_fn)
        if not proj:
            for k, v in repo_map.items():
                if k.lower() == repo_fn:
                    proj = v
                    break
        if not proj and "/" in repo_fn:
            proj = repo_fn.split("/")[-1]
        if proj != slug:
            continue

        subj = n.get("subject", {}) or {}
        raw_title = subj.get("title") or ""
        title_scrub = scrub(raw_title)
        reason = n.get("reason", "notification")
        sev = "high" if reason == "security_alert" else ("medium" if reason == "ci_activity" else "info")
        items.append({
            "kind": "notificacion",
            "source": "github",
            "severity": sev,
            "title": title_scrub[:160],
            "detail": scrub(f"reason: {reason}, type: {subj.get('type', '')}"),
            "count": 1,
            "fingerprint": fp("gh_notif", slug, title_scrub),
            "proyecto": slug,
            "reason": reason,
        })
    return deduplicar(items)


def src_alertmanager():
    with urllib.request.urlopen(ALERTMANAGER, timeout=10) as r:
        data = json.load(r)
    out = []
    for a in data:
        lb = a.get("labels", {})
        out.append({
            "kind": "error", "source": "alertmanager",
            "severity": lb.get("severity", "info").lower(),
            "title": scrub(lb.get("alertname", "alerta")),
            "detail": scrub(a.get("annotations", {}).get("summary", "")),
            "count": 1, "fingerprint": fp("am", lb.get("alertname"), lb.get("instance", "")),
        })
    return out


def src_loki(contenedores=None):
    limpios = [re.sub(r"[^A-Za-z0-9_.-]", "", c) for c in (contenedores or []) if c]
    patron = "|".join(limpios) if limpios else ".+"
    q = (f'sum by (container) (count_over_time({{container=~"{patron}"}} '
         f'|~ "(?i)(error|exception|traceback|fatal)" [{LOKI_WINDOW}]))')
    url = "http://localhost:3100/loki/api/v1/query?query=" + urllib.parse.quote(q)
    r = run(["docker", "exec", LOKI_CONTAINER, "wget", "-qO-", url], timeout=40)
    if r.returncode != 0:
        raise RuntimeError("loki: " + scrub(r.stderr.strip()[:120]))
    out = []
    for s in json.loads(r.stdout)["data"]["result"]:
        n = int(float(s["value"][1]))
        if n < LOKI_MIN:
            continue
        c = s["metric"].get("container", "?")
        out.append({
            "kind": "error", "source": "loki", "severity": "medium",
            "title": scrub(f"{c}: {n} lineas de error en {LOKI_WINDOW}"),
            "detail": "", "count": n, "fingerprint": fp("loki", c),
        })
    return out


def src_dependabot(repo):
    if not repo:
        return []
    r = run(["gh", "api", "--paginate",
             f"repos/{repo}/dependabot/alerts?state=open&per_page=100"], timeout=90)
    if r.returncode != 0:
        if "Dependabot alerts are disabled" in r.stderr:
            return []
        raise RuntimeError("gh dependabot: " + scrub(r.stderr.strip()[:120]))
    alerts = []
    dec = json.JSONDecoder()
    s, i = r.stdout.strip(), 0
    while i < len(s):
        obj, j = dec.raw_decode(s, i)
        alerts += obj
        i = j
        while i < len(s) and s[i].isspace():
            i += 1
    groups = {}
    for a in alerts:
        d = a.get("dependency", {}).get("package", {})
        key = (d.get("ecosystem", "?").lower(), d.get("name", "?").lower())
        sev = (a.get("security_advisory", {}).get("severity") or "low").lower()
        fixed = (a.get("security_vulnerability", {}).get("first_patched_version") or {}).get("identifier")
        g = groups.setdefault(key, {"sev": sev, "n": 0, "fixed": None})
        g["n"] += 1
        if SEV_ORDER.get(sev, 9) < SEV_ORDER.get(g["sev"], 9):
            g["sev"] = sev
        if fixed and not g["fixed"]:
            g["fixed"] = fixed
    out = []
    for (eco, name), g in groups.items():
        out.append({
            "kind": "vulnerabilidad", "source": "dependabot", "severity": g["sev"],
            "title": scrub(f"{name} ({eco}): {g['n']} alertas"),
            "detail": f"parche disponible: {g['fixed']}" if g["fixed"] else "sin parche publicado",
            "count": g["n"], "fingerprint": fp("dep", eco, name),
        })
    return out


def src_issues(repo):
    if not repo:
        return []
    r = run(["gh", "issue", "list", "-R", repo, "--state", "open", "--limit", "100",
             "--json", "number,title"], timeout=60)
    if r.returncode != 0:
        raise RuntimeError("gh issues: " + scrub(r.stderr.strip()[:120]))
    return [{
        "kind": "issue", "source": "github", "severity": "info",
        "title": scrub(f"#{i['number']} {i['title']}"), "detail": "", "count": 1,
        "fingerprint": fp("issue", i["number"]),
    } for i in json.loads(r.stdout)]


def src_dependabot_prs(repo, runner=run):
    if not repo:
        return []
    r = runner(["gh", "pr", "list", "-R", repo, "--author", "app/dependabot",
                "--state", "open", "--limit", "100", "--json", "number,title"], timeout=60)
    if r.returncode != 0:
        raise RuntimeError("gh dependabot prs: " + scrub(r.stderr.strip()[:120]))
    out = []
    for i in json.loads(r.stdout):
        titulo = i["title"]
        # bump mayor (primer segmento semver distinto) -> necesita revision humana; patch/minor -> auto-merge (workflow GH, fuera de aqui)
        m = re.search(r"from\s+v?(\d+)\S*\s+to\s+v?(\d+)", titulo)
        sev = "medium" if (m and m.group(1) != m.group(2)) else "low"
        out.append({
            "kind": "dependabot_pr", "source": "github", "severity": sev,
            "title": scrub(f"PR #{i['number']} {titulo}"), "detail": "", "count": 1,
            "fingerprint": fp("dependabot_pr", i["number"]),
        })
    return out


def src_tareas(queue_path=QUEUE, state_dir=None, slug=None):
    out = []
    if queue_path and os.path.exists(queue_path):
        for line in open(queue_path, encoding="utf8"):
            head = line.lstrip(" -*>\t")
            if head.startswith("🔴") and "PENDIENTE" in line:
                t = scrub(line.strip(" -*\n")[:160])
                out.append({"kind": "tarea", "source": "queue.md", "severity": "info",
                            "title": t, "detail": "", "count": 1, "fingerprint": fp("q", t)})
    rutas_tareas = []
    if state_dir:
        rutas_tareas.append(os.path.join(state_dir, "tareas.jsonl"))
    raiz_tareas = os.path.join(proyecto.STATE_ROOT, "tareas.jsonl")
    if raiz_tareas not in rutas_tareas:
        rutas_tareas.append(raiz_tareas)
    vistos = set()
    for tf in rutas_tareas:
        if not os.path.exists(tf):
            continue
        for line in open(tf, encoding="utf8"):
            try:
                x = json.loads(line)
            except ValueError:
                continue
            if x.get("estado", "abierta") != "abierta":
                continue
            if slug and slug != "default" and x.get("proyecto") and x.get("proyecto") != slug:
                continue
            fid = x.get("id") or fp("c", x.get("titulo", ""))
            if fid in vistos:
                continue
            vistos.add(fid)
            out.append({"kind": "tarea", "source": "conversacion", "severity": "high",
                        "title": scrub(x.get("titulo", ""))[:160], "detail": scrub(x.get("detalle", ""))[:400],
                        "count": 1, "fingerprint": fid,
                        "proyecto": x.get("proyecto", slug or ""), "t": x.get("t", "")})
    return out


def write_metrics(slug, ok, total, n):
    prom = os.path.join(TEXTFILE_DIR, f"factory_entrada_{slug}.prom" if slug and slug != "default" else "factory_entrada.prom")
    lbl = f'cron="factory_entrada",project="{slug}"' if slug and slug != "default" else 'cron="factory_entrada"'
    body = (
        "# HELP lyai_cron_last_run_timestamp_seconds Hora Unix de la ultima ejecucion de un cron LyAi.\n"
        "# TYPE lyai_cron_last_run_timestamp_seconds gauge\n"
        f"lyai_cron_last_run_timestamp_seconds{{{lbl}}} {time.time():.0f}\n"
        "# HELP lyai_cron_sources_ok Fuentes que respondieron en la ultima ejecucion.\n"
        "# TYPE lyai_cron_sources_ok gauge\n"
        f"lyai_cron_sources_ok{{{lbl}}} {ok}\n"
        "# HELP lyai_cron_sources_total Fuentes consultadas en la ultima ejecucion.\n"
        "# TYPE lyai_cron_sources_total gauge\n"
        f"lyai_cron_sources_total{{{lbl}}} {total}\n"
        "# HELP lyai_factory_inbox_items Entradas en el inbox de la fabrica.\n"
        "# TYPE lyai_factory_inbox_items gauge\n"
        f"lyai_factory_inbox_items {n}\n"
    )
    try:
        os.makedirs(TEXTFILE_DIR, exist_ok=True)
        tmp = prom + ".tmp"
        with open(tmp, "w", encoding="utf8") as f:
            f.write(body)
        os.chmod(tmp, 0o644)
        os.replace(tmp, prom)
    except OSError:
        pass


CLAUDE_CHANNEL = str(R.CHANNELS_DIR / "Claude.jsonl")


def flags_cerradas_canal(channel_path=CLAUDE_CHANNEL):
    """Devuelve el conjunto de flag_id (ej. SEC-023) cuyo ultimo estado en Claude.jsonl es closed/resolved."""
    estados = {}
    if not channel_path or not os.path.exists(channel_path):
        return set()
    try:
        for line in open(channel_path, encoding="utf8"):
            try:
                j = json.loads(line)
            except ValueError:
                continue
            fid = str(j.get("flag_id") or "").strip()
            st = str(j.get("status") or "").strip().lower()
            if fid and st:
                estados[fid.upper()] = st
    except OSError:
        return set()
    return {k for k, v in estados.items() if v in ("closed", "resolved", "cerrada", "descartada")}


def src_aurelius(triaje_path=None, channel_path=None):
    tpath = triaje_path or AURELIUS_TRIAJE
    cpath = channel_path or CLAUDE_CHANNEL
    if not os.path.exists(tpath):
        return []
    cerradas = flags_cerradas_canal(cpath)
    out = []
    for line in open(tpath, encoding="utf8"):
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) < 4 or not c[1].upper().startswith(("REAL", "DECISIÓN-IGNACIO", "DECISION-IGNACIO")):
            continue
        flag, veredicto, prio, fix = c[0], c[1], c[2], " | ".join(c[3:])
        m_sec = re.search(r"\b(SEC-\d+)\b", flag.upper())
        if flag.upper() in cerradas or (m_sec and m_sec.group(1) in cerradas):
            continue
        out.append({"kind": "seguridad", "source": "aurelius", "severity": {"P0": "critical", "P1": "high", "P2": "medium"}.get(prio, "low"),
                    "title": scrub(f"{flag} · {veredicto}"[:160]), "detail": scrub(fix[:400]), "count": 1,
                    "fingerprint": fp("aurelius", flag)})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None)
    a = ap.parse_args(argv)
    cfg = proyecto.cargar(a.proyecto)
    state = cfg["state_dir"]
    inbox = os.path.join(state, "inbox.json")
    heart = os.path.join(state, "last-run.json")
    os.makedirs(state, exist_ok=True)
    fuentes_cfg = cfg.get("fuentes_entrada") or {}
    sources = []
    if fuentes_cfg.get("conversacion", True):
        sources.append(("conversacion", lambda: src_conversacion(state, slug=cfg["slug"])))
    if fuentes_cfg.get("docker_logs_todos"):
        sources.append(("docker_logs_todos", lambda: src_docker_logs_todos(cfg["slug"], runner=run, slugs=[cfg["slug"]])))
    if fuentes_cfg.get("systemd_crons"):
        unidades = fuentes_cfg.get("systemd_units", ["lyai-*"])
        logs_d = fuentes_cfg.get("state_logs_dir")
        tr_log = fuentes_cfg.get("traefik_log")
        sources.append(("systemd_crons", lambda: src_systemd_crons(cfg["slug"], runner=run, unidades=unidades, logs_dir=logs_d, traefik_log=tr_log, slugs=[cfg["slug"]])))
    if fuentes_cfg.get("github_notifications"):
        sources.append(("github_notifications", lambda: src_github_notifications(cfg["slug"], runner=run)))
    if fuentes_cfg.get("alertmanager", True):
        sources.append(("alertmanager", src_alertmanager))
    if fuentes_cfg.get("loki_containers") is not None:
        sources.append(("loki", lambda: src_loki(fuentes_cfg.get("loki_containers"))))
    if fuentes_cfg.get("dependabot", True) and cfg.get("repo"):
        sources.append(("dependabot", lambda: src_dependabot(cfg["repo"])))
    if fuentes_cfg.get("github_issues", True) and cfg.get("repo"):
        sources.append(("issues", lambda: src_issues(cfg["repo"])))
    if fuentes_cfg.get("dependabot_prs", True) and cfg.get("repo"):
        sources.append(("dependabot_prs", lambda: src_dependabot_prs(cfg["repo"])))
    if fuentes_cfg.get("queue_md", QUEUE):
        sources.append(("tareas", lambda: src_tareas(fuentes_cfg.get("queue_md", QUEUE), state_dir=state, slug=cfg["slug"])))
    if fuentes_cfg.get("aurelius_triaje", True):
        sources.append(("aurelius", src_aurelius))

    status, items = {}, []
    for name, fn in sources:
        try:
            got = fn()
            status[name] = {"ok": True, "items": len(got)}
            items += got
        except FuenteOmitida as e:
            status[name] = {"ok": True, "omitida": True, "motivo": str(e)}
        except Exception as e:
            status[name] = {"ok": False, "error": scrub(str(e))[:200]}
    import analizar as A  # noqa: E402
    desc = A.leer_descartadas(state)
    items = [x for x in items if str(x.get("fingerprint", "")) not in desc and not any(k[:8] == str(x.get("fingerprint", ""))[:8] for k in desc if len(k) >= 8 and len(str(x.get("fingerprint", ""))) >= 8)]
    items.sort(key=lambda x: (SEV_ORDER.get(x["severity"], 9), -x["count"], x["title"]))
    items = A.enriquecer_items(items, cfg=cfg, state_dir=state, specs_dir=cfg["specs_dir"])
    body = {"sources": status, "items": items}
    old = open(inbox, encoding="utf8").read() if os.path.exists(inbox) else ""
    try:
        old_body = json.loads(old).get("body", None)
    except Exception:
        old_body = None
    changed = old_body != body
    if changed:
        tmp = inbox + ".tmp"
        with open(tmp, "w", encoding="utf8") as f:
            json.dump({"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                       "proyecto": cfg["slug"], "body": body}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, inbox)
    A.guardar_estados(a.proyecto or cfg["slug"])
    with open(heart, "w", encoding="utf8") as f:
        json.dump({"last_run": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "proyecto": cfg["slug"], "changed": changed,
                   "sources_ok": sum(v["ok"] for v in status.values()),
                   "sources_total": len(status), "items": len(items)}, f)
    write_metrics(cfg["slug"], sum(v["ok"] for v in status.values()), len(status), len(items))
    print(json.dumps({"proyecto": cfg["slug"], "changed": changed, "items": len(items), "sources": status}, ensure_ascii=False))
    return 0 if all(v["ok"] for v in status.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
