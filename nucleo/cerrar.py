#!/usr/bin/env python3
"""cerrar · fusiona (cherry-pick) la rama de una tarea aprobada por Ignacio en la rama principal local.

Uso:
  cerrar.py <run_o_rama> [--proyecto <slug>] [--base <sha>]

Reglas:
- Comprueba antes el veto de Aurelius (fail-closed) y el fichero STOP.
- Hace cherry-pick de los commits pendientes de la rama de la tarea a `main` local.
- Escribe una linea en `<repo_dir>/.agent-coordination/ACTIVITY.md`.
- Nunca hace `git push` ni despliega.
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
from contextlib import contextmanager
import fcntl
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import analizar as A  # noqa: E402
import proyecto  # noqa: E402
import tablero as T  # noqa: E402
import tarea  # noqa: E402
import verificador  # noqa: E402

openspec_error = None
try:
    import openspec  # noqa: E402
except ModuleNotFoundError as e:
    if e.name != "openspec":
        openspec_error = f"import openspec fallo ({e})"
    openspec = None
except Exception as e:
    openspec_error = f"import openspec fallo ({e})"
    openspec = None


def _env_sin_git(extra=None):
    env = {k2: v2 for k2, v2 in os.environ.items() if not k2.startswith("GIT_")}
    if extra:
        env.update({k2: v2 for k2, v2 in extra.items() if not k2.startswith("GIT_")})
    return env


@contextmanager
def _sin_git_env():
    guardado = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("GIT_")}
    try:
        yield
    finally:
        os.environ.update(guardado)


def sh(*a, **k):
    k["env"] = _env_sin_git(k.get("env"))
    return subprocess.run(a, text=True, capture_output=True, **k)


def comprobar_guardas(state_dir):
    """Comprueba STOP y veto de Aurelius (fail-closed si activo o ilegible)."""
    import interruptor
    if interruptor.stop_activo(state_dir):
        raise RuntimeError("parada manual activa (fichero STOP presente)")
    veto_path = R.veto_file()
    try:
        with open(veto_path, encoding="utf8") as f:
            v = json.load(f)
        if v.get("active"):
            raise RuntimeError("veto de Aurelius activo")
    except FileNotFoundError:
        pass
    except RuntimeError:
        raise
    except Exception as e:
        raise RuntimeError(f"veto de Aurelius ilegible ({e})")


def _resolver_run_o_rama(objetivo, state_dir, forzar=False):
    """Localiza (run_dir, eventos, rama, base, titulo) a partir de un ID de ejecucion o nombre de rama."""
    objetivo = str(objetivo or "").strip()
    if not objetivo:
        raise ValueError("falta <run_o_rama>")
    runs_dir = os.path.join(state_dir, "runs")
    candidatos = []
    if os.path.isdir(runs_dir):
        for d in sorted(glob.glob(os.path.join(runs_dir, "*"))):
            rastro = os.path.join(d, "rastro.jsonl")
            if not os.path.isfile(rastro):
                continue
            try:
                ev = [json.loads(l) for l in open(rastro, encoding="utf8") if l.strip()]
            except (OSError, ValueError):
                continue
            if not ev:
                continue
            fin = next((x for x in reversed(ev) if x.get("paso") == "fin"), {})
            rama_limpia = fin.get("rama_limpia") or ""
            rama_orig = fin.get("rama") or ev[0].get("rama") or ""
            bn = os.path.basename(d)
            if (bn == objetivo or bn.startswith(objetivo)
                    or objetivo in (rama_limpia, rama_orig)):
                candidatos.append((d, ev, fin, rama_limpia or rama_orig, ev[0].get("base", "")))
    if len(candidatos) > 1:
        exactos = [c for c in candidatos if os.path.basename(c[0]) == objetivo or c[3] == objetivo]
        if len(exactos) == 1:
            candidatos = exactos
        else:
            raise ValueError(f"objetivo ambiguo ({objetivo}): {len(candidatos)} ejecuciones coinciden")
    if len(candidatos) == 1:
        d, ev, fin, rama, base = candidatos[0]
        estado = fin.get("estado", "")
        if estado and estado != "ESPERANDO_A_IGNACIO" and not forzar:
            raise ValueError(f"la ejecucion {os.path.basename(d)} no esta en ESPERANDO_A_IGNACIO (estado={estado})")
        titulo = ev[0].get("titulo") or fin.get("titulo") or os.path.basename(d)
        return d, ev, rama, base, titulo
    return None, [], objetivo, "", objetivo


def _commits_pendientes(repo, rama_principal, rama, base=""):
    """Devuelve la lista de commits de base..rama que aun no estan en rama_principal."""
    if not base:
        r_mb = sh("git", "-C", repo, "merge-base", rama_principal, rama)
        if r_mb.returncode != 0 or not r_mb.stdout.strip():
            raise RuntimeError(f"no se pudo calcular merge-base entre {rama_principal} y {rama}: {r_mb.stderr.strip()}")
        base = r_mb.stdout.strip()
    r_ch = sh("git", "-C", repo, "cherry", rama_principal, rama, base)
    if r_ch.returncode != 0:
        raise RuntimeError(f"git cherry fallo: {r_ch.stderr.strip()}")
    commits = [l.split()[1] for l in r_ch.stdout.splitlines() if l.strip().startswith("+ ")]
    return commits, base


_DOC_SOLO_PRE_MERGE = re.compile(
    r"^(?:\.agent-coordination/|agent-coordination/|(?:.*/)?(?:README(?:\.[^/]*)?|LICENSE(?:\.[^/]*)?|\.gitignore)$|.*\.(?:md|mdx|rst)$|(?!.*(?:^|/)(?:requirements|constraints)[^/]*\.txt$|.*cmakelists\.txt$).*\.txt$)",
    re.I,
)
_LOCK_HELD = set()


@contextmanager
def _lock_cierre(state_dir):
    """Exclusion mutua no reentrante por state_dir para serializar fusion, tag checkpoint, ACTIVITY y estado."""
    R.dir_privado(state_dir)
    lock_path = os.path.realpath(os.path.join(state_dir, "cerrar.lock"))
    if lock_path in _LOCK_HELD:
        raise RuntimeError(f"bloqueo reentrante no permitido sobre {lock_path}")
    _LOCK_HELD.add(lock_path)
    try:
        with open(lock_path, "w", encoding="utf8") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            yield
    finally:
        _LOCK_HELD.discard(lock_path)


def _verificar_pre_merge(tmp_wt, cfg, repo, base_sha):
    """Re-ejecuta pruebas deterministas de la ficha y checks.sh extraido desde base_sha fuera de tmp_wt."""
    if not repo or not base_sha:
        raise RuntimeError("puerta pre-fusion fallo: repo y base_sha son obligatorios")
    cfg = cfg or {}
    pruebas_raw = cfg.get("pruebas")
    if pruebas_raw is not None and not isinstance(pruebas_raw, dict):
        raise RuntimeError("puerta pre-fusion fallo: pruebas debe ser un diccionario")
    pruebas_cfg = pruebas_raw or {}
    cmds_raw = pruebas_cfg.get("comandos", [])
    if not isinstance(cmds_raw, list) or not all(isinstance(c, str) and c.strip() for c in cmds_raw):
        raise RuntimeError("puerta pre-fusion fallo: pruebas.comandos debe ser lista de cadenas")
    cmds = [("ficha", c) for c in cmds_raw]
    tmp_chk = None
    try:
        r_ls = sh("git", "-C", repo, "ls-tree", base_sha, "--", "checks.sh")
        if r_ls.returncode == 0 and r_ls.stdout.strip():
            r_diff_chk = sh("git", "-C", tmp_wt, "diff", "--name-status", base_sha, "HEAD", "--", "checks.sh")
            if r_diff_chk.stdout.strip():
                raise RuntimeError("puerta pre-fusion fallo: la rama modifica o elimina checks.sh")
            partes = r_ls.stdout.strip().split(None, 3)
            modo_chk = partes[0] if partes else ""
            if modo_chk == "120000":
                raise RuntimeError("puerta pre-fusion fallo: checks.sh no puede ser symlink")
            r_show = subprocess.run(
                ["git", "-C", repo, "show", f"{base_sha}:checks.sh"],
                capture_output=True, env=_env_sin_git(),
            )
            if r_show.returncode != 0:
                raise RuntimeError("puerta pre-fusion fallo: no se pudo leer checks.sh desde base")
            with tempfile.NamedTemporaryFile(prefix="cerrar-checks-", suffix=".sh", delete=False) as tf:
                tf.write(r_show.stdout)
                tmp_chk = tf.name
            os.chmod(tmp_chk, 0o700 if modo_chk == "100755" else 0o600)
            cmd_chk = shlex.quote(tmp_chk) if modo_chk == "100755" else f"bash {shlex.quote(tmp_chk)}"
            if not any(o == "checks.sh" or c == "./checks.sh" for o, c in cmds):
                cmds.append(("checks.sh", cmd_chk))
        if not cmds:
            cambiados = [f for f in sh("git", "-C", tmp_wt, "diff", "--name-only", base_sha, "HEAD").stdout.splitlines() if f.strip()]
            if any(not _DOC_SOLO_PRE_MERGE.match(f) for f in cambiados):
                raise RuntimeError("puerta pre-fusion fallo: los commits tocan codigo y la ficha no define pruebas ni checks.sh")
        resultados = []
        with _sin_git_env():
            for origen, cmd in cmds:
                r = verificador.ejecutar(tmp_wt, verificador.en_worktree(cmd, cfg, tmp_wt), f"pre-fusion:{origen}")
                resultados.append(r)
                if not r.get("ok"):
                    raise RuntimeError(f"puerta pre-fusion fallo ({r.get('prueba', origen)}): {r.get('detalle', '')}")
        return resultados
    finally:
        if tmp_chk and os.path.exists(tmp_chk):
            try:
                os.unlink(tmp_chk)
            except OSError:
                pass


def _restaurar_tag(repo, tag_checkpoint, prev_tag_sha):
    if prev_tag_sha:
        sh("git", "-C", repo, "tag", "-f", tag_checkpoint, prev_tag_sha)
    else:
        sh("git", "-C", repo, "tag", "-d", tag_checkpoint)


def _worktree_con_rama(repo, rama_principal):
    r = sh("git", "-C", repo, "worktree", "list", "--porcelain")
    if r.returncode != 0:
        return ""
    ref_obj = f"refs/heads/{rama_principal}"
    wt_actual = ""
    for linea in r.stdout.splitlines():
        if linea.startswith("worktree "):
            wt_actual = linea[len("worktree "):].strip()
        elif linea.strip() == f"branch {ref_obj}":
            return wt_actual
    return ""


def _ficheros_sucios(repo):
    """Rutas con cambios sin confirmar (índice o árbol), sin contar los no versionados."""
    r = sh("git", "-C", repo, "status", "--porcelain", "-z", "--untracked-files=no")
    out, i, campos = set(), 0, r.stdout.split("\0")
    while i < len(campos):
        c = campos[i]
        if len(c) > 3:
            out.add(c[3:])
            if c[0] in "RC":
                i += 1
                if i < len(campos) and campos[i]:
                    out.add(campos[i])
        i += 1
    return out


def _ficheros_de_commits(repo, commits):
    out = set()
    for c in commits:
        r = sh("git", "-C", repo, "show", "--no-renames", "--name-only", "--pretty=format:", c)
        out.update(l.strip() for l in r.stdout.splitlines() if l.strip())
    return out


def _COORD_OK(rutas):
    return {f for f in rutas if f.startswith(".agent-coordination/") or f.startswith("agent-coordination/")}


def _cherry_pick_sin_lock(repo, state_dir, rama_principal, commits, tag_suffix="", cfg=None):
    """Aplica `commits` mediante cherry-pick sobre `rama_principal` local tras pruebas pre-fusion y CAS (llamante mantiene lock)."""
    lock_path = os.path.realpath(os.path.join(state_dir, "cerrar.lock"))
    if lock_path not in _LOCK_HELD:
        raise RuntimeError("_cherry_pick_sin_lock requiere mantener _lock_cierre activo")
    head_actual = sh("git", "-C", repo, "symbolic-ref", "--short", "-q", "HEAD").stdout.strip()
    sucios_previos = set()
    if head_actual == rama_principal:
        dirty = sh("git", "-C", repo, "status", "--porcelain", "--untracked-files=no").stdout.strip()
        if dirty:
            dirty_files = _ficheros_sucios(repo)
            if all(f.startswith(".agent-coordination/") or f.startswith("agent-coordination/") for f in dirty_files):
                r_add = sh("git", "-C", repo, "add", "-A", "--", ".agent-coordination")
                r_cm = sh("git", "-C", repo, "commit", "--only", "-m", "chore(coordination): registrar cambios previos", "--", ".agent-coordination") if r_add.returncode == 0 else None
                if r_add.returncode != 0 or not r_cm or r_cm.returncode != 0:
                    det = r_add.stderr.strip() if r_add.returncode != 0 else ((r_cm.stderr or r_cm.stdout).strip() if r_cm else "")
                    raise RuntimeError(f"no se pudo confirmar .agent-coordination previa: {det}")
            else:
                # Worktree compartido: otras sesiones dejan cambios sin confirmar. Solo bloquean
                # si tocan los mismos ficheros que la tarea; los demás se respetan intactos.
                choque = sorted(set(dirty_files) & _ficheros_de_commits(repo, commits))
                if choque:
                    raise RuntimeError(
                        f"el arbol de trabajo en {repo} ({rama_principal}) tiene cambios sin confirmar "
                        f"en ficheros que la tarea modifica: {', '.join(choque[:8])}"
                    )
                sucios_previos = set(dirty_files)

    base_principal_sha = sh("git", "-C", repo, "rev-parse", rama_principal).stdout.strip()
    sufijo = tag_suffix or str(int(time.time()))
    tag_checkpoint = f"checkpoint-pre-{sufijo}"
    r_prev_tag = sh("git", "-C", repo, "rev-parse", "--verify", f"refs/tags/{tag_checkpoint}")
    prev_tag_sha = r_prev_tag.stdout.strip() if r_prev_tag.returncode == 0 else ""
    sh("git", "-C", repo, "tag", "-f", tag_checkpoint, base_principal_sha)

    wt_root = os.path.join(state_dir, "worktrees")
    os.makedirs(wt_root, exist_ok=True)
    tmp_wt = os.path.join(wt_root, f"cerrar-{os.getpid()}-{int(time.time())}")
    r_add = sh("git", "-C", repo, "worktree", "add", "-q", "--detach", tmp_wt, base_principal_sha)
    if r_add.returncode != 0:
        _restaurar_tag(repo, tag_checkpoint, prev_tag_sha)
        raise RuntimeError(f"no se pudo crear worktree temporal para {rama_principal}: {r_add.stderr.strip()}")
    avanzo = False
    try:
        r_cp = sh("git", "-C", tmp_wt, "cherry-pick", *commits)
        if r_cp.returncode != 0:
            sh("git", "-C", tmp_wt, "cherry-pick", "--abort")
            raise RuntimeError(f"cherry-pick fallo en {rama_principal}: {(r_cp.stderr or r_cp.stdout).strip()}")
        proyecto.preparar_node_modules(repo, tmp_wt, cfg)  # sin esto la puerta pre-fusion no encuentra tsc/vite
        _verificar_pre_merge(tmp_wt, cfg, repo, base_principal_sha)
        nuevo_sha = sh("git", "-C", tmp_wt, "rev-parse", "HEAD").stdout.strip()
        if sh("git", "-C", repo, "rev-parse", rama_principal).stdout.strip() != base_principal_sha:
            raise RuntimeError(f"carrera concurrente: {rama_principal} avanzo desde {base_principal_sha[:8]}")
        head_final = sh("git", "-C", repo, "symbolic-ref", "--short", "-q", "HEAD").stdout.strip()
        if head_final == rama_principal:
            sucios_ahora = _ficheros_sucios(repo)
            if sucios_ahora & _ficheros_de_commits(repo, commits) or not sucios_ahora <= (sucios_previos | _COORD_OK(sucios_ahora)):
                raise RuntimeError(f"el arbol de trabajo en {repo} ({rama_principal}) cambio durante pre-fusion")
            r_upd = sh("git", "-C", repo, "merge", "--ff-only", nuevo_sha)
        else:
            wt_rama = _worktree_con_rama(repo, rama_principal)
            if wt_rama:
                raise RuntimeError(f"no se puede usar update-ref: {rama_principal} esta checked out en {wt_rama}")
            r_upd = sh("git", "-C", repo, "update-ref", f"refs/heads/{rama_principal}", nuevo_sha, base_principal_sha)
        if r_upd.returncode != 0:
            raise RuntimeError(f"no se pudo avanzar {rama_principal} a {nuevo_sha}: {(r_upd.stderr or r_upd.stdout).strip()}")
        avanzo = True
        return nuevo_sha, tag_checkpoint
    finally:
        if not avanzo:
            _restaurar_tag(repo, tag_checkpoint, prev_tag_sha)
        sh("git", "-C", repo, "worktree", "remove", "--force", tmp_wt)
        if os.path.isdir(tmp_wt):
            shutil.rmtree(tmp_wt, ignore_errors=True)


def _cherry_pick_en_principal(repo, state_dir, rama_principal, commits, tag_suffix="", cfg=None):
    """Aplica `commits` mediante cherry-pick sobre `rama_principal` local bajo lock + pre-fusion + CAS, sin hacer push."""
    with _lock_cierre(state_dir):
        return _cherry_pick_sin_lock(repo, state_dir, rama_principal, commits, tag_suffix=tag_suffix, cfg=cfg)


def _anotar_activity(repo, rama, rama_principal, sha_final, num_commits, titulo=""):
    coord_dir = os.path.join(repo, ".agent-coordination")
    os.makedirs(coord_dir, exist_ok=True)
    act_path = os.path.join(coord_dir, "ACTIVITY.md")
    fecha = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    detalle_t = f" ({titulo})" if titulo and titulo != rama else ""
    linea = (
        f"- {fecha} · **Factoría (`cerrar.py`)** · Fusionada `{rama}`{detalle_t} en `{rama_principal}` "
        f"(`{sha_final[:8]}`, {num_commits} commit(s)) tras OK de Ignacio. Sin push ni despliegue.\n"
    )
    if not os.path.exists(act_path):
        with open(act_path, "w", encoding="utf8") as f:
            f.write("# Registro de Actividad\n\n" + linea)
    else:
        with open(act_path, "a", encoding="utf8") as f:
            f.write(linea)
    head_actual = sh("git", "-C", repo, "symbolic-ref", "--short", "-q", "HEAD").stdout.strip()
    if head_actual == rama_principal:
        rel_act = ".agent-coordination/ACTIVITY.md"
        r_add = sh("git", "-C", repo, "add", "--", rel_act)
        if r_add.returncode != 0:
            raise RuntimeError(f"git add {rel_act} fallo: {r_add.stderr.strip()}")
        r_cm = sh("git", "-C", repo, "commit", "--only", "-m", f"chore(coordination): registrar fusión {rama}", "--", rel_act)
        if r_cm.returncode != 0:
            raise RuntimeError(f"git commit {rel_act} fallo: {(r_cm.stderr or r_cm.stdout).strip()}")
    return act_path


def _extraer_spec_id(txt):
    m = re.match(r"^---\r?\n(.*?)\r?\n---", txt or "", re.S)
    if not m:
        return ""
    mid = re.search(r"^id:\s*[\"']?([^\s\"']+)", m.group(1), re.M)
    return mid.group(1).strip() if mid else ""


def _buscar_spec(cfg, ev):
    """Localiza (ruta, spec_id, texto) de la spec asociada a los eventos del run dentro de specs_dir."""
    if not ev:
        return "", "", ""
    specs_dir = cfg.get("specs_dir") or ""
    specs_real = os.path.realpath(specs_dir) if specs_dir else ""
    ruta = ev[0].get("spec_ruta") or ""
    if ruta and os.path.isfile(ruta) and specs_real:
        ruta_real = os.path.realpath(ruta)
        try:
            dentro = os.path.commonpath([specs_real, ruta_real]) == specs_real
        except ValueError:
            dentro = False
        if dentro:
            try:
                with open(ruta_real, encoding="utf8") as f:
                    txt = f.read()
                return ruta_real, _extraer_spec_id(txt), txt
            except (OSError, ValueError):
                pass
    spec_sha = (ev[0].get("spec") or "").strip()
    if not spec_sha or not specs_dir or not os.path.isdir(specs_dir):
        return "", "", ""
    candidatos = sorted(glob.glob(os.path.join(specs_dir, "*.md"))) + sorted(glob.glob(os.path.join(specs_dir, "*", "spec.md")))
    for p in candidatos:
        p_real = os.path.realpath(p)
        try:
            if os.path.commonpath([specs_real, p_real]) != specs_real:
                continue
        except ValueError:
            continue
        try:
            with open(p_real, encoding="utf8") as f:
                txt = f.read()
        except (OSError, ValueError):
            continue
        if hashlib.sha256(txt.encode("utf8")).hexdigest()[:12] == spec_sha:
            return p_real, _extraer_spec_id(txt), txt
    return "", "", ""


def _derivar_wiki_pages(cfg):
    """Deriva wiki_pages solo si cfg['specs_dir'] sigue <wiki>/<slug>/[factory/]specs."""
    if cfg.get("wiki_pages"):
        return cfg["wiki_pages"]
    specs_dir = cfg.get("specs_dir") or ""
    slug = cfg.get("slug") or ""
    if not specs_dir or not slug:
        return None
    specs_real = os.path.realpath(specs_dir)
    if os.path.basename(specs_real) != "specs":
        return None
    padre = os.path.dirname(specs_real)
    if os.path.basename(padre) == "factory":
        padre = os.path.dirname(padre)
    if os.path.basename(padre) == slug:
        return os.path.dirname(padre)
    return None


def _consolidar_openspec(spec_path, spec_txt, spec_id, cfg):
    """Consolida deltas OpenSpec (si la spec los declara y nucleo/openspec.py existe)."""
    if not spec_path:
        return None
    if not re.search(r"^##\s+(?:ADDED|MODIFIED|REMOVED)\b", spec_txt or "", re.M):
        return None
    if openspec is None:
        return {"aplicado": False, "error": openspec_error} if openspec_error else None
    if not hasattr(openspec, "consolidar_y_archivar"):
        return None
    wiki_pages = _derivar_wiki_pages(cfg)
    try:
        return openspec.consolidar_y_archivar(spec_path, cfg["slug"], wiki_pages=wiki_pages, tarea_id=spec_id or None)
    except Exception as e:
        return {"aplicado": False, "error": str(e)}


def _cerrar_tarea_relacionada(spec_id, cfg, sha_final, rama):
    """Cierra la entrada t-* abierta del proyecto exacto en tareas.jsonl asociada a spec_id y sincroniza el inbox local."""
    slug = (cfg.get("slug") or "").strip()
    if not spec_id or not spec_id.startswith("t-") or not slug:
        return []
    st = cfg["state_dir"]
    ahora = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with tarea.lock_tareas(st):
        xs = tarea.leer(st)
        cerradas = []
        for x in xs:
            if x.get("id") == spec_id and x.get("estado", "abierta") == "abierta" and x.get("proyecto") == slug:
                x.update(estado="cerrada", cerrada=ahora, motivo=f"fusionada en {sha_final[:8]} ({rama})")
                cerradas.append(spec_id)
        if cerradas:
            tarea.escribir(st, xs)
            tarea.sincronizar_inbox_local(cfg)
    return cerradas


def _post_fusion_bookkeeping(cfg, slug_o_ruta, ev, run_dir, rama, rama_principal, base_real, sha_final, commits, titulo, salida):
    """Registra ACTIVITY, rastro, estados, cierre t-* y OpenSpec tras la fusion tolerando errores sin abortar el exito."""
    repo = cfg["repo_dir"]
    try:
        act_path = _anotar_activity(repo, rama, rama_principal, sha_final, len(commits), titulo)
        salida["activity"] = act_path
    except Exception as e:
        salida["activity_error"] = str(e)

    if run_dir and os.path.isdir(run_dir):
        rastro = os.path.join(run_dir, "rastro.jsonl")
        ya_tiene_cerrar = False
        try:
            with open(rastro, encoding="utf8") as f:
                ya_tiene_cerrar = any('"paso": "cerrar"' in line or '"paso":"cerrar"' in line for line in f)
        except OSError:
            pass
        if not ya_tiene_cerrar:
            try:
                ev_cierre = {
                    "t": round(time.time(), 2),
                    "paso": "cerrar",
                    "estado": "FUSIONADA",
                    "rama": rama,
                    "rama_principal": rama_principal,
                    "base": base_real,
                    "sha": sha_final,
                    "commits": commits,
                }
                with open(rastro, "a", encoding="utf8") as f:
                    f.write(json.dumps(ev_cierre, ensure_ascii=False) + "\n")
            except OSError as e:
                salida["rastro_error"] = str(e)

    try:
        A.guardar_estados(slug_o_ruta or cfg["slug"])
    except Exception as e:
        salida["estados_error"] = str(e)

    try:
        spec_path, spec_id, spec_txt = _buscar_spec(cfg, ev)
    except Exception as e:
        spec_path, spec_id, spec_txt = "", "", ""
        salida["spec_error"] = str(e)

    try:
        tareas_cerradas = _cerrar_tarea_relacionada(spec_id, cfg, sha_final, rama)
        if tareas_cerradas:
            salida["tareas_cerradas"] = tareas_cerradas
    except Exception as e:
        salida["tareas_cerradas_error"] = str(e)

    try:
        res_openspec = _consolidar_openspec(spec_path, spec_txt, spec_id, cfg)
        if res_openspec is not None:
            salida["openspec"] = res_openspec
    except Exception as e:
        salida["openspec"] = {"aplicado": False, "error": str(e)}


def cerrar(objetivo, slug_o_ruta=None, base_override="", forzar=False):
    cfg = proyecto.cargar(slug_o_ruta)
    st = cfg["state_dir"]
    repo = cfg["repo_dir"]
    rama_principal = cfg.get("rama_principal") or "main"
    comprobar_guardas(st)

    run_dir, _ev, rama, base_ev, titulo = _resolver_run_o_rama(objetivo, st, forzar=forzar)
    base = base_override or base_ev
    if not rama:
        raise ValueError(f"no se encontro rama para {objetivo}")

    r_ref = sh("git", "-C", repo, "rev-parse", "--verify", rama)
    if r_ref.returncode != 0:
        raise ValueError(f"la rama '{rama}' no existe en {repo}")

    with _lock_cierre(st):
        if T.fusionada(rama, base, repo, rama_principal):
            sha_actual = sh("git", "-C", repo, "rev-parse", rama_principal).stdout.strip()
            salida = {
                "estado": "FUSIONADA",
                "ya_fusionada": True,
                "proyecto": cfg["slug"],
                "rama": rama,
                "rama_principal": rama_principal,
                "sha": sha_actual,
                "commits": [],
            }
            _post_fusion_bookkeeping(cfg, slug_o_ruta, _ev, run_dir, rama, rama_principal, base, sha_actual, [], titulo, salida)
            return salida

        commits, base_real = _commits_pendientes(repo, rama_principal, rama, base)
        if not commits:
            raise ValueError(f"no hay commits pendientes entre {base or rama_principal} y {rama}")

        sufijo_tag = os.path.basename(run_dir) if run_dir else re.sub(r"[^A-Za-z0-9_-]", "-", rama)
        sha_final, checkpoint_tag = _cherry_pick_sin_lock(
            repo, st, rama_principal, commits, tag_suffix=sufijo_tag, cfg=cfg
        )
        salida = {
            "estado": "FUSIONADA",
            "proyecto": cfg["slug"],
            "rama": rama,
            "rama_principal": rama_principal,
            "sha": sha_final,
            "commits": commits,
            "checkpoint_tag": checkpoint_tag,
        }
        _post_fusion_bookkeeping(cfg, slug_o_ruta, _ev, run_dir, rama, rama_principal, base_real, sha_final, commits, titulo, salida)
        return salida


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("objetivo", help="ID de ejecucion (run) o nombre de rama a fusionar en main local")
    ap.add_argument("--proyecto", default=None, help="Slug del proyecto")
    ap.add_argument("--base", default="", help="Commit base opcional")
    ap.add_argument("--forzar", action="store_true", help="Permite fusionar ejecuciones escaladas")
    a = ap.parse_args(argv)
    try:
        res = cerrar(a.objetivo, a.proyecto, base_override=a.base, forzar=a.forzar)
        print(json.dumps(res, ensure_ascii=False))
        return 0
    except (ValueError, RuntimeError) as e:
        print(json.dumps({"estado": "ERROR", "motivo": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
