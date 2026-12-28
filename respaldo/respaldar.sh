#!/usr/bin/env bash
# Copias propias de LUCG, cifradas, fuera de Supabase (ADR-039, D-16 a D-18).
#
# Variables: URL_BASE (rol de solo lectura), SUPABASE_URL, SUPABASE_SERVICE_KEY, DESTINO (ruta de rclone, por ejemplo
# «b2:<bucket>» o una carpeta), AGE_DESTINATARIOS (llaves públicas separadas por coma; mínimo dos), AMBIENTE (local, dev
# o prod), SENTRY_DSN (opcional), COPIAR_BASE y COPIAR_ARCHIVOS (1 por defecto), LOTE_MB (512), CUOTA_STORAGE_MB (1024)
# y AVISO_PORCENTAJE (60).
# Códigos: 0 listo, 1 falló una copia o quedan archivos sin copiar, 2 configuración inválida.
#
# Contra Supabase solo se lee: `select` en la base y GET/HEAD en Storage. La clave de Storage sí puede escribir.
# De la copia solo se listan nombres (la llave no puede leer): de ellos sale por dónde seguir.
#   base/diaria/<fecha>.dump.age · base/mensual/<fecha>.dump.age
#   archivos/<clase>/<instante del último objeto>-<n>.tar.age
#   archivos/<clase>/pendientes/<id>-<updated_at>            marca vacía de un archivo que no bajó
#   archivos/<clase>/rezagados/<id>-<updated_at>.tar.age     ese archivo, cuando por fin bajó
#
# La salida solo dice etapa, conteos, tamaño y segundos: los errores de las herramientas se descartan porque traen la
# dirección de la base, rutas de archivos o claves. Nada de trazas del shell.
# Sin `errexit` implícito dentro de las funciones: se llaman desde condiciones, así que cada paso dice `|| return 1`.
set -euo pipefail
umask 077

TAB=$'\t'
RE_INSTANTE='[0-9]{8}T[0-9]{6}\.[0-9]{6}Z'
RE_CLAVE="[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}-$RE_INSTANTE"
EVIDENCIAS="('evidencias', 'prueba-campo')"
TRABAJO=""
SENTRY_CRON=""
CHECK_ID=""
PENDIENTES=0

decir() { printf '%s\n' "$*"; }
invalida() { decir "configuración inválida: $1"; exit 2; }
tamano() { wc -c <"$1" | tr -d ' '; }
subir() { rclone copyto "$1" "$DESTINO/$2" </dev/null >/dev/null 2>&1; }
cifrar() { age -R "$TRABAJO/destinatarios" -o "$2" "$1" </dev/null 2>/dev/null; }
consulta() { psql -X -q -At -F "$TAB" -v ON_ERROR_STOP=1 -d "$URL_BASE" -c "$1" </dev/null 2>/dev/null; }
# `lsf` de una carpeta que todavía no existe sale con 3 en un destino local (B2 responde una lista vacía).
listar() { # ruta salida
  local rc=0
  rclone lsf --files-only "$1" </dev/null >"$2" 2>/dev/null || rc=$?
  if [ "$rc" -eq 3 ]; then : >"$2"; return 0; fi
  return "$rc"
}

