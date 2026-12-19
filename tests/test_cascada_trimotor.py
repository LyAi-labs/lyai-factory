#!/usr/bin/env python3
"""Pruebas deterministas de la cascada tri-motor gemini -> claude -> qwen (t-ca52093384)."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "nucleo"))
import explorar  # noqa: E402
import gateway_local  # noqa: E402
import orquestar  # noqa: E402
import router  # noqa: E402
import siguiente  # noqa: E402


class TestRouterTrimotor(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.cuotas = os.path.join(self.td.name, "cuotas.json")
        self.claude_cuota = os.path.join(self.td.name, "claude-cuota.json")
        self._env = {
            k: os.environ.get(k)
            for k in (
                "FACTORY_MOTOR",
                "FACTORY_MOTOR_CADENA",
                "FACTORY_CUOTAS_FILE",
                "FACTORY_CLAUDE_CUOTA_FILE",
                "FACTORY_LOCAL_CODER_MODEL",
                "FACTORY_AGY_MODEL",
            )
        }
        os.environ["FACTORY_CUOTAS_FILE"] = self.cuotas
        os.environ["FACTORY_CLAUDE_CUOTA_FILE"] = self.claude_cuota
        os.environ.pop("FACTORY_MOTOR", None)
        os.environ.pop("FACTORY_MOTOR_CADENA", None)
        os.environ.pop("FACTORY_AGY_MODEL", None)
        self._orig_which = router.shutil.which
        self._orig_gw = gateway_local.esta_disponible
        router.shutil.which = lambda cmd: f"/usr/bin/{cmd}" if cmd in ("agy", "claude") else None
        gateway_local.esta_disponible = lambda timeout=1.5: True

    def tearDown(self):
        router.shutil.which = self._orig_which
        gateway_local.esta_disponible = self._orig_gw
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.td.cleanup()

    def test_auto_ordena_gemini_claude_qwen_y_degrada(self):
        self.assertEqual(router.motor(), "gemini")
        self.assertEqual(router.cadena_motores(), ["gemini", "claude", "qwen"])
        for m in router.MODELOS_GEMINI_FALLBACK:
            router.marcar_modelo_sin_cuota(m)
        self.assertEqual(router.cadena_motores(), ["claude", "qwen"])
        self.assertEqual(router.motor(), "claude")
        router.marcar_claude_sin_cuota("session limit")
        self.assertEqual(router.cadena_motores(), ["qwen"])
        self.assertEqual(router.motor(), "qwen")

    def test_normaliza_local_y_modelo_qwen(self):
        os.environ["FACTORY_MOTOR"] = "local"
        self.assertEqual(router.motor(), "qwen")
        self.assertEqual(router.cadena_motores(), ["qwen"])
        self.assertEqual(router.modelo_qwen("builder"), "qwen2.5-coder:7b")
        os.environ["FACTORY_LOCAL_CODER_MODEL"] = "qwen2.5-coder:14b"
        self.assertEqual(router.modelo_qwen("builder"), "qwen2.5-coder:14b")


class TestEjecutarAgenteQwen(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.wt = os.path.join(self.td.name, "wt")
        os.makedirs(self.wt)
        with open(os.path.join(self.wt, "hola.txt"), "w", encoding="utf8") as f:
            f.write("contenido inicial\n")
        self._orig_urlopen = gateway_local.urllib.request.urlopen

    def tearDown(self):
        gateway_local.urllib.request.urlopen = self._orig_urlopen
        self.td.cleanup()

    def _mock_ollama(self, respuestas):
        payloads = []
        it = iter(respuestas)

        class _Resp:
            status = 200

            def __init__(self, body):
                self._raw = json.dumps(body).encode("utf8")

            def read(self):
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=0):
            payloads.append(json.loads(req.data.decode("utf8")))
            return _Resp(next(it))

        gateway_local.urllib.request.urlopen = fake_urlopen
        return payloads

    def test_bucle_tool_calls_nativo_y_think_false(self):
        payloads = self._mock_ollama([
            {"message": {"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "read_file", "arguments": {"path": "hola.txt"}}}
            ]}},
            {"message": {"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "write_file", "arguments": {"path": "nuevo.txt", "content": "ok\n"}}}
            ]}},
            {"message": {"role": "assistant", "content": json.dumps({"status": "hecho", "evidencia": ["nuevo.txt"]})}},
        ])
        rc, txt, trazas = gateway_local.ejecutar_agente_qwen("crea nuevo.txt", self.wt, solo_lectura=False)
        self.assertEqual(rc, 0)
        self.assertIn("hecho", txt)
        self.assertEqual(len(trazas), 2)
        self.assertFalse(payloads[0]["think"])
        self.assertEqual(payloads[0]["options"]["num_ctx"], 16384)
        with open(os.path.join(self.wt, "nuevo.txt"), encoding="utf8") as f:
            self.assertEqual(f.read(), "ok\n")

    def test_parser_respaldo_xml_y_json_en_content(self):
        self._mock_ollama([
            {"message": {"role": "assistant", "content": '<tool_call>{"name": "read_file", "arguments": {"path": "hola.txt"}}</tool_call>'}},
            {"message": {"role": "assistant", "content": '{"name": "write_file", "arguments": {"path": "respaldo.txt", "content": "via json"}}'}},
            {"message": {"role": "assistant", "content": "listo"}},
        ])
        rc, txt, trazas = gateway_local.ejecutar_agente_qwen("prueba fallback", self.wt, solo_lectura=False)
        self.assertEqual(rc, 0)
        self.assertEqual(txt, "listo")
        self.assertEqual(len(trazas), 2)
        self.assertTrue(os.path.exists(os.path.join(self.wt, "respaldo.txt")))

    def test_bloquea_escape_commonpath_y_solo_lectura(self):
        fuera = os.path.join(self.td.name, "secreto.txt")
        with open(fuera, "w", encoding="utf8") as f:
            f.write("NO_LEER")
        payloads = self._mock_ollama([
            {"message": {"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "read_file", "arguments": {"path": "../secreto.txt"}}}
            ]}},
            {"message": {"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "write_file", "arguments": {"path": "hola.txt", "content": "mutado"}}}
            ]}},
            {"message": {"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "bash", "arguments": {"command": "echo HACK > hola.txt"}}}
            ]}},
            {"message": {"role": "assistant", "content": "fin"}},
        ])
        rc, _, trazas = gateway_local.ejecutar_agente_qwen("intenta escapar", self.wt, solo_lectura=True)
        self.assertEqual(rc, 0)
        tool_names = [t["function"]["name"] for t in payloads[0]["tools"]]
        self.assertNotIn("bash", tool_names)
        self.assertNotIn("write_file", tool_names)
        self.assertFalse(trazas[0]["ok"])
        self.assertFalse(trazas[1]["ok"])
        self.assertFalse(trazas[2]["ok"])
        with open(os.path.join(self.wt, "hola.txt"), encoding="utf8") as f:
            self.assertEqual(f.read(), "contenido inicial\n")

    def test_bash_confinado_con_bwrap_y_bloqueado_sin_bwrap(self):
        fuera = os.path.join(self.td.name, "fuera_bwrap.txt")
        self._mock_ollama([
            {"message": {"role": "assistant", "content": "", "tool_calls": [
                {"function": {"name": "bash", "arguments": {"command": f"touch {fuera} && echo ok > dentro.txt"}}}
            ]}},
            {"message": {"role": "assistant", "content": "fin"}},
        ])
        rc, _, trazas = gateway_local.ejecutar_agente_qwen("prueba bwrap", self.wt, solo_lectura=False)
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.exists(fuera))
        self.assertTrue(trazas[0]["ok"])

        orig_which = gateway_local.shutil.which
        try:
            gateway_local.shutil.which = lambda _cmd: None
            self._mock_ollama([
                {"message": {"role": "assistant", "content": "", "tool_calls": [
                    {"function": {"name": "bash", "arguments": {"command": "echo no"}}}
                ]}},
                {"message": {"role": "assistant", "content": "fin"}},
            ])
            rc2, _, trazas2 = gateway_local.ejecutar_agente_qwen("sin bwrap", self.wt, solo_lectura=False)
            self.assertEqual(rc2, 0)
            self.assertFalse(trazas2[0]["ok"])
        finally:
            gateway_local.shutil.which = orig_which


class TestCascadaOrquestarTrimotor(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.cuotas = os.path.join(self.td.name, "cuotas.json")
        self.claude_cuota = os.path.join(self.td.name, "claude-cuota.json")
        self._env = {k: os.environ.get(k) for k in ("FACTORY_MOTOR", "FACTORY_CUOTAS_FILE", "FACTORY_CLAUDE_CUOTA_FILE", "FACTORY_FAKE")}
        os.environ["FACTORY_CUOTAS_FILE"] = self.cuotas
        os.environ["FACTORY_CLAUDE_CUOTA_FILE"] = self.claude_cuota
        os.environ["FACTORY_MOTOR"] = "auto"
        os.environ.pop("FACTORY_FAKE", None)
        self._orig_which = router.shutil.which
        self._orig_popen = orquestar.subprocess.Popen
        self._orig_agy = orquestar._ejecutar_agy
        self._orig_gw = (gateway_local.esta_disponible, gateway_local.ejecutar_agente_qwen, gateway_local.inferir_json)

    def tearDown(self):
        router.shutil.which = self._orig_which
        orquestar.subprocess.Popen = self._orig_popen
        orquestar._ejecutar_agy = self._orig_agy
        gateway_local.esta_disponible, gateway_local.ejecutar_agente_qwen, gateway_local.inferir_json = self._orig_gw
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.td.cleanup()

    def test_claude_session_limit_stdout_activa_pausa_y_cae_a_qwen(self):
        router.shutil.which = lambda cmd: f"/usr/bin/{cmd}" if cmd in ("claude",) else None
        gateway_local.esta_disponible = lambda timeout=1.5: True
        llamados_qwen = []

        def fake_qwen(prompt, wt, solo_lectura=False, modelo=None, timeout=600, max_pasos=24, extra_rw=()):
            llamados_qwen.append((solo_lectura, wt))
            return 0, json.dumps({"status": "hecho", "evidencia": ["commit abc"]}), []

        gateway_local.ejecutar_agente_qwen = fake_qwen

        class _FakeProc:
            returncode = 0
            stdin = io.StringIO()
            stdout = [json.dumps({"type": "result", "result": "You've hit your session limit · resets 8pm"}) + "\n"]

            def wait(self):
                return 0

            def kill(self):
                pass

        orquestar.subprocess.Popen = lambda *a, **k: _FakeProc()
        sal = os.path.join(self.td.name, "builder.json")
        rc = orquestar.agente("builder", "factory-builder", "implementa", self.td.name, sal, 30, "1")
        self.assertEqual(rc, 0)
        self.assertTrue(router.claude_en_pausa())
        self.assertEqual(len(llamados_qwen), 1)
        self.assertFalse(llamados_qwen[0][0])

    def test_siguiente_y_explorar_usan_cadena_motores(self):
        with open(os.path.join(RAIZ, "nucleo", "siguiente.py"), encoding="utf8") as f:
            self.assertIn("cadena_motores", f.read())
        with open(os.path.join(RAIZ, "nucleo", "explorar.py"), encoding="utf8") as f:
            self.assertIn("cadena_motores", f.read())
        self.assertTrue(callable(siguiente.main))
        self.assertTrue(callable(explorar.main))


if __name__ == "__main__":
    unittest.main()
