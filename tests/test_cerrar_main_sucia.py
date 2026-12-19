#!/usr/bin/env python3
"""cerrar.py con la main compartida sucia: los cambios ajenos que no tocan la tarea no bloquean
la fusión y quedan intactos; si tocan un fichero de la tarea, se niega y lo nombra."""
import importlib.util
import os
import subprocess
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("cerrar", os.path.join(RAIZ, "nucleo/cerrar.py"))
C = importlib.util.module_from_spec(spec)
sys.path.insert(0, os.path.join(RAIZ, "nucleo"))
spec.loader.exec_module(C)
C._verificar_pre_merge = lambda *a, **k: None


def sh(*a):
    return subprocess.run(a, text=True, capture_output=True, check=True).stdout.strip()


def preparar(d):
    repo = os.path.join(d, "repo")
    os.makedirs(repo)
    sh("git", "init", "-q", "-b", "main", repo)
    sh("git", "-C", repo, "config", "user.email", "t@l")
    sh("git", "-C", repo, "config", "user.name", "t")
    sh("git", "-C", repo, "config", "core.hooksPath", "/dev/null")
    for n in ("tarea.txt", "ajeno.txt"):
        open(os.path.join(repo, n), "w").write("v1\n")
    sh("git", "-C", repo, "add", ".")
    sh("git", "-C", repo, "commit", "-qm", "base")
    sh("git", "-C", repo, "checkout", "-qb", "listo/x")
    open(os.path.join(repo, "tarea.txt"), "w").write("v2\n")
    sh("git", "-C", repo, "commit", "-qam", "tarea")
    commit = sh("git", "-C", repo, "rev-parse", "HEAD")
    sh("git", "-C", repo, "checkout", "-q", "main")
    return repo, commit


def fusionar(repo, d, commit):
    state = os.path.join(d, "state")
    with C._lock_cierre(state):
        return C._cherry_pick_sin_lock(repo, state, "main", [commit], tag_suffix="t")


def test_ajenos_no_bloquean_y_se_conservan():
    with tempfile.TemporaryDirectory() as d:
        repo, commit = preparar(d)
        open(os.path.join(repo, "ajeno.txt"), "w").write("de otra sesion\n")
        open(os.path.join(repo, "nuevo.txt"), "w").write("staged\n")
        sh("git", "-C", repo, "add", "nuevo.txt")
        fusionar(repo, d, commit)
        assert open(os.path.join(repo, "tarea.txt")).read() == "v2\n"
        assert open(os.path.join(repo, "ajeno.txt")).read() == "de otra sesion\n"
        st = sh("git", "-C", repo, "status", "--porcelain")
        assert "M ajeno.txt" in st and "A  nuevo.txt" in st


def test_choque_con_fichero_de_la_tarea_se_niega():
    with tempfile.TemporaryDirectory() as d:
        repo, commit = preparar(d)
        open(os.path.join(repo, "tarea.txt"), "w").write("local\n")
        antes = sh("git", "-C", repo, "rev-parse", "main")
        try:
            fusionar(repo, d, commit)
            assert False, "debía negarse"
        except RuntimeError as e:
            assert "tarea.txt" in str(e)
        assert sh("git", "-C", repo, "rev-parse", "main") == antes
        assert open(os.path.join(repo, "tarea.txt")).read() == "local\n"


if __name__ == "__main__":
    test_ajenos_no_bloquean_y_se_conservan()
    test_choque_con_fichero_de_la_tarea_se_niega()
    print("ok")
