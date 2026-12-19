"""pytest harness for the factory test-suite.

Every tests/test_*.py is a self-contained script (exit code 0 = pass), the same contract the git
pre-commit gate uses. This plugin turns each one into a pytest item that runs it in a subprocess with
its own private state directory (mode 0700), so no test can see or pollute another test's state or
the real one. (tests/test_benchmark_lab.py runs the nucleo/benchmark.py corpus.)

pyproject.toml sets python_files to a pattern nothing matches, so pytest never imports the scripts.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TIMEOUT = int(os.environ.get("FACTORY_TEST_TIMEOUT", "300"))


def _env(state):
    # Same isolation as hooks/pre-commit: no git-hook variables, no real factory configuration.
    quitar = {"GIT_INDEX_FILE", "GIT_DIR", "GIT_WORK_TREE", "GIT_PREFIX", "AURELIUS_VETO_FILE"}
    env = {k: v for k, v in os.environ.items() if k not in quitar and not k.startswith("FACTORY_")}
    env.update({
        "FACTORY_TEST": "1",
        "FACTORY_STATE_DIR": state,
        "FACTORY_STATE_ROOT": state,
        "AURELIUS_VETO_FILE": os.path.join(state, "veto.json"),
        "PYTHONDONTWRITEBYTECODE": "1",
    })
    return env


class ScriptItem(pytest.Item):
    def __init__(self, *, argv, **kw):
        super().__init__(**kw)
        self.argv = argv

    def runtest(self):
        with tempfile.TemporaryDirectory(prefix="factory-test-") as state:
            os.chmod(state, 0o700)
            r = subprocess.run(self.argv, cwd=ROOT, env=_env(state), capture_output=True,
                               text=True, timeout=TIMEOUT)
        if r.returncode != 0:
            raise ScriptFailed(r)

    def repr_failure(self, excinfo):
        if isinstance(excinfo.value, ScriptFailed):
            r = excinfo.value.r
            return f"exit {r.returncode}\n--- stdout ---\n{r.stdout[-4000:]}\n--- stderr ---\n{r.stderr[-4000:]}"
        return super().repr_failure(excinfo)

    def reportinfo(self):
        return self.path, 0, f"script: {self.name}"


class ScriptFailed(Exception):
    def __init__(self, r):
        super().__init__(r.returncode)
        self.r = r


class ScriptFile(pytest.File):
    def collect(self):
        yield ScriptItem.from_parent(self, name=self.path.stem, argv=[sys.executable, "-I", str(self.path)])


def pytest_collect_file(parent, file_path):
    if file_path.suffix == ".py" and file_path.parent == ROOT / "tests" and file_path.name.startswith("test_"):
        return ScriptFile.from_parent(parent, path=file_path)
    return None

