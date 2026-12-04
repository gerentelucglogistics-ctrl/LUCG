#!/usr/bin/env bash
# Comprobación de build (D-04, T-00.3-50): los prototipos no llegan a prod. Para la consola (web) y la PWA (driver):
# el build con VITE_APP_ENV=prod no contiene `data-prototipo` y el de VITE_APP_ENV=dev sí (así la prueba no es vacía).
# Deja al final un build prod. Solo bash y pnpm.
set -euo pipefail
cd "$(dirname "$0")/../.."

fallos=0

comprobar() {
  local app="$1" dir="$2"

  VITE_APP_ENV=prod pnpm --filter "$app" build >/dev/null
  if grep -rq 'data-prototipo' "$dir/dist"; then
    echo "FALLA: el build prod de $app contiene data-prototipo" >&2
    fallos=$((fallos + 1))
  fi

  VITE_APP_ENV=dev pnpm --filter "$app" build >/dev/null
  if ! grep -rq 'data-prototipo' "$dir/dist"; then
    echo "FALLA: el build dev de $app no contiene data-prototipo (la comprobación sería vacía)" >&2
    fallos=$((fallos + 1))
  fi

  VITE_APP_ENV=prod pnpm --filter "$app" build >/dev/null
  echo "OK: $app (prod sin prototipos, dev con prototipos)"
}

comprobar @lucg/web apps/web
comprobar @lucg/driver apps/driver

if [ "$fallos" -ne 0 ]; then
  echo "sin-prototipo: $fallos fallos" >&2
  exit 1
fi
echo "sin-prototipo: OK"
