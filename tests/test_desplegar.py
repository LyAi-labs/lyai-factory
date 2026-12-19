#!/usr/bin/env python3
"""Prueba de nucleo/desplegar.py (Nodo 'prod': worktree limpio, veto, smoke test y rollback automatico)."""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nucleo"))
import desplegar  # noqa: E402


def sh(*a, **k):
    return subprocess.run(a, text=True, capture_output=True, check=True, **k)


def main():
    fallos = []
    with tempfile.TemporaryDirectory() as td:
        repo = os.path.join(td, "repo")
        st = os.path.join(td, "state")
        target_www = os.path.join(td, "www")
        os.makedirs(repo)
        os.makedirs(st)
        os.makedirs(target_www)

        sh("git", "init", "-q", "-b", "main", cwd=repo)
        sh("git", "config", "user.email", "test@example.com", cwd=repo)
        sh("git", "config", "user.name", "Test", cwd=repo)
        with open(os.path.join(repo, "app.txt"), "w") as f:
            f.write("v1_estable\n")
        sh("git", "add", "app.txt", cwd=repo)
        sh("git", "commit", "-q", "-m", "v1", cwd=repo)
        sha_v1 = sh("git", "rev-parse", "HEAD", cwd=repo).stdout.strip()

        veto_ok = os.path.join(td, "veto_ok.json")
        veto_on = os.path.join(td, "veto_on.json")
        json.dump({"active": False}, open(veto_ok, "w"))
        json.dump({"active": True}, open(veto_on, "w"))

        os.environ["FACTORY_REPO"] = repo
        os.environ["FACTORY_STATE"] = st

        # 1. Sin --ejecuta-por Ignacio -> bloqueado
        r1, rc1 = desplegar.desplegar(ejecuta_por="builder", veto_path=veto_ok)
        if rc1 == 0 or r1.get("status") != "bloqueado":
            fallos.append(f"permitio desplegar sin Ignacio: {r1}")

        # 2. Con veto de Aurelius activo -> bloqueado
        r2, rc2 = desplegar.desplegar(ejecuta_por="Ignacio", veto_path=veto_on)
        if rc2 == 0 or "Aurelius" not in str(r2.get("motivo")):
            fallos.append(f"permitio desplegar con veto activo: {r2}")

        # 3. Despliegue v1 con smoke test OK -> desplegado
        dep_cmd = f"cp app.txt {target_www}/app.txt"
        r3, rc3 = desplegar.desplegar(
            ejecuta_por="Ignacio",
            deploy_cmd=dep_cmd,
            smoke_cmd=f"grep -q 'v1_estable' {target_www}/app.txt",
            veto_path=veto_ok,
        )
        if rc3 != 0 or r3.get("status") != "desplegado":
            fallos.append(f"fallo despliegue limpio v1: {r3}")

        # 4. Nuevo commit v2 que falla el smoke test -> rollback automatico a v1
        with open(os.path.join(repo, "app.txt"), "w") as f:
            f.write("v2_rota\n")
        sh("git", "add", "app.txt", cwd=repo)
        sh("git", "commit", "-q", "-m", "v2 rota", cwd=repo)

        r4, rc4 = desplegar.desplegar(
            ejecuta_por="Ignacio",
            deploy_cmd=dep_cmd,
            rollback_cmd=dep_cmd,
            smoke_cmd=f"grep -q 'v1_estable' {target_www}/app.txt",
            veto_path=veto_ok,
        )
        if rc4 != 2 or r4.get("status") != "rollback_ejecutado" or r4.get("rollback_a") != sha_v1[:12]:
            fallos.append(f"no ejecuto rollback automatico ante fallo de smoke test: {r4}")
        contenido_www = open(os.path.join(target_www, "app.txt")).read().strip()
        if contenido_www != "v1_estable":
            fallos.append(f"tras rollback el fichero en www no volvio a v1_estable: {contenido_www}")

        # 5. Inyeccion de shell (CWE-78): comandos con metacaracteres se rechazan antes de ejecutar nada
        canario = os.path.join(td, "PWNED")
        inyecciones = [
            f"cp app.txt {target_www}/x; touch {canario}",
            f"cp app.txt {target_www}/x && touch {canario}",
            f"cat app.txt | tee {canario}",
            f"echo $(touch {canario})",
            f"echo `touch {canario}`",
            f"echo hola > {canario}",
            f"echo ${{HOME}}",
            "touch a\ntouch b",
        ]
        for cmd in inyecciones:
            try:
                desplegar.a_argv(cmd)
                fallos.append(f"a_argv acepto metacaracteres: {cmd!r}")
            except desplegar.ComandoInseguro:
                pass
        for campo in ("deploy_cmd", "rollback_cmd", "smoke_cmd"):
            r5, rc5 = desplegar.desplegar(ejecuta_por="Ignacio", veto_path=veto_ok,
                                          **{campo: f"true; touch {canario}"})
            if rc5 != 2 or r5.get("status") != "comando_rechazado":
                fallos.append(f"{campo} con ';' no fue rechazado: {r5}")
        if os.path.exists(canario):
            fallos.append("un comando inyectado llego a ejecutarse (existe el canario)")

        # 6. argv explicito y cadena simple siguen funcionando, sin shell
        if desplegar.a_argv(["grep", "-q", "a;b", "f"]) != ["grep", "-q", "a;b", "f"]:
            fallos.append("una lista argv debe pasar tal cual (los ';' son datos, no sintaxis)")
        if desplegar.a_argv("grep -q 'v1 estable' app.txt") != ["grep", "-q", "v1 estable", "app.txt"]:
            fallos.append("shlex.split no separo bien una cadena con comillas")
        for vacio in ("", "   ", [], [""], None):
            try:
                desplegar.a_argv(vacio)
                fallos.append(f"a_argv acepto un comando vacio: {vacio!r}")
            except desplegar.ComandoInseguro:
                pass
        ok_smoke, det = desplegar.verificar_smoke(smoke_url="file:///etc/passwd")
        if ok_smoke:
            fallos.append(f"smoke_url file:// aceptada: {det}")

        # 7. El estado del despliegue queda privado: directorio 0700 y last-deployed.sha 0600
        modo_dir = os.stat(st).st_mode & 0o777
        sha_file = os.path.join(st, "last-deployed.sha")
        modo_sha = os.stat(sha_file).st_mode & 0o777 if os.path.isfile(sha_file) else None
        if modo_dir != 0o700 or modo_sha != 0o600:
            fallos.append(f"permisos de estado: dir={oct(modo_dir)} sha={oct(modo_sha) if modo_sha else None}")

        # 8. Ningun shell=True en el modulo
        src = open(os.path.join(ROOT, "nucleo", "desplegar.py"), encoding="utf8").read()
        if "shell=True" in src:
            fallos.append("desplegar.py aun contiene shell=True")

    print(f"DESPLEGAR {'OK' if not fallos else 'FALLO'}: 8/8 escenarios (auth, veto, deploy+smoke, rollback, inyeccion, argv, permisos, sin shell) · fallos={len(fallos)} {fallos}")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
