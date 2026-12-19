#!/bin/bash
# pre-receive.sh · Server-Side Git Hook para la Factoría IA de LyAi
# Rechaza pushes con commits anónimos o sin trazabilidad (#TASK-<id>, task/<id>, t-<id> o prefijos formales)
set -euo pipefail

while read -r oldrev newrev refname; do
  if [ "$newrev" = "0000000000000000000000000000000000000000" ]; then
    continue
  fi

  if [ "$oldrev" = "0000000000000000000000000000000000000000" ]; then
    revs="$newrev"
  else
    revs="$oldrev..$newrev"
  fi

  for commit in $(git rev-list "$revs"); do
    msg=$(git log -1 --format=%B "$commit")
    if ! echo "$msg" | grep -qE "(#TASK-[A-Za-z0-9_-]+|task/[A-Za-z0-9_-]+|t-[a-z0-9]+|feat\(|fix\(|chore\(|docs\(|test\(|refactor\()"; then
      echo "ERROR [pre-receive]: El commit $commit no incluye trazabilidad de tarea (#TASK-<id> o prefijo convencional formal)" >&2
      echo "Mensaje: $msg" >&2
      exit 1
    fi
  done
done
exit 0