# ── Sentry: un fallo de Sentry nunca hace fallar la copia ───────────────────
sentry_post() { # url tipo fichero
  curl -fsS -o /dev/null --max-time 20 -X POST -H "Content-Type: $2" --data-binary "@$3" "$1" </dev/null >/dev/null 2>&1 ||
    decir "sentry: no se pudo enviar el aviso"
}
sentry_checkin() { # estado [monitor_config]
  [ -n "$SENTRY_CRON" ] || return 0
  printf '{"check_in_id":"%s","status":"%s","environment":"%s"%s}' "$CHECK_ID" "$1" "$SENTRY_AMBIENTE" "${2:-}" \
    >"$TRABAJO/checkin.json"
  sentry_post "$SENTRY_CRON?check_in_id=$CHECK_ID&status=$1&environment=$SENTRY_AMBIENTE" \
    application/json "$TRABAJO/checkin.json"
}
sentry_aviso() { # nivel mensaje (sin datos de personas, rutas ni claves)
  [ -n "$SENTRY_CRON" ] || return 0
  local id
  id=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  printf '{"event_id":"%s"}\n{"type":"event"}\n{"event_id":"%s","level":"%s","environment":"%s","logger":"respaldo","message":{"formatted":"%s"}}\n' \
    "$id" "$id" "$1" "$SENTRY_AMBIENTE" "$2" >"$TRABAJO/sobre"
  sentry_post "$SENTRY_SOBRE" application/x-sentry-envelope "$TRABAJO/sobre"
}
# Antes de validar el resto, para que una configuración mala también avise. El primer aviso crea el monitor.
sentry_iniciar() {
  local re='^(https?)://([^:@/]+)(:[^@/]*)?@([^/]+)/(.*/)?([0-9]+)$'
  case "${AMBIENTE:-}" in local | dev | prod) SENTRY_AMBIENTE=$AMBIENTE ;; *) SENTRY_AMBIENTE=sin-ambiente ;; esac
  if [ -z "${SENTRY_DSN:-}" ]; then decir "sentry: sin SENTRY_DSN, no se envían avisos"; return 0; fi
  if ! [[ "$SENTRY_DSN" =~ $re ]]; then decir "sentry: SENTRY_DSN no se entiende, no se envían avisos"; return 0; fi
  local base="${BASH_REMATCH[1]}://${BASH_REMATCH[4]}/${BASH_REMATCH[5]}api/${BASH_REMATCH[6]}"
  SENTRY_CRON="$base/cron/respaldo/${BASH_REMATCH[2]}/"
  SENTRY_SOBRE="$base/envelope/?sentry_key=${BASH_REMATCH[2]}&sentry_version=7"
  CHECK_ID=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  sentry_checkin in_progress \
    ',"monitor_config":{"schedule":{"type":"crontab","value":"0 6 * * *"},"timezone":"UTC","checkin_margin":30,"max_runtime":120}'
}

al_salir() {
  local rc=$?
  trap - EXIT
  if [ "$rc" -eq 0 ]; then sentry_checkin ok; else sentry_checkin error; fi
  if [ -n "$TRABAJO" ]; then rm -rf "$TRABAJO"; fi
  exit "$rc"
}

validar() {
  local v
  for v in URL_BASE SUPABASE_URL SUPABASE_SERVICE_KEY DESTINO AGE_DESTINATARIOS AMBIENTE; do
    if [ -z "${!v:-}" ]; then invalida "falta $v"; fi
  done
  case "$AMBIENTE" in local | dev | prod) ;; *) invalida "AMBIENTE debe ser local, dev o prod" ;; esac
  COPIAR_BASE="${COPIAR_BASE:-1}"
  COPIAR_ARCHIVOS="${COPIAR_ARCHIVOS:-1}"
  for v in COPIAR_BASE COPIAR_ARCHIVOS; do
    case "${!v}" in 0 | 1) ;; *) invalida "$v debe ser 0 o 1" ;; esac
  done
  if [ "$COPIAR_BASE$COPIAR_ARCHIVOS" = "00" ]; then invalida "COPIAR_BASE y COPIAR_ARCHIVOS están en 0"; fi
  LOTE_MB="${LOTE_MB:-512}"
  CUOTA_STORAGE_MB="${CUOTA_STORAGE_MB:-1024}"
  AVISO_PORCENTAJE="${AVISO_PORCENTAJE:-60}"
  for v in LOTE_MB CUOTA_STORAGE_MB AVISO_PORCENTAJE; do
    if ! [[ "${!v}" =~ ^[1-9][0-9]*$ ]]; then invalida "$v debe ser un entero mayor que 0"; fi
  done
  DESTINO="${DESTINO%/}"
  SUPABASE_URL="${SUPABASE_URL%/}"

  printf '%s\n' "$AGE_DESTINATARIOS" | tr ',' '\n' | tr -d ' \t\r' | sed '/^$/d' | sort -u >"$TRABAJO/destinatarios"
  if [ "$(wc -l <"$TRABAJO/destinatarios" | tr -d ' ')" -lt 2 ]; then
    invalida "AGE_DESTINATARIOS necesita dos llaves públicas distintas"
  fi

  # Una clave `sb_secret_` va solo en `apikey`; una JWT, además en `Authorization`. En archivo y en variable de
  # entorno: nunca en los argumentos de un proceso.
  printf 'apikey: %s\n' "$SUPABASE_SERVICE_KEY" >"$TRABAJO/cabeceras"
  CABECERAS_RCLONE="apikey,$SUPABASE_SERVICE_KEY"
  case "$SUPABASE_SERVICE_KEY" in
    sb_secret_*) ;;
    *)
      printf 'Authorization: Bearer %s\n' "$SUPABASE_SERVICE_KEY" >>"$TRABAJO/cabeceras"
      CABECERAS_RCLONE="$CABECERAS_RCLONE,Authorization,Bearer $SUPABASE_SERVICE_KEY"
      ;;
  esac
}

