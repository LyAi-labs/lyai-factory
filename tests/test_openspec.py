#!/usr/bin/env python3
"""Prueba determinista de nucleo/openspec.py (sin red, sin modelos, solo directorio temporal)."""
import os
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "nucleo"))
import openspec as O  # noqa: E402

fallos = []


def ok(cond, msg):
    if not cond:
        fallos.append(msg)


# parsear_deltas
d = O.parsear_deltas("## ADDED Requirements\n- R1: alta\n- R2: otra\n## MODIFIED\n- R3: nuevo\n## REMOVED\n- R4: viejo\n")
ok([e["id"] for e in d["added"]] == ["R1", "R2"], "added ids/orden")
ok([e["id"] for e in d["modified"]] == ["R3"], "modified")
ok([e["id"] for e in d["removed"]] == ["R4"], "removed")
d3 = O.parsear_deltas("## ADDED\n### R9: titulo\ncuerpo\n\n### R10\nmas\n")
ok([e["id"] for e in d3["added"]] == ["R9", "R10"], "subsecciones")
ok("cuerpo" in d3["added"][0]["texto"], "cuerpo de subseccion")
ok(not any(O.parsear_deltas("# nada\ntexto").values()), "sin deltas")

# aplicar_deltas puro e idempotente
v1 = O.aplicar_deltas("", O.parsear_deltas("## ADDED\n- R1: a\n- R2: b\n"), "x")
ok("- R1: a" in v1 and "- R2: b" in v1, "aplica added")
v2 = O.aplicar_deltas(v1, O.parsear_deltas("## ADDED\n- R1: a\n## MODIFIED\n- R2: B2\n## REMOVED\n- R1: a\n"), "x")
ok("R1" not in v2 and "- R2: B2" in v2 and "- R2: b" not in v2, "modified/removed")
ok(v1 == O.aplicar_deltas(v1, O.parsear_deltas("## ADDED\n- R1: a\n"), "x"), "added sin duplicar")

# consolidar_y_archivar
with tempfile.TemporaryDirectory() as tmp:
    wiki = os.path.join(tmp, "wiki")
    spec = os.path.join(tmp, "cambio.md")
    with open(spec, "w", encoding="utf8") as f:
        f.write("---\nid: t-1\n---\n## ADDED\n- R1: alta\n- R2: dos\n")
    r = O.consolidar_y_archivar(spec, "demo", area="core", wiki_pages=wiki, fecha="2026-01-02")
    viva = os.path.join(wiki, "demo", "specs", "core.md")
    ok(r["aplicado"] and r["spec_viva"] == viva and os.path.isfile(viva), "spec viva creada")
    ok(r["added"] == ["R1", "R2"], "json added")
    ok(r["archivo"].endswith(os.path.join("changes", "archive", "2026-01-02-t-1")), "ruta archivo")
    ok(os.path.isfile(os.path.join(r["archivo"], "cambio.md")), "copia archivada")
    ok(not os.path.exists(viva + ".tmp"), "sin tmp residual")
    antes = open(viva, encoding="utf8").read()
    O.consolidar_y_archivar(spec, "demo", area="core", wiki_pages=wiki, fecha="2026-01-02")
    ok(open(viva, encoding="utf8").read() == antes, "idempotente")
    ok(len(os.listdir(os.path.join(wiki, "demo", "changes", "archive"))) == 1, "archivo no duplicado")

    spec2 = os.path.join(tmp, "c2.md")
    with open(spec2, "w", encoding="utf8") as f:
        f.write("## MODIFIED\n- R2: dos v2\n## REMOVED\n- R1: alta\n## ADDED\n- R3: tres\n")
    r2 = O.consolidar_y_archivar(spec2, "demo", area="core", wiki_pages=wiki, tarea_id="t-2", fecha="2026-01-03")
    t = open(viva, encoding="utf8").read()
    ok("R1" not in t and "- R2: dos v2" in t and "- R3: tres" in t, "modified+removed+added")
    ok((r2["modified"], r2["removed"]) == (["R2"], ["R1"]), "json mod/rem")

    spec3 = os.path.join(tmp, "sin.md")
    with open(spec3, "w", encoding="utf8") as f:
        f.write("# solo texto\n")
    r3 = O.consolidar_y_archivar(spec3, "demo", area="core", wiki_pages=wiki, fecha="2026-01-04")
    ok(r3["aplicado"] is False and os.path.isdir(r3["archivo"]), "sin deltas: solo archiva")

    for malo in ("../x", "a/b", ".hidden/.."):
        try:
            O.consolidar_y_archivar(spec, "demo", area=malo, wiki_pages=wiki)
            fallos.append("area insegura aceptada: %r" % malo)
        except ValueError:
            pass

if fallos:
    print("FALLOS:\n- " + "\n- ".join(fallos))
    sys.exit(1)
print("OK test_openspec")
