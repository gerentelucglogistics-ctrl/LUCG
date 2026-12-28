#!/usr/bin/env bash
# Regresión de scripts/sembrar-practica.sh y scripts/practica/libros_imile.py (D-02, D-12 de 4.4). Sin red: un `curl` falso
# antepuesto al PATH guarda en disco lo que se crea (cuenta, repartidores, vehículo, importaciones, usuarios) y registra
# cada llamada; `date`, `node` y `gh` también son falsos. El generador de Excel es el de verdad (con `uv run` de apps/api).
# Cada caso corre en un directorio vacío: no hay .env.dev que cargar.
set -uo pipefail
cd "$(dirname "$0")/../.."
RAIZ="$(pwd -P)"
S="$RAIZ/scripts/sembrar-practica.sh"
G="$RAIZ/scripts/practica/libros_imile.py"

CORREO="admin.secreto@example.test"
CLAVE="clave-admin-secreta"
CLAVE_PRACTICA="clave-practica-secreta"
TOKEN="token-falso-secreto"
LLAVE_SERVICIO="llave-de-servicio-secreta"
PUBLICABLE="clave-publicable-falsa"
CUERPO="cuerpo-de-respuesta-privado"

tmp=$(mktemp -d)
tmp=$(cd "$tmp" && pwd -P)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin" "$tmp/vacio" "$tmp/estado"

cat > "$tmp/bin/curl" <<'FALSO'
#!/usr/bin/env bash
metodo=GET; url=""; destino=/dev/null; llave=""; datos=""; archivo=""; cuenta=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) destino="$2"; shift 2 ;;
    -w) shift 2 ;;
    -X) metodo="$2"; shift 2 ;;
    -d) datos="$2"; [ "$metodo" = GET ] && metodo=POST; shift 2 ;;
    --data-binary) datos=$(cat); metodo=POST; shift 2 ;;
    -H) case "$2" in Idempotency-Key:*) llave="${2#Idempotency-Key: }" ;; esac; shift 2 ;;
    --form-string) cuenta="${2#cuenta_id=}"; metodo=POST; shift 2 ;;
    -F) archivo="${2#archivo=@}"; archivo="${archivo%%;*}"; metodo=POST; shift 2 ;;
    http*) url="$1"; shift ;;
    *) shift ;;
  esac
done
ruta="${url#*://*/}"; ruta="/${ruta%%\?*}"
E="$FALSO_ESTADO"
echo "$metodo $ruta" >> "$E/log"
echo "$url" >> "$E/urls"
responder() { printf '%s' "$2" > "$destino"; printf '%s' "$1"; }
lista() { if [ -s "$E/$1" ]; then jq -cs . "$E/$1"; else printf '[]'; fi; }
case "$metodo $ruta" in
  "POST /auth/v1/token")
    correo=$(jq -r .email <<<"$datos")
    responder 200 "{\"access_token\":\"$FALSO_TOKEN\",\"user\":{\"id\":\"u-${correo%%@*}\"}}" ;;
  "POST /auth/v1/admin/users") echo "$datos" >> "$E/auth"; responder 200 "{\"detail\":\"$FALSO_CUERPO\"}" ;;
  "GET /api/v1/cuentas") responder "${FALSO_CUENTAS_CODIGO:-200}" "$(lista cuentas)" ;;
  "POST /api/v1/cuentas")
    echo "$datos" >> "$E/cuerpos-cuenta"
    jq -c '{id:"cccccccc-0000-4000-8000-00000000000c", nombre}' <<<"$datos" >> "$E/cuentas"
    responder 201 '{"id":"cccccccc-0000-4000-8000-00000000000c"}' ;;
  "GET /api/v1/repartidores") responder 200 "$(lista repartidores)" ;;
  "POST /api/v1/repartidores")
    n=$(( $(cat "$E/repartidores" 2>/dev/null | wc -l) + 1 ))
    jq -c --arg id "rep-$n" '. + {id:$id}' <<<"$datos" >> "$E/repartidores"
    responder 201 "{\"id\":\"rep-$n\"}" ;;
  "GET /api/v1/vehiculos") responder 200 "$(lista vehiculos)" ;;
  "POST /api/v1/vehiculos")
    echo "$llave" >> "$E/llaves-vehiculo"
    jq -c '. + {id:"veh-1"}' <<<"$datos" >> "$E/vehiculos"
    responder 201 '{"id":"veh-1"}' ;;
  "POST /api/v1/importaciones/imile")
    echo "$llave $cuenta ${archivo##*/}" >> "$E/cargas"
    grep -qx "$llave" "$E/importaciones" 2>/dev/null || echo "$llave" >> "$E/importaciones"
    cp "$archivo" "$E/$llave.xlsx"
    responder 202 "{\"id\":\"imp-$llave\"}" ;;
  "GET /api/v1/importaciones/"*)
    responder 200 "{\"estado\":\"${FALSO_ESTADO_IMPORTACION:-COMPLETADA}\",\"conteos\":{\"creadas\":1},\"error\":null}" ;;
  "GET /api/v1/usuarios")
    responder 200 '[{"id":"u-rep1","roles":["repartidor"],"repartidor_id":null},{"id":"u-rep2","roles":["repartidor"],"repartidor_id":"rep-2"}]' ;;
  "PATCH /api/v1/usuarios/"*) echo "${ruta##*/} $datos" >> "$E/ligados"; responder 200 '{}' ;;
  *) responder 404 '{}' ;;
