#!/usr/bin/env bash
# Regresión de scripts/sembrar-cuentas-e2e.sh (cuentas e2e A y B en dev y local, D-20). Sin red: un `curl` falso antepuesto
# al PATH registra método, ruta y llaves de idempotencia, y responde según el guion del caso. Comprueba que nunca corre
# contra prod, que no duplica cuentas, que la llegada de B lleva la llave fija y que la salida no contiene correos,
# claves ni tokens.
set -uo pipefail
cd "$(dirname "$0")/../.."
S=scripts/sembrar-cuentas-e2e.sh
CORREO_PRUEBA="e2e.secreto@example.test"
CLAVE_PRUEBA="clave-e2e-secreta"
TOKEN_PRUEBA="token-falso-secreto"
ID_A="aaaaaaaa-0000-0000-0000-00000000000a"
ID_B="bbbbbbbb-0000-0000-0000-00000000000b"
ID_IMP="cccccccc-0000-0000-0000-00000000000c"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin"

cat > "$tmp/bin/curl" <<'FALSO'
#!/usr/bin/env bash
metodo=GET; url=""; destino=""; llave=""; formas=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) destino="$2"; shift 2 ;;
    -w) shift 2 ;;
    -X) metodo="$2"; shift 2 ;;
    -d) echo "$2" >> "$FALSO_LOG.cuerpos"; shift 2 ;;
    -H) case "$2" in Idempotency-Key:*) llave="${2#Idempotency-Key: }" ;; esac; shift 2 ;;
    --form-string|-F) formas="$formas $1"; shift 2 ;;
    http*) url="$1"; shift ;;
    *) shift ;;
  esac
done
ruta="${url#*://*/}"; ruta="/${ruta%%\?*}"
echo "$metodo $ruta${llave:+ [$llave]}${formas:+ ($formas )}" >> "$FALSO_LOG"
responder() { printf '%s' "$2" > "$destino"; printf '%s' "$1"; }
case "$metodo $ruta" in
  "POST /auth/v1/token") responder 200 "{\"access_token\":\"$FALSO_TOKEN\"}" ;;
  "GET /api/v1/cuentas") responder 200 "$FALSO_CUENTAS" ;;
  "POST /api/v1/cuentas")
    if [ "$llave" = "e2e-cuenta-a" ]; then responder 201 "{\"id\":\"$FALSO_ID_A\"}"; else responder 201 "{\"id\":\"$FALSO_ID_B\"}"; fi ;;
  "POST /api/v1/importaciones/imile") responder 202 "{\"id\":\"$FALSO_ID_IMP\",\"estado\":\"PENDIENTE\"}" ;;
  "GET /api/v1/importaciones/$FALSO_ID_IMP") responder 200 "{\"id\":\"$FALSO_ID_IMP\",\"estado\":\"$FALSO_ESTADO\"}" ;;
  *) responder 404 '{}' ;;
esac
FALSO
chmod +x "$tmp/bin/curl"

fallos=0
total=0
AMBAS="[{\"id\":\"$ID_A\",\"nombre\":\"E2E Cuenta A\"},{\"id\":\"$ID_B\",\"nombre\":\"E2E Cuenta B\"}]"

correr() {
  : > "$tmp/log"; : > "$tmp/log.cuerpos"; : > "$tmp/ids"
  env PATH="$tmp/bin:$PATH" FALSO_LOG="$tmp/log" FALSO_TOKEN="$TOKEN_PRUEBA" FALSO_ID_A="$ID_A" FALSO_ID_B="$ID_B" \
    FALSO_ID_IMP="$ID_IMP" FALSO_ESTADO=COMPLETADA FALSO_CUENTAS="[]" E2E_PAUSA_SEG=0 E2E_INTENTOS=3 \
    API_URL="https://api.dev.example.test" SUPABASE_URL="https://dev.example.test" \
    SUPABASE_PUBLISHABLE_KEY="clave-publicable-falsa" E2E_USER_ADMIN="$CORREO_PRUEBA" E2E_PASS_ADMIN="$CLAVE_PRUEBA" \
    "$@" > "$tmp/out" 2>&1
}

caso() { # descripcion rc_esperado rc_obtenido [registro_esperado]
  total=$((total + 1))
  local desc="$1" esperado="$2" rc="$3" registro="${4-}"
  if [ "$rc" != "$esperado" ]; then
    echo "FALLO rc=$rc (esperado $esperado): $desc"; fallos=$((fallos + 1)); return
  fi
  if [ -n "$registro" ] && [ "$(tr '\n' ';' < "$tmp/log")" != "$registro" ]; then
    echo "FALLO llamadas '$(tr '\n' ';' < "$tmp/log")' (esperado '$registro'): $desc"; fallos=$((fallos + 1)); return
  fi
  if grep -qF -e "$CORREO_PRUEBA" -e "$CLAVE_PRUEBA" -e "$TOKEN_PRUEBA" -e "clave-publicable-falsa" "$tmp/out"; then
    echo "FALLO la salida contiene el correo, la clave o el token: $desc"; fallos=$((fallos + 1))
  fi
}

