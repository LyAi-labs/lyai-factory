#!/usr/bin/env python3
"""hitl · Puntos de autorizacion humana firmada (SIG-HITL-...) con ledger encadenado (carril SDD / seguridad)."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
import fcntl
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import cerrar  # noqa: E402
import entrada  # noqa: E402
import proyecto  # noqa: E402
import urgencia  # noqa: E402

ALLOWED_SIGNERS_DEFAULT = urgencia.ALLOWED_SIGNERS_DEFAULT
validar_fichero_signers = urgencia.validar_fichero_signers
verificar_firma_commit = urgencia.verificar_firma_commit


class ChainResult(dict):
    """Resultado de verificacion de cadena compatible con comprobaciones booleanas, desempaquetado y == 'ok'."""

    def __iter__(self):
        yield self.get("ok", False)
        yield self

    def __bool__(self):
        return bool(self.get("ok", False))

    def __eq__(self, other):
        if other in ("ok", "OK"):
            return bool(self.get("ok", False))
        return super().__eq__(other)

    def __ne__(self, other):
        return not (self == other)


class PetitionList(list):
    """Lista de peticiones con estadisticas agregadas adjuntas."""

    def __init__(self, items=None, estadisticas=None):
        super().__init__(items or [])
        self.estadisticas = estadisticas or {}


def canonical_challenge(datos: dict) -> str:
    """Genera el payload canonico determinista del reto HITL ordenado por claves."""
    ts = datos.get("ts")
    if ts is None:
        ts = datos.get("creado_ts", 0.0)
    payload = {
        "accion": str(datos.get("accion", "")),
        "hitl_id": str(datos.get("hitl_id", "")),
        "paso": str(datos.get("paso", "")),
        "proyecto": str(datos.get("proyecto", "")),
        "sha_objetivo": str(datos.get("sha_objetivo", "")),
        "task_id": str(datos.get("task_id", "")),
        "ts": ts,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def calcular_entry_sha256(entry: dict) -> str:
    """Calcula el hash SHA-256 canonico de una entrada del ledger excluyendo el campo entry_sha256."""
    payload = {k: v for k, v in entry.items() if k != "entry_sha256"}
    canon = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def extraer_principales(signers_path: str) -> list:
    """Extrae la lista de identidades/principales unicos del fichero allowed_signers."""
    principales = []
    if not os.path.isfile(signers_path):
        return principales
    with open(signers_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            partes = line.split()
            if partes and partes[0] not in principales:
                principales.append(partes[0])
    return principales


def verificar_firma_detached(challenge_str: str, firma: str, signers_path: str = ALLOWED_SIGNERS_DEFAULT, principal: str = None):
    """Verifica una firma OpenSSH detached (-Y verify -n git) contra allowed_signers."""
    if not firma or not str(firma).strip():
        return False, "firma SSH ausente o vacia"

    firma_txt = str(firma).strip()
    if os.path.isfile(firma_txt):
        try:
            firma_txt = open(firma_txt, encoding="utf-8").read().strip()
        except Exception as e:
            return False, f"error leyendo fichero de firma: {e}"

    if "BEGIN SSH SIGNATURE" not in firma_txt:
        return False, "formato de firma SSH invalido (falta cabecera BEGIN SSH SIGNATURE)"

    principales = [principal] if principal else extraer_principales(signers_path)
    if not principales:
        return False, f"no se encontraron identidades en {signers_path}"

    with tempfile.TemporaryDirectory() as td:
        sig_file = os.path.join(td, "sig.txt")
        with open(sig_file, "w", encoding="utf-8") as f:
            f.write(firma_txt + "\n")

        ultimo_error = "firma SSH no autorizada"
        for p in principales:
            cmd = [
                "ssh-keygen",
                "-Y",
                "verify",
                "-f",
                signers_path,
                "-I",
                p,
                "-n",
                "git",
                "-s",
                sig_file,
            ]
            r = subprocess.run(cmd, input=challenge_str, capture_output=True, text=True)
            if r.returncode == 0:
                detalle = (r.stdout or r.stderr).strip()
                return True, {"firmante": p, "detalle": detalle}
            else:
                err = (r.stderr or r.stdout).strip()
                if err:
                    ultimo_error = err

    return False, ultimo_error


def _resolver_rutas(state_dir=None, proyecto_slug=None):
    cfg = proyecto.cargar(proyecto_slug)
    st = state_dir or os.environ.get("FACTORY_STATE") or cfg["state_dir"]
    R.dir_privado(st)
    ledger_path = os.path.join(st, "hitl-ledger.jsonl")
    lock_path = os.path.join(st, "hitl-ledger.lock")
    return cfg, st, ledger_path, lock_path


def verificar_cadena(state_dir=None, proyecto_slug=None, ledger_path=None) -> ChainResult:
    """Valida la integridad de extremo a extremo de hitl-ledger.jsonl."""
    if ledger_path is None:
        _, _, ledger_path, _ = _resolver_rutas(state_dir=state_dir, proyecto_slug=proyecto_slug)

    if not os.path.isfile(ledger_path):
        return ChainResult({
            "ok": True,
            "status": "ok",
            "total": 0,
            "peticiones_total": 0,
            "estados": {},
            "proyectos": {},
            "peticiones": {},
        })

    prev_hash = "GENESIS"
    expected_seq = 1
    peticiones = {}
    total_lineas = 0

    with open(ledger_path, "r", encoding="utf-8") as f:
        for idx, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            total_lineas += 1
            try:
                entry = json.loads(line)
            except Exception as e:
                return ChainResult({
                    "ok": False,
                    "status": "json_corrupto",
                    "linea": idx,
                    "motivo": f"JSON invalido en linea {idx}: {e}",
                })

            seq = entry.get("seq")
            if seq != expected_seq:
                return ChainResult({
                    "ok": False,
                    "status": "secuencia_rota",
                    "linea": idx,
                    "motivo": f"secuencia rota en linea {idx}: esperado {expected_seq}, obtenido {seq}",
                })

            entry_prev = entry.get("prev_sha256")
            if entry_prev != prev_hash:
                return ChainResult({
                    "ok": False,
                    "status": "enlace_roto",
                    "linea": idx,
                    "motivo": f"prev_sha256 no coincide en linea {idx}: esperado {prev_hash}, obtenido {entry_prev}",
                })

            entry_hash = entry.get("entry_sha256")
            calc_hash = calcular_entry_sha256(entry)
            if entry_hash != calc_hash:
                return ChainResult({
                    "ok": False,
                    "status": "hash_invalido",
                    "linea": idx,
                    "motivo": f"entry_sha256 alterado en linea {idx}: esperado {calc_hash}, obtenido {entry_hash}",
                })

            prev_hash = entry_hash
            expected_seq += 1

            # Seguir estado de la peticion
            hid = entry.get("hitl_id")
            tipo = entry.get("tipo")
            datos = entry.get("datos", {})
            if tipo == "solicitud":
                peticiones[hid] = {
                    "hitl_id": hid,
                    "seq_solicitud": seq,
                    "creado_ts": entry.get("ts"),
                    "tipo": tipo,
                    "estado": "pendiente",
                    "proyecto": datos.get("proyecto", ""),
                    "task_id": datos.get("task_id", ""),
                    "paso": datos.get("paso", ""),
                    "accion": datos.get("accion", ""),
                    "sha_objetivo": datos.get("sha_objetivo", ""),
                    "motivo": datos.get("motivo", ""),
                    "detalle": datos.get("detalle", ""),
                    "canonical_challenge": datos.get("canonical_challenge", ""),
                }
            elif tipo == "autorizacion":
                if hid in peticiones:
                    dec = datos.get("decision", "aprobada")
                    peticiones[hid]["estado"] = dec
                    peticiones[hid]["resuelto_ts"] = entry.get("ts")
                    peticiones[hid]["decision"] = dec
                    peticiones[hid]["metodo"] = datos.get("metodo")
                    peticiones[hid]["firmante"] = datos.get("firmante")
                    peticiones[hid]["autor"] = datos.get("autor")
                    peticiones[hid]["motivo_autorizacion"] = datos.get("motivo")
                    peticiones[hid]["detalle_firma"] = datos.get("detalle_firma")

    estados_conteo = {}
    proyectos_conteo = {}
    for p in peticiones.values():
        est = p.get("estado", "pendiente")
        estados_conteo[est] = estados_conteo.get(est, 0) + 1
        proy = p.get("proyecto", "desconocido")
        proyectos_conteo[proy] = proyectos_conteo.get(proy, 0) + 1

    return ChainResult({
        "ok": True,
        "status": "ok",
        "total": total_lineas,
        "peticiones_total": len(peticiones),
        "estados": estados_conteo,
        "proyectos": proyectos_conteo,
        "peticiones": peticiones,
    })


def emitir_peticion(
    proyecto_slug: str = None,
    task_id: str = "",
    paso: str = "",
    accion: str = "",
    sha_objetivo: str = "",
    motivo: str = "",
    detalle: str = "",
    hitl_id: str = None,
    state_dir: str = None,
):
    """Emite un nuevo reto SIG-HITL y lo registra en hitl-ledger.jsonl bajo bloqueo flock."""
    cfg, st, ledger_path, lock_path = _resolver_rutas(state_dir=state_dir, proyecto_slug=proyecto_slug)

    if not hitl_id:
        hitl_id = f"SIG-HITL-{secrets.token_hex(6)}"

    ts = round(time.time(), 3)
    p_slug = entrada.scrub(cfg["slug"])
    t_id = entrada.scrub(task_id)
    pas = entrada.scrub(paso)
    acc = entrada.scrub(accion)
    sha_obj = entrada.scrub(sha_objetivo)
    mot = entrada.scrub(motivo)
    det = entrada.scrub(detalle)

    challenge_data = {
        "accion": acc,
        "hitl_id": hitl_id,
        "paso": pas,
        "proyecto": p_slug,
        "sha_objetivo": sha_obj,
        "task_id": t_id,
        "ts": ts,
    }
    challenge_str = canonical_challenge(challenge_data)

    with open(lock_path, "a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            cadena_pre = verificar_cadena(ledger_path=ledger_path)
            if not cadena_pre.get("ok"):
                return {"ok": False, "status": "cadena_invalida", "motivo": cadena_pre.get("motivo")}, 2

            next_seq = cadena_pre.get("total", 0) + 1
            if os.path.isfile(ledger_path) and os.path.getsize(ledger_path) > 0:
                with open(ledger_path, "r", encoding="utf-8") as lf:
                    lines = [l.strip() for l in lf if l.strip()]
                    last_entry = json.loads(lines[-1]) if lines else {}
                    prev_sha256 = last_entry.get("entry_sha256", "GENESIS")
            else:
                prev_sha256 = "GENESIS"

            entry = {
                "seq": next_seq,
                "ts": ts,
                "tipo": "solicitud",
                "hitl_id": hitl_id,
                "datos": {
                    "proyecto": p_slug,
                    "task_id": t_id,
                    "paso": pas,
                    "accion": acc,
                    "sha_objetivo": sha_obj,
                    "estado": "pendiente",
                    "motivo": mot,
                    "detalle": det,
                    "canonical_challenge": challenge_str,
                },
                "prev_sha256": prev_sha256,
            }
            entry["entry_sha256"] = calcular_entry_sha256(entry)

            with open(ledger_path, "a", encoding="utf-8") as lf:
                lf.write(json.dumps(entry, ensure_ascii=False) + "\n")
                lf.flush()
                os.fsync(lf.fileno())

        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    return {
        "ok": True,
        "status": "pendiente",
        "hitl_id": hitl_id,
        "proyecto": p_slug,
        "canonical_challenge": challenge_str,
        "entry": entry,
    }, 0


def registrar_autorizacion(
    hitl_id: str,
    decision: str = "aprobada",
    firma: str = None,
    commit_ref: str = None,
    repo_dir: str = None,
    signers_path: str = ALLOWED_SIGNERS_DEFAULT,
    veto_path: str = None,
    state_dir: str = None,
    motivo: str = "",
    autor: str = None,
    proyecto_slug: str = None,
):
    """Verifica guardas (veto Aurelius / STOP), signers externos, firma SSH y registra decision en ledger."""
    cfg, st, ledger_path, lock_path = _resolver_rutas(state_dir=state_dir, proyecto_slug=proyecto_slug)

    # 1. Comprobar guardas fail-closed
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

    # 2. Validar fichero de signers externos
    ok_signers, det_signers = validar_fichero_signers(signers_path)
    if not ok_signers:
        return {"ok": False, "status": "signers_invalido", "motivo": det_signers}, 2

    # Normalizar decision
    decision_norm = decision.strip().lower()
    if decision_norm in ("aprobada", "aprobado", "aprobar", "ok", "si"):
        decision_valida = "aprobada"
    elif decision_norm in ("rechazada", "rechazado", "rechazar", "no"):
        decision_valida = "rechazada"
    else:
        decision_valida = "aprobada"

    with open(lock_path, "a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            # 3. Comprobar cadena actual
            cadena_pre = verificar_cadena(ledger_path=ledger_path)
            if not cadena_pre.get("ok"):
                return {"ok": False, "status": "cadena_invalida", "motivo": cadena_pre.get("motivo")}, 2

            peticiones = cadena_pre.get("peticiones", {})
            if hitl_id not in peticiones:
                return {"ok": False, "status": "no_encontrado", "motivo": f"no existe {hitl_id}"}, 2

            pet = peticiones[hitl_id]
            if pet.get("estado") in ("aprobada", "rechazada"):
                return {
                    "ok": False,
                    "status": "replay_rechazado",
                    "motivo": f"{hitl_id} ya resuelta ({pet.get('estado')})",
                }, 2

            # 4. Verificar firma criptografica
            challenge_str = pet.get("canonical_challenge") or canonical_challenge(pet)
            metodo = None
            firmante = None
            detalle_firma = None

            if firma:
                ok_sig, det_sig = verificar_firma_detached(challenge_str, firma, signers_path=signers_path)
                if not ok_sig:
                    return {"ok": False, "status": "firma_rechazada", "motivo": det_sig}, 2
                metodo = "detached_ssh"
                firmante = det_sig.get("firmante", "autorizado")
                detalle_firma = det_sig.get("detalle", "")
            elif commit_ref:
                repo = repo_dir or os.environ.get("FACTORY_REPO") or cfg.get("repo_dir")
                ok_commit, det_commit = verificar_firma_commit(repo, commit_ref=commit_ref, signers_path=signers_path)
                if not ok_commit:
                    return {"ok": False, "status": "firma_rechazada", "motivo": det_commit}, 2
                metodo = "commit_ssh"
                firmante = "commit:" + str(commit_ref)
                detalle_firma = det_commit
            else:
                return {"ok": False, "status": "firma_rechazada", "motivo": "sin firma detached ni commit_ref"}, 2

            # 5. Escribir evento en el ledger
            next_seq = cadena_pre.get("total", 0) + 1
            with open(ledger_path, "r", encoding="utf-8") as lf:
                lines = [l.strip() for l in lf if l.strip()]
                last_entry = json.loads(lines[-1]) if lines else {}
                prev_sha256 = last_entry.get("entry_sha256", "GENESIS")

            ahora = round(time.time(), 3)
            firma_resumen = str(firma).strip() if firma else f"commit:{commit_ref}"
            if len(firma_resumen) > 300:
                firma_resumen = firma_resumen[:290] + "...[truncada]"

            entry = {
                "seq": next_seq,
                "ts": ahora,
                "tipo": "autorizacion",
                "hitl_id": hitl_id,
                "datos": {
                    "decision": decision_valida,
                    "metodo": metodo,
                    "firmante": firmante,
                    "autor": entrada.scrub(autor or firmante or "desconocido"),
                    "motivo": entrada.scrub(motivo or f"decision {decision_valida}"),
                    "detalle_firma": entrada.scrub(detalle_firma or ""),
                    "firma": entrada.scrub(firma_resumen),
                },
                "prev_sha256": prev_sha256,
            }
            entry["entry_sha256"] = calcular_entry_sha256(entry)

            with open(ledger_path, "a", encoding="utf-8") as lf:
                lf.write(json.dumps(entry, ensure_ascii=False) + "\n")
                lf.flush()
                os.fsync(lf.fileno())

            # 6. Post-verificacion inmediata de la cadena
            cadena_post = verificar_cadena(ledger_path=ledger_path)
            if not cadena_post.get("ok"):
                return {"ok": False, "status": "cadena_invalida", "motivo": "fallo verificacion tras append"}, 2

        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    return {
        "ok": True,
        "status": "autorizacion_registrada",
        "hitl_id": hitl_id,
        "decision": decision_valida,
        "firmante": firmante,
        "entry": entry,
    }, 0


def listar_peticiones(state_dir: str = None, proyecto_slug: str = None, estado: str = None, ledger_path: str = None) -> PetitionList:
    """Devuelve la lista de peticiones reconstruidas desde el ledger y sus estadisticas agregadas."""
    cadena = verificar_cadena(state_dir=state_dir, proyecto_slug=proyecto_slug, ledger_path=ledger_path)
    peticiones = list(cadena.get("peticiones", {}).values())

    if estado:
        peticiones = [p for p in peticiones if p.get("estado") == estado]

    return PetitionList(peticiones, estadisticas=cadena.get("estados", {}))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Puntos de autorizacion humana firmada (SIG-HITL) con ledger encadenado.")
    sub = ap.add_subparsers(dest="subcomando")

    # Solicitar
    p_sol = sub.add_parser("solicitar", help="Emite un nuevo reto SIG-HITL")
    p_sol.add_argument("--proyecto", default=None)
    p_sol.add_argument("--task-id", default="")
    p_sol.add_argument("--paso", default="")
    p_sol.add_argument("--accion", default="")
    p_sol.add_argument("--sha-objetivo", default="")
    p_sol.add_argument("--motivo", default="")
    p_sol.add_argument("--detalle", default="")
    p_sol.add_argument("--hitl-id", default=None)
    p_sol.add_argument("--state-dir", default=None)
    p_sol.add_argument("--json", action="store_true")

    # Autorizar
    p_aut = sub.add_parser("autorizar", help="Registra autorizacion firmada por SSH")
    p_aut.add_argument("hitl_id_pos", nargs="?", default=None)
    p_aut.add_argument("--hitl-id", default=None)
    p_aut.add_argument("--decision", default="aprobada")
    p_aut.add_argument("--firma", default=None)
    p_aut.add_argument("--commit", default=None)
    p_aut.add_argument("--repo-dir", default=None)
    p_aut.add_argument("--signers", default=ALLOWED_SIGNERS_DEFAULT)
    p_aut.add_argument("--veto-path", default=None)
    p_aut.add_argument("--state-dir", default=None)
    p_aut.add_argument("--motivo", default="")
    p_aut.add_argument("--autor", default=None)
    p_aut.add_argument("--proyecto", default=None)
    p_aut.add_argument("--json", action="store_true")

    # Verificar cadena
    p_ver = sub.add_parser("verificar-cadena", help="Verifica integridad de hitl-ledger.jsonl")
    p_ver.add_argument("--state-dir", default=None)
    p_ver.add_argument("--proyecto", default=None)
    p_ver.add_argument("--json", action="store_true")

    # Listar
    p_lis = sub.add_parser("listar", help="Lista las peticiones HITL y su estado")
    p_lis.add_argument("--estado", default=None)
    p_lis.add_argument("--proyecto", default=None)
    p_lis.add_argument("--state-dir", default=None)
    p_lis.add_argument("--json", action="store_true")

    a = ap.parse_args(argv)

    if a.subcomando == "solicitar":
        res, rc = emitir_peticion(
            proyecto_slug=a.proyecto,
            task_id=a.task_id,
            paso=a.paso,
            accion=a.accion,
            sha_objetivo=a.sha_objetivo,
            motivo=a.motivo,
            detalle=a.detalle,
            hitl_id=a.hitl_id,
            state_dir=a.state_dir,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2 if not a.json else None))
        return rc

    elif a.subcomando == "autorizar":
        target_id = a.hitl_id or a.hitl_id_pos
        if not target_id:
            res = {"ok": False, "status": "error", "motivo": "hitl_id requerido"}
            print(json.dumps(res, ensure_ascii=False))
            return 2
        res, rc = registrar_autorizacion(
            hitl_id=target_id,
            decision=a.decision,
            firma=a.firma,
            commit_ref=a.commit,
            repo_dir=a.repo_dir,
            signers_path=a.signers,
            veto_path=a.veto_path,
            state_dir=a.state_dir,
            motivo=a.motivo,
            autor=a.autor,
            proyecto_slug=a.proyecto,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2 if not a.json else None))
        return rc

    elif a.subcomando == "verificar-cadena":
        res = verificar_cadena(state_dir=a.state_dir, proyecto_slug=a.proyecto)
        print(json.dumps(dict(res), ensure_ascii=False, indent=2 if not a.json else None))
        return 0 if res.get("ok") else 2

    elif a.subcomando == "listar":
        pets = listar_peticiones(state_dir=a.state_dir, proyecto_slug=a.proyecto, estado=a.estado)
        res = {
            "ok": True,
            "total": len(pets),
            "estadisticas": pets.estadisticas,
            "peticiones": list(pets),
        }
        print(json.dumps(res, ensure_ascii=False, indent=2 if not a.json else None))
        return 0

    else:
        ap.print_help()
        return 0


if __name__ == "__main__":
    sys.exit(main())
