#!/bin/bash
# Lista los ficheros de CODIGO del commit en curso (fuera de alternativas/ y docs/).
git diff --cached --name-only --diff-filter=ACMR \
  | grep -E '\.(py|sh|ts|tsx|js|mjs)$' | grep -vE '^(alternativas|docs)/' || true
