#!/usr/bin/env bash
# El acta legal rechaza argumentos incorrectos y carpetas dentro del repo (D-22). Sin red ni navegador.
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

espera 2 "sin argumentos" -- bash scripts/acta-legal.sh
espera 2 "demasiados argumentos" -- bash scripts/acta-legal.sh "$FUERA" "$FUERA"
espera 1 "salida dentro del repo" -- bash scripts/acta-legal.sh "$RAIZ/docs"
espera 1 "salida que no existe" -- bash scripts/acta-legal.sh "$FUERA/no-existe"
# Ruta relativa: se resuelve desde la carpeta de quien llama (scripts/tests existe ahí, no en la raíz).
if ! (cd scripts && bash acta-legal.sh tests 2>&1 || true) | grep -qF "fuera del repo"; then
  echo "FALLA: salida relativa resuelta desde la raíz y no desde quien llama" >&2
  falla=1
fi
espera 2 "acta-pdf.cjs sin argumentos" -- node scripts/acta-pdf.cjs

[ "$falla" = 0 ] || exit 1
echo "acta-legal: ok"
