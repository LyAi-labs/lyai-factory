#!/usr/bin/env python3
"""validar-veredicto · uso: validar-veredicto.py <fichero.json>. Exit 0 si cumple docs/contratos/veredicto.md."""
import json
import sys


def fallos(v):
    if not isinstance(v, dict):
        return ["no es un objeto"]
    f = []
    st = v.get("status")
    if st not in ("aprobado", "rechazado", "blocked"):
        f.append("status invalido")
    for k in ("hallazgos", "evidencia", "sin_comprobar", "fuera_de_alcance", "incidencias"):
        if not isinstance(v.get(k), list):
            f.append(f"falta lista {k}")
    if f:
        return f
    bloq = [h for h in v["hallazgos"] if isinstance(h, dict) and h.get("bloquea")]
    if any(h.get("categoria") == "estilo" for h in bloq):
        f.append("el estilo no bloquea")
    if st == "aprobado":
        if bloq:
            f.append("aprobado con hallazgos que bloquean")
        if not [e for e in v["evidencia"] if isinstance(e, dict) and e.get("prueba") and e.get("resultado")]:
            f.append("aprobado sin evidencia")
    if st == "rechazado":
        if not bloq:
            f.append("rechazado sin hallazgo que bloquee")
        if any(not h.get("prueba") or not h.get("regla_brain") for h in bloq):
            f.append("hallazgo sin prueba o sin regla del Brain")
    if st == "blocked" and not v["incidencias"]:
        f.append("blocked sin motivo")
    return f


if __name__ == "__main__":
    try:
        with open(sys.argv[1]) as fh:
            r = fallos(json.load(fh))
    except Exception as e:
        r = [f"ilegible: {e}"]
    print("\n".join(r) or "ok")
    sys.exit(1 if r else 0)