esac
FALSO

# `date` falso: solo responde el día de Bogotá si recibe TZ=America/Bogota.
cat > "$tmp/bin/date" <<'FALSO'
#!/usr/bin/env bash
if [ "${TZ-}" = "America/Bogota" ]; then echo "$FALSO_HOY"; else echo "1999-01-01"; fi
FALSO

# `node` falso: etiquetas-simulacro.sh lo llama con <script> <rotulos> <pdf>.
cat > "$tmp/bin/node" <<'FALSO'
#!/usr/bin/env bash
printf 'PDF falso\n' > "$3"
FALSO
# `gh` falso: solo conoce la referencia del proyecto de Supabase del entorno dev.
cat > "$tmp/bin/gh" <<'FALSO'
#!/usr/bin/env bash
[ "$*" = "variable get SUPABASE_PROJECT_REF --env dev" ] || exit 1
[ -n "${FALSO_REF-refdevfalso}" ] || exit 1
echo "${FALSO_REF-refdevfalso}"
FALSO
chmod +x "$tmp/bin/curl" "$tmp/bin/date" "$tmp/bin/node" "$tmp/bin/gh"

fallos=0
total=0
fallar() { echo "FALLÓ: $1"; fallos=$((fallos + 1)); }

reiniciar() { rm -rf "$tmp/estado" "$tmp/salida-practica"; mkdir -p "$tmp/estado"; }

# correr [env VAR=...] -- argumentos del script. Deja la salida en $tmp/out.
correr() {
  local extra=()
  while [ "$1" != "--" ]; do extra+=("$1"); shift; done
  shift
  (cd "$tmp/vacio" && env -i PATH="$tmp/bin:$PATH" HOME="$HOME" FALSO_ESTADO="$tmp/estado" FALSO_HOY="2026-12-10" \
    FALSO_TOKEN="$TOKEN" FALSO_CUERPO="$CUERPO" \
    API_URL="http://localhost:8000" SUPABASE_URL="http://127.0.0.1:55321" SUPABASE_PUBLISHABLE_KEY="$PUBLICABLE" \
    E2E_USER_ADMIN="$CORREO" E2E_PASS_ADMIN="$CLAVE" ${extra[@]+"${extra[@]}"} bash "$S" "$@") > "$tmp/out" 2>&1
}

sin_secretos() {
  if grep -qF -e "$CORREO" -e "$CLAVE" -e "$CLAVE_PRACTICA" -e "$TOKEN" -e "$LLAVE_SERVICIO" -e "$PUBLICABLE" \
    -e "$CUERPO" "$tmp/out"; then
    fallar "la salida contiene un secreto o el cuerpo de una respuesta: $1"
  fi
}

espera() { # descripcion rc_esperado rc_obtenido
  total=$((total + 1))
  sin_secretos "$1"
  if [ "$3" != "$2" ]; then
    fallar "$1: rc=$3 (esperado $2)"
    sed 's/^/    | /' "$tmp/out"
  fi
}

sin_llamadas() { [ ! -s "$tmp/estado/log" ] || fallar "$1: hizo llamadas"; }
lineas() { cat "$tmp/estado/$1" 2>/dev/null | wc -l | tr -d ' '; }

SALIDA="$tmp/salida-practica"

