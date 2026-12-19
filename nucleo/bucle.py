#!/usr/bin/env python3
"""bucle · Ejecutor de cola continua desatendida para la Factoría IA de LyAi.

Toma sucesivamente cada spec de la columna 'Spec', la ejecuta a través de la cadena completa
(Builder, Verificador, Revisores, Approver) y auto-fusiona el cambio en la rama local si es aprobada.
Con --paralelo N (>1) ejecuta a la vez hasta N specs de proyectos distintos o con `## Ficheros` disjuntos;
el cierre (cerrar.py) va siempre serializado con un Lock. Con --paralelo 1 (por defecto) es secuencial.
Se detiene ante:
- Fichero STOP o veto de Aurelius.
- Superación del tope de presupuesto diario.
- Error o rechazo de revisores (tarea escalada a Ignacio).
- Fin de la cola de specs.
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
import concurrent.futures as cf
import os
import re
import subprocess
import sys
import threading
import time

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import orquestar as O  # noqa: E402
import proyecto as P  # noqa: E402
import tablero as T  # noqa: E402


def avisar(t):
    subprocess.run([R.NOTIFY_CMD or "true", t, "--tag", "FACTORY-BUCLE"], capture_output=True, timeout=60,
                   env={**os.environ, "LYAI_NOTIFY_CHAT_ID": os.environ.get("TG_SUPERGROUP_CHAT_ID", "-1003957820393")})  # al tema Factoría del supergrupo (2026-11-13)


def ficheros_de_spec(ruta_spec):
    """Conjunto de rutas declaradas en `## Ficheros` de una spec (vacío si no hay sección o no se puede leer)."""
    try:
        ruta = ruta_spec if os.path.isfile(ruta_spec or "") else os.path.join(ruta_spec, "spec.md")
        with open(ruta, encoding="utf8") as f:
            txt = f.read()
    except (OSError, TypeError):
        return set()
    m = re.search(r"^##\s+Ficheros\s*$(.*?)(?=^##\s|\Z)", txt, re.M | re.S)
    if not m:
        return set()
    out = set()
    for l in m.group(1).splitlines():
        l = l.strip()
        if not l.startswith(("-", "*")):
            continue
        r = re.search(r"`([^`]+)`", l)
        resto = l.lstrip("-* ").split()
        f = r.group(1).strip() if r else (resto[0] if resto else "")
        if f:
            out.add(f)
    return out


def _ruta_spec(tarea, specs_dir=None):
    r = tarea.get("spec") or tarea.get("ruta")
    if r:
        return r
    return os.path.join(specs_dir, f"{tarea.get('fp')}.md") if specs_dir and tarea.get("fp") else ""


def seleccionar_lote_disjunto(pendientes, max_paralelo=1, specs_dir=None):
    """Elige hasta max_paralelo tareas sin colisión: proyectos distintos o `## Ficheros` declarados y disjuntos.
    Una tarea sin ficheros declarados no comparte lote con otra del mismo proyecto. El resto espera a otra ronda."""
    lote, usados = [], {}  # proyecto -> set de ficheros (None = proyecto bloqueado entero)
    for t in pendientes:
        if len(lote) >= max(1, int(max_paralelo)):
            break
        proy = t.get("proyecto") or ""
        fs = ficheros_de_spec(_ruta_spec(t, specs_dir))
        if proy in usados:
            prev = usados[proy]
            if prev is None or not fs or prev & fs:
                continue
            prev |= fs
        else:
            usados[proy] = set(fs) if fs else None
        lote.append(t)
    return lote


def procesar_tarea(tarea, slug, cfg, lock_cerrar):
    """Aprueba/orquesta una tarea y, si queda en Tu OK, la cierra con cerrar.py bajo lock_cerrar.
    Devuelve False si cerrar.py falla (el bucle se detiene)."""
    fp = tarea.get("fp")
    tit = tarea.get("t", fp)
    env = dict(os.environ)
    env["FACTORY_PROJECT"] = slug
    env["FACTORY_AUTONOMIA"] = "full"
    t0 = time.time()
    subprocess.run([sys.executable, os.path.join(F, "aprobar.py"), fp, "--proyecto", slug],
                   capture_output=True, text=True, env=env, cwd=cfg["repo_dir"])
    dur = round(time.time() - t0, 1)
    ok = True
    with lock_cerrar:  # lectura del tablero + cerrar serializados: nunca dos cherry-pick a la vez en main
        cols_post = dict(T.tablero(slug)["cols"])
        # Si quedó en Tu OK (por modo manual de despliegue), auto-fusionar a rama local
        en_tu_ok = next((t for t in cols_post.get("Tu OK", []) if t.get("fp") == fp), None)
        if en_tu_ok:
            run_id = en_tu_ok.get("run") or en_tu_ok.get("rama")
            print(f"  • Aprobada por 4/4 revisores ({dur}s). Auto-fusionando «{tit}» ({run_id}) en rama local...")
            r_c = subprocess.run([sys.executable, os.path.join(F, "cerrar.py"), run_id, "--proyecto", slug], capture_output=True, text=True)
            if r_c.returncode == 0:
                print(f"  ✓ Fusionada limpiamente en {cfg.get('rama_principal', 'main')}.")
            else:
                print(f"  ⚠️ Error en cerrar.py: {r_c.stderr or r_c.stdout}")
                ok = False
    # Si quedó en Escalado, apartar para revisión humana y continuar con la siguiente
    en_escalado = next((t for t in cols_post.get("Escalado", []) if t.get("fp") == fp), None)
    if en_escalado:
        print(f"⚠️ La tarea «{tit}» ({fp}) quedó en ESCALADO. Queda apartada en el tablero; la factoría continúa con la siguiente.")
        avisar(f"🏭 Factoría: Tarea escalada a Ignacio: {tit} ({fp})")
    return ok


def ejecutar_cola(slug="lyai-ski", max_tareas=20, paralelo=1):
    cfg = P.cargar(slug)
    st = cfg["state_dir"]
    tope_dia = float(cfg["topes_usd"]["dia_proyecto"])
    paralelo = max(1, int(paralelo or 1))
    lock_cerrar = threading.Lock()
    print(f"=== Bucle Autónomo de la Factoría IA · {slug} ===")
    print(f"Tope diario: {tope_dia:.2f} $ · Estado: {st} · Paralelo: {paralelo}")

    procesadas = 0
    while procesadas < max_tareas:
        # 1. Guardas duras (STOP y Veto)
        import interruptor
        if interruptor.stop_activo(st):
            import interruptor
            print("🛑 " + (interruptor.linea() if interruptor.apagada() else "Parada manual detectada (fichero STOP presente).") + " Finalizando bucle.")
            break

        veto = T._leer_veto()
        if veto.get("activo"):
            print(f"🛑 Veto de Aurelius activo ({veto.get('id')}). Finalizando bucle.")
            break

        # 2. Control de presupuesto
        gasto_actual = O.gastado_24h(st)
        if gasto_actual >= tope_dia:
            print(f"💰 Tope de gasto diario alcanzado ({gasto_actual:.2f} $ / {tope_dia:.2f} $). Finalizando bucle.")
            break

        # 3. Leer estado actual del tablero
        tab = T.tablero(slug)
        cols = dict(tab["cols"])
        pendientes = cols.get("Spec", [])

        if not pendientes:
            print("Cola de specs vacía. Consultando Inbox para generar la siguiente spec de forma autónoma...")
            subprocess.run([sys.executable, os.path.join(F, "siguiente.py")], capture_output=True, text=True, cwd=cfg["repo_dir"])
            tab = T.tablero(slug)
            cols = dict(tab["cols"])
            pendientes = cols.get("Spec", [])
            if not pendientes:
                print(f"✓ No hay más entradas viables en el Inbox. Bucle autónomo completado ({procesadas} procesadas).")
                break

        if paralelo == 1:
            lote = [pendientes[0]]  # comportamiento secuencial exacto
        else:
            lote = seleccionar_lote_disjunto(pendientes, min(paralelo, max_tareas - procesadas), cfg.get("specs_dir"))
        for i, tarea in enumerate(lote):
            print(f"\n▶ [{procesadas + i + 1}/{len(pendientes) + procesadas}] Ejecutando: «{tarea.get('t', tarea.get('fp'))}» ({tarea.get('fp')})...")

        # 4. Lanzar aprobación / orquestación; 5. cierre serializado con lock_cerrar
        if len(lote) == 1:
            oks = [procesar_tarea(lote[0], slug, cfg, lock_cerrar)]
        else:
            with cf.ThreadPoolExecutor(len(lote)) as ex:
                oks = list(ex.map(lambda t: procesar_tarea(t, slug, cfg, lock_cerrar), lote))
        procesadas += len(lote)
        if not all(oks):
            break
        time.sleep(2)

    gasto_fin = O.gastado_24h(st)
    print(f"\n=== Fin de sesión de bucle autónomo · Total procesadas: {procesadas} · Gasto acumulado 24h: {gasto_fin:.2f} $ ===")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proyecto", default="lyai-ski")
    ap.add_argument("--max", type=int, default=20)
    ap.add_argument("--paralelo", type=int, default=1, help="tareas simultáneas con ficheros/proyectos disjuntos (cerrar serializado)")
    a = ap.parse_args()
    return ejecutar_cola(slug=a.proyecto, max_tareas=a.max, paralelo=a.paralelo)


if __name__ == "__main__":
    sys.exit(main())
