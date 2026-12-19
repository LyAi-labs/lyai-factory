#!/usr/bin/env python3
"""procesar · procesador diario de la Factoria por proyecto (sin cron hasta el OK de Ignacio).

Por cada entrada del inbox:
- `expres`: genera spec de parche con plantilla (`expres.py`), sin modelos ni coste (0,00 $).
- `investigar`: lanza `explorar.py` (solo lectura, tope 0,50 $) si entra en el tope diario.
- `decision`: avisa al responsable humano por `FACTORY_NOTIFY_CMD`, sin modelos (0,00 $).
- `spec`: genera como maximo MAX_SPECS_DIA (5, FACTORY_MAX_SPECS_DIA) specs al dia con Spec writer (`siguiente.py`, ~1,70 $ est. / tope 3,00 $) dentro del tope (100 €/proyecto y 100 € total, coste estimado).
Nunca construye sin `/aprobar` de Ignacio.

Uso:
  procesar.py [--proyecto <slug>] --dry-run [--json]
  procesar.py [--proyecto <slug>] [--ejecutar-modelos]
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import time

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import analizar as A  # noqa: E402
import proyecto  # noqa: E402

_s = importlib.util.spec_from_file_location("orq", os.path.join(F, "orquestar.py"))
orq = importlib.util.module_from_spec(_s)
_s.loader.exec_module(orq)

COSTE_EST_EXPLORAR = 0.50
COSTE_EST_SPEC = 1.70
MAX_SPECS_DIA = int(os.environ.get("FACTORY_MAX_SPECS_DIA", "5"))  # coste real ~0,01 $ por spec; antes 1/dia
TOPE_PASO_SPEC = 3.00


def _leer_json(ruta, defecto):
    try:
        with open(ruta, encoding="utf8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defecto


_RX_FICHERO = re.compile(r"[\w./-]+\.(?:py|js|jsx|ts|tsx|json|md|sh|ya?ml|css|html|sql|toml)\b|(?:^|\s)/?[\w-]+/[\w./-]+")
_RX_SINTOMA = re.compile(r"\b(?:error|errores|falla|fallo|traceback|excepci[oó]n|exception|crash|timeout|500|404|403|"
                         r"keyerror|typeerror|valueerror|lento|latencia|no carga|no funciona|roto|rompe|cve-\d+|ghsa-)", re.I)
_RX_METRICA = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|ms|s\b|seg|mb|gb|kb|\$|€|x\b|req)", re.I)
_GENERICAS = {"mejorar", "mejora", "arreglar", "arreglo", "revisar", "cosas", "todo", "algo", "optimizar", "cambiar",
              "actualizar", "varios", "general", "fix", "update", "improve", "mejoras", "tarea", "pendiente"}


def evaluar_ambiguedad(item, state_dir=None):
    """Chequeo determinista (sin modelo, 0,00 $) de si una entrada del inbox es demasiado vaga para el Spec writer."""
    item = item or {}
    titulo = str(item.get("title") or item.get("titulo") or "").strip()
    detalle = str(item.get("detail") or item.get("detalle") or "").strip()
    texto = f"{titulo}\n{detalle}".strip()
    fp = str(item.get("fingerprint") or "")
    if state_dir and fp and os.path.exists(os.path.join(state_dir, "exploraciones", f"{fp[:12]}.json")):
        return {"ambigua": False, "motivos": [], "preguntas": []}
    if _RX_FICHERO.search(texto) or _RX_SINTOMA.search(texto) or _RX_METRICA.search(texto):
        return {"ambigua": False, "motivos": [], "preguntas": []}
    motivos = []
    palabras = re.findall(r"\w+", texto.lower())
    if not texto:
        motivos.append("entrada vacia")
    elif len(palabras) < 6 or all(p in _GENERICAS or len(p) <= 3 for p in palabras):
        motivos.append("titulo generico sin detalle")
    if len(detalle) < 20:
        motivos.append("sin detalle")
    motivos.append("sin referencia a fichero, sintoma o metrica")
    if len(motivos) == 1 and texto and len(palabras) >= 6 and len(detalle) >= 20:
        return {"ambigua": False, "motivos": [], "preguntas": []}
    preguntas = [
        "¿Que fichero, pantalla o componente concreto hay que cambiar?",
        "¿Que sintoma o error se observa ahora (mensaje, pasos para reproducirlo)?",
        "¿Como sabremos que esta resuelto (criterio o metrica verificable)?",
    ]
    return {"ambigua": True, "motivos": motivos, "preguntas": preguntas[:3]}


def planificar(slug_o_ruta=None):
    """Calcula que haria el procesador diario con cada entrada del inbox y su coste estimado, sin efectos secundarios."""
    cfg = proyecto.cargar(slug_o_ruta)
    st = cfg["state_dir"]
    inbox_path = os.path.join(st, "inbox.json")
    items = (_leer_json(inbox_path, {}).get("body") or {}).get("items", [])
    specs = A.specs_existentes(cfg["specs_dir"])
    desc = A.leer_descartadas(st)
    vig = set((cfg.get("riesgo") or {}).get("paquetes_vigilados") or []) | A.VIGILADOS_BASE
    intentadas = _leer_json(os.path.join(st, "intentadas.json"), {})
    notificadas = _leer_json(os.path.join(st, "notificadas.json"), {})

    ahora = time.time()
    specs_hoy = sum(
        1 for v in intentadas.values()
        if isinstance(v, dict) and ahora - float(v.get("t") or 0) < 86400 and v.get("estado") == "SPEC_LISTA"
    )
    spec_asignada = specs_hoy >= MAX_SPECS_DIA

    gastado_proy = round(orq.gastado_24h(st), 2)
    gastado_total = round(orq.gastado_24h_total() if hasattr(orq, "gastado_24h_total") else gastado_proy, 2)
    tope_proy = float(cfg["topes_usd"]["dia_proyecto"])
    tope_total = float(cfg["topes_usd"]["dia_total"])
    coste_acum = 0.0

    # Ordenar por gravedad para que la spec del dia sea siempre la mas grave
    analizadas = [
        (A.analizar(it, specs, state_dir=st, repo_dir=cfg.get("repo_dir"), rama_principal=cfg.get("rama_principal", "main"), vigilados=vig, descartadas=desc), it)
        for it in items
    ]
    # Doble Via: a igual gravedad, el modo express va primero (carril rapido); nunca adelanta a una mas grave
    analizadas.sort(key=lambda par: (A.ORDEN.get(par[0]["gravedad"], 9), par[0].get("modo") != "express"))

    acciones = []
    for a, it in analizadas:
        fp = a["fingerprint"]
        dest = a["destino"]
        est = a["estado"]
        base = {
            "fingerprint": fp,
            "titulo": a["titulo"],
            "gravedad": a["gravedad"],
            "fuente": a["fuente"],
            "destino": dest,
            "estado": est,
            "modo": a.get("modo") or "factoria",
        }
        if base["modo"] == "express":
            base["via_rapida"] = True  # FTD; sigue sin construir sin /aprobar
        elif base["modo"] == "visual":
            base["evidencia_visual_obligatoria"] = True  # mockup dev-xplain antes/despues y «aplica»
        elif base["modo"] == "blindado":
            base["revisores_obligatorios"] = len(orq.router.REVISORES)
        if est != "nueva" or dest == "duplicada":
            acciones.append({
                **base,
                "accion": "omitir",
                "usa_modelo": False,
                "coste_estimado_usd": 0.0,
                "motivo": f"estado={est} ({a['motivo']})",
            })
            continue

        if dest == "expres":
            acciones.append({
                **base,
                "accion": "expres",
                "comando": f"python3 nucleo/expres.py {fp}",
                "usa_modelo": False,
                "coste_estimado_usd": 0.0,
                "motivo": "parche de dependencia con plantilla, sin modelo",
            })
        elif dest == "decision":
            if fp in notificadas:
                acciones.append({
                    **base,
                    "accion": "omitir",
                    "usa_modelo": False,
                    "coste_estimado_usd": 0.0,
                    "motivo": "decision ya enviada a Ignacio por Telegram",
                })
            else:
                acciones.append({
                    **base,
                    "accion": "telegram_decision",
                    "comando": R.NOTIFY_CMD or "(FACTORY_NOTIFY_CMD sin configurar)",
                    "usa_modelo": False,
                    "coste_estimado_usd": 0.0,
                    "motivo": "notificar decision pendiente a Ignacio por Telegram",
                })
        elif dest == "investigar":
            exp_file = os.path.join(st, "exploraciones", f"{fp[:12]}.json")
            if os.path.exists(exp_file):
                acciones.append({
                    **base,
                    "accion": "omitir",
                    "usa_modelo": False,
                    "coste_estimado_usd": 0.0,
                    "motivo": "hallazgo de exploracion ya guardado",
                })
            elif gastado_proy + coste_acum + COSTE_EST_EXPLORAR <= tope_proy and gastado_total + coste_acum + COSTE_EST_EXPLORAR <= tope_total:
                coste_acum = round(coste_acum + COSTE_EST_EXPLORAR, 2)
                acciones.append({
                    **base,
                    "accion": "explorar",
                    "comando": f"python3 nucleo/explorar.py {fp}",
                    "usa_modelo": True,
                    "coste_estimado_usd": COSTE_EST_EXPLORAR,
                    "motivo": "Explorador en modo solo lectura (tope 0,50 $)",
                })
            else:
                acciones.append({
                    **base,
                    "accion": "posponer_tope",
                    "usa_modelo": False,
                    "coste_estimado_usd": 0.0,
                    "motivo": f"superaria el tope diario ({tope_proy:.2f} $/proyecto)",
                })
        elif dest == "spec":
            if fp in intentadas:
                acciones.append({
                    **base,
                    "accion": "omitir",
                    "usa_modelo": False,
                    "coste_estimado_usd": 0.0,
                    "motivo": "ya intentada por Spec writer",
                })
            elif spec_asignada:
                acciones.append({
                    **base,
                    "accion": "en_cola_spec",
                    "usa_modelo": False,
                    "coste_estimado_usd": 0.0,
                    "motivo": f"cupo de {MAX_SPECS_DIA} specs/dia con Spec writer ya cubierto",
                })
            elif gastado_proy + coste_acum + COSTE_EST_SPEC <= tope_proy and gastado_total + coste_acum + COSTE_EST_SPEC <= tope_total:
                specs_hoy += 1
                spec_asignada = specs_hoy >= MAX_SPECS_DIA
                coste_acum = round(coste_acum + COSTE_EST_SPEC, 2)
                acciones.append({
                    **base,
                    "ambiguedad": evaluar_ambiguedad(it, state_dir=st),  # informativo; no altera accion ni coste
                    "accion": "spec_writer",
                    "comando": "python3 nucleo/siguiente.py",
                    "usa_modelo": True,
                    "coste_estimado_usd": COSTE_EST_SPEC,
                    "tope_paso_usd": TOPE_PASO_SPEC,
                    "motivo": f"hasta {MAX_SPECS_DIA} specs/dia con Spec writer (no construye sin /aprobar)",
                })
            else:
                acciones.append({
                    **base,
                    "accion": "posponer_tope",
                    "usa_modelo": False,
                    "coste_estimado_usd": 0.0,
                    "motivo": f"superaria el tope diario ({tope_proy:.2f} $/proyecto)",
                })

    return {
        "proyecto": cfg["slug"],
        "gastado_24h_usd": gastado_proy,
        "gastado_24h_total_usd": gastado_total,
        "coste_estimado_lote_usd": round(coste_acum, 2),
        "tope_proyecto_usd": tope_proy,
        "tope_total_usd": tope_total,
        "construye_sin_aprobar": False,
        "total_entradas": len(acciones),
        "acciones": acciones,
    }


def ejecutar(plan, cfg, permitir_modelos=False, estricto_ambiguedad=False):
    st = cfg["state_dir"]
    R.dir_privado(st)
    notificadas_path = os.path.join(st, "notificadas.json")
    notificadas = _leer_json(notificadas_path, {})
    resultados = []
    for item in plan["acciones"]:
        acc = item["accion"]
        fp = item["fingerprint"]
        if acc in ("omitir", "en_cola_spec", "posponer_tope"):
            continue
        amb = item.get("ambiguedad") or {}
        if estricto_ambiguedad and acc == "spec_writer" and amb.get("ambigua"):
            resultados.append({"fingerprint": fp, "accion": acc, "estado": "PENDIENTE_ACLARACION",
                               "motivos": amb.get("motivos", []), "preguntas": amb.get("preguntas", [])})
            continue
        if item.get("usa_modelo") and not permitir_modelos:
            resultados.append({"fingerprint": fp, "accion": acc, "estado": "PENDIENTE_OK_IGNACIO", "motivo": "requiere --ejecutar-modelos con OK de Ignacio"})
            continue
        if acc == "expres":
            r = subprocess.run([sys.executable, os.path.join(F, "expres.py"), fp], capture_output=True, text=True, cwd=cfg["repo_dir"])
            resultados.append({"fingerprint": fp, "accion": acc, "rc": r.returncode, "salida": (r.stdout + r.stderr).strip()[:300]})
        elif acc == "telegram_decision":
            msg = f"🏭 Decisión pendiente ({cfg['slug']}):\n{item['titulo']} ({item['gravedad']})\nid: {fp}"
            subprocess.run([R.NOTIFY_CMD or "true", msg, "--tag", "FACTORY-DECISION"], capture_output=True, timeout=60,
                           env={**os.environ, "LYAI_NOTIFY_CHAT_ID": os.environ.get("TG_SUPERGROUP_CHAT_ID", "-1003957820393")})  # al tema Factoría del supergrupo (2026-11-13)
            notificadas[fp] = {"t": time.time(), "titulo": item["titulo"]}
            json.dump(notificadas, open(notificadas_path, "w", encoding="utf8"), ensure_ascii=False, indent=1)
            resultados.append({"fingerprint": fp, "accion": acc, "estado": "NOTIFICADA"})
        elif acc == "explorar":
            r = subprocess.run([sys.executable, os.path.join(F, "explorar.py"), fp], capture_output=True, text=True, cwd=cfg["repo_dir"])
            resultados.append({"fingerprint": fp, "accion": acc, "rc": r.returncode, "salida": (r.stdout + r.stderr).strip()[:300]})
        elif acc == "spec_writer":
            r = subprocess.run([sys.executable, os.path.join(F, "siguiente.py")], capture_output=True, text=True, cwd=cfg["repo_dir"])
            resultados.append({"fingerprint": fp, "accion": acc, "rc": r.returncode, "salida": (r.stdout + r.stderr).strip()[:300]})
    return resultados


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--ejecutar-modelos", action="store_true", help="Requiere OK expreso de Ignacio")
    ap.add_argument("--estricto-ambiguedad", action="store_true", help="retiene como PENDIENTE_ACLARACION las entradas ambiguas antes del Spec writer")
    a = ap.parse_args(argv)

    plan = planificar(a.proyecto)
    if a.dry_run or not a.ejecutar_modelos:
        if a.json:
            print(json.dumps({"modo": "dry-run", **plan}, ensure_ascii=False, indent=1))
        else:
            print(f"=== Procesador diario (dry-run) · proyecto={plan['proyecto']} · gastado_24h={plan['gastado_24h_usd']:.2f}$ / tope={plan['tope_proyecto_usd']:.2f}$ · estimado_lote={plan['coste_estimado_lote_usd']:.2f}$ ===")
            for x in plan["acciones"]:
                print(f"{x['fingerprint'][:12]:12}  {x['destino']:10}  {x['accion']:18}  {x['coste_estimado_usd']:5.2f}$  {x['titulo'][:60]} ({x['motivo']})")
        if a.dry_run:
            return 0

    cfg = proyecto.cargar(a.proyecto)
    res = ejecutar(plan, cfg, permitir_modelos=a.ejecutar_modelos, estricto_ambiguedad=a.estricto_ambiguedad)
    print(json.dumps({"proyecto": cfg["slug"], "resultados": res}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
