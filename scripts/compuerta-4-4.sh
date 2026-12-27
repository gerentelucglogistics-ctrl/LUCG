#!/usr/bin/env bash
# Ensayo completo del arranque y del cruce diario (fase 4.4, D-20) en dev o local. Nunca prod.
#   bash scripts/compuerta-4-4.sh dev|local <preparar|arranque|dias|cierre|todo|jornada|contraste> <salida>
# <salida> es la carpeta privada de la corrida, fuera del repo (chmod 700): corrida.json, jornada.json y
# resultados.txt. Cada corrida usa una cuenta nueva «IMILE Ensayo <corrida>».
#   preparar   cuenta con contrato, repartidores, vehículo y tarifas (orden de la lista de verificación de D-21).
#   arranque   llegadas y entregas del mes anterior y del actual, conteo total con un bulto sin leer y su NO_UBICADO.
#   dias       catorce días pasados: limpios, uno sin movimiento, uno en espera y uno con diferencias; inicio,
#              causa en lote y los diez días completos.
#   cierre     un error de la plataforma reinicia los días, quién puede marcarlo corregido y ningún correo.
#   todo       los cuatro anteriores, en ese orden; se detiene en el primero que falle.
#   jornada    registros propios de HOY (D-06): bodega clasifica y un repartidor entrega en la app. Deja jornada.json.
#   contraste  otro día, sobre la carpeta de la jornada: compara esos registros con los archivos de IMILE.
#
# Entorno (nada se imprime):
#   local  el de quien llama: E2E_SUPABASE_URL (puerto 55321), E2E_SUPABASE_PUBLISHABLE_KEY, E2E_USER_ADMIN y
#          E2E_PASS_ADMIN (superadministrador), E2E_USER_COORDINADOR y E2E_PASS_COORDINADOR. Web, API y driver en esta
#          máquina (BASE_URL_WEB, BASE_URL_API y BASE_URL_DRIVER; por defecto los puertos 5173, 8000 y 5174). Para la
#          jornada, además, SIMULACRO_USER_A y SIMULACRO_PASS_A (repartidor de prueba) y, opcionales, los de B.
#   dev    URLs y clave publicable desde las variables de GitHub (gh variable); E2E_USER_ADMIN y E2E_PASS_ADMIN del
#          entorno o de .env.dev; del llavero, el coordinador (lucg-dev-simulacro-coordinador) y el bypass de Vercel
#          (vercel-bypass-web y vercel-bypass-driver; opcionales). Para la jornada, además, los repartidores A y B del
#          simulacro (lucg-dev-simulacro-repartidor-a y -b).
# Códigos: 0 ok, 1 fallo, 2 uso, carpeta no válida o contraste sin jornada, 3 prod o destino no permitido,
# 4 el contraste se pidió el mismo día de la jornada.
set -euo pipefail

YO=compuerta-4-4
fallo() { echo "$YO: $1" >&2; exit "${2:-1}"; }
prohibido() { fallo "destino no permitido: $1" 3; }
uso() {
  echo "uso: bash scripts/compuerta-4-4.sh dev|local <preparar|arranque|dias|cierre|todo|jornada|contraste> <carpeta-de-salida>" >&2
  exit 2
}
minusculas() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; }

# Antes que nada: ni una llamada si algo dice «prod» (T-4.4-51).
for a in "$@"; do
  [[ "$(minusculas "$a")" != *prod* ]] || prohibido "un argumento dice «prod»; el ensayo solo corre en dev o local"
done
[ $# -eq 3 ] || uso
ENTORNO="$1"
PASO="$2"
case "$ENTORNO" in dev|local) ;; *) uso ;; esac
case "$PASO" in preparar|arranque|dias|cierre|todo|jornada|contraste) ;; *) uso ;; esac

