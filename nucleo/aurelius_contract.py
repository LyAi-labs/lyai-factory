#!/usr/bin/env python3
"""Conexión e implementación del contrato formal con Aurelius (docs/contratos/aurelius.md).
Permite notificar al canal <FACTORY_CHANNELS_DIR>/Aurelius.jsonl ante anomalías de seguridad."""

import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import datetime
import json
import os

AURELIUS_CHANNEL = os.environ.get("AURELIUS_CHANNEL_FILE", str(R.CHANNELS_DIR / "Aurelius.jsonl"))


def formatear_mensaje_aurelius(rol, prioridad, slug_proyecto, contexto, comando_verif, que_falla, run_id=None):
    """Genera la estructura JSON obligatoria según contrato y AUR-065."""
    ahora = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    flag_id = f"SEC-PROPOSED-{slug_proyecto}-{rol}"
    contenido = (
        f"[AUR-065] Contexto={contexto}. Qué falla={que_falla}. "
        f"Verificable: {comando_verif}. Qué se ha hecho=Registrado en canal de auditoría formal."
    )
    return {
        "timestamp": ahora,
        "from": f"factory-{rol}",
        "to": "aurelius",
        "msg_type": "alert",
        "status": "open",
        "priority": prioridad,
        "flag_id": flag_id,
        "context": contexto,
        "run": run_id,
        "content": contenido
    }


def emitir_alerta_aurelius(rol, prioridad, slug_proyecto, contexto, comando_verif, que_falla, run_id=None, canal_path=None):
    """Escribe una línea atómica en el canal de Aurelius respetando el contrato."""
    msg = formatear_mensaje_aurelius(rol, prioridad, slug_proyecto, contexto, comando_verif, que_falla, run_id)
    dest = canal_path or AURELIUS_CHANNEL
    os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
    with open(dest, "a", encoding="utf-8") as f:
        f.write(json.dumps(msg, ensure_ascii=False) + "\n")
    return msg
