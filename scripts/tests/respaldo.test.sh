#!/usr/bin/env bash
# Regresión de respaldo/respaldar.sh (ADR-039). Sin red: `pg_dump`, `pg_restore`, `psql`, `age`, `rclone` y `curl` falsos
# antepuestos al PATH registran cada llamada. El `rclone` falso guarda el destino en una carpeta y el `age` falso no cifra,
# para poder abrir los paquetes. Comprueba además que ni la salida ni las llamadas llevan secretos.
# Con REAL=1 corre además la imagen contra la base y el Storage locales (no corre en CI).
set -uo pipefail
cd "$(dirname "$0")/../.."
S=respaldo/respaldar.sh
URL_PRUEBA="postgresql://lucg_respaldo:contrasena-secreta@base.secreta.test:5432/postgres"
CLAVE_PRUEBA="sb_""secret_clave-de-prueba-secreta"
SUPA_PRUEBA="https://proyecto.secreto.test"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin"

cat > "$tmp/bin/pg_dump" <<'FALSO'
#!/usr/bin/env bash
echo "pg_dump $*" >> "$FALSO_LOG"
while [ $# -gt 0 ]; do
  if [ "$1" = "-f" ]; then echo "volcado" > "$2"; fi
  shift
done
exit "${FALSO_PG_DUMP:-0}"
FALSO

cat > "$tmp/bin/pg_restore" <<'FALSO'
#!/usr/bin/env bash
echo "pg_restore $1" >> "$FALSO_LOG"
exit "${FALSO_PG_RESTORE:-0}"
FALSO

cat > "$tmp/bin/age" <<'FALSO'
#!/usr/bin/env bash
salida=""; entrada=""
while [ $# -gt 0 ]; do
  case "$1" in
    -R) cp "$2" "$FALSO_LOG.destinatarios"; shift 2 ;;
    -o) salida="$2"; shift 2 ;;
    *) entrada="$1"; shift ;;
  esac
done
echo "age" >> "$FALSO_LOG"
cp "$entrada" "$salida"
FALSO

cat > "$tmp/bin/rclone" <<'FALSO'
#!/usr/bin/env bash
echo "rclone $*" >> "$FALSO_LOG"
orden="$1"; shift
args=(); lista=""
while [ $# -gt 0 ]; do
  case "$1" in
    --files-from-raw) lista="$2"; shift 2 ;;
    --retries) shift 2 ;;
    --*) shift ;;
    *) args+=("$1"); shift ;;
  esac
