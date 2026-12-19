#!/usr/bin/env python3
"""Test estático: la reserva de proyectos de tableroBridge se deriva de las fichas, no de una lista fija."""
import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TS = os.path.join(RAIZ, "vscode", "src", "tableroBridge.ts")


def main() -> int:
    with open(TS, encoding="utf-8") as f:
        s = f.read()
    assert "'lyai-ski', 'lyai-prensa'" not in s, "queda la lista fija de proyectos"
    assert "'lyai-dnbculture'" not in s, "queda un slug fijo"
    assert not re.search(r"\[\s*'global'\s*,\s*'[^']+'", s), "array literal de slugs"
    assert "proyectosReserva(" in s and s.count("proyectosReserva(") >= 4, "faltan usos de proyectosReserva"
    assert "readdirSync" in s, "falta readdirSync"
    assert ".factory" in s and "proyecto.json" in s, "falta lectura de la ficha"
    assert "slug" in s, "falta el campo slug"
    assert "rutas.appRoot()" in s and "rutas.factoryHome()" in s, "faltan raíces"
    assert re.search(r"implantacion_texto:\s*[^,\n]*aviso", s), "aviso no asignado a implantacion_texto"
    assert "Conexión activa" not in s, "queda el texto engañoso"
    print("OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as e:
        print(f"FALLO: {e}", file=sys.stderr)
        sys.exit(1)
