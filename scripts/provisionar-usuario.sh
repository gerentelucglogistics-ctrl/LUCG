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

# shellcheck source=lib/supabase-admin.sh
source "$(dirname "$0")/lib/supabase-admin.sh"
METADATOS=$(metadatos_lucg "$ROL")
DATOS=$(jq -n --arg n "$NOMBRE" 'if $n == "" then {} else {nombre:$n} end')
REDIRECT=""
if [ "$ENLACE" = "si" ]; then
  REDIRECT=$(jq -rn --arg u "$URL_CLAVE" '$u|@uri')
fi

poner_rol() { # id
  local cuerpo codigo
  cuerpo=$(jq -n --argjson m "$METADATOS" '{app_metadata:$m}')
  codigo=$(llamar PUT "${AUTH}/admin/users/$1" "$cuerpo")
  fallar_si_error "$codigo" "asignar el rol"
}

id=$(buscar_id "$CORREO")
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