# --- nunca prod ------------------------------------------------------------------------------------------------------
reiniciar
correr -- prod x; espera "entorno prod" 3 $?; sin_llamadas "entorno prod"
correr -- dev "$tmp/PROD-salida"; espera "prod en un argumento" 3 $?; sin_llamadas "prod en un argumento"
correr API_URL="https://api.prod.example.test" -- dev "$SALIDA"; espera "URL de prod" 3 $?; sin_llamadas "URL de prod"
correr API_URL="https://api.lucglogistics.com" -- dev "$SALIDA"; espera "host de prod" 3 $?; sin_llamadas "host de prod"
correr API_URL="https://API.lucglogistics.com/dev" -- dev "$SALIDA"; espera "host de prod con ruta dev" 3 $?
sin_llamadas "host de prod con ruta dev"
correr API_URL="https://api.example.test" -- dev "$SALIDA"; espera "URL sin dev" 3 $?; sin_llamadas "URL sin dev"
correr SUPABASE_URL="https://prod.supabase.example.test" API_URL="https://api-dev.example.test" -- dev "$SALIDA"
espera "Supabase de prod" 3 $?; sin_llamadas "Supabase de prod"
correr API_URL="https://api-dev.example.test" -- local "$SALIDA"; espera "local contra un host remoto" 3 $?
sin_llamadas "local contra un host remoto"
correr SUPABASE_URL="https://x.supabase.example.test" -- local "$SALIDA"; espera "local con Supabase remoto" 3 $?
sin_llamadas "local con Supabase remoto"
correr API_URL="http://localhost@api.example.test" -- local "$SALIDA"; espera "usuario en la URL" 3 $?
sin_llamadas "usuario en la URL"
correr SUPABASE_URL="http://127.0.0.1:54321" -- local "$SALIDA"; espera "Supabase local de otro proyecto" 3 $?
sin_llamadas "Supabase local de otro proyecto"
correr -- staging "$SALIDA"; espera "entorno desconocido" 2 $?; sin_llamadas "entorno desconocido"

# --- en dev, solo los destinos de la lista blanca (los de compuerta-4-4.sh) -------------------------------------------
API_DEV="https://api-dev.lucglogistics.com"
SUPA_DEV="https://refdevfalso.supabase.co"
# rechaza_dev DESCRIPCION API_URL SUPABASE_URL
rechaza_dev() {
  reiniciar
  correr API_URL="$2" SUPABASE_URL="$3" -- dev "$SALIDA"; espera "$1" 3 $?; sin_llamadas "$1"
  if grep -qF refdevfalso "$tmp/out"; then fallar "$1: imprimió la referencia del proyecto"; fi
}
rechaza_dev "API ajena con dev en el nombre" "https://algo-dev.ejemplo.com" "$SUPA_DEV"
rechaza_dev "API con el dominio de dev como prefijo" "$API_DEV.ejemplo.com" "$SUPA_DEV"
rechaza_dev "API con dev solo en la ruta" "https://api.ejemplo.com/api-dev.lucglogistics.com" "$SUPA_DEV"
rechaza_dev "API de dev sin https" "http://api-dev.lucglogistics.com" "$SUPA_DEV"
rechaza_dev "API con usuario en el host" "https://api-dev.lucglogistics.com@ejemplo.com" "$SUPA_DEV"
rechaza_dev "Supabase de otro proyecto" "$API_DEV" "https://otroproyecto.supabase.co"
rechaza_dev "Supabase de dev como prefijo" "$API_DEV" "$SUPA_DEV.ejemplo.com"
rechaza_dev "Supabase con usuario en el host" "$API_DEV" "https://usuario@refdevfalso.supabase.co"
rechaza_dev "Supabase de dev sin https" "$API_DEV" "http://refdevfalso.supabase.co"
reiniciar
correr FALSO_REF= API_URL="$API_DEV" SUPABASE_URL="$SUPA_DEV" -- dev "$SALIDA"; espera "sin la referencia de dev" 1 $?
sin_llamadas "sin la referencia de dev"
reiniciar
correr API_URL="$API_DEV" SUPABASE_URL="$SUPA_DEV/" -- dev "$SALIDA"; espera "destinos de dev" 0 $?
[ "$(lineas cuentas)" = 1 ] || fallar "destinos de dev: no sembró"
if grep -qv -e "^$API_DEV/" -e "^$SUPA_DEV/" "$tmp/estado/urls"; then fallar "destinos de dev: llamó a otro host"; fi

