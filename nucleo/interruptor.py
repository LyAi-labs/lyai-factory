#!/usr/bin/env python3
"""Interruptor general de la Factoria IA de LyAi (Ignacio, 2026-11-29).

Apagada = existe <STATE_ROOT>/STOP (el mismo fichero que ya respetan orquestar, bucle y cerrar).
Con la Factoria apagada, todo proyecto y agente trabaja en modo TRADICIONAL.

  factoria estado            -> una linea: encendida/apagada, desde cuando y por que
  factoria off "motivo"      -> apaga (escribe STOP con fecha, motivo y quien)
  factoria on                -> enciende (borra STOP)
  factoria estado --json     -> estado en JSON (para hooks y bot)
  factoria pase <horas> "motivo" -> PASE DE PRUEBAS (Ignacio, 2026-12-10): con la Factoria apagada para todos,
                                    imprime un token; solo el proceso que exporte FACTORY_PASE=<token> la ve
                                    encendida, hasta que caduca (maximo 8 h). Veto de Aurelius y topes siguen igual.
  factoria pase --revocar    -> anula el pase al momento
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import datetime
import getpass
import hashlib
import json
import secrets
import time
import os
import subprocess
import sys

STATE_ROOT = str(R.STATE_DIR)
STOP = os.path.join(STATE_ROOT, "STOP")
PASE = os.path.join(STATE_ROOT, "PASE.json")
PASE_MAX_H = 8
NOTIFY = R.NOTIFY_CMD
AVISO_TRADICIONAL = "Sigue en modo tradicional: propon, dev-xplain si se ve, aplica solo tras «aplica»."


def estado():
    """{'encendida': bool, 'desde': str|None, 'motivo': str|None, 'quien': str|None}"""
    if not os.path.exists(STOP):
        return {"encendida": True, "desde": None, "motivo": None, "quien": None}
    info = {}
    try:
        with open(STOP, encoding="utf8") as f:
            txt = f.read().strip()
        info = json.loads(txt) if txt.startswith("{") else {"motivo": txt or None}
    except (OSError, ValueError):
        pass
    if not info.get("desde"):
        try:
            info["desde"] = datetime.datetime.fromtimestamp(
                os.path.getmtime(STOP), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except OSError:
            info["desde"] = None
    return {"encendida": False, "desde": info.get("desde"), "motivo": info.get("motivo"), "quien": info.get("quien")}


def pase_activo():
    """True solo si ESTE proceso trae FACTORY_PASE con el token del pase vigente (se guarda su sha256, no el token)."""
    tok = os.environ.get("FACTORY_PASE", "")
    if not tok:
        return False
    try:
        with open(PASE, encoding="utf8") as f:
            p = json.load(f)
    except (OSError, ValueError):
        return False
    return (time.time() < float(p.get("caduca", 0))
            and secrets.compare_digest(p.get("sha256", ""), hashlib.sha256(tok.encode()).hexdigest()))


def crear_pase(horas, motivo, quien=None):
    horas = min(float(horas), PASE_MAX_H)
    tok = secrets.token_urlsafe(24)
    datos = {"sha256": hashlib.sha256(tok.encode()).hexdigest(), "caduca": time.time() + horas * 3600,
             "caduca_utc": datetime.datetime.fromtimestamp(time.time() + horas * 3600, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "motivo": motivo or "pruebas", "quien": quien or getpass.getuser()}
    R.dir_privado(STATE_ROOT)
    fd = os.open(PASE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf8") as f:
        json.dump(datos, f, ensure_ascii=False)
    _avisar(f"🧪 Pase de pruebas de la Factoría hasta {datos['caduca_utc']} ({datos['motivo']}). Para el resto sigue APAGADA.")
    return tok, datos


def revocar_pase():
    if os.path.exists(PASE):
        os.remove(PASE)
        return True
    return False


def stop_activo(state_dir=None):
    """Lo que miran orquestar, cerrar y bucle. El STOP de un proyecto concreto manda siempre; el STOP global
    se salta solo con un pase de pruebas valido en el entorno de este proceso."""
    if state_dir:
        local = os.path.join(state_dir, "STOP")
        if os.path.abspath(local) != os.path.abspath(STOP) and os.path.exists(local):
            return True
    return os.path.exists(STOP) and not pase_activo()


def apagada():
    return not estado()["encendida"] and not pase_activo()


def linea(e=None):
    e = e or estado()
    if e["encendida"]:
        return "🟢 Factoría ENCENDIDA (cada proyecto usa su modo de /modo)."
    return (f"🔌 Factoría APAGADA desde {e['desde'] or '?'}"
            f" ({e['motivo'] or 'sin motivo'}{', ' + e['quien'] if e['quien'] else ''}). {AVISO_TRADICIONAL}")


def _avisar(texto):
    # Solo con el estado real: las pruebas (FACTORY_STATE_ROOT temporal) no avisan a Ignacio.
    if NOTIFY and not os.environ.get("FACTORY_TEST") and os.access(NOTIFY, os.X_OK):
        try:
            subprocess.run([NOTIFY, texto], timeout=20, capture_output=True)
        except Exception:
            pass


def apagar(motivo="", quien=None):
    R.dir_privado(STATE_ROOT)
    datos = {"desde": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "motivo": motivo or "apagada por Ignacio", "quien": quien or getpass.getuser()}
    R.escribir_privado(STOP, json.dumps(datos, ensure_ascii=False))
    _avisar("🔌 " + linea())
    return estado()


def encender():
    if os.path.exists(STOP):
        os.remove(STOP)
        _avisar("🟢 Factoría ENCENDIDA de nuevo: cada proyecto vuelve a su modo.")
    return estado()


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    orden = a[0] if a else "estado"
    if orden in ("off", "apagar", "apaga"):
        print(linea(apagar(" ".join(x for x in a[1:] if not x.startswith("--")))))
    elif orden in ("on", "encender", "enciende"):
        print(linea(encender()))
    elif orden == "pase":
        if "--revocar" in a:
            print("Pase revocado." if revocar_pase() else "No había pase.")
        else:
            try:
                horas = float(a[1])
            except (IndexError, ValueError):
                print('uso: factoria pase <horas> "motivo"')
                return 2
            tok, d = crear_pase(horas, " ".join(a[2:]))
            print(f"export FACTORY_PASE={tok}")
            print(f"# válido hasta {d['caduca_utc']} solo para quien exporte ese token; para los demás sigue APAGADA", file=sys.stderr)
    elif orden in ("estado", "status"):
        e = estado()
        print(json.dumps(e, ensure_ascii=False) if "--json" in a else linea(e))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
