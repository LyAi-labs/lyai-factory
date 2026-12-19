#!/usr/bin/env python3
"""proyecto.cargar() debe pasar 'protegidas' de la ficha al verificador (antes se descartaba y siempre mandaba la lista por defecto)."""
import json, os, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nucleo"))
import proyecto, verificador

d = tempfile.mkdtemp()
os.makedirs(os.path.join(d, ".factory"))
json.dump({"slug": "t", "repo_dir": d, "protegidas": ["solo/"]}, open(os.path.join(d, ".factory", "proyecto.json"), "w"))
cfg = proyecto.cargar(d)
assert cfg.get("protegidas") == ["solo/"], cfg.get("protegidas")
assert verificador.protegidas_tocadas(["nucleo/x.py", "solo/y"], cfg) == ["solo/y"]
d2 = tempfile.mkdtemp()
os.makedirs(os.path.join(d2, ".factory"))
json.dump({"slug": "t2", "repo_dir": d2}, open(os.path.join(d2, ".factory", "proyecto.json"), "w"))
assert verificador.protegidas_tocadas(["nucleo/x.py"], proyecto.cargar(d2)) == ["nucleo/x.py"]  # sin clave: lista por defecto
print("OK: protegidas de la ficha se respetan; sin clave rige la lista por defecto")
