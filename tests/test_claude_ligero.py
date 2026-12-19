#!/usr/bin/env python3
"""Pruebas deterministas del arranque ligero, aislamiento de cuota 5h y preservación de hooks en Claude."""
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "nucleo"))
import orquestar  # noqa: E402
import revisor_gemini  # noqa: E402
import router  # noqa: E402


class TestClaudeLigeroRouter(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.cuota_file = os.path.join(self.td.name, "claude-cuota.json")
        self._env = {
            k: os.environ.get(k)
            for k in ("FACTORY_CLAUDE_CUOTA_FILE", "FACTORY_SIN_CLAUDE", "FACTORY_CLAUDE_OPUS", "FACTORY_MOTOR")
        }
        os.environ["FACTORY_CLAUDE_CUOTA_FILE"] = self.cuota_file
        os.environ.pop("FACTORY_SIN_CLAUDE", None)
        os.environ.pop("FACTORY_CLAUDE_OPUS", None)

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.td.cleanup()

    def test_pausa_cuota_5_horas_y_opt_out(self):
        self.assertEqual(router.PAUSA_CUOTA_S, 18000)
        with mock.patch.object(router.shutil, "which", return_value="/usr/bin/claude"):
            self.assertTrue(router.motor_disponible("claude"))
            os.environ["FACTORY_SIN_CLAUDE"] = "1"
            self.assertFalse(router.motor_disponible("claude"))
            os.environ.pop("FACTORY_SIN_CLAUDE", None)
            self.assertTrue(router.motor_disponible("claude"))

    def test_agente_json_doc_preserva_hooks_y_usa_sonnet_en_ftd(self):
        doc_b, body_b = router.agente_json_doc("factory-builder", carril="FTD", riesgo="codigo")
        self.assertEqual(doc_b["model"], "claude-sonnet-5-5")
        self.assertEqual(doc_b["maxTurns"], 25)
        self.assertIn("solo-worktree.py", json.dumps(doc_b))
        self.assertTrue(body_b)

        doc_r, _ = router.agente_json_doc("factory-rev-codigo", carril="FTD", riesgo="codigo")
        self.assertEqual(doc_r["model"], "claude-sonnet-5-5")
        self.assertEqual(doc_r["maxTurns"], 15)
        self.assertIn("solo-lectura-bash.py", json.dumps(doc_r))

        for ag in ("factory-approver", "factory-builder", "factory-coherencia", "factory-explorador",
                   "factory-rev-codigo", "factory-rev-ui", "factory-spec-writer"):
            doc, _ = router.agente_json_doc(ag, carril="FTD", riesgo="codigo")
            self.assertEqual(doc["model"], "claude-sonnet-5-5", ag)
            self.assertIn("hooks", doc, ag)

    def test_agente_json_doc_sube_a_opus_solo_en_sdd_sensible_o_env(self):
        doc_sdd, _ = router.agente_json_doc("factory-builder", carril="SDD", riesgo="datos")
        self.assertEqual(doc_sdd["model"], "claude-opus-5-5")
        self.assertEqual(doc_sdd["maxTurns"], 40)

        os.environ["FACTORY_CLAUDE_OPUS"] = "1"
        doc_env, _ = router.agente_json_doc("factory-builder", carril="FTD", riesgo="codigo")
        self.assertEqual(doc_env["model"], "claude-opus-5-5")

    def test_cmd_claude_ligero_flags_y_sin_bare(self):
        cmd_rev = router.cmd_claude_ligero(nombre="factory-rev-codigo", rol="revisor")
        self.assertNotIn("--bare", cmd_rev)
        self.assertNotIn("--safe-mode", cmd_rev)
        self.assertIn("--setting-sources", cmd_rev)
        self.assertEqual(cmd_rev[cmd_rev.index("--setting-sources") + 1], "")
        self.assertIn("--disable-slash-commands", cmd_rev)
        self.assertIn("--strict-mcp-config", cmd_rev)
        self.assertIn("--no-session-persistence", cmd_rev)
        self.assertEqual(cmd_rev[cmd_rev.index("--effort") + 1], "low")
        self.assertEqual(cmd_rev[cmd_rev.index("--model") + 1], "claude-sonnet-5-5")
        agents_payload = json.loads(cmd_rev[cmd_rev.index("--agents") + 1])
        self.assertIn("factory-rev-codigo", agents_payload)
        self.assertIn("solo-lectura-bash.py", json.dumps(agents_payload))

        cmd_bld = router.cmd_claude_ligero(nombre="factory-builder", rol="builder")
        self.assertNotIn("--bare", cmd_bld)
        self.assertNotIn("--no-session-persistence", cmd_bld)
        self.assertNotIn("--safe-mode", cmd_bld)
        self.assertIn("--agents", cmd_bld)


class TestInvocacionesClaudeEnNucleo(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.cuota_file = os.path.join(self.td.name, "claude-cuota.json")
        self._env = {k: os.environ.get(k) for k in ("FACTORY_CLAUDE_CUOTA_FILE",)}
        os.environ["FACTORY_CLAUDE_CUOTA_FILE"] = self.cuota_file

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.td.cleanup()

    def test_ningun_invocador_hardcodea_claude_cli(self):
        for mod_rel in ("nucleo/orquestar.py", "nucleo/siguiente.py", "nucleo/explorar.py", "nucleo/revisor_gemini.py"):
            with open(os.path.join(RAIZ, mod_rel), encoding="utf8") as f:
                txt = f.read()
            self.assertIn("cmd_claude_ligero", txt, mod_rel)
            self.assertNotIn('["claude", "-p"', txt, mod_rel)

    def test_agy_una_vez_y_ejecutar_claude_usan_flags_ligeros(self):
        capturas = []

        class _ProcRun:
            returncode = 0
            stdout = json.dumps({"result": "ok", "total_cost_usd": 0.01})
            stderr = ""

        def fake_run(cmd, **kw):
            capturas.append(cmd)
            return _ProcRun()

        with mock.patch.object(orquestar.subprocess, "run", side_effect=fake_run):
            rc, txt, _ = orquestar.agy_una_vez("explorador", "factory-explorador", "hola", self.td.name, 30, motores=["claude"])
        self.assertEqual((rc, txt), (0, "ok"))
        self.assertIn("--strict-mcp-config", capturas[0])
        self.assertIn("--no-session-persistence", capturas[0])
        self.assertNotIn("--bare", capturas[0])

        popen_cmds = []

        class _FakePopen:
            returncode = 0
            stdin = io.StringIO()
            stdout = [json.dumps({"type": "result", "result": '{"status":"hecho"}', "total_cost_usd": 0.02}) + "\n"]

            def wait(self):
                return 0

            def kill(self):
                pass

        def fake_popen(cmd, **kw):
            popen_cmds.append(cmd)
            return _FakePopen()

        sal = os.path.join(self.td.name, "r1-builder.json")
        with mock.patch.object(orquestar.subprocess, "Popen", side_effect=fake_popen):
            rc2 = orquestar._ejecutar_claude("builder", "factory-builder", "hola", self.td.name, sal, 30, "1.0")
        self.assertEqual(rc2, 0)
        self.assertIn("--setting-sources", popen_cmds[0])
        self.assertIn("--agents", popen_cmds[0])
        self.assertEqual(popen_cmds[0][popen_cmds[0].index("--model") + 1], "claude-sonnet-5-5")
        self.assertNotIn("--bare", popen_cmds[0])

    def test_revisor_gemini_claude_detecta_cuota_y_pausa(self):
        cmds = []

        class _QuotaProc:
            returncode = 1
            stdout = ""
            stderr = "Error: Credit balance is too low / session limit reached"

        def fake_run(cmd, **kw):
            cmds.append(cmd)
            return _QuotaProc()

        with mock.patch("subprocess.run", side_effect=fake_run):
            with self.assertRaisesRegex(RuntimeError, "cuota"):
                revisor_gemini._claude("revisa", [])

        self.assertTrue(router.claude_en_pausa())
        self.assertIn("--safe-mode", cmds[0])
        self.assertIn("--strict-mcp-config", cmds[0])
        self.assertIn("--no-session-persistence", cmds[0])
        self.assertNotIn("--bare", cmds[0])


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=1).result
    sys.exit(0 if r.wasSuccessful() else 1)
