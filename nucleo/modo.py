#!/usr/bin/env python3
"""modo · Consulta o conmuta el modo de autonomía de la Factoría (supervisado vs full) por proyecto.

Uso:
  modo.py                           → Lista el modo de autonomía de cada proyecto
  modo.py <slug>                    → Muestra el modo de autonomía de un proyecto
  modo.py <slug> full               → Activa el MODO FULL AUTOMÁTICO (auto-merge y auto-deploy)
  modo.py <slug> supervisado        → Activa el MODO SUPERVISADO (espera OK de Ignacio en Tu OK)
"""
import json
import os
import sys

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import proyecto  # noqa: E402


def obtener_modo(slug=None):
    cfg = proyecto.cargar(slug)
    return cfg.get("modo_autonomia", "supervisado")


def fijar_modo(slug, modo):
    if modo not in ("supervisado", "full"):
        raise ValueError("el modo debe ser 'supervisado' o 'full'")
    ficha = proyecto.buscar_ficha(slug)
    if not ficha or not os.path.isfile(ficha):
        raise FileNotFoundError(f"no se encontró .factory/proyecto.json para {slug}")
    with open(ficha, "r", encoding="utf8") as f:
        datos = json.load(f)
    datos["modo_autonomia"] = modo
    with open(ficha, "w", encoding="utf8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return modo


def main(argv=None):
    args = (argv if argv is not None else sys.argv)[1:]
    if not args:
        print("=== MODOS DE AUTONOMÍA DE LA FACTORÍA LYAI ===")
        for p in proyecto.listar_proyectos():
            slug = p["slug"]
            modo = p.get("modo_autonomia", "supervisado")
            icono = "⚡ FULL AUTO" if modo == "full" else "🛡️ SUPERVISADO (Tu OK)"
            print(f"  • {slug:18} → {icono}")
        print("\nPara cambiar: modo.py <slug> full|supervisado")
        return 0

    slug = args[0]
    if len(args) == 1:
        cfg = proyecto.cargar(slug)
        modo = cfg.get("modo_autonomia", "supervisado")
        print(f"Proyecto {cfg['slug']}: modo_autonomia = {modo}")
        return 0

    nuevo_modo = args[1].lower()
    try:
        fijar_modo(slug, nuevo_modo)
        cfg = proyecto.cargar(slug)
        icono = "⚡ FULL AUTO (auto-fusión y auto-despliegue activo)" if nuevo_modo == "full" else "🛡️ SUPERVISADO (espera OK en Tu OK)"
        print(f"✓ {cfg['slug']} actualizado a modo {nuevo_modo.upper()}: {icono}")
    except Exception as e:
        sys.exit(f"Error: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
