#!/usr/bin/env bash
# Ensayo LOCAL de la compuerta H1 (plan 1.5-13, D-12): corre el proyecto compuerta-dev de Playwright contra la base local
# con las fixtures anonimizadas como «archivos privados» y un CSV sintético de equivalencias, y verifica por máquina el
# código de salida y los mensajes de cada corrida. El mismo recorrido se hace después en dev con los archivos reales (plan 15).
#
# Uso (con la base local, la API y la web levantadas; las variables solo son de esta corrida):
#   SUPABASE_SECRET_KEY=... E2E_USER_ADMIN=... E2E_PASS_ADMIN=... E2E_SUPABASE_URL=... E2E_SUPABASE_PUBLISHABLE_KEY=... \
#   DATABASE_URL=... SUPABASE_JWKS_URL=... BASE_URL_WEB=http://localhost:5173 BASE_URL_API=http://localhost:8011 \
#   ./scripts/compuerta-ensayo.sh
#
# Garantías (T-01.5-65):
# - Solo localhost: sale con código 2 si la web, la API, Supabase o la base no son localhost/127.0.0.1.
# - `supabase db reset` solo actúa sobre el stack local de la CLI. Se hace al empezar y al terminar (trap, también si
#   falla), seguido de `just sembrar-local` para recrear el usuario de e2e. El reset reinicia los contenedores y mata a
#   los workers que estuvieran corriendo: el script levanta el suyo y lo detiene al salir; si usas `just dev`, reinicia
#   su worker después.
# - Carpetas temporales con mktemp -d, fuera del repo; el CSV y la salida nunca entran al repo.
# - Imprime solo nombres de corrida, códigos y conteos; los DA y nombres del CSV se buscan en la salida con grep -F -f.
# - Códigos: 0 ok, 1 una comprobación falló, 2 uso o entorno incorrecto.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
RAIZ="$(pwd -P)"

uso() { echo "ensayo: $1" >&2; exit 2; }
PASO="entorno"
fallo() { echo "ensayo: fallo en $1" >&2; exit 1; }