# ── Base ────────────────────────────────────────────────────────────────────
# Volcado a un archivo, comprobado y cifrado antes de subir: en una sola tubería, un volcado cortado parecería bueno.
copiar_base() {
  local inicio=$SECONDS fecha mes volcado="$TRABAJO/base.dump"
  fecha=$(date -u +%Y%m%dT%H%M%SZ) || return 1
  mes=${fecha:0:6}
  if ! pg_dump -Fc -n app -n public -n supabase_migrations -n auth -n storage -f "$volcado" "$URL_BASE" \
    >/dev/null 2>&1; then
    decir "base: falló el volcado"
    return 1
  fi
  if ! pg_restore -l "$volcado" >/dev/null 2>&1; then
    decir "base: el volcado no se puede leer"
    return 1
  fi
  if ! cifrar "$volcado" "$volcado.age"; then
    decir "base: falló el cifrado"
    return 1
  fi
  rm -f "$volcado"
  if ! subir "$volcado.age" "base/diaria/$fecha.dump.age"; then
    decir "base: falló la subida de la copia diaria"
    return 1
  fi
  # La primera corrida del mes que llega a subir deja además la copia mensual.
  if ! listar "$DESTINO/base/mensual/" "$TRABAJO/mensuales"; then
    decir "base: no se pudo listar la copia mensual"
    return 1
  fi
  if ! grep -q "^$mes" "$TRABAJO/mensuales"; then
    if ! subir "$volcado.age" "base/mensual/$fecha.dump.age"; then
      decir "base: falló la subida de la copia mensual"
      return 1
    fi
  fi
  decir "base: lista, $(tamano "$volcado.age") bytes, $((SECONDS - inicio)) s"
  rm -f "$volcado.age"
}

# ── Cuota ───────────────────────────────────────────────────────────────────
avisar_cuota() {
  local bytes porcentaje
  bytes=$(consulta "/*cuota*/ select coalesce(sum((metadata->>'size')::bigint), 0) from storage.objects") || return 1
  [[ "$bytes" =~ ^[0-9]+$ ]] || return 1
  porcentaje=$((bytes * 100 / (CUOTA_STORAGE_MB * 1048576)))
  if [ "$porcentaje" -ge "$AVISO_PORCENTAJE" ]; then
    decir "cuota: Storage en $porcentaje % o más"
    sentry_aviso warning "Storage: $porcentaje % de la cuota. La cuota es de toda la organización: este número es un mínimo"
  fi
}

# ── Archivos ────────────────────────────────────────────────────────────────
# Las líneas de objetos son: id, updated_at, instante, tamaño, si es posterior a la copia y «bucket/nombre».
sql_utc() { printf "to_char((%s) at time zone 'utc', 'YYYYMMDD\"T\"HH24MISS.US\"Z\"')" "$1"; }
CAMBIADO="coalesce(o.updated_at, o.created_at, 'epoch')"
INSTANTE="coalesce(greatest(o.created_at, o.updated_at), 'epoch')"

