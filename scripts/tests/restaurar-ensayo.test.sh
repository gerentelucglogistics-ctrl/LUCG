#!/usr/bin/env bash
# Regresión de scripts/restaurar-ensayo.sh (D-19). Sin Docker ni red: `docker`, `supabase`, `age`, `curl` y `uv` falsos
# antepuestos al PATH registran cada llamada. El `age` falso no cifra, los paquetes son `tar` de verdad y la «pila
# restaurada» es lo que el `curl` falso haya subido. El entorno se arma desde cero (`env -i`).
set -uo pipefail
cd "$(dirname "$0")/../.."
S="$PWD/scripts/restaurar-ensayo.sh"
CLAVE_USUARIO="clave-de-prueba-secreta"
USUARIO="persona@secreta.test"
tmp=$(cd "$(mktemp -d)" && pwd -P)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin" "$tmp/temporal"

cat > "$tmp/bin/supabase" <<'FALSO'
#!/usr/bin/env bash
echo "supabase $*" >> "$F/log"
case "$1" in
  start)
    while [ $# -gt 0 ]; do
      if [ "$1" = "--workdir" ]; then cp "$2/supabase/config.toml" "$F/config.toml"; fi
      shift
    done
    echo "SECRETO-DEL-ARRANQUE"
    exit "${FALSO_START:-0}" ;;
  status) printf 'ANON_KEY="anon-falsa"\nSERVICE_ROLE_KEY="servicio-falsa"\n' ;;
  stop) exit 0 ;;
esac
FALSO

cat > "$tmp/bin/docker" <<'FALSO'
#!/usr/bin/env bash
echo "docker $*" >> "$F/log"
case "$1" in
  ps) printf '%s' "${FALSO_EXISTE:-}"; exit 0 ;;
  volume) exit 0 ;;
  exec) shift; [ "$1" = -i ] && shift; shift ;;
  *) exit 1 ;;
esac
case "$1" in
  sh) cat > /dev/null; exit 0 ;;
  pg_restore)
    case "$*" in
      *" -l "*)
        printf '1; 0 0 TABLE app envios postgres\n2; 0 0 DEFAULT ACL public DEFAULT PRIVILEGES FOR TABLES supabase_admin\n' ;;
      *" -L "*) echo "ERROR: fila con datos de una persona" >&2; exit "${FALSO_RESTORE:-0}" ;;
      *"-n auth"*) cat "$F/datos_auth" ;;
      *"-n storage"*) printf 'COPY storage.objects (id) FROM stdin;\n\\.\n' ;;
      *) cat "$F/datos_app" ;;
    esac ;;
  psql)
    sql=""
    while [ $# -gt 0 ]; do
      if [ "$1" = "-c" ]; then sql="$2"; fi
      shift
    done
    if [ -z "$sql" ]; then
      entrada=$(cat)
      printf '%s\n' "$entrada" >> "$F/sql"
      case "$entrada" in
        "set session_replication_role"*)
          if [ -n "${FALSO_AUTH:-}" ]; then
            echo "NOTICE: datos de una persona" >&2
            echo "psql:<stdin>:7: ERROR:  $FALSO_AUTH" >&2
            exit 3
          fi ;;
      esac
      exit 0
    fi
    printf '%s\n' "$sql" >> "$F/sql"
    case "$sql" in
      "/*filas*/"*) cat "$F/filas" ;;
      "/*migracion*/"*) echo 20261228000100 ;;
      "/*permiso*/"*) echo "${FALSO_PERMISO:-t}" ;;
      "/*trigger*/"*) echo "${FALSO_TRIGGER:-1}" ;;
      "/*rls*/"*) echo "${FALSO_RLS:-2 2}" ;;
      "/*buckets*/"*) echo '{"id":"evidencias","name":"evidencias","public":false}' ;;
      "/*objetos*/"*) cat "$F/objetos" ;;
      "/*restaurados*/"*) cat "$F/subidos" 2>/dev/null ;;
      "/*cuenta*/"*) [ -z "${FALSO_SIN_TABLA:-}" ] || exit 3; echo "${FALSO_CUENTA-00000000-0000-0000-0000-0000000000cc}" ;;
      "/*usuario*/"*) echo "${FALSO_SINCRONIZA:-1}" ;;
    esac
    exit 0 ;;
  *) cat > /dev/null; exit 1 ;;
