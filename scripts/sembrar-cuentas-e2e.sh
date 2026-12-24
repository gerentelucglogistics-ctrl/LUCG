#!/usr/bin/env bash
# Siembra por la API, nunca por SQL (D-20 de 2.1), las cuentas e2e: «E2E Cuenta A» y «E2E Cuenta B» (DIRECTO) y
# «ZZ E2E Aliada sin conector» (ALIADO sin conector IMILE, D-15 de 3.5.1).
# Solo dev o local: nunca prod. Es idempotente: busca por nombre y crea solo las que faltan, con Idempotency-Key fija.
# La cuenta B y la aliada nacen con contrato inicial (SUBCONTRATISTA, operador responsable sintético). B queda además con
# un envío de guía E2E-GUIA-B-0001, que A no debe ver (prueba e2e/rls-externos.spec.ts): si el resolvedor no la
# encuentra, se captura con datos sintéticos e Idempotency-Key fija. Ninguna de estas cuentas importa archivos IMILE.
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

API="${API_URL%/}/api/v1"
NOMBRE_A="E2E Cuenta A"
NOMBRE_B="E2E Cuenta B"
# El prefijo ZZ la ordena después de las cuentas IMILE: así no cambia la cuenta por defecto de la consola.
NOMBRE_ALIADA="ZZ E2E Aliada sin conector"
GUIA_B="E2E-GUIA-B-0001"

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

# Sin filtro por tipo: hay que ver las DIRECTO y la aliada.
codigo=$(http GET "${API}/cuentas")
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

# Día de hoy en Bogotá (regla 7): la API decide VIGENTE/PROGRAMADO con la fecha de Bogotá, no con la de UTC.
hoy=$(TZ=America/Bogota date +%Y-%m-%d)

# cuerpo_con_contrato TIPO NOMBRE: alta con contrato inicial SUBCONTRATISTA vigente desde hoy.
cuerpo_con_contrato() {
  jq -n --arg t "$1" --arg n "$2" --arg h "$hoy" '{
    tipo:$t, nombre:$n,
    contrato_inicial:{vigente_desde:$h, modalidad_legal:"SUBCONTRATISTA",
      operador_responsable:{razon_social:"E2E Operador", nit:"900000000-1"}}}'
}

ID_A=$(id_por_nombre "$NOMBRE_A")
if [ -z "$ID_A" ]; then
  crear_cuenta "$NOMBRE_A" "e2e-cuenta-a" "$(jq -n --arg n "$NOMBRE_A" '{tipo:"DIRECTO",nombre:$n}')"
  ID_A="$ID_CREADO"
fi

ID_B=$(id_por_nombre "$NOMBRE_B")
if [ -z "$ID_B" ]; then
  crear_cuenta "$NOMBRE_B" "e2e-cuenta-b" "$(cuerpo_con_contrato DIRECTO "$NOMBRE_B")"
  ID_B="$ID_CREADO"
fi

if [ -z "$(id_por_nombre "$NOMBRE_ALIADA")" ]; then
  crear_cuenta "$NOMBRE_ALIADA" "e2e-aliada-sin-conector" "$(cuerpo_con_contrato ALIADO "$NOMBRE_ALIADA")"
fi

# Guía de B: si ya existe (de esta siembra o de una anterior) no se crea nada. Los errores solo llevan el código HTTP o
# el `resultado`, nunca el cuerpo.
codigo=$(http GET "${API}/envios/resolver?ref=${GUIA_B}&cuenta_id=${ID_B}")
case "$codigo" in
  200)
    resultado=$(jq -r '.resultado // empty' "$respuesta")
    [ "$resultado" = "ENCONTRADO" ] \
      || { echo "La guía de la cuenta B no se resolvió a un solo envío (resultado: ${resultado:-desconocido})" >&2; exit 1; }
    ;;
  404)
    captura=$(jq -n --arg c "$ID_B" --arg g "$GUIA_B" '{
      cuenta_id:$c, referencia:$g, caja_aqui:false, bultos:1, destinatario:"Destinatario Prueba B",
      telefono:"3000000002", direccion:"Calle 2 # 2-2", municipio:"Apartadó"}')
    codigo=$(http POST "${API}/capturas" "$captura" "e2e-cuenta-b-guia")
    case "$codigo" in
      200|201) ;;
      *) echo "Error HTTP ${codigo} al capturar la guía de la cuenta B" >&2; exit 1 ;;
    esac
    ;;
  *) echo "Error HTTP ${codigo} al buscar la guía de la cuenta B" >&2; exit 1 ;;
esac

{
  echo "E2E_CUENTA_A_ID=${ID_A}"
  echo "E2E_CUENTA_B_ID=${ID_B}"
} >> "$SALIDA_IDS"
echo "cuentas e2e listas: A, B con su guía y la aliada sin conector"
