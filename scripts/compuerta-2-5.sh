#!/usr/bin/env bash
# Compuerta de la fase 2.5 (D-19) contra la consola de dev:
#   bash scripts/compuerta-2-5.sh <preparar|clasificar|retener|contar|verificar|todo> <salida>
# <salida> es la carpeta privada del simulacro, fuera del repo (estado de la corrida, PDF de la etiqueta y del conteo,
# resumen). `todo` corre preparar → clasificar → retener → contar → verificar.
#
# Cada paso corre e2e/compuerta-2-5.spec.ts (proyecto compuerta-dev-2-5) con COMPUERTA_PASO. Llena el entorno de
# Playwright sin imprimir nada: URLs y clave publicable de dev desde las variables de GitHub (gh), usuario y clave del
# coordinador del simulacro (llavero: lucg-dev-simulacro-coordinador, cuenta = usuario) y bypass de Vercel (llavero:
# vercel-bypass-web). El paso clasificar lee la etiqueta LUCG con apps/api/scripts/leer_etiquetas.py (uv).
#
# Solo dev: se niega (exit 3) si algún argumento menciona prod (regla 9).
# Códigos: 0 ok, 1 fallo, 2 uso, 3 prod.
set -euo pipefail

for a in "$@"; do
  if [[ "$(printf '%s' "$a" | tr '[:upper:]' '[:lower:]')" == *prod* ]]; then
    echo "compuerta-2-5: argumento con «prod» rechazado; la compuerta solo corre en dev" >&2
    exit 3
  fi
done

uso() {
  echo "uso: bash scripts/compuerta-2-5.sh <preparar|clasificar|retener|contar|verificar|todo> <carpeta-de-salida>" >&2
  exit 2
}
[ $# -eq 2 ] || uso
case "$1" in
  preparar|clasificar|retener|contar|verificar|todo) ;;
  *) uso ;;
esac
PASO="$1"

cd "$(dirname "${BASH_SOURCE[0]}")/.."
RAIZ="$(pwd -P)"
NUEVA=0
[ -d "$2" ] || NUEVA=1
mkdir -p "$2"
SALIDA="$(cd "$2" && pwd -P)"
case "$SALIDA/" in
  "$RAIZ"/*)
    [ "$NUEVA" -eq 0 ] || rmdir "$SALIDA"
    echo "compuerta-2-5: la salida debe estar fuera del repo" >&2
    exit 1
    ;;
esac
chmod 700 "$SALIDA"

# --- entorno de Playwright contra dev (nada se imprime) ---------------------------------------------------------
entorno() {
  local servicio_usuario=lucg-dev-simulacro-coordinador v
  llavero() { security find-generic-password -s "$1" -w 2>/dev/null; }
  cuenta_llavero() {
    security find-generic-password -s "$1" 2>/dev/null | sed -n 's/^ *"acct"<blob>="\(.*\)"$/\1/p'
  }
  variable() { gh variable get "$1" 2>/dev/null; }

  SIMULACRO_SALIDA="$SALIDA"
  BASE_URL_WEB="$(variable URL_WEB_DEV)"
  BASE_URL_API="$(variable API_URL_DEV)"
  E2E_SUPABASE_URL="$(variable E2E_SUPABASE_URL)"
  E2E_SUPABASE_PUBLISHABLE_KEY="$(variable E2E_SUPABASE_PUBLISHABLE_KEY)"
  E2E_USER_ADMIN="$(cuenta_llavero "$servicio_usuario")"
  E2E_PASS_ADMIN="$(llavero "$servicio_usuario")"
  VERCEL_BYPASS_WEB="$(llavero vercel-bypass-web || true)"
  for v in BASE_URL_WEB BASE_URL_API E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY E2E_USER_ADMIN E2E_PASS_ADMIN; do
    [ -n "${!v}" ] || { echo "compuerta-2-5: falta ${v}" >&2; exit 1; }
  done
  case "$BASE_URL_WEB $BASE_URL_API" in
    *-dev.*\ *-dev.*) ;;
    *) echo "compuerta-2-5: las URL no son de dev" >&2; exit 1 ;;
  esac
  export SIMULACRO_SALIDA BASE_URL_WEB BASE_URL_API E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY \
    E2E_USER_ADMIN E2E_PASS_ADMIN VERCEL_BYPASS_WEB
}

paso() {
  echo "compuerta-2-5: paso $1"
  COMPUERTA_PASO="$1" pnpm exec playwright test e2e/compuerta-2-5.spec.ts --project=compuerta-dev-2-5 --reporter=line
}

entorno
# Lo que deja la corrida (estado, PDF, resumen) solo lo lee quien corre la compuerta.
umask 077
if [ "$PASO" = todo ]; then
  for p in preparar clasificar retener contar verificar; do paso "$p"; done
else
  paso "$PASO"
fi
case "$PASO" in
  todo|verificar) echo "compuerta-2-5: resumen en $SALIDA/resumen.md" ;;
esac
