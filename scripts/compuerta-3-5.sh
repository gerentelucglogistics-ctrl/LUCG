#!/usr/bin/env bash
# Compuerta H3 de la fase 3.5 (sincronización idempotente, conflictos y bandeja del coordinador) contra dev (D-11..D-14):
#   bash scripts/compuerta-3-5.sh <preparar|tramo-a|salida|tramo-b|cerrar|tramo-c|verificar|aplicar> <salida>
# <salida> es la carpeta privada de la corrida, fuera del repo (chmod 700): corrida.json, codigos.html, lectura-db.json,
# evidencias/, resumen.md y los perfiles de los teléfonos emulados (perfil-a/, perfil-b/). No hay `todo`.
# Orden: preparar → tramo-a → salida → tramo-b → cerrar → tramo-c → verificar → aplicar. Desde el plan 23 (decisión del
# 2026-12-22: no hay teléfonos reales) los tramos A, B y C los juegan teléfonos emulados (A = Pixel 7 en Chromium,
# B = iPhone 15 en WebKit) con e2e/compuerta-3-5-telefonos.spec.ts; 03.5-H3-GUIA.md queda para la UAT con teléfonos
# reales (03.5-HUMAN-UAT.md).
#   preparar   siembra la cuenta de simulacro, los envíos E1..E4 de A (Android) y B (iPhone), sus hojas de hoy y la
#              asignación; deja codigos.html (scripts/etiquetas-prueba.cjs) para escanear desde la pantalla.
#   tramo-a    teléfonos emulados: ingreso y registro con red, recepción de los 5 bultos sin red, reapertura sin red,
#              «Todo subido» y «Reenviar lo último» (todo duplicado).
#   salida     tras «recepción lista»: comprueba la recepción sincronizada y registra la salida de las dos hojas.
#   tramo-b    teléfonos emulados: el guion sin red (E1 completa, E2 parcial, E3 novedad y segunda visita con cobro),
#              sube todo y deja E4 entregada sin red en la cola, sin subir.
#   cerrar     tras «conflicto listo»: retornos, FALTANTE de E4, legalización y regreso → hojas CERRADA.
#   tramo-c    teléfonos emulados: vuelve la red, E4 rechazada HOJA_CERRADA, «El coordinador lo revisa» y «Entendido».
#   verificar  tras «listo»: lee de la base de dev (solo lectura, por Railway) la hora GPS de las entregas y novedades y
#              la subida de las evidencias (la API no expone la prueba en /envios, WR-06 de 3.3), y comprueba por la
#              API estados, duplicados, pérdidas, evidencias, el conflicto de E4 y la hora GPS; baja una foto de E1 por
#              teléfono a <salida>/evidencias/.
#   aplicar    aplica en la consola «Conflictos» la entrega de E4 de cada teléfono y legaliza su recaudo.
# `verificar` y `aplicar` terminan con `just custodia-dev comparar --cuenta <cuenta>` (solo lectura) y fallan si hay
# distintos.
#
# Cada paso corre e2e/compuerta-3-5.spec.ts (proyecto compuerta-dev-3-5) con COMPUERTA_PASO; los tramos corren
# e2e/compuerta-3-5-telefonos.spec.ts con los proyectos compuerta-dev-3-5-a y compuerta-dev-3-5-b, uno tras otro. El entorno de Playwright
# se llena sin imprimir nada: URLs y clave publicable de dev desde las variables de GitHub (gh variable), el coordinador
# del simulacro (llavero: lucg-dev-simulacro-coordinador) y los repartidores A y B del simulacro (llavero:
# lucg-dev-simulacro-repartidor-a y lucg-dev-simulacro-repartidor-b; cuenta = usuario, clave = contraseña) y el bypass
# de Vercel de la consola y del driver (llavero: vercel-bypass-web, vercel-bypass-driver; opcionales).
#
# Solo dev: se niega (exit 3) si algún argumento menciona prod (regla 9), si el host de una URL de la web, del driver o
# de la API no es `*-dev.lucglogistics.com` con https, o si E2E_SUPABASE_URL no es `https://<ref>.supabase.co` con el
# ref del proyecto de dev (variable SUPABASE_PROJECT_REF del entorno dev de GitHub).
# Códigos: 0 ok, 1 fallo, 2 uso, 3 prod, 4 falta una entrada del llavero.
set -euo pipefail

