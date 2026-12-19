#!/usr/bin/env python3
"""Prueba de integración del contrato con Aurelius."""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nucleo"))
import aurelius_contract


class TestAureliusContract(unittest.TestCase):
    def test_01_formato_aur_065(self):
        msg = aurelius_contract.formatear_mensaje_aurelius(
            rol="seguridad",
            prioridad="urgent",
            slug_proyecto="lyai-ski",
            contexto="(server, backend/auth.py)",
            comando_verif="python3 tests/test_auth.py",
            que_falla="Intento de bypass de token jwt"
        )
        self.assertEqual(msg["to"], "aurelius")
        self.assertEqual(msg["msg_type"], "alert")
        self.assertIn("[AUR-065]", msg["content"])
        self.assertIn("Verificable:", msg["content"])
        self.assertTrue(msg["flag_id"].startswith("SEC-PROPOSED-lyai-ski"))

    def test_02_escritura_canal(self):
        with tempfile.NamedTemporaryFile("w+", delete=False) as tf:
            canal_tmp = tf.name

        try:
            msg = aurelius_contract.emitir_alerta_aurelius(
                rol="orquestador",
                prioridad="high",
                slug_proyecto="lyai-lab",
                contexto="(server, config.yml)",
                comando_verif="grep -i secret config.yml",
                que_falla="Detectado posible secreto en texto plano",
                canal_path=canal_tmp
            )
            with open(canal_tmp, "r") as f:
                lineas = [json.loads(l) for l in f if l.strip()]
            self.assertEqual(len(lineas), 1)
            self.assertEqual(lineas[0]["flag_id"], msg["flag_id"])
        finally:
            if os.path.exists(canal_tmp):
                os.unlink(canal_tmp)


if __name__ == "__main__":
    unittest.main()
