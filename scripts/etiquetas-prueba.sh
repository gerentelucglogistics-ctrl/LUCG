#!/usr/bin/env bash
# Etiquetas de la ruta de prueba (D-14, D-17): bash scripts/etiquetas-prueba.sh <carpeta-de-salida-fuera-del-repo>
# Imprime a PDF las 12 etiquetas Code128 de los bultos y la etiqueta QR LUCG de prueba (10x5 cm). Sin datos reales.
# Códigos: 0 ok, 1 fallo, 2 uso.
set -euo pipefail

if [ $# -ne 1 ]; then
  echo "uso: bash scripts/etiquetas-prueba.sh <carpeta-de-salida>" >&2
  exit 2
fi

cd "$(dirname "${BASH_SOURCE[0]}")/.."
RAIZ="$(pwd -P)"
SALIDA="$(cd "$1" && pwd -P)" || { echo "etiquetas: carpeta de salida inválida" >&2; exit 1; }
case "$SALIDA/" in
  "$RAIZ"/*) echo "etiquetas: la salida debe estar fuera del repo (D-22)" >&2; exit 1 ;;
esac

PDF="$SALIDA/etiquetas-prueba-0.3-$(git rev-parse --short HEAD).pdf"
node scripts/etiquetas-prueba.cjs "$PDF"
echo "$PDF"
shasum -a 256 "$PDF"
