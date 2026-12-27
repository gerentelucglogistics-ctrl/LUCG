#!/usr/bin/env bash
# Prueba scripts/compuerta-4-4.sh con `pnpm`, `gh`, `security` y `date` falsos: sin red, sin llaveros y sin navegador.
# Salida 3 ante prod o ante un destino que no es el local, 2 ante una carpeta dentro del repo, un paso que falla detiene
# los siguientes y conserva la carpeta, y `todo` nunca corre la jornada ni su contraste.
# Uso: bash scripts/tests/compuerta-4-4.test.sh
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
S=scripts/compuerta-4-4.sh
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
fallos=0
total=0

falla() { echo "FALLÓ $1" >&2; fallos=$((fallos + 1)); }

mkdir -p "$tmp/bin"
# pnpm: anota el paso que le piden; deja en resultados.txt lo que diga FALSO_<PASO> (por defecto, dos «ok») y sale con
# FALSO_RC_<PASO>.
cat >"$tmp/bin/pnpm" <<'FIN'
#!/usr/bin/env bash
paso="${COMPUERTA_PASO:-ninguno}"
echo "$paso $*" >>"$FALSO_LLAMADAS"
var="FALSO_${paso}"
printf '%b' "${!var-ok\nok\n}" >>"$COMPUERTA_SALIDA/resultados.txt"
rc="FALSO_RC_${paso}"
exit "${!rc:-0}"
FIN
printf '#!/usr/bin/env bash\necho "gh $*" >>"$FALSO_LLAMADAS"\nexit 1\n' >"$tmp/bin/gh"
printf '#!/usr/bin/env bash\necho "security $*" >>"$FALSO_LLAMADAS"\nexit 1\n' >"$tmp/bin/security"
chmod +x "$tmp/bin/pnpm" "$tmp/bin/gh" "$tmp/bin/security"

SUPA_LOCAL="http://127.0.0.1:55321"

# correr <args...>: el script con un entorno local completo; EXTRA="VAR=valor ..." lo cambia. Deja rc, log y llamadas.
correr() {
  : >"$tmp/llamadas"
  # shellcheck disable=SC2086
  env -i PATH="$tmp/bin:/usr/bin:/bin" HOME="$tmp" FALSO_LLAMADAS="$tmp/llamadas" \
    E2E_SUPABASE_URL="$SUPA_LOCAL" E2E_SUPABASE_PUBLISHABLE_KEY="clave-publicable-de-prueba" \
    E2E_USER_ADMIN=admin E2E_PASS_ADMIN=secreto-admin \
    E2E_USER_COORDINADOR=coord E2E_PASS_COORDINADOR=secreto-coord \
    SIMULACRO_USER_A=repartidor SIMULACRO_PASS_A=secreto-repartidor \
    ${EXTRA:-} bash "$S" "$@" >"$tmp/log" 2>&1
  rc=$?
}

# caso <rc_esperado> <descripción> <args...>
caso() {
  local esperado="$1" desc="$2"
  shift 2
  total=$((total + 1))
  correr "$@"
  [ "$rc" = "$esperado" ] || { falla "$desc: rc=$rc (esperado $esperado)"; sed 's/^/    /' "$tmp/log" >&2; }
}

pasos() { cut -d' ' -f1 "$tmp/llamadas" | tr '\n' ' '; }
espera() { total=$((total + 1)); [ "$2" = "$3" ] || falla "$1: «$2» (esperado «$3»)"; }
contiene() { total=$((total + 1)); grep -qF "$2" "$tmp/log" || { falla "$1: falta «$2»"; sed 's/^/    /' "$tmp/log" >&2; }; }

# --- prod y uso -------------------------------------------------------------------------------------------------------
caso 3 "prod como ambiente" prod todo x
espera "prod no llama a nada" "$(pasos)" ""
caso 3 "prod en la carpeta" local todo "$tmp/PROD"
[ ! -d "$tmp/PROD" ] || falla "prod no crea la carpeta"
EXTRA="BASE_URL_API=https://api.lucglogistics.com" caso 3 "local con la API de fuera" local todo "$tmp/s0"
EXTRA="E2E_SUPABASE_URL=http://127.0.0.1:54321" caso 3 "local con el Supabase de otro proyecto" local todo "$tmp/s0"
espera "un destino ajeno no llama a nada" "$(pasos)" ""
caso 2 "sin argumentos"
caso 2 "ambiente desconocido" qa todo "$tmp/s0"
caso 2 "paso desconocido" local todos "$tmp/s0"
caso 2 "salida dentro del repo" local todo "scripts/salida-de-prueba"
[ ! -d scripts/salida-de-prueba ] || { falla "no crea la carpeta dentro del repo"; rmdir scripts/salida-de-prueba; }
EXTRA="E2E_PASS_COORDINADOR=" caso 1 "sin el coordinador" local todo "$tmp/s0"
contiene "dice qué variable falta" "E2E_PASS_COORDINADOR"

# --- pasos ------------------------------------------------------------------------------------------------------------
caso 0 "todo en verde" local todo "$tmp/s1"
espera "todo corre los cuatro pasos en orden" "$(pasos)" "preparar arranque dias cierre "
contiene "total de todo" "Compuerta 4.4: 8 ok, 0 fallos"
espera "la carpeta queda privada" "$(stat -c %a "$tmp/s1" 2>/dev/null || stat -f %Lp "$tmp/s1")" "700"
total=$((total + 1))
grep -q "secreto-" "$tmp/log" "$tmp/llamadas" && falla "una clave salió en la salida o en los argumentos"

caso 0 "otra corrida en la misma carpeta" local todo "$tmp/s1"
contiene "el total no acumula la corrida anterior" "Compuerta 4.4: 8 ok, 0 fallos"

EXTRA="FALSO_arranque=ok\nfallo\n FALSO_RC_arranque=1" caso 1 "un paso con fallos" local todo "$tmp/s2"
espera "los pasos siguientes no corren" "$(pasos)" "preparar arranque "
contiene "total con el fallo" "Compuerta 4.4: 3 ok, 1 fallos"
[ -f "$tmp/s2/resultados.txt" ] || falla "no conserva la carpeta"

EXTRA="FALSO_dias=ok\n FALSO_RC_dias=1" caso 1 "un paso que se cae sin anotar fallos" local todo "$tmp/s3"
contiene "el paso caído cuenta como fallo" "FALLÓ el paso dias no terminó"
contiene "total con el paso caído" "Compuerta 4.4: 5 ok, 1 fallos"

EXTRA="FALSO_dias=" caso 1 "un paso que no comprueba nada" local dias "$tmp/s4"
contiene "nada comprobado es un fallo" "FALLÓ el paso dias no comprobó nada"

caso 0 "un solo paso" local arranque "$tmp/s5"
espera "solo ese paso" "$(pasos)" "arranque "

if [ "$fallos" -gt 0 ]; then
  echo "compuerta-4-4: $fallos de $total comprobaciones fallaron" >&2
  exit 1
fi
echo "compuerta-4-4: OK ($total comprobaciones)"
