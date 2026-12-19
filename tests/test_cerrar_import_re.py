#!/usr/bin/env python3
"""cerrar.py usa re.sub al cerrar por nombre de rama (cerrar.py, sufijo_tag): debe importar re (NameError el 2026-11-13)."""
import ast, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = open(os.path.join(ROOT, "nucleo", "cerrar.py")).read()
tree = ast.parse(src)
importa_re = any(isinstance(n, ast.Import) and any(a.name == "re" for a in n.names) for n in ast.walk(tree))
usa_re = any(isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "re" for n in ast.walk(tree))
assert usa_re, "cerrar.py ya no usa re: revisar este test"
assert importa_re, "cerrar.py usa re.* pero no hace 'import re'"
print("OK: cerrar.py importa re")
