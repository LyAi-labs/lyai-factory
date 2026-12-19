#!/usr/bin/env python3
"""Prueba de nucleo/benchmark.py (Nodo 'lab' · Benchmark Lab de 36 casos etiquetados)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "nucleo"))
import benchmark  # noqa: E402


def main():
    rep = benchmark.ejecutar_corpus()
    fallos = []
    if rep["corpus_total"] < 30:
        fallos.append(f"corpus_total < 30: {rep['corpus_total']}")
    if rep["failed"] != 0:
        fallos.append(f"casos fallidos: {rep['fallos_detalle']}")
    if rep["detection_rate"] != 1.0 or rep["false_positive_rate"] != 0.0:
        fallos.append(f"detection_rate={rep['detection_rate']} fp_rate={rep['false_positive_rate']}")
    if not rep["comparacion_n_valida_n1"]["promocion_autorizada"]:
        fallos.append("promocion N->N+1 no autorizada")

    print(
        f"BENCHMARK LAB {'OK' if not fallos else 'FALLO'}: corpus={rep['passed']}/{rep['corpus_total']} "
        f"(defectos_cazados={rep['planted_defects_caught']}/{rep['planted_defects_total']}, "
        f"falsos_positivos={rep['false_positives']}) · Q={rep['vector_calidad_Q']} · fallos={len(fallos)} {fallos}"
    )
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
