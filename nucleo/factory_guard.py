#!/usr/bin/env python3
"""factory-guard · Alerta que salta si la factoria deja de correr (latido > 35 min, STOP o fallo sistematico).

Uso:
  factory-guard.py                  → Comprueba latido y emite alerta si esta parada
  factory-guard.py --check          → Modo silencioso/test (exit 0 si sana, exit 1 si parada)
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
import datetime
import json
import os
import subprocess
import sys

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import proyecto  # noqa: E402

LATIDO_MAX_MIN = 35
ALERT_THROTTLE_HOURS = 2
NOTIFY_SCRIPT = R.NOTIFY_CMD


def comprobar_salud_proyecto(slug, state_dir=None):
    st = state_dir or os.path.join(proyecto.STATE_ROOT, slug)
    lat_file = os.path.join(st, "last-run.json")
    stop_file = os.path.join(st, "STOP")
    ahora = datetime.datetime.now(datetime.timezone.utc)

    if os.path.isfile(stop_file):
        return False, f"Parada manual activa (fichero STOP presente en {slug})"

    if not os.path.isfile(lat_file):
        # Fallback a la raíz de state_root si el cron aún escribe allí
        alt = os.path.join(proyecto.STATE_ROOT, "last-run.json")
        if os.path.isfile(alt):
            lat_file = alt
        else:
            return False, f"Sin fichero de latido (last-run.json ausente en {slug})"

    try:
        with open(lat_file, "r", encoding="utf8") as f:
            lat = json.load(f)
        ts = datetime.datetime.fromisoformat(lat["last_run"].replace("Z", "+00:00"))
        minutos = (ahora - ts).total_seconds() / 60
        if minutos > LATIDO_MAX_MIN:
            return False, f"Latido caducado: hace {minutos:.0f} min (tope {LATIDO_MAX_MIN} min) en {slug}"
        if lat.get("sources_ok", 0) == 0 and lat.get("sources_total", 0) > 0:
            return False, f"0/{lat.get('sources_total')} fuentes operativas en {slug}"
        return True, f"Sana: latido hace {minutos:.0f} min ({lat.get('sources_ok')}/{lat.get('sources_total')} fuentes)"
    except Exception as e:
        return False, f"Error leyendo latido en {slug}: {e}"


def verificar_toda_la_factoria(state_root=None):
    sroot = state_root or proyecto.STATE_ROOT
    if not os.path.isdir(sroot):
        return False, [f"Directorio de estado {sroot} inexistente"]

    problemas = []
    # STOP global = interruptor general apagado a proposito (Ignacio 2026-11-29): no es una averia,
    # no se alerta en cada pasada (el mando avisa una vez al apagar y al encender).
    if os.path.isfile(os.path.join(sroot, "STOP")):
        print("Factoría apagada con el interruptor general: sin alertas.")
        return True, []

    # Comprobar cada proyecto registrado o existente
    proyectos = [p["slug"] for p in proyecto.listar_proyectos()]
    if not proyectos:
        proyectos = ["lyai-ski"]

    for slug in proyectos:
        sano, msg = comprobar_salud_proyecto(slug, os.path.join(sroot, slug))
        if not sano:
            problemas.append(msg)

    sana = len(problemas) == 0
    return sana, problemas


def enviar_alerta(mensaje, notify_bin=NOTIFY_SCRIPT, state_root=None):
    sroot = state_root or proyecto.STATE_ROOT
    throttle_file = os.path.join(sroot, "alerta-guard-throttle.json")
    ahora = datetime.datetime.now(datetime.timezone.utc)

    # Throttling para no spamear
    if os.path.isfile(throttle_file):
        try:
            with open(throttle_file, "r", encoding="utf8") as f:
                th = json.load(f)
            ultimo = datetime.datetime.fromisoformat(th["ts"].replace("Z", "+00:00"))
            if (ahora - ultimo).total_seconds() < ALERT_THROTTLE_HOURS * 3600:
                print(f"[THROTTLED] Alerta silenciada (emitida hace menos de {ALERT_THROTTLE_HOURS}h): {mensaje}")
                return False
        except Exception:
            pass

    # Registrar disparo de alerta
    try:
        os.makedirs(sroot, exist_ok=True)
        with open(throttle_file, "w", encoding="utf8") as f:
            json.dump({"ts": ahora.strftime("%Y-%m-%dT%H:%M:%SZ"), "msg": mensaje}, f)
    except Exception:
        pass

    # Enviar vía notify_script
    if os.path.isfile(notify_bin) and os.access(notify_bin, os.X_OK):
        cmd = [notify_bin, "--tag", "FACTORY-STALE", mensaje]
        res = subprocess.run(cmd, capture_output=True, text=True,  # al tema Factoría del supergrupo (2026-11-13)
                             env={**os.environ, "LYAI_NOTIFY_CHAT_ID": os.environ.get("TG_SUPERGROUP_CHAT_ID", "-1003957820393")})
        return res.returncode == 0
    else:
        print(f"[ALERTA LOCAL] {mensaje} (script {notify_bin} no ejecutable)")
        return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="Guarda de latido y salud de la Factoría IA")
    ap.add_argument("--check", action="store_true", help="Solo comprueba y sale con código 0 o 1")
    ap.add_argument("--notify-bin", default=NOTIFY_SCRIPT, help="Binario de notificación")
    args = ap.parse_args(argv)

    sana, problemas = verificar_toda_la_factoria()
    if sana:
        if not args.check:
            print("OK · Factoría IA saludable (latidos al día en todos los proyectos)")
        return 0

    resumen = " | ".join(problemas)
    print(f"ALERTA · Factoría IA con problemas detectados: {resumen}")
    if not args.check:
        enviar_alerta(f"🚨 ALERTA FACTORÍA IA PARADA:\n{chr(10).join('• ' + p for p in problemas)}", notify_bin=args.notify_bin)
    return 1


if __name__ == "__main__":
    sys.exit(main())
