#!/usr/bin/env python3
"""Garantiza que inventario/guardas_infra/benchmark no lanzan docker mutante ni subprocess reales en tests."""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nucleo"))
MUTANTES = re.compile(
    r"docker\W+(compose\W+)?(rm|stop|kill|restart|down|up|run|start|create|exec|network\W+(rm|create)|volume\W+rm)\b")


def main():
    fallos = []
    for rel in ("nucleo/inventario.py", "nucleo/guardas_infra.py", "tests/test_inventario.py",
                "tests/test_guardas_infra.py"):
        txt = open(os.path.join(ROOT, rel), encoding="utf8").read()
        for m in MUTANTES.finditer(txt):
            fallos.append(f"{rel}: orden mutante '{m.group(0)}'")
    llamadas = []
    reales = {n: getattr(subprocess, n) for n in ("run", "Popen", "check_output", "call")}

    def trampa(*a, **k):
        llamadas.append(a[0] if a else k.get("args"))
        raise OSError("subprocess bloqueado en test")
    for n in reales:
        setattr(subprocess, n, trampa)
    try:
        import guardas_infra  # noqa: F401
        import inventario  # noqa: F401
        import benchmark
        rep = benchmark.ejecutar_corpus()
    finally:
        for n, f in reales.items():
            setattr(subprocess, n, f)
    dock = [c for c in llamadas if "docker" in str(c)]
    if dock:
        fallos.append(f"benchmark lanzó docker: {dock}")
    ids = [c["id"] for c in rep.get("casos", [])]
    for cid in ("INFRA-00-limpio", "INFRA-01", "INFRA-02", "INFRA-03", "INFRA-04"):
        if not any(i.startswith(cid) for i in ids):
            fallos.append(f"benchmark sin caso {cid}")
    if rep.get("failed") != 0:
        fallos.append(f"benchmark con fallos: {rep.get('fallos_detalle')}")
    print(f"SIN ORDENES REALES {'OK' if not fallos else 'FALLO'}: fallos={len(fallos)} {fallos}")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