cd "$(dirname "${BASH_SOURCE[0]}")/.."
RAIZ="$(pwd -P)"
NUEVA=0
[ -d "$3" ] || NUEVA=1
mkdir -p "$3"
SALIDA="$(cd "$3" && pwd -P)"
case "$SALIDA/" in
  "$RAIZ"/*)
    [ "$NUEVA" -eq 0 ] || rmdir "$SALIDA"
    fallo "la salida debe estar fuera del repo" 2
    ;;
esac
chmod 700 "$SALIDA"
umask 077

# La jornada y su contraste se comprueban antes de tocar el llavero, las variables o la red.
if [ "$PASO" = contraste ]; then
  if [ ! -f "$SALIDA/jornada.json" ]; then
    [ "$NUEVA" -eq 0 ] || rmdir "$SALIDA"
    fallo "no hay una jornada en la carpeta: corre antes «jornada»" 2
  fi
  DIA="$(sed -n 's/.*"dia": *"\([0-9-]\{10\}\)".*/\1/p' "$SALIDA/jornada.json")"
  [ -n "$DIA" ] || fallo "jornada.json no dice su día" 2
  [[ "$(TZ=America/Bogota date +%F)" > "$DIA" ]] ||
    fallo "todavía es el día de la jornada: el contraste va después de la medianoche de Bogotá" 4
fi
if [ "$PASO" = jornada ]; then
  [ "$((10#$(TZ=America/Bogota date +%H%M)))" -lt 2330 ] ||
    fallo "falta menos de media hora para la medianoche de Bogotá: la jornada no empieza"
fi

# --- entorno de Playwright ---------------------------------------------------------------------------------------
llavero() { security find-generic-password -s "$1" -w 2>/dev/null; }
cuenta_llavero() { security find-generic-password -s "$1" 2>/dev/null | sed -n 's/^ *"acct"<blob>="\(.*\)"$/\1/p'; }
variable() { gh variable get "$1" 2>/dev/null; }
variable_dev() { gh variable get "$1" --env dev 2>/dev/null; }

# Host de una URL (sin esquema, ruta ni puerto), en minúsculas; vacío si trae usuario.
host_de() {
  local resto="${1#*://}"
  resto="${resto%%[/?#]*}"
  [[ "$resto" != *@* ]] || return 0
  minusculas "${resto%%:*}"
}

# desde_llavero ENTRADA VAR_USUARIO VAR_CLAVE
desde_llavero() {
  printf -v "$2" '%s' "$(cuenta_llavero "$1" || true)"
  printf -v "$3" '%s' "$(llavero "$1" || true)"
  [ -n "${!2}" ] && [ -n "${!3}" ] || fallo "falta $1 en el llavero"
}

# De .env.dev solo se toma el valor pedido: lo demás que traiga no pisa el entorno.
de_env_dev() { [ -f .env.dev ] && (set -a; . ./.env.dev >/dev/null 2>&1; printf '%s' "${!1:-}"); }

exigir_variables() {
  local v
  for v in "$@"; do [ -n "${!v:-}" ] || fallo "falta ${v}"; done
}

