#!/usr/bin/env bash
# Deja lista una jornada de práctica en dev o local, por la API y con datos ficticios (D-02, D-12 de 4.4). Nunca prod.
# Uso: ./scripts/sembrar-practica.sh dev|local <carpeta fuera del repo> [--usuarios]
#      (o: just sembrar-practica-dev <carpeta> [--usuarios], just sembrar-practica-local <carpeta> [--usuarios])
#
# Crea lo que falte: la cuenta «IMILE Práctica» con contrato, «Repartidor Uno» a «Repartidor Cuatro» y un vehículo.
# Importa, como en el arranque real, la llegada de ayer, la de hoy y las entregas parciales de ayer, con guías
# PRAC<AAMMDD><nnn> (la llegada de ayer es el mismo archivo que se cargó ayer como «de hoy»). Deja en la carpeta
# rotulos.txt (lo que está en bodega) y su PDF. Repetir el mismo día no crea nada; otro día agrega solo su jornada.
# Las llegadas quedan a las 05:00 de Bogotá: sembrar después de esa hora.
#
# Variables (entre paréntesis, el nombre que usa .env.dev, que se carga solo en dev):
#   API_URL (BASE_URL_API; en local, http://localhost:8000), SUPABASE_URL (E2E_SUPABASE_URL),
#   SUPABASE_PUBLISHABLE_KEY (E2E_SUPABASE_PUBLISHABLE_KEY), E2E_USER_ADMIN, E2E_PASS_ADMIN.
# Con --usuarios crea además los usuarios de práctica por rol y liga cada repartidor a su ficha: SUPABASE_SECRET_KEY,
#   PRACTICA_USER_COORDINADOR, PRACTICA_PASS_COORDINADOR, PRACTICA_USER_BODEGA, PRACTICA_PASS_BODEGA,
#   PRACTICA_USER_REPARTIDOR_1, PRACTICA_PASS_REPARTIDOR_1 y, opcionales, los _2 a _4.
# Nunca imprime correos, claves, tokens ni cuerpos de respuesta.
# Salida: 0 lista, 1 fallo, 2 uso, 3 destino no permitido.
set -euo pipefail

uso() { echo "uso: $0 dev|local <carpeta fuera del repo> [--usuarios]" >&2; exit 2; }
fallo() { echo "$1" >&2; exit 1; }
prohibido() { echo "destino no permitido: $1" >&2; exit 3; }
minusculas() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; }

for arg in "$@"; do
  [[ "$(minusculas "$arg")" != *prod* ]] || prohibido "un argumento dice «prod»"
done

[ "$#" -ge 2 ] && [ "$#" -le 3 ] || uso
ENTORNO="$1"
SALIDA_ARG="$2"
USUARIOS=""
case "$ENTORNO" in dev|local) ;; *) uso ;; esac
if [ "$#" -eq 3 ]; then
  [ "$3" = "--usuarios" ] || uso
  USUARIOS=1
fi

# .env.dev del directorio actual, como importar-dev.sh.
if [ "$ENTORNO" = "dev" ] && [ -f .env.dev ]; then set -a; . ./.env.dev; set +a; fi

API_URL="${API_URL:-${BASE_URL_API:-}}"
if [ "$ENTORNO" = "local" ]; then API_URL="${API_URL:-http://localhost:8000}"; fi
SUPABASE_URL="${SUPABASE_URL:-${E2E_SUPABASE_URL:-}}"
SUPABASE_PUBLISHABLE_KEY="${SUPABASE_PUBLISHABLE_KEY:-${E2E_SUPABASE_PUBLISHABLE_KEY:-}}"
for var in API_URL SUPABASE_URL SUPABASE_PUBLISHABLE_KEY E2E_USER_ADMIN E2E_PASS_ADMIN; do
  [ -n "${!var:-}" ] || fallo "falta ${var}"
done

