#!/usr/bin/env bash
# Restaura en una base aparte una copia hecha por respaldo/respaldar.sh y dice si sirvió (ADR-039, D-19).
# Uso: ./scripts/restaurar-ensayo.sh <carpeta con las copias> <llave privada age> [--sin-api] [--solo-base]
#
# La carpeta lleva lo que escribe la copia (`base/diaria`, `base/mensual` y `archivos/`). Ella y la llave van fuera del
# repositorio. Levanta una pila de Supabase propia (`lucg-restauracion`, puertos 5732x), restaura la base más reciente,
# sube los archivos por la API de Storage, comprueba y la borra entera. No toca ninguna otra base.
#
# Variables: E2E_USER_ADMIN y E2E_PASS_ADMIN, un usuario de prueba que esté en la copia, para probar el ingreso.
# Salida: solo conteos y tiempos. Códigos: 0 todo en ok, 1 falló un paso o una comprobación, 2 uso, 3 destino no
# permitido (una URL que no es de esta máquina, o «prod»).
set -euo pipefail
umask 077

PROYECTO=lucg-restauracion
BD="supabase_db_$PROYECTO"
PUERTO_SOMBRA=57320
PUERTO_SUPABASE=57321
PUERTO_BASE=57322
PUERTO_API=57800
SUPA="http://127.0.0.1:$PUERTO_SUPABASE"
API="http://127.0.0.1:$PUERTO_API/api/v1"
TAB=$'\t'
RAIZ=$(cd -P "$(dirname "$0")/.." && pwd)

uso() { echo "uso: $0 <carpeta con las copias> <llave privada age> [--sin-api] [--solo-base]" >&2; exit 2; }
prohibido() { echo "destino no permitido: $1" >&2; exit 3; }
minusculas() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; }

# ── Destinos (antes de cualquier llamada) ───────────────────────────────────
dice_prod() { minusculas "$1" | grep -Eq '(^|[^a-z])prod(uction|uccion)?([^a-z]|$)'; }
revisar_url() { # valor origen
  local resto host
  case "$1" in *://*) ;; *) return 0 ;; esac
  if dice_prod "$1"; then prohibido "$2 dice «prod»"; fi
  resto=$1
  # Un valor puede llevar varias URL separadas por comas o espacios: se miran todas.
  while [[ "$resto" == *://* ]]; do
    resto=${resto#*://}
    host=${resto%%[/?#, ]*}
    host=$(minusculas "${host##*@}")
    case "$host" in
      \[*) host=${host%%]*}] ;;
      *) host=${host%%:*} ;;
    esac
    case "$host" in
      "" | localhost | 127.0.0.1 | "[::1]" | host.docker.internal) ;;
      *) prohibido "$2 trae una URL que no es de esta máquina" ;;
    esac
  done
}
for arg in "$@"; do
  if dice_prod "$arg"; then prohibido "un argumento dice «prod»"; fi
  revisar_url "$arg" "un argumento"
done
for nombre in $(compgen -e); do
  case "$nombre" in
    # Configuración de git, GitHub y npm: ninguna herramienta de este script la usa para conectarse.
    GIT_* | GITHUB_* | npm_*) ;;
    AMBIENTE | APP_ENV | ENTORNO) if dice_prod "${!nombre}"; then prohibido "$nombre dice «prod»"; fi ;;
    *) revisar_url "${!nombre}" "$nombre" ;;
  esac
done

# ── Argumentos ──────────────────────────────────────────────────────────────
[ "$#" -ge 2 ] || uso
CARPETA_ARG=$1
LLAVE_ARG=$2
shift 2
CON_API=1
SOLO_BASE=""
for arg in "$@"; do
  case "$arg" in
    --sin-api) CON_API="" ;;
    --solo-base) SOLO_BASE=1 ;;
    *) uso ;;
  esac
done
[ -d "$CARPETA_ARG" ] || { echo "no existe la carpeta de copias" >&2; exit 2; }
[ -f "$LLAVE_ARG" ] || { echo "no existe el archivo de la llave" >&2; exit 2; }
CARPETA=$(cd -P "$CARPETA_ARG" && pwd)
LLAVE="$(cd -P "$(dirname "$LLAVE_ARG")" && pwd)/$(basename "$LLAVE_ARG")"
for ruta in "$CARPETA" "$LLAVE"; do
  case "$ruta/" in "$RAIZ/"*) echo "la carpeta y la llave van fuera del repositorio" >&2; exit 2 ;; esac
