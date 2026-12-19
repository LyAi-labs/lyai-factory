#!/usr/bin/env python3
"""Verifica que hooks/pre-commit solo difiere tests en ramas factory/* dentro de bwrap (mantiene benchmark y gate completo en host)."""

import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "hooks", "pre-commit")
CODIGO_SH = os.path.join(ROOT, "hooks", "_codigo.sh")


def _clean_env(extra=None):
    env = dict(os.environ)
    for k in ("GIT_INDEX_FILE", "GIT_DIR", "GIT_WORK_TREE", "GIT_PREFIX", "FACTORY_WORKTREE"):
        env.pop(k, None)
    if extra:
        env.update(extra)
    return env


def _git(repo, *args, env=None):
    return subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True,
        text=True,
        env=env or _clean_env(),
    )


class TestPreCommitEximeFactory(unittest.TestCase):
    def _init_repo(self, td, branch="main", test_body="import sys; sys.exit(0)", bench_failed=0):
        repo = os.path.join(td, "repo")
        os.makedirs(os.path.join(repo, "tests"), exist_ok=True)
        os.makedirs(os.path.join(repo, "nucleo"), exist_ok=True)
        os.makedirs(os.path.join(repo, "docs"), exist_ok=True)
        os.makedirs(os.path.join(repo, "hooks"), exist_ok=True)

        shutil.copy2(HOOK, os.path.join(repo, "hooks", "pre-commit"))
        shutil.copy2(CODIGO_SH, os.path.join(repo, "hooks", "_codigo.sh"))
        os.chmod(os.path.join(repo, "hooks", "pre-commit"), 0o755)
        os.chmod(os.path.join(repo, "hooks", "_codigo.sh"), 0o755)

        assert _git(repo, "init", "-q", "-b", "main").returncode == 0
        assert _git(repo, "config", "user.email", "test@lyai.local").returncode == 0
        assert _git(repo, "config", "user.name", "Test").returncode == 0

        with open(os.path.join(repo, "tests", "test_dummy.py"), "w", encoding="utf8") as f:
            f.write(test_body + "\n")
        with open(os.path.join(repo, "nucleo", "benchmark.py"), "w", encoding="utf8") as f:
            f.write(f'import json; print(json.dumps({{"failed": {bench_failed}}}))\n')
        assert _git(repo, "add", ".").returncode == 0
        assert _git(repo, "commit", "-q", "--no-verify", "-m", "base").returncode == 0

        if branch != "main":
            assert _git(repo, "checkout", "-q", "-b", branch).returncode == 0
        return repo

    def _stage_code(self, repo, rel="nucleo/algo.py", body="X = 1\n"):
        full = os.path.join(repo, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf8") as f:
            f.write(body)
        assert _git(repo, "add", rel).returncode == 0

    def test_host_factory_y_ramas_similares_mantienen_gate_completo(self):
        for rama in ("factory/host-sin-sandbox", "xfactory/algo", "factory", "feature/factory/x"):
            with self.subTest(rama=rama), tempfile.TemporaryDirectory() as td:
                repo = self._init_repo(td, rama, test_body="import sys; sys.exit(1)")
                self._stage_code(repo)
                env = _clean_env({"FACTORY_WORKTREE": repo})
                r = subprocess.run(["bash", "hooks/pre-commit"], cwd=repo, capture_output=True, text=True, env=env)
                self.assertNotEqual(r.returncode, 0, f"En host debe bloquear aunque rama={rama}")
                self.assertIn("Commit bloqueado", r.stdout + r.stderr)

    def test_head_desacoplado_mantiene_gate(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_repo(td, "main", test_body="import sys; sys.exit(1)")
            assert _git(repo, "checkout", "-q", "--detach").returncode == 0
            self._stage_code(repo)
            r = subprocess.run(["bash", "hooks/pre-commit"], cwd=repo, capture_output=True, text=True, env=_clean_env())
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("Commit bloqueado", r.stdout + r.stderr)

    @unittest.skipUnless(shutil.which("bwrap"), "requiere bwrap")
    def test_bwrap_factory_worktree_pasa_con_benchmark_ok_y_falla_si_benchmark_roto(self):
        # Si ya estamos dentro de un bwrap con unshare-pid, solo validamos si bwrap anidado funciona en este entorno
        probe = subprocess.run(
            ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "true"],
            capture_output=True,
        )
        if probe.returncode != 0:
            self.skipTest("bwrap anidado no disponible en este contenedor")

        for bench_failed, expect_ok in ((0, True), (1, False)):
            with self.subTest(bench_failed=bench_failed), tempfile.TemporaryDirectory() as td:
                repo = self._init_repo(td, "main", test_body="import sys; sys.exit(1)", bench_failed=bench_failed)
                wt = os.path.join(td, "wt")
                assert _git(repo, "worktree", "add", "-q", "-b", "factory/bwrap-demo", wt, "HEAD").returncode == 0
                self._stage_code(wt)
                cmd = [
                    "bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
                    "--ro-bind", td, td,
                    "--bind", os.path.join(repo, ".git"), os.path.join(repo, ".git"),
                    "--bind", wt, wt,
                    "--unshare-pid", "--die-with-parent",
                    "bash", os.path.join(wt, "hooks", "pre-commit"),
                ]
                r = subprocess.run(cmd, cwd=wt, capture_output=True, text=True, env=_clean_env({"FACTORY_WORKTREE": wt}))
                if expect_ok:
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                    self.assertIn("benchmark OK (bwrap)", r.stdout + r.stderr)
                else:
                    self.assertNotEqual(r.returncode, 0)
                    self.assertIn("Falla: benchmark", r.stdout + r.stderr)

    def test_rama_alt_y_no_codigo_en_host(self):
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_repo(td, "alt/demo", test_body="print('ok')", bench_failed=0)
            self._stage_code(repo)
            r = subprocess.run(["bash", "hooks/pre-commit"], cwd=repo, capture_output=True, text=True, env=_clean_env())
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("benchmark OK", r.stdout + r.stderr)

        with tempfile.TemporaryDirectory() as td:
            repo = self._init_repo(td, "main", test_body="import sys; sys.exit(1)")
            with open(os.path.join(repo, "docs", "nota.md"), "w", encoding="utf8") as f:
                f.write("# nota\n")
            assert _git(repo, "add", "docs/nota.md").returncode == 0
            r = subprocess.run(["bash", "hooks/pre-commit"], cwd=repo, capture_output=True, text=True, env=_clean_env())
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
