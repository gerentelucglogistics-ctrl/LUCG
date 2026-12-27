#!/usr/bin/env bash
# Regresión de respaldo/respaldar.sh (ADR-039). Sin red: `pg_dump`, `pg_restore`, `age` y `rclone` falsos antepuestos al
# PATH registran cada llamada. El `rclone` falso guarda el destino en una carpeta y el `age` falso no cifra, para poder
# mirar el contenido. Comprueba además que la salida no contiene la URL de la base ni la clave.
set -uo pipefail
cd "$(dirname "$0")/../.."
S=respaldo/respaldar.sh
URL_PRUEBA="postgresql://lucg_respaldo:contrasena-secreta@base.secreta.test:5432/postgres"
CLAVE_PRUEBA="sb_secret_clave-de-prueba-secreta"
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
args=()
while [ $# -gt 0 ]; do
  case "$1" in
    --retries|--files-from-raw) shift 2 ;;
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
    echo "subir $rel" >> "$FALSO_LOG.subidas"
    mkdir -p "$(dirname "${args[1]}")" && cp "${args[0]}" "${args[1]}" ;;
  *) exit 1 ;;
esac
FALSO
chmod +x "$tmp"/bin/*

fallos=0
total=0
fallar() { echo "FALLÓ $1"; fallos=$((fallos + 1)); }

nuevo_destino() { rm -rf "$tmp/destino" "$tmp/log.subidas"; mkdir -p "$tmp/destino"; : > "$tmp/log.subidas"; }
correr() {
  : > "$tmp/log"
  env PATH="$tmp/bin:$PATH" FALSO_LOG="$tmp/log" FALSO_DESTINO="$tmp/destino" \
    URL_BASE="$URL_PRUEBA" SUPABASE_URL="$SUPA_PRUEBA" SUPABASE_SERVICE_KEY="$CLAVE_PRUEBA" DESTINO="$tmp/destino" \
    AGE_DESTINATARIOS="age1uno,age1dos" AMBIENTE=local COPIAR_ARCHIVOS=0 \
    "$@" bash "$S" > "$tmp/out" 2>&1
}

caso() { # descripcion rc_esperado rc_obtenido
  total=$((total + 1))
  if grep -qF -e "$URL_PRUEBA" -e "contrasena-secreta" -e "base.secreta.test" -e "$CLAVE_PRUEBA" -e "proyecto.secreto" "$tmp/out"; then
    fallar "la salida contiene la URL o la clave: $1"
  fi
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
correr env COPIAR_BASE=0 COPIAR_ARCHIVOS=1 FALSO_PG_DUMP=1; rc=$?
grep -q '^pg_dump' "$tmp/log" && fallar "COPIAR_BASE=0 llamó a pg_dump (rc=$rc)"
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

if [ "$fallos" -ne 0 ]; then
  echo "respaldo: ${fallos} FALLÓ en ${total} casos"
  exit 1
fi
echo "respaldo: OK (${total} casos)"