done
[ ! -L "$LLAVE" ] || { echo "la llave no puede ser un enlace" >&2; exit 2; }

# ── Limpieza ────────────────────────────────────────────────────────────────
TRABAJO=""
LEVANTADA=""
API_PID=""
PASO=""
FALLOS=0
INICIO=$SECONDS
exec 9>&1

al_salir() {
  local rc=$?
  trap - EXIT
  trap '' INT TERM
  set +e
  # El bash de macOS corre esta trampa con las redirecciones del comando que falló: se recupera la salida.
  exec >&9
  if [ -n "$PASO" ]; then
    echo "FALLÓ paso $PASO"
    # psql sale con 3, que aquí significa «destino no permitido».
    rc=1
    CODIGO_SQL=$(codigo_sql)
    if [ -n "$CODIGO_SQL" ]; then echo "código de Postgres: $CODIGO_SQL"; fi
  fi
  if [ -n "$API_PID" ]; then
    kill "$API_PID" 2>/dev/null
    wait "$API_PID" 2>/dev/null
  fi
  # Solo la pila que levantó esta corrida, por su project_id y con sus volúmenes.
  if [ -n "$LEVANTADA" ]; then
    if ! supabase stop --project-id "$PROYECTO" --no-backup >/dev/null 2>&1; then
      echo "FALLÓ no se pudo borrar la pila: supabase stop --project-id $PROYECTO --no-backup"
      rc=1
    fi
  fi
  if [ -n "$TRABAJO" ]; then rm -rf "$TRABAJO"; fi
  echo "Tiempo total: $((SECONDS - INICIO)) s"
  exit "$rc"
}
trap al_salir EXIT
trap 'exit 1' INT TERM

TRABAJO=$(mktemp -d "${TMPDIR:-/tmp}/restaurar.XXXXXX")
case "$(cd -P "$TRABAJO" && pwd)/" in "$RAIZ/"*) echo "TMPDIR está dentro del repositorio" >&2; exit 2 ;; esac

ok() { echo "ok $1"; }
no() { echo "FALLÓ $1"; FALLOS=$((FALLOS + 1)); }
paso() { # nombre funcion
  local desde=$SECONDS
  PASO=$1
  "$2"
  echo "paso $1: $((SECONDS - desde)) s"
  PASO=""
}

# La salida de las herramientas no se muestra: los errores de Postgres traen filas y la pila imprime sus claves.
en_bd() { docker exec -i "$BD" "$@"; }
sql() { en_bd psql -X -q -At -F "$TAB" -v ON_ERROR_STOP=1 -U postgres -d postgres -c "$1" </dev/null 2>/dev/null; }
# Con `VERBOSITY=sqlstate` Postgres solo da el código del error, sin filas ni nombres.
sql_entrada() {
  en_bd psql -X -q -v ON_ERROR_STOP=1 -v VERBOSITY=sqlstate -1 -U postgres -d postgres >/dev/null 2>"$TRABAJO/error"
}
codigo_sql() { sed -nE 's/.*(ERROR|FATAL): +([0-9A-Z]{5})$/\2/p' "$TRABAJO/error" 2>/dev/null | head -n 1; }
codigo_de() { curl -s --noproxy '*' --max-time 60 -o "$1" -w '%{http_code}' "${@:2}" </dev/null 2>/dev/null || true; }
campo() { sed -n "s/.*\"$1\":\"\([^\"]*\)\".*/\1/p" "$2" | head -n 1; }
aleatorio() { od -An -N18 -tx1 /dev/urandom | tr -d ' \n'; }
puerto_ocupado() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

