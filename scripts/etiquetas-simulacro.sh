#!/usr/bin/env bash
# Rótulos del simulacro H2 (fase 2.3, D-15): bash scripts/etiquetas-simulacro.sh <rotulos.txt> <carpeta-de-salida>
# Imprime a PDF un Code128 de 10x5 cm por línea de rotulos.txt (`codigo;referencia`, lo deja el paso preparar de
# e2e/compuerta-2-3.spec.ts). La lista y el PDF quedan fuera del repo. Sin datos personales.
# Códigos: 0 ok, 1 fallo, 2 uso.
set -euo pipefail

if [ $# -ne 2 ]; then
  echo "uso: bash scripts/etiquetas-simulacro.sh <rotulos.txt> <carpeta-de-salida>" >&2
  exit 2
fi

ENTRADA_ARG="$1"
SALIDA_ARG="$2"
cd "$(dirname "${BASH_SOURCE[0]}")/.."
RAIZ="$(pwd -P)"
[ -f "$ENTRADA_ARG" ] || { echo "etiquetas: no existe la lista de rótulos" >&2; exit 1; }
ENTRADA="$(cd "$(dirname "$ENTRADA_ARG")" && pwd -P)/$(basename "$ENTRADA_ARG")"
SALIDA="$(cd "$SALIDA_ARG" && pwd -P)" || { echo "etiquetas: carpeta de salida inválida" >&2; exit 1; }
for ruta in "$ENTRADA" "$SALIDA/"; do
  case "$ruta" in
    "$RAIZ"/*) echo "etiquetas: la lista y la salida deben estar fuera del repo" >&2; exit 1 ;;
  esac
done

PDF="$SALIDA/rotulos-simulacro-h2.pdf"
node scripts/etiquetas-simulacro.cjs "$ENTRADA" "$PDF"
echo "$PDF"
shasum -a 256 "$PDF"
