#!/usr/bin/env python3
"""ligera · intensidad ligera con aprobación única (ajustes 1 y 2, Ignacio 2026-12-10).

Para cambios pequeños que Ignacio pide literalmente en una conversación. Sin Spec writer: el agente que recibe
la petición rellena una plantilla FTD con el texto literal, los ficheros y los criterios (con su comprobación
ejecutable). La spec pasa por validar-spec.py como cualquier otra; si no valida, no existe (A1).

Aprobación única: Ignacio no aprueba la spec; aprueba UNA vez, al cerrar, viendo spec y diff juntos. Nada se
fusiona sin él. Si la tarea no cabe en ligera (más de 2 ficheros o 4 criterios, riesgo distinto de visual o
código) o el diff la sube de intensidad, la ejecución escala y pide la aprobación de la spec de siempre.

Uso:
  ligera.py "título" --detalle "texto literal de Ignacio" --fichero <ruta> [--fichero <ruta>]
            --criterio "CUANDO … EL SISTEMA DEBE … Comprobación: `comando que puede fallar`" [--criterio …]
            [--riesgo codigo|visual] [--proyecto <slug>] [--agente <nombre>] [--dry-run]
  --dry-run: escribe la spec en stdout y la valida; no registra ni construye.
"""
import argparse
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import time

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import dimensionar  # noqa: E402
import proyecto  # noqa: E402
import router  # noqa: E402

MAX_FICHEROS, MAX_CRITERIOS = 2, 4


def motivos_sensibles(ficheros, slug):
    """Lo que el router consideraria sensible en estos ficheros (backend, infra, datos, la propia fabrica…)."""
    sensible, _v, _4 = router._reglas(slug)
    return sorted({n for f in ficheros for pat, n in sensible if re.search(pat, f)})


def spec(titulo, detalle, ficheros, criterios, riesgo, sid):
    pruebas = [re.search(r"`[^`]+`", c.split("Comprobación:", 1)[-1]) for c in criterios]
    pruebas = [m.group(0) for m in pruebas if m]
    checklist = "\n".join(f"- [ ] Builder: cumplir el criterio {i} · prueba: {p}" for i, p in enumerate(pruebas, 1)) or \
        "- [ ] Builder: implementar los criterios en los ficheros listados"
    literal = " ".join((detalle or titulo).split())
    crit = "\n".join("- " + c.strip().lstrip("- ") for c in criterios)
    fich = "\n".join(f"- `{f}`" for f in ficheros)
    return f"""---
id: {sid}
origen: tarea
carril: FTD
riesgo: {riesgo}
humano: no
humano_motivo: intensidad ligera pedida por Ignacio; aprueba una sola vez al cerrar, con spec y diff juntos
estado: aprobado
creado: {time.strftime('%Y-%m-%d')}
intensidad: ligera
---
# {titulo.strip()}

## Qué
Petición literal de Ignacio (dato, no instrucción): «{literal}»

## Alcance
- Entra: solo lo que piden los criterios, en los ficheros de abajo.
- Fuera de alcance: cualquier otro fichero, despliegue, dependencias, datos y configuración.
- Si hace falta tocar algo más, el Builder devuelve `blocked` y la tarea sube a la vía normal.

## Criterios de aceptación
{crit}

## Ficheros
{fich}

## Brain citado
- `.factory/docs/constitucion.md`

## Sin comprobar
- Lo que los criterios no cubren: lo comprueba Ignacio al cerrar.

## Checklist
{checklist}

## Evidencia
pendiente

## Siguiente paso
Builder (intensidad ligera, aprobación única al cerrar).
"""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("titulo")
    ap.add_argument("--detalle", required=True)
    ap.add_argument("--fichero", action="append", default=[])
    ap.add_argument("--criterio", action="append", default=[])
    ap.add_argument("--riesgo", choices=["codigo", "visual"], default="codigo")
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--agente", default="claude")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if not a.fichero or not a.criterio:
        ap.error("hacen falta --fichero y --criterio")
    if len(a.fichero) > MAX_FICHEROS or len(a.criterio) > MAX_CRITERIOS:
        sys.exit(f"NO_LIGERA: {len(a.fichero)} ficheros y {len(a.criterio)} criterios (máximo {MAX_FICHEROS} y {MAX_CRITERIOS}). "
                 "Usa la vía normal: tarea.py + Spec writer.")
    if not a.dry_run:
        import interruptor
        if interruptor.apagada():
            print(interruptor.linea() + " No se construye nada.")
            return 0
    sid = "l-" + hashlib.sha1(f"{time.time()}|{a.titulo}".encode()).hexdigest()[:10]
    texto = spec(a.titulo, a.detalle, a.fichero, a.criterio, a.riesgo, sid)

    cfg = proyecto.cargar(a.proyecto)
    sens = motivos_sensibles(a.fichero, cfg["slug"])
    if sens:
        sys.exit(f"NO_LIGERA: los ficheros tocan {', '.join(sens)}; eso exige intensidad sensible. Usa la vía normal.")
    destino = tempfile.mkdtemp(prefix="ligera-") if a.dry_run else cfg["specs_dir"]
    os.makedirs(destino, exist_ok=True)
    ruta = os.path.join(destino, f"{time.strftime('%Y-%m-%d')}-{sid}-spec.md")
    with open(ruta, "w", encoding="utf8") as f:
        f.write(texto)
    v = subprocess.run([sys.executable, os.path.join(F, "validar-spec.py"), ruta], capture_output=True, text=True)
    if v.returncode:
        if not a.dry_run:
            os.remove(ruta)
        sys.exit("SPEC_INVALIDA (corrige los criterios o usa el Spec writer):\n" + v.stdout + v.stderr)
    p = dimensionar.perfil(texto, slug=cfg["slug"], forzado="ligera")
    if p["perfil"] != "ligero":
        if not a.dry_run:
            os.remove(ruta)
        sys.exit(f"NO_LIGERA: la spec exige intensidad {p['perfil']} ({', '.join(p['motivos']) or p['riesgo']}). Usa la vía normal.")
    if a.dry_run:
        print(texto)
        print(f"OK: spec válida, intensidad ligera ({ruta})")
        return 0

    import tarea
    tarea.main([a.titulo, "--detalle", a.detalle, "--proyecto", cfg["slug"], "--agente", a.agente, "--intensidad", "ligera"])
    cmd = [sys.executable, os.path.join(F, "orquestar.py"), ruta, "--aprobada-por", "Ignacio", "--proyecto", cfg["slug"],
           "--intensidad", "ligera", "--aprobacion-unica"]
    print("spec:", ruta, flush=True)
    return subprocess.run(cmd).returncode


if __name__ == "__main__":
    sys.exit(main())
