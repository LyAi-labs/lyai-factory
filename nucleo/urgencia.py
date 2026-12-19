#!/usr/bin/env python3
"""urgencia · Carril de urgencia con verificacion de firma SSH externa de Ignacio y post-mortem obligatorio < 24 h (T2 / Nodo 'urgencia')."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import cerrar  # noqa: E402
import proyecto  # noqa: E402

ALLOWED_SIGNERS_DEFAULT = os.environ.get("FACTORY_ALLOWED_SIGNERS", os.path.join(os.path.dirname(F), "docs", "allowed_signers"))


def sh(*a, **k):
    return subprocess.run(a, text=True, capture_output=True, **k)


def validar_fichero_signers(signers_path=ALLOWED_SIGNERS_DEFAULT):
    """Comprueba que el fichero de firmantes solo incluye claves externas autorizadas y nunca la clave local del servidor."""
    if not os.path.isfile(signers_path):
        return False, f"no existe {signers_path}"
    txt = open(signers_path, encoding="utf8").read()
    lineas_clave = [l.strip() for l in txt.splitlines() if l.strip() and not l.strip().startswith("#")]
    if not lineas_clave:
        return False, "allowed_signers vacio"
    activas_txt = "\n".join(lineas_clave)
    if "Ubuntu-2204" in activas_txt or "github-actions" in activas_txt:
        return False, "allowed_signers contiene clave local del servidor o CI"
    local_pub = os.path.expanduser("~/.ssh/id_ed25519.pub")
    if os.path.isfile(local_pub):
        partes = open(local_pub, encoding="utf8").read().strip().split()
        if len(partes) >= 2 and partes[1] in activas_txt:
            return False, "allowed_signers contiene el material publico de ~/.ssh/id_ed25519.pub"
    return True, f"{len(lineas_clave)} claves externas autorizadas"


def verificar_firma_commit(repo_dir, commit_ref="HEAD", signers_path=ALLOWED_SIGNERS_DEFAULT):
    """Verifica con git verify-commit que el commit esta firmado con una clave presente en signers_path."""
    ok_f, det_f = validar_fichero_signers(signers_path)
    if not ok_f:
        return False, det_f
    r = sh(
        "git",
        "-C",
        repo_dir,
        "-c",
        "gpg.format=ssh",
        "-c",
        f"gpg.ssh.allowedSignersFile={signers_path}",
        "verify-commit",
        commit_ref,
    )
    if r.returncode != 0:
        return False, (r.stderr or r.stdout).strip()[:240] or "commit sin firma SSH valida"
    return True, "Good 'git' signature"


def registrar_urgencia(proyecto_slug=None, commit_ref="HEAD", motivo="", signers_path=ALLOWED_SIGNERS_DEFAULT, veto_path=None):
    """Valida firma SSH externa + veto de Aurelius y abre el expediente de revision post-mortem (< 24 h)."""
    cfg = proyecto.cargar(proyecto_slug)
    st = os.environ.get("FACTORY_STATE") or cfg["state_dir"]
    repo = os.environ.get("FACTORY_REPO") or cfg.get("repo_dir")
    old_veto = os.environ.get("AURELIUS_VETO_FILE")
    if veto_path:
        os.environ["AURELIUS_VETO_FILE"] = veto_path
    try:
        cerrar.comprobar_guardas(st)
    except RuntimeError as e:
        return {"ok": False, "status": "bloqueado", "motivo": str(e)}, 2
    finally:
        if veto_path:
            if old_veto is None:
                os.environ.pop("AURELIUS_VETO_FILE", None)
            else:
                os.environ["AURELIUS_VETO_FILE"] = old_veto

    ok_sig, det_sig = verificar_firma_commit(repo, commit_ref=commit_ref, signers_path=signers_path)
    if not ok_sig:
        return {"ok": False, "status": "firma_rechazada", "motivo": det_sig}, 2

    sha = sh("git", "-C", repo, "rev-parse", commit_ref).stdout.strip()[:12]
    ahora = time.time()
    uid = "urg-" + hashlib.sha1(f"{cfg['slug']}|{sha}|{ahora}".encode()).hexdigest()[:10]
    R.dir_privado(st)
    urg_file = os.path.join(st, "urgencias.json")
    lista = json.load(open(urg_file, encoding="utf8")) if os.path.isfile(urg_file) else []
    reg = {
        "id": uid,
        "proyecto": cfg["slug"],
        "commit": sha,
        "motivo": motivo or "intervencion de urgencia",
        "firma_verificada": det_sig,
        "creado_ts": ahora,
        "vence_postmortem_ts": ahora + 86400,
        "estado_postmortem": "pendiente",
    }
    lista.append(reg)
    with open(urg_file, "w", encoding="utf8") as f:
        json.dump(lista, f, ensure_ascii=False, indent=2)

    tareas_path = os.path.join(st, "tareas.jsonl")
    with open(tareas_path, "a", encoding="utf8") as f:
        f.write(
            json.dumps(
                {
                    "id": uid,
                    "t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ahora)),
                    "proyecto": cfg["slug"],
                    "agente": "urgencia",
                    "estado": "abierta",
                    "titulo": f"[POST-MORTEM <24h] Revisar urgencia {sha}: {motivo or 'arreglo directo'}",
                    "detalle": f"Commit firmado por Ignacio ({sha}). Plazo de revision post-mortem por los 4 revisores: 24 h.",
                },
                ensure_ascii=False,
            )
            + "\n"
        )
    return {"ok": True, "status": "urgencia_registrada", **reg}, 0


def cerrar_postmortem(urgencia_id, veredicto="aprobado", proyecto_slug=None):
    """Cierra la revision post-mortem (< 24 h) de una urgencia registrada."""
    cfg = proyecto.cargar(proyecto_slug)
    st = os.environ.get("FACTORY_STATE") or cfg["state_dir"]
    urg_file = os.path.join(st, "urgencias.json")
    if not os.path.isfile(urg_file):
        return {"ok": False, "motivo": "sin urgencias registradas"}, 1
    lista = json.load(open(urg_file, encoding="utf8"))
    ahora = time.time()
    encontrado = None
    for x in lista:
        if x.get("id") == urgencia_id:
            x["estado_postmortem"] = "cerrado"
            x["veredicto_postmortem"] = veredicto
            x["cerrado_ts"] = ahora
            x["en_plazo_24h"] = (ahora - float(x.get("creado_ts", ahora))) <= 86400
            encontrado = x
            break
    if not encontrado:
        return {"ok": False, "motivo": f"no existe {urgencia_id}"}, 1
    with open(urg_file, "w", encoding="utf8") as f:
        json.dump(lista, f, ensure_ascii=False, indent=2)
    return {"ok": True, "status": "postmortem_cerrado", "urgencia": encontrado}, 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Valida y registra un commit del carril de urgencia con firma SSH externa.")
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--commit", default="HEAD")
    ap.add_argument("--motivo", default="")
    ap.add_argument("--cerrar-postmortem", default=None)
    a = ap.parse_args(argv)
    if a.cerrar_postmortem:
        res, rc = cerrar_postmortem(a.cerrar_postmortem, proyecto_slug=a.proyecto)
    else:
        res, rc = registrar_urgencia(proyecto_slug=a.proyecto, commit_ref=a.commit, motivo=a.motivo)
    print(json.dumps(res, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
