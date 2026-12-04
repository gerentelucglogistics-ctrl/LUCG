#!/usr/bin/env bash
# Carga un archivo IMILE al API de dev por el endpoint y espera el reporte (plan 01.2-07).
# Uso: ./scripts/importar-dev.sh <archivo.xlsx> <cuenta_id>    (o: just importar-imile-dev <archivo> <cuenta>)
#
# Lee del entorno o de .env.dev: BASE_URL_API, E2E_SUPABASE_URL, E2E_SUPABASE_PUBLISHABLE_KEY, E2E_USER_ADMIN,
# E2E_PASS_ADMIN. Solo apunta a dev: se niega (exit 3) si BASE_URL_API no dice dev, dice prod o es el host de
# prod (regla 9, ADR-008). Idempotency-Key = sha256(archivo + cuenta): reejecutar devuelve la misma importación.
# Nunca imprime el token ni valores de celdas: solo el id, el estado y los conteos.
# Salida: 0 COMPLETADA, 2 COMPLETADA_CON_ERRORES, 1 FALLIDA, tiempo agotado o error; 3 destino no permitido.
set -euo pipefail

INTERVALO=10
TOPE_SEGUNDOS=$((45 * 60))
HOST_PROD="api.lucglogistics.com"
TIPO_XLSX="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

if [ "$#" -ne 2 ]; then
  echo "uso: $0 <archivo.xlsx> <cuenta_id>" >&2
  exit 1
fi
ARCHIVO="$1"
CUENTA="$2"

[ -f .env.dev ] && set -a && . ./.env.dev && set +a

for var in BASE_URL_API E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY E2E_USER_ADMIN E2E_PASS_ADMIN; do
  if [ -z "${!var:-}" ]; then
    echo "falta ${var}" >&2
    exit 1
  fi
done

url=$(printf '%s' "$BASE_URL_API" | tr '[:upper:]' '[:lower:]')
host=${url#*://}
host=${host%%/*}
host=${host%%:*}
if [[ "$url" != *dev* || "$url" == *prod* || "$host" == "$HOST_PROD" ]]; then
  echo "BASE_URL_API no es de dev: este script nunca apunta a prod" >&2
  exit 3
fi

if [[ "$ARCHIVO" != *.xlsx ]]; then
  echo "el archivo debe ser .xlsx" >&2
  exit 1
fi
if [ ! -f "$ARCHIVO" ]; then
  echo "no se encontró el archivo" >&2
  exit 1
fi
if ! [[ "$CUENTA" =~ ^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$ ]]; then
  echo "cuenta_id no es un uuid" >&2
  exit 1
fi

sha256() { # lee stdin
  if command -v sha256sum >/dev/null 2>&1; then sha256sum | cut -d' ' -f1; else shasum -a 256 | cut -d' ' -f1; fi
}

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
chmod 700 "$tmp"

# Token del usuario e2e: credenciales por stdin y cabecera desde archivo (no quedan en la lista de procesos).
jq -n --arg e "$E2E_USER_ADMIN" --arg p "$E2E_PASS_ADMIN" '{email: $e, password: $p}' |
  curl -sS -o "$tmp/login.json" -w '%{http_code}' -H "apikey: ${E2E_SUPABASE_PUBLISHABLE_KEY}" \
    -H 'Content-Type: application/json' --data-binary @- \
    "${E2E_SUPABASE_URL}/auth/v1/token?grant_type=password" >"$tmp/login.code"
token=$(jq -r '.access_token // empty' "$tmp/login.json" 2>/dev/null || true)
if [ -z "$token" ]; then
  echo "no se pudo iniciar sesión (HTTP $(cat "$tmp/login.code"))" >&2
  exit 1
fi
printf 'Authorization: Bearer %s\n' "$token" >"$tmp/auth"
unset token

clave=$( (sha256 <"$ARCHIVO"; printf '%s' "$CUENTA") | sha256)

code=$(curl -sS -o "$tmp/post.json" -w '%{http_code}' -H @"$tmp/auth" -H "Idempotency-Key: ${clave}" \
  --form-string "cuenta_id=${CUENTA}" -F "archivo=@${ARCHIVO};type=${TIPO_XLSX}" \
  "${BASE_URL_API}/api/v1/importaciones/imile")
if [[ "$code" != 2?? ]]; then
  echo "la carga falló (HTTP ${code}): $(jq -r '.type // "sin tipo"' "$tmp/post.json" 2>/dev/null || echo "sin tipo")" >&2
  exit 1
fi
id=$(jq -r '.id' "$tmp/post.json")
echo "importación ${id}"

espera=0
while :; do
  code=$(curl -sS -o "$tmp/get.json" -w '%{http_code}' -H @"$tmp/auth" \
    "${BASE_URL_API}/api/v1/importaciones/${id}")
  if [[ "$code" == 2?? ]]; then
    estado=$(jq -r '.estado' "$tmp/get.json")
    jq -c '{estado, conteos}' "$tmp/get.json"
    case "$estado" in
      COMPLETADA) exit 0 ;;
      COMPLETADA_CON_ERRORES) exit 2 ;;
      FALLIDA)
        echo "error: $(jq -r '.error // ""' "$tmp/get.json")" >&2
        exit 1
        ;;
    esac
  else
    echo "consulta HTTP ${code}" >&2
  fi
  if [ "$espera" -ge "$TOPE_SEGUNDOS" ]; then
    echo "tiempo agotado esperando la importación ${id}" >&2
    exit 1
  fi
  sleep "$INTERVALO"
  espera=$((espera + INTERVALO))
done
