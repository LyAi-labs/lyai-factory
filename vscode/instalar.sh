#!/bin/bash
# instala la extensión Factoría LyAi (v1.0.0) en VS Code y Antigravity IDE
set -euo pipefail
cd "$(dirname "$0")"

echo "==> Compilando bundle TypeScript con esbuild..."
npx --yes esbuild@0.28.2 src/extension.ts --bundle --platform=node --target=node20 --outfile=dist/extension.js --external:vscode

if [ ! -s dist/extension.js ]; then
  echo "ERROR: dist/extension.js no se ha generado correctamente" >&2
  exit 1
fi

echo "==> Empaquetando VSIX..."
npx --yes @vscode/vsce@3.6.0 package --allow-missing-repository -o factoria.vsix

SRV=$(ls -td ~/.vscode-server/cli/servers/Stable-*/server/bin/code-server 2>/dev/null | head -1 || true)
if [ -n "$SRV" ] && [ -x "$SRV" ]; then
  echo "==> Instalando en VS Code Server ($SRV)..."
  "$SRV" --install-extension "$PWD/factoria.vsix" --force 2>/dev/null || echo "AVISO: code-server no disponible para instalación directa en este entorno. El paquete factoria.vsix está listo para instalación manual."
else
  echo "AVISO: code-server no encontrado en ruta habitual. El paquete factoria.vsix está listo para instalación manual."
fi

echo "==> Completado con éxito: factoria.vsix"
