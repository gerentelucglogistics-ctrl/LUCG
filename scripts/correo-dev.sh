#!/usr/bin/env bash
# Correo real de dev (plan 02.3-18, D-13, ADR-025): dominio de envío en Resend, sus registros en Vercel DNS y las
# variables de correo del worker de Railway dev.
#
# Uso: ./scripts/correo-dev.sh <dominio|variables|estado|correo <id>>
#   dominio    crea o reutiliza en Resend el dominio notificaciones.lucglogistics.com, agrega en Vercel DNS los registros
#              que falten (SPF, DKIM, MX de retorno; nunca toca el apex ni www), pide la verificación y espera
#              hasta 10 min el estado verified.
#   variables  fija en el worker de dev CORREO_PROVEEDOR, RESEND_API_KEY, CORREO_REMITENTE y CORREO_RESPONDER_A
#              (por stdin, nunca como argumento) con scripts/railway-dev.sh. Railway redespliega el worker.
#   estado     estado del dominio y de sus registros, y NOMBRES de las variables de correo presentes en el worker.
#   correo <id> estado (último evento) y fecha de un correo enviado, por su id de Resend (`proveedor_id` de la
#              notificación). Nunca muestra destinatarios, asunto ni cuerpo (plan 02.3-19).
#
# Llavero (solo dev): resend-lucg-dev (clave de Resend), lucg-dev-correo-respuesta (buzón de respuesta),
# vercel-lucg (token del agente en Vercel). Nunca imprime claves ni direcciones. Se niega (exit 3) si algún argumento
# menciona prod (regla 9): las variables de prod las carga jaras97 (docs/runbooks/despliegue.md).
set -euo pipefail

for a in "$@"; do
  if [[ "$(printf '%s' "$a" | tr '[:upper:]' '[:lower:]')" == *prod* ]]; then
    echo "correo-dev: argumento con «prod» rechazado; este script solo trabaja en dev" >&2
    exit 3
  fi
done

USO="uso: $0 <dominio|variables|estado|correo <id>>"
if [ "$#" -lt 1 ] || { [ "$1" = correo ] && [ "$#" -ne 2 ]; } || { [ "$1" != correo ] && [ "$#" -ne 1 ]; }; then
  echo "$USO" >&2
  exit 1
fi

ZONA="lucglogistics.com"
DOMINIO="notificaciones.${ZONA}"
REMITENTE="LUCG Actas <actas@${DOMINIO}>"
API_RESEND="https://api.resend.com"
SERVICIO="worker"
VARIABLES_CORREO=(CORREO_PROVEEDOR RESEND_API_KEY CORREO_REMITENTE CORREO_RESPONDER_A)
TOPE_VERIFICACION=$((10 * 60))
INTERVALO=20
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
RAILWAY_DEV="${RAIZ}/scripts/railway-dev.sh"

# Comprueba que la entrada exista sin leer su valor (sin -w no se imprime el secreto; la salida se descarta).
requerir_llavero() {
  local s
  for s in "$@"; do
    security find-generic-password -s "$s" >/dev/null 2>&1 || {
      echo "correo-dev: no se encontró ${s} en el llavero" >&2
      exit 1
    }
  done
}

clave_resend() {
  security find-generic-password -s resend-lucg-dev -w 2>/dev/null
}

# resend <MÉTODO> <ruta> [cuerpo json]: la cabecera con la clave entra por stdin (no aparece en `ps`).
resend() {
  local metodo="$1" ruta="$2" cuerpo="${3:-}"
  local args=(-sS --fail-with-body --max-time 30 -X "$metodo" -H @- -H "Content-Type: application/json")
  [ -n "$cuerpo" ] && args+=(--data "$cuerpo")
  printf 'Authorization: Bearer %s\n' "$(clave_resend)" | curl "${args[@]}" "${API_RESEND}${ruta}"
}

# vercel_lucg <args>: la CLI con el token del agente (llavero vercel-lucg) por entorno y el equipo de LUCG.
vercel_lucg() {
  local equipo token
  equipo="${VERCEL_TEAM_ID:-$(gh variable get VERCEL_TEAM_ID </dev/null 2>/dev/null || true)}"
  [ -n "$equipo" ] || { echo "correo-dev: falta VERCEL_TEAM_ID (gh variable get VERCEL_TEAM_ID)" >&2; exit 1; }
  token="$(security find-generic-password -s vercel-lucg -w 2>/dev/null)"
  # </dev/null: dentro del bucle de registros la CLI no debe consumir la lista que llega por stdin.
  VERCEL_TOKEN="$token" vercel "$@" --scope "$equipo" </dev/null
}

id_dominio() {
  resend GET /domains | jq -r --arg n "$DOMINIO" '.data[] | select(.name == $n) | .id' | head -n1
}

# Nombre del registro relativo a la zona de Vercel (lucglogistics.com), venga relativo al subdominio o completo.
nombre_en_zona() {
  local n="${1%.}"
  n="${n%".${ZONA}"}"
  if [[ "$n" == "notificaciones" || "$n" == *.notificaciones ]]; then
    printf '%s' "$n"
  else
    printf '%s.notificaciones' "$n"
  fi
}

