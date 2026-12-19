#!/usr/bin/env python3
"""Pruebas deterministas para nucleo/frames.py (Rollback to Frame)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

# Asegurar importación de nucleo
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

def sh(*cmd, cwd=None):
    res = subprocess.run(list(cmd), cwd=cwd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Error ejecutando {' '.join(cmd)}: {res.stderr.strip() or res.stdout.strip()}")
    return res.stdout.strip()

def setup_test_env():
    tmp_root = tempfile.mkdtemp(prefix="lyai-test-frames-")
    repo_dir = os.path.join(tmp_root, "repo")
    state_dir = os.path.join(tmp_root, "state")
    os.makedirs(repo_dir, exist_ok=True)
    os.makedirs(state_dir, exist_ok=True)

    # Configurar repo git temporal
    sh("git", "init", "-b", "main", cwd=repo_dir)
    sh("git", "config", "user.name", "Tester", cwd=repo_dir)
    sh("git", "config", "user.email", "tester@lyai.test", cwd=repo_dir)

    # Commit 1
    f1 = os.path.join(repo_dir, "archivo1.txt")
    with open(f1, "w") as f:
        f.write("linea 1\n")
    sh("git", "add", "archivo1.txt", cwd=repo_dir)
    sh("git", "commit", "-m", "commit 1 inicial", cwd=repo_dir)
    c1 = sh("git", "rev-parse", "HEAD", cwd=repo_dir)

    # Tag checkpoint-pre
    sh("git", "tag", "checkpoint-pre-1001", c1, cwd=repo_dir)

    # Commit 2 (con token partido para probar scrub en diff sin disparar scanners)
    dummy_prefix = "sk" + "-test"
    dummy_val = "1234567890abcdef"
    token_partido = dummy_prefix + "-" + dummy_val
    f2 = os.path.join(repo_dir, "archivo2.txt")
    with open(f2, "w") as f:
        f.write(f"dato sensible: {token_partido}\n")
    sh("git", "add", "archivo2.txt", cwd=repo_dir)
    sh("git", "commit", "-m", "commit 2 con token", cwd=repo_dir)
    c2 = sh("git", "rev-parse", "HEAD", cwd=repo_dir)

    # Tag punto/
    sh("git", "tag", "punto/v1.0", c2, cwd=repo_dir)

    # Commit 3 (en main)
    f3 = os.path.join(repo_dir, "archivo3.txt")
    with open(f3, "w") as f:
        f.write("linea 3 en main\n")
    sh("git", "add", "archivo3.txt", cwd=repo_dir)
    sh("git", "commit", "-m", "commit 3 en main", cwd=repo_dir)
    c3 = sh("git", "rev-parse", "HEAD", cwd=repo_dir)

    # Crear simulación de runs/*/rastro.jsonl
    run_dir = os.path.join(state_dir, "runs", "run-test-01")
    os.makedirs(run_dir, exist_ok=True)
    rastro_path = os.path.join(run_dir, "rastro.jsonl")
    with open(rastro_path, "w") as f:
        f.write(json.dumps({"t": 1000.0, "paso": "inicio", "base": c1, "rama": "rama-test", "titulo": "tarea test"}) + "\n")
        f.write(json.dumps({"t": 1010.0, "paso": "checkpoint", "ronda": 1, "diff_sha256": "abcdef12", "rama": "rama-test"}) + "\n")
        f.write(json.dumps({"t": 1020.0, "paso": "fin", "estado": "ESPERANDO_A_IGNACIO", "ronda": 1, "rama": "rama-test"}) + "\n")

    return tmp_root, repo_dir, state_dir, c1, c2, c3

def test_todo():
    tmp_root, repo_dir, state_dir, c1, c2, c3 = setup_test_env()
    try:
        from nucleo import frames

        # 1. Capturar frame manual
        cf = frames.capturar_frame(repo_dir=repo_dir, state_dir=state_dir, nota="captura prueba 1")
        assert cf["commit_sha"] == c3
        assert cf["frame_id"].startswith("frm-")
        assert cf["origen"] == "manual"
        fid_manual = cf["frame_id"]

        # Comprobar ledger
        ledger_path = os.path.join(state_dir, "frames-ledger.jsonl")
        assert os.path.exists(ledger_path)
        with open(ledger_path) as f:
            lines = [json.loads(line) for line in f if line.strip()]
        assert len(lines) == 1
        assert lines[0]["frame_id"] == fid_manual

        # 2. Listar frames (multi-fuente)
        lista = frames.listar_frames(repo_dir=repo_dir, state_dir=state_dir)
        # Debe contener: ledger, tags (checkpoint-pre-1001, punto/v1.0), y run rastro
        frame_ids = [item["frame_id"] for item in lista]
        assert fid_manual in frame_ids
        assert "checkpoint-pre-1001" in frame_ids
        assert "punto/v1.0" in frame_ids
        # Verificar orden cronológico
        ts_list = [item["ts"] for item in lista]
        assert ts_list == sorted(ts_list)

        # 3. Inspeccionar frame y scrub
        insp = frames.inspeccionar_frame("punto/v1.0", repo_dir=repo_dir, state_dir=state_dir)
        assert insp["frame"]["commit_sha"] == c2
        assert "archivo2.txt" in insp["archivos"]
        # El diff o stat no debe contener el token en claro
        dummy_prefix = "sk" + "-test"
        dummy_val = "1234567890abcdef"
        token_partido = dummy_prefix + "-" + dummy_val
        assert token_partido not in insp["diff"]
        assert "<clave>" in insp["diff"] or "<oculto>" in insp["diff"] or "<hex>" in insp["diff"]

        # Comparar frames
        comp = frames.comparar_frames("checkpoint-pre-1001", "punto/v1.0", repo_dir=repo_dir, state_dir=state_dir)
        assert "archivo2.txt" in comp["archivos"]
        assert token_partido not in comp["diff"]
        assert "<clave>" in comp["diff"] or "<oculto>" in comp["diff"] or "<hex>" in comp["diff"]

        # 4. Rollback a frame: --dry-run
        res_dry = frames.rollback_a_frame("checkpoint-pre-1001", repo_dir=repo_dir, state_dir=state_dir, dry_run=True)
        assert res_dry["status"] == "dry_run"
        assert res_dry["commit_sha"] == c1
        # Asegurar que NO se creó rama ni se escribió en frames-restores.jsonl
        branches = sh("git", "branch", cwd=repo_dir)
        assert "recovery/" not in branches
        restores_path = os.path.join(state_dir, "frames-restores.jsonl")
        assert not os.path.exists(restores_path)

        # 5. Rollback a frame: ejecución real sin veto
        main_before = sh("git", "rev-parse", "main", cwd=repo_dir)
        res_real = frames.rollback_a_frame("checkpoint-pre-1001", repo_dir=repo_dir, state_dir=state_dir, dry_run=False)
        assert res_real["status"] == "ok"
        target_branch = res_real["rama"]
        assert target_branch.startswith("recovery/")
        
        # Verificar que la rama apunta exactamente a c1
        rec_sha = sh("git", "rev-parse", target_branch, cwd=repo_dir)
        assert rec_sha == c1

        # Verificar que main NO se alteró
        main_after = sh("git", "rev-parse", "main", cwd=repo_dir)
        assert main_after == main_before == c3

        # Verificar auditoría en frames-restores.jsonl
        assert os.path.exists(restores_path)
        with open(restores_path) as f:
            r_lines = [json.loads(line) for line in f if line.strip()]
        assert len(r_lines) == 1
        assert r_lines[0]["frame_id"] == "checkpoint-pre-1001"
        assert r_lines[0]["commit_sha"] == c1

        # 6. Fallo ante frame inexistente
        try:
            frames.rollback_a_frame("frame-fantasma-999", repo_dir=repo_dir, state_dir=state_dir)
            assert False, "debe fallar ante frame inexistente"
        except (ValueError, RuntimeError) as e:
            assert "no encontrado" in str(e).lower() or "inexistente" in str(e).lower()

        # 7. Bloqueo ante veto activo de Aurelius
        veto_file = os.path.join(state_dir, "aurelius-veto.json")
        with open(veto_file, "w") as f:
            json.dump({"active": True, "motivo": "veto simulado de prueba"}, f)
        os.environ["AURELIUS_VETO_FILE"] = veto_file

        try:
            frames.rollback_a_frame("checkpoint-pre-1001", repo_dir=repo_dir, state_dir=state_dir)
            assert False, "debe bloquearse con veto activo"
        except RuntimeError as e:
            assert "veto" in str(e).lower()
        finally:
            os.environ.pop("AURELIUS_VETO_FILE", None)

        # 8. Comprobaciones de CLI
        cmd_listar = [sys.executable, os.path.join(ROOT, "nucleo", "frames.py"), "listar", "--repo", repo_dir, "--state-dir", state_dir, "--json"]
        out_l = sh(*cmd_listar)
        data_l = json.loads(out_l)
        assert isinstance(data_l, list) and len(data_l) >= 3

        cmd_dry = [sys.executable, os.path.join(ROOT, "nucleo", "frames.py"), "rollback", "--frame", "checkpoint-pre-1001", "--repo", repo_dir, "--state-dir", state_dir, "--dry-run", "--json"]
        out_dry = sh(*cmd_dry)
        data_dry = json.loads(out_dry)
        assert data_dry["status"] == "dry_run"

        cmd_insp = [sys.executable, os.path.join(ROOT, "nucleo", "frames.py"), "inspeccionar", "--frame", "punto/v1.0", "--repo", repo_dir, "--state-dir", state_dir, "--json"]
        out_insp = sh(*cmd_insp)
        data_insp = json.loads(out_insp)
        assert data_insp["frame"]["commit_sha"] == c2

        print("OK: todas las pruebas de frames.py pasaron exitosamente")
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)

if __name__ == "__main__":
    test_todo()
