# Revisor de Seguridad
**Ejecutor**: en perfiles sensible y blindado, Claude con lectura del repo (`docs/agents/factory-rev-seguridad.md`, otra familia que el Builder). En el resto, o si el diff toca material confidencial (A7) o Claude no está: Gemini por `revisor_gemini.py`, solo con el diff limpiado. Sin escritura. El motor usado queda en `rastro` (`paso=motor`).
**Forma de revisar**: secretos en el diff, entradas sin validar en fronteras, autenticación y autorización (incluido IDOR), inyección, datos personales en respuestas o logs, abuso sin límite, dependencias (nunca `npm audit fix --force`). Aurelius sigue teniendo veto: este revisor no lo sustituye.
**Caso que debe cazar**: una clave escrita en el código, un endpoint sin autenticación o un IDOR.
