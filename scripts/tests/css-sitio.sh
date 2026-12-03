#!/usr/bin/env bash
# D-20: el CSS compilado del sitio público no cambia con los tokens nuevos de packages/ui.
# Construye apps/site con el tokens.css actual y con el de una referencia (por defecto origin/dev),
# y compara la lista de variables CSS emitidas. Sale 0 si son idénticas, 1 si no.
# Uso: bash scripts/tests/css-sitio.sh [ref]
set -euo pipefail
cd "$(dirname "$0")/../.."

REF="${1:-origin/dev}"
TOKENS="packages/ui/src/tokens.css"
TMP="$(mktemp -d)"
RESPALDO="$TMP/tokens.actual.css"
cp "$TOKENS" "$RESPALDO"
trap 'cp "$RESPALDO" "$TOKENS"; rm -rf "$TMP"' EXIT

variables() {
  rm -rf apps/site/.next
  pnpm --filter @lucg/site build >/dev/null
  find apps/site/.next/static -name "*.css" -exec cat {} + | grep -oE -- '--[a-z0-9-]+:[^;}]*' | sort -u
}

variables >"$TMP/actual.txt"
git show "$REF:$TOKENS" >"$TOKENS"
variables >"$TMP/referencia.txt"

if diff -u "$TMP/referencia.txt" "$TMP/actual.txt"; then
  echo "OK: el CSS del sitio es igual al de $REF ($(wc -l <"$TMP/actual.txt" | tr -d ' ') variables)"
else
  echo "FALLA: el CSS del sitio cambió respecto de $REF (D-20)" >&2
  exit 1
fi
