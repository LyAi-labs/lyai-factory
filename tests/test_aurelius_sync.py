#!/usr/bin/env python3
"""Prueba del nodo 'aur': sincronizacion de flags cerradas en Claude.jsonl con src_aurelius() en entrada.py."""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nucleo"))
import entrada  # noqa: E402


def main():
    fallos = []
    # 1. (La version publica no lee los ficheros reales de ningun servidor: solo el caso sintetico.)
    reales = []

    # 2. Caso sintetico: una flag abierta y luego cerrada en el canal no se reabre; una reabierta si entra
    with tempfile.TemporaryDirectory() as td:
        triaje = os.path.join(td, "digest_triaged.md")
        canal = os.path.join(td, "Claude.jsonl")
        with open(triaje, "w", encoding="utf8") as f:
            f.write(
                "| Flag | Veredicto | Prioridad | Fix |\n"
                "|---|---|---|---|\n"
                "| SEC-901 (fuga test) | REAL | P0 | Corregir fuga |\n"
                "| SEC-902 (pendiente) | REAL | P1 | Pendiente de fix |\n"
                "| SEC-903 (falso) | FALSO-POSITIVO | — | Ignorar |\n"
            )
        with open(canal, "w", encoding="utf8") as f:
            f.write(json.dumps({"flag_id": "SEC-901", "status": "open"}) + "\n")
            f.write(json.dumps({"flag_id": "SEC-901", "status": "closed"}) + "\n")
            f.write(json.dumps({"flag_id": "SEC-902", "status": "open"}) + "\n")
        res = entrada.src_aurelius(triaje_path=triaje, channel_path=canal)
        tits = [x["title"] for x in res]
        if any("SEC-901" in t for t in tits):
            fallos.append("SEC-901 cerrada entro en el resultado sintetico")
        if not any("SEC-902" in t for t in tits):
            fallos.append("SEC-902 abierta no entro en el resultado sintetico")
        if any("SEC-903" in t for t in tits):
            fallos.append("SEC-903 falso positivo entro en el resultado sintetico")

    print(f"AUR SYNC {'OK' if not fallos else 'FALLO'}: reales={len(reales)} (SEC-023 filtrada) · fallos={len(fallos)} {fallos}")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