done
case "$orden" in
  lsf)
    [ -d "${args[0]}" ] || exit 3
    for f in "${args[0]}"/*; do [ -f "$f" ] && basename "$f"; done
    exit 0 ;;
  copyto)
    rel="${args[1]#"$FALSO_DESTINO"/}"
    if [ -n "${FALSO_SUBIDA_FALLA:-}" ] && [[ "$rel" =~ $FALSO_SUBIDA_FALLA ]]; then exit 1; fi
    echo "subir $rel" >> "$FALSO_LOG.subidas"
    mkdir -p "$(dirname "${args[1]}")" && cp "${args[0]}" "${args[1]}" ;;
  copy)
    [ "${args[0]}" = ":http:" ] || { echo "origen inesperado" >> "$FALSO_LOG.errores"; exit 1; }
    echo "$RCLONE_HTTP_URL $RCLONE_HTTP_HEADERS" >> "$FALSO_LOG.http"
    rc=0
    while IFS= read -r ruta; do
      echo "$ruta" >> "$FALSO_LOG.bajadas"
      if [ "${FALSO_CAER_EN:-}" = "$ruta" ]; then : > "$FALSO_LOG.caido"; fi
      if [ -e "$FALSO_LOG.caido" ]; then rc=1; continue; fi
      if [ "${FALSO_BORRAR:-}" = "$ruta" ]; then
        awk -F'\t' -v r="$ruta" '($2 "/" $3) != r' "$FALSO_OBJETOS" > "$FALSO_OBJETOS.n"
        mv "$FALSO_OBJETOS.n" "$FALSO_OBJETOS"
        rc=1; continue
      fi
      if [ "${FALSO_ROTO:-}" = "$ruta" ]; then rc=1; continue; fi
      bytes=$(awk -F'\t' -v r="$ruta" '($2 "/" $3) == r { print $5 }' "$FALSO_OBJETOS")
      mkdir -p "$(dirname "${args[1]}/$ruta")"
      if [ "${FALSO_CORTO:-}" = "$ruta" ]; then bytes=$((bytes - 1)); fi
      head -c "$bytes" /dev/zero > "${args[1]}/$ruta"
    done < "$lista"
    exit "$rc" ;;
  *) exit 1 ;;
esac
FALSO

# Base falsa: $FALSO_OBJETOS tiene id, bucket, nombre, instante y tamaño. Responde según la marca de cada consulta y
# aplica la condición de buckets y la ventana de una hora que trae el SQL.
cat > "$tmp/bin/psql" <<'FALSO'
#!/usr/bin/env bash
sql=""
while [ $# -gt 0 ]; do
  if [ "$1" = "-c" ]; then sql="$2"; fi
  shift
done
printf '%s\n' "$sql" >> "$FALSO_LOG.sql"
filtro=todos
case "$sql" in
  *"bucket_id not in ('evidencias', 'prueba-campo')"*) filtro=fuera ;;
  *"bucket_id in ('evidencias', 'prueba-campo')"*) filtro=dentro ;;
esac
filas() { # desde ultimo ids
  sort -t"$(printf '\t')" -k4,4 -k1,1 "$FALSO_OBJETOS" |
    awk -F'\t' -v OFS='\t' -v f="$filtro" -v d="$1" -v u="$2" -v ids="$3" '
      { e = ($2 == "evidencias" || $2 == "prueba-campo") }
      (f == "dentro" && !e) || (f == "fuera" && e) { next }
      d != "" && $4 < d { next }
      ids != "" && index(ids, "\047" $1 "\047") == 0 { next }
      { print $1, $4, $4, $5, (u == "" || $4 > u) ? 1 : 0, $2 "/" $3 }'
}
case "$sql" in
  "/*cuota*/"*) echo "${FALSO_CUOTA:-0}" ;;
  "/*lista desde="*)
    ultimo="${sql#/\*lista desde=}"; ultimo="${ultimo%%\**}"
    desde=""
    if [ -n "$ultimo" ]; then
      hora=$((10#${ultimo:9:2} - 1))
      desde="${ultimo:0:9}$(printf '%02d' "$hora")${ultimo:11}"
    fi
    filas "$desde" "$ultimo" "" ;;
  "/*pendientes*/"*)
    ids="${sql#*o.id in (}"; ids="${ids%%)*}"
    filas "" "" "$ids" ;;
  "/*existe id="*)
    id="${sql#/\*existe id=}"; id="${id%% *}"
    cambiado="${sql#*cambiado=}"; cambiado="${cambiado%%\**}"
    awk -F'\t' -v i="$id" -v c="$cambiado" '$1 == i && $4 == c { print 1 }' "$FALSO_OBJETOS" ;;
  *) exit 1 ;;
esac
FALSO

cat > "$tmp/bin/curl" <<'FALSO'
#!/usr/bin/env bash
echo "curl $*" >> "$FALSO_LOG"
url=""; datos=""; cabeceras=""
while [ $# -gt 0 ]; do
  case "$1" in
    --data-binary) datos="${2#@}"; shift 2 ;;
    -H) case "$2" in @*) cabeceras="${2#@}" ;; esac; shift 2 ;;
    http*) url="$1"; shift ;;
    *) shift ;;
  esac
done
case "$url" in
  */storage/v1/bucket)
    cp "$cabeceras" "$FALSO_LOG.cabeceras"
    if [ -e "$FALSO_LOG.caido" ]; then printf 503; else printf 200; fi ;;
  *sentry*)
    echo "$url" >> "$FALSO_LOG.sentry"
    cat "$datos" >> "$FALSO_LOG.sentry"; echo >> "$FALSO_LOG.sentry"
    exit "${FALSO_SENTRY:-0}" ;;
  *) echo "url inesperada" >> "$FALSO_LOG.errores"; exit 1 ;;
