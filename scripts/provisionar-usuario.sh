#!/usr/bin/env bash
# Provisión idempotente de un usuario interno de LUCG (D-15, D-16, ADR-019). Vía única para dev, prod y local.
# Uso: SUPABASE_URL=... SUPABASE_SECRET_KEY=... PROVISION_CORREO=... [URL_CLAVE=https://.../clave] \
#        [PROVISION_NOMBRE=...] [PROVISION_ENLACE=si|no] ./scripts/provisionar-usuario.sh dev|prod|local superadministrador|coordinador
# - El correo se lee de la variable PROVISION_CORREO (por nombre), nunca como argumento, para que no quede en la línea de
#   comandos ni en el historial.
# - Usuario nuevo: invitación de Supabase (POST /auth/v1/invite, redirect_to URL_CLAVE) y luego app_metadata con el rol.
#   Usuario existente: actualiza app_metadata y manda recuperación (POST /auth/v1/recover). El usuario fija su clave en /clave.
# - PROVISION_ENLACE=no: no manda correo (crea el usuario sin clave o solo actualiza su rol).
# - El trigger t_sincronizar_usuario (migración 0010) crea o actualiza la fila de app.usuarios.
# - Nunca imprime el correo, el id ni enlaces; nunca usa ni pide una clave (P-01.5-12).
# Códigos de salida: 0 listo; 1 uso o error HTTP; 3 el correo de Supabase no puede enviar a esa dirección (configurar SMTP).
set -euo pipefail
ENTORNO="${1:-}"
ROL="${2:-}"
case "$ENTORNO" in
  dev|prod|local) ;;
  *) echo "Entorno no permitido: '${ENTORNO}'. Solo dev, prod o local." >&2; exit 1 ;;
esac
case "$ROL" in
  superadministrador|coordinador) ;;
  *) echo "Rol no permitido: '${ROL}'. Solo superadministrador o coordinador." >&2; exit 1 ;;
esac
CORREO="${PROVISION_CORREO:-}"
NOMBRE="${PROVISION_NOMBRE:-}"
ENLACE="${PROVISION_ENLACE:-si}"
[ -n "$CORREO" ] || { printf '%s\n' "PROVISION_CORREO requerido" >&2; exit 1; } # el nombre de la variable, nunca su valor
case "$ENLACE" in
  si|no) ;;
  *) echo "PROVISION_ENLACE debe ser si o no" >&2; exit 1 ;;
esac
[ -n "${SUPABASE_URL:-}" ] || { echo "SUPABASE_URL requerido" >&2; exit 1; }
[ -n "${SUPABASE_SECRET_KEY:-}" ] || { echo "SUPABASE_SECRET_KEY requerido" >&2; exit 1; }
if [ "$ENLACE" = "si" ]; then
  [ -n "${URL_CLAVE:-}" ] || { echo "URL_CLAVE requerido para mandar el enlace" >&2; exit 1; }
fi

AUTH="${SUPABASE_URL%/}/auth/v1"
METADATOS=$(jq -n --arg r "$ROL" '{org_tipo:"lucg",roles:[$r]}')
DATOS=$(jq -n --arg n "$NOMBRE" 'if $n == "" then {} else {nombre:$n} end')
REDIRECT=""
if [ "$ENLACE" = "si" ]; then
  REDIRECT=$(jq -rn --arg u "$URL_CLAVE" '$u|@uri')
fi
salida=$(mktemp)
trap 'rm -f "$salida"' EXIT

llamar() { # metodo url [cuerpo] → imprime el código HTTP; la respuesta queda en $salida
  local args=(-s -o "$salida" -w '%{http_code}' -X "$1" "$2"
    -H "apikey: ${SUPABASE_SECRET_KEY}" -H "Authorization: Bearer ${SUPABASE_SECRET_KEY}"
    -H "Content-Type: application/json")
  [ $# -ge 3 ] && args+=(-d "$3")
  curl "${args[@]}" || true # sin conexión, -w ya imprime 000
}

fallar_si_error() { # codigo accion
  case "$1" in
    200|201|204) return 0 ;;
  esac
  if grep -q 'email_address_not_authorized' "$salida" 2>/dev/null; then
    echo "el correo de Supabase no puede enviar a esta dirección: configurar SMTP (ver runbook)" >&2
    exit 3
  fi
  echo "Error HTTP $1 al $2 (${ROL})" >&2
  exit 1
}

# Buscar el usuario por correo, página por página (la Admin API no filtra por correo exacto).
buscar_id() {
  local pagina=1 codigo n id
  while [ "$pagina" -le 100 ]; do
    codigo=$(llamar GET "${AUTH}/admin/users?page=${pagina}&per_page=200")
    fallar_si_error "$codigo" "listar usuarios"
    id=$(jq -r --arg e "$CORREO" '[.users[]? | select((.email // "" | ascii_downcase) == ($e | ascii_downcase))][0].id // empty' "$salida")
    if [ -n "$id" ]; then printf '%s' "$id"; return 0; fi
    n=$(jq -r '.users | length' "$salida" 2>/dev/null || echo 0)
    [ "$n" -ge 200 ] || return 0
    pagina=$((pagina + 1))
  done
}

poner_rol() { # id
  local cuerpo codigo
  cuerpo=$(jq -n --argjson m "$METADATOS" '{app_metadata:$m}')
  codigo=$(llamar PUT "${AUTH}/admin/users/$1" "$cuerpo")
  fallar_si_error "$codigo" "asignar el rol"
}

id=$(buscar_id)
if [ -z "$id" ]; then
  if [ "$ENLACE" = "si" ]; then
    cuerpo=$(jq -n --arg e "$CORREO" --argjson d "$DATOS" '{email:$e,data:$d}')
    codigo=$(llamar POST "${AUTH}/invite?redirect_to=${REDIRECT}" "$cuerpo")
    fallar_si_error "$codigo" "invitar"
    id=$(jq -r '.id // empty' "$salida")
    [ -n "$id" ] || { echo "La invitación no devolvió el usuario (${ROL})" >&2; exit 1; }
    poner_rol "$id"
    echo "usuario interno (${ROL}) invitado: el enlace para fijar la clave va por correo"
  else
    cuerpo=$(jq -n --arg e "$CORREO" --argjson d "$DATOS" --argjson m "$METADATOS" \
      '{email:$e,email_confirm:false,user_metadata:$d,app_metadata:$m}')
    codigo=$(llamar POST "${AUTH}/admin/users" "$cuerpo")
    fallar_si_error "$codigo" "crear el usuario"
    echo "usuario interno (${ROL}) creado sin enlace"
  fi
  exit 0
fi

poner_rol "$id"
if [ "$ENLACE" = "si" ]; then
  cuerpo=$(jq -n --arg e "$CORREO" '{email:$e}')
  codigo=$(llamar POST "${AUTH}/recover?redirect_to=${REDIRECT}" "$cuerpo")
  fallar_si_error "$codigo" "mandar la recuperación"
  echo "usuario interno (${ROL}) actualizado: el enlace para fijar la clave va por correo"
else
  echo "usuario interno (${ROL}) actualizado sin enlace"
fi
