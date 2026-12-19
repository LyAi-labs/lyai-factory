#!/usr/bin/env python3
"""Prueba de nucleo/evidencia_visual.py (nodos 'evidencia' y 'mockup')."""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nucleo"))
import evidencia_visual  # noqa: E402
import proyecto  # noqa: E402


def main():
    """Sin worktree/base no se inventa una captura: debe lanzar SinCaptura (la Factoría escala)."""
    fallos = []
    cfg = proyecto.cargar("lyai-ski-v3")
    with tempfile.TemporaryDirectory() as td:
        try:
            evidencia_visual.generar_para_run(td, cfg=cfg, spec_txt="# x\nriesgo: visual\n", diff_txt="+x", out_root=td)
            fallos.append("no lanzo SinCaptura sin worktree")
        except evidencia_visual.SinCaptura:
            pass
        if os.listdir(td):
            fallos.append(f"dejo ficheros sin captura real: {os.listdir(td)}")
    print(f"EVIDENCIA VISUAL {'OK' if not fallos else 'FALLO'}: fallos={len(fallos)} {fallos}")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
