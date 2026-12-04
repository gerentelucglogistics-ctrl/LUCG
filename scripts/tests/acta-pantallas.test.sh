#!/usr/bin/env bash
# El acta de pantallas rechaza argumentos faltantes y carpetas dentro del repo (D-22). Sin red ni navegador.
set -euo pipefail
cd "$(dirname "$0")/../.."
RAIZ="$(pwd -P)"
FUERA="$(mktemp -d)"
trap 'rm -rf "$FUERA"' EXIT

falla=0
espera() { # espera <codigo> <descripcion> -- comando...
  local codigo="$1" desc="$2"
  shift 3
  set +e
  "$@" >/dev/null 2>&1
  local real=$?
  set -e
  if [ "$real" != "$codigo" ]; then
    echo "FALLA: $desc (esperaba $codigo, salió $real)" >&2
    falla=1
  fi
}

espera 2 "sin argumentos" -- bash scripts/acta-pantallas.sh
espera 2 "un solo argumento" -- bash scripts/acta-pantallas.sh "$FUERA"
espera 2 "demasiados argumentos" -- bash scripts/acta-pantallas.sh "$FUERA" "$FUERA" "$FUERA"
espera 1 "capturas dentro del repo" -- bash scripts/acta-pantallas.sh "$RAIZ/docs" "$FUERA"
espera 1 "salida dentro del repo" -- bash scripts/acta-pantallas.sh "$FUERA" "$RAIZ/docs"
espera 1 "capturas que no existen" -- bash scripts/acta-pantallas.sh "$FUERA/no-existe" "$FUERA"
espera 1 "capturas sin indice.json" -- bash scripts/acta-pantallas.sh "$FUERA" "$FUERA"
espera 2 "acta-pdf.cjs sin argumentos" -- node scripts/acta-pdf.cjs

[ "$falla" = 0 ] || exit 1
echo "acta-pantallas: ok"
