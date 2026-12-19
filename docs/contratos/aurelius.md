# Contrato de llamada a Aurelius · AI Factory de LyAi

**Lugar en la fábrica**: Aurelius no es un revisor más ni una etapa de la cadena. Está por encima, en el escalón 2 de la escalera de mando de la constitución. El Revisor de Seguridad (Gemini) revisa cada diff y no lo sustituye.

## Sus notas son una entrada

Igual que los errores, los issues y Dependabot: `entrada.py` (`src_aurelius`) lee cada 15 minutos su triaje (`$FACTORY_AUDITOR_DIGEST`) y mete en el inbox las filas `REAL` y `DECISIÓN-IGNACIO`. Falsos positivos y duplicados no entran. P0 entra como crítico, P1 como alto y P2 como medio.

El arreglo se construye y se revisa solo. Aplicarlo sigue siendo decisión humana: sale siempre por la vía con aprobación de Ignacio, nunca por el despliegue directo.

## Cuándo se llama

Llamar a Aurelius **no detiene la fábrica**. Lo único que la detiene es el veto activo (`parar()` en `orquestar.py`) o el fichero STOP. Un rechazo del Revisor de Seguridad ya devuelve el trabajo al Builder por la vía normal, sin depender de Aurelius.

| Disparador en la fábrica | Quién llama | Prioridad |
|---|---|---|
| Veredicto de Seguridad `rechazado` con riesgo Alto o Crítico | Orquestador | `urgent` |
| Secreto expuesto (A11) | Quien lo detecta | `urgent` |
| Fallo de seguridad preexistente fuera del diff | Quien lo detecta | `high` |
| Diff que toca auth, secretos, RGPD o rutas de Traefik | Spec writer | `high` |
| Seguridad `blocked` durante toda la ejecución | Orquestador | `high` |
| Cierre de sesión | Sesión | normal |
| Pedir un `/security-audit` a medida | Proyecto | `urgent` |

## Mensaje

Una línea JSON en `$FACTORY_CHANNELS_DIR/Aurelius.jsonl`:

```json
{"timestamp":"…Z","from":"factory-<rol>","to":"aurelius","msg_type":"alert","status":"open","priority":"urgent|high","flag_id":"SEC-PROPOSED-<proyecto>-<slug>","context":"(server, <ruta>)","run":"<id de ejecución o null>","content":"[AUR-065] Contexto=… Qué falla… Verificable: <comando y resultado>… Qué se ha hecho…"}
```

- Sin los dos marcadores de AUR-065 (contexto y comando verificable), el mensaje no vale.
- Nunca incluye el valor de un secreto: solo su ruta o su SHA-256.
- El ID canónico (`SEC-XXX`) lo asigna Aurelius; quien propone solo usa `SEC-PROPOSED-`.