es_local() { [[ "$1" =~ ^https?://(localhost|127\.0\.0\.1)(:[0-9]+)?(/|$) ]]; }

# --- 1. Entorno: solo localhost y la API local viva ---------------------------------------------------------------
for v in SUPABASE_SECRET_KEY E2E_USER_ADMIN E2E_PASS_ADMIN E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY DATABASE_URL SUPABASE_JWKS_URL; do
  [ -n "${!v:-}" ] || uso "falta ${v} en el entorno"
done
export BASE_URL_WEB="${BASE_URL_WEB:-http://localhost:5173}"
export BASE_URL_API="${BASE_URL_API:-http://localhost:8000}"
export SUPABASE_URL="${SUPABASE_URL:-$E2E_SUPABASE_URL}"
export SUPABASE_SERVICE_KEY="${SUPABASE_SERVICE_KEY:-$SUPABASE_SECRET_KEY}"
for u in "$BASE_URL_WEB" "$BASE_URL_API" "$E2E_SUPABASE_URL" "$SUPABASE_URL"; do
  es_local "$u" || uso "solo se ensaya contra localhost o 127.0.0.1 (una URL no lo es)"
done
[[ "$DATABASE_URL" == *"@127.0.0.1:"* || "$DATABASE_URL" == *"@localhost:"* ]] || uso "DATABASE_URL no es la base local"
salud="$(curl -sf "${BASE_URL_API}/api/v1/health")" || uso "la API local no responde"
echo "$salud" | grep -q '"db": *true' || uso "la API local no tiene conexión a la base"
curl -sf -o /dev/null "$BASE_URL_WEB" || uso "la web local no responde"

CUENTA_REAL="00000000-0000-0000-0000-000000000001"   # cuenta IMILE del seed: hace de cuenta «real»
CUENTA_E2E="00000000-0000-0000-0000-0000000000e2"    # cuenta «IMILE E2E» local: usa el conector por su nombre
# Meses de las fixtures (entregas_mes.xlsx: 2026-10; entregas_dia.xlsx: 2026-11), en el orden de cierre (R26).
PERIODOS="2026-10,2026-11"
export CUENTA_IMILE_REAL="$CUENTA_REAL" E2E_CUENTA_IMILE="$CUENTA_E2E" COMPUERTA_PERIODOS="$PERIODOS"

# --- 2. Carpeta temporal fuera del repo y limpieza garantizada ---------------------------------------------------------
TMP="$(mktemp -d "${TMPDIR:-/tmp}/compuerta-ensayo.XXXXXX")"
TMP="$(cd "$TMP" && pwd -P)"
case "$TMP/" in "$RAIZ/"*) rm -rf "$TMP"; uso "la carpeta temporal quedó dentro del repo" ;; esac
export IMILE_ARCHIVOS_PRIVADOS="$TMP/archivos" IMILE_SALIDA_PRIVADA="$TMP/salida"

reiniciar_base() {
  supabase db reset >/dev/null 2>&1 && just sembrar-local >/dev/null 2>&1
}

WORKER=""
limpiar() {
  local rc=$?
  trap - EXIT
  [ -z "$WORKER" ] || kill -- "-$WORKER" 2>/dev/null || true
  rm -rf "$TMP" "${TMPDIR:-/tmp}/lucg-compuerta-dev"
  reiniciar_base || echo "ensayo: no se pudo reiniciar la base local" >&2
  exit "$rc"
}
trap limpiar EXIT

ANTES="$(git status --porcelain --untracked-files=all)"

PASO="base local"
reiniciar_base || fallo "$PASO"
for _ in $(seq 1 30); do
  curl -sf "${BASE_URL_API}/api/v1/health" | grep -q '"db": *true' && break
  sleep 2
done
curl -sf "${BASE_URL_API}/api/v1/health" | grep -q '"db": *true' || fallo "$PASO (la API no volvió a conectarse)"

PASO="worker"
set -m
(cd apps/api && PYTHONPATH=. exec uv run procrastinate --app app.jobs.worker.app worker >"$TMP/worker.log" 2>&1) &
WORKER=$!
set +m

# --- 3. Cuenta E2E, archivos privados y CSV sintéticos ---------------------------------------------------------------
PASO="cuenta E2E"
cat >"$TMP/cuenta-e2e.sql" <<SQL
with cuenta as (
  insert into app.cuentas (id, tipo, nombre) values ('${CUENTA_E2E}', 'ALIADO', 'IMILE E2E') on conflict do nothing returning id
)
insert into app.contratos (cuenta_id, vigente_desde, modalidad_legal, operador_responsable, reglas)
select '${CUENTA_E2E}', c.vigente_desde, c.modalidad_legal, c.operador_responsable, c.reglas
from app.contratos c where c.cuenta_id = '${CUENTA_REAL}'
and not exists (select 1 from app.contratos where cuenta_id = '${CUENTA_E2E}')
limit 1;
SQL
supabase db query -f "$TMP/cuenta-e2e.sql" >/dev/null 2>&1 || fallo "$PASO"

PASO="archivos y CSV"
mkdir -p "$TMP/archivos"
FIX="$RAIZ/apps/api/tests/fixtures/imile"
cp "$FIX/llegada.xlsx" "$FIX/entregas_mes.xlsx" "$FIX/entregas_dia.xlsx" "$TMP/archivos/"
GEN=(uv run python scripts/imile_ensayo_csv.py)
(cd apps/api && "${GEN[@]}" --salida "$TMP/eq.csv" "$TMP/archivos/entregas_mes.xlsx" "$TMP/archivos/entregas_dia.xlsx") || fallo "$PASO"
(cd apps/api && "${GEN[@]}" --omitir 1 --salida "$TMP/eq-incompleto.csv" "$TMP/archivos/entregas_mes.xlsx" "$TMP/archivos/entregas_dia.xlsx") || fallo "$PASO"
# Lo que nunca debe aparecer en la salida de Playwright: cada DA y cada nombre del CSV.
awk -F, 'NR > 1 { if ($1 != "") print $1; if ($4 != "") print $4 }' "$TMP/eq.csv" | sort -u >"$TMP/prohibidos.txt"
[ -s "$TMP/prohibidos.txt" ] || fallo "$PASO (lista de valores prohibidos vacía)"

PASO="carga en la cuenta E2E"
# Como la cuenta e2e de dev, «IMILE E2E» queda con entregas: sus DA pendientes bloquean el cierre hasta que la fase cerrar los marca.
pnpm exec playwright test --project=consola-imile consola-imile --grep "se sube dos veces" --reporter=list >"$TMP/e2e-carga.log" 2>&1 \
  || { tail -n 15 "$TMP/e2e-carga.log" >&2; fallo "$PASO"; }
echo "ensayo: cuenta E2E con su carga: ok"

# --- 4. Corridas -------------------------------------------------------------------------------------------------------
# corrida <nombre> <fase> <csv> [CONFIRMAR_CIERRE]: deja el código en CODIGO y la salida en $TMP/<nombre>.log
corrida() {
  local confirmar="${4:-}"
  CODIGO=0
  env COMPUERTA_FASE="$2" IMILE_EQUIVALENCIAS_PRIVADAS="$3" ${confirmar:+CONFIRMAR_CIERRE="$confirmar"} \
    pnpm exec playwright test --project=compuerta-dev --reporter=list >"$TMP/$1.log" 2>&1 || CODIGO=$?
  echo "ensayo: corrida $1 -> código $CODIGO"
}

unset CONFIRMAR_CIERRE

PASO="corrida A (fallo controlado)"
corrida A borrador "$TMP/eq-incompleto.csv"
[ "$CODIGO" -ne 0 ] || fallo "$PASO: debía fallar"
grep -q "DA pendientes sin fila en el CSV privado: 1" "$TMP/A.log" || fallo "$PASO: falta el mensaje con el conteo"
! grep -qiF -f "$TMP/prohibidos.txt" "$TMP/A.log" || fallo "$PASO: la salida contiene DA o nombres del CSV"
echo "ensayo: A falla con «DA pendientes sin fila en el CSV privado: 1» y sin datos del CSV"

PASO="corrida B (borrador)"
corrida B borrador "$TMP/eq.csv"
[ "$CODIGO" -eq 0 ] || { tail -n 25 "$TMP/B.log" >&2; fallo "$PASO"; }
! grep -qiF -f "$TMP/prohibidos.txt" "$TMP/B.log" || fallo "$PASO: la salida contiene DA o nombres del CSV"
[ -s "$IMILE_SALIDA_PRIVADA/cifras.json" ] || fallo "$PASO: falta cifras.json"
for p in ${PERIODOS//,/ }; do
  for f in "reporte-$p.json" "liquidacion-$p.json"; do
    [ -s "$IMILE_SALIDA_PRIVADA/$f" ] || fallo "$PASO: falta un JSON de salida"
  done
  jq -e '.pendientes.das == 0 and ([.por_repartidor[].entregas_por_generar] | add // 0) == 0' \
    "$IMILE_SALIDA_PRIVADA/liquidacion-$p.json" >/dev/null || fallo "$PASO: periodo $p con pendientes o cargos por generar"
  echo "ensayo: periodo $p con pendientes 0 y por_generar 0"
  (cd apps/api && uv run python scripts/imile_reconteo.py contar \
      --entregas "$TMP/archivos/entregas_mes.xlsx" "$TMP/archivos/entregas_dia.xlsx" \
      --llegada "$TMP/archivos/llegada.xlsx" --equivalencias "$TMP/eq.csv" --periodo "$p" \
      --salida "$TMP/reconteo-$p.json" >/dev/null) || fallo "$PASO: reconteo de $p"
  CMP="$(cd apps/api && uv run python scripts/imile_reconteo.py comparar --reconteo "$TMP/reconteo-$p.json" \
      --reporte-api "$IMILE_SALIDA_PRIVADA/reporte-$p.json" --liquidacion-api "$IMILE_SALIDA_PRIVADA/liquidacion-$p.json")" \
    || fallo "$PASO: el reconteo de $p difiere de la API"
  [ "$(echo "$CMP" | grep -E '^diferencias=')" = "diferencias=0" ] || fallo "$PASO: periodo $p con diferencias"
  echo "ensayo: periodo $p diferencias=0"
done

PASO="corrida C (cerrar sin confirmar)"
corrida C cerrar "$TMP/eq.csv"
[ "$CODIGO" -eq 0 ] || { tail -n 25 "$TMP/C.log" >&2; fallo "$PASO"; }
grep -q "falta CONFIRMAR_CIERRE=si" "$TMP/C.log" || fallo "$PASO: falta el aviso de que no se cierra"
[ ! -e "$IMILE_SALIDA_PRIVADA/cierre-2026-10.json" ] || fallo "$PASO: cerró sin confirmación"
echo "ensayo: C salta el cierre sin CONFIRMAR_CIERRE=si"

PASO="corrida D (cerrar)"
corrida D cerrar "$TMP/eq.csv" si
[ "$CODIGO" -eq 0 ] || { tail -n 25 "$TMP/D.log" >&2; fallo "$PASO"; }
for p in ${PERIODOS//,/ }; do
  jq -e '.estado == "CERRADO" and (.huella | length) > 0' "$IMILE_SALIDA_PRIVADA/cierre-$p.json" >/dev/null \
    || fallo "$PASO: el periodo $p no quedó CERRADO con huella"
  echo "ensayo: periodo $p CERRADO con huella"
done

# --- 5. Nada nuevo en el repo ------------------------------------------------------------------------------------------
PASO="árbol de trabajo"
[ "$(git status --porcelain --untracked-files=all)" = "$ANTES" ] || fallo "$PASO: la corrida dejó archivos en el repo"

echo "ensayo: ok"
