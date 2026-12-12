#!/usr/bin/env bash
# Compuerta de la fase 3.1 (hojas de ruta, vehículos, asignación por escaneo, recepción y transferencia) contra dev:
#   bash scripts/compuerta-3-1.sh <preparar|hoja|asignar|recibir|transferir|verificar|todo> <salida>
# <salida> es la carpeta privada del simulacro, fuera del repo (estado de la corrida y resumen). `todo` corre
# preparar → hoja → asignar → recibir → transferir → verificar.
#
# Cada paso corre e2e/compuerta-3-1.spec.ts (proyecto compuerta-dev-3-1) con COMPUERTA_PASO. Llena el entorno de
# Playwright sin imprimir nada: URLs y clave publicable de dev desde las variables de GitHub (gh variable), coordinador del
# simulacro (llavero: lucg-dev-simulacro-coordinador), repartidores A y B del simulacro (llavero:
# lucg-dev-simulacro-repartidor-a y lucg-dev-simulacro-repartidor-b; cuenta = usuario, clave = contraseña; plan 03.1-18)
# y bypass de Vercel de la consola y del driver (llavero: vercel-bypass-web, vercel-bypass-driver). Si falta una entrada
# del llavero de los repartidores sale con 4: no hay respaldo (los secretos de GitHub no se pueden leer).
#
# Al final de `verificar` compara la custodia de la cuenta de la corrida con `just custodia-dev comparar` (solo lectura)
# y falla si hay distintos.
#
# Solo dev: se niega (exit 3) si algún argumento menciona prod (regla 9), si el host de una URL de la web, del driver o
# de la API no es `*-dev.lucglogistics.com` con https, o si E2E_SUPABASE_URL no es `https://<ref>.supabase.co` con el
# ref del proyecto de dev (variable SUPABASE_PROJECT_REF del entorno dev de GitHub) (WR-06 de la revisión de 3.1).
# Códigos: 0 ok, 1 fallo, 2 uso, 3 prod, 4 falta una entrada del llavero.
set -euo pipefail

for a in "$@"; do
  if [[ "$(printf '%s' "$a" | tr '[:upper:]' '[:lower:]')" == *prod* ]]; then
    echo "compuerta-3-1: argumento con «prod» rechazado; la compuerta solo corre en dev" >&2
    exit 3
  fi
done

uso() {
  echo "uso: bash scripts/compuerta-3-1.sh <preparar|hoja|asignar|recibir|transferir|verificar|todo> <carpeta-de-salida>" >&2
  exit 2
}
[ $# -eq 2 ] || uso
case "$1" in
  preparar|hoja|asignar|recibir|transferir|verificar|todo) ;;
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
    echo "compuerta-3-1: la salida debe estar fuera del repo" >&2
    exit 1
    ;;
esac
chmod 700 "$SALIDA"

# --- entorno de Playwright contra dev (nada se imprime) ---------------------------------------------------------
llavero() { security find-generic-password -s "$1" -w 2>/dev/null; }
cuenta_llavero() {
  security find-generic-password -s "$1" 2>/dev/null | sed -n 's/^ *"acct"<blob>="\(.*\)"$/\1/p'
}
variable() { gh variable get "$1" 2>/dev/null; }
variable_dev() { gh variable get "$1" --env dev 2>/dev/null; }

# Host de una URL https (sin esquema, ruta, usuario ni puerto), en minúsculas; vacío si no es https.
host_https() {
  local resto
  case "$1" in https://*) ;; *) return 0 ;; esac
  resto="${1#https://}"
  resto="${resto%%[/?#]*}"
  resto="${resto##*@}"
  printf '%s' "${resto%%:*}" | tr '[:upper:]' '[:lower:]'
}

# exit 3 si una URL no es de dev: se mira el host completo, no un «-dev.» en cualquier parte (ruta, consulta).
solo_dev() {
  local u host ref
  for u in "$BASE_URL_WEB" "$BASE_URL_DRIVER" "$BASE_URL_API"; do
    host="$(host_https "$u")"
    [[ "$host" =~ ^[a-z0-9-]+-dev\.lucglogistics\.com$ ]] ||
      { echo "compuerta-3-1: una URL de la web, del driver o de la API no es de dev" >&2; exit 3; }
  done
  ref="$(variable_dev SUPABASE_PROJECT_REF | tr '[:upper:]' '[:lower:]')"
  [[ "$ref" =~ ^[a-z0-9]+$ ]] || { echo "compuerta-3-1: falta SUPABASE_PROJECT_REF del entorno dev" >&2; exit 1; }
  [ "$(host_https "$E2E_SUPABASE_URL")" = "${ref}.supabase.co" ] ||
    { echo "compuerta-3-1: E2E_SUPABASE_URL no es el proyecto de Supabase de dev" >&2; exit 3; }
}