IMPORTAR="POST /api/v1/importaciones/imile [e2e-cuenta-b-llegada] ( --form-string -F );GET /api/v1/importaciones/$ID_IMP;"

correr bash "$S" prod "$tmp/ids"; caso "prod nunca" 1 $? ""
correr bash "$S" dev; caso "sin archivo de salida" 1 $?
correr env -u E2E_PASS_ADMIN bash "$S" dev "$tmp/ids"; caso "sin clave" 1 $?
correr env -u API_URL bash "$S" dev "$tmp/ids"; caso "sin API_URL" 1 $?

# Ambas existen: no se crea nada, solo se importa la llegada de B y se escriben los ids.
correr env FALSO_CUENTAS="$AMBAS" bash "$S" dev "$tmp/ids"
caso "ambas existen: no llama POST /cuentas" 0 $? "POST /auth/v1/token;GET /api/v1/cuentas;$IMPORTAR"
grep -qx "E2E_CUENTA_A_ID=$ID_A" "$tmp/ids" && grep -qx "E2E_CUENTA_B_ID=$ID_B" "$tmp/ids" \
  || { echo "FALLO el archivo de salida no trae los ids de A y B"; fallos=$((fallos + 1)); }

# Ninguna existe: crea A y B (una vez cada una, con llave fija por nombre; B lleva contrato inicial).
correr bash "$S" local "$tmp/ids"
caso "ninguna existe: crea las dos" 0 $? \
  "POST /auth/v1/token;GET /api/v1/cuentas;POST /api/v1/cuentas [e2e-cuenta-a];POST /api/v1/cuentas [e2e-cuenta-b];$IMPORTAR"

grep -q '"nombre":"E2E Cuenta B","contrato_inicial":{"vigente_desde":"[0-9-]*","modalidad_legal":"SUBCONTRATISTA","operador_responsable"' \
  <(tr -d ' \n' < "$tmp/log.cuerpos" | sed 's/"nombre":"E2ECuentaB"/"nombre":"E2E Cuenta B"/') \
  || { echo "FALLO el alta de B no lleva contrato_inicial SUBCONTRATISTA con operador"; fallos=$((fallos + 1)); }

# WR-01: el contrato inicial de B usa el día de Bogotá, no el de UTC. Un `date` falso simula las 20:00 de Bogotá
# (ya es mañana en UTC): solo responde el día de Bogotá si recibe TZ=America/Bogota.
cat > "$tmp/bin/date" <<'FALSO_DATE'
#!/usr/bin/env bash
if [ "${TZ-}" = "America/Bogota" ]; then echo "2026-12-08"; else echo "2026-12-09"; fi
FALSO_DATE
chmod +x "$tmp/bin/date"
correr bash "$S" local "$tmp/ids"
caso "contrato inicial de B con el día de Bogotá" 0 $?
grep -q '"vigente_desde":"2026-12-08"' <(tr -d ' \n' < "$tmp/log.cuerpos") \
  || { echo "FALLO el contrato inicial de B no usa el día de Bogotá"; fallos=$((fallos + 1)); }
rm -f "$tmp/bin/date"

# Solo falta B: un solo POST /cuentas.
correr env FALSO_CUENTAS="[{\"id\":\"$ID_A\",\"nombre\":\"E2E Cuenta A\"}]" bash "$S" dev "$tmp/ids"
caso "falta una: un solo POST /cuentas" 0 $? \
  "POST /auth/v1/token;GET /api/v1/cuentas;POST /api/v1/cuentas [e2e-cuenta-b];$IMPORTAR"

# Importación que no termina o falla: error.
correr env FALSO_CUENTAS="$AMBAS" FALSO_ESTADO=PROCESANDO bash "$S" dev "$tmp/ids"
caso "la importación no termina a tiempo" 1 $?
correr env FALSO_CUENTAS="$AMBAS" FALSO_ESTADO=FALLIDA bash "$S" dev "$tmp/ids"
caso "la importación falla" 1 $?
[ ! -s "$tmp/ids" ] || { echo "FALLO escribió ids con la importación fallida"; fallos=$((fallos + 1)); }

if [ "$fallos" -ne 0 ]; then
  echo "sembrar-cuentas-e2e: ${fallos} de ${total} casos con FALLO"
  exit 1
fi
echo "sembrar-cuentas-e2e: OK (${total} casos)"
