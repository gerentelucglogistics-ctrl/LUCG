#!/usr/bin/env bash
# Regresión de scripts/provisionar-usuario.sh (D-15, ADR-019). Sin red ni Supabase: un `curl` falso antepuesto al PATH
# registra método y ruta en un archivo y responde según el guion del caso (usuario existente o no, correo sin SMTP).
# Comprueba además que la salida nunca contiene el correo ni el id de prueba (P-01.5-12).
set -uo pipefail
cd "$(dirname "$0")/../.."
S=scripts/provisionar-usuario.sh
CORREO_PRUEBA="persona.secreta@example.test"
ID_PRUEBA="11111111-2222-3333-4444-555555555555"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin"

cat > "$tmp/bin/curl" <<'FALSO'
#!/usr/bin/env bash
# curl falso: -o archivo, -w formato, -X método, -d cuerpo, URL. Guion por variables FALSO_*.
metodo=GET; url=""; destino=""; cuerpo=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) destino="$2"; shift 2 ;;
    -w|-H) shift 2 ;;
    -X) metodo="$2"; shift 2 ;;
    -d) cuerpo="$2"; shift 2 ;;
    -s|-sf) shift ;;
    http*) url="$1"; shift ;;
    *) shift ;;
  esac
done
ruta="${url#*/auth/v1}"; ruta="${ruta%%\?*}"
echo "$metodo $ruta" >> "$FALSO_LOG"
[ -n "$cuerpo" ] && echo "$cuerpo" >> "$FALSO_LOG.cuerpos"
responder() { printf '%s' "$2" > "$destino"; printf '%s' "$1"; }
case "$metodo $ruta" in
  "GET /admin/users")
    if [ "${FALSO_EXISTE:-0}" = 1 ]; then
      responder 200 "{\"users\":[{\"id\":\"$FALSO_ID\",\"email\":\"$FALSO_CORREO\"}]}"
    else
      responder 200 '{"users":[]}'
    fi ;;
  "POST /invite")
    if [ "${FALSO_SIN_SMTP:-0}" = 1 ]; then
      responder 400 '{"code":400,"error_code":"email_address_not_authorized","msg":"Email address not authorized"}'
    else
      responder 200 "{\"id\":\"$FALSO_ID\",\"email\":\"$FALSO_CORREO\"}"
    fi ;;
  "POST /admin/users") responder 200 "{\"id\":\"$FALSO_ID\",\"email\":\"$FALSO_CORREO\"}" ;;
  "PUT /admin/users/"*) responder 200 "{\"id\":\"$FALSO_ID\"}" ;;
  "POST /recover") responder 200 '{}' ;;
  *) responder 404 '{}' ;;
esac
FALSO
chmod +x "$tmp/bin/curl"

fallos=0
total=0

# correr env... -- args: corre el script con el PATH falso; deja la salida en $tmp/out y el registro en $tmp/log
correr() {
  : > "$tmp/log"; : > "$tmp/log.cuerpos"
  env -u PROVISION_CORREO -u PROVISION_ENLACE -u PROVISION_NOMBRE PATH="$tmp/bin:$PATH" FALSO_LOG="$tmp/log" FALSO_ID="$ID_PRUEBA" FALSO_CORREO="$CORREO_PRUEBA" \
    SUPABASE_URL="https://dev.example.test" SUPABASE_SECRET_KEY="clave-falsa" URL_CLAVE="https://app.example.test/clave" \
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
  if grep -qF -e "$CORREO_PRUEBA" -e "$ID_PRUEBA" -e "clave-falsa" "$tmp/out"; then
    echo "FALLO la salida contiene el correo, el id o la clave: $desc"; fallos=$((fallos + 1))
  fi
}

correr PROVISION_CORREO="$CORREO_PRUEBA" bash "$S" qa coordinador; caso "entorno fuera de la lista" 1 $?
correr PROVISION_CORREO="$CORREO_PRUEBA" bash "$S" dev operador; caso "rol inválido" 1 $?
correr bash "$S" dev coordinador; caso "sin PROVISION_CORREO" 1 $?
correr PROVISION_CORREO="$CORREO_PRUEBA" PROVISION_ENLACE=quizas bash "$S" dev coordinador; caso "PROVISION_ENLACE inválido" 1 $?
correr PROVISION_CORREO="$CORREO_PRUEBA" URL_CLAVE= bash "$S" dev coordinador; caso "enlace sin URL_CLAVE" 1 $?

correr PROVISION_CORREO="$CORREO_PRUEBA" bash "$S" dev coordinador
caso "usuario nuevo: invita y asigna el rol" 0 $? "GET /admin/users;POST /invite;PUT /admin/users/$ID_PRUEBA;"
grep -q '"org_tipo":"lucg","roles":\["coordinador"\]' <(tr -d ' \n' < "$tmp/log.cuerpos") \
  || { echo "FALLO el PUT no lleva app_metadata con el rol"; fallos=$((fallos + 1)); }

correr PROVISION_CORREO="$CORREO_PRUEBA" FALSO_EXISTE=1 bash "$S" prod superadministrador
caso "usuario existente: rol y recuperación" 0 $? "GET /admin/users;PUT /admin/users/$ID_PRUEBA;POST /recover;"

correr PROVISION_CORREO="$CORREO_PRUEBA" PROVISION_ENLACE=no bash "$S" local coordinador
caso "nuevo sin enlace: crea sin invitar" 0 $? "GET /admin/users;POST /admin/users;"
grep -q '"password"' "$tmp/log.cuerpos" && { echo "FALLO la creación lleva clave"; fallos=$((fallos + 1)); }

correr PROVISION_CORREO="$CORREO_PRUEBA" PROVISION_ENLACE=no FALSO_EXISTE=1 bash "$S" dev coordinador
caso "existente sin enlace: solo el rol" 0 $? "GET /admin/users;PUT /admin/users/$ID_PRUEBA;"

correr PROVISION_CORREO="$CORREO_PRUEBA" FALSO_SIN_SMTP=1 bash "$S" prod coordinador
caso "correo integrado sin SMTP: código 3" 3 $? "GET /admin/users;POST /invite;"
grep -q "configurar SMTP" "$tmp/out" || { echo "FALLO falta el mensaje de SMTP"; fallos=$((fallos + 1)); }

if [ "$fallos" -ne 0 ]; then
  echo "provisionar-usuario: ${fallos} de ${total} casos con FALLO"
  exit 1
fi
echo "provisionar-usuario: OK (${total} casos)"
