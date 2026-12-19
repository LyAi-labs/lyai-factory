#!/usr/bin/env python3
"""nucleo/frames.py · Rollback to Frame: indexación, inspección y recuperación no destructiva.

Proporciona un sistema seguro, auditable y no destructivo de captura, inspección,
comparación y restauración de estados («Frames») sobre puntos reales de ejecución
y checkpoints Git de la Factoría.
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import proyecto  # noqa: E402
from cerrar import comprobar_guardas  # noqa: E402
from entrada import scrub  # noqa: E402


def _sh(*cmd, cwd=None):
    res = subprocess.run(list(cmd), cwd=cwd, capture_output=True, text=True)
    return res


def _resolver_contexto(repo_dir=None, state_dir=None, proyecto_slug=None):
    cfg = None
    if proyecto_slug:
        try:
            cfg = proyecto.cargar(proyecto_slug)
        except Exception:
            pass

    if not repo_dir:
        if cfg and cfg.get("repo_dir"):
            repo_dir = cfg["repo_dir"]
        else:
            repo_dir = os.getcwd()

    if not state_dir:
        if cfg and cfg.get("state_dir"):
            state_dir = cfg["state_dir"]
        elif os.environ.get("FACTORY_STATE_DIR"):
            state_dir = os.environ["FACTORY_STATE_DIR"]
        elif cfg and cfg.get("slug"):
            state_dir = os.path.join(proyecto.STATE_ROOT, cfg["slug"])
        else:
            state_dir = os.path.join(repo_dir, ".factory", "state")

    return os.path.abspath(repo_dir), os.path.abspath(state_dir)


def _safe_id(raw_id):
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(raw_id))


def capturar_frame(repo_dir=None, state_dir=None, nota=None, run_id=None, ronda=None, proyecto_slug=None):
    """Captura explícitamente el commit actual de repo_dir y lo registra en frames-ledger.jsonl."""
    repo_dir, state_dir = _resolver_contexto(repo_dir, state_dir, proyecto_slug)

    res_sha = _sh("git", "-C", repo_dir, "rev-parse", "HEAD")
    if res_sha.returncode != 0:
        raise RuntimeError(f"no se pudo resolver commit HEAD en {repo_dir}: {res_sha.stderr.strip()}")
    commit_sha = res_sha.stdout.strip()

    res_br = _sh("git", "-C", repo_dir, "rev-parse", "--abbrev-ref", "HEAD")
    rama = res_br.stdout.strip() if res_br.returncode == 0 else ""

    sufijo_tiempo = int(time.time() * 1000) % 100000000
    frame_id = f"frm-{commit_sha[:8]}-{sufijo_tiempo}"

    frame = {
        "frame_id": frame_id,
        "origen": "manual",
        "commit_sha": commit_sha,
        "run_id": run_id,
        "ronda": ronda,
        "ts": time.time(),
        "nota": scrub(nota) if nota else "",
        "resumen": scrub(nota or f"Frame {frame_id} en {commit_sha[:8]}"),
        "rama": scrub(rama) if rama and rama != "HEAD" else "",
    }

    R.dir_privado(state_dir)
    ledger_path = os.path.join(state_dir, "frames-ledger.jsonl")
    with open(ledger_path, "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.write(json.dumps(frame, ensure_ascii=False) + "\n")
            f.flush()
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)

    return frame


def listar_frames(repo_dir=None, state_dir=None, run_id=None, proyecto_slug=None):
    """Descubre y retorna frames ordenados cronológicamente desde ledger, tags git y rastro.jsonl."""
    repo_dir, state_dir = _resolver_contexto(repo_dir, state_dir, proyecto_slug)
    frames_map = {}

    # 1. Frames desde frames-ledger.jsonl
    ledger_path = os.path.join(state_dir, "frames-ledger.jsonl")
    if os.path.exists(ledger_path):
        try:
            with open(ledger_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        d = json.loads(line)
                        fid = d.get("frame_id")
                        if fid and d.get("commit_sha"):
                            d["resumen"] = scrub(d.get("resumen", ""))
                            d["rama"] = scrub(d.get("rama", ""))
                            frames_map[fid] = d
                    except Exception:
                        pass
        except Exception:
            pass

    # 2. Frames desde etiquetas Git (checkpoint-pre-* y punto/*)
    res_tags = _sh("git", "-C", repo_dir, "tag", "-l", "checkpoint-pre-*", "punto/*")
    if res_tags.returncode == 0:
        tags = [t.strip() for t in res_tags.stdout.splitlines() if t.strip()]
        for tag in tags:
            res_sha = _sh("git", "-C", repo_dir, "rev-parse", f"{tag}^{{commit}}")
            if res_sha.returncode != 0:
                continue
            commit_sha = res_sha.stdout.strip()

            res_info = _sh("git", "-C", repo_dir, "log", "-1", "--format=%ct%x09%s", tag)
            t_val = 0.0
            resumen_tag = f"Etiqueta {tag}"
            if res_info.returncode == 0 and "\t" in res_info.stdout:
                parts = res_info.stdout.strip().split("\t", 1)
                try:
                    t_val = float(parts[0])
                except ValueError:
                    pass
                if len(parts) > 1 and parts[1].strip():
                    resumen_tag = parts[1].strip()

            frames_map[tag] = {
                "frame_id": tag,
                "origen": "git_tag",
                "commit_sha": commit_sha,
                "run_id": None,
                "ronda": None,
                "ts": t_val,
                "resumen": scrub(resumen_tag),
                "rama": "",
            }

    # 3. Frames desde runs/*/rastro.jsonl
    runs_dir = os.path.join(state_dir, "runs")
    if os.path.exists(runs_dir):
        if run_id:
            candidatos_runs = [run_id]
        else:
            try:
                candidatos_runs = [d for d in os.listdir(runs_dir) if os.path.isdir(os.path.join(runs_dir, d))]
            except Exception:
                candidatos_runs = []

        for rid in candidatos_runs:
            rastro_path = os.path.join(runs_dir, rid, "rastro.jsonl")
            if not os.path.exists(rastro_path):
                continue
            try:
                with open(rastro_path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            ev = json.loads(line)
                        except Exception:
                            continue

                        paso = ev.get("paso")
                        t_val = float(ev.get("t", 0.0))
                        rama_ev = ev.get("rama", "")

                        if paso == "inicio":
                            base_sha = ev.get("base")
                            if base_sha:
                                fid = f"run-{rid}-inicio"
                                frames_map[fid] = {
                                    "frame_id": fid,
                                    "origen": "run_rastro",
                                    "commit_sha": base_sha,
                                    "run_id": rid,
                                    "ronda": 0,
                                    "ts": t_val,
                                    "resumen": scrub(f"Inicio run {rid}: {ev.get('titulo') or rama_ev}"),
                                    "rama": scrub(rama_ev),
                                }
                        elif paso == "checkpoint":
                            ronda = ev.get("ronda", 1)
                            diff_sha = ev.get("diff_sha256", "")
                            res_c = _sh("git", "-C", repo_dir, "rev-parse", f"refs/heads/{rama_ev}")
                            if res_c.returncode != 0:
                                res_c = _sh("git", "-C", repo_dir, "rev-parse", rama_ev)
                            c_sha = res_c.stdout.strip() if res_c.returncode == 0 else ""
                            if c_sha:
                                fid = f"run-{rid}-ronda-{ronda}"
                                frames_map[fid] = {
                                    "frame_id": fid,
                                    "origen": "run_rastro",
                                    "commit_sha": c_sha,
                                    "run_id": rid,
                                    "ronda": ronda,
                                    "ts": t_val,
                                    "resumen": scrub(f"Checkpoint run {rid} ronda {ronda} diff={diff_sha[:8] if diff_sha else ''}"),
                                    "rama": scrub(rama_ev),
                                }
                        elif paso == "fin":
                            estado = ev.get("estado", "")
                            ronda = ev.get("ronda")
                            res_c = _sh("git", "-C", repo_dir, "rev-parse", f"refs/heads/{rama_ev}")
                            if res_c.returncode != 0:
                                res_c = _sh("git", "-C", repo_dir, "rev-parse", rama_ev)
                            c_sha = res_c.stdout.strip() if res_c.returncode == 0 else ""
                            if c_sha:
                                fid = f"run-{rid}-fin"
                                frames_map[fid] = {
                                    "frame_id": fid,
                                    "origen": "run_rastro",
                                    "commit_sha": c_sha,
                                    "run_id": rid,
                                    "ronda": ronda,
                                    "ts": t_val,
                                    "resumen": scrub(f"Fin run {rid} [{estado}] rama={rama_ev}"),
                                    "rama": scrub(rama_ev),
                                }
            except Exception:
                pass

    ordenados = sorted(frames_map.values(), key=lambda x: (x.get("ts", 0.0), x.get("frame_id", "")))
    return ordenados


def _buscar_frame(frame_id, repo_dir, state_dir):
    todos = listar_frames(repo_dir=repo_dir, state_dir=state_dir)
    for f in todos:
        if f["frame_id"] == frame_id:
            return f
    # Si no aparece en la lista, comprobar si es un tag git directo o commit sha
    res_sha = _sh("git", "-C", repo_dir, "rev-parse", "--verify", f"{frame_id}^{{commit}}")
    if res_sha.returncode == 0:
        c_sha = res_sha.stdout.strip()
        return {
            "frame_id": frame_id,
            "origen": "git_ref",
            "commit_sha": c_sha,
            "run_id": None,
            "ronda": None,
            "ts": 0.0,
            "resumen": f"Ref git directa {frame_id}",
            "rama": "",
        }
    return None


def inspeccionar_frame(frame_id, repo_dir=None, state_dir=None, proyecto_slug=None):
    """Inspecciona los cambios y diff de un frame respecto a HEAD (o commit), saneados con scrub."""
    repo_dir, state_dir = _resolver_contexto(repo_dir, state_dir, proyecto_slug)
    frame = _buscar_frame(frame_id, repo_dir, state_dir)
    if not frame:
        raise ValueError(f"Frame no encontrado: {frame_id}")

    commit_sha = frame["commit_sha"]

    res_stat = _sh("git", "-C", repo_dir, "diff", "--stat", f"{commit_sha}..HEAD")
    res_diff = _sh("git", "-C", repo_dir, "diff", f"{commit_sha}..HEAD")
    res_files_head = _sh("git", "-C", repo_dir, "diff", "--name-only", f"{commit_sha}..HEAD")

    res_show_stat = _sh("git", "-C", repo_dir, "show", "--stat", "--oneline", commit_sha)
    res_show_diff = _sh("git", "-C", repo_dir, "show", commit_sha)
    res_show_files = _sh("git", "-C", repo_dir, "show", "--name-only", "--format=", commit_sha)

    files_commit = [f.strip() for f in res_show_files.stdout.splitlines() if f.strip()] if res_show_files.returncode == 0 else []
    files_head = [f.strip() for f in res_files_head.stdout.splitlines() if f.strip()] if res_files_head.returncode == 0 else []
    archivos = list(dict.fromkeys(files_commit + files_head))

    stat_out = res_stat.stdout if res_stat.returncode == 0 else (res_show_stat.stdout if res_show_stat.returncode == 0 else "")
    diff_head_out = res_diff.stdout if res_diff.returncode == 0 else ""
    diff_commit_out = res_show_diff.stdout if res_show_diff.returncode == 0 else ""

    return {
        "frame": frame,
        "stat": scrub(stat_out),
        "diff": scrub(diff_commit_out),
        "diff_commit": scrub(diff_commit_out),
        "diff_head": scrub(diff_head_out),
        "archivos": archivos,
    }


def comparar_frames(frame_id_a, frame_id_b, repo_dir=None, state_dir=None, proyecto_slug=None):
    """Compara diff y archivos entre dos frames, saneados con scrub."""
    repo_dir, state_dir = _resolver_contexto(repo_dir, state_dir, proyecto_slug)
    fa = _buscar_frame(frame_id_a, repo_dir, state_dir)
    if not fa:
        raise ValueError(f"Frame no encontrado: {frame_id_a}")
    fb = _buscar_frame(frame_id_b, repo_dir, state_dir)
    if not fb:
        raise ValueError(f"Frame no encontrado: {frame_id_b}")

    sha_a = fa["commit_sha"]
    sha_b = fb["commit_sha"]

    res_stat = _sh("git", "-C", repo_dir, "diff", "--stat", f"{sha_a}..{sha_b}")
    res_diff = _sh("git", "-C", repo_dir, "diff", f"{sha_a}..{sha_b}")
    res_files = _sh("git", "-C", repo_dir, "diff", "--name-only", f"{sha_a}..{sha_b}")

    return {
        "frame_a": fa,
        "frame_b": fb,
        "stat": scrub(res_stat.stdout) if res_stat.returncode == 0 else "",
        "diff": scrub(res_diff.stdout) if res_diff.returncode == 0 else "",
        "archivos": [f.strip() for f in res_files.stdout.splitlines() if f.strip()] if res_files.returncode == 0 else [],
    }


def rollback_a_frame(frame_id, repo_dir=None, state_dir=None, dry_run=False, rama=None, checkout_dir=None, proyecto_slug=None):
    """Recuperación segura a un Frame en una rama aislada de recuperación sin alterar main."""
    repo_dir, state_dir = _resolver_contexto(repo_dir, state_dir, proyecto_slug)

    # 1. Comprobación de guardas fail-closed (Aurelius veto y fichero STOP)
    comprobar_guardas(state_dir)

    # 2. Localizar frame
    frame = _buscar_frame(frame_id, repo_dir, state_dir)
    if not frame:
        raise ValueError(f"Frame inexistente o no encontrado: {frame_id}")

    commit_sha = frame["commit_sha"]

    # 3. Validar que el commit_sha existe en el repositorio
    res_verify = _sh("git", "-C", repo_dir, "rev-parse", "--verify", f"{commit_sha}^{{commit}}")
    if res_verify.returncode != 0:
        raise RuntimeError(f"el commit_sha {commit_sha} no existe como objeto commit válido en {repo_dir}")

    # 4. Derivar rama de recuperación protegida contra colisiones y sobreescrituras de main
    if rama:
        if rama in ("main", "master", "production", "prod"):
            raise RuntimeError(f"operación prohibida: no se permite realizar rollback directo sobre {rama}")
        target_branch = rama
    else:
        target_branch = f"recovery/{_safe_id(frame_id)}"

    # 5. Modo dry-run: no modifica git ni escribe ledger de restauraciones
    if dry_run:
        return {
            "status": "dry_run",
            "frame_id": frame_id,
            "commit_sha": commit_sha,
            "rama": target_branch,
            "plan": f"Crear rama {target_branch} en {commit_sha} sin alterar HEAD de main",
        }

    # 6. Ejecución real: crear/apuntar rama aislada sin tocar main
    res_br = _sh("git", "-C", repo_dir, "branch", "-f", target_branch, commit_sha)
    if res_br.returncode != 0:
        raise RuntimeError(f"fallo creando la rama aislada {target_branch}: {res_br.stderr.strip()}")

    # Opcional: checkout o worktree
    if checkout_dir:
        os.makedirs(os.path.dirname(os.path.abspath(checkout_dir)), exist_ok=True)
        res_wt = _sh("git", "-C", repo_dir, "worktree", "add", "-q", "--force", checkout_dir, target_branch)
        if res_wt.returncode != 0:
            raise RuntimeError(f"fallo al crear worktree en {checkout_dir}: {res_wt.stderr.strip()}")

    # 7. Registrar auditoría en frames-restores.jsonl
    R.dir_privado(state_dir)
    restores_path = os.path.join(state_dir, "frames-restores.jsonl")
    registro = {
        "t": time.time(),
        "frame_id": frame_id,
        "commit_sha": commit_sha,
        "rama": target_branch,
        "checkout_dir": checkout_dir,
        "dry_run": False,
    }
    with open(restores_path, "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.write(json.dumps(registro, ensure_ascii=False) + "\n")
            f.flush()
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)

    return {
        "status": "ok",
        "frame_id": frame_id,
        "commit_sha": commit_sha,
        "rama": target_branch,
        "checkout_dir": checkout_dir,
    }


def main():
    p = argparse.ArgumentParser(description="Rollback to Frame: indexación y restauración no destructiva")
    p.add_argument("accion", choices=["listar", "capturar", "inspeccionar", "comparar", "rollback"], help="Acción a ejecutar")
    p.add_argument("--proyecto", help="Slug del proyecto (lyai-factory, etc.)")
    p.add_argument("--repo", help="Ruta del repositorio git")
    p.add_argument("--state-dir", help="Directorio de estado de la factoría")
    p.add_argument("--frame", help="Identificador del frame principal")
    p.add_argument("--frame-b", help="Identificador del segundo frame (para comparar)")
    p.add_argument("--run", help="ID del run de ejecución")
    p.add_argument("--nota", help="Nota para captura de frame manual")
    p.add_argument("--rama", help="Rama destino para recuperación")
    p.add_argument("--checkout-dir", help="Directorio worktree opcional para checkout")
    p.add_argument("--dry-run", action="store_true", help="Simulación sin efectos secundarios")
    p.add_argument("--json", action="store_true", help="Salida en formato JSON estructurado")

    args = p.parse_args()

    try:
        if args.accion == "capturar":
            res = capturar_frame(repo_dir=args.repo, state_dir=args.state_dir, nota=args.nota, run_id=args.run, proyecto_slug=args.proyecto)
        elif args.accion == "listar":
            res = listar_frames(repo_dir=args.repo, state_dir=args.state_dir, run_id=args.run, proyecto_slug=args.proyecto)
        elif args.accion == "inspeccionar":
            if not args.frame:
                p.error("--frame es obligatorio para inspeccionar")
            res = inspeccionar_frame(args.frame, repo_dir=args.repo, state_dir=args.state_dir, proyecto_slug=args.proyecto)
        elif args.accion == "comparar":
            if not args.frame or not args.frame_b:
                p.error("--frame y --frame-b son obligatorios para comparar")
            res = comparar_frames(args.frame, args.frame_b, repo_dir=args.repo, state_dir=args.state_dir, proyecto_slug=args.proyecto)
        elif args.accion == "rollback":
            if not args.frame:
                p.error("--frame es obligatorio para rollback")
            res = rollback_a_frame(args.frame, repo_dir=args.repo, state_dir=args.state_dir, dry_run=args.dry_run, rama=args.rama, checkout_dir=args.checkout_dir, proyecto_slug=args.proyecto)
        else:
            p.error(f"Acción desconocida: {args.accion}")

        if args.json:
            print(json.dumps(res, indent=2, ensure_ascii=False))
        else:
            if isinstance(res, list):
                print(f"Total frames: {len(res)}")
                for item in res:
                    print(f"[{item.get('origen')}] {item.get('frame_id')} -> {item.get('commit_sha')[:8]} | {item.get('resumen')}")
            else:
                print(json.dumps(res, indent=2, ensure_ascii=False))
        sys.exit(0)
    except Exception as e:
        if args.json:
            print(json.dumps({"status": "error", "error": str(e)}, indent=2, ensure_ascii=False), file=sys.stderr)
        else:
            print(f"error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
