#!/usr/bin/env bash
# Regresión de scripts/compuerta-2-5.sh (plan 02.5-15): sin red. Solo casos que terminan antes de leer el entorno (gh y
# el llavero): uso, rechazo de «prod» y salida dentro del repo. Compara el código de salida y que no deje carpetas.
set -uo pipefail
cd "$(dirname "$0")/../.."
RAIZ="$(pwd -P)"
S="$RAIZ/scripts/compuerta-2-5.sh"
fallos=0
total=0

falla() { echo "FALLA: $1"; fallos=$((fallos + 1)); }

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# caso <rc_esperado> <descripción> <argumentos...>: entorno vacío, sin gh ni llavero a mano.
caso() {
  local esperado="$1" desc="$2" rc
  shift 2
  total=$((total + 1))
  env -i PATH="/usr/bin:/bin" HOME="$tmp" bash "$S" "$@" >"$tmp/salida" 2>&1
  rc=$?
  [ "$rc" = "$esperado" ] || falla "$desc: rc=$rc (esperado $esperado)"
}

caso 2 "sin argumentos"
caso 2 "un solo argumento" preparar
caso 2 "tres argumentos" preparar "$tmp/a" extra
caso 2 "paso desconocido" leer "$tmp/a"
[ ! -e "$tmp/a" ] || falla "paso desconocido: creó la carpeta de salida"

caso 3 "salida con prod" todo "$tmp/prod-x"
[ ! -e "$tmp/prod-x" ] || falla "salida con prod: creó la carpeta de salida"
caso 3 "salida con PROD" verificar "$tmp/PROD"
caso 3 "paso con prod" prod "$tmp/b"
caso 3 "prod gana al uso" todo "$tmp/c" Prod

caso 1 "salida dentro del repo" preparar "$RAIZ/.compuerta-2-5-prueba"
[ ! -e "$RAIZ/.compuerta-2-5-prueba" ] || { falla "salida dentro del repo: dejó la carpeta"; rmdir "$RAIZ/.compuerta-2-5-prueba"; }
grep -q "fuera del repo" "$tmp/salida" || falla "salida dentro del repo: falta el aviso"

if [ "$fallos" -gt 0 ]; then
  echo "compuerta-2-5: $fallos de $total casos fallaron" >&2
  exit 1
fi
echo "compuerta-2-5: OK ($total casos)"
