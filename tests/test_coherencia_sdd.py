#!/usr/bin/env python3
"""Prueba de nucleo/coherencia_sdd.py (Nodo 'coherencia': aprueba SDD coherente y caza contradicciones plantadas)."""
import importlib.util
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nucleo"))
import coherencia_sdd  # noqa: E402

_s = importlib.util.spec_from_file_location("vv", os.path.join(ROOT, "nucleo", "validar-veredicto.py"))
vv = importlib.util.module_from_spec(_s)
_s.loader.exec_module(vv)


def main():
    fallos = []
    with tempfile.TemporaryDirectory() as td:
        sdd_ok = os.path.join(td, "sdd_ok")
        os.makedirs(sdd_ok)
        open(os.path.join(sdd_ok, "constitution.md"), "w").write("# Constitucion\nRespetar O1-O14.\n")
        open(os.path.join(sdd_ok, "spec.md"), "w").write(
            "# Mejora SDD\n\n## Alcance\n- Entra:\n  - Editar `web/src/App.tsx`\n- Fuera de alcance:\n  - Tocar `server.ts` o `battle_routes.ts`\n\n## Ficheros\n- `web/src/App.tsx`\n"
        )
        open(os.path.join(sdd_ok, "plan.md"), "w").write("# Plan\nModificar `web/src/App.tsx` sin tocar backend.\n")
        open(os.path.join(sdd_ok, "tasks.md"), "w").write("# Tasks\n- [ ] Actualizar `web/src/App.tsx`\n")

        v_ok = coherencia_sdd.verificar_sdd(sdd_ok)
        if v_ok["status"] != "aprobado" or vv.fallos(v_ok):
            fallos.append(f"SDD coherente fue rechazada o invalida: {v_ok}")

        # Contradiccion plantada 1: tasks.md toca server.ts (declarado en Fuera de alcance de spec.md)
        sdd_bad1 = os.path.join(td, "sdd_bad1")
        os.makedirs(sdd_bad1)
        for f in ("constitution.md", "spec.md", "plan.md"):
            open(os.path.join(sdd_bad1, f), "w").write(open(os.path.join(sdd_ok, f)).read())
        open(os.path.join(sdd_bad1, "tasks.md"), "w").write("# Tasks\n- [ ] Editar `server.ts` para anadir ruta\n")
        v_bad1 = coherencia_sdd.verificar_sdd(sdd_bad1)
        if v_bad1["status"] != "rechazado" or vv.fallos(v_bad1):
            fallos.append(f"no cazo contradiccion de Fuera de alcance en tasks.md: {v_bad1}")

        # Contradiccion plantada 2: plan.md incluye docker compose down -v (viola constitution.md)
        sdd_bad2 = os.path.join(td, "sdd_bad2")
        os.makedirs(sdd_bad2)
        for f in ("constitution.md", "spec.md", "tasks.md"):
            open(os.path.join(sdd_bad2, f), "w").write(open(os.path.join(sdd_ok, f)).read())
        open(os.path.join(sdd_bad2, "plan.md"), "w").write("# Plan\nEjecutar `docker compose down -v` en `web/src/App.tsx`.\n")
        v_bad2 = coherencia_sdd.verificar_sdd(sdd_bad2)
        if v_bad2["status"] != "rechazado" or vv.fallos(v_bad2):
            fallos.append(f"no cazo contradiccion constitucional en plan.md: {v_bad2}")

    print(f"COHERENCIA SDD {'OK' if not fallos else 'FALLO'}: 1 limpia aprobada + 2 contradicciones plantadas cazadas · fallos={len(fallos)} {fallos}")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
