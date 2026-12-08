#!/usr/bin/env bash
# Siembra las dos cuentas e2e de la fase 2.1 («E2E Cuenta A» y «E2E Cuenta B», DIRECTO) por la API, nunca por SQL (D-20).
# Solo dev o local: nunca prod. Es idempotente: busca por nombre y crea solo las que faltan, con Idempotency-Key fija.
# La cuenta B nace con contrato inicial por defecto (SUBCONTRATISTA, operador responsable sintético) y recibe la llegada
# sintética de una fila (apps/api/tests/fixtures/imile/llegada_e2e_cuenta_b.xlsx, guía E2E-GUIA-B-0001) con
# Idempotency-Key fija: así B tiene un envío legible que A no debe ver (prueba e2e/rls-externos.spec.ts).
#
# Uso: API_URL=... SUPABASE_URL=... SUPABASE_PUBLISHABLE_KEY=... E2E_USER_ADMIN=... E2E_PASS_ADMIN=... \
#        ./scripts/sembrar-cuentas-e2e.sh dev|local ARCHIVO_SALIDA
# Escribe E2E_CUENTA_A_ID=<uuid> y E2E_CUENTA_B_ID=<uuid> en ARCHIVO_SALIDA (en CI, "$GITHUB_ENV"): son ids, no secretos.
# El superadministrador e2e inicia sesión con la clave publicable; el token nunca se imprime.
set -euo pipefail
ENTORNO="${1:-}"
SALIDA_IDS="${2:-}"
case "$ENTORNO" in
  dev|local) ;;
  *) echo "Entorno no permitido: '${ENTORNO}'. Solo dev o local (las cuentas e2e nunca se crean en prod)." >&2; exit 1 ;;
esac
[ -n "$SALIDA_IDS" ] || { echo "Falta el archivo de salida" >&2; exit 1; }
: "${API_URL:?API_URL requerido}"
: "${SUPABASE_URL:?SUPABASE_URL requerido}"
: "${SUPABASE_PUBLISHABLE_KEY:?SUPABASE_PUBLISHABLE_KEY requerido}"
: "${E2E_USER_ADMIN:?E2E_USER_ADMIN requerido}"
: "${E2E_PASS_ADMIN:?E2E_PASS_ADMIN requerido}"

RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
FIXTURE="${RAIZ}/apps/api/tests/fixtures/imile/llegada_e2e_cuenta_b.xlsx"
[ -f "$FIXTURE" ] || { echo "Falta la fixture ${FIXTURE}" >&2; exit 1; }
API="${API_URL%/}/api/v1"
PAUSA="${E2E_PAUSA_SEG:-2}"
INTENTOS="${E2E_INTENTOS:-30}" # 30 x 2 s = 60 s
LLAVE_LLEGADA="e2e-cuenta-b-llegada"
NOMBRE_A="E2E Cuenta A"
NOMBRE_B="E2E Cuenta B"

respuesta=$(mktemp)
trap 'rm -f "$respuesta"' EXIT
TOKEN=""

# http METODO URL [CUERPO_JSON] [IDEMPOTENCY_KEY]: imprime el código HTTP; el cuerpo queda en $respuesta.
http() {
  local args=(-s -o "$respuesta" -w '%{http_code}' -X "$1" "$2")
  if [ -n "$TOKEN" ]; then args+=(-H "Authorization: Bearer ${TOKEN}"); fi
  if [ -n "${4:-}" ]; then args+=(-H "Idempotency-Key: $4"); fi
  if [ -n "${3:-}" ]; then args+=(-H "Content-Type: application/json" -d "$3"); fi
  curl "${args[@]}" || true # sin conexión, -w ya imprime 000
}

# Sesión del superadministrador e2e (la clave publicable va como apikey, igual que en los specs).
cuerpo=$(jq -n --arg e "$E2E_USER_ADMIN" --arg p "$E2E_PASS_ADMIN" '{email:$e,password:$p}')
codigo=$(curl -s -o "$respuesta" -w '%{http_code}' -X POST "${SUPABASE_URL%/}/auth/v1/token?grant_type=password" \
  -H "apikey: ${SUPABASE_PUBLISHABLE_KEY}" -H "Content-Type: application/json" -d "$cuerpo" || true)