# Usuario y clave de una entrada del llavero en dos variables; sin la entrada, exit 4 con su nombre.
desde_llavero() {
  local entrada="$1" var_usuario="$2" var_clave="$3"
  printf -v "$var_usuario" '%s' "$(cuenta_llavero "$entrada" || true)"
  printf -v "$var_clave" '%s' "$(llavero "$entrada" || true)"
  if [ -z "${!var_usuario}" ] || [ -z "${!var_clave}" ]; then
    echo "compuerta-3-1: falta ${entrada} en el llavero (ver plan 03.1-18)" >&2
    exit 4
  fi
}

entorno() {
  local v
  desde_llavero lucg-dev-simulacro-repartidor-a SIMULACRO_USER_A SIMULACRO_PASS_A
  desde_llavero lucg-dev-simulacro-repartidor-b SIMULACRO_USER_B SIMULACRO_PASS_B

  SIMULACRO_SALIDA="$SALIDA"
  BASE_URL_WEB="$(variable URL_WEB_DEV)"
  BASE_URL_DRIVER="$(variable URL_DRIVER_DEV)"
  BASE_URL_API="$(variable API_URL_DEV)"
  E2E_SUPABASE_URL="$(variable E2E_SUPABASE_URL)"
  E2E_SUPABASE_PUBLISHABLE_KEY="$(variable E2E_SUPABASE_PUBLISHABLE_KEY)"
  E2E_USER_ADMIN="$(cuenta_llavero lucg-dev-simulacro-coordinador)"
  E2E_PASS_ADMIN="$(llavero lucg-dev-simulacro-coordinador)"
  VERCEL_BYPASS_WEB="$(llavero vercel-bypass-web || true)"
  VERCEL_BYPASS_DRIVER="$(llavero vercel-bypass-driver || true)"
  for v in BASE_URL_WEB BASE_URL_DRIVER BASE_URL_API E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY E2E_USER_ADMIN E2E_PASS_ADMIN; do
    [ -n "${!v}" ] || { echo "compuerta-3-1: falta ${v}" >&2; exit 1; }
  done
  solo_dev
  export SIMULACRO_SALIDA BASE_URL_WEB BASE_URL_DRIVER BASE_URL_API E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY \
    E2E_USER_ADMIN E2E_PASS_ADMIN VERCEL_BYPASS_WEB VERCEL_BYPASS_DRIVER \
    SIMULACRO_USER_A SIMULACRO_PASS_A SIMULACRO_USER_B SIMULACRO_PASS_B
}

paso() {
  echo "compuerta-3-1: paso $1"
  COMPUERTA_PASO="$1" pnpm exec playwright test e2e/compuerta-3-1.spec.ts --project=compuerta-dev-3-1 --reporter=line
}

# Re-deriva la custodia de los envíos de la cuenta de la corrida y la compara con la proyección (solo lectura).
custodia() {
  local cuenta resultado
  cuenta="$(node -p 'require(process.argv[1]).cuenta_id' "$SALIDA/compuerta-3-1.json")"
  [[ "$cuenta" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] ||
    { echo "compuerta-3-1: el estado no trae la cuenta de la corrida" >&2; exit 1; }
  echo "compuerta-3-1: custodia-dev comparar de la cuenta de la corrida"
  resultado="$(just custodia-dev comparar --cuenta "$cuenta")" || { echo "$resultado"; echo "compuerta-3-1: la custodia tiene distintos" >&2; exit 1; }
  echo "$resultado"
  grep -q 'distintos: 0$' <<<"$resultado" || { echo "compuerta-3-1: la comparación no reportó 0 distintos" >&2; exit 1; }
  printf -- '- custodia-dev comparar: %s\n' "$(grep 'distintos:' <<<"$resultado")" >>"$SALIDA/resumen.md"
}

entorno
# Lo que deja la corrida (estado, resumen) solo lo lee quien corre la compuerta.
umask 077
if [ "$PASO" = todo ]; then
  for p in preparar hoja asignar recibir transferir verificar; do paso "$p"; done
else
  paso "$PASO"
fi
case "$PASO" in
  todo|verificar)
    custodia
    echo "compuerta-3-1: resumen en $SALIDA/resumen.md"
    ;;
esac