sql_objetos() { # es_nuevo condicion
  printf "o.id, %s, %s, coalesce((o.metadata->>'size')::bigint, -1), %s, o.bucket_id || '/' || o.name \
from storage.objects o where %s order by %s, o.id" \
    "$(sql_utc "$CAMBIADO")" "$(sql_utc "$INSTANTE")" "$1" "$2" "$INSTANTE"
}

sigue_igual() { # id updated_at -> 1 o vacío; falla si la base no responde
  consulta "/*existe id=$1 cambiado=$2*/ select 1 from storage.objects o where o.id = '$1' \
and $(sql_utc "$CAMBIADO") = '$2'"
}

storage_sano() {
  local codigo
  codigo=$(curl -s -o /dev/null -w '%{http_code}' --max-time 30 -H "@$TRABAJO/cabeceras" \
    "$SUPABASE_URL/storage/v1/bucket" </dev/null 2>/dev/null) || true
  [ "$codigo" = 200 ]
}

# Baja a $TRABAJO/lote los objetos del fichero, comprobando el tamaño, con tres intentos. En $TRABAJO/malos quedan los
# que no bajaron y siguen en la base; un objeto borrado o cambiado entre la lista y la bajada solo se cuenta.
bajar() { # fichero_de_lineas
  local intento linea id cambiado instante bytes nuevo ruta archivo igual
  rm -rf "$TRABAJO/lote"
  mkdir -p "$TRABAJO/lote"
  : >"$TRABAJO/malos"
  cp "$1" "$TRABAJO/faltan"
  for intento in 1 2 3; do
    cut -f6 "$TRABAJO/faltan" >"$TRABAJO/rutas"
    RCLONE_HTTP_URL="$SUPABASE_URL/storage/v1/object/authenticated" RCLONE_HTTP_HEADERS="$CABECERAS_RCLONE" \
      rclone copy --retries 1 --files-from-raw "$TRABAJO/rutas" --no-traverse :http: "$TRABAJO/lote" \
      </dev/null >/dev/null 2>&1 || true
    : >"$TRABAJO/siguen"
    while IFS= read -r -u4 linea; do
      IFS=$TAB read -r id cambiado instante bytes nuevo ruta <<<"$linea"
      archivo="$TRABAJO/lote/$ruta"
      if [ ! -f "$archivo" ] || [ "$(tamano "$archivo")" != "$bytes" ]; then
        rm -f "$archivo"
        printf '%s\n' "$linea" >>"$TRABAJO/siguen"
      fi
    done 4<"$TRABAJO/faltan"
    mv "$TRABAJO/siguen" "$TRABAJO/faltan"
    [ -s "$TRABAJO/faltan" ] || return 0
  done
  while IFS= read -r -u4 linea; do
    IFS=$TAB read -r id cambiado instante bytes nuevo ruta <<<"$linea"
    igual=$(sigue_igual "$id" "$cambiado") || return 1
    if [ "$igual" = 1 ]; then printf '%s\n' "$linea" >>"$TRABAJO/malos"; else BORRADOS=$((BORRADOS + 1)); fi
  done 4<"$TRABAJO/faltan"
}

# Empaqueta, cifra y sube lo bajado de las líneas del fichero. Sin nada bajado, no sube nada y devuelve 0 con SUBIDO=0.
empaquetar() { # fichero_de_lineas ruta_destino
  local ruta
  SUBIDO=0
  : >"$TRABAJO/nombres"
  while IFS= read -r ruta; do
    if [ -f "$TRABAJO/lote/$ruta" ]; then printf '%s\n' "$ruta" >>"$TRABAJO/nombres"; fi
  done < <(cut -f6 "$1")
  [ -s "$TRABAJO/nombres" ] || return 0
  tar -cf "$TRABAJO/lote.tar" -C "$TRABAJO/lote" -T "$TRABAJO/nombres" 2>/dev/null || return 1
  rm -rf "$TRABAJO/lote"
  cifrar "$TRABAJO/lote.tar" "$TRABAJO/lote.tar.age" || return 1
  rm -f "$TRABAJO/lote.tar"
  subir "$TRABAJO/lote.tar.age" "$2" || return 1
  SUBIDO=1
  PAQUETES=$((PAQUETES + 1))
  BYTES=$((BYTES + $(tamano "$TRABAJO/lote.tar.age")))
  rm -f "$TRABAJO/lote.tar.age"
}

