#!/usr/bin/env bash
# Regresión de scripts/sembrar-cuentas-e2e.sh (cuentas e2e A, B y la aliada sin conector en dev y local). Sin red: un
# `curl` falso antepuesto al PATH registra método, ruta y llaves de idempotencia, y responde según las variables del caso.
# Comprueba que nunca corre contra prod, que no duplica cuentas ni la guía de B, que nunca importa archivos y que la
# salida no contiene correos, claves, tokens ni cuerpos de respuesta.
set -uo pipefail
cd "$(dirname "$0")/../.."
S=scripts/sembrar-cuentas-e2e.sh
CORREO_PRUEBA="e2e.secreto@example.test"
CLAVE_PRUEBA="clave-e2e-secreta"
TOKEN_PRUEBA="token-falso-secreto"
CUERPO_PRUEBA="cuerpo-de-respuesta-privado"
ID_A="aaaaaaaa-0000-0000-0000-00000000000a"
ID_B="bbbbbbbb-0000-0000-0000-00000000000b"
ID_ALIADA="dddddddd-0000-0000-0000-00000000000d"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin"

cat > "$tmp/bin/curl" <<'FALSO'
#!/usr/bin/env bash
metodo=GET; url=""; destino=""; llave=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) destino="$2"; shift 2 ;;
    -w) shift 2 ;;
    -X) metodo="$2"; shift 2 ;;
    -d) echo "$2" >> "$FALSO_LOG.cuerpos"; shift 2 ;;
    -H) case "$2" in Idempotency-Key:*) llave="${2#Idempotency-Key: }" ;; esac; shift 2 ;;
    http*) url="$1"; shift ;;
    *) shift ;;
  esac
done
ruta="${url#*://*/}"; ruta="/${ruta%%\?*}"
echo "$metodo $ruta${llave:+ [$llave]}" >> "$FALSO_LOG"
echo "$metodo $url" >> "$FALSO_LOG.urls"
responder() { printf '%s' "$2" > "$destino"; printf '%s' "$1"; }
case "$metodo $ruta" in
  "POST /auth/v1/token") responder 200 "{\"access_token\":\"$FALSO_TOKEN\"}" ;;
  "GET /api/v1/cuentas") responder 200 "$FALSO_CUENTAS" ;;
  "POST /api/v1/cuentas")
    case "$llave" in
      e2e-cuenta-a) responder 201 "{\"id\":\"$FALSO_ID_A\"}" ;;
      e2e-cuenta-b) responder 201 "{\"id\":\"$FALSO_ID_B\"}" ;;
      e2e-aliada-sin-conector) responder 201 "{\"id\":\"$FALSO_ID_ALIADA\"}" ;;
      *) responder 422 '{}' ;;
    esac ;;
  "GET /api/v1/envios/resolver")
    responder "$FALSO_RESOLVER" "{\"resultado\":\"$FALSO_RESULTADO\",\"detail\":\"$FALSO_CUERPO\"}" ;;
  "POST /api/v1/capturas") responder "$FALSO_CAPTURA" "{\"detail\":\"$FALSO_CUERPO\"}" ;;
  *) responder 404 '{}' ;;
esac
FALSO
chmod +x "$tmp/bin/curl"

fallos=0
total=0
fallar() { echo "FALLO $1"; fallos=$((fallos + 1)); }

cuenta() { printf '{"id":"%s","nombre":"%s"}' "$1" "$2"; }
A=$(cuenta "$ID_A" "E2E Cuenta A")
B=$(cuenta "$ID_B" "E2E Cuenta B")
ALIADA=$(cuenta "$ID_ALIADA" "ZZ E2E Aliada sin conector")
AMBAS="[$A,$B,$ALIADA]"

