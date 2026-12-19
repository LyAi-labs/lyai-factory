#!/usr/bin/env python3
"""Comprobacion de la spec expres: en un package-lock, TODAS las copias del paquete deben ser >= la version parcheada.
Uso: comprobar-lock.py <package-lock.json> <paquete> <version>. Solo lee."""
import json, re, sys

lock, nombre, minimo = sys.argv[1:4]
num = lambda v: [int(x) for x in re.findall(r"\d+", v)[:3]]
paq = json.load(open(lock)).get("packages", {})
vs = [d.get("version", "0") for k, d in paq.items() if k.endswith("node_modules/" + nombre)]
malas = [v for v in vs if num(v) < num(minimo)]
print(f"{nombre}: {len(vs)} copias, por debajo de {minimo}: {malas}")
sys.exit(1 if malas or not vs else 0)
