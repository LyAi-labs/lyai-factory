#!/usr/bin/env python3
"""rutas · single source of truth for every filesystem location the factory uses.

Nothing in the factory may hard-code an absolute path: resolve it here. Every value can be
overridden with an environment variable, so the same tree runs from a git clone, a CI runner
or a server install.

| Variable                | Default                                                          |
|-------------------------|------------------------------------------------------------------|
| FACTORY_HOME            | the directory that contains nucleo/ (this repository)            |
| FACTORY_WORKSPACE       | parent of FACTORY_HOME (holds app/, wiki/ of a multi-repo setup) |
| FACTORY_APP_ROOT        | <FACTORY_WORKSPACE>/app                                          |
| FACTORY_WIKI_PAGES      | <FACTORY_WORKSPACE>/wiki/pages                                   |
| FACTORY_STATE_DIR       | $XDG_STATE_HOME/lyai-factory, else <FACTORY_HOME>/.factory-state |
|  (legacy alias)         | FACTORY_STATE_ROOT                                               |
| FACTORY_WORKTREES_DIR   | <FACTORY_STATE_DIR> (worktrees go in <dir>/<project>/worktrees)  |
| AURELIUS_VETO_FILE      | <FACTORY_STATE_DIR>/veto.json                                    |
| FACTORY_CHANNELS_DIR    | <FACTORY_STATE_DIR>/channels                                     |
| FACTORY_SECRETS_DIR     | <FACTORY_STATE_DIR>/secrets  (created 0700)                      |
| FACTORY_NOTIFY_CMD      | empty = notifications disabled                                   |
| FACTORY_PREVIEW_URL     | empty = no public preview links                                  |
| FACTORY_PUBLISH_DIR     | empty = nothing is published to a web root                       |
"""
import os
from pathlib import Path


def _env_path(name, default):
    v = os.environ.get(name, "").strip()
    return Path(v).expanduser() if v else Path(default)


FACTORY_HOME = _env_path("FACTORY_HOME", Path(__file__).resolve().parents[1])
WORKSPACE = _env_path("FACTORY_WORKSPACE", FACTORY_HOME.parent)
APP_ROOT = _env_path("FACTORY_APP_ROOT", WORKSPACE / "app")
WIKI_ROOT = _env_path("FACTORY_WIKI_ROOT", WORKSPACE / "wiki")
WIKI_PAGES = _env_path("FACTORY_WIKI_PAGES", WIKI_ROOT / "pages")


def _default_state():
    xdg = os.environ.get("XDG_STATE_HOME", "").strip()
    if xdg:
        return Path(xdg).expanduser() / "lyai-factory"
    return FACTORY_HOME / ".factory-state"


STATE_DIR = Path(
    os.environ.get("FACTORY_STATE_DIR", "").strip()
    or os.environ.get("FACTORY_STATE_ROOT", "").strip()
    or _default_state()
).expanduser()
WORKTREES_DIR = _env_path("FACTORY_WORKTREES_DIR", STATE_DIR)
CHANNELS_DIR = _env_path("FACTORY_CHANNELS_DIR", STATE_DIR / "channels")
SECRETS_DIR = _env_path("FACTORY_SECRETS_DIR", STATE_DIR / "secrets")
NOTIFY_CMD = os.environ.get("FACTORY_NOTIFY_CMD", "").strip()
PREVIEW_URL = os.environ.get("FACTORY_PREVIEW_URL", "").strip().rstrip("/")
PUBLISH_DIR = os.environ.get("FACTORY_PUBLISH_DIR", "").strip()
DOCS_DIR = FACTORY_HOME / "docs"
NUCLEO_DIR = FACTORY_HOME / "nucleo"


def veto_file():
    """Auditor veto file, read from the environment on every call (tests and runners change it at run time)."""
    return str(_env_path("AURELIUS_VETO_FILE", STATE_DIR / "veto.json"))


def worktrees_de(proyecto):
    """Worktree root for a project: <FACTORY_WORKTREES_DIR>/<project>/worktrees."""
    return WORKTREES_DIR / proyecto / "worktrees"


def dir_privado(p):
    """Create p (and parents) with mode 0700 and return it. Never use a fixed /tmp path (CWE-377)."""
    p = Path(p)
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(p, 0o700)
    except OSError:
        pass
    return p


def escribir_privado(ruta, texto):
    """Atomic write with mode 0600: temp file in the same directory + os.replace."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_name(f".{ruta.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf8") as f:
        f.write(texto)
    os.replace(tmp, ruta)
    return ruta


def notificar(texto, tag="FACTORY"):
    """Send a notification through FACTORY_NOTIFY_CMD (argv: <cmd> <text> --tag <tag>). No-op if unset."""
    if not NOTIFY_CMD or not os.access(NOTIFY_CMD, os.X_OK):
        return False
    import subprocess
    try:
        subprocess.run([NOTIFY_CMD, texto, "--tag", tag], capture_output=True, timeout=60, check=False)
        return True
    except (OSError, subprocess.SubprocessError):
        return False
