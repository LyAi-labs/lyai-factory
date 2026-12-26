# Contribuir a LyAi Factory

1. Trabaja en una rama corta (`feat/...`, `fix/...`), nunca directo sobre `main`.
2. Antes de abrir un PR ejecuta:
   - `cd alternativas/ai-studio-0218063b && npm run lint && npm run build && npm test`
   - Si tocas la extensión VS Code: `cd vscode && ./instalar.sh` (o `npm run build`).
3. Si el cambio es visible en UI, adjunta capturas de escritorio (`1440×900`) y móvil (`390×844`).
4. Nunca incluyas `.env`, tokens, claves ni rutas privadas en commits ni en capturas.