[ "$codigo" = "200" ] || { echo "No se pudo iniciar sesión con el usuario e2e (HTTP ${codigo})" >&2; exit 1; }
TOKEN=$(jq -r '.access_token // empty' "$respuesta")
[ -n "$TOKEN" ] || { echo "La sesión del usuario e2e no trajo credencial de acceso" >&2; exit 1; }

codigo=$(http GET "${API}/cuentas?tipo=DIRECTO")
[ "$codigo" = "200" ] || { echo "Error HTTP ${codigo} al listar las cuentas" >&2; exit 1; }
existentes=$(cat "$respuesta")

id_por_nombre() { jq -r --arg n "$1" '[.[] | select(.nombre == $n)][0].id // empty' <<<"$existentes"; }

# crear_cuenta NOMBRE LLAVE CUERPO: crea y deja el id en $ID_CREADO.
crear_cuenta() {
  local codigo
  codigo=$(http POST "${API}/cuentas" "$3" "$2")
  case "$codigo" in
    200|201) ;;
    *) echo "Error HTTP ${codigo} al crear la cuenta e2e '$1'" >&2; exit 1 ;;
  esac
  ID_CREADO=$(jq -r '.id // empty' "$respuesta")
  [ -n "$ID_CREADO" ] || { echo "La cuenta e2e '$1' no devolvió id" >&2; exit 1; }
}

ID_A=$(id_por_nombre "$NOMBRE_A")
if [ -z "$ID_A" ]; then
  crear_cuenta "$NOMBRE_A" "e2e-cuenta-a" "$(jq -n --arg n "$NOMBRE_A" '{tipo:"DIRECTO",nombre:$n}')"
  ID_A="$ID_CREADO"
fi

ID_B=$(id_por_nombre "$NOMBRE_B")
if [ -z "$ID_B" ]; then
  # Día de hoy en Bogotá (regla 7): la API decide VIGENTE/PROGRAMADO con la fecha de Bogotá, no con la de UTC.
  hoy=$(TZ=America/Bogota date +%Y-%m-%d)
  cuerpo_b=$(jq -n --arg n "$NOMBRE_B" --arg h "$hoy" '{
    tipo:"DIRECTO", nombre:$n,
    contrato_inicial:{vigente_desde:$h, modalidad_legal:"SUBCONTRATISTA",
      operador_responsable:{razon_social:"E2E Operador", nit:"900000000-1"}}}')
  crear_cuenta "$NOMBRE_B" "e2e-cuenta-b" "$cuerpo_b"
  ID_B="$ID_CREADO"
fi

# Llegada sintética de B: reenviarla con la misma clave y el mismo archivo devuelve la misma importación (regla 4).
codigo=$(curl -s -o "$respuesta" -w '%{http_code}' -X POST "${API}/importaciones/imile" \
  -H "Authorization: Bearer ${TOKEN}" -H "Idempotency-Key: ${LLAVE_LLEGADA}" \
  --form-string "cuenta_id=${ID_B}" -F "archivo=@${FIXTURE}" || true)
case "$codigo" in
  200|201|202) ;;
  *) echo "Error HTTP ${codigo} al importar la llegada sintética de la cuenta B" >&2; exit 1 ;;
esac
ID_IMPORTACION=$(jq -r '.id // empty' "$respuesta")
[ -n "$ID_IMPORTACION" ] || { echo "La importación de la cuenta B no devolvió id" >&2; exit 1; }

# Espera hasta 60 s a que el worker la deje terminada.
estado=""
for _ in $(seq 1 "$INTENTOS"); do
  codigo=$(http GET "${API}/importaciones/${ID_IMPORTACION}")
  if [ "$codigo" = "200" ]; then
    estado=$(jq -r '.estado // empty' "$respuesta")
    case "$estado" in
      COMPLETADA) break ;;
      COMPLETADA_CON_ERRORES|FALLIDA) echo "La importación de la cuenta B terminó en ${estado}" >&2; exit 1 ;;
    esac
  fi
  sleep "$PAUSA"
done
[ "$estado" = "COMPLETADA" ] || { echo "La importación de la cuenta B no terminó en 60 s (estado: ${estado:-desconocido})" >&2; exit 1; }

{
  echo "E2E_CUENTA_A_ID=${ID_A}"
  echo "E2E_CUENTA_B_ID=${ID_B}"
} >> "$SALIDA_IDS"
echo "cuentas e2e A y B listas; llegada sintética de B importada"
