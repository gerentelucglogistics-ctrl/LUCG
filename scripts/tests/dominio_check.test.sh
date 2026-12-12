#!/usr/bin/env bash
# Regresión de scripts/tests/dominio_check.py con catálogos de migraciones posteriores a 0005 (fases 2.5 y 3.1).
# Cada caso corre sobre una copia temporal (DOMINIO_RAIZ) de lo que el verificador lee; el repo no se toca.
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
VERIFICADOR="${RAIZ}/scripts/tests/dominio_check.py"
MIG_0020="supabase/migrations/20261215000000_0020_clasificacion_inventario.sql"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
fallos=0

copia() { # nombre -> imprime la ruta de una copia nueva con lo que lee el verificador
  local destino="${TMP}/$1"
  mkdir -p "${destino}/supabase" "${destino}/.claude/skills" "${destino}/apps/api/tests/fixtures/imile" \
    "${destino}/.planning/phases"
  cp -R "${RAIZ}/docs" "${destino}/docs"
  cp -R "${RAIZ}/supabase/migrations" "${destino}/supabase/migrations"
  cp "${RAIZ}/supabase/seed.sql" "${destino}/supabase/seed.sql"
  cp -R "${RAIZ}/.claude/skills/lucg-dominio" "${destino}/.claude/skills/lucg-dominio"
  cp "${RAIZ}/apps/api/tests/fixtures/imile/README.md" "${destino}/apps/api/tests/fixtures/imile/README.md"
  if [ -d "${RAIZ}/.planning/phases/00.2-dominio" ]; then
    cp -R "${RAIZ}/.planning/phases/00.2-dominio" "${destino}/.planning/phases/00.2-dominio"
  fi
  echo "$destino"
}

quitar_lineas() { # archivo patrón: borra las líneas que contienen el patrón (sin sed -i, portable)
  grep -v -- "$2" "$1" > "$1.tmp" || true
  mv "$1.tmp" "$1"
}

caso() { # nombre rc_esperado (0 | no0) raíz [texto que debe aparecer en la salida]
  local nombre="$1" esperado="$2" raiz="$3" texto="${4:-}" salida rc=0
  salida=$(DOMINIO_RAIZ="$raiz" python3 -I "$VERIFICADOR" 2>&1) || rc=$?
  if { [ "$esperado" = 0 ] && [ "$rc" != 0 ]; } || { [ "$esperado" = no0 ] && [ "$rc" = 0 ]; }; then
    echo "FALLA ${nombre}: rc=${rc} (esperado ${esperado})"; echo "$salida"; fallos=$((fallos + 1)); return
  fi
  if [ -n "$texto" ] && ! grep -q -- "$texto" <<<"$salida"; then
    echo "FALLA ${nombre}: la salida no menciona «${texto}»"; echo "$salida"; fallos=$((fallos + 1)); return
  fi
  echo "ok ${nombre}"
}

# 1. Copia fiel: catalogos.md y la 0020 traen NO_UBICADO.
caso "copia fiel del repo" 0 "$(copia fiel)"

# 2. La 0020 sin el insert de NO_UBICADO: el documento tiene un código que ninguna migración crea.
r="$(copia sin_insert)"
quitar_lineas "${r}/${MIG_0020}" "'NO_UBICADO'"
caso "0020 sin NO_UBICADO" no0 "$r" "motivos_bloqueo"

# 3. catalogos.md sin NO_UBICADO pero la 0020 sí: la migración tiene un código que el documento no lista.
r="$(copia sin_doc)"
quitar_lineas "${r}/docs/dominio/catalogos.md" "| NO_UBICADO |"
caso "catalogos.md sin NO_UBICADO" no0 "$r" "motivos_bloqueo"

# 4. catalogos.md sin FURGON pero la 0021 sí (fase 3.1): también se comparan los catálogos de la 0021.
r="$(copia sin_furgon)"
quitar_lineas "${r}/docs/dominio/catalogos.md" "| FURGON |"
caso "catalogos.md sin FURGON" no0 "$r" "tipos_vehiculo"

if [ "$fallos" -ne 0 ]; then
  echo "dominio_check.test: ${fallos} fallos"; exit 1
fi
echo "dominio_check.test: OK (4 casos)"
