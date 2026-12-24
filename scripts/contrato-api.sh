#!/usr/bin/env bash
# Paso «Contrato de API»: Schemathesis contra la API de dev o local, con sesión propia del superadministrador e2e.
# Solo dev o local: nunca prod. La sesión se comprueba antes y después, y el resultado lo decide resumen.py con los
# reportes, no el código de la herramienta. El token va solo por entorno: ni argumentos, ni salida, ni reportes.
#
# Uso: BASE_URL_API=... E2E_SUPABASE_URL=... E2E_SUPABASE_PUBLISHABLE_KEY=... E2E_USER_ADMIN=... E2E_PASS_ADMIN=... \
#        bash scripts/contrato-api.sh dev|local
# Para repetir un fallo: CONTRATO_SEMILLA=<número> CONTRATO_OPERACION='<MÉTODO /ruta>'.
# CONTRATO_LIMITE: segundos de la corrida (dev: 240 por defecto y como máximo; local: 3600 por defecto).
# CONTRATO_FASES: solo con local, «fuzzing» o «coverage,fuzzing».
set -euo pipefail
ENTORNO="${1:-}"
case "$ENTORNO" in
  dev|local) ;;
  *) echo "Entorno no permitido: '${ENTORNO}'. Solo dev o local (el contrato nunca corre contra prod)." >&2; exit 1 ;;
esac

# Antes de la corrida: cualquier fallo deja en el resumen que no se probó nada y por qué.
morir() {
  echo "contrato: $1" >&2
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    printf '## Contrato de API (Schemathesis)\n\n**El contrato no se probó:** %s\n' "$1" >> "$GITHUB_STEP_SUMMARY"
  fi
  exit 1
}

for variable in BASE_URL_API E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY E2E_USER_ADMIN E2E_PASS_ADMIN; do
  [ -n "${!variable:-}" ] || morir "falta la variable ${variable}"
done
RAIZ=$(cd "$(dirname "$0")/.." && pwd)
BASE="${BASE_URL_API%/}"
if [ "$ENTORNO" = local ]; then
  [[ "$BASE" =~ ^https?://(localhost|127\.0\.0\.1)(:[0-9]+)?(/[^@]*)?$ ]] \
    || morir "con «local», BASE_URL_API debe apuntar a localhost o 127.0.0.1"
  LIMITE="${CONTRATO_LIMITE:-3600}"
else
  LIMITE="${CONTRATO_LIMITE:-240}"
fi
[[ "$LIMITE" =~ ^[1-9][0-9]{0,4}$ ]] || morir "CONTRATO_LIMITE debe ser un número de segundos"
[ "$ENTORNO" = local ] || [ "$LIMITE" -le 240 ] || morir "con «dev», CONTRATO_LIMITE no puede pasar de 240"
FASES="${CONTRATO_FASES:-}"
if [ -n "$FASES" ]; then
  [ "$ENTORNO" = local ] || morir "CONTRATO_FASES solo se admite con «local»"
  case "$FASES" in fuzzing|coverage,fuzzing) ;; *) morir "CONTRATO_FASES solo admite fuzzing o coverage,fuzzing" ;; esac
fi
SEMILLA="${CONTRATO_SEMILLA:-$(python3 -I -c 'import secrets; print(10**9 + secrets.randbelow(9 * 10**9))')}"
[[ "$SEMILLA" =~ ^[0-9]+$ ]] || morir "CONTRATO_SEMILLA solo admite dígitos"

tmp=$(mktemp -d "${TMPDIR:-/tmp}/contrato.XXXXXX")
trap 'rm -rf "$tmp"' EXIT

# pedir ARGUMENTOS_DE_CURL...: imprime el código HTTP; el cuerpo queda en $tmp/respuesta.
pedir() {
  : > "$tmp/respuesta"
  curl -s --max-time 10 -o "$tmp/respuesta" -w '%{http_code}' "$@" || true # sin conexión, -w ya imprime 000
}

