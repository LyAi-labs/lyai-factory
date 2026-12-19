#!/usr/bin/env python3
"""test_git_resilience · Valida la creación de checkpoint tags y el hook server-side pre-receive."""
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NUCLEO = os.path.join(ROOT, "nucleo")
HOOK = os.path.join(NUCLEO, "hooks", "pre-receive.sh")


class TestGitResilience(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="test-git-resilience-")
        self.repo = os.path.join(self.tmp_dir, "repo")
        subprocess.run(["git", "init", "-q", "-b", "main", self.repo], check=True)
        subprocess.run(["git", "-C", self.repo, "config", "user.email", "test@example.com"], check=True)
        subprocess.run(["git", "-C", self.repo, "config", "user.name", "LyAi Tester"], check=True)

        # Commit inicial
        with open(os.path.join(self.repo, "README.md"), "w") as f:
            f.write("# Repo Test\n")
        subprocess.run(["git", "-C", self.repo, "add", "README.md"], check=True)
        subprocess.run(["git", "-C", self.repo, "commit", "-q", "-m", "chore: commit inicial"], check=True)

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_pre_receive_hook_valida_trazabilidad(self):
        self.assertTrue(os.path.isfile(HOOK), "pre-receive.sh debe existir")

        # Rama con commit anonimo (sin #TASK ni formato convencional)
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-b", "task/anonima"], check=True)
        with open(os.path.join(self.repo, "f1.txt"), "w") as f:
            f.write("cambio anonimo\n")
        subprocess.run(["git", "-C", self.repo, "add", "f1.txt"], check=True)
        subprocess.run(["git", "-C", self.repo, "commit", "-q", "-m", "cambio sin id"], check=True)

        sha_main = subprocess.check_output(["git", "-C", self.repo, "rev-parse", "main"], text=True).strip()
        sha_bad = subprocess.check_output(["git", "-C", self.repo, "rev-parse", "task/anonima"], text=True).strip()

        # Probar hook con commit invalido
        stdin_input = f"{sha_main} {sha_bad} refs/heads/task/anonima\n"
        proc = subprocess.run(["bash", HOOK], cwd=self.repo, input=stdin_input, capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0, "pre-receive debe rechazar commit anonimo")
        self.assertIn("no incluye trazabilidad", proc.stderr)

        # Rama con commit valido (#TASK-123)
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-b", "task/valida", "main"], check=True)
        with open(os.path.join(self.repo, "f2.txt"), "w") as f:
            f.write("cambio valido\n")
        subprocess.run(["git", "-C", self.repo, "add", "f2.txt"], check=True)
        subprocess.run(["git", "-C", self.repo, "commit", "-q", "-m", "feat(nucleo): #TASK-123 cambio formal"], check=True)

        sha_good = subprocess.check_output(["git", "-C", self.repo, "rev-parse", "task/valida"], text=True).strip()
        stdin_good = f"{sha_main} {sha_good} refs/heads/task/valida\n"
        proc_good = subprocess.run(["bash", HOOK], cwd=self.repo, input=stdin_good, capture_output=True, text=True)
        self.assertEqual(proc_good.returncode, 0, f"pre-receive debe aceptar commit formal: {proc_good.stderr}")

    def test_checkpoint_tag_creacion(self):
        # Crear rama y commit
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-b", "task/feature-1", "main"], check=True)
        with open(os.path.join(self.repo, "feat.txt"), "w") as f:
            f.write("feature\n")
        subprocess.run(["git", "-C", self.repo, "add", "feat.txt"], check=True)
        subprocess.run(["git", "-C", self.repo, "commit", "-q", "-m", "feat: #TASK-feat-1"], check=True)
        c_sha = subprocess.check_output(["git", "-C", self.repo, "rev-parse", "HEAD"], text=True).strip()

        # Volver a main y probar _cherry_pick_en_principal
        import sys
        sys.path.insert(0, NUCLEO)
        import cerrar

        state_dir = os.path.join(self.tmp_dir, "state")
        os.makedirs(state_dir, exist_ok=True)

        sha_antes = subprocess.check_output(["git", "-C", self.repo, "rev-parse", "main"], text=True).strip()
        sha_fin, tag = cerrar._cherry_pick_en_principal(self.repo, state_dir, "main", [c_sha], tag_suffix="test1")

        self.assertEqual(tag, "checkpoint-pre-test1")
        # El tag debe existir y apuntar a sha_antes
        tag_sha = subprocess.check_output(["git", "-C", self.repo, "rev-parse", tag], text=True).strip()
        self.assertEqual(tag_sha, sha_antes, "El checkpoint tag debe apuntar al estado de main previo al merge")


if __name__ == "__main__":
    unittest.main()
