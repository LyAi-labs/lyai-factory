#!/usr/bin/env python3
"""descartar · descarta una entrada del inbox con motivo para que no vuelva a entrar al regenerar la Entrada.

Uso:
  descartar.py <fingerprint> --motivo "<motivo>" [--proyecto <slug>]
  descartar.py --lista [--proyecto <slug>]
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
import json
import os
import sys
import time

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import analizar as A  # noqa: E402
import proyecto  # noqa: E402
import tarea as T  # noqa: E402


def descartar(fp_prefijo, motivo, slug_o_ruta=None):
    fp_prefijo = str(fp_prefijo or "").strip()
    motivo = str(motivo or "").strip()
    if not fp_prefijo:
        raise ValueError("falta el fingerprint a descartar")
    if not motivo:
        raise ValueError("falta --motivo (obligatorio para descartar una entrada)")
    cfg = proyecto.cargar(slug_o_ruta)
    st = cfg["state_dir"]
    R.dir_privado(st)
    inbox_path = os.path.join(st, "inbox.json")
    raw = json.load(open(inbox_path, encoding="utf8")) if os.path.exists(inbox_path) else {}
    items = (raw.get("body") or {}).get("items", [])
    coincidencias = [x for x in items if str(x.get("fingerprint", "")).startswith(fp_prefijo)]
    if len(coincidencias) > 1:
        raise ValueError(f"fingerprint ambiguo ({fp_prefijo}): {len(coincidencias)} entradas coinciden")
    if len(coincidencias) == 1:
        objetivo = coincidencias[0]
        fp_real = str(objetivo["fingerprint"])
        titulo = objetivo.get("title", "")
        destino = objetivo.get("destino") or A.analizar(objetivo, A.specs_existentes(cfg["specs_dir"]), state_dir=st)["destino"]
    else:
        fp_real = fp_prefijo
        titulo = ""
        destino = "spec"

    desc_path = os.path.join(st, "descartadas.json")
    desc = A.leer_descartadas(st)
    ahora = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    reg = {"fingerprint": fp_real, "titulo": titulo, "destino": destino, "estado": "descartada", "motivo": motivo, "t": ahora}
    desc[fp_real] = reg
    tmp_d = desc_path + ".tmp"
    with open(tmp_d, "w", encoding="utf8") as f:
        json.dump(desc, f, ensure_ascii=False, indent=1)
    os.replace(tmp_d, desc_path)

    # Si era tambien una tarea de conversacion abierta, marcarla descartada
    xs = T.leer(st)
    cambiado_t = False
    for x in xs:
        if x.get("id", "").startswith(fp_real) and x.get("estado") == "abierta":
            x.update(estado="descartada", cerrada=ahora, motivo=motivo)
            cambiado_t = True
    if cambiado_t:
        T.escribir(st, xs)

    # Retirar del inbox activo y actualizar estados.json
    if os.path.exists(inbox_path) and raw.get("body") is not None:
        raw["body"]["items"] = [
            x for x in items
            if str(x.get("fingerprint", "")) != fp_real
            and not (len(fp_real) >= 8 and str(x.get("fingerprint", ""))[:8] == fp_real[:8])
        ]
        tmp_i = inbox_path + ".tmp"
        with open(tmp_i, "w", encoding="utf8") as f:
            json.dump(raw, f, ensure_ascii=False, indent=1)
        os.replace(tmp_i, inbox_path)
    A.guardar_estados(slug_o_ruta or cfg["slug"])
    return reg


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("fingerprint", nargs="?")
    ap.add_argument("--motivo", default="")
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--lista", action="store_true")
    a = ap.parse_args(argv)
    cfg = proyecto.cargar(a.proyecto)
    if a.lista:
        desc = A.leer_descartadas(cfg["state_dir"])
        for k, v in sorted(desc.items()):
            print(f"{k:14}  {v.get('t', ''):20}  {v.get('motivo', '')} · {v.get('titulo', '')}")
        return 0
    try:
        reg = descartar(a.fingerprint, a.motivo, a.proyecto)
        print(json.dumps({"estado": "DESCARTADA", **reg}, ensure_ascii=False))
        return 0
    except ValueError as e:
        print(json.dumps({"estado": "ERROR", "motivo": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
