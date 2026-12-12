#!/usr/bin/env bash
# Regresión de scripts/compuerta-3-1.sh (WR-06 de la revisión de 3.1): sin red. `gh`, `security` y `pnpm` son falsos
# (carpeta temporal al frente del PATH): las variables de GitHub salen del entorno de la prueba y Playwright no corre.
# Comprueba que la compuerta se niega (exit 3) si una URL no es de dev por su host o si E2E_SUPABASE_URL no es el
# proyecto de dev, y que con todo de dev sigue hasta el paso.
set -uo pipefail
cd "$(dirname "$0")/../.."
RAIZ="$(pwd -P)"
S="$RAIZ/scripts/compuerta-3-1.sh"
fallos=0
total=0

falla() { echo "FALLA: $1"; fallos=$((fallos + 1)); }

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin" "$tmp/salida"

# gh variable get NOMBRE [--env dev]: el valor de FALSO_NOMBRE o, con --env dev, de FALSO_DEV_NOMBRE.
cat >"$tmp/bin/gh" <<'FIN'
#!/usr/bin/env bash
[ "$1 $2" = "variable get" ] || exit 1
nombre="FALSO_$3"
[ "${4:-}" = "--env" ] && nombre="FALSO_DEV_$3"
[ -n "${!nombre:-}" ] || exit 1
printf '%s\n' "${!nombre}"
FIN
# security find-generic-password -s ENTRADA [-w]: clave con -w; si no, la línea de la cuenta.
cat >"$tmp/bin/security" <<'FIN'
#!/usr/bin/env bash
for a in "$@"; do [ "$a" = "-w" ] && { echo "clave-de-prueba"; exit 0; }; done
echo '    "acct"<blob>="usuario-de-prueba"'
FIN
printf '#!/usr/bin/env bash\necho "pnpm falso: $*"\n' >"$tmp/bin/pnpm"
chmod +x "$tmp/bin/gh" "$tmp/bin/security" "$tmp/bin/pnpm"

WEB="https://app-dev.lucglogistics.com"
DRIVER="https://repartidor-dev.lucglogistics.com"
API="https://api-dev.lucglogistics.com"
REF="refdeprueba"
SUPA="https://${REF}.supabase.co"

# caso <rc_esperado> <descripción> <web> <driver> <api> <supabase> [ref]
caso() {
  local esperado="$1" desc="$2" rc
  total=$((total + 1))
  env -i PATH="$tmp/bin:/usr/bin:/bin" HOME="$tmp" \
    FALSO_URL_WEB_DEV="$3" FALSO_URL_DRIVER_DEV="$4" FALSO_API_URL_DEV="$5" \
    FALSO_E2E_SUPABASE_URL="$6" FALSO_E2E_SUPABASE_PUBLISHABLE_KEY="sb_publishable_prueba" \
    FALSO_DEV_SUPABASE_PROJECT_REF="${7-$REF}" \
    bash "$S" hoja "$tmp/salida" >"$tmp/log" 2>&1
  rc=$?
  [ "$rc" = "$esperado" ] || { falla "$desc: rc=$rc (esperado $esperado)"; sed 's/^/    /' "$tmp/log"; }
}

caso 0 "todo de dev" "$WEB" "$DRIVER" "$API" "$SUPA"
grep -q "pnpm falso: exec playwright" "$tmp/log" || falla "todo de dev: no llegó al paso"
caso 0 "host en mayúsculas y con ruta" "https://APP-DEV.lucglogistics.com/consola" "$DRIVER" "$API/" "$SUPA/"

caso 3 "supabase de otro proyecto" "$WEB" "$DRIVER" "$API" "https://otroproyecto.supabase.co"
caso 3 "supabase con el ref en la ruta" "$WEB" "$DRIVER" "$API" "https://otroproyecto.supabase.co/${REF}.supabase.co"
caso 3 "supabase sin https" "$WEB" "$DRIVER" "$API" "http://${REF}.supabase.co"
caso 3 "web con -dev. solo en la ruta" "https://app.lucglogistics.com/x-dev.y" "$DRIVER" "$API" "$SUPA"
caso 3 "api con -dev. en la consulta" "$WEB" "$DRIVER" "https://api.lucglogistics.com/?a=b-dev.c" "$SUPA"
caso 3 "driver en otro dominio" "$WEB" "https://repartidor-dev.ejemplo.com" "$API" "$SUPA"
caso 3 "web con usuario que imita dev" "$WEB" "https://app-dev.lucglogistics.com@app.lucglogistics.com" "$API" "$SUPA"
caso 1 "sin el ref de dev" "$WEB" "$DRIVER" "$API" "$SUPA" ""

if [ "$fallos" -gt 0 ]; then
  echo "compuerta-3-1: $fallos de $total casos fallaron" >&2
  exit 1
fi
echo "compuerta-3-1: OK ($total casos)"