# Un lote de la lista normal. Las marcas suben antes que el paquete: si no, el paquete taparía el hueco.
procesar_lote() { # carpeta
  local id cambiado instante bytes nuevo ruta n=1
  bajar "$TRABAJO/paquete" || return 1
  if [ -s "$TRABAJO/malos" ]; then
    storage_sano || return 1
    : >"$TRABAJO/marca"
    while IFS=$TAB read -r -u5 id cambiado instante bytes nuevo ruta; do
      subir "$TRABAJO/marca" "$1/pendientes/$id-$cambiado" || return 1
      PENDIENTES=$((PENDIENTES + 1))
    done 5<"$TRABAJO/malos"
  fi
  instante=$(tail -n 1 "$TRABAJO/paquete" | cut -f3)
  # Nunca pisar un paquete anterior: la ventana de una hora puede repetir el mismo último instante con menos objetos.
  while grep -qxF "$instante-$n.tar.age" "$TRABAJO/raiz"; do n=$((n + 1)); done
  empaquetar "$TRABAJO/paquete" "$1/$instante-$n.tar.age" || return 1
  if [ "$SUBIDO" = 1 ]; then printf '%s\n' "$instante-$n.tar.age" >>"$TRABAJO/raiz"; fi
}

# Lo que quedó marcado y aún no está en `rezagados/`, si el objeto no ha cambiado. Va antes que la lista normal.
copiar_pendientes() { # carpeta condicion
  local ids n linea id cambiado instante bytes nuevo ruta igual
  [ -s "$TRABAJO/marcas" ] || return 0
  # Con `awk` y no con `grep -v -f`: el de busybox, con la lista de rescatados vacía, no deja pasar ninguna línea.
  awk -v f="$TRABAJO/rescatados" 'BEGIN { while ((getline l < f) > 0) x[l] = 1 } !($0 in x)' \
    "$TRABAJO/marcas" >"$TRABAJO/abiertas"
  [ -s "$TRABAJO/abiertas" ] || return 0
  ids=$(cut -c1-36 "$TRABAJO/abiertas" | sort -u | sed "s/.*/'&'/" | paste -sd, -)
  consulta "/*pendientes*/ select $(sql_objetos 1 "$2 and o.id in ($ids)")" >"$TRABAJO/vivos" || return 1
  awk -F"$TAB" -v f="$TRABAJO/abiertas" 'BEGIN { while ((getline l < f) > 0) x[l] = 1 } ($1 "-" $2) in x' \
    "$TRABAJO/vivos" >"$TRABAJO/cola"
  n=$(wc -l <"$TRABAJO/cola" | tr -d ' ')
  PENDIENTES=$((PENDIENTES + n))
  while IFS= read -r -u5 linea; do
    printf '%s\n' "$linea" >"$TRABAJO/paquete"
    IFS=$TAB read -r id cambiado instante bytes nuevo ruta <<<"$linea"
    bajar "$TRABAJO/paquete" || return 1
    if [ -s "$TRABAJO/malos" ]; then
      storage_sano || return 1
      continue
    fi
    empaquetar "$TRABAJO/paquete" "$1/rezagados/$id-$cambiado.tar.age" || return 1
    PENDIENTES=$((PENDIENTES - 1))
  done 5<"$TRABAJO/cola"
}

