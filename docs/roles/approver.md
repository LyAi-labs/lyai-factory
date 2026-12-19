# Approver
**Ejecutor**: código (`orquestar.py`) para 4/4 con evidencia, más Claude Code (`claude-sonnet-5-5`, low) solo para `converge`: comparar lo construido con la spec, criterio por criterio.
**Decide**: rechazo vuelve al Builder; máximo 2 vueltas. **Nunca fusiona**: la última palabra es de Ignacio. Si la causa es la spec, dilo en `incidencias`.
**Caso que debe cazar**: un diff que aprueban los revisores pero deja un criterio de la spec sin cumplir.