# --- uso -------------------------------------------------------------------------------------------------------------
reiniciar
correr -- local; espera "sin carpeta" 2 $?; sin_llamadas "sin carpeta"
correr -- local "$RAIZ/salida-practica-en-el-repo"; espera "carpeta dentro del repo" 1 $?
sin_llamadas "carpeta dentro del repo"
[ ! -e "$RAIZ/salida-practica-en-el-repo" ] || fallar "creó la carpeta dentro del repo"
correr E2E_PASS_ADMIN= -- local "$SALIDA"; espera "sin clave" 1 $?; sin_llamadas "sin clave"
correr SUPABASE_SECRET_KEY="$LLAVE_SERVICIO" -- local "$SALIDA" --usuarios; espera "usuarios sin variables" 1 $?
sin_llamadas "usuarios sin variables"
grep -q "PRACTICA_USER_COORDINADOR" "$tmp/out" || fallar "no nombra la variable que falta"

# --- primera siembra -------------------------------------------------------------------------------------------------
reiniciar
correr -- local "$SALIDA"; espera "primera siembra" 0 $?
[ "$(lineas cuentas)" = 1 ] || fallar "no creó una cuenta"
jq -e '.nombre == "IMILE Práctica" and .tipo == "ALIADO" and .contrato_inicial.vigente_desde == "2026-12-10"' \
  "$tmp/estado/cuerpos-cuenta" >/dev/null 2>&1 || fallar "la cuenta no es IMILE Práctica con contrato desde hoy"
[ "$(jq -rs 'map(.nombre) | join(",")' "$tmp/estado/repartidores" 2>/dev/null)" = \
  "Repartidor Uno,Repartidor Dos,Repartidor Tres,Repartidor Cuatro" ] || fallar "los repartidores no son Uno a Cuatro"
[ "$(lineas vehiculos)" = 1 ] && [ -s "$tmp/estado/llaves-vehiculo" ] || fallar "no creó el vehículo con su clave"
[ "$(awk '{print $3}' "$tmp/estado/cargas" 2>/dev/null | tr '\n' ' ')" = \
  "llegada-2026-12-09.xlsx llegada-2026-12-10.xlsx entregas-2026-12-09.xlsx " ] \
  || fallar "las cargas no son llegada de ayer, llegada de hoy y entregas de ayer"
[ "$(awk '{print $1}' "$tmp/estado/cargas" 2>/dev/null | sort -u | wc -l | tr -d ' ')" = 3 ] \
  || fallar "las tres cargas no tienen claves distintas"
grep -q '^PRAC261210001;PRAC261210001$' "$SALIDA/rotulos.txt" 2>/dev/null || fallar "rotulos.txt sin las guías de hoy"
grep -q '^PRAC261209' "$SALIDA/rotulos.txt" 2>/dev/null || fallar "rotulos.txt sin lo pendiente de ayer"
[ -s "$SALIDA/rotulos-simulacro-h2.pdf" ] || fallar "no dejó el PDF de rótulos"
[ ! -s "$tmp/estado/auth" ] || fallar "creó usuarios sin --usuarios"

# --- repetir el mismo día no crea nada --------------------------------------------------------------------------------
cp "$tmp/estado/importaciones" "$tmp/importaciones.antes"
correr -- local "$SALIDA"; espera "segunda siembra" 0 $?
[ "$(lineas cuentas)" = 1 ] || fallar "la segunda corrida creó otra cuenta"
[ "$(lineas repartidores)" = 4 ] || fallar "la segunda corrida creó repartidores"
[ "$(lineas vehiculos)" = 1 ] || fallar "la segunda corrida creó un vehículo"
cmp -s "$tmp/importaciones.antes" "$tmp/estado/importaciones" || fallar "la segunda corrida creó importaciones"

# --- otro día agrega solo su jornada ----------------------------------------------------------------------------------
correr FALSO_HOY="2026-12-11" -- local "$SALIDA"; espera "otro día" 0 $?
[ "$(lineas cuentas)" = 1 ] && [ "$(lineas repartidores)" = 4 ] && [ "$(lineas vehiculos)" = 1 ] \
  || fallar "otro día repitió datos maestros"
[ "$(lineas importaciones)" = 5 ] \
  || fallar "otro día no agregó solo la llegada de hoy y las entregas de ayer: $(lineas importaciones) importaciones"

