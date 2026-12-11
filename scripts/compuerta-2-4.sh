#!/usr/bin/env bash
# Compuerta de la fase 2.4 (D-10) contra la consola de dev:
#   bash scripts/compuerta-2-4.sh <preparar|leer|escanear|verificar|todo> <salida>
# <salida> es la carpeta privada del simulacro, fuera del repo (PDF de etiquetas, códigos esperados y leídos, ids y
# resumen). `todo` corre preparar → leer → escanear → leer → verificar.
#
# - preparar, escanear y verificar corren e2e/compuerta-2-4.spec.ts (proyecto compuerta-dev-2-4) con COMPUERTA_PASO.
#   Llenan el entorno de Playwright sin imprimir nada: URLs y clave publicable de dev desde las variables de GitHub (gh),
#   usuario y clave del coordinador del simulacro (llavero: lucg-dev-simulacro-coordinador, cuenta = usuario) y bypass de
#   Vercel (llavero: vercel-bypass-web).
# - leer pasa cada <salida>/*.pdf por apps/api/scripts/leer_etiquetas.py (zxing, Code128 y QR) contra
#   esperados-<pdf>.txt y deja la columna de texto en leidos-<pdf>.txt; falla si algún PDF no coincide.
#
# Solo dev: se niega (exit 3) si algún argumento menciona prod (regla 9).
# Códigos: 0 ok, 1 fallo, 2 uso, 3 prod.
set -euo pipefail

for a in "$@"; do
  if [[ "$(printf '%s' "$a" | tr '[:upper:]' '[:lower:]')" == *prod* ]]; then
    echo "compuerta-2-4: argumento con «prod» rechazado; la compuerta solo corre en dev" >&2
    exit 3
  fi
done

uso() {
  echo "uso: bash scripts/compuerta-2-4.sh <preparar|leer|escanear|verificar|todo> <carpeta-de-salida>" >&2
  exit 2
}
[ $# -eq 2 ] || uso
case "$1" in
  preparar|leer|escanear|verificar|todo) ;;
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
    echo "compuerta-2-4: la salida debe estar fuera del repo" >&2
    exit 1
    ;;
esac
chmod 700 "$SALIDA"

# --- leer: zxing sobre cada PDF (no necesita credenciales) ------------------------------------------------------
leer() {
  local pdf nombre esperados lectura fallo=0 n=0
  shopt -s nullglob
  for pdf in "$SALIDA"/*.pdf; do
    n=$((n + 1))
    nombre="$(basename "$pdf" .pdf)"
    esperados="$SALIDA/esperados-$nombre.txt"
    [ -f "$esperados" ] || { echo "compuerta-2-4: falta esperados-$nombre.txt" >&2; fallo=1; continue; }
    lectura="$(umask 077 && mktemp "$SALIDA/.lectura-XXXXXX")"
    if (cd apps/api && uv run --quiet python scripts/leer_etiquetas.py "$pdf" --esperados "$esperados") >"$lectura"; then
      echo "compuerta-2-4: $nombre.pdf OK ($(cut -f3 "$lectura" | sort -u | wc -l | tr -d ' ') códigos)"
    else
      echo "compuerta-2-4: $nombre.pdf no coincide con sus esperados" >&2
      fallo=1
    fi
    (umask 077 && cut -f3 "$lectura" | sort -u >"$SALIDA/leidos-$nombre.txt")
    rm -f "$lectura"
  done
  shopt -u nullglob
  [ "$n" -gt 0 ] || { echo "compuerta-2-4: no hay PDF en la salida (¿corrió preparar?)" >&2; return 1; }
  return "$fallo"
}

# --- pasos de Playwright contra dev -----------------------------------------------------------------------------
entorno_listo=0
entorno() {
  [ "$entorno_listo" -eq 0 ] || return 0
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
    [ -n "${!v}" ] || { echo "compuerta-2-4: falta ${v}" >&2; exit 1; }
  done
  case "$BASE_URL_WEB $BASE_URL_API" in
    *-dev.*\ *-dev.*) ;;
    *) echo "compuerta-2-4: las URL no son de dev" >&2; exit 1 ;;
  esac
  export SIMULACRO_SALIDA BASE_URL_WEB BASE_URL_API E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY \
    E2E_USER_ADMIN E2E_PASS_ADMIN VERCEL_BYPASS_WEB
  entorno_listo=1
}

playwright() {
  entorno
  COMPUERTA_PASO="$1" pnpm exec playwright test e2e/compuerta-2-4.spec.ts --project=compuerta-dev-2-4 --reporter=line
}

case "$PASO" in
  leer) leer ;;
  todo)
    playwright preparar
    leer
    playwright escanear
    leer
    playwright verificar
    echo "compuerta-2-4: resumen en $SALIDA/resumen-2-4.txt"
    ;;
  *) playwright "$PASO" ;;
esac
