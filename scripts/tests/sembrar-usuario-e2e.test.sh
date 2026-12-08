#!/usr/bin/env bash
# Regresión de scripts/sembrar-usuario-e2e.sh (usuarios de e2e en dev y local). Sin red ni Supabase: un `curl` falso
# antepuesto al PATH registra método y ruta y responde según el guion del caso. Comprueba que nunca corre contra prod
# y que la salida no contiene el correo ni la clave de prueba.
set -uo pipefail
cd "$(dirname "$0")/../.."
S=scripts/sembrar-usuario-e2e.sh
CORREO_PRUEBA="e2e.secreto@example.test"
CLAVE_PRUEBA="clave-e2e-secreta"
ID_PRUEBA="11111111-2222-3333-4444-555555555555"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin"

cat > "$tmp/bin/curl" <<'FALSO'
#!/usr/bin/env bash
metodo=GET; url=""; destino=""; cuerpo=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) destino="$2"; shift 2 ;;
    -w|-H) shift 2 ;;
    -X) metodo="$2"; shift 2 ;;
    -d) cuerpo="$2"; shift 2 ;;
    http*) url="$1"; shift ;;
    *) shift ;;
  esac
done
ruta="${url#*/auth/v1}"; ruta="${ruta%%\?*}"
echo "$metodo $ruta" >> "$FALSO_LOG"
[ -n "$cuerpo" ] && echo "$cuerpo" >> "$FALSO_LOG.cuerpos"
responder() { printf '%s' "$2" > "$destino"; printf '%s' "$1"; }
case "$metodo $ruta" in
  "POST /admin/users")
    if [ "${FALSO_EXISTE:-0}" = 1 ]; then responder 422 '{"error_code":"email_exists"}'; else responder 200 '{}'; fi ;;
  "GET /admin/users")
    if [ "${FALSO_SIN_ID:-0}" = 1 ]; then
      responder 200 '{"users":[]}'
    else
      responder 200 "{\"users\":[{\"id\":\"$FALSO_ID\",\"email\":\"$FALSO_CORREO\"}]}"
    fi ;;
  "PUT /admin/users/"*) responder 200 "{\"id\":\"$FALSO_ID\"}" ;;
  *) responder 404 '{}' ;;
esac
FALSO
chmod +x "$tmp/bin/curl"

fallos=0
total=0

correr() {
  : > "$tmp/log"; : > "$tmp/log.cuerpos"
  env PATH="$tmp/bin:$PATH" FALSO_LOG="$tmp/log" FALSO_ID="$ID_PRUEBA" FALSO_CORREO="$CORREO_PRUEBA" \
    SUPABASE_URL="https://dev.example.test" SUPABASE_SECRET_KEY="llave-falsa" \
    E2E_USER_ADMIN="$CORREO_PRUEBA" E2E_PASS_ADMIN="$CLAVE_PRUEBA" \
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
  if grep -qF -e "$CORREO_PRUEBA" -e "$CLAVE_PRUEBA" -e "$ID_PRUEBA" -e "llave-falsa" "$tmp/out"; then
    echo "FALLO la salida contiene el correo, la clave o el id: $desc"; fallos=$((fallos + 1))
  fi
}

correr bash "$S" prod; caso "prod nunca" 1 $? ""
correr bash "$S" dev; caso "usuario nuevo: solo crea" 0 $? "POST /admin/users;"
grep -q '"org_tipo":"lucg","roles":\["superadministrador"\]' <(tr -d ' \n' < "$tmp/log.cuerpos") \
  || { echo "FALLO el alta no lleva app_metadata con el rol"; fallos=$((fallos + 1)); }

correr env FALSO_EXISTE=1 bash "$S" local coordinador
caso "usuario existente: lo busca y actualiza clave y rol" 0 $? "POST /admin/users;GET /admin/users;PUT /admin/users/$ID_PRUEBA;"

correr env FALSO_EXISTE=1 FALSO_SIN_ID=1 bash "$S" local
caso "existe pero no aparece en la lista: error" 1 $? "POST /admin/users;GET /admin/users;"

correr env -u E2E_PASS_ADMIN bash "$S" dev; caso "sin clave" 1 $?

# Modo cuenta (D-18, D-20): usuario externo con app_metadata de cuenta.
CUENTA_PRUEBA="99999999-aaaa-bbbb-cccc-000000000001"
correr env E2E_CUENTA_X_ID="$CUENTA_PRUEBA" bash "$S" dev consulta E2E_USER_ADMIN E2E_PASS_ADMIN E2E_CUENTA_X_ID
caso "modo cuenta: crea el usuario externo" 0 $? "POST /admin/users;"
grep -q "\"org_tipo\":\"cuenta\",\"org_id\":\"$CUENTA_PRUEBA\",\"roles\":\[\"consulta\"\]" <(tr -d ' \n' < "$tmp/log.cuerpos") \
  || { echo "FALLO el alta no lleva app_metadata de cuenta con org_id y rol"; fallos=$((fallos + 1)); }

correr env E2E_CUENTA_X_ID="$CUENTA_PRUEBA" bash "$S" local administrador E2E_USER_ADMIN E2E_PASS_ADMIN E2E_CUENTA_X_ID
caso "modo cuenta: administrador" 0 $? "POST /admin/users;"

correr env E2E_CUENTA_X_ID="$CUENTA_PRUEBA" bash "$S" dev coordinador E2E_USER_ADMIN E2E_PASS_ADMIN E2E_CUENTA_X_ID
caso "rol interno en modo cuenta: rechazado" 1 $? ""
correr env E2E_CUENTA_X_ID="$CUENTA_PRUEBA" bash "$S" dev superadministrador E2E_USER_ADMIN E2E_PASS_ADMIN E2E_CUENTA_X_ID
caso "superadministrador en modo cuenta: rechazado" 1 $? ""
correr bash "$S" dev consulta
caso "rol externo sin cuenta: rechazado" 1 $? ""
correr bash "$S" dev consulta E2E_USER_ADMIN E2E_PASS_ADMIN E2E_CUENTA_X_ID
caso "modo cuenta con la variable de id vacía" 1 $? ""
correr env E2E_CUENTA_X_ID="$CUENTA_PRUEBA" bash "$S" prod consulta E2E_USER_ADMIN E2E_PASS_ADMIN E2E_CUENTA_X_ID
caso "modo cuenta nunca en prod" 1 $? ""

if [ "$fallos" -ne 0 ]; then
  echo "sembrar-usuario-e2e: ${fallos} de ${total} casos con FALLO"
  exit 1
fi
echo "sembrar-usuario-e2e: OK (${total} casos)"
