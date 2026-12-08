#!/usr/bin/env bash
# Funciones comunes de los scripts que usan la Admin API de Supabase Auth con la llave de servicio
# (provisionar-usuario.sh, sembrar-usuario-e2e.sh). Se carga con `source`, después de validar SUPABASE_URL y
# SUPABASE_SECRET_KEY. Nunca imprime correos, ids ni claves.
#
# Deja definidos: AUTH (base de /auth/v1), `salida` (archivo temporal con la última respuesta, borrado al salir),
# y las funciones llamar, fallar_si_error, buscar_id y metadatos_lucg. `fallar_si_error` nombra el rol en el mensaje
# si el script que la carga definió ROL.
AUTH="${SUPABASE_URL%/}/auth/v1"
salida=$(mktemp)
trap 'rm -f "$salida"' EXIT

# llamar METODO URL [CUERPO]: imprime el código HTTP; la respuesta queda en $salida.
llamar() {
  local args=(-s -o "$salida" -w '%{http_code}' -X "$1" "$2"
    -H "apikey: ${SUPABASE_SECRET_KEY}" -H "Authorization: Bearer ${SUPABASE_SECRET_KEY}"
    -H "Content-Type: application/json")
  [ $# -ge 3 ] && args+=(-d "$3")
  curl "${args[@]}" || true # sin conexión, -w ya imprime 000
}

# fallar_si_error CODIGO ACCION: sale con 3 si el correo de Supabase no puede enviar a esa dirección y con 1 en cualquier
# otro error HTTP.
fallar_si_error() {
  case "$1" in
    200|201|204) return 0 ;;
  esac
  if grep -q 'email_address_not_authorized' "$salida" 2>/dev/null; then
    echo "el correo de Supabase no puede enviar a esta dirección: configurar SMTP (ver runbook)" >&2
    exit 3
  fi
  echo "Error HTTP $1 al $2${ROL:+ (${ROL})}" >&2
  exit 1
}

# buscar_id CORREO: imprime el id del usuario (vacío si no existe). La Admin API no filtra por correo exacto: se
# recorre página por página.
buscar_id() {
  local pagina=1 codigo n id
  while [ "$pagina" -le 100 ]; do
    codigo=$(llamar GET "${AUTH}/admin/users?page=${pagina}&per_page=200")
    fallar_si_error "$codigo" "listar usuarios"
    id=$(jq -r --arg e "$1" '[.users[]? | select((.email // "" | ascii_downcase) == ($e | ascii_downcase))][0].id // empty' "$salida")
    if [ -n "$id" ]; then printf '%s' "$id"; return 0; fi
    n=$(jq -r '.users | length' "$salida" 2>/dev/null || echo 0)
    [ "$n" -ge 200 ] || return 0
    pagina=$((pagina + 1))
  done
}

# metadatos_lucg ROL: app_metadata de un usuario interno (lo lee la API para el contexto de la transacción).
metadatos_lucg() {
  jq -n --arg r "$1" '{org_tipo:"lucg",roles:[$r]}'
}

# metadatos_cuenta ROL CUENTA_ID: app_metadata de un usuario externo de una cuenta (ADR-020: solo sirve para el arranque
# e2e; el trigger t_sincronizar_usuario crea la fila de app.usuarios con este ámbito si falta).
metadatos_cuenta() {
  jq -n --arg r "$1" --arg c "$2" '{org_tipo:"cuenta",org_id:$c,roles:[$r]}'
}
