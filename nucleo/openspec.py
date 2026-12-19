#!/usr/bin/env python3
"""Spec viva por área y consolidación de deltas OpenSpec (Comparativa punto 12).

Determinista: sin red ni modelos. Escribe solo bajo `wiki_pages/{slug}/`.
  specs/{area}.md                      spec viva (gestionada por este módulo)
  changes/archive/{fecha}-{id}/        copia inmutable del cambio consolidado

Uso: openspec.py --spec RUTA --proyecto SLUG [--area NOMBRE] [--wiki-pages DIR]
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
import datetime
import json
import os
import re
import shutil
import sys

WIKI_PAGES = str(R.WIKI_PAGES)
TIPOS = ("added", "modified", "removed")
RE_DELTA = re.compile(r"^##\s+(ADDED|MODIFIED|REMOVED)\b.*$", re.I)
RE_H2 = re.compile(r"^##\s+\S")
RE_H3 = re.compile(r"^###\s+(.*\S)\s*$")
RE_BULLET = re.compile(r"^-\s+(.*\S)\s*$")
RE_SEGURO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
TITULO_VIVA = "## Requisitos"


def _seguro(valor, nombre):
    if not isinstance(valor, str) or not RE_SEGURO.match(valor):
        raise ValueError("%s no valido: %r" % (nombre, valor))
    return valor


def specs_vivas_dir(slug, wiki_pages=None):
    return os.path.join(wiki_pages or WIKI_PAGES, _seguro(slug, "proyecto"), "specs")


def cambios_archivo_dir(slug, wiki_pages=None):
    return os.path.join(wiki_pages or WIKI_PAGES, _seguro(slug, "proyecto"), "changes", "archive")


def _id_de(texto):
    m = re.match(r"^([^\s:]+)\s*:", texto)
    ident = m.group(1) if m else texto
    return ident.strip("*` ").strip()


def _entradas(lineas):
    """Lista de entradas {id, bloque} (`- ...` o `### ...`) preservando orden."""
    res = []
    actual = None
    for ln in lineas:
        mh = RE_H3.match(ln)
        mb = RE_BULLET.match(ln)
        if mh:
            actual = {"id": _id_de(mh.group(1)), "bloque": [ln.rstrip()], "tipo": "h3"}
            res.append(actual)
        elif mb and not ln.startswith((" ", "\t")) and not (actual and actual["tipo"] == "h3"):
            actual = {"id": _id_de(mb.group(1)), "bloque": [ln.rstrip()], "tipo": "b"}
            res.append(actual)
        elif actual is not None and (ln.strip() or actual["tipo"] == "h3"):
            actual["bloque"].append(ln.rstrip())
        elif actual is not None:
            actual = None
    for e in res:
        while e["bloque"] and not e["bloque"][-1].strip():
            e["bloque"].pop()
        e["texto"] = "\n".join(e["bloque"])
        del e["bloque"], e["tipo"]
    return res


def _secciones(texto):
    """[(encabezado, [lineas])] por cada `## ...` del texto (ignora bloques ```)."""
    secs, cab, buf, cerca = [], None, [], False
    for ln in texto.splitlines():
        if ln.strip().startswith("```"):
            cerca = not cerca
        if not cerca and RE_H2.match(ln) and not ln.startswith("###"):
            if cab is not None:
                secs.append((cab, buf))
            cab, buf = ln, []
        elif cab is not None:
            buf.append(ln)
    if cab is not None:
        secs.append((cab, buf))
    return secs


def parsear_deltas(texto):
    """{'added': [...], 'modified': [...], 'removed': [...]} con entradas {id, texto}."""
    out = {t: [] for t in TIPOS}
    for cab, lineas in _secciones(texto or ""):
        m = RE_DELTA.match(cab)
        if m:
            out[m.group(1).lower()].extend(_entradas(lineas))
    return out


def _leer_requisitos(contenido):
    for cab, lineas in _secciones(contenido or ""):
        if cab.strip().lower() == TITULO_VIVA.lower():
            return _entradas(lineas)
    return []


def _renderizar(area, entradas):
    partes = ["# Spec viva: %s" % area, "", TITULO_VIVA, ""]
    cuerpo = []
    prev_h3 = False
    for e in entradas:
        h3 = e["texto"].startswith("###")
        if cuerpo and (h3 or prev_h3):
            cuerpo.append("")
        cuerpo.append(e["texto"])
        prev_h3 = h3
    return "\n".join(partes + cuerpo) + "\n"


def aplicar_deltas(contenido_actual, deltas, area):
    """Devuelve el Markdown de `{area}.md` tras aplicar ADDED/MODIFIED/REMOVED (puro, idempotente)."""
    entradas = [dict(e) for e in _leer_requisitos(contenido_actual)]
    idx = {e["id"]: i for i, e in enumerate(entradas)}
    for e in deltas.get("added", []):
        if e["id"] not in idx:
            entradas.append({"id": e["id"], "texto": e["texto"]})
            idx[e["id"]] = len(entradas) - 1
    for e in deltas.get("modified", []):
        if e["id"] in idx:
            entradas[idx[e["id"]]]["texto"] = e["texto"]
        else:
            entradas.append({"id": e["id"], "texto": e["texto"]})
            idx[e["id"]] = len(entradas) - 1
    quitar = {e["id"] for e in deltas.get("removed", [])}
    entradas = [e for e in entradas if e["id"] not in quitar]
    return _renderizar(area, entradas)


def _escribir_atomico(ruta, contenido):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf8") as f:
        f.write(contenido)
    os.replace(tmp, ruta)


def _frontmatter(texto, clave):
    m = re.match(r"^---\n(.*?)\n---", texto, re.S)
    if m:
        mm = re.search(r"^%s:\s*(\S+)\s*$" % re.escape(clave), m.group(1), re.M)
        if mm:
            return mm.group(1).strip("\"'")
    return None


def _archivar(spec_path, texto, destino_base, fecha, ident):
    base = os.path.join(destino_base, "%s-%s" % (fecha, ident))
    nombre = os.path.basename(spec_path)
    n = 1
    destino = base
    while True:
        fichero = os.path.join(destino, nombre)
        if not os.path.exists(destino):
            break
        if os.path.exists(fichero) and open(fichero, encoding="utf8").read() == texto:
            return destino  # ya archivado (idempotente)
        n += 1
        destino = "%s-%d" % (base, n)
    os.makedirs(destino)
    fichero = os.path.join(destino, nombre)
    _escribir_atomico(fichero, texto)
    os.chmod(fichero, 0o444)
    return destino


def consolidar_y_archivar(spec_path, slug, area=None, wiki_pages=None, tarea_id=None, fecha=None):
    with open(spec_path, encoding="utf8") as f:
        texto = f.read()
    stem = os.path.splitext(os.path.basename(spec_path))[0]
    area = _seguro(area or _frontmatter(texto, "area") or "general", "area")
    ident = _seguro(tarea_id or _frontmatter(texto, "id") or stem, "id")
    fecha = fecha or datetime.date.today().isoformat()
    _seguro(fecha, "fecha")
    deltas = parsear_deltas(texto)
    hay = any(deltas[t] for t in TIPOS)
    spec_viva = os.path.join(specs_vivas_dir(slug, wiki_pages), area + ".md")
    if hay:
        actual = ""
        if os.path.exists(spec_viva):
            with open(spec_viva, encoding="utf8") as f:
                actual = f.read()
        _escribir_atomico(spec_viva, aplicar_deltas(actual, deltas, area))
    archivo = _archivar(spec_path, texto, cambios_archivo_dir(slug, wiki_pages), fecha, ident)
    return {
        "aplicado": hay,
        "spec_viva": spec_viva if hay else None,
        "archivo": archivo,
        "added": [e["id"] for e in deltas["added"]],
        "modified": [e["id"] for e in deltas["modified"]],
        "removed": [e["id"] for e in deltas["removed"]],
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Consolida deltas OpenSpec en la spec viva del area y archiva el cambio.")
    ap.add_argument("--spec", required=True)
    ap.add_argument("--proyecto", required=True)
    ap.add_argument("--area")
    ap.add_argument("--wiki-pages")
    a = ap.parse_args(argv)
    try:
        r = consolidar_y_archivar(a.spec, a.proyecto, area=a.area, wiki_pages=a.wiki_pages)
    except (OSError, ValueError) as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        return 1
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
