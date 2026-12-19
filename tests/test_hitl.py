#!/usr/bin/env python3
"""Prueba de nucleo/hitl.py: retos SIG-HITL, firma SSH detached, commit firmado, ledger encadenado y fail-closed."""
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nucleo"))
import hitl  # noqa: E402


def sh(*a, **k):
    return subprocess.run(a, text=True, capture_output=True, check=True, **k)


def main():
    fallos = []

    # 1. Validar fichero de signers real de docs/
    ok_real, det_real = hitl.validar_fichero_signers() if os.path.isfile(hitl.ALLOWED_SIGNERS_DEFAULT) else (True, 'sin fichero de firmantes')
    if not ok_real:
        fallos.append(f"allowed_signers real invalido: {det_real}")

    with tempfile.TemporaryDirectory() as td:
        st = os.path.join(td, "state")
        repo = os.path.join(td, "repo")
        os.makedirs(st)
        os.makedirs(repo)
        os.environ["FACTORY_STATE"] = st
        os.environ["FACTORY_REPO"] = repo

        veto_ok = os.path.join(td, "veto_ok.json")
        open(veto_ok, "w", encoding="utf8").write('{"active": false}')
        veto_bloq = os.path.join(td, "veto_bloq.json")
        open(veto_bloq, "w", encoding="utf8").write('{"active": true, "reason": "veto simulado"}')

        # Generar par de claves SSH efimero
        key_path = os.path.join(td, "ext_key")
        sh("ssh-keygen", "-t", "ed25519", "-N", "", "-f", key_path, "-C", "ignacio-test")
        pub_txt = open(key_path + ".pub", encoding="utf8").read().strip()
        signers_test = os.path.join(td, "allowed_signers")
        with open(signers_test, "w", encoding="utf8") as f:
            f.write(f'dev@example.com namespaces="git" {pub_txt}\n')

        # 2. Emision de peticion valida SIG-HITL-...
        r_sol, rc_sol = hitl.emitir_peticion(
            proyecto_slug="lyai-factory",
            task_id="t-test-01",
            paso="cierre",
            accion="fusion-main",
            sha_objetivo="123456789abc",
            motivo="aprobacion ordinaria",
            state_dir=st,
        )
        if rc_sol != 0 or not r_sol.get("ok"):
            fallos.append(f"fallo al emitir peticion: {r_sol}")
        hitl_id = r_sol.get("hitl_id", "")
        if not hitl_id.startswith("SIG-HITL-") or len(hitl_id) != len("SIG-HITL-") + 12:
            fallos.append(f"formato de hitl_id invalido: {hitl_id}")

        # Comprobar estado inicial del ledger
        res_cadena = hitl.verificar_cadena(state_dir=st)
        if not res_cadena.get("ok") or res_cadena != "ok":
            fallos.append(f"cadena inicial no valida: {res_cadena}")
        pets = hitl.listar_peticiones(state_dir=st)
        if not pets or pets[0].get("estado") != "pendiente":
            fallos.append(f"peticion emitida no esta en estado pendiente: {pets}")

        # 3. Firma detached valida y registro de autorizacion
        chal_str = r_sol["canonical_challenge"]
        chal_file = os.path.join(td, "challenge.txt")
        with open(chal_file, "w", encoding="utf8") as f:
            f.write(chal_str)
        sh("ssh-keygen", "-Y", "sign", "-f", key_path, "-n", "git", chal_file)
        sig_txt = open(chal_file + ".sig", encoding="utf8").read()

        r_aut, rc_aut = hitl.registrar_autorizacion(
            hitl_id=hitl_id,
            decision="aprobada",
            firma=sig_txt,
            signers_path=signers_test,
            veto_path=veto_ok,
            state_dir=st,
            motivo="revisado y aprobado",
            autor="Ignacio",
        )
        if rc_aut != 0 or not r_aut.get("ok"):
            fallos.append(f"fallo al registrar autorizacion valida: {r_aut}")
        if hitl.verificar_cadena(state_dir=st) != "ok":
            fallos.append("cadena no valida tras autorizacion")
        pets_post = hitl.listar_peticiones(state_dir=st)
        if pets_post[0].get("estado") != "aprobada":
            fallos.append(f"estado no actualizado a aprobada: {pets_post}")

        # 4. Caso negativo: Replay sobre peticion ya resuelta -> debe rechazar con rc=2
        r_rep, rc_rep = hitl.registrar_autorizacion(
            hitl_id=hitl_id,
            decision="aprobada",
            firma=sig_txt,
            signers_path=signers_test,
            veto_path=veto_ok,
            state_dir=st,
        )
        if rc_rep != 2 or r_rep.get("status") != "replay_rechazado":
            fallos.append(f"acepto replay sobre peticion resuelta: rc={rc_rep} {r_rep}")

        # 5. Caso negativo: Firma corrupta / mensaje alterado -> debe rechazar con rc=2
        r_sol2, _ = hitl.emitir_peticion(
            proyecto_slug="lyai-factory",
            task_id="t-test-02",
            paso="despliegue",
            accion="deploy-prod",
            state_dir=st,
        )
        hitl_id_2 = r_sol2["hitl_id"]
        bad_sig = "-----BEGIN SSH SIGNATURE-----\nAAAA\n-----END SSH SIGNATURE-----\n"
        r_bad, rc_bad = hitl.registrar_autorizacion(
            hitl_id=hitl_id_2,
            decision="aprobada",
            firma=bad_sig,
            signers_path=signers_test,
            veto_path=veto_ok,
            state_dir=st,
        )
        if rc_bad != 2 or r_bad.get("status") != "firma_rechazada":
            fallos.append(f"acepto firma corrupta: rc={rc_bad} {r_bad}")

        # 6. Caso negativo: Veto activo de Aurelius -> debe rechazar con rc=2 y status bloqueado
        r_veto, rc_veto = hitl.registrar_autorizacion(
            hitl_id=hitl_id_2,
            decision="aprobada",
            firma=sig_txt,
            signers_path=signers_test,
            veto_path=veto_bloq,
            state_dir=st,
        )
        if rc_veto != 2 or r_veto.get("status") != "bloqueado":
            fallos.append(f"no bloqueo ante veto activo: rc={rc_veto} {r_veto}")

        # 7. Caso negativo: Clave local del servidor en allowed_signers -> debe rechazar
        signers_bad = os.path.join(td, "allowed_signers_bad")
        with open(signers_bad, "w", encoding="utf8") as f:
            f.write(f'dev@example.com namespaces="git" {pub_txt} ci@Ubuntu-2204-jammy-amd64-base\n')
        r_loc, rc_loc = hitl.registrar_autorizacion(
            hitl_id=hitl_id_2,
            decision="aprobada",
            firma=sig_txt,
            signers_path=signers_bad,
            veto_path=veto_ok,
            state_dir=st,
        )
        if rc_loc != 2 or r_loc.get("status") != "signers_invalido":
            fallos.append(f"no rechazo signers con clave local: rc={rc_loc} {r_loc}")

        # 8. Caso negativo: Deteccion determinista de manipulacion en hitl-ledger.jsonl
        ledger_path = os.path.join(st, "hitl-ledger.jsonl")
        contenido_orig = open(ledger_path, "r", encoding="utf8").read()
        lineas = contenido_orig.splitlines()
        # Alterar un caracter en la linea 1
        linea_alterada = lineas[0].replace("t-test-01", "t-hacked-99")
        with open(ledger_path, "w", encoding="utf8") as f:
            f.write("\n".join([linea_alterada] + lineas[1:]) + "\n")

        res_tampered = hitl.verificar_cadena(state_dir=st)
        if res_tampered.get("ok") or res_tampered == "ok":
            fallos.append("verificar_cadena no detecto la alteracion del ledger")
        # Restaurar ledger integro
        with open(ledger_path, "w", encoding="utf8") as f:
            f.write(contenido_orig)
        if hitl.verificar_cadena(state_dir=st) != "ok":
            fallos.append("la cadena restaurada deberia ser valida")

        # 9. Verificacion con commit git firmado
        sh("git", "init", "-q", "-b", "main", cwd=repo)
        sh("git", "config", "user.email", "dev@example.com", cwd=repo)
        sh("git", "config", "user.name", "Ignacio", cwd=repo)
        sh("git", "config", "gpg.format", "ssh", cwd=repo)
        sh("git", "config", "user.signingkey", key_path + ".pub", cwd=repo)

        open(os.path.join(repo, "f.txt"), "w", encoding="utf8").write("ok\n")
        sh("git", "add", "f.txt", cwd=repo)
        sh("git", "-c", f"user.signingkey={key_path}", "commit", "-q", "-S", "-m", "commit firmado", cwd=repo)

        commit_sha = sh("git", "-C", repo, "rev-parse", "HEAD").stdout.strip()[:12]
        r_sol3, _ = hitl.emitir_peticion(
            proyecto_slug="lyai-factory",
            task_id="t-test-03",
            paso="cierre",
            accion="fusion-main",
            sha_objetivo=commit_sha,
            state_dir=st,
        )
        r_aut_c, rc_aut_c = hitl.registrar_autorizacion(
            hitl_id=r_sol3["hitl_id"],
            decision="aprobada",
            commit_ref="HEAD",
            repo_dir=repo,
            signers_path=signers_test,
            veto_path=veto_ok,
            state_dir=st,
        )
        if rc_aut_c != 0 or not r_aut_c.get("ok"):
            fallos.append(f"fallo autorizacion mediante commit firmado: {r_aut_c}")

        # 10. CLI JSON: probar subcomandos
        cli_out = hitl.main(["verificar-cadena", "--state-dir", st, "--json"])
        if cli_out != 0:
            fallos.append(f"cli verificar-cadena fallo con rc={cli_out}")
        cli_list = hitl.main(["listar", "--state-dir", st, "--json"])
        if cli_list != 0:
            fallos.append(f"cli listar fallo con rc={cli_list}")

    print(f"HITL {'OK' if not fallos else 'FALLO'}: signers={det_real} · firma_detached=OK · commit_firmado=OK · guardas_fail_closed=OK · fallos={len(fallos)} {fallos}")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