# --- fallos -----------------------------------------------------------------------------------------------------------
reiniciar
correr FALSO_ESTADO_IMPORTACION=FALLIDA -- local "$SALIDA"; espera "importación fallida" 1 $?
[ "$(lineas cargas)" = 1 ] || fallar "siguió cargando tras una importación fallida"
reiniciar
correr FALSO_CUENTAS_CODIGO=500 SUPABASE_SECRET_KEY="$LLAVE_SERVICIO" \
  PRACTICA_USER_COORDINADOR=coord@example.test PRACTICA_PASS_COORDINADOR="$CLAVE_PRACTICA" \
  PRACTICA_USER_BODEGA=bodega@example.test PRACTICA_PASS_BODEGA="$CLAVE_PRACTICA" \
  PRACTICA_USER_REPARTIDOR_1=rep1@example.test PRACTICA_PASS_REPARTIDOR_1="$CLAVE_PRACTICA" \
  -- local "$SALIDA" --usuarios; espera "la API responde 500" 1 $?
[ ! -s "$tmp/estado/auth" ] || fallar "creó usuarios antes de comprobar la API"

# --- usuarios de práctica ---------------------------------------------------------------------------------------------
reiniciar
correr SUPABASE_SECRET_KEY="$LLAVE_SERVICIO" \
  PRACTICA_USER_COORDINADOR=coord@example.test PRACTICA_PASS_COORDINADOR="$CLAVE_PRACTICA" \
  PRACTICA_USER_BODEGA=bodega@example.test PRACTICA_PASS_BODEGA="$CLAVE_PRACTICA" \
  PRACTICA_USER_REPARTIDOR_1=rep1@example.test PRACTICA_PASS_REPARTIDOR_1="$CLAVE_PRACTICA" \
  PRACTICA_USER_REPARTIDOR_2=rep2@example.test PRACTICA_PASS_REPARTIDOR_2="$CLAVE_PRACTICA" \
  -- local "$SALIDA" --usuarios; espera "con usuarios" 0 $?
[ "$(jq -r '.app_metadata.roles[0]' "$tmp/estado/auth" 2>/dev/null | tr '\n' ' ')" = \
  "coordinador bodega repartidor repartidor " ] || fallar "no creó los usuarios por rol"
# u-rep1 no tenía ficha y se liga a la de Repartidor Uno; u-rep2 ya la tenía.
[ "$(cat "$tmp/estado/ligados" 2>/dev/null)" = 'u-rep1 {"roles":["repartidor"],"repartidor_id":"rep-1"}' ] \
  || fallar "no ligó solo al repartidor sin ficha"

# --- generador --------------------------------------------------------------------------------------------------------
generar() { (cd "$RAIZ/apps/api" && uv run --frozen python "$G" "$@") >"$tmp/out" 2>&1; }
huella() { shasum -a 256 "$1" | cut -d' ' -f1; }
for tipo in llegada entregas; do
  total=$((total + 1))
  generar --tipo "$tipo" --dia 2026-12-10 --guias 5 --prefijo PRAC261210 --salida "$tmp/uno.xlsx" \
    || fallar "no genera $tipo"
  sleep 2 # el zip guarda la hora con resolución de 2 s: sin fijarla, los bytes cambiarían
  generar --tipo "$tipo" --dia 2026-12-10 --guias 5 --prefijo PRAC261210 --salida "$tmp/dos.xlsx" \
    || fallar "no genera $tipo por segunda vez"
  [ "$(huella "$tmp/uno.xlsx")" = "$(huella "$tmp/dos.xlsx")" ] || fallar "$tipo: dos generaciones iguales difieren"
done

total=$((total + 1))
printf 'guia,hora\nAAA1,2026-12-01 10:00:00\nAAA2,2026-12-03 11:30:00\n' > "$tmp/filas.csv"
generar --tipo entregas --filas "$tmp/filas.csv" --salida "$tmp/filas.xlsx" || fallar "no genera desde --filas"
cat > "$tmp/leer.py" <<'PY'
import sys
from pathlib import Path

from app.modules.conectores.imile.lectura import leer

tipo, filas = leer(Path(sys.argv[1]).read_bytes())
guia, hora = ("Waybill No.", "Delivered time") if tipo == "ENTREGAS" else ("Waybill Number", "Scan Time")
print(tipo.value, ";".join(f"{f.valores[guia]}@{f.valores[hora]}" for f in filas))
PY
leido=$(cd "$RAIZ/apps/api" && PYTHONPATH=. uv run --frozen python "$tmp/leer.py" "$tmp/filas.xlsx" 2>&1)
[ "$leido" = "ENTREGAS AAA1@2026-12-01 10:00:00;AAA2@2026-12-03 11:30:00" ] \
  || fallar "el lector de la API no lee las filas de --filas: $leido"

if [ "$fallos" -ne 0 ]; then
  echo "sembrar-practica: ${fallos} fallos en ${total} casos"
  exit 1
fi
echo "sembrar-practica: OK (${total} casos)"