# Lista blanca de destinos (T-4.4-25): en local solo esta máquina; en dev la API dice «dev» y nada dice «prod».
host_de() {
  local h
  h=$(minusculas "$1")
  h=${h#*://}
  h=${h%%/*}
  h=${h%%\?*}
  [[ "$h" != *@* ]] || prohibido "una URL trae usuario"
  printf '%s' "${h%%:*}"
}
for url in "$API_URL" "$SUPABASE_URL"; do
  [[ "$(minusculas "$url")" != *prod* ]] || prohibido "una URL dice «prod»"
  host=$(host_de "$url")
  [ "$host" != "api.lucglogistics.com" ] || prohibido "el host es el de prod"
  if [ "$ENTORNO" = "local" ]; then
    case "$host" in localhost|127.0.0.1) ;; *) prohibido "en local las URL son de esta máquina" ;; esac
  fi
done
# El puerto distingue el Supabase de LUCG (supabase/config.toml) del de otro proyecto en la misma máquina.
if [ "$ENTORNO" = "local" ]; then
  [[ "$SUPABASE_URL" =~ ^http://(localhost|127\.0\.0\.1):55321/?$ ]] || prohibido "el Supabase local de LUCG usa el puerto 55321"
fi
if [ "$ENTORNO" = "dev" ]; then
  [[ "$(minusculas "$API_URL")" == *dev* ]] || prohibido "la URL de la API no es de dev"
fi

if [ -n "$USUARIOS" ]; then
  for var in SUPABASE_SECRET_KEY PRACTICA_USER_COORDINADOR PRACTICA_PASS_COORDINADOR PRACTICA_USER_BODEGA \
    PRACTICA_PASS_BODEGA PRACTICA_USER_REPARTIDOR_1 PRACTICA_PASS_REPARTIDOR_1; do
    [ -n "${!var:-}" ] || fallo "falta ${var}"
  done
fi

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"

# La carpeta se resuelve antes de crearla: dentro del repo no se escribe nada.
padre="$SALIDA_ARG"
resto=""
while [ ! -d "$padre" ]; do
  resto="/$(basename "$padre")${resto}"
  padre=$(dirname "$padre")
done
SALIDA="$(cd "$padre" && pwd -P)${resto}"
case "$SALIDA/" in "$RAIZ"/*) fallo "la carpeta de salida debe estar fuera del repo" ;; esac
mkdir -p "$SALIDA"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
chmod 700 "$tmp"
respuesta="$tmp/respuesta.json"

API="${API_URL%/}/api/v1"
NOMBRE_CUENTA="IMILE Práctica"
NOMBRES=("Repartidor Uno" "Repartidor Dos" "Repartidor Tres" "Repartidor Cuatro")
MUNICIPIOS='["05045","05147","05172","05837"]' # Apartadó, Carepa, Chigorodó y Turbo
PLACA="ZZP001"
GUIAS=24
ENTREGADAS=15
INTERVALO=3
TOPE_SEGUNDOS=600
TIPO_XLSX="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# sesion CORREO CLAVE: deja la respuesta del inicio de sesión en $respuesta (credenciales por stdin).
sesion() {
  local codigo
  codigo=$(jq -n --arg e "$1" --arg p "$2" '{email:$e,password:$p}' |
    curl -s -o "$respuesta" -w '%{http_code}' -H "apikey: ${SUPABASE_PUBLISHABLE_KEY}" \
      -H 'Content-Type: application/json' --data-binary @- "${SUPABASE_URL%/}/auth/v1/token?grant_type=password" || true)
  [ "$codigo" = "200" ] || fallo "no se pudo iniciar sesión (HTTP ${codigo})"
}

# http METODO RUTA [CUERPO_JSON] [IDEMPOTENCY_KEY]: imprime el código HTTP; el cuerpo queda en $respuesta.
http() {
  local args=(-s -o "$respuesta" -w '%{http_code}' -X "$1" -H @"$tmp/auth" "${API}$2")
  if [ -n "${4:-}" ]; then args+=(-H "Idempotency-Key: $4"); fi
  if [ -n "${3:-}" ]; then args+=(-H "Content-Type: application/json" -d "$3"); fi
  curl "${args[@]}" || true # sin conexión, -w ya imprime 000
}

# pedir ACCION METODO RUTA [CUERPO] [CLAVE]: como http, y falla si no es 2xx (solo dice el código).
pedir() {
  local accion="$1" codigo
  shift
  codigo=$(http "$@")
  [[ "$codigo" == 2?? ]] || fallo "error HTTP ${codigo} al ${accion}"
}

sesion "$E2E_USER_ADMIN" "$E2E_PASS_ADMIN"
token=$(jq -r '.access_token // empty' "$respuesta")
[ -n "$token" ] || fallo "la sesión no trajo credencial de acceso"
printf 'Authorization: Bearer %s\n' "$token" >"$tmp/auth"
unset token

# Día de Bogotá (regla 7). Colombia no cambia de hora: ayer es hoy menos 24 h.
hoy=$(TZ=America/Bogota date +%Y-%m-%d)
ayer=$(jq -rn --arg h "$hoy" '$h + "T12:00:00Z" | fromdate - 86400 | strftime("%Y-%m-%d")')
vence=$(jq -rn --arg h "$hoy" '$h + "T12:00:00Z" | fromdate + 730 * 86400 | strftime("%Y-%m-%d")')
prefijo() { local d="${1//-/}"; printf 'PRAC%s' "${d:2}"; }

# --- cuenta -----------------------------------------------------------------------------------------------------------
pedir "listar las cuentas" GET /cuentas
cuenta=$(jq -r --arg n "$NOMBRE_CUENTA" '[.[] | select(.nombre == $n)][0].id // empty' "$respuesta")
if [ -z "$cuenta" ]; then
  # El contrato empieza hoy: la API no admite contratos retroactivos.
  pedir "crear la cuenta de práctica" POST /cuentas "$(jq -n --arg n "$NOMBRE_CUENTA" --arg h "$hoy" '{
    tipo:"ALIADO", nombre:$n,
    contrato_inicial:{vigente_desde:$h, modalidad_legal:"SUBCONTRATISTA",
      operador_responsable:{razon_social:"Operador de prueba", nit:"900000000-1"}}}')" "practica-cuenta"
  cuenta=$(jq -r '.id // empty' "$respuesta")
  [ -n "$cuenta" ] || fallo "la cuenta de práctica no devolvió id"
fi

# --- repartidores y vehículo ------------------------------------------------------------------------------------------
pedir "listar los repartidores" GET /repartidores
existentes=$(cat "$respuesta")
fichas=()
for i in 0 1 2 3; do
  nombre="${NOMBRES[$i]}"
  ficha=$(jq -r --arg n "$nombre" '[.[] | select(.nombre == $n)][0].id // empty' <<<"$existentes")
  if [ -z "$ficha" ]; then
    pedir "crear un repartidor de práctica" POST /repartidores "$(jq -n --arg n "$nombre" \
      --arg num "PRACTICA-LIC-$((i + 1))" --arg v "$vence" --argjson m "$MUNICIPIOS" '{
        nombre:$n, activo:true, municipios:$m,
        documentos:[{tipo:"LICENCIA", numero:$num, vence:$v, categoria:"A2"}]}')"
    ficha=$(jq -r '.id // empty' "$respuesta")
    [ -n "$ficha" ] || fallo "el repartidor de práctica no devolvió id"
  fi
  fichas+=("$ficha")
done

pedir "listar los vehículos" GET /vehiculos
if [ -z "$(jq -r --arg p "$PLACA" '[.[] | select(.placa == $p)][0].id // empty' "$respuesta")" ]; then
  conductores=$(printf '%s\n' "${fichas[@]}" | jq -R '{repartidor_id:., por_defecto:false}' | jq -s .)
  pedir "crear el vehículo de práctica" POST /vehiculos "$(jq -n --arg p "$PLACA" --arg v "$vence" \
    --argjson c "$conductores" '{placa:$p, tipo:"MOTO", capacidad:100, categoria_licencia_requerida:"A2",
      soat_vence:$v, rtm_vence:$v, conductores:$c}')" "practica-vehiculo-${PLACA}"
fi

# --- archivos de IMILE ------------------------------------------------------------------------------------------------
# libro TIPO DIA CUANTAS: deja <tipo>-<dia>.xlsx en $tmp.
libro() {
  (cd "$RAIZ/apps/api" && uv run --frozen python "$RAIZ/scripts/practica/libros_imile.py" --tipo "$1" --dia "$2" \
    --guias "$3" --prefijo "$(prefijo "$2")" --salida "$tmp/$1-$2.xlsx") || fallo "no se pudo generar el archivo de $1"
}

sha256() { # lee stdin
  if command -v sha256sum >/dev/null 2>&1; then sha256sum | cut -d' ' -f1; else shasum -a 256 | cut -d' ' -f1; fi
}

# importar ARCHIVO: carga con Idempotency-Key = sha256(archivo + cuenta), como importar-dev.sh, y espera el resultado.
importar() {
  local archivo="$1" clave codigo id estado espera=0
  clave=$( (sha256 <"$archivo"; printf '%s' "$cuenta") | sha256)
  codigo=$(curl -s -o "$respuesta" -w '%{http_code}' -H @"$tmp/auth" -H "Idempotency-Key: ${clave}" \
    --form-string "cuenta_id=${cuenta}" -F "archivo=@${archivo};type=${TIPO_XLSX}" \
    "${API}/importaciones/imile" || true)
  [[ "$codigo" == 2?? ]] || fallo "error HTTP ${codigo} al cargar ${archivo##*/}"
  id=$(jq -r '.id // empty' "$respuesta")
  [ -n "$id" ] || fallo "la carga de ${archivo##*/} no devolvió id"
  while :; do
    pedir "consultar la importación" GET "/importaciones/${id}"
    estado=$(jq -r '.estado' "$respuesta")
    case "$estado" in
      COMPLETADA) break ;;
      COMPLETADA_CON_ERRORES|FALLIDA) fallo "la importación de ${archivo##*/} quedó ${estado}" ;;
    esac
    [ "$espera" -lt "$TOPE_SEGUNDOS" ] || fallo "tiempo agotado esperando ${archivo##*/} (¿está el worker arriba?)"
    sleep "$INTERVALO"
    espera=$((espera + INTERVALO))
  done
  echo "${archivo##*/}: $(jq -c '.conteos' "$respuesta")"
}