for a in "$@"; do
  if [[ "$(printf '%s' "$a" | tr '[:upper:]' '[:lower:]')" == *prod* ]]; then
    echo "compuerta-3-5: argumento con «prod» rechazado; la compuerta solo corre en dev" >&2
    exit 3
  fi
done

uso() {
  echo "uso: bash scripts/compuerta-3-5.sh <preparar|tramo-a|salida|tramo-b|cerrar|tramo-c|verificar|aplicar> <carpeta-de-salida>" >&2
  exit 2
}
[ $# -eq 2 ] || uso
case "$1" in
  preparar|tramo-a|salida|tramo-b|cerrar|tramo-c|verificar|aplicar) ;;
  *) uso ;;
esac
PASO="$1"

cd "$(dirname "${BASH_SOURCE[0]}")/.."
RAIZ="$(pwd -P)"
NUEVA=0
[ -d "$2" ] || NUEVA=1
mkdir -p "$2"
SALIDA="$(cd "$2" && pwd -P)"
case "$SALIDA/" in
  "$RAIZ"/*)
    [ "$NUEVA" -eq 0 ] || rmdir "$SALIDA"
    echo "compuerta-3-5: la salida debe estar fuera del repo" >&2
    exit 1
    ;;
esac
chmod 700 "$SALIDA"
# Lo que deja la corrida (estado, códigos, lectura de la base, fotos, resumen) solo lo lee quien corre la compuerta.
umask 077

# --- entorno de Playwright contra dev (nada se imprime) ---------------------------------------------------------
llavero() { security find-generic-password -s "$1" -w 2>/dev/null; }
cuenta_llavero() {
  security find-generic-password -s "$1" 2>/dev/null | sed -n 's/^ *"acct"<blob>="\(.*\)"$/\1/p'
}
variable() { gh variable get "$1" 2>/dev/null; }
variable_dev() { gh variable get "$1" --env dev 2>/dev/null; }

# Host de una URL https (sin esquema, ruta, usuario ni puerto), en minúsculas; vacío si no es https.
host_https() {
  local resto
  case "$1" in https://*) ;; *) return 0 ;; esac
  resto="${1#https://}"
  resto="${resto%%[/?#]*}"
  resto="${resto##*@}"
  printf '%s' "${resto%%:*}" | tr '[:upper:]' '[:lower:]'
}

# exit 3 si una URL no es de dev: se mira el host completo, no un «-dev.» en cualquier parte (ruta, consulta).
solo_dev() {
  local u host ref
  for u in "$BASE_URL_WEB" "$BASE_URL_DRIVER" "$BASE_URL_API"; do
    host="$(host_https "$u")"
    [[ "$host" =~ ^[a-z0-9-]+-dev\.lucglogistics\.com$ ]] ||
      { echo "compuerta-3-5: una URL de la web, del driver o de la API no es de dev" >&2; exit 3; }
  done
  ref="$(variable_dev SUPABASE_PROJECT_REF | tr '[:upper:]' '[:lower:]')"
  [[ "$ref" =~ ^[a-z0-9]+$ ]] || { echo "compuerta-3-5: falta SUPABASE_PROJECT_REF del entorno dev" >&2; exit 1; }
  [ "$(host_https "$E2E_SUPABASE_URL")" = "${ref}.supabase.co" ] ||
    { echo "compuerta-3-5: E2E_SUPABASE_URL no es el proyecto de Supabase de dev" >&2; exit 3; }
}

# Usuario y clave de una entrada del llavero en dos variables; sin la entrada, exit 4 con su nombre.
desde_llavero() {
  local entrada="$1" var_usuario="$2" var_clave="$3"
  printf -v "$var_usuario" '%s' "$(cuenta_llavero "$entrada" || true)"
  printf -v "$var_clave" '%s' "$(llavero "$entrada" || true)"
  if [ -z "${!var_usuario}" ] || [ -z "${!var_clave}" ]; then
    echo "compuerta-3-5: falta ${entrada} en el llavero (ver 03.5-H3-GUIA.md)" >&2
    exit 4
  fi
}

entorno() {
  local v
  desde_llavero lucg-dev-simulacro-coordinador E2E_USER_ADMIN E2E_PASS_ADMIN
  desde_llavero lucg-dev-simulacro-repartidor-a SIMULACRO_USER_A SIMULACRO_PASS_A
  desde_llavero lucg-dev-simulacro-repartidor-b SIMULACRO_USER_B SIMULACRO_PASS_B

  SIMULACRO_SALIDA="$SALIDA"
  BASE_URL_WEB="$(variable URL_WEB_DEV)"
  BASE_URL_DRIVER="$(variable URL_DRIVER_DEV)"
  BASE_URL_API="$(variable API_URL_DEV)"
  E2E_SUPABASE_URL="$(variable E2E_SUPABASE_URL)"
  E2E_SUPABASE_PUBLISHABLE_KEY="$(variable E2E_SUPABASE_PUBLISHABLE_KEY)"
  VERCEL_BYPASS_WEB="$(llavero vercel-bypass-web || true)"
  VERCEL_BYPASS_DRIVER="$(llavero vercel-bypass-driver || true)"
  for v in BASE_URL_WEB BASE_URL_DRIVER BASE_URL_API E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY; do
    [ -n "${!v}" ] || { echo "compuerta-3-5: falta ${v}" >&2; exit 1; }
  done
  solo_dev
  export SIMULACRO_SALIDA BASE_URL_WEB BASE_URL_DRIVER BASE_URL_API E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY \
    E2E_USER_ADMIN E2E_PASS_ADMIN VERCEL_BYPASS_WEB VERCEL_BYPASS_DRIVER \
    SIMULACRO_USER_A SIMULACRO_PASS_A SIMULACRO_USER_B SIMULACRO_PASS_B
}

paso() {
  echo "compuerta-3-5: paso $1"
  case "$1" in
    # Teléfonos emulados: un proyecto por teléfono, en serie (cada uno anota su tramo en corrida.json).
    tramo-*)
      COMPUERTA_PASO="$1" pnpm exec playwright test --project=compuerta-dev-3-5-a --project=compuerta-dev-3-5-b \
        --workers=1 --reporter=line compuerta-3-5-telefonos
      ;;
    *) COMPUERTA_PASO="$1" pnpm exec playwright test --project=compuerta-dev-3-5 --reporter=line compuerta-3-5.spec ;;
  esac
}

# Cuenta de la corrida (uuid) leída de corrida.json.
cuenta_corrida() {
  local cuenta
  cuenta="$(node -p 'require(process.argv[1]).cuenta_id' "$SALIDA/corrida.json")"
  [[ "$cuenta" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]] ||
    { echo "compuerta-3-5: corrida.json no trae la cuenta de la corrida" >&2; exit 1; }
  printf '%s' "$cuenta"
}

# Pantalla de códigos (D-12): un Code128 por bulto, agrupado por teléfono y envío, para escanear desde el portátil.
codigos() {
  local -a pares=()
  local linea
  while IFS= read -r linea; do pares+=("$linea"); done < <(node -e '
    const c = require(process.argv[1]);
    for (const [t, tel] of Object.entries(c.telefonos))
      for (const [k, e] of Object.entries(tel.envios))
        e.bultos.forEach((b, i) => console.log(`Teléfono ${t} (${tel.sistema}) · ${k} · bulto ${i + 1} de ${e.bultos.length}=${b.codigo}`));
  ' "$SALIDA/corrida.json")
  [ "${#pares[@]}" -eq 10 ] || { echo "compuerta-3-5: la corrida no trae los 10 bultos" >&2; exit 1; }
  node scripts/etiquetas-prueba.cjs --html "$SALIDA/codigos.html" "${pares[@]}"
  echo "compuerta-3-5: códigos para escanear en $SALIDA/codigos.html"
}

# Lectura de la base de dev, solo lectura y contexto de sistema, con el entorno del servicio api de Railway dev: hora
# GPS (sin coordenadas) de los INTENTO_EXITOSO e INTENTO_FALLIDO de la cuenta y la subida de sus evidencias. La API no
# las expone en /envios/{id} (WR-06 de 3.3). Python se niega fuera de dev (ambiente_permitido de cli_custodia + APP_ENV).
LECTURA_PY='
import json, os, sys, uuid
from sqlalchemy import text
from app.core.db import SessionLocal, fijar_contexto
from app.modules.envios.cli_custodia import ambiente_permitido
if os.environ.get("APP_ENV", "").strip().lower() != "dev" or not ambiente_permitido(sys.argv[1:]):
    print("lectura: solo corre en dev (regla 9)", file=sys.stderr)
    sys.exit(3)
cuenta = uuid.UUID(sys.argv[1])
iso = lambda x: None if x is None else x.isoformat()
with SessionLocal() as s, s.begin():
    s.execute(text("set transaction read only"))
    fijar_contexto(s, None)
    eventos = s.execute(text(
        "select id::text, envio_id::text, bulto_id::text, tipo::text, actor_id::text, hora_dispositivo,"
        " payload -> :g ->> :h as gps_hora"
        " from app.eventos where cuenta_id = :c and tipo::text in (:a, :b)"
        " order by hora_servidor, id"),
        {"c": cuenta, "g": "gps", "h": "hora", "a": "INTENTO_EXITOSO", "b": "INTENTO_FALLIDO"}).mappings().all()
    evidencias = s.execute(text(
        "select id::text, envio_id::text, clase, subida_en, conflicto_id is not null as de_conflicto"
        " from app.evidencias_entrega where cuenta_id = :c"), {"c": cuenta}).mappings().all()
json.dump({
    "eventos": [{**dict(e), "hora_dispositivo": iso(e["hora_dispositivo"])} for e in eventos],
    "evidencias": [{**dict(e), "subida_en": iso(e["subida_en"])} for e in evidencias],
}, sys.stdout)
'

lectura_db() {
  local cuenta tmp
  cuenta="$(cuenta_corrida)"
  tmp="$SALIDA/lectura-db.json.tmp"
  echo "compuerta-3-5: lectura de la base de dev (solo lectura) de la cuenta de la corrida"
  LECTURA_PY="$LECTURA_PY" ./scripts/railway-dev.sh run --service api -- \
    sh -c 'cd apps/api && uv run python -c "$LECTURA_PY" "$@"' lectura "$cuenta" >"$tmp" ||
    { rm -f "$tmp"; echo "compuerta-3-5: falló la lectura de la base de dev" >&2; exit 1; }
  node -e 'const d = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8")); if (!Array.isArray(d.eventos) || !Array.isArray(d.evidencias)) process.exit(1)' "$tmp" ||
    { rm -f "$tmp"; echo "compuerta-3-5: la lectura de la base no es JSON válido" >&2; exit 1; }
  mv "$tmp" "$SALIDA/lectura-db.json"
}

# Re-deriva la custodia de los envíos de la cuenta de la corrida y la compara con la proyección (solo lectura).
custodia() {
  local cuenta resultado
  cuenta="$(cuenta_corrida)"
  echo "compuerta-3-5: custodia-dev comparar de la cuenta de la corrida"
  resultado="$(just custodia-dev comparar --cuenta "$cuenta")" || { echo "$resultado"; echo "compuerta-3-5: la custodia tiene distintos" >&2; exit 1; }
  echo "$resultado"
  grep -q 'distintos: 0$' <<<"$resultado" || { echo "compuerta-3-5: la comparación no reportó 0 distintos" >&2; exit 1; }
  printf -- '- custodia-dev comparar (%s): %s\n' "$PASO" "$(grep 'distintos:' <<<"$resultado")" >>"$SALIDA/resumen.md"
}

entorno
if [ "$PASO" = verificar ]; then lectura_db; fi
paso "$PASO"
case "$PASO" in
  preparar) codigos ;;
  verificar|aplicar)
    custodia
    echo "compuerta-3-5: resumen en $SALIDA/resumen.md"
    ;;
esac