esac
FALSO
chmod +x "$tmp"/bin/*

fallos=0
total=0
fallar() { echo "FALLÓ $1"; fallos=$((fallos + 1)); }

nuevo_destino() {
  rm -rf "$tmp/destino" "$tmp"/log.*
  mkdir -p "$tmp/destino"; : > "$tmp/log.subidas"; : > "$tmp/objetos"
}
correr() {
  : > "$tmp/log"
  rm -f "$tmp/log.caido" "$tmp/log.bajadas" "$tmp/log.sentry" "$tmp/log.http" "$tmp/log.sql" "$tmp/log.cabeceras"
  env PATH="$tmp/bin:$PATH" FALSO_LOG="$tmp/log" FALSO_DESTINO="$tmp/destino" FALSO_OBJETOS="$tmp/objetos" \
    URL_BASE="$URL_PRUEBA" SUPABASE_URL="$SUPA_PRUEBA" SUPABASE_SERVICE_KEY="$CLAVE_PRUEBA" DESTINO="$tmp/destino" \
    AGE_DESTINATARIOS="age1uno,age1dos" AMBIENTE=local COPIAR_ARCHIVOS=0 \
    "$@" bash "$S" > "$tmp/out" 2>&1
}

caso() { # descripcion rc_esperado rc_obtenido
  total=$((total + 1))
  if grep -qF -e "$URL_PRUEBA" -e "contrasena-secreta" -e "base.secreta.test" -e "$CLAVE_PRUEBA" -e "clave-jwt" \
    -e "proyecto.secreto" -e "llavedsn" "$tmp/out"; then
    fallar "la salida contiene la URL, la clave o el DSN: $1"
  fi
  if grep -E '^(rclone|curl) ' "$tmp/log" | grep -qF -e "$CLAVE_PRUEBA" -e "clave-jwt" -e "contrasena-secreta"; then
    fallar "una llamada lleva un secreto en sus argumentos: $1"
  fi
  if [ -e "$tmp/log.errores" ]; then fallar "llamada inesperada: $1"; rm -f "$tmp/log.errores"; fi
  if [ "$3" != "$2" ]; then fallar "rc=$3 (esperado $2): $1"; sed 's/^/    /' "$tmp/out"; fi
}
subidas() { grep -c "^subir $1" "$tmp/log.subidas"; }
espera() { [ "$2" = "$3" ] || fallar "$1: $3 (esperado $2)"; }

# ── Base ──────────────────────────────────────────────────────────────────
nuevo_destino
correr env; caso "primera corrida" 0 $?
espera "diaria en la primera corrida" 1 "$(subidas base/diaria/)"
espera "mensual en la primera corrida del mes" 1 "$(subidas base/mensual/)"
grep -qE '^subir base/diaria/[0-9]{8}T[0-9]{6}Z\.dump\.age$' "$tmp/log.subidas" || fallar "nombre de la copia diaria"
[ "$(tr '\n' ' ' < "$tmp/log.destinatarios")" = "age1dos age1uno " ] || fallar "no cifra para los dos destinatarios"
for n in app public supabase_migrations auth storage; do
  grep -q -- "-n $n " "$tmp/log" || fallar "el volcado no incluye el esquema $n"
done
grep -q '^pg_dump -Fc' "$tmp/log" || fallar "el volcado no es -Fc"
grep -q '^pg_restore -l' "$tmp/log" || fallar "no comprueba que el volcado se puede leer"

: > "$tmp/log.subidas"
correr env; caso "segunda corrida del mes" 0 $?
espera "segunda corrida: diaria" 1 "$(subidas base/diaria/)"
espera "segunda corrida: mensual" 0 "$(subidas base/mensual/)"

nuevo_destino
correr env FALSO_PG_DUMP=1; caso "volcado fallido" 1 $?
espera "volcado fallido: subidas" 0 "$(subidas '')"

nuevo_destino
correr env FALSO_PG_RESTORE=1; caso "volcado ilegible" 1 $?
espera "volcado ilegible: subidas" 0 "$(subidas '')"

nuevo_destino
printf '%s\t%s\t%s\t%s\t%s\n' 00000000-0000-0000-0000-000000000001 evidencias a 20261226T080000.000001Z 10 > "$tmp/objetos"
correr env FALSO_PG_DUMP=1 COPIAR_ARCHIVOS=1; caso "falla la base y los archivos se copian igual" 1 $?
espera "base fallida: archivos" 1 "$(subidas archivos/evidencias/)"

nuevo_destino
correr env COPIAR_BASE=0 COPIAR_ARCHIVOS=1; caso "solo archivos" 0 $?
grep -q '^pg_dump' "$tmp/log" && fallar "COPIAR_BASE=0 llamó a pg_dump"
espera "COPIAR_BASE=0: copias de la base" 0 "$(subidas base/)"

nuevo_destino
correr env; caso "solo base" 0 $?
espera "COPIAR_ARCHIVOS=0: copias de archivos" 0 "$(subidas archivos/)"

# ── Configuración ─────────────────────────────────────────────────────────
nuevo_destino
correr env AGE_DESTINATARIOS=age1uno; caso "un solo destinatario" 2 $?
correr env AGE_DESTINATARIOS="age1uno, age1uno"; caso "dos veces el mismo destinatario" 2 $?
correr env COPIAR_BASE=0 COPIAR_ARCHIVOS=0; caso "los dos interruptores apagados" 2 $?
correr env COPIAR_BASE=si; caso "interruptor que no es 0 ni 1" 2 $?
correr env -u DESTINO; caso "sin DESTINO" 2 $?
correr env -u URL_BASE; caso "sin URL_BASE" 2 $?
correr env AMBIENTE=otro; caso "ambiente desconocido" 2 $?
correr env LOTE_MB=0; caso "lote 0" 2 $?
espera "configuración inválida: subidas" 0 "$(subidas '')"

# ── Archivos ──────────────────────────────────────────────────────────────
uuid() { printf '00000000-0000-0000-0000-%012d' "$1"; }
hora() { printf '20261226T%s0000.000001Z' "$1"; }
objeto() { # n bucket hora [bytes]
  printf '%s\t%s\t%s\t%s\t%s\n' "$(uuid "$1")" "$2" "archivo-$1" "$(hora "$3")" "${4:-100}" >> "$tmp/objetos"
}
archivos() { correr env COPIAR_BASE=0 COPIAR_ARCHIVOS=1 "$@"; }
# Nombres dentro de todos los paquetes de una clase (con sus rezagados).
contenido() {
  local f
  find "$tmp/destino/archivos/$1" -name '*.tar.age' 2>/dev/null | while read -r f; do tar -tf "$f"; done | sort
}
unicos() { contenido "$1" | sort -u | tr '\n' ' '; }
marcas() { ls "$tmp/destino/archivos/$1/pendientes" 2>/dev/null | wc -l | tr -d ' '; }

nuevo_destino
objeto 1 evidencias 08; objeto 2 prueba-campo 09; objeto 3 importaciones 08; objeto 4 un-bucket-nuevo 09
archivos; caso "primera copia de archivos" 0 $?
espera "clase evidencias" "evidencias/archivo-1 prueba-campo/archivo-2 " "$(unicos evidencias)"
espera "un bucket desconocido va a documentos" "importaciones/archivo-3 un-bucket-nuevo/archivo-4 " "$(unicos documentos)"
grep -qE "^subir archivos/evidencias/$(hora 09)-1\.tar\.age$" "$tmp/log.subidas" || fallar "nombre del paquete"

: > "$tmp/log.subidas"
archivos; caso "segunda copia sin cambios" 0 $?
espera "sin nada nuevo no sube nada" 0 "$(subidas archivos/)"

: > "$tmp/log.subidas"
objeto 5 evidencias 11
archivos; caso "un archivo nuevo" 0 $?
espera "sube solo un paquete" 1 "$(subidas archivos/)"
contenido evidencias | grep -qx evidencias/archivo-5 || fallar "el archivo nuevo no quedó copiado"

# Falla el lote 2 de 3.
nuevo_destino
objeto 1 evidencias 08 700000; objeto 2 evidencias 10 700000; objeto 3 evidencias 12 700000; objeto 4 actas 08
archivos LOTE_MB=1 FALSO_SUBIDA_FALLA="evidencias/$(hora 10)"; caso "falla el lote 2 de 3" 1 $?
espera "solo subió el lote 1" 1 "$(subidas archivos/evidencias/)"
grep -qF "evidencias/$(hora 12)" "$tmp/log.subidas" && fallar "subió el lote 3 después de fallar el 2"
espera "la otra clase se copia igual" 1 "$(subidas archivos/documentos/)"
archivos LOTE_MB=1; caso "corrida siguiente al fallo" 0 $?
grep -qF "lista desde=$(hora 08)" "$tmp/log.sql" || fallar "no volvió a pedir desde el último paquete"
espera "no falta ningún objeto" "evidencias/archivo-1 evidencias/archivo-2 evidencias/archivo-3 " "$(unicos evidencias)"
espera "no pisa el paquete anterior" 2 "$(ls "$tmp/destino/archivos/evidencias" | grep -c "^$(hora 08)")"

# Dos objetos del mismo instante no se separan en lotes.
nuevo_destino
objeto 1 evidencias 08 700000; objeto 2 evidencias 08 700000
archivos LOTE_MB=1; caso "mismo instante" 0 $?
espera "un solo paquete para el mismo instante" 1 "$(subidas archivos/evidencias/)"

# Un archivo que nunca baja.
DSN=https://llavedsn@o1.ingest.sentry.test/42
nuevo_destino
objeto 1 evidencias 08; objeto 2 evidencias 09; objeto 3 evidencias 10
archivos FALSO_ROTO=evidencias/archivo-2 SENTRY_DSN="$DSN"; caso "un archivo que no baja" 1 $?
espera "sus vecinos se copian" "evidencias/archivo-1 evidencias/archivo-3 " "$(unicos evidencias)"
espera "queda la marca" 1 "$(marcas evidencias)"
[ -e "$tmp/destino/archivos/evidencias/pendientes/$(uuid 2)-$(hora 09)" ] || fallar "nombre de la marca"
espera "tres intentos" 3 "$(grep -c '^evidencias/archivo-2$' "$tmp/log.bajadas")"
head -n 1 "$tmp/log.subidas" | grep -q '/pendientes/' || fallar "el paquete subió antes que la marca"
grep -qF "quedan 1 sin copiar" "$tmp/out" || fallar "no dice cuántos quedan"
grep -qF "quedan 1 archivos sin copiar" "$tmp/log.sentry" || fallar "el aviso no dice cuántos quedan"
grep -qF "archivo-" "$tmp/log.sentry" "$tmp/out" && fallar "el aviso o la salida llevan nombres"

: > "$tmp/log.subidas"
archivos FALSO_ROTO=evidencias/archivo-2; caso "sigue sin bajar" 1 $?
espera "lo pendiente se intenta primero" evidencias/archivo-2 "$(head -n 1 "$tmp/log.bajadas")"
espera "sin paquetes nuevos" 0 "$(subidas archivos/)"
grep -qF "quedan 1 sin copiar" "$tmp/out" || fallar "dejó de contar el pendiente"

objeto 4 evidencias 11
archivos FALSO_ROTO=evidencias/archivo-2; caso "lo marcado no vuelve por la lista normal" 1 $?
espera "lo marcado se intenta solo como pendiente" 3 "$(grep -c '^evidencias/archivo-2$' "$tmp/log.bajadas")"
contenido evidencias | grep -qx evidencias/archivo-4 || fallar "un pendiente frenó lo nuevo"

archivos; caso "por fin baja" 0 $?
grep -qx "subir archivos/evidencias/rezagados/$(uuid 2)-$(hora 09).tar.age" "$tmp/log.subidas" || fallar "no subió a rezagados"
: > "$tmp/log.subidas"
archivos; caso "ya no está pendiente" 0 $?
espera "no vuelve a subirlo" 0 "$(subidas archivos/)"

# El objeto rescatado cambia y vuelve a fallar: cuenta otra vez.
awk -F'\t' -v OFS='\t' -v i="$(uuid 2)" -v h="$(hora 12)" '$1 == i { $4 = h } 1' "$tmp/objetos" > "$tmp/objetos.n"
mv "$tmp/objetos.n" "$tmp/objetos"
archivos FALSO_ROTO=evidencias/archivo-2; caso "el rescatado cambia y falla" 1 $?
grep -qF "quedan 1 sin copiar" "$tmp/out" || fallar "la versión nueva no cuenta como pendiente"
[ -e "$tmp/destino/archivos/evidencias/pendientes/$(uuid 2)-$(hora 12)" ] || fallar "la versión nueva no dejó su marca"

# Storage caído a mitad de un lote.
nuevo_destino
objeto 1 evidencias 08; objeto 2 evidencias 09; objeto 3 evidencias 10
archivos FALSO_CAER_EN=evidencias/archivo-2; caso "Storage caído" 1 $?
espera "Storage caído: sin marcas" 0 "$(marcas evidencias)"
espera "Storage caído: sin paquetes" 0 "$(subidas archivos/evidencias/)"
grep -q "evidencias: falló, la clase se detiene" "$tmp/out" || fallar "no dice que la clase se detuvo"

nuevo_destino
objeto 1 evidencias 08; objeto 2 evidencias 09
archivos FALSO_ROTO=evidencias/archivo-2 FALSO_SUBIDA_FALLA=pendientes; caso "no sube la marca" 1 $?
espera "sin marca tampoco sube el lote" 0 "$(subidas archivos/evidencias/)"

nuevo_destino
objeto 1 evidencias 08; objeto 2 evidencias 09
archivos FALSO_CORTO=evidencias/archivo-2; caso "un archivo que llega cortado" 1 $?
espera "lo cortado no se copia" "evidencias/archivo-1 " "$(unicos evidencias)"
espera "lo cortado queda marcado" 1 "$(marcas evidencias)"

nuevo_destino
objeto 1 evidencias 08; objeto 2 evidencias 09; objeto 3 evidencias 10
archivos FALSO_BORRAR=evidencias/archivo-2; caso "borrado entre la lista y la bajada" 0 $?
grep -q "evidencias: lista, 1 paquetes, .* 1 borrados" "$tmp/out" || fallar "no cuenta el borrado"
espera "borrado: sin marcas" 0 "$(marcas evidencias)"
espera "borrado: copia los demás" "evidencias/archivo-1 evidencias/archivo-3 " "$(unicos evidencias)"

# ── Solo lectura y claves ─────────────────────────────────────────────────
nuevo_destino
objeto 1 evidencias 08
archivos FALSO_ROTO=evidencias/archivo-1; caso "clave nueva" 1 $?
espera "clave nueva: solo apikey" "apikey: $CLAVE_PRUEBA" "$(cat "$tmp/log.cabeceras")"
grep -qF "Authorization" "$tmp/log.http" && fallar "una sb_secret_ fue en Authorization"
grep -qF "$SUPA_PRUEBA/storage/v1/object/authenticated " "$tmp/log.http" || fallar "URL de descarga"
grep -E '^curl .*(-X|--data|-T |-F )' "$tmp/log" && fallar "petición a Supabase que no es de lectura"
grep -qiE '(insert|update|delete|truncate|alter|drop) ' "$tmp/log.sql" && fallar "consulta que escribe"

nuevo_destino
objeto 1 evidencias 08
archivos SUPABASE_SERVICE_KEY=clave-jwt FALSO_ROTO=evidencias/archivo-1; caso "clave JWT" 1 $?
grep -qx "Authorization: Bearer clave-jwt" "$tmp/log.cabeceras" || fallar "la JWT no va en Authorization"
grep -qF "apikey,clave-jwt,Authorization,Bearer clave-jwt" "$tmp/log.http" || fallar "cabeceras de descarga con JWT"

# ── Cuota y avisos ────────────────────────────────────────────────────────
nuevo_destino
correr env SENTRY_DSN="$DSN" CUOTA_STORAGE_MB=100 FALSO_CUOTA=$((61 * 1048576)); caso "cuota al 61 %" 0 $?
grep -qF '"level":"warning"' "$tmp/log.sentry" || fallar "sin aviso al 61 %"
grep -qF "Storage: 61 % de la cuota" "$tmp/log.sentry" || fallar "el aviso no lleva el porcentaje"
correr env SENTRY_DSN="$DSN" CUOTA_STORAGE_MB=100 FALSO_CUOTA=$((59 * 1048576)); caso "cuota al 59 %" 0 $?
grep -qF '"level":"warning"' "$tmp/log.sentry" && fallar "avisó al 59 %"
grep -qF "https://o1.ingest.sentry.test/api/42/cron/respaldo/llavedsn/?check_in_id=" "$tmp/log.sentry" ||
  fallar "URL del check-in"
grep -F '"status":"in_progress"' "$tmp/log.sentry" | grep -qF '"monitor_config":{"schedule":{"type":"crontab"' ||
  fallar "sin check-in inicial"
grep -qF '"status":"ok"' "$tmp/log.sentry" || fallar "sin check-in final ok"

correr env SENTRY_DSN="$DSN" FALSO_PG_DUMP=1; caso "falla con Sentry" 1 $?
grep -qF '"status":"error"' "$tmp/log.sentry" || fallar "sin check-in de error"
correr env SENTRY_DSN="$DSN" AGE_DESTINATARIOS=age1uno; caso "configuración mala con Sentry" 2 $?
grep -qF '"status":"in_progress"' "$tmp/log.sentry" || fallar "la configuración mala no abre el check-in"
grep -qF '"status":"error"' "$tmp/log.sentry" || fallar "la configuración mala no avisa"
correr env SENTRY_DSN="$DSN" FALSO_SENTRY=22; caso "Sentry caído no falla la copia" 0 $?
correr env; caso "sin DSN" 0 $?
grep -qF "sin SENTRY_DSN" "$tmp/out" || fallar "no dice que omite Sentry"

# ── Prueba real (REAL=1) ──────────────────────────────────────────────────
# La imagen contra la base y el Storage locales, con `lucg_respaldo` y destino en una carpeta. Pone una contraseña
# temporal al rol (nace sin ninguna) y la quita al salir; los objetos que sube se borran por la API de Storage.
real() {
  local imagen=lucg-respaldo:prueba
  # Sin `local`: la limpieza corre al salir, ya fuera de la función.
  bd=supabase_db_lucg prefijo="zz-respaldo/$$-$(date +%s)"
  local estado jwt nueva pub1 pub2 clave tipo destino desde
  api=http://127.0.0.1:55321/storage/v1
  docker build -q -t "$imagen" respaldo >/dev/null || { fallar "no construye la imagen"; return; }

  # busybox no es GNU ni BSD: las pruebas con falsos corren también dentro de la imagen.
  docker run --rm -v "$PWD":/r:ro -w /r --entrypoint bash -e REAL=0 "$imagen" scripts/tests/respaldo.test.sh \
    >"$tmp/imagen.out" 2>&1 || { fallar "las pruebas con falsos fallan dentro de la imagen"; grep FALL "$tmp/imagen.out"; }

  estado=$(supabase status -o json 2>/dev/null) || { fallar "el stack local no responde"; return; }
  jwt=$(jq -r .SERVICE_ROLE_KEY <<<"$estado")
  nueva=$(jq -r .SECRET_KEY <<<"$estado")
  printf 'apikey: %s\nAuthorization: Bearer %s\n' "$jwt" "$jwt" >"$tmp/cab"

  sql() { docker exec -i "$bd" psql -X -q -At -U postgres -v ON_ERROR_STOP=1 -d postgres; }
  if [ "$(sql <<<"select rolpassword is null from pg_authid where rolname = 'lucg_respaldo'")" != t ]; then
    fallar "lucg_respaldo no existe o ya tiene contraseña: no se toca"
    return
  fi
  local contrasena
  contrasena=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')
  subidos=()
  limpiar_real() {
    local o
    sql <<<"alter role lucg_respaldo password null" || echo "FALLÓ no se quitó la contraseña de lucg_respaldo"
    for o in ${subidos[@]+"${subidos[@]}"}; do
      curl -s -o /dev/null -H "@$tmp/cab" -X DELETE "$api/object/$o" || true
    done
    rm -rf "$tmp"
  }
  trap limpiar_real EXIT
  sql <<<"alter role lucg_respaldo password '$contrasena'" || { fallar "no se pudo poner la contraseña"; return; }

  mkdir -p "$tmp/llaves"
  for n in 1 2; do
    docker run --rm --entrypoint age-keygen "$imagen" >"$tmp/llaves/$n" 2>/dev/null
  done
  pub1=$(sed -n 's/^# public key: //p' "$tmp/llaves/1")
  pub2=$(sed -n 's/^# public key: //p' "$tmp/llaves/2")

  subir_objeto() { # bucket nombre
    local mime=image/jpeg
    [ "$1" = reportes ] && mime=application/vnd.openxmlformats-officedocument.spreadsheetml.sheet
    printf 'prueba de copia %s\n' "$2" >"$tmp/objeto"
    [ "$(curl -s -o /dev/null -w '%{http_code}' -H "@$tmp/cab" -H "Content-Type: $mime" \
      --data-binary "@$tmp/objeto" "$api/object/$1/$prefijo/$2")" = 200 ] || { fallar "no se sembró $1"; return 1; }
    subidos+=("$1/$prefijo/$2")
  }
  corrida() { # destino
    env URL_BASE="postgresql://lucg_respaldo:$contrasena@host.docker.internal:55322/postgres" \
      SUPABASE_URL=http://host.docker.internal:55321 SUPABASE_SERVICE_KEY="$clave" AGE_DESTINATARIOS="$pub1,$pub2" \
      docker run --rm --add-host host.docker.internal:host-gateway --user "$(id -u):$(id -g)" -e HOME=/tmp \
      -e URL_BASE -e SUPABASE_URL -e SUPABASE_SERVICE_KEY -e AGE_DESTINATARIOS -e AMBIENTE=local \
      -e DESTINO=/destino -v "$1":/destino "$imagen" >"$tmp/out" 2>&1
  }
  paquetes() { (cd "$destino" && find archivos -name '*.tar.age' | sort); }
  # Lo que hay dentro de cada paquete, abierto con cada llave por separado; las dos deben ver lo mismo.
  abrir() {
    docker run --rm --user "$(id -u):$(id -g)" -v "$destino":/d:ro -v "$tmp/llaves":/k:ro --entrypoint bash "$imagen" -c '
      set -euo pipefail
      cd /d
      find archivos -name "*.tar.age" | while read -r p; do
        uno=$(age -d -i /k/1 "$p" | tar -t)
        dos=$(age -d -i /k/2 "$p" | tar -t)
        [ "$uno" = "$dos" ]
        printf "%s\n" "$uno" | sed "s|^|$p\t|"
      done
      for p in base/diaria/*.dump.age base/mensual/*.dump.age; do
        for k in 1 2; do age -d -i /k/$k "$p" >/tmp/v; pg_restore -l /tmp/v >/dev/null; done
      done' >"$tmp/dentro" 2>/dev/null
  }

  for tipo in nueva jwt; do
    if [ "$tipo" = nueva ]; then clave=$nueva; else clave=$jwt; fi
    destino="$tmp/real-$tipo"
    mkdir -p "$destino"
    subir_objeto evidencias "$tipo-1.jpg" || return
    subir_objeto reportes "$tipo-2.xlsx" || return
    sql <<<"select bucket_id || '/' || name from storage.objects" | sort >"$tmp/esperados"
    desde=$(date -u +%Y-%m-%dT%H:%M:%SZ)

    corrida "$destino"; caso "real ($tipo): primera corrida" 0 $?
    grep -qF -e "$contrasena" -e "$clave" -e "host.docker" "$tmp/out" && fallar "real ($tipo): la salida lleva un secreto"
    espera "real ($tipo): copia diaria" 1 "$(ls "$destino/base/diaria" | wc -l | tr -d ' ')"
    espera "real ($tipo): copia mensual" 1 "$(ls "$destino/base/mensual" | wc -l | tr -d ' ')"
    abrir || fallar "real ($tipo): alguna llave no abre una copia, o no ven lo mismo"
    espera "real ($tipo): objetos sin copiar" 0 "$(cut -f2 "$tmp/dentro" | sort -u | comm -13 - "$tmp/esperados" | wc -l | tr -d ' ')"
    # El trabajo solo lee de Storage: según Kong, rclone no usa otro método que GET o HEAD.
    docker logs --since "$desde" supabase_kong_lucg 2>/dev/null | grep 'rclone/' >"$tmp/kong" || true
    [ -s "$tmp/kong" ] || fallar "real ($tipo): no se ven las descargas en Kong"
    grep -vE '"(GET|HEAD) ' "$tmp/kong" >/dev/null && fallar "real ($tipo): una petición que no es de lectura"

    paquetes >"$tmp/antes"
    corrida "$destino"; caso "real ($tipo): segunda corrida" 0 $?
    paquetes >"$tmp/ahora"
    if ! cmp -s "$tmp/antes" "$tmp/ahora"; then
      fallar "real ($tipo): la segunda corrida subió archivos"
      echo "    objetos cambiados en Storage desde la primera corrida: $(sql <<<"select count(*) from storage.objects where greatest(created_at, updated_at) > '$desde'")"
    fi

    paquetes >"$tmp/antes"
    subir_objeto evidencias "$tipo-3.jpg" || return
    corrida "$destino"; caso "real ($tipo): con un archivo nuevo" 0 $?
    abrir || fallar "real ($tipo): no abre tras el archivo nuevo"
    paquetes | comm -13 "$tmp/antes" - >"$tmp/nuevos"
    [ "$(grep -c '^archivos/evidencias/' "$tmp/nuevos")" = 1 ] || fallar "real ($tipo): no hay un paquete nuevo de evidencias"
    grep -F -f "$tmp/nuevos" "$tmp/dentro" | grep -q "evidencias/$prefijo/$tipo-3.jpg" ||
      fallar "real ($tipo): el archivo nuevo no está en el paquete nuevo"

    # Una fila sin archivo: la comprobación de salud de Storage tiene que pasar con esta clase de clave.
    sql <<<"insert into storage.objects (bucket_id, name, metadata) values ('evidencias', '$prefijo/$tipo-huerfano', '{\"size\": 5}')"
    subidos+=("evidencias/$prefijo/$tipo-huerfano")
    corrida "$destino"; caso "real ($tipo): un archivo que no baja" 1 $?
    grep -q "quedan 1 sin copiar" "$tmp/out" || fallar "real ($tipo): el huérfano no quedó pendiente"
    espera "real ($tipo): marca" 1 "$(ls "$destino/archivos/evidencias/pendientes" 2>/dev/null | wc -l | tr -d ' ')"
    curl -s -o /dev/null -H "@$tmp/cab" -X DELETE "$api/object/evidencias/$prefijo/$tipo-huerfano"
    corrida "$destino"; caso "real ($tipo): el huérfano ya no está" 0 $?
  done
}
if [ "${REAL:-0}" = 1 ]; then
  antes_real=$fallos
  real
  [ "$fallos" -eq "$antes_real" ] && echo "real: ok"
fi

if [ "$fallos" -ne 0 ]; then
  echo "respaldo: ${fallos} FALLÓ en ${total} casos"
  exit 1
fi
echo "respaldo: OK (${total} casos)"
