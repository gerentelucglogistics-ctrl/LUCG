#!/usr/bin/env bash
# Acta de dominio en PDF (D-05): bash scripts/acta-pdf.sh <carpeta-de-salida-fuera-del-repo>
# Concatena acta.md + estados + transiciones + catalogos + reglas-imile + riesgos-abiertos + firma.md,
# quita los bloques mermaid, renderiza con `gh api markdown` y genera el PDF con Playwright.
# ACTA_DOMINIO (opcional): directorio de estados/transiciones/catalogos/reglas-imile/riesgos-abiertos (por defecto docs/dominio).
# Códigos: 0 ok, 1 fallo, 2 uso.
set -euo pipefail

if [ $# -ne 1 ]; then
  echo "uso: bash scripts/acta-pdf.sh <carpeta-de-salida>" >&2
  exit 2
fi

cd "$(dirname "${BASH_SOURCE[0]}")/.."
RAIZ="$(pwd -P)"
SALIDA="$(cd "$1" && pwd -P)" || { echo "acta: carpeta de salida inválida" >&2; exit 1; }
case "$SALIDA/" in
  "$RAIZ"/*) echo "acta: la salida debe estar fuera del repo (D-22)" >&2; exit 1 ;;
esac

DOM="${ACTA_DOMINIO:-docs/dominio}"
ARCHIVOS=(
  docs/dominio/acta/acta.md
  "$DOM/estados.md"
  "$DOM/transiciones.md"
  "$DOM/catalogos.md"
  "$DOM/reglas-imile.md"
  "$DOM/riesgos-abiertos.md"
  docs/dominio/acta/firma.md
)
for f in "${ARCHIVOS[@]}"; do
  [ -f "$f" ] || { echo "acta: falta $f" >&2; exit 1; }
done

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

for f in "${ARCHIVOS[@]}"; do
  awk '/^```mermaid/ { skip=1; next } skip && /^```/ { skip=0; next } !skip { print }' "$f"
  echo
done > "$TMP/acta-completa.md"

cd "$TMP"
gh api markdown -F mode=gfm -F text=@acta-completa.md > cuerpo.html
cd "$RAIZ"

PDF="$SALIDA/acta-dominio-0.2-$(git rev-parse --short HEAD).pdf"
node scripts/acta-pdf.cjs "$TMP/cuerpo.html" "$PDF"
echo "$PDF"
shasum -a 256 "$PDF"
