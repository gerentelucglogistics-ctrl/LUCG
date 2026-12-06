#!/usr/bin/env bash
# Corre el CLI de Railway con el token de PROYECTO del entorno dev (llavero: railway-lucg-dev-deploy).
# Uso: ./scripts/railway-dev.sh <args de railway>   p. ej.  ./scripts/railway-dev.sh run --service api -- <cmd>
# El token es de dev: no sirve para prod. Además se niega si algún argumento menciona prod (regla 9).
# Nunca imprime el token.
set -euo pipefail

for a in "$@"; do
  if [[ "$(printf '%s' "$a" | tr '[:upper:]' '[:lower:]')" == *prod* ]]; then
    echo "railway-dev: argumento con «prod» rechazado; este envoltorio solo trabaja en dev" >&2
    exit 3
  fi
done

RAILWAY_TOKEN=$(security find-generic-password -s railway-lucg-dev-deploy -w 2>/dev/null) || {
  echo "railway-dev: no se encontró railway-lucg-dev-deploy en el llavero" >&2
  exit 1
}
export RAILWAY_TOKEN
exec railway "$@"