esac
FALSO

cat > "$tmp/bin/age" <<'FALSO'
#!/usr/bin/env bash
salida=""; entrada=""; llave=""
while [ $# -gt 0 ]; do
  case "$1" in
    -d) shift ;;
    -i) llave="$2"; shift 2 ;;
    -o) salida="$2"; shift 2 ;;
    *) entrada="$1"; shift ;;
  esac
done
echo "age $(basename "$entrada")" >> "$F/log"
grep -q buena "$llave" || exit 1
cp "$entrada" "$salida"
FALSO

cat > "$tmp/bin/curl" <<'FALSO'
#!/usr/bin/env bash
echo "curl $*" >> "$F/log"
url=""; datos=""; salida=/dev/stdout; codigo=""
while [ $# -gt 0 ]; do
  case "$1" in
    --data-binary) datos="$2"; shift 2 ;;
    -o) salida="$2"; shift 2 ;;
    -w) codigo="$2"; shift 2 ;;
    -H|--max-time|-X|--noproxy) shift 2 ;;
    http*) url="$1"; shift ;;
    *) shift ;;
  esac
done
responder() { printf '%s' "$2" > "$salida"; [ -z "$codigo" ] || printf '%s' "$1"; exit 0; }
case "$url" in
  */storage/v1/bucket) responder 200 '{}' ;;
  */storage/v1/object/*)
    ruta="${url#*/storage/v1/object/}"
    contenido=$(cat "${datos#@}")
    printf '%s\t%s\n' "$ruta" "$contenido" >> "$F/contenidos"
    [ "${FALSO_SUBIDA:-200}" != 200 ] || printf '%b\t%s\n' "${ruta//\%/\\x}" "${#contenido}" >> "$F/subidos"
    responder "${FALSO_SUBIDA:-200}" '{}' ;;
  */auth/v1/token*) responder "${FALSO_INGRESO:-200}" '{"access_token":"ficha-secreta","token_type":"bearer"}' ;;
  */auth/v1/admin/users) responder 200 '{"id":"00000000-0000-0000-0000-0000000000aa"}' ;;
  */api/v1/health)
    # El `uv` falso escribe en segundo plano: se le espera como a una API que arranca.
    for _ in 1 2 3 4 5 6 7 8 9 10; do [ -s "$F/api.entorno" ] && break; sleep 0.2; done
    responder 200 "{\"status\":\"ok\",\"rol_db\":\"${FALSO_ROL:-lucg_api}\"}" ;;
  */api/v1/yo) responder 200 '{"rol_db":"lucg_api"}' ;;
  */api/v1/cruce/dias\?cuenta_id=00000000-0000-0000-0000-0000000000cc\&limite=1)
    if [ -n "${FALSO_SIN_DIAS:-}" ]; then responder 200 '{"total":0,"items":[]}'; fi
    responder "${FALSO_DIAS:-200}" '{"total":1,"items":[{"dia":"2026-12-26","resultado":"SIN_DIFERENCIAS"}]}' ;;
  *) echo "url inesperada" >> "$F/errores"; exit 1 ;;
esac
FALSO

