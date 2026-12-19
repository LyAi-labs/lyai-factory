#!/usr/bin/env python3
"""vivo-terminal · la ejecucion de la fabrica en directo, en la terminal (panel de VS Code).

Uso: nucleo/vivo-terminal.py [<run_dir>]   sin argumento sigue siempre a la ultima ejecucion.
Lee el directorio de la ejecucion con vivo.foto (sin web, sin login). Ctrl+C para salir.
"""
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vivo  # noqa: E402

C = {"wait": "\033[2m", "run": "\033[1;34m", "ok": "\033[32m", "ko": "\033[1;31m", "hum": "\033[1;33m"}
ICO = {"wait": "·", "run": "●", "ok": "✓", "ko": "✗", "hum": "⏸"}
R = "\033[0m"


def mmss(s):
    return "—" if s is None else f"{int(s // 60)}:{int(s % 60):02d}"


def pinta(f):
    ancho = shutil.get_terminal_size((100, 30)).columns
    ahora = time.time() if f["en_curso"] else (f["log"][-1][0] if f["log"] else f["ahora"])
    viva = "\033[1;31m● EN VIVO" if f["en_curso"] else f"\033[2m{f['estado']}"
    out = [f"{viva}{R}  \033[1m{(f['titulo'] or f['tarea'])[:ancho - 20]}{R}",
           f"\033[2m{f['tarea']} · ronda {f['ronda']}/2 · {mmss(ahora - f['t0'])} · {f['coste']:.2f} $\033[0m", ""]
    for p in f["pasos"]:
        e = p["estado"]
        if e == "run":
            dur = mmss(ahora - f["t0"] - (p["t"] or 0))
        elif p.get("fin") is not None and p.get("t") is not None:
            dur = f"{p['fin'] - p['t']:.1f}s"
        else:
            dur = ""
        coste = f" {p['coste']:.2f}$" if p.get("coste") else ""
        out.append(f"{C[e]}{ICO[e]} {p['n']:<22}{R} {dur:>7}{coste:>7}  \033[2m{p.get('s', '')}{R}")
        if e == "run" and p.get("ultima"):
            out.append(f"    \033[2m↳ {p['ultima'][:ancho - 8]}{R}")
        for h in (p.get("hallazgos") or []) + (p.get("incidencias") or []):
            out.append(f"    {C['ko']}! {h[:ancho - 8]}{R}")
    out += ["", "\033[2mRastro:\033[0m"]
    for t, m in f["log"][-8:]:
        out.append(f"  \033[2m{time.strftime('%H:%M:%S', time.localtime(t))}\033[0m {m[:ancho - 12]}")
    sys.stdout.write("\033[H\033[2J" + "\n".join(out) + "\n\n\033[2mDetalle (evidencia, diff): dashboard web · Ctrl+C sale\033[0m\n")
    sys.stdout.flush()


def main():
    fijo = sys.argv[1] if len(sys.argv) > 1 else None
    try:
        while True:
            r = fijo or vivo.ultima()
            if r:
                pinta(vivo.foto(r))
            else:
                print("Aún no hay ejecuciones.")
            time.sleep(1)
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