# ── Pasos ───────────────────────────────────────────────────────────────────
descifrar() {
  local f ultimo="" nombre=""
  for f in "$CARPETA"/base/diaria/*.dump.age "$CARPETA"/base/mensual/*.dump.age; do
    [ -f "$f" ] || continue
    if [[ "$(basename "$f")" > "$nombre" ]]; then
      nombre=$(basename "$f")
      ultimo=$f
    fi
  done
  [ -n "$ultimo" ] || { echo "no hay copias de la base en base/diaria ni base/mensual"; return 1; }
  echo "copia de la base: $nombre"
  age -d -i "$LLAVE" -o "$TRABAJO/base.dump" "$ultimo" </dev/null 2>/dev/null
}

levantar() {
  local p
  if [ -n "$(docker ps -aq --filter "label=com.supabase.cli.project=$PROYECTO")" ] ||
    [ -n "$(docker volume ls -q --filter "label=com.supabase.cli.project=$PROYECTO")" ]; then
    echo "ya hay una pila $PROYECTO: bórrala con supabase stop --project-id $PROYECTO --no-backup"
    return 1
  fi
  for p in $PUERTO_SOMBRA $PUERTO_SUPABASE $PUERTO_BASE $PUERTO_API; do
    if puerto_ocupado "$p"; then echo "el puerto $p está ocupado"; return 1; fi
  done
  mkdir -p "$TRABAJO/pila/supabase"
  cat >"$TRABAJO/pila/supabase/config.toml" <<CONFIG
project_id = "$PROYECTO"
[api]
port = $PUERTO_SUPABASE
[db]
port = $PUERTO_BASE
shadow_port = $PUERTO_SOMBRA
major_version = 17
[db.seed]
enabled = false
[db.pooler]
enabled = false
[realtime]
enabled = false
[studio]
enabled = false
[local_smtp]
enabled = false
[edge_runtime]
enabled = false
[analytics]
enabled = false
[storage]
file_size_limit = "50MiB"
[auth]
site_url = "http://127.0.0.1:3000"
CONFIG
  LEVANTADA=1
  supabase start --workdir "$TRABAJO/pila" >/dev/null 2>&1 || return 1
  supabase status -o env --workdir "$TRABAJO/pila" >"$TRABAJO/estado" 2>/dev/null || return 1
  local anon servicio
  anon=$(sed -n 's/^ANON_KEY="\(.*\)"$/\1/p' "$TRABAJO/estado")
  servicio=$(sed -n 's/^SERVICE_ROLE_KEY="\(.*\)"$/\1/p' "$TRABAJO/estado")
  [ -n "$anon" ] && [ -n "$servicio" ] || return 1
  # Las claves van a `curl` por archivo, nunca en los argumentos.
  printf 'apikey: %s\n' "$anon" >"$TRABAJO/cab.anon"
  printf 'apikey: %s\nAuthorization: Bearer %s\n' "$servicio" "$servicio" >"$TRABAJO/cab.servicio"
  CLAVE_SERVICIO=$servicio
}

volcado_datos() { # salida esquema...
  local salida=$1
  shift
  en_bd pg_restore -f - --data-only "$@" /tmp/base.dump </dev/null >"$salida" 2>/dev/null
}
contar_copy() { # sql de datos -> «tabla filas»
  awk -v OFS='\t' '/^COPY / { t = $2; n = 0; dentro = 1; next }
    dentro && $0 == "\\." { print t, n; dentro = 0; next }
    dentro { n++ }' "$1"
}

restaurar_base() {
  en_bd sh -c 'umask 077; cat > /tmp/base.dump' <"$TRABAJO/base.dump"
  # `pg_restore -n` no crea los esquemas, ni los roles, ni las extensiones.
  sql_entrada <<SQL
do \$\$ begin
  if not exists (select 1 from pg_roles where rolname = 'lucg_api') then create role lucg_api login nobypassrls; end if;
end \$\$;
create extension if not exists pgcrypto with schema extensions;
create extension if not exists pg_trgm with schema public;
create extension if not exists btree_gist with schema extensions;
create schema if not exists app;
create schema if not exists supabase_migrations;
SQL
  # El rol de las copias, tal como lo deja su migración (es idempotente).
  sql_entrada <"$RAIZ"/supabase/migrations/*_0033_rol_respaldo.sql
  en_bd pg_restore -l -n app -n public -n supabase_migrations /tmp/base.dump </dev/null 2>/dev/null >"$TRABAJO/toda"
  # Los permisos por defecto de `supabase_admin` detienen la restauración: `postgres` no puede cambiarlos.
  grep -v 'DEFAULT ACL.* supabase_admin' "$TRABAJO/toda" >"$TRABAJO/lista"
  en_bd sh -c 'cat > /tmp/lista' <"$TRABAJO/lista"
  en_bd pg_restore -U postgres -d postgres --no-owner --exit-on-error --single-transaction -L /tmp/lista \
    /tmp/base.dump </dev/null >/dev/null 2>&1
}

restaurar_auth() {
  { echo "set session_replication_role = replica;"; en_bd pg_restore -f - --data-only -n auth -t users -t identities \
    /tmp/base.dump </dev/null 2>/dev/null; } | sql_entrada
}

permisos_y_trigger() {
  sql_entrada <<<"grant usage on schema app to lucg_api;"
  # La sentencia sale de la migración 0011: el trigger vive en `auth.users`, fuera de lo que restaura `pg_restore`.
  sed -n '/^drop trigger if exists t_sincronizar_usuario/,/execute function app.sincronizar_usuario();/p' \
    "$RAIZ"/supabase/migrations/*_0011_roles_y_rls.sql >"$TRABAJO/trigger.sql"
  [ -s "$TRABAJO/trigger.sql" ] || return 1
  sql_entrada <"$TRABAJO/trigger.sql"
}

# La lista de buckets y objetos del volcado, en tablas aparte: en `storage.objects` no se inserta.
leer_storage() {
  volcado_datos "$TRABAJO/storage.sql" -n storage -t buckets -t objects
  {
    echo "create schema ensayo;"
    echo "create table ensayo.buckets (like storage.buckets including defaults);"
    echo "create table ensayo.objects (like storage.objects including defaults);"
    sed 's/^COPY storage\./COPY ensayo./' "$TRABAJO/storage.sql"
  } | sql_entrada
  sql "/*objetos*/ select o.id, to_char(coalesce(o.updated_at, o.created_at, 'epoch') at time zone 'utc', \
'YYYYMMDD\"T\"HH24MISS.US\"Z\"'), coalesce((o.metadata->>'size')::bigint, -1), \
coalesce(o.metadata->>'mimetype', 'application/octet-stream'), o.bucket_id, o.name from ensayo.objects o" \
    >"$TRABAJO/objetos"
}

