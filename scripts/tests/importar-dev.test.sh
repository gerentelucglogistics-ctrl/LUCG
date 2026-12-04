#!/usr/bin/env bash
# Regresión de scripts/importar-dev.sh (plan 01.2-07): sin red. Cada caso corre en un directorio vacío (no hay
# .env.dev que cargar) y con el entorno limpio; compara el código de salida y que no se filtren valores.
set -uo pipefail
cd "$(dirname "$0")/../.."
S="$(pwd)/scripts/importar-dev.sh"
fallos=0
total=0

falla() { echo "FALLA: $1"; fallos=$((fallos + 1)); }

vacio=$(mktemp -d)
trap 'rm -rf "$vacio"' EXIT
touch "$vacio/mes.xlsx" "$vacio/mes.csv"
CUENTA=00000000-0000-4000-8000-000000000001
SECRETO="clave-secreta-de-prueba"

# corre <BASE_URL_API o vacío> <archivo> → deja rc y la salida combinada en $vacio/salida
corre() {
  local base="$1" archivo="$2" vars=(PATH="$PATH" HOME="$HOME")
  if [ -n "$base" ]; then
    vars+=(BASE_URL_API="$base" E2E_SUPABASE_URL="http://127.0.0.1:9" E2E_SUPABASE_PUBLISHABLE_KEY="$SECRETO"
      E2E_USER_ADMIN="usuario@ejemplo.com" E2E_PASS_ADMIN="$SECRETO")
  fi
  (cd "$vacio" && env -i "${vars[@]}" bash "$S" "$archivo" "$CUENTA") >"$vacio/salida" 2>&1
}

caso() { # rc_esperado ("!0" = distinto de 0) descripción base archivo
  local esperado="$1" desc="$2" rc
  total=$((total + 1))
  corre "$3" "$4"
  rc=$?
  if [ "$esperado" = "!0" ]; then
    [ "$rc" != 0 ] || falla "$desc: rc=0"
  elif [ "$rc" != "$esperado" ]; then
    falla "$desc: rc=$rc (esperado $esperado)"
  fi
  if grep -q "$SECRETO" "$vacio/salida"; then falla "$desc: imprime un valor secreto"; fi
}

total=$((total + 1))
bash -n "$S" || falla "bash -n"

caso "!0" "sin variables" "" "$vacio/mes.xlsx"
grep -q "falta BASE_URL_API" "$vacio/salida" || falla "sin variables: no dice qué falta"
caso 3 "URL con prod" "https://api.prod.ejemplo" "$vacio/mes.xlsx"
caso 3 "host real de prod" "https://api.lucglogistics.com" "$vacio/mes.xlsx"
caso 3 "host real de prod con ruta" "https://API.lucglogistics.com/dev" "$vacio/mes.xlsx"
caso 3 "URL sin dev" "https://api.ejemplo.com" "$vacio/mes.xlsx"
caso "!0" "archivo .csv" "https://api-dev.ejemplo.com" "$vacio/mes.csv"
caso "!0" "archivo inexistente" "https://api-dev.ejemplo.com" "$vacio/no-existe.xlsx"

total=$((total + 1))
if grep -Eq '^[^#]*set -x' "$S"; then falla "usa set -x"; fi
total=$((total + 1))
# Ningún echo/printf del token ni de la clave, salvo el printf que escribe el archivo de cabeceras.
if grep -Ei '^[^#]*(echo|printf)[^#]*\$\{?(token|E2E_PASS_ADMIN)' "$S" | grep -vq '>"\$tmp/auth"$'; then
  falla "imprime el token o la clave"
fi
total=$((total + 1))
grep -q 'printf .Authorization: Bearer %s\\n. "\$token" >"\$tmp/auth"$' "$S" || falla "token fuera del archivo de cabeceras"

if [ "$fallos" -gt 0 ]; then
  echo "importar-dev: ${fallos} de ${total} casos fallaron"
  exit 1
fi
echo "importar-dev: OK (${total} casos)"