codigo=$(pedir "$BASE/api/v1/health")
ambiente=$(jq -r '.env // empty' "$tmp/respuesta" 2>/dev/null || true)
[ -n "$ambiente" ] || morir "/health no dice el ambiente (HTTP ${codigo})"
[ "$ambiente" != prod ] || morir "la API responde que es prod"
[ "$ENTORNO" != dev ] || [ "$ambiente" = dev ] || morir "se pidió dev y la API responde otro ambiente"

# Sesión del superadministrador e2e. La clave y el token entran a curl por la entrada estándar, no como argumentos.
export E2E_USER_ADMIN E2E_PASS_ADMIN
codigo=$(jq -n '{email: env.E2E_USER_ADMIN, password: env.E2E_PASS_ADMIN}' \
  | pedir -X POST "${E2E_SUPABASE_URL%/}/auth/v1/token?grant_type=password" \
      -H "apikey: ${E2E_SUPABASE_PUBLISHABLE_KEY}" -H "Content-Type: application/json" -d @-)
[ "$codigo" = 200 ] || morir "no se pudo iniciar sesión con el usuario e2e (HTTP ${codigo})"
TOKEN=$(jq -r '.access_token // empty' "$tmp/respuesta" 2>/dev/null || true)
[ -n "$TOKEN" ] || morir "la sesión del usuario e2e no trajo credencial de acceso"
[ "${GITHUB_ACTIONS:-}" != true ] || echo "::add-mask::${TOKEN}"
jq -e '(.expires_in | numbers) >= 600' "$tmp/respuesta" >/dev/null 2>&1 \
  || morir "la sesión del usuario e2e vence en menos de 600 segundos"

# Deja en SESION «ok» o el motivo por el que la sesión no sirve.
comprobar_sesion() {
  local estado
  estado=$(printf 'Authorization: Bearer %s\n' "$TOKEN" | pedir -H @- "$BASE/api/v1/yo")
  if [ "$estado" != 200 ]; then
    SESION="/yo respondió ${estado}"
  elif ! jq -e '.roles | index("superadministrador")' "$tmp/respuesta" >/dev/null 2>&1; then
    SESION="/yo no dice que sea superadministrador"
  else
    SESION=ok
  fi
}

comprobar_sesion
[ "$SESION" = ok ] || morir "la sesión no sirve: ${SESION}"

comando=(uv run --isolated --project "$RAIZ/apps/api" --frozen --only-group contrato
  schemathesis run "$BASE/openapi.json" --report "json,ndjson" --report-dir "$tmp/reporte" --no-color
  --seed "$SEMILLA")
[ -z "${CONTRATO_OPERACION:-}" ] || comando+=(--include-name "$CONTRATO_OPERACION")
[ -z "$FASES" ] || comando+=(--phases "$FASES")

echo "Semilla de la corrida: ${SEMILLA}"
export BASE_URL_API="$BASE" E2E_TOKEN_CONTRATO="$TOKEN"
herramienta=0
# schemathesis.toml y sus ganchos se buscan en el directorio actual.
(cd "$RAIZ/scripts/contrato-api" && exec python3 -I lanzar.py "$LIMITE" "${comando[@]}") \
  > "$tmp/salida.txt" 2>&1 || herramienta=$?

# Sin reporte, su salida es lo único que dice qué pasó (por ejemplo, uv no pudo instalar el grupo y sale con 1).
if { [ "$herramienta" != 0 ] && [ "$herramienta" != 1 ]; } || ! compgen -G "$tmp/reporte/*.json" >/dev/null; then
  echo "Últimas líneas de la herramienta (código ${herramienta}):"
  tail -n 20 "$tmp/salida.txt" | while IFS= read -r linea; do
    # Primero tapar y después cortar: un token cortado ya no coincide. El prefijo impide leerla como comando de workflow.
    linea="${linea//"$TOKEN"/***}"
    printf '  | %s\n' "${linea:0:300}"
  done
fi

comprobar_sesion
CONTRATO_ENTORNO="$ENTORNO" CONTRATO_FASES="$FASES" \
  python3 -I "$RAIZ/scripts/contrato-api/resumen.py" "$tmp/reporte" "$herramienta" "$SESION" "$SEMILLA"