# La lista normal, por lotes y en orden. Se detiene en el primero que falle: la noche siguiente parte del nombre del
# último paquete, y uno posterior subido después de un fallo saltaría el hueco.
copiar_nuevos() { # carpeta condicion
  local ultimo desde="" nuevo_si=1 condicion="$2" linea bytes instante anterior="" suma=0 maximo=$((LOTE_MB * 1048576))
  ultimo=$(sed -nE "s/^($RE_INSTANTE)-[0-9]+\.tar\.age$/\1/p" "$TRABAJO/raiz" | sort | tail -n 1) || return 1
  if [ -n "$ultimo" ]; then
    desde=$ultimo
    nuevo_si="($INSTANTE > '$ultimo'::timestamptz)::int"
    condicion="$condicion and $INSTANTE >= '$ultimo'::timestamptz - interval '1 hour'"
  fi
  consulta "/*lista desde=$desde*/ select $(sql_objetos "$nuevo_si" "$condicion")" >"$TRABAJO/lista" || return 1
  # Lo que tiene marca o ya se rescató va por `pendientes`, no por aquí.
  cat "$TRABAJO/marcas" "$TRABAJO/rescatados" >"$TRABAJO/excluidos"
  awk -F"$TAB" -v f="$TRABAJO/excluidos" 'BEGIN { while ((getline l < f) > 0) x[l] = 1 } !(($1 "-" $2) in x)' \
    "$TRABAJO/lista" >"$TRABAJO/candidatos"
  awk -F"$TAB" '$5 == 1 { hay = 1 } END { exit !hay }' "$TRABAJO/candidatos" || return 0

  : >"$TRABAJO/paquete"
  while IFS= read -r -u3 linea; do
    IFS=$TAB read -r _ _ instante bytes _ <<<"$linea"
    if [ "$bytes" -lt 0 ]; then bytes=0; fi
    # Nunca se corta entre dos objetos del mismo instante: el siguiente lote tiene que quedar después del nombre.
    if [ -s "$TRABAJO/paquete" ] && [ $((suma + bytes)) -gt "$maximo" ] && [ "$instante" != "$anterior" ]; then
      procesar_lote "$1" || return 1
      : >"$TRABAJO/paquete"
      suma=0
    fi
    printf '%s\n' "$linea" >>"$TRABAJO/paquete"
    suma=$((suma + bytes))
    anterior=$instante
  done 3<"$TRABAJO/candidatos"
  procesar_lote "$1" || return 1
}

copiar_clase() { # clase condicion
  local inicio=$SECONDS carpeta="archivos/$1"
  PAQUETES=0
  BYTES=0
  BORRADOS=0
  if ! listar "$DESTINO/$carpeta/" "$TRABAJO/raiz" ||
    ! listar "$DESTINO/$carpeta/pendientes/" "$TRABAJO/marcas.todo" ||
    ! listar "$DESTINO/$carpeta/rezagados/" "$TRABAJO/rezagados"; then
    decir "$1: no se pudo listar la copia"
    return 1
  fi
  # Solo nombres con la forma esperada llegan a una consulta.
  grep -E "^$RE_CLAVE$" "$TRABAJO/marcas.todo" >"$TRABAJO/marcas" || true
  sed 's/\.tar\.age$//' "$TRABAJO/rezagados" >"$TRABAJO/rescatados"
  if ! copiar_pendientes "$carpeta" "$2" || ! copiar_nuevos "$carpeta" "$2"; then
    decir "$1: falló, la clase se detiene; $PAQUETES paquetes subidos antes"
    return 1
  fi
  decir "$1: lista, $PAQUETES paquetes, $BYTES bytes, $BORRADOS borrados durante la copia, $((SECONDS - inicio)) s"
}

# ── Corrida ─────────────────────────────────────────────────────────────────
trap al_salir EXIT
trap 'exit 1' INT TERM
TRABAJO=$(mktemp -d "${TMPDIR:-/tmp}/respaldo.XXXXXX")
sentry_iniciar
validar

FALLO=0
if [ "$COPIAR_BASE" = 1 ]; then
  copiar_base || FALLO=1
fi
if ! avisar_cuota; then
  decir "cuota: no se pudo medir"
  FALLO=1
fi
if [ "$COPIAR_ARCHIVOS" = 1 ]; then
  copiar_clase evidencias "o.bucket_id in $EVIDENCIAS" || FALLO=1
  # Todo lo demás: un bucket nuevo nunca queda fuera en silencio.
  copiar_clase documentos "o.bucket_id not in $EVIDENCIAS" || FALLO=1
  if [ "$PENDIENTES" -gt 0 ]; then
    decir "archivos: quedan $PENDIENTES sin copiar"
    sentry_aviso error "Respaldo: quedan $PENDIENTES archivos sin copiar"
    FALLO=1
  fi
fi
exit "$FALLO"
