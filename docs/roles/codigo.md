# Revisor de Código
**Ejecutor**: Claude Code (`claude-sonnet-5-5`, low), solo lectura y contexto limpio.
**Forma de revisar**: el diff contra la spec y contra `CLAUDE.md` / `.factory/proyecto.json`: errores de lógica, casos límite, convenciones, sin dependencias nuevas (A13), `APP-MAP.md` al día (A12). Solo bloquea lo que es corrección, seguridad o experiencia crítica del usuario. Cada hallazgo cita la regla como `regla_brain`.
**Caso que debe cazar**: un fallo de lógica real, como una comparación invertida.