# Por defecto no existe ninguna cuenta ni la guía; cada caso cambia lo suyo con `env`.
correr() {
  : > "$tmp/log"; : > "$tmp/log.cuerpos"; : > "$tmp/log.urls"; : > "$tmp/ids"
  env PATH="$tmp/bin:$PATH" FALSO_LOG="$tmp/log" FALSO_TOKEN="$TOKEN_PRUEBA" FALSO_CUERPO="$CUERPO_PRUEBA" \
    FALSO_ID_A="$ID_A" FALSO_ID_B="$ID_B" FALSO_ID_ALIADA="$ID_ALIADA" \
    FALSO_CUENTAS="[]" FALSO_RESOLVER=404 FALSO_RESULTADO="" FALSO_CAPTURA=201 \
    API_URL="https://api.dev.example.test" SUPABASE_URL="https://dev.example.test" \
    SUPABASE_PUBLISHABLE_KEY="clave-publicable-falsa" E2E_USER_ADMIN="$CORREO_PRUEBA" E2E_PASS_ADMIN="$CLAVE_PRUEBA" \
    "$@" > "$tmp/out" 2>&1
}
# Todo existe: las tres cuentas y la guía de B.
correr_completo() { correr env FALSO_CUENTAS="$AMBAS" FALSO_RESOLVER=200 FALSO_RESULTADO=ENCONTRADO "$@"; }

