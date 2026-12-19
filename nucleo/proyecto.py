#!/usr/bin/env python3
"""proyecto · carga la ficha .factory/proyecto.json y resuelve rutas de estado, specs y docs sin nombres fijos."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import glob
import json
import os
import re
import subprocess

STATE_ROOT = str(R.STATE_DIR)
WIKI_PAGES = str(R.WIKI_PAGES)
APP_ROOT = str(R.APP_ROOT)
NUCLEO_DIR = os.path.dirname(os.path.abspath(__file__))


def docs_dir():
    """Busca docs/ junto a nucleo/ (en lyai-factory o en <proyecto>/.factory/docs)."""
    for cand in (
        os.path.join(os.path.dirname(NUCLEO_DIR), "docs"),
        os.path.join(os.path.dirname(NUCLEO_DIR), "docs", "factory"),
        str(R.DOCS_DIR),
    ):
        if os.path.isdir(cand):
            return cand
    return os.path.join(os.path.dirname(NUCLEO_DIR), "docs")


def buscar_ficha(slug_o_ruta=None):
    """Devuelve la ruta a .factory/proyecto.json si existe."""
    if slug_o_ruta:
        if os.path.isfile(slug_o_ruta):
            return slug_o_ruta
        for cand in (
            os.path.join(slug_o_ruta, ".factory", "proyecto.json"),
            os.path.join(APP_ROOT, slug_o_ruta, ".factory", "proyecto.json"),
        ):
            if cand and os.path.isfile(cand):
                return cand
        return None

    env_proj = os.environ.get("FACTORY_PROJECT") or os.environ.get("FACTORY_REPO")
    if env_proj:
        for cand in (
            os.path.join(env_proj, ".factory", "proyecto.json"),
            os.path.join(APP_ROOT, env_proj, ".factory", "proyecto.json"),
        ):
            if cand and os.path.isfile(cand):
                return cand

    # Si este script corre desde <proyecto>/.factory/nucleo/
    en_proyecto = os.path.join(os.path.dirname(NUCLEO_DIR), "proyecto.json")
    if os.path.isfile(en_proyecto):
        return en_proyecto
    en_cwd = os.path.join(os.getcwd(), ".factory", "proyecto.json")
    if os.path.isfile(en_cwd):
        return en_cwd
    return None


def cargar(slug_o_ruta=None):
    """Devuelve el diccionario de configuracion del proyecto con valores por defecto."""
    ficha = buscar_ficha(slug_o_ruta)
    datos = {}
    if ficha:
        try:
            with open(ficha, encoding="utf8") as f:
                datos = json.load(f)
        except (OSError, ValueError):
            datos = {}
    slug = datos.get("slug") or (os.path.basename(str(slug_o_ruta).rstrip("/")) if slug_o_ruta else os.environ.get("FACTORY_PROJECT", "default"))
    repo_dir = datos.get("repo_dir") or os.environ.get("FACTORY_REPO")
    if not repo_dir:
        if ficha:
            repo_dir = os.path.dirname(os.path.dirname(os.path.abspath(ficha)))
        else:
            repo_dir = os.path.dirname(os.path.dirname(NUCLEO_DIR))
    if "FACTORY_STATE" in os.environ:
        state_dir = os.environ["FACTORY_STATE"]
    elif datos.get("state_dir"):
        state_dir = datos["state_dir"]
    elif slug and slug != "default":
        state_dir = os.path.join(STATE_ROOT, slug)
    else:
        state_dir = STATE_ROOT
    specs_dir = os.environ.get("FACTORY_SPECS_DIR") or datos.get("specs_dir") or os.path.join(WIKI_PAGES, slug, "factory", "specs")
    topes = datos.get("topes_usd") or {}
    repo = datos.get("repo") or datos.get("github") or os.environ.get("FACTORY_GITHUB_REPO", "")
    if not repo and repo_dir and os.path.isdir(repo_dir):
        try:
            r = subprocess.run(["git", "-C", repo_dir, "config", "--get", "remote.origin.url"], capture_output=True, text=True)
            url = r.stdout.strip()
            m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", url)
            if m:
                repo = m.group(1)
        except Exception:
            pass
    return {
        "slug": slug,
        "nombre": datos.get("nombre") or slug,
        "repo": repo,
        "github": repo,
        "repo_dir": repo_dir,
        "rama_principal": datos.get("rama_principal") or "main",
        "state_dir": state_dir,
        "specs_dir": specs_dir,
        "vivo_dir": os.environ.get("FACTORY_VIVO_DIR") or datos.get("vivo_dir"),
        "profundidad": datos.get("profundidad") or "completa",
        "modo_autonomia": os.environ.get("FACTORY_AUTONOMIA") or datos.get("modo_autonomia") or "supervisado",
        "topes_usd": {
            "dia_proyecto": float(os.environ.get("FACTORY_TOPE_DIA", topes.get("dia_proyecto", 100.0))),
            "dia_total": float(os.environ.get("FACTORY_TOPE_TOTAL", topes.get("dia_total", 100.0))),
            "paso_builder": str(topes.get("paso_builder", "3")),
            "paso_revisor": str(topes.get("paso_revisor", "0.5")),
        },
        "fuentes_entrada": datos.get("fuentes_entrada") or {"dependabot": True, "loki_containers": []},
        "pruebas": datos.get("pruebas") or {"comandos": []},
        "despliegue": datos.get("despliegue") or {"modo": "a mano"},
        "riesgo": datos.get("riesgo") or {"sensible": [], "siempre_4": []},
        "protegidas": datos.get("protegidas"),
        "evidencia": datos.get("evidencia") or {},
    }


def listar_proyectos():
    """Descubre todos los proyectos con ficha .factory/proyecto.json mas el estado raiz si existe."""
    out = []
    vistos = set()
    slugs = set()
    for ficha in sorted(glob.glob(os.path.join(APP_ROOT, "*", ".factory", "proyecto.json"))):
        cfg = cargar(ficha)
        rp = os.path.realpath(cfg["state_dir"])
        if cfg["slug"] not in slugs and rp not in vistos:
            slugs.add(cfg["slug"])
            vistos.add(rp)
            out.append(cfg)
    for d in sorted(glob.glob(os.path.join(STATE_ROOT, "*"))):
        if os.path.isdir(d) and os.path.basename(d) not in ("runs", "worktrees", "casos", "exploraciones"):
            rp = os.path.realpath(d)
            if rp not in vistos:
                cfg = cargar(os.path.basename(d))
                if cfg["slug"] not in slugs and rp not in vistos:
                    slugs.add(cfg["slug"])
                    vistos.add(rp)
                    out.append(cfg)
    if os.path.exists(os.path.join(STATE_ROOT, "inbox.json")) or os.path.isdir(os.path.join(STATE_ROOT, "runs")):
        rp = os.path.realpath(STATE_ROOT)
        if rp not in vistos and "default" not in slugs:
            cfg = cargar(None)
            cfg["slug"] = "default"
            cfg["state_dir"] = STATE_ROOT
            slugs.add("default")
            vistos.add(rp)
            out.append(cfg)
    return out


def dirs_node_modules(repo, cfg=None):
    """node_modules que un worktree necesita (git worktree no trae lo ignorado): raiz, cada subcarpeta de primer nivel
    que los tenga y los que liste la ficha en pruebas.node_dirs. Antes era una lista fija y frontend-v3 se quedaba fuera."""
    out = ["node_modules"]
    try:
        out += sorted(os.path.join(d, "node_modules") for d in os.listdir(repo)
                      if not d.startswith(".") and os.path.isdir(os.path.join(repo, d, "node_modules")))
    except OSError:
        pass
    out += [os.path.join(d, "node_modules") for d in ((cfg or {}).get("pruebas") or {}).get("node_dirs") or []]
    return list(dict.fromkeys(out))


def preparar_node_modules(repo, wt, cfg=None):
    """Copia por enlaces duros (cp -al) los node_modules del repo al worktree. No enlace simbolico: con node_modules
    enlazado, Metro resuelve la ruta real al repo principal (run 20261105-172415). La cache se separa del repo."""
    import shutil
    import subprocess
    for nm_rel in dirs_node_modules(repo, cfg):
        src, dst = os.path.join(repo, nm_rel), os.path.join(wt, nm_rel)
        if os.path.isdir(src) and not os.path.exists(dst) and os.path.isdir(os.path.dirname(dst)):
            if subprocess.run(["cp", "-al", src, dst], capture_output=True).returncode:
                try:
                    os.symlink(src, dst)
                except OSError:
                    pass
            else:
                shutil.rmtree(os.path.join(dst, ".cache"), ignore_errors=True)
