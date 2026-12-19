#!/usr/bin/env python3
"""Pruebas de las 4 mejoras de harness engineering (2026-11-26, inspiradas en harness2, $0):
1. entorno.py: SCRUB_ENV purga credenciales de subprocesos y conserva keep/extra.
2. harness_audit.py: presupuesto always-on, frontmatter/triggers de skills, refs rotas, py_compile y hooks JSON.
3. context_engine.py: filtro anti-envenenamiento (cue/lesson/evidence, confounded -> NO_ENTRY).
4. trazas.py + mejora_continua.py: separacion ortogonal INV vs DOM y renderizado de trayectorias.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nucleo"))

import context_engine  # noqa: E402
import entorno  # noqa: E402
import harness_audit  # noqa: E402
import mejora_continua  # noqa: E402
import trazas  # noqa: E402
import verificador  # noqa: E402


class TestEntornoScrub(unittest.TestCase):
    def test_purga_claves_sensibles_y_conserva_sistema(self):
        base = {
            "PATH": "/usr/bin:/bin",
            "HOME": "/home/dev",
            "FACTORY_WORKTREE": "/tmp/w",
            "GITHUB_TOKEN": "ghp_12345678901234567890",
            "GH_TOKEN": "ghp_abcdef",
            "OPENAI_API_KEY": "sk-12345",
            "ANTHROPIC_API_KEY": "sk-ant-12345",
            "GEMINI_API_KEY": "AIzaSyTest12345",
            "TELEGRAM_BOT_TOKEN": "999:token",
            "AWS_SECRET_ACCESS_KEY": "aws_sec",
            "DATABASE_URL": "postgresql://u:p@localhost/db",
            "SLACK_BOT_TOKEN": "xoxb-12345",
        }
        out = entorno.scrub_env(base, motor="claude", extra={"CI": "1"})
        for secreto in (
            "GITHUB_TOKEN", "GH_TOKEN", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
            "GEMINI_API_KEY", "TELEGRAM_BOT_TOKEN", "AWS_SECRET_ACCESS_KEY",
            "DATABASE_URL", "SLACK_BOT_TOKEN",
        ):
            self.assertNotIn(secreto, out)
        self.assertEqual(out["PATH"], "/usr/bin:/bin")
        self.assertEqual(out["FACTORY_WORKTREE"], "/tmp/w")
        self.assertEqual(out["CI"], "1")

    def test_keep_autoriza_clave_puntual(self):
        out = entorno.scrub_env({"GITHUB_TOKEN": "x", "OPENAI_API_KEY": "y"}, keep=("GITHUB_TOKEN",))
        self.assertIn("GITHUB_TOKEN", out)
        self.assertNotIn("OPENAI_API_KEY", out)

    def test_verificador_ejecutar_no_filtra_secretos(self):
        orig = os.environ.get("TELEGRAM_BOT_TOKEN")
        os.environ["TELEGRAM_BOT_TOKEN"] = "TEST_SECRETO_NO_FILTRAR_98765"
        try:
            with tempfile.TemporaryDirectory() as td:
                r = verificador.ejecutar(td, 'test -z "${TELEGRAM_BOT_TOKEN:-}"', "test")
                self.assertTrue(r["ok"], f"verificador filtro TELEGRAM_BOT_TOKEN: {r}")
        finally:
            if orig is None:
                os.environ.pop("TELEGRAM_BOT_TOKEN", None)
            else:
                os.environ["TELEGRAM_BOT_TOKEN"] = orig


class TestHarnessAudit(unittest.TestCase):
    def test_superficie_valida_e_invalida(self):
        with tempfile.TemporaryDirectory() as td:
            # Always-on compacto + skill valida + script valido + hook valido
            agents = os.path.join(td, "AGENTS.md")
            with open(agents, "w", encoding="utf8") as f:
                f.write("# Reglas\nUsa la skill `mi-flujo` cuando aplique.\n")
            sk = os.path.join(td, ".claude", "skills", "mi-flujo")
            os.makedirs(os.path.join(sk, "scripts"))
            with open(os.path.join(sk, "SKILL.md"), "w", encoding="utf8") as f:
                f.write("---\nname: mi-flujo\ndescription: workflow valido\n---\nEjecuta `python3 scripts/ok.py`.\n")
            with open(os.path.join(sk, "scripts", "ok.py"), "w", encoding="utf8") as f:
                f.write("x = 1 + 1\n")
            hook_bin = os.path.join(td, "hook.py")
            with open(hook_bin, "w", encoding="utf8") as f:
                f.write("import sys\n")
            os.makedirs(os.path.join(td, ".claude"), exist_ok=True)
            with open(os.path.join(td, ".claude", "settings.json"), "w", encoding="utf8") as f:
                f.write(
                    json.dumps({"hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": f"python3 {hook_bin}"}]}]}})
                )

            inf_ok = harness_audit.auditar_superficie(repo_dir=td, comprobar_triggers=True)
            self.assertTrue(inf_ok["ok"], f"esperaba ok: {inf_ok}")
            self.assertEqual(inf_ok["avisos"], [])
            self.assertEqual(inf_ok["skills"]["total"], 1)

            # Inyectar fallos: skill sin description + sin trigger + script roto + syntax error + hook ausente
            sk2 = os.path.join(td, ".claude", "skills", "rota")
            os.makedirs(os.path.join(sk2, "scripts"))
            with open(os.path.join(sk2, "SKILL.md"), "w", encoding="utf8") as f:
                f.write("---\nname: rota\n---\nEjecuta `python3 scripts/inexistente.py`.\n")
            with open(os.path.join(sk2, "scripts", "mal.py"), "w", encoding="utf8") as f:
                f.write("def roto(:\n")
            with open(os.path.join(td, ".claude", "settings.json"), "w", encoding="utf8") as f:
                f.write(
                    json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": f"python3 {td}/no_existe.py"}]}]}})
                )

            inf_bad = harness_audit.auditar_superficie(repo_dir=td, comprobar_triggers=True, tope_always_on=20)
            self.assertFalse(inf_bad["ok"])
            joined_err = "\n".join(inf_bad["errores"])
            self.assertIn("description:", joined_err)
            self.assertIn("inexistente.py", joined_err)
            self.assertIn("no compila", joined_err)
            self.assertIn("no_existe.py", joined_err)
            joined_av = "\n".join(inf_bad["avisos"])
            self.assertIn("presupuesto always-on excedido", joined_av)
            self.assertIn("skill `rota`", joined_av)
            self.assertIn("Auditoría determinista de harness", harness_audit.markdown(inf_bad))


class TestAntiEnvenenamiento(unittest.TestCase):
    def test_rechaza_confounded_generica_e_incompleta(self):
        r1 = context_engine.evaluar_experiencia({
            "cue": "al editar componentes",
            "lesson": "tocar 4 cosas a la vez",
            "evidence": "run 1",
            "verdict": "confounded",
        })
        self.assertFalse(r1["valida"])
        self.assertTrue(r1["no_entry"])

        r2 = context_engine.evaluar_experiencia({
            "cue": "al revisar codigo",
            "lesson": "tener mas cuidado",
            "evidence": "run 2",
            "verdict": "helped",
        })
        self.assertFalse(r2["valida"])

        r3 = context_engine.evaluar_experiencia({
            "cue": "cuando cambia esquema SQL",
            "lesson": "",
            "evidence": "run 3",
            "verdict": "helped",
        })
        self.assertFalse(r3["valida"])

    def test_registrar_y_leer_excluye_confounded(self):
        with tempfile.TemporaryDirectory() as td:
            res_bad = context_engine.registrar_experiencia(
                td, "proj", "t-bad",
                {"cue": "en deploy", "lesson": "reiniciar todo siempre", "evidence": "sin contraste", "verdict": "confounded"},
            )
            self.assertFalse(res_bad["guardado"])
            self.assertTrue(res_bad["no_entry"])
            self.assertFalse(os.path.exists(os.path.join(td, "aprendizaje.jsonl")))

            res_ok = context_engine.registrar_experiencia(
                td, "proj", "t-ok",
                {
                    "cue": "al añadir endpoint POST en backend",
                    "lesson": "ejecutar pytest sobre rutas de autenticacion antes de aprobar",
                    "evidence": "run 7 vs base: 2 fallos 401 cazados antes de revision",
                    "verdict": "helped",
                },
                diff_txt="diff --git a/backend/routes.py b/backend/routes.py\n",
            )
            self.assertTrue(res_ok["guardado"])
            self.assertEqual(res_ok["entrada"]["dimension"], "INV")

            # Inyectar a mano una entrada confounded en el fichero y comprobar que se ignora al leer
            with open(os.path.join(td, "aprendizaje.jsonl"), "a", encoding="utf8") as f:
                f.write(json.dumps({
                    "ts": "2026-11-26T00:00:00Z", "project_id": "proj", "task_id": "t-poison",
                    "origen": "rev", "ficheros": ["backend/routes.py"], "verdict": "confounded",
                    "lecciones": ["VENENO_CONFOUNDED"],
                }) + "\n")

            leidas = context_engine.leer_aprendizaje_continuo(td, ficheros_objetivo=["backend/routes.py"])
            self.assertEqual(len(leidas), 1)
            self.assertIn("al añadir endpoint POST", leidas[0])
            self.assertNotIn("VENENO_CONFOUNDED", " ".join(leidas))


class TestInvVsDom(unittest.TestCase):
    def test_clasificacion_inv_y_dom_en_mejora_continua(self):
        pats = [
            {"tipo": "test", "titulo": "Añadir prueba de salvaguarda: hook roto", "repeticiones": 4, "detalle": "verificador"},
            {"tipo": "regla", "titulo": "Regla propuesta: los precios de forfait llevan IVA incluido", "repeticiones": 3, "detalle": "negocio"},
            {"tipo": "tarea", "dimension": "INV", "titulo": "Herramienta Bash falla a menudo", "repeticiones": 5, "detalle": "is_error"},
        ]
        props = mejora_continua.generar_propuestas(pats)
        self.assertEqual(len(props), 3)
        by_t = {p["titulo"]: p for p in props}
        self.assertEqual(by_t["Añadir prueba de salvaguarda: hook roto"]["dimension"], "INV")
        self.assertEqual(by_t["Añadir prueba de salvaguarda: hook roto"]["destino_sugerido"], "harness_factoria")
        self.assertEqual(by_t["Regla propuesta: los precios de forfait llevan IVA incluido"]["dimension"], "DOM")
        self.assertEqual(by_t["Regla propuesta: los precios de forfait llevan IVA incluido"]["destino_sugerido"], "skill_o_claude_proyecto")
        self.assertEqual(by_t["Herramienta Bash falla a menudo"]["dimension"], "INV")
        self.assertTrue(all(p["auto_aplicar"] is False for p in props))

    def test_trazas_renderizar_trayectoria_y_dimension_inv(self):
        with tempfile.TemporaryDirectory() as td:
            s_path = os.path.join(td, "ses.jsonl")
            evs = [
                {"message": {"content": [
                    {"type": "tool_use", "id": "1", "name": "Bash", "input": {"command": "pytest -q"}},
                    {"type": "tool_result", "tool_use_id": "1", "is_error": True, "content": "FAIL token ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123"},
                ]}}
            ]
            with open(s_path, "w", encoding="utf8") as f:
                for e in evs:
                    f.write(json.dumps(e) + "\n")
            txt = trazas.renderizar_trayectoria(s_path)
            self.assertIn("[ACTION] Bash(", txt)
            self.assertIn("[OBSERVATION ERROR]", txt)
            self.assertNotIn("ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123", txt)


if __name__ == "__main__":
    unittest.main()
