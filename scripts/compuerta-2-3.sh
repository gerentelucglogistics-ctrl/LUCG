#!/usr/bin/env bash
# Compuerta H2 de la fase 2.3 (D-15) contra la consola de dev: bash scripts/compuerta-2-3.sh <preparar|verificar> <salida>
# <salida> es la carpeta privada del simulacro, fuera del repo (rótulos, lista de códigos e ids).
#
# Llena el entorno de Playwright sin imprimir nada: URLs y clave publicable de dev desde las variables de GitHub (gh),
# usuario y clave del coordinador del simulacro (llavero: lucg-dev-simulacro-coordinador, cuenta = usuario), bypass de
# Vercel (llavero: vercel-bypass-web) y, solo en preparar, la dirección del simulacro (llavero:
# lucg-dev-correo-simulacro). Solo dev: se niega (exit 3) si algún argumento menciona prod (regla 9).
# Códigos: 0 ok, 1 fallo, 2 uso, 3 prod.
set -euo pipefail

for a in "$@"; do
  if [[ "$(printf '%s' "$a" | tr '[:upper:]' '[:lower:]')" == *prod* ]]; then
    echo "compuerta-2-3: argumento con «prod» rechazado; la compuerta solo corre en dev" >&2
    exit 3
  fi
done

if [ $# -ne 2 ] || { [ "$1" != preparar ] && [ "$1" != verificar ]; }; then
  echo "uso: bash scripts/compuerta-2-3.sh <preparar|verificar> <carpeta-de-salida>" >&2
  exit 2
fi

cd "$(dirname "${BASH_SOURCE[0]}")/.."
RAIZ="$(pwd -P)"
mkdir -p "$2"
chmod 700 "$2"
SALIDA="$(cd "$2" && pwd -P)"
case "$SALIDA/" in
  "$RAIZ"/*) echo "compuerta-2-3: la salida debe estar fuera del repo" >&2; exit 1 ;;
esac

SERVICIO_USUARIO=lucg-dev-simulacro-coordinador
llavero() { security find-generic-password -s "$1" -w 2>/dev/null; }
cuenta_llavero() {
  security find-generic-password -s "$1" 2>/dev/null | sed -n 's/^ *"acct"<blob>="\(.*\)"$/\1/p'
}
variable() { gh variable get "$1" 2>/dev/null; }

COMPUERTA_PASO="$1"
SIMULACRO_SALIDA="$SALIDA"
BASE_URL_WEB="$(variable URL_WEB_DEV)"
BASE_URL_API="$(variable API_URL_DEV)"
E2E_SUPABASE_URL="$(variable E2E_SUPABASE_URL)"
E2E_SUPABASE_PUBLISHABLE_KEY="$(variable E2E_SUPABASE_PUBLISHABLE_KEY)"
E2E_USER_ADMIN="$(cuenta_llavero "$SERVICIO_USUARIO")"
E2E_PASS_ADMIN="$(llavero "$SERVICIO_USUARIO")"
VERCEL_BYPASS_WEB="$(llavero vercel-bypass-web || true)"
for v in BASE_URL_WEB BASE_URL_API E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY E2E_USER_ADMIN E2E_PASS_ADMIN; do
  [ -n "${!v}" ] || { echo "compuerta-2-3: falta ${v}" >&2; exit 1; }
done
case "$BASE_URL_WEB $BASE_URL_API" in
  *-dev.*\ *-dev.*) ;;
  *) echo "compuerta-2-3: las URL no son de dev" >&2; exit 1 ;;
esac
export COMPUERTA_PASO SIMULACRO_SALIDA BASE_URL_WEB BASE_URL_API E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY \
  E2E_USER_ADMIN E2E_PASS_ADMIN VERCEL_BYPASS_WEB

if [ "$COMPUERTA_PASO" = preparar ]; then
  SIMULACRO_CORREO="$(llavero lucg-dev-correo-simulacro)"
  [ -n "$SIMULACRO_CORREO" ] || { echo "compuerta-2-3: falta lucg-dev-correo-simulacro en el llavero" >&2; exit 1; }
  export SIMULACRO_CORREO
fi

exec pnpm exec playwright test e2e/compuerta-2-3.spec.ts --project=compuerta-dev-2-3 --reporter=line