cat > "$tmp/bin/uv" <<'FALSO'
#!/usr/bin/env bash
echo "uv $*" >> "$F/log"
echo $$ > "$F/api.pid"
printf '%s\n' "$DATABASE_URL" "$SUPABASE_URL" "${SENTRY_DSN:-sin-sentry}" > "$F/api.entorno"
exec sleep 300
FALSO
chmod +x "$tmp"/bin/*

fallos=0
total=0
fallar() { echo "FALLÓ $1"; fallos=$((fallos + 1)); }

uuid() { printf '00000000-0000-0000-0000-%012d' "$1"; }
VIEJO=20261226T080000.000001Z
NUEVO=20261226T090000.000001Z
F="$tmp/estado"
C="$tmp/copias"

objeto() { # n nombre updated_at contenido: fila de storage.objects en el volcado
  printf '%s\t%s\t%s\timage/jpeg\tevidencias\t%s\n' "$(uuid "$1")" "$3" "${#4}" "$2" >> "$F/objetos"
}
paquete() { # ruta_relativa nombre contenido [nombre contenido...]
  local destino="$C/archivos/evidencias/$1" d
  shift
  d=$(mktemp -d "$tmp/p.XXXXXX")
  mkdir -p "$d/evidencias" "$(dirname "$destino")"
  local nombres=()
  while [ $# -gt 0 ]; do
    mkdir -p "$(dirname "$d/evidencias/$1")"
    printf '%s' "$2" > "$d/evidencias/$1"
    nombres+=("evidencias/$1")
    shift 2
  done
  tar -cf "$destino" -C "$d" "${nombres[@]}"
  rm -rf "$d"
}
dump() { # tabla filas
  local i
  printf 'COPY %s (id) FROM stdin;\n' "$1"
  for ((i = 0; i < $2; i++)); do printf '%s\n' "$i"; done
  printf '\\.\n\n'
}

preparar() {
  rm -rf "$F" "$C" "$tmp/temporal"
  mkdir -p "$F" "$C/base/diaria" "$C/base/mensual" "$tmp/temporal"
  : > "$F/objetos"
  echo viejo > "$C/base/mensual/20261201T060000Z.dump.age"
  echo viejo > "$C/base/diaria/20261225T060000Z.dump.age"
  echo nuevo > "$C/base/diaria/20261226T060000Z.dump.age"
  echo "llave buena" > "$tmp/llave"
  { dump app.envios 3; dump app.eventos 5; } > "$F/datos_app"
  printf 'COPY supabase_migrations.schema_migrations (version, name) FROM stdin;\n20261105000000\ta\n20261228000100\tb\n\\.\n' \
    >> "$F/datos_app"
  { dump auth.users 2; dump auth.identities 2; } > "$F/datos_auth"
  printf 'app.envios\t3\napp.eventos\t5\nsupabase_migrations.schema_migrations\t2\nauth.users\t2\nauth.identities\t2\n' \
    > "$F/filas"
}
archivos_base() { # dos objetos y sus dos paquetes: el segundo repite uno con contenido nuevo
  objeto 1 "a/uno.jpg" "$NUEVO" "uno-version-final"
  objeto 2 "dos con espacio.jpg" "$VIEJO" "dos"
  paquete "$VIEJO-2.tar.age" "a/uno.jpg" "uno-vieja" "dos con espacio.jpg" "dos"
  paquete "$VIEJO-10.tar.age" "a/uno.jpg" "uno-version-final"
}

correr() { # variables extra... -- argumentos extra
  local variables=()
  while [ $# -gt 0 ] && [ "$1" != -- ]; do variables+=("$1"); shift; done
  [ $# -eq 0 ] || shift
  : > "$F/log"
  env -i HOME="$HOME" PATH="$tmp/bin:$PATH" TMPDIR="$tmp/temporal" F="$F" \
    E2E_USER_ADMIN="$USUARIO" E2E_PASS_ADMIN="$CLAVE_USUARIO" ${variables[@]+"${variables[@]}"} \
    bash "$S" "$C" "$tmp/llave" "$@" > "$tmp/out" 2>&1
}
caso() { # descripcion rc_esperado rc_obtenido
  total=$((total + 1))
  if grep -qF -e "$CLAVE_USUARIO" -e "$USUARIO" -e "ficha-secreta" -e "servicio-falsa" -e "anon-falsa" \
    -e "SECRETO-DEL-ARRANQUE" -e "datos de una persona" -e "uno.jpg" "$tmp/out"; then
    fallar "la salida lleva un secreto, un nombre o el error crudo: $1"
  fi
  if [ -e "$F/errores" ]; then fallar "llamada inesperada: $1"; rm -f "$F/errores"; fi
  if [ "$3" != "$2" ]; then fallar "rc=$3 (esperado $2): $1"; sed 's/^/    /' "$tmp/out"; fi
  local restos
  restos=$(find "$tmp/temporal" -mindepth 1 | wc -l | tr -d ' ')
  [ "$restos" = 0 ] || fallar "quedaron $restos archivos temporales: $1"
}
dice() { grep -qE -- "$1" "$tmp/out" || { fallar "la salida no dice «$1»"; sed 's/^/    /' "$tmp/out"; }; }
no_dice() { if grep -qE -- "$1" "$tmp/out"; then fallar "la salida dice «$1»"; fi; }
paradas() { grep -c '^supabase stop' "$F/log"; }
espera() { [ "$2" = "$3" ] || fallar "$1: $3 (esperado $2)"; }
contenido() { awk -F'\t' -v r="$1" '$1 == r { print $2 }' "$F/contenidos"; }

# ── Lectura del cruce en la API restaurada ────────────────────────────────
preparar; archivos_base
correr FALSO_DIAS=500; caso "la API restaurada no lee el cruce" 1 $?
dice '^FALLÓ API: /cruce/dias HTTP 500'
preparar; archivos_base
correr FALSO_SIN_DIAS=1; caso "la API restaurada no ve los días" 1 $?
dice '^FALLÓ API: /cruce/dias no ve los días'
preparar; archivos_base
correr FALSO_SIN_TABLA=1; caso "la copia no tiene la tabla del cruce" 1 $?
dice '^FALLÓ API: no se pudo leer app.cruce_mediciones'
preparar; archivos_base
correr FALSO_CUENTA=; caso "copia sin días del cruce" 0 $?
dice '^ok API: cruce sin días medidos'

# ── Camino completo ───────────────────────────────────────────────────────
preparar; archivos_base
correr; caso "restauración completa" 0 $?
no_dice 'FALLÓ'
dice '^ok filas: 5 tablas, 14 filas'
dice '^ok última migración: 20261228000100'
dice '^ok permiso'
dice '^ok trigger'
dice '^ok RLS: 2 de 2'
dice '^ok archivos: 2 de 2'
dice '^ok pendientes'
dice '^ok ingreso'
dice '^ok usuario nuevo'
dice '^ok API: /health'
dice '^ok API: /yo'
dice '^ok API: /cruce/dias'
dice '^paso base: [0-9]+ s'
dice '^Tiempo total: [0-9]+ s$'
espera "gana el último paquete" uno-version-final "$(contenido evidencias/a/uno.jpg)"
espera "ruta codificada" dos "$(contenido evidencias/dos%20con%20espacio.jpg)"
espera "usa la copia más reciente" "age 20261226T060000Z.dump.age" "$(grep -m1 '^age ' "$F/log")"
espera "detiene su pila" 1 "$(paradas)"
grep -q '^supabase stop --project-id lucg-restauracion --no-backup' "$F/log" || fallar "detiene otra cosa"
grep -q 'project_id = "lucg-restauracion"' "$F/config.toml" || fallar "project_id de la pila"
grep -qE 'port = 5532[0-9]|port = 5432[0-9]' "$F/config.toml" && fallar "la pila usa puertos de otra"
grep -qF 'DEFAULT ACL' "$F/sql" && fallar "no filtra"
grep -qF 'grant usage on schema app to lucg_api' "$F/sql" || fallar "no da USAGE sobre app"
grep -qF 'create trigger t_sincronizar_usuario' "$F/sql" || fallar "no recrea el trigger"
grep -qF 'set session_replication_role = replica' "$F/sql" || fallar "auth sin modo réplica"
grep -qiE 'insert into storage\.objects' "$F/sql" && fallar "inserta en storage.objects"
grep -qE '^curl .*(anon-falsa|servicio-falsa|ficha-secreta|clave-de-prueba)' "$F/log" && fallar "un secreto en los argumentos"
grep -qE '@127\.0\.0\.1:57322/postgres$' <(sed -n 1p "$F/api.entorno") || fallar "la API no apunta a la base restaurada"
espera "la API no hereda Sentry" sin-sentry "$(sed -n 3p "$F/api.entorno")"
kill -0 "$(cat "$F/api.pid")" 2>/dev/null && fallar "la API quedó corriendo"

preparar; archivos_base
correr -- --sin-api; caso "sin API" 0 $?
grep -q '^uv ' "$F/log" && fallar "--sin-api arrancó la API"
dice '^ok API: omitida'

# ── Comprobaciones que fallan ─────────────────────────────────────────────
preparar; archivos_base
sed 's/^app.eventos	5$/app.eventos	4/' "$F/filas" > "$F/filas.n" && mv "$F/filas.n" "$F/filas"
correr; caso "un conteo distinto" 1 $?
dice '^FALLÓ filas: app.eventos 4 \(volcado 5\)'

preparar; archivos_base
correr FALSO_TRIGGER=0; caso "trigger ausente" 1 $?
dice '^FALLÓ trigger'

preparar; archivos_base
correr FALSO_PERMISO=f; caso "sin USAGE" 1 $?
dice '^FALLÓ permiso'

preparar; archivos_base
correr FALSO_RLS="2 1"; caso "RLS apagada en una tabla" 1 $?
dice '^FALLÓ RLS: 1 de 2'

preparar; archivos_base
correr FALSO_INGRESO=400; caso "ingreso rechazado" 1 $?
dice '^FALLÓ ingreso'

preparar; archivos_base
correr E2E_PASS_ADMIN=; caso "sin usuario de prueba" 1 $?
dice '^FALLÓ ingreso: faltan E2E_USER_ADMIN'

preparar; archivos_base
correr FALSO_SINCRONIZA=0; caso "usuario nuevo sin fila" 1 $?
dice '^FALLÓ usuario nuevo'

preparar; archivos_base
correr FALSO_ROL=postgres; caso "la API con otro rol" 1 $?
dice '^FALLÓ API: /health'

preparar; archivos_base
correr FALSO_AUTH=42703; caso "el esquema auth no coincide" 1 $?
dice '^FALLÓ paso auth'
dice '^código de Postgres: 42703$'
espera "detiene su pila" 1 "$(paradas)"

preparar; archivos_base
correr FALSO_AUTH="persona@secreta.test"; caso "un error sin código" 1 $?
dice '^FALLÓ paso auth'
no_dice 'código de Postgres'

# ── Archivos ──────────────────────────────────────────────────────────────
preparar; archivos_base
objeto 3 "rescatado.jpg" "$NUEVO" "rescatado"
: > "$tmp/marca"; mkdir -p "$C/archivos/evidencias/pendientes"
cp "$tmp/marca" "$C/archivos/evidencias/pendientes/$(uuid 3)-$NUEVO"
paquete "rezagados/$(uuid 3)-$NUEVO.tar.age" "rescatado.jpg" "rescatado"
correr; caso "solo en rezagados" 0 $?
espera "lo de rezagados se restaura" rescatado "$(contenido evidencias/rescatado.jpg)"
dice '^ok archivos: 3 de 3'
dice '^ok pendientes'

preparar; archivos_base
paquete "rezagados/$(uuid 1)-$VIEJO.tar.age" "a/uno.jpg" "uno-vieja"
correr; caso "un rezagado viejo" 0 $?
espera "no pisa la versión nueva" uno-version-final "$(contenido evidencias/a/uno.jpg)"

preparar; archivos_base
objeto 3 "perdido.jpg" "$NUEVO" "perdido"
mkdir -p "$C/archivos/evidencias/pendientes"
: > "$C/archivos/evidencias/pendientes/$(uuid 3)-$NUEVO"
# Una marca de una versión que ya no es la del volcado no cuenta.
: > "$C/archivos/evidencias/pendientes/$(uuid 2)-$NUEVO"
correr; caso "un archivo pendiente" 1 $?
dice '^FALLÓ pendientes: 1 '
dice '^FALLÓ archivos: 2 de 3'

preparar; archivos_base
objeto 3 "corto.jpg" "$NUEVO" "0123456789"
paquete "$NUEVO-1.tar.age" "corto.jpg" "0123"
correr; caso "tamaño distinto" 1 $?
dice '^FALLÓ archivos: .*otro tamaño 1'

preparar; archivos_base
correr FALSO_SUBIDA=500; caso "no sube" 1 $?
dice '^FALLÓ archivos'

preparar; archivos_base; : > "$F/objetos"
correr; caso "paquetes sin objetos en el volcado" 1 $?
dice '^FALLÓ archivos: la copia trae paquetes'

preparar; objeto 1 "a/uno.jpg" "$NUEVO" "x"
correr; caso "sin copia de archivos" 1 $?
dice '^FALLÓ archivos: sin archivos'

preparar; objeto 1 "a/uno.jpg" "$NUEVO" "x"
correr -- --solo-base; caso "solo base" 0 $?
dice '^ok archivos: sin archivos'
grep -q '/storage/v1/' "$F/log" && fallar "--solo-base tocó Storage"

# ── Fallos a mitad ────────────────────────────────────────────────────────
preparar; archivos_base
correr FALSO_RESTORE=1; caso "falla pg_restore" 1 $?
dice '^FALLÓ paso base'
dice '^Tiempo total'
espera "tras el fallo detiene la pila" 1 "$(paradas)"

preparar; archivos_base
correr FALSO_START=1; caso "no arranca la pila" 1 $?
espera "limpia un arranque a medias" 1 "$(paradas)"

preparar; archivos_base
echo "llave mala" > "$tmp/llave"
correr; caso "llave que no abre" 1 $?
dice '^FALLÓ paso descifrar'
grep -q '^supabase ' "$F/log" && fallar "levantó la pila sin poder descifrar"

preparar; archivos_base
correr FALSO_EXISTE=abc123; caso "ya hay una pila con ese nombre" 1 $?
espera "no detiene lo que no levantó" 0 "$(paradas)"

# ── Rechazos: antes de cualquier llamada ──────────────────────────────────
rechazo() { # descripcion rc ...
  local nombre="$1" rc="$2"
  shift 2
  preparar; archivos_base
  correr "$@"; caso "$nombre" "$rc" $?
  espera "$nombre: llamadas" 0 "$(wc -l < "$F/log" | tr -d ' ')"
}
rechazo "URL remota en el entorno" 3 URL_BASE=postgresql://u:p@db.abc.supabase.co:5432/postgres
rechazo "URL remota en otra variable" 3 SUPABASE_URL=https://abc.supabase.co
rechazo "Docker remoto" 3 DOCKER_HOST=tcp://10.0.0.5:2375
rechazo "usuario que disfraza el host" 3 SUPABASE_URL=http://localhost:1@remoto.test
rechazo "URL remota en un argumento" 3 -- https://api.remota.test
rechazo "la palabra prod en un argumento" 3 -- --prod
rechazo "la palabra prod en el ambiente" 3 AMBIENTE=prod
rechazo "argumento desconocido" 2 -- --otra-cosa

preparar; archivos_base
correr SUPABASE_URL=http://127.0.0.1:55321 DOCKER_HOST=unix:///var/run/docker.sock; caso "URL locales se aceptan" 0 $?

preparar; archivos_base
: > "$F/log"
env -i HOME="$HOME" PATH="$tmp/bin:$PATH" TMPDIR="$tmp/temporal" F="$F" bash "$S" "$PWD/scripts" "$tmp/llave" \
  > "$tmp/out" 2>&1
caso "carpeta dentro del repo" 2 $?
env -i HOME="$HOME" PATH="$tmp/bin:$PATH" TMPDIR="$tmp/temporal" F="$F" bash "$S" "$C" "$PWD/justfile" \
  > "$tmp/out" 2>&1
caso "llave dentro del repo" 2 $?
espera "dentro del repo: llamadas" 0 "$(wc -l < "$F/log" | tr -d ' ')"

if [ "$fallos" -ne 0 ]; then
  echo "restaurar-ensayo: ${fallos} FALLÓ en ${total} casos"
  exit 1
fi
echo "restaurar-ensayo: OK (${total} casos)"