caso() { # descripcion rc_esperado rc_obtenido [registro_esperado]
  total=$((total + 1))
  local desc="$1" esperado="$2" rc="$3"
  if grep -qF -e "$CORREO_PRUEBA" -e "$CLAVE_PRUEBA" -e "$TOKEN_PRUEBA" -e "clave-publicable-falsa" \
      -e "$CUERPO_PRUEBA" "$tmp/out"; then
    fallar "la salida contiene el correo, la clave, el token o el cuerpo de una respuesta: $desc"
  fi
  if grep -q "/importaciones" "$tmp/log"; then fallar "llamó a /importaciones: $desc"; fi
  if [ "$rc" != "$esperado" ]; then fallar "rc=$rc (esperado $esperado): $desc"; return; fi
  if [ $# -ge 4 ] && [ "$(tr '\n' ';' < "$tmp/log")" != "$4" ]; then
    fallar "llamadas '$(tr '\n' ';' < "$tmp/log")' (esperado '$4'): $desc"
  fi
}

con_ids() {
  grep -qx "E2E_CUENTA_A_ID=$ID_A" "$tmp/ids" && grep -qx "E2E_CUENTA_B_ID=$ID_B" "$tmp/ids" \
    && [ "$(wc -l < "$tmp/ids" | tr -d ' ')" = "2" ] || fallar "el archivo de salida no trae solo los ids de A y B: $1"
}
sin_ids() { [ ! -s "$tmp/ids" ] || fallar "escribió ids: $1"; }

SESION="POST /auth/v1/token;GET /api/v1/cuentas;"
RESOLVER="GET /api/v1/envios/resolver;"
CAPTURA="POST /api/v1/capturas [e2e-cuenta-b-guia];"
CREAR_A="POST /api/v1/cuentas [e2e-cuenta-a];"
CREAR_B="POST /api/v1/cuentas [e2e-cuenta-b];"
CREAR_ALIADA="POST /api/v1/cuentas [e2e-aliada-sin-conector];"

correr bash "$S" prod "$tmp/ids"; caso "prod nunca" 1 $? ""
correr bash "$S" dev; caso "sin archivo de salida" 1 $?
correr env -u E2E_PASS_ADMIN bash "$S" dev "$tmp/ids"; caso "sin clave" 1 $?
correr env -u API_URL bash "$S" dev "$tmp/ids"; caso "sin API_URL" 1 $?

correr_completo bash "$S" dev "$tmp/ids"
caso "todo existe: ningún POST salvo el de la sesión" 0 $? "$SESION$RESOLVER"
con_ids "todo existe"
grep -qF "GET https://api.dev.example.test/api/v1/envios/resolver?ref=E2E-GUIA-B-0001&cuenta_id=$ID_B" "$tmp/log.urls" \
  || fallar "el resolvedor no lleva la guía y la cuenta B"
grep -qx "GET https://api.dev.example.test/api/v1/cuentas" "$tmp/log.urls" || fallar "el listado de cuentas lleva filtro"

correr bash "$S" local "$tmp/ids"
caso "nada existe: crea las tres cuentas y captura la guía" 0 $? \
  "$SESION$CREAR_A$CREAR_B$CREAR_ALIADA$RESOLVER$CAPTURA"
con_ids "nada existe"
cuerpos=$(jq -cs . "$tmp/log.cuerpos")
jq -e --arg b "$ID_B" '
  ([.[] | select(.contrato_inicial) | [.tipo, .nombre, .contrato_inicial.modalidad_legal]]
    == [["DIRECTO","E2E Cuenta B","SUBCONTRATISTA"], ["ALIADO","ZZ E2E Aliada sin conector","SUBCONTRATISTA"]])
  and ([.[] | select(.referencia)] == [{cuenta_id:$b, referencia:"E2E-GUIA-B-0001", caja_aqui:false, bultos:1,
    destinatario:"Destinatario Prueba B", telefono:"3000000002", direccion:"Calle 2 # 2-2", municipio:"Apartadó"}])
  ' <<<"$cuerpos" >/dev/null || fallar "los cuerpos de las altas o de la captura no son los esperados"

correr_completo env FALSO_CUENTAS="[$A,$B]" bash "$S" dev "$tmp/ids"
caso "falta solo la aliada" 0 $? "$SESION$CREAR_ALIADA$RESOLVER"
con_ids "falta solo la aliada"

correr env FALSO_CUENTAS="$AMBAS" bash "$S" dev "$tmp/ids"
caso "falta solo la guía" 0 $? "$SESION$RESOLVER$CAPTURA"
con_ids "falta solo la guía"

correr_completo env FALSO_RESOLVER=500 bash "$S" dev "$tmp/ids"
caso "el resolvedor responde 500" 1 $? "$SESION$RESOLVER"
sin_ids "resolvedor 500"

correr_completo env FALSO_RESULTADO=AMBIGUO bash "$S" dev "$tmp/ids"
caso "el resolvedor responde AMBIGUO" 1 $? "$SESION$RESOLVER"
sin_ids "resolvedor AMBIGUO"

correr env FALSO_CUENTAS="$AMBAS" FALSO_CAPTURA=409 bash "$S" dev "$tmp/ids"
caso "la captura responde 409" 1 $? "$SESION$RESOLVER$CAPTURA"
sin_ids "captura 409"

# WR-01: los dos contratos iniciales usan el día de Bogotá, no el de UTC. Un `date` falso simula las 20:00 de Bogotá
# (ya es mañana en UTC): solo responde el día de Bogotá si recibe TZ=America/Bogota.
cat > "$tmp/bin/date" <<'FALSO_DATE'
#!/usr/bin/env bash
if [ "${TZ-}" = "America/Bogota" ]; then echo "2026-12-08"; else echo "2026-12-09"; fi
FALSO_DATE
chmod +x "$tmp/bin/date"
correr bash "$S" local "$tmp/ids"
caso "contratos iniciales con el día de Bogotá" 0 $?
[ "$(jq -r '.contrato_inicial.vigente_desde // empty' "$tmp/log.cuerpos" | tr '\n' ';')" = "2026-12-08;2026-12-08;" ] \
  || fallar "los contratos iniciales de B y de la aliada no usan el día de Bogotá"
rm -f "$tmp/bin/date"

if [ "$fallos" -ne 0 ]; then
  echo "sembrar-cuentas-e2e: ${fallos} FALLO en ${total} casos"
  exit 1
fi
echo "sembrar-cuentas-e2e: OK (${total} casos)"
