#!/usr/bin/env bash
# Barrera de destino de los scripts de la fase 4.4 que escriben datos (compuerta-4-4.sh, sembrar-practica.sh): dev o
# esta máquina, nunca otro sitio. Se carga con `source`; quien la carga define `fallo "mensaje"`, y YO si quiere su
# nombre delante. Nunca imprime URL, hosts ni la referencia del proyecto.
# Códigos: 3 destino no permitido.

# Se resuelve al cargar: quien la usa puede cambiar de directorio después.
DESTINO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"

prohibido() { echo "${YO:+${YO}: }destino no permitido: $1" >&2; exit 3; }
minusculas() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; }

# Host de una URL (sin esquema, ruta ni puerto), en minúsculas; vacío si trae usuario.
host_de() {
  local resto="${1#*://}"
  resto="${resto%%[/?#]*}"
  [[ "$resto" != *@* ]] || return 0
  minusculas "${resto%%:*}"
}

# exigir_destino_local SUPABASE_URL URL...: todas de esta máquina.
exigir_destino_local() {
  local u
  for u in "$@"; do
    case "$(host_de "$u")" in localhost|127.0.0.1) ;; *) prohibido "en local las URL son de esta máquina" ;; esac
  done
  # El puerto distingue el Supabase de LUCG (supabase/config.toml) del de otro proyecto en la misma máquina.
  [[ "$1" =~ ^http://(localhost|127\.0\.0\.1):55321/?$ ]] || prohibido "el Supabase local de LUCG usa el puerto 55321"
}

# exigir_hosts_dev MENSAJE URL...: https y un host <algo>-dev.lucglogistics.com. Se mira el host completo, no un «-dev.»
# en cualquier parte.
exigir_hosts_dev() {
  local mensaje="$1" u
  shift
  for u in "$@"; do
    [[ "$u" == https://* && "$(host_de "$u")" =~ ^[a-z0-9-]+-dev\.lucglogistics\.com$ ]] || prohibido "$mensaje"
  done
}

# exigir_supabase_dev URL NOMBRE: la URL es la del proyecto de Supabase del entorno dev (variable de GitHub).
exigir_supabase_dev() {
  local ref
  ref="$(minusculas "$(cd "$DESTINO_DIR" && gh variable get SUPABASE_PROJECT_REF --env dev 2>/dev/null || true)")"
  [[ "$ref" =~ ^[a-z0-9]+$ ]] || fallo "falta SUPABASE_PROJECT_REF del entorno dev"
  [[ "$1" == https://* && "$(host_de "$1")" == "${ref}.supabase.co" ]] ||
    prohibido "$2 no es el proyecto de Supabase de dev"
}