libro llegada "$ayer" "$GUIAS"
libro llegada "$hoy" "$GUIAS"
libro entregas "$ayer" "$ENTREGADAS"
importar "$tmp/llegada-$ayer.xlsx"
importar "$tmp/llegada-$hoy.xlsx"
importar "$tmp/entregas-$ayer.xlsx"

# --- rótulos de lo que está en bodega: la llegada de hoy y lo que ayer no se entregó -----------------------------------
{
  for n in $(seq 1 "$GUIAS"); do
    g=$(printf '%s%03d' "$(prefijo "$hoy")" "$n")
    echo "${g};${g}"
  done
  for n in $(seq $((ENTREGADAS + 1)) "$GUIAS"); do
    g=$(printf '%s%03d' "$(prefijo "$ayer")" "$n")
    echo "${g};${g}"
  done
} >"$SALIDA/rotulos.txt"
bash "$RAIZ/scripts/etiquetas-simulacro.sh" "$SALIDA/rotulos.txt" "$SALIDA" >/dev/null || fallo "no se pudo hacer el PDF"

# --- usuarios de práctica ---------------------------------------------------------------------------------------------
# usuario ROL SUFIJO: crea o actualiza el usuario de práctica con las variables PRACTICA_*_<SUFIJO>.
usuario() {
  SUPABASE_URL="$SUPABASE_URL" SUPABASE_SECRET_KEY="$SUPABASE_SECRET_KEY" \
    bash "$RAIZ/scripts/sembrar-usuario-e2e.sh" "$ENTORNO" "$1" "PRACTICA_USER_$2" "PRACTICA_PASS_$2"
}

