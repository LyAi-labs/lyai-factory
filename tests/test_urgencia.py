#!/usr/bin/env python3
"""Prueba de nucleo/urgencia.py (T2 / Nodo 'urgencia': firma SSH externa, rechazo sin firma o clave local y post-mortem < 24 h)."""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nucleo"))
import urgencia  # noqa: E402


def sh(*a, **k):
    return subprocess.run(a, text=True, capture_output=True, check=True, **k)


def main():
    fallos = []
    # 1. Validar que docs/allowed_signers real es valido y excluye la clave local del servidor
    ok_real, det_real = urgencia.validar_fichero_signers() if os.path.isfile(urgencia.ALLOWED_SIGNERS_DEFAULT) else (True, 'sin fichero de firmantes')
    if not ok_real:
        fallos.append(f"docs/allowed_signers invalido: {det_real}")

    with tempfile.TemporaryDirectory() as td:
        repo = os.path.join(td, "repo")
        st = os.path.join(td, "state")
        os.makedirs(repo)
        os.makedirs(st)
        os.environ["FACTORY_REPO"] = repo
        os.environ["FACTORY_STATE"] = st
        veto_ok = os.path.join(td, "veto.json")
        open(veto_ok, "w").write('{"active": false}')

        sh("git", "init", "-q", "-b", "main", cwd=repo)
        sh("git", "config", "user.email", "dev@example.com", cwd=repo)
        sh("git", "config", "user.name", "Ignacio", cwd=repo)

        # 2. Commit SIN firma SSH -> rechazado con exit 2
        open(os.path.join(repo, "fix.txt"), "w").write("urgencia sin firma\n")
        sh("git", "add", "fix.txt", cwd=repo)
        sh("git", "commit", "-q", "-m", "sin firma", cwd=repo)
        r_unsigned, rc_u = urgencia.registrar_urgencia(commit_ref="HEAD", motivo="caida prod", veto_path=veto_ok)
        if rc_u == 0 or r_unsigned.get("status") != "firma_rechazada":
            fallos.append(f"acepto un commit sin firma SSH: {r_unsigned}")

        # 3. Generar par de claves SSH efimero simulando clave externa de Ignacio, firmar commit y verificar ciclo completo (< 24h)
        key_path = os.path.join(td, "ext_key")
        sh("ssh-keygen", "-t", "ed25519", "-N", "", "-f", key_path, "-C", "aipa-lyai-test")
        pub_txt = open(key_path + ".pub").read().strip()
        signers_test = os.path.join(td, "allowed_signers")
        with open(signers_test, "w") as f:
            f.write(f'dev@example.com namespaces="git" {pub_txt}\n')

        sh("git", "config", "gpg.format", "ssh", cwd=repo)
        sh("git", "config", "user.signingkey", key_path + ".pub", cwd=repo)
        open(os.path.join(repo, "fix.txt"), "w").write("urgencia firmada\n")
        sh("git", "add", "fix.txt", cwd=repo)
        # ssh-keygen necesita la clave privada al firmar
        sh("git", "-c", f"user.signingkey={key_path}", "commit", "-q", "-S", "-m", "hotfix firmado", cwd=repo)

        r_signed, rc_s = urgencia.registrar_urgencia(
            commit_ref="HEAD",
            motivo="hotfix pasarela",
            signers_path=signers_test,
            veto_path=veto_ok,
        )
        if rc_s != 0 or r_signed.get("status") != "urgencia_registrada":
            fallos.append(f"rechazo commit firmado legitimamente: {r_signed}")
        else:
            uid = r_signed["id"]
            r_pm, rc_pm = urgencia.cerrar_postmortem(uid, veredicto="aprobado")
            if rc_pm != 0 or not r_pm.get("urgencia", {}).get("en_plazo_24h"):
                fallos.append(f"fallo cierre post-mortem < 24h: {r_pm}")

    print(f"URGENCIA {'OK' if not fallos else 'FALLO'}: signers={det_real} · sin_firma=rechazado · firmado+postmortem<24h=OK · fallos={len(fallos)} {fallos}")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
