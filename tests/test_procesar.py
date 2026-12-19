#!/usr/bin/env python3
"""Prueba T8 (sin modelos): `nucleo/procesar.py --dry-run`.
Verifica que:
- Los parches de Dependabot van por `expres` con coste 0,00 $ (sin modelo).
- Los errores de Loki van por `explorar` con coste estimado 0,50 $.
- Las decisiones de Ignacio van por `telegram_decision` con coste 0,00 $.
- Como maximo UNA entrada `spec` al dia pasa a `spec_writer` (~1,70 $) y las demas quedan en `en_cola_spec` (0,00 $).
- Si el gasto diario ya alcanza el tope (5 $/proyecto), no programa ninguna accion con modelos (`posponer_tope`).
- Nunca construye sin `/aprobar` (`construye_sin_aprobar == False`)."""
import os
os.environ.setdefault("FACTORY_MAX_SPECS_DIA", "1")  # el test verifica la regla de cupo con 1; el valor por defecto real es 5
import json
import os
import subprocess
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NUCLEO = os.path.join(RAIZ, "nucleo")
fallos = []


def ok(cond, msg):
    if not cond:
        fallos.append(msg)


with tempfile.TemporaryDirectory() as tmp:
    proy_dir = os.path.join(tmp, "demo-proc")
    st_dir = os.path.join(tmp, "state")
    sp_dir = os.path.join(tmp, "specs")
    os.makedirs(os.path.join(proy_dir, ".factory"), exist_ok=True)
    os.makedirs(os.path.join(st_dir, "runs"), exist_ok=True)
    os.makedirs(sp_dir, exist_ok=True)

    ficha_path = os.path.join(proy_dir, ".factory", "proyecto.json")
    json.dump({
        "slug": "demo-proc",
        "nombre": "Demo Procesador",
        "repo": "LyAi-labs/demo-proc",
        "repo_dir": proy_dir,
        "rama_principal": "main",
        "specs_dir": sp_dir,
        "state_dir": st_dir,
        "vivo_dir": None,
        "profundidad": "completa",
        "topes_usd": {"dia_proyecto": 5, "dia_total": 15},
        "fuentes_entrada": {"dependabot": True, "loki_containers": []},
        "pruebas": {"comandos": []},
        "despliegue": {"modo": "a mano"},
        "riesgo": {"sensible": [], "siempre_4": []},
    }, open(ficha_path, "w", encoding="utf8"))

    inbox = {
        "generated_at": "2026-11-04T22:00:00Z",
        "proyecto": "demo-proc",
        "body": {
            "sources": {},
            "items": [
                {"fingerprint": "aa1111111111", "kind": "vulnerabilidad", "source": "dependabot", "severity": "high", "title": "nanoid (npm): 1 alertas", "detail": "parche disponible: 3.3.18", "count": 1},
                {"fingerprint": "bb2222222222", "kind": "error", "source": "loki", "severity": "medium", "title": "demo_app: 18 lineas de error en 15m", "detail": "", "count": 18},
                {"fingerprint": "cc3333333333", "kind": "seguridad", "source": "aurelius", "severity": "high", "title": "SEC-020 · DECISIÓN-IGNACIO", "detail": "ventana mantenimiento", "count": 1},
                {"fingerprint": "dd4444444444", "kind": "seguridad", "source": "aurelius", "severity": "critical", "title": "SEC-023 · REAL", "detail": "revisar privacidad", "count": 1},
                {"fingerprint": "ee5555555555", "kind": "seguridad", "source": "aurelius", "severity": "high", "title": "SEC-016 · REAL", "detail": "segunda spec candidata", "count": 1},
            ],
        },
    }
    json.dump(inbox, open(os.path.join(st_dir, "inbox.json"), "w", encoding="utf8"))

    # 1 · Dry-run dentro del tope
    r = subprocess.run([sys.executable, os.path.join(NUCLEO, "procesar.py"), "--proyecto", ficha_path, "--dry-run", "--json"], capture_output=True, text=True)
    ok(r.returncode == 0, f"procesar.py --dry-run fallo: {r.stderr}")
    plan = json.loads(r.stdout)
    por_fp = {x["fingerprint"]: x for x in plan["acciones"]}

    ok(por_fp["aa1111111111"]["accion"] == "expres" and por_fp["aa1111111111"]["coste_estimado_usd"] == 0.0, f"expres mal: {por_fp['aa1111111111']}")
    ok(por_fp["bb2222222222"]["accion"] == "explorar" and por_fp["bb2222222222"]["coste_estimado_usd"] == 0.50, f"explorar mal: {por_fp['bb2222222222']}")
    ok(por_fp["cc3333333333"]["accion"] == "telegram_decision" and por_fp["cc3333333333"]["coste_estimado_usd"] == 0.0, f"decision mal: {por_fp['cc3333333333']}")
    ok(por_fp["dd4444444444"]["accion"] == "spec_writer" and por_fp["dd4444444444"]["coste_estimado_usd"] == 1.70, f"primera spec mal: {por_fp['dd4444444444']}")
    ok(por_fp["ee5555555555"]["accion"] == "en_cola_spec" and por_fp["ee5555555555"]["coste_estimado_usd"] == 0.0, f"segunda spec debio quedar en_cola_spec: {por_fp['ee5555555555']}")
    ok(plan["coste_estimado_lote_usd"] == 2.20, f"coste lote esperado 2.20, dio {plan['coste_estimado_lote_usd']}")
    ok(plan["construye_sin_aprobar"] is False, "construye_sin_aprobar debe ser False")

    # 2 · Si el tope del proyecto es 0 $, ninguna accion con modelo se programa
    r_tope = subprocess.run([sys.executable, os.path.join(NUCLEO, "procesar.py"), "--proyecto", ficha_path, "--dry-run", "--json"],
                            capture_output=True, text=True, env={**os.environ, "FACTORY_TOPE_DIA": "0"})
    plan_tope = json.loads(r_tope.stdout)
    ok(plan_tope["coste_estimado_lote_usd"] == 0.0 and all(not x["usa_modelo"] for x in plan_tope["acciones"]), f"con tope 0 no debe usar modelos: {plan_tope}")

# 3 · Dry-run sobre un proyecto sin entradas (no se lee ningun servidor real)
r_dnb = subprocess.run([sys.executable, os.path.join(NUCLEO, "procesar.py"), "--proyecto", "demo-sin-entradas", "--dry-run", "--json"], capture_output=True, text=True)
ok(r_dnb.returncode == 0, f"dry-run lyai-dnbculture fallo: {r_dnb.stderr}")
plan_dnb = json.loads(r_dnb.stdout)
ok(plan_dnb["total_entradas"] >= 0 and sum(1 for x in plan_dnb["acciones"] if x["accion"] == "spec_writer") <= 1, f"plan dnbculture invalido: {plan_dnb}")

print(f"T8 OK: procesador diario dry-run verificado (lote dnbculture={plan_dnb['coste_estimado_lote_usd']}$ <= {plan_dnb['tope_proyecto_usd']}$) · fallos={len(fallos)} {fallos}")
sys.exit(1 if fallos else 0)
