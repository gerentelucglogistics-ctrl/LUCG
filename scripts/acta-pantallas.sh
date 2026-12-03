#!/usr/bin/env bash
# Acta de pantallas en PDF (D-09): bash scripts/acta-pantallas.sh <carpeta-de-capturas> <carpeta-de-salida>
# Arma el acta (portada, índice, una sección por pantalla con sus capturas, firma de pantallas) desde el indice.json que
# deja e2e/acta-pantallas.spec.ts, la renderiza con `gh api markdown` y la imprime a PDF con acta-pdf.cjs.
# Ambas carpetas deben estar fuera del repo (D-22, T-00.3-61). Códigos: 0 ok, 1 fallo, 2 uso.
set -euo pipefail

if [ $# -ne 2 ]; then
  echo "uso: bash scripts/acta-pantallas.sh <carpeta-de-capturas> <carpeta-de-salida>" >&2
  exit 2
fi

cd "$(dirname "${BASH_SOURCE[0]}")/.."
RAIZ="$(pwd -P)"
CAPTURAS="$(cd "$1" && pwd -P)" || { echo "acta-pantallas: carpeta de capturas inválida" >&2; exit 1; }
SALIDA="$(cd "$2" && pwd -P)" || { echo "acta-pantallas: carpeta de salida inválida" >&2; exit 1; }
case "$CAPTURAS/" in
  "$RAIZ"/*) echo "acta-pantallas: las carpetas deben estar fuera del repo (D-22)" >&2; exit 1 ;;
esac
case "$SALIDA/" in
  "$RAIZ"/*) echo "acta-pantallas: las carpetas deben estar fuera del repo (D-22)" >&2; exit 1 ;;
esac

[ -f "$CAPTURAS/indice.json" ] || { echo "acta-pantallas: falta indice.json en las capturas (corre e2e/acta-pantallas.spec.ts)" >&2; exit 1; }
[ -f docs/dominio/acta/firma-pantallas.md ] || { echo "acta-pantallas: falta docs/dominio/acta/firma-pantallas.md" >&2; exit 1; }

COMMIT="$(git rev-parse --short HEAD)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"; rm -f "$CAPTURAS/cuerpo.html"' EXIT

python3 -I scripts/acta-pantallas-md.py "$CAPTURAS/indice.json" "$COMMIT" docs/dominio/acta/firma-pantallas.md > "$TMP/acta-pantallas.md"

gh api markdown -F mode=gfm -F text=@"$TMP/acta-pantallas.md" > "$CAPTURAS/cuerpo.html"

PDF="$SALIDA/acta-pantallas-0.3-$COMMIT.pdf"
node scripts/acta-pdf.cjs "$CAPTURAS/cuerpo.html" "$PDF" "LUCG LOGISTICS · Acta de pantallas · fase 0.3"
echo "$PDF"
shasum -a 256 "$PDF"
