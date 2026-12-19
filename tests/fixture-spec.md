---
id: e2e-prueba-fabrica
origen: tarea
carril: FTD
riesgo: codigo
humano: si
humano_motivo: prueba de la fabrica, Ignacio decide todo
estado: borrador
creado: 2026-10-30
---
# Funcion clamp de prueba

## Qué
Añadir `tests/e2e_clamp.py` con una funcion `clamp(x, lo, hi)` y sus asserts, para demostrar la cadena completa. No se fusiona nunca.

## Alcance
- Entra: ese fichero.
- Fuera de alcance: cualquier otro fichero.

## Criterios de aceptación
- CUANDO x queda fuera del rango EL SISTEMA DEBE devolver el limite. Comprobación: `python3 tests/e2e_clamp.py && test -f tests/e2e_clamp.py`

## Ficheros
- `tests/e2e_clamp.py`

## Brain citado
- `docs/constitucion.md`

## Sin comprobar
- nada

## Checklist
- [ ] Escribir la funcion y sus asserts · prueba: `test -f tests/e2e_clamp.py`

## Evidencia
pendiente

## Siguiente paso
Ejecutar el Builder.
