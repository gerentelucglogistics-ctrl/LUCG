#!/usr/bin/env bash
# Crea (o actualiza) un usuario de prueba de e2e con un rol. Solo dev o local: nunca prod.
# Uso: SUPABASE_URL=... SUPABASE_SECRET_KEY=... ./scripts/sembrar-usuario-e2e.sh dev|local [rol] [VAR_USUARIO] [VAR_CLAVE]
# Por defecto: rol superadministrador con E2E_USER_ADMIN / E2E_PASS_ADMIN. VAR_USUARIO y VAR_CLAVE son nombres de
# variables de entorno (no valores), para que la clave nunca pase por la línea de comandos.
set -euo pipefail
ENTORNO="${1:-}"
ROL="${2:-superadministrador}"
VAR_USUARIO="${3:-E2E_USER_ADMIN}"
VAR_CLAVE="${4:-E2E_PASS_ADMIN}"
case "$ENTORNO" in
  dev|local) ;;
  *) echo "Entorno no permitido: '${ENTORNO}'. Solo dev o local (los usuarios de e2e nunca se crean en prod)." >&2; exit 1 ;;
esac
: "${SUPABASE_URL:?SUPABASE_URL requerido}"
: "${SUPABASE_SECRET_KEY:?SUPABASE_SECRET_KEY requerido}"
USUARIO="${!VAR_USUARIO:-}"
CLAVE="${!VAR_CLAVE:-}"
[ -n "$USUARIO" ] || { echo "${VAR_USUARIO} requerido" >&2; exit 1; }
[ -n "$CLAVE" ] || { echo "${VAR_CLAVE} requerido" >&2; exit 1; }

BASE="${SUPABASE_URL%/}/auth/v1/admin/users"
METADATOS=$(jq -n --arg r "$ROL" '{org_tipo:"lucg",roles:[$r]}')
# user_metadata.nombre: el trigger t_sincronizar_usuario (0010, ADR-019) crea la fila de app.usuarios con ese nombre (D-18).
DATOS=$(jq -n --arg r "$ROL" '{nombre:("E2E " + $r)}')
cuerpo=$(jq -n --arg e "$USUARIO" --arg p "$CLAVE" --argjson m "$METADATOS" --argjson d "$DATOS" \
  '{email:$e,password:$p,email_confirm:true,app_metadata:$m,user_metadata:$d}')
salida=$(mktemp)
trap 'rm -f "$salida"' EXIT

llamar() { # metodo url cuerpo
  curl -s -o "$salida" -w '%{http_code}' -X "$1" "$2" \
    -H "apikey: ${SUPABASE_SECRET_KEY}" -H "Authorization: Bearer ${SUPABASE_SECRET_KEY}" \
    -H "Content-Type: application/json" -d "$3"
}

codigo=$(llamar POST "$BASE" "$cuerpo")
case "$codigo" in
  200|201) echo "usuario de e2e (${ROL}) listo"; exit 0 ;;
  422) ;; # ya existe: se actualiza
  *) echo "Error HTTP ${codigo} al crear el usuario de e2e (${ROL})" >&2; exit 1 ;;
esac

lista=$(curl -sf -H "apikey: ${SUPABASE_SECRET_KEY}" -H "Authorization: Bearer ${SUPABASE_SECRET_KEY}" \
  "${BASE}?page=1&per_page=200") || { echo "Error al listar usuarios" >&2; exit 1; }
id=$(echo "$lista" | jq -r --arg e "$USUARIO" '[.users[]? | select(.email == $e)][0].id // empty')
[ -n "$id" ] || { echo "El usuario existe pero no se encontró su id" >&2; exit 1; }
cuerpo_put=$(jq -n --arg p "$CLAVE" --argjson m "$METADATOS" --argjson d "$DATOS" \
  '{password:$p,email_confirm:true,app_metadata:$m,user_metadata:$d}')
codigo=$(llamar PUT "${BASE}/${id}" "$cuerpo_put")
[ "$codigo" = "200" ] || { echo "Error HTTP ${codigo} al actualizar el usuario de e2e (${ROL})" >&2; exit 1; }
echo "usuario de e2e (${ROL}) listo"
