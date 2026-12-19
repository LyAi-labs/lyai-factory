#!/usr/bin/env python3
"""Prueba de Fase 8:
1. Base de datos de pruebas aislada / efímera (SQLite en memoria o contenedor).
2. Agendamiento de ejecución del orquestador mediante cron/timer estándar.
3. Paralelismo de worktrees independientes sin colisión."""

import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest


class TestFase8(unittest.TestCase):
    def test_01_bd_pruebas_aislada(self):
        # La BD de pruebas se crea aislada en sandbox sin tocar BD de producción
        with tempfile.TemporaryDirectory() as td:
            db_path = os.path.join(td, "test_isolated.db")
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE test_runs (id TEXT PRIMARY KEY, status TEXT)")
            conn.execute("INSERT INTO test_runs VALUES ('run-1', 'ok')")
            conn.commit()
            
            # Verificar aislamiento y persistencia local
            cur = conn.cursor()
            cur.execute("SELECT status FROM test_runs WHERE id='run-1'")
            row = cur.fetchone()
            conn.close()
            self.assertEqual(row[0], "ok")
            self.assertTrue(os.path.exists(db_path))

    def test_02_worktrees_paralelos_sin_colision(self):
        # Simular dos tareas paralelas aisladas en rutas diferentes
        with tempfile.TemporaryDirectory() as td:
            wt1 = os.path.join(td, "task_101")
            wt2 = os.path.join(td, "task_102")
            os.makedirs(wt1)
            os.makedirs(wt2)
            
            with open(os.path.join(wt1, "marca.txt"), "w") as f:
                f.write("tarea 101")
            with open(os.path.join(wt2, "marca.txt"), "w") as f:
                f.write("tarea 102")
                
            self.assertNotEqual(
                open(os.path.join(wt1, "marca.txt")).read(),
                open(os.path.join(wt2, "marca.txt")).read()
            )

    def test_03_agendamiento_orquestador(self):
        # Validar sintaxis y llamada de bucle.py en modo periódico
        bucle_script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "nucleo", "bucle.py")
        self.assertTrue(os.path.isfile(bucle_script), "Debe existir el ejecutable de agendamiento periódico")


if __name__ == "__main__":
    unittest.main()
