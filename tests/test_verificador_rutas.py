#!/usr/bin/env python3
"""Regresion E2E banco 2026-11-07: las Comprobacion: con ruta absoluta del repo se ejecutan contra el worktree, no contra main."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "nucleo"))
import verificador as v  # noqa: E402

CFG = {"repo_dir": "/srv/app/factory-banco"}
WT = "/srv/state/factory-banco/worktrees/x"


class T(unittest.TestCase):
    def test_cd_absoluto(self):
        self.assertEqual(v.en_worktree('cd /srv/app/factory-banco && true', CFG, WT), f"cd {WT} && true")

    def test_fichero_absoluto(self):
        self.assertEqual(v.en_worktree("test -f /srv/app/factory-banco/a.py", CFG, WT), f"test -f {WT}/a.py")

    def test_prefijo_parecido_no_se_toca(self):
        c = "ls /srv/app/factory-banco-otro"
        self.assertEqual(v.en_worktree(c, CFG, WT), c)

    def test_repo_raiz_no_se_toca(self):
        c = "ls /srv/x"
        self.assertEqual(v.en_worktree(c, {"repo_dir": "/"}, WT), c)


if __name__ == "__main__":
    unittest.main()
