#!/usr/bin/env bash
# Crea (o actualiza) un usuario de prueba de e2e con un rol. Solo dev o local: nunca prod.
# Uso: SUPABASE_URL=... SUPABASE_SECRET_KEY=... ./scripts/sembrar-usuario-e2e.sh dev|local [rol] [VAR_USUARIO] [VAR_CLAVE] [VAR_CUENTA_ID]
# Por defecto: rol superadministrador con E2E_USER_ADMIN / E2E_PASS_ADMIN. VAR_USUARIO, VAR_CLAVE y VAR_CUENTA_ID son
# nombres de variables de entorno (no valores), para que la clave nunca pase por la línea de comandos.
# Modo cuenta (D-18, D-20): con VAR_CUENTA_ID el usuario es externo de esa cuenta (rol administrador, operador o
# consulta); sin ella los roles externos se rechazan, y con ella los internos también (T-2.1-75).
# ADR-020: el trigger t_sincronizar_usuario solo crea la fila de app.usuarios si falta; un usuario existente no cambia
# de roles ni de cuenta por este script (el PUT actualiza clave y app_metadata de Auth, no app.usuarios).
set -euo pipefail
ENTORNO="${1:-}"
ROL="${2:-superadministrador}"
VAR_USUARIO="${3:-E2E_USER_ADMIN}"
VAR_CLAVE="${4:-E2E_PASS_ADMIN}"
VAR_CUENTA="${5:-}"
case "$ENTORNO" in
  dev|local) ;;
  *) echo "Entorno no permitido: '${ENTORNO}'. Solo dev o local (los usuarios de e2e nunca se crean en prod)." >&2; exit 1 ;;
esac
if [ -n "$VAR_CUENTA" ]; then
  case "$ROL" in
    administrador|operador|consulta) ;;
    *) echo "Rol no permitido en modo cuenta: '${ROL}' (administrador, operador o consulta)." >&2; exit 1 ;;
  esac
else
  case "$ROL" in
    administrador|operador|consulta) echo "El rol externo '${ROL}' exige el nombre de la variable con el id de cuenta." >&2; exit 1 ;;
  esac
fi
: "${SUPABASE_URL:?SUPABASE_URL requerido}"
: "${SUPABASE_SECRET_KEY:?SUPABASE_SECRET_KEY requerido}"
USUARIO="${!VAR_USUARIO:-}"
CLAVE="${!VAR_CLAVE:-}"
[ -n "$USUARIO" ] || { echo "${VAR_USUARIO} requerido" >&2; exit 1; }
[ -n "$CLAVE" ] || { echo "${VAR_CLAVE} requerido" >&2; exit 1; }
CUENTA_ID=""
if [ -n "$VAR_CUENTA" ]; then
  CUENTA_ID="${!VAR_CUENTA:-}"
  [ -n "$CUENTA_ID" ] || { echo "${VAR_CUENTA} requerido" >&2; exit 1; }
fi

# shellcheck source=lib/supabase-admin.sh
source "$(dirname "$0")/lib/supabase-admin.sh"
BASE="${AUTH}/admin/users"
if [ -n "$CUENTA_ID" ]; then METADATOS=$(metadatos_cuenta "$ROL" "$CUENTA_ID"); else METADATOS=$(metadatos_lucg "$ROL"); fi
# user_metadata.nombre: el trigger t_sincronizar_usuario (0010, ADR-019) crea la fila de app.usuarios con ese nombre (D-18).
DATOS=$(jq -n --arg r "$ROL" '{nombre:("E2E " + $r)}')
cuerpo=$(jq -n --arg e "$USUARIO" --arg p "$CLAVE" --argjson m "$METADATOS" --argjson d "$DATOS" \
  '{email:$e,password:$p,email_confirm:true,app_metadata:$m,user_metadata:$d}')

codigo=$(llamar POST "$BASE" "$cuerpo")
case "$codigo" in
  200|201) echo "usuario de e2e (${ROL}) listo"; exit 0 ;;
  422) ;; # ya existe: se actualiza
  *) echo "Error HTTP ${codigo} al crear el usuario de e2e (${ROL})" >&2; exit 1 ;;
esac

id=$(buscar_id "$USUARIO")
[ -n "$id" ] || { echo "El usuario existe pero no se encontró su id" >&2; exit 1; }
cuerpo_put=$(jq -n --arg p "$CLAVE" --argjson m "$METADATOS" --argjson d "$DATOS" \
  '{password:$p,email_confirm:true,app_metadata:$m,user_metadata:$d}')
codigo=$(llamar PUT "${BASE}/${id}" "$cuerpo_put")
[ "$codigo" = "200" ] || { echo "Error HTTP ${codigo} al actualizar el usuario de e2e (${ROL})" >&2; exit 1; }
echo "usuario de e2e (${ROL}) listo"