if [ -n "$USUARIOS" ]; then
  # Van al final: que la API haya aceptado la sesión de este Supabase prueba que ambos son del mismo ambiente.
  export "${!PRACTICA_USER_@}" "${!PRACTICA_PASS_@}"
  usuario coordinador COORDINADOR
  usuario bodega BODEGA
  for i in 1 2 3 4; do
    var_u="PRACTICA_USER_REPARTIDOR_${i}"
    var_p="PRACTICA_PASS_REPARTIDOR_${i}"
    [ -n "${!var_u:-}" ] && [ -n "${!var_p:-}" ] || continue
    usuario repartidor "REPARTIDOR_${i}"
    sesion "${!var_u}" "${!var_p}"
    uid=$(jq -r '.user.id // empty' "$respuesta")
    [ -n "$uid" ] || fallo "la sesión del repartidor de práctica no trajo su id"
    pedir "listar los usuarios repartidores" GET "/usuarios?rol=repartidor"
    ligado=$(jq -r --arg u "$uid" '[.[] | select(.id == $u)][0] | if . == null then "falta" else
      (.repartidor_id // "") end' "$respuesta")
    [ "$ligado" != "falta" ] || fallo "el repartidor de práctica no quedó en la lista de usuarios"
    if [ -z "$ligado" ]; then
      ficha="${fichas[$((i - 1))]}"
      pedir "ligar el repartidor a su ficha" PATCH "/usuarios/${uid}" \
        "$(jq -cn --arg f "$ficha" '{roles:["repartidor"],repartidor_id:$f}')" "practica-ligar-${uid}-${ficha}"
    fi
  done
fi

echo "práctica del ${hoy} lista: ${NOMBRE_CUENTA}, 4 repartidores, vehículo ${PLACA} y rótulos en ${SALIDA}"