cmd_dominio() {
  local id
  id="$(id_dominio)"
  if [ -z "$id" ]; then
    id="$(resend POST /domains "{\"name\":\"${DOMINIO}\"}" | jq -r '.id')"
    echo "dominio ${DOMINIO}: creado en Resend"
  else
    echo "dominio ${DOMINIO}: ya existía en Resend"
  fi

  echo "DNS de ${ZONA} antes (registros de notificaciones):"
  local antes
  antes="$(vercel_lucg dns ls "$ZONA" 2>/dev/null)"
  printf '%s\n' "$antes" | awk '$2 ~ /notificaciones/ {print "  " $2, $3}'

  # Registros que pide Resend (sin el de seguimiento de enlaces): tipo, nombre, valor, prioridad.
  resend GET "/domains/${id}" |
    jq -r '.records[] | select(.record != "Tracking") | [.type, .name, .value, (.priority // "" | tostring)] | @tsv' |
    while IFS=$'\t' read -r tipo nombre valor prioridad; do
      local en_zona
      en_zona="$(nombre_en_zona "$nombre")"
      valor="${valor#\"}"
      valor="${valor%\"}"
      if printf '%s\n' "$antes" | awk -v n="$en_zona" -v t="$tipo" '$2 == n && $3 == t {e=1} END {exit !e}'; then
        echo "  ${tipo} ${en_zona}: ya estaba"
        continue
      fi
      if [ "$tipo" = "MX" ]; then
        vercel_lucg dns add "$ZONA" "$en_zona" MX "$valor" "${prioridad:-10}" >/dev/null
      else
        vercel_lucg dns add "$ZONA" "$en_zona" "$tipo" "$valor" >/dev/null
      fi
      echo "  ${tipo} ${en_zona}: agregado"
    done

  echo "DNS de ${ZONA} después (registros de notificaciones):"
  vercel_lucg dns ls "$ZONA" 2>/dev/null | awk '$2 ~ /notificaciones/ {print "  " $2, $3}'

  resend POST "/domains/${id}/verify" >/dev/null
  local inicio estado
  inicio=$(date +%s)
  while :; do
    estado="$(resend GET "/domains/${id}" | jq -r '.status')"
    echo "estado: ${estado}"
    [ "$estado" = "verified" ] && return 0
    if [ $(($(date +%s) - inicio)) -ge "$TOPE_VERIFICACION" ]; then
      echo "correo-dev: el dominio no quedó verified en ${TOPE_VERIFICACION} s (estado ${estado})" >&2
      return 2
    fi
    [ "$estado" = "failed" ] && resend POST "/domains/${id}/verify" >/dev/null
    sleep "$INTERVALO"
  done
}

asegurar_entorno_dev() {
  local entorno
  entorno="$("$RAILWAY_DEV" variable list --service "$SERVICIO" --json | jq -r '.RAILWAY_ENVIRONMENT_NAME // empty')"
  if [ "$entorno" != "dev" ]; then
    echo "correo-dev: el token de Railway no apunta al entorno dev (entorno: ${entorno:-desconocido})" >&2
    exit 3
  fi
}

# fijar <CLAVE> [--skip-deploys]: valor por stdin; la salida de Railway se descarta porque puede traer el valor.
fijar() {
  "$RAILWAY_DEV" variable set "$1" --stdin --service "$SERVICIO" "${@:2}" >/dev/null
  echo "fijada en ${SERVICIO} (dev): $1"
}

cmd_variables() {
  asegurar_entorno_dev
  printf '%s' "resend" | fijar CORREO_PROVEEDOR --skip-deploys
  printf '%s' "$REMITENTE" | fijar CORREO_REMITENTE --skip-deploys
  clave_resend | tr -d '\n' | fijar RESEND_API_KEY --skip-deploys
  security find-generic-password -s lucg-dev-correo-respuesta -w 2>/dev/null | tr -d '\n' | fijar CORREO_RESPONDER_A
  echo "Railway redespliega el worker de dev con las variables nuevas"
}

cmd_estado() {
  local id
  id="$(id_dominio)"
  if [ -z "$id" ]; then
    echo "dominio ${DOMINIO}: no existe en Resend"
  else
    resend GET "/domains/${id}" |
      jq -r '"dominio \(.name): \(.status)", (.records[] | "  \(.record) \(.type) \(.name): \(.status)")'
  fi
  local presentes
  presentes="$("$RAILWAY_DEV" variable list --service "$SERVICIO" --json | jq -r 'keys[]')"
  for v in "${VARIABLES_CORREO[@]}"; do
    if printf '%s\n' "$presentes" | grep -qx "$v"; then
      echo "${SERVICIO} (dev) ${v}: presente"
    else
      echo "${SERVICIO} (dev) ${v}: falta"
    fi
  done
}

# correo <id>: solo id, último evento y fecha; jq descarta destinatarios, asunto y cuerpo antes de imprimir.
cmd_correo() {
  local id="$1"
  if [[ ! "$id" =~ ^[A-Za-z0-9-]{1,64}$ ]]; then
    echo "correo-dev: id de correo inválido" >&2
    exit 1
  fi
  resend GET "/emails/${id}" | jq -r '"correo \(.id): \(.last_event // "desconocido") (creado \(.created_at))"'
}

requerir_llavero resend-lucg-dev
case "$1" in
  dominio) requerir_llavero vercel-lucg; cmd_dominio ;;
  variables) requerir_llavero lucg-dev-correo-respuesta; cmd_variables ;;
  estado) cmd_estado ;;
  correo) cmd_correo "$2" ;;
  *) echo "$USO" >&2; exit 1 ;;
esac