entorno_local() {
  local u
  BASE_URL_WEB="${BASE_URL_WEB:-http://localhost:5173}"
  BASE_URL_API="${BASE_URL_API:-http://localhost:8000}"
  BASE_URL_DRIVER="${BASE_URL_DRIVER:-http://localhost:5174}"
  exigir_variables E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY
  for u in "$BASE_URL_WEB" "$BASE_URL_API" "$BASE_URL_DRIVER" "$E2E_SUPABASE_URL"; do
    case "$(host_de "$u")" in localhost|127.0.0.1) ;; *) prohibido "en local las URL son de esta máquina" ;; esac
  done
  # El puerto distingue el Supabase de LUCG (supabase/config.toml) del de otro proyecto en la misma máquina.
  [[ "$E2E_SUPABASE_URL" =~ ^http://(localhost|127\.0\.0\.1):55321/?$ ]] || prohibido "el Supabase local de LUCG usa el puerto 55321"
}

entorno_dev() {
  local u ref
  E2E_USER_ADMIN="${E2E_USER_ADMIN:-$(de_env_dev E2E_USER_ADMIN || true)}"
  E2E_PASS_ADMIN="${E2E_PASS_ADMIN:-$(de_env_dev E2E_PASS_ADMIN || true)}"
  desde_llavero lucg-dev-simulacro-coordinador E2E_USER_COORDINADOR E2E_PASS_COORDINADOR
  BASE_URL_WEB="$(variable URL_WEB_DEV || true)"
  BASE_URL_DRIVER="$(variable URL_DRIVER_DEV || true)"
  BASE_URL_API="$(variable API_URL_DEV || true)"
  E2E_SUPABASE_URL="$(variable E2E_SUPABASE_URL || true)"
  E2E_SUPABASE_PUBLISHABLE_KEY="$(variable E2E_SUPABASE_PUBLISHABLE_KEY || true)"
  VERCEL_BYPASS_WEB="$(llavero vercel-bypass-web || true)"
  VERCEL_BYPASS_DRIVER="$(llavero vercel-bypass-driver || true)"
  export VERCEL_BYPASS_WEB VERCEL_BYPASS_DRIVER
  exigir_variables BASE_URL_WEB BASE_URL_DRIVER BASE_URL_API E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY
  # Se mira el host completo, no un «-dev.» en cualquier parte.
  for u in "$BASE_URL_WEB" "$BASE_URL_DRIVER" "$BASE_URL_API"; do
    [[ "$u" == https://* && "$(host_de "$u")" =~ ^[a-z0-9-]+-dev\.lucglogistics\.com$ ]] ||
      prohibido "una URL de la web, del driver o de la API no es de dev"
  done
  ref="$(minusculas "$(variable_dev SUPABASE_PROJECT_REF || true)")"
  [[ "$ref" =~ ^[a-z0-9]+$ ]] || fallo "falta SUPABASE_PROJECT_REF del entorno dev"
  [[ "$E2E_SUPABASE_URL" == https://* && "$(host_de "$E2E_SUPABASE_URL")" == "${ref}.supabase.co" ]] ||
    prohibido "E2E_SUPABASE_URL no es el proyecto de Supabase de dev"
}

"entorno_${ENTORNO}"
exigir_variables E2E_USER_ADMIN E2E_PASS_ADMIN E2E_USER_COORDINADOR E2E_PASS_COORDINADOR
export BASE_URL_WEB BASE_URL_API BASE_URL_DRIVER E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY \
  E2E_USER_ADMIN E2E_PASS_ADMIN E2E_USER_COORDINADOR E2E_PASS_COORDINADOR
export COMPUERTA_SALIDA="$SALIDA"

# El repartidor de prueba solo hace falta en la jornada.
if [ "$PASO" = jornada ]; then
  if [ "$ENTORNO" = dev ]; then
    desde_llavero lucg-dev-simulacro-repartidor-a SIMULACRO_USER_A SIMULACRO_PASS_A
    desde_llavero lucg-dev-simulacro-repartidor-b SIMULACRO_USER_B SIMULACRO_PASS_B
  fi
  exigir_variables SIMULACRO_USER_A SIMULACRO_PASS_A
  export SIMULACRO_USER_A SIMULACRO_PASS_A SIMULACRO_USER_B="${SIMULACRO_USER_B:-}" \
    SIMULACRO_PASS_B="${SIMULACRO_PASS_B:-}"
fi

# --- pasos -------------------------------------------------------------------------------------------------------
# Cada comprobación deja en resultados.txt una línea «ok» o «fallo»; de ahí sale el total.
RESULTADOS="$SALIDA/resultados.txt"
: >"$RESULTADOS"
contar() { grep -cx "$1" "$RESULTADOS" || true; }

# paso NOMBRE SPEC: 1 si el paso tuvo fallos, se cayó o no comprobó nada (los tres cuentan).
paso() {
  local antes_ok antes_fallos rc=0
  antes_ok=$(contar ok)
  antes_fallos=$(contar fallo)
  echo "$YO: paso $1"
  COMPUERTA_PASO="$1" pnpm exec playwright test --project=compuerta-dev-4-4 --workers=1 --retries=0 --reporter=line "$2" || rc=$?
  if [ "$(contar fallo)" -gt "$antes_fallos" ]; then return 1; fi
  if [ "$rc" -ne 0 ]; then
    echo "FALLÓ el paso $1 no terminó"
  elif [ "$(contar ok)" -eq "$antes_ok" ]; then
    echo "FALLÓ el paso $1 no comprobó nada"
  else
    return 0
  fi
  echo fallo >>"$RESULTADOS"
  return 1
}

resumen() {
  echo "Compuerta 4.4: $(contar ok) ok, $(contar fallo) fallos"
}

SPEC="compuerta-4-4.spec"
PASOS="$PASO"
case "$PASO" in
  todo) PASOS="preparar arranque dias cierre" ;;
  jornada|contraste) SPEC="compuerta-4-4-jornada.spec" ;;
esac
RC=0
for p in $PASOS; do
  paso "$p" "$SPEC" || { RC=1; break; }
done
resumen
# Límite del ensayo: en una cuenta de IMILE todo envío nace de un archivo (ver test_medicion.py).
if [ "$PASO" = contraste ]; then echo "VISTO_SIN_ARCHIVO: solo en pruebas automáticas"; fi
exit "$RC"