codificar() { # ruta -> ruta para una URL
  local LC_ALL=C s=$1 i c n salida=""
  for ((i = 0; i < ${#s}; i++)); do
    c=${s:i:1}
    case "$c" in
      [a-zA-Z0-9._~/-]) salida+=$c ;;
      *)
        printf -v n '%d' "'$c"
        printf -v c '%%%02X' $((n & 255))
        salida+=$c
        ;;
    esac
  done
  printf '%s' "$salida"
}

extraer() { # paquete
  age -d -i "$LLAVE" -o "$TRABAJO/paquete.tar" "$1" </dev/null 2>/dev/null || return 1
  tar -xf "$TRABAJO/paquete.tar" -C "$TRABAJO/lote" 2>/dev/null || return 1
  rm -f "$TRABAJO/paquete.tar"
}

subir_archivos() {
  local bucket clase f nombre id cambiado bytes tipo ruta codigo fallidas=0
  sql "/*buckets*/ select json_build_object('id', id, 'name', name, 'public', public, 'file_size_limit', \
file_size_limit, 'allowed_mime_types', allowed_mime_types) from ensayo.buckets" >"$TRABAJO/buckets"
  while IFS= read -r bucket; do
    printf '%s' "$bucket" >"$TRABAJO/bucket.json"
    codigo=$(codigo_de /dev/null -X POST -H "@$TRABAJO/cab.servicio" -H "Content-Type: application/json" \
      --data-binary "@$TRABAJO/bucket.json" "$SUPA/storage/v1/bucket")
    [ "$codigo" = 200 ] || { echo "no se pudo crear un bucket"; return 1; }
  done <"$TRABAJO/buckets"

  # Los paquetes de cada clase en orden (instante y número): el último gana.
  mkdir -p "$TRABAJO/lote"
  for clase in "$CARPETA"/archivos/*/; do
    [ -d "$clase" ] || continue
    while IFS= read -r nombre; do
      extraer "$clase$nombre" || return 1
    done < <(for f in "$clase"*.tar.age; do if [ -f "$f" ]; then basename "$f" .tar.age; fi; done |
      sort -t- -k1,1 -k2,2n | sed 's/$/.tar.age/')
  done
  # Después lo rescatado, solo si es la versión que dice el volcado: una más vieja no pisa la nueva.
  awk -F"$TAB" '{ print $1 "-" $2 }' "$TRABAJO/objetos" >"$TRABAJO/versiones"
  for f in "$CARPETA"/archivos/*/rezagados/*.tar.age; do
    [ -f "$f" ] || continue
    if grep -qxF "$(basename "$f" .tar.age)" "$TRABAJO/versiones"; then extraer "$f" || return 1; fi
  done

  while IFS=$TAB read -r -u3 id cambiado bytes tipo bucket ruta; do
    [ -f "$TRABAJO/lote/$bucket/$ruta" ] || continue
    codigo=$(codigo_de /dev/null -X POST -H "@$TRABAJO/cab.servicio" -H "Content-Type: $tipo" -H "x-upsert: true" \
      --data-binary "@$TRABAJO/lote/$bucket/$ruta" "$SUPA/storage/v1/object/$bucket/$(codificar "$ruta")")
    [ "$codigo" = 200 ] || fallidas=$((fallidas + 1))
  done 3<"$TRABAJO/objetos"
  rm -rf "$TRABAJO/lote"
  if [ "$fallidas" -gt 0 ]; then echo "subidas rechazadas: $fallidas"; fi
}

# ── Comprobaciones ──────────────────────────────────────────────────────────
comprobar_base() {
  local consulta="" tabla filas n tablas total migracion esperada restauradas
  volcado_datos "$TRABAJO/datos.sql" -n app -n public -n supabase_migrations
  volcado_datos "$TRABAJO/auth.sql" -n auth -t users -t identities
  { contar_copy "$TRABAJO/datos.sql"; contar_copy "$TRABAJO/auth.sql"; } >"$TRABAJO/esperadas"
  tablas=$(wc -l <"$TRABAJO/esperadas" | tr -d ' ')
  if [ "$tablas" -eq 0 ]; then
    no "filas: el volcado no trae tablas"
    return 0
  fi
  while IFS=$TAB read -r tabla filas; do
    consulta="$consulta${consulta:+ union all }select '${tabla//\'/\'\'}', count(*) from only $tabla"
  done <"$TRABAJO/esperadas"
  sql "/*filas*/ $consulta" >"$TRABAJO/restauradas" || true
  awk -F"$TAB" -v f="$TRABAJO/restauradas" '
    BEGIN { while ((getline l < f) > 0) { split(l, c, "\t"); r[c[1]] = c[2] } }
    !($1 in r) { print $1 " sin contar (volcado " $2 ")"; next }
    r[$1] != $2 { print $1 " " r[$1] " (volcado " $2 ")" }' "$TRABAJO/esperadas" >"$TRABAJO/distintas"
  total=$(awk -F"$TAB" '{ s += $2 } END { print s + 0 }' "$TRABAJO/esperadas")
  if [ -s "$TRABAJO/distintas" ]; then
    while IFS= read -r n; do no "filas: $n"; done <"$TRABAJO/distintas"
  else
    ok "filas: $tablas tablas, $total filas, iguales a las del volcado"
  fi
  for tabla in app.envios app.eventos; do
    filas=$(awk -F"$TAB" -v t="$tabla" '$1 == t { print $2 }' "$TRABAJO/esperadas")
    echo "conteo ${tabla#app.}: ${filas:-sin tabla}"
  done

  esperada=$(awk '/^COPY supabase_migrations\.schema_migrations / { d = 1; next } d && $0 == "\\." { exit }
    d { print $1 }' "$TRABAJO/datos.sql" | sort | tail -n 1)
  migracion=$(sql "/*migracion*/ select max(version) from supabase_migrations.schema_migrations" || true)
  if [ -n "$esperada" ] && [ "$migracion" = "$esperada" ]; then
    ok "última migración: $migracion"
  else
    no "última migración: ${migracion:-ninguna} (volcado ${esperada:-ninguna})"
  fi

  if [ "$(sql "/*permiso*/ select has_schema_privilege('lucg_api', 'app', 'usage')" || true)" = t ]; then
    ok "permiso: lucg_api usa el esquema app"
  else
    no "permiso: lucg_api no tiene USAGE sobre app"
  fi
  if [ "$(sql "/*trigger*/ select count(*) from pg_trigger where tgrelid = 'auth.users'::regclass \
and tgname = 't_sincronizar_usuario' and tgenabled = 'O'" || true)" = 1 ]; then
    ok "trigger: t_sincronizar_usuario en auth.users"
  else
    no "trigger: falta t_sincronizar_usuario en auth.users"
  fi
  restauradas=$(sql "/*rls*/ select count(*) || ' ' || count(*) filter (where c.relrowsecurity) from pg_class c \
join pg_namespace n on n.oid = c.relnamespace where n.nspname = 'app' and c.relkind in ('r', 'p')" || true)
  total=${restauradas%% *}
  n=${restauradas##* }
  if [ -n "$total" ] && [ "$total" != 0 ] && [ "$total" = "$n" ]; then
    ok "RLS: $n de $total tablas de app"
  else
    no "RLS: ${n:-0} de ${total:-0} tablas de app"
  fi
}

comprobar_archivos() {
  local resumen de iguales faltan distintos sobran bytes pendientes=0 f clave
  if [ -n "$SOLO_BASE" ]; then
    ok "archivos: sin archivos (--solo-base)"
    return 0
  fi
  if [ -z "$(find "$CARPETA/archivos" -name '*.tar.age' 2>/dev/null | head -n 1)" ]; then
    no "archivos: sin archivos en la carpeta de copias"
    return 0
  fi

  # Marca de pendiente de la versión que dice el volcado, sin su paquete rescatado: ese archivo no está en la copia.
  for f in "$CARPETA"/archivos/*/pendientes/*; do
    [ -f "$f" ] || continue
    clave=$(basename "$f")
    if grep -qxF "$clave" "$TRABAJO/versiones" &&
      [ ! -f "$(dirname "$(dirname "$f")")/rezagados/$clave.tar.age" ]; then
      pendientes=$((pendientes + 1))
    fi
  done
  if [ "$pendientes" -eq 0 ]; then
    ok "pendientes: ninguno"
  else
    no "pendientes: $pendientes archivos no están en la copia"
  fi

  sql "/*restaurados*/ select bucket_id || '/' || name, coalesce((metadata->>'size')::bigint, -1) \
from storage.objects" >"$TRABAJO/restaurados" || true
  resumen=$(awk -F"$TAB" -v f="$TRABAJO/restaurados" '
    BEGIN { while ((getline l < f) > 0) { split(l, c, "\t"); r[c[1]] = c[2] } }
    { n++; k = $5 "/" $6
      if (!(k in r)) faltan++
      else { if (r[k] != $3) distintos++; else { iguales++; bytes += $3 } ; delete r[k] } }
    END { for (k in r) sobran++
      printf "%d %d %d %d %d %d", n, iguales, faltan, distintos, sobran, bytes }' "$TRABAJO/objetos")
  read -r de iguales faltan distintos sobran bytes <<<"$resumen"
  if [ "$de" -eq 0 ]; then
    no "archivos: la copia trae paquetes y el volcado no trae ningún objeto"
  elif [ "$faltan$distintos$sobran" = 000 ]; then
    ok "archivos: $iguales de $de del volcado, $bytes bytes"
  else
    no "archivos: $iguales de $de del volcado (faltan $faltan, otro tamaño $distintos, sobran $sobran)"
  fi
}

comprobar_ingreso() {
  local codigo nuevo
  if [ -z "${E2E_USER_ADMIN:-}" ] || [ -z "${E2E_PASS_ADMIN:-}" ]; then
    no "ingreso: faltan E2E_USER_ADMIN y E2E_PASS_ADMIN"
  else
    E="$E2E_USER_ADMIN" P="$E2E_PASS_ADMIN" jq -n '{email: env.E, password: env.P}' >"$TRABAJO/ingreso.json"
    codigo=$(codigo_de "$TRABAJO/sesion.json" -X POST -H "@$TRABAJO/cab.anon" -H "Content-Type: application/json" \
      --data-binary "@$TRABAJO/ingreso.json" "$SUPA/auth/v1/token?grant_type=password")
    if [ "$codigo" = 200 ] && [ -n "$(campo access_token "$TRABAJO/sesion.json")" ]; then
      ok "ingreso: el usuario de prueba entra"
      printf 'Authorization: Bearer %s\n' "$(campo access_token "$TRABAJO/sesion.json")" >"$TRABAJO/cab.sesion"
    else
      no "ingreso: HTTP ${codigo:-sin respuesta}"
    fi
  fi

  # Un usuario creado después de restaurar debe quedar en app.usuarios (el trigger funciona, no solo existe).
  C="$(aleatorio)" jq -n '{email: ("ensayo-" + env.C[0:12] + "@example.test"), password: env.C, email_confirm: true,
    app_metadata: {org_tipo: "lucg", roles: ["bodega"]}}' >"$TRABAJO/nuevo.json"
  codigo=$(codigo_de "$TRABAJO/creado.json" -X POST -H "@$TRABAJO/cab.servicio" -H "Content-Type: application/json" \
    --data-binary "@$TRABAJO/nuevo.json" "$SUPA/auth/v1/admin/users")
  nuevo=$(campo id "$TRABAJO/creado.json" 2>/dev/null || true)
  if [[ "$nuevo" =~ ^[0-9a-f-]{36}$ ]] &&
    [ "$(sql "/*usuario*/ select count(*) from app.usuarios where id = '$nuevo'" || true)" = 1 ]; then
    ok "usuario nuevo: queda en app.usuarios"
  else
    no "usuario nuevo: no queda en app.usuarios (HTTP ${codigo:-sin respuesta})"
  fi
}

comprobar_api() {
  local contrasena i cuenta codigo=""
  if [ -z "$CON_API" ]; then
    ok "API: omitida (--sin-api)"
    return 0
  fi
  contrasena=$(aleatorio)
  sql_entrada <<<"alter role lucg_api password '$contrasena';"
  # La API de esta rama contra lo restaurado, sin Sentry ni correo.
  (
    cd "$RAIZ/apps/api"
    export APP_ENV=local SENTRY_DSN="" CORREO_PROVEEDOR=desactivado RESEND_API_KEY="" \
      DATABASE_URL="postgresql+psycopg://lucg_api:$contrasena@127.0.0.1:$PUERTO_BASE/postgres" \
      SUPABASE_URL="$SUPA" SUPABASE_JWKS_URL="$SUPA/auth/v1/.well-known/jwks.json" \
      SUPABASE_JWT_AUDIENCE=authenticated SUPABASE_SERVICE_KEY="$CLAVE_SERVICIO"
    exec uv run --frozen uvicorn app.main:app --host 127.0.0.1 --port "$PUERTO_API"
  ) >/dev/null 2>&1 9>&- &
  API_PID=$!
  for ((i = 0; i < 60; i++)); do
    codigo=$(codigo_de "$TRABAJO/salud.json" "$API/health")
    if [ "$codigo" = 200 ]; then break; fi
    kill -0 "$API_PID" 2>/dev/null || break
    sleep 1
  done
  if [ "$codigo" = 200 ] && [ "$(campo rol_db "$TRABAJO/salud.json")" = lucg_api ]; then
    ok "API: /health responde con rol_db = lucg_api"
  else
    no "API: /health (HTTP ${codigo:-sin respuesta}, sin rol_db = lucg_api)"
  fi
  # Una lectura de verdad con la sesión del usuario restaurado.
  if [ -f "$TRABAJO/cab.sesion" ]; then
    codigo=$(codigo_de "$TRABAJO/yo.json" -H "@$TRABAJO/cab.sesion" "$API/yo")
    if [ "$codigo" = 200 ]; then ok "API: /yo lee con la sesión del usuario"; else no "API: /yo HTTP $codigo"; fi
    # Datos del negocio, con RLS: los días del cruce de una cuenta que ya tenga alguno medido. Si RLS los tapara, la API
    # respondería 200 sin días: por eso se exige que venga al menos uno.
    if ! cuenta=$(sql "/*cuenta*/ select cuenta_id from app.cruce_mediciones limit 1"); then
      no "API: no se pudo leer app.cruce_mediciones"
      return 0
    fi
    if [ -z "$cuenta" ]; then
      ok "API: cruce sin días medidos en la copia, no se lee"
      return 0
    fi
    codigo=$(codigo_de "$TRABAJO/dias.json" -H "@$TRABAJO/cab.sesion" "$API/cruce/dias?cuenta_id=$cuenta&limite=1")
    if [ "$codigo" != 200 ]; then
      no "API: /cruce/dias HTTP $codigo"
    elif [ -n "$(campo dia "$TRABAJO/dias.json")" ]; then
      ok "API: /cruce/dias lee los días de la copia"
    else
      no "API: /cruce/dias no ve los días que hay en la base"
    fi
  fi
}

CLAVE_SERVICIO=""
paso descifrar descifrar
paso pila levantar
paso base restaurar_base
paso auth restaurar_auth
paso permisos permisos_y_trigger
paso lista leer_storage
if [ -z "$SOLO_BASE" ]; then paso archivos subir_archivos; fi

# Las filas se cuentan antes de crear el usuario de prueba y de arrancar la API.
PASO=comprobaciones
comprobar_base
comprobar_archivos
comprobar_ingreso
comprobar_api
PASO=""

if [ "$FALLOS" -gt 0 ]; then
  echo "restauración: $FALLOS comprobaciones en FALLÓ"
  exit 1
fi
echo "restauración: todo en ok"
