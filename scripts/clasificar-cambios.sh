#!/usr/bin/env bash
# Clasifica una lista de rutas cambiadas (stdin, una por línea) como "solo documentación" o código
# (fase 01.4.1, ADR-017). Imprime exactamente una línea: solo_docs=true | solo_docs=false.
#
# Lista blanca, falla cerrado: solo es documentación
#   - .planning/**
#   - docs/** salvo docs/dominio/** (pytest y vitest lo leen: es código)
#   - *.md en la raíz del repo
# Todo lo demás es código, incluido .claude/** (hooks y settings; .claude/skills/** lo lee pytest) y los .md
# bajo apps/, scripts/, .github/, supabase/, packages/ o e2e/. .claude/get-shit-done/** se deja como código a
# propósito (decisión del orquestador; revisar si las actualizaciones de GSD se vuelven frecuentes).
# Lista vacía, ruta citada con comillas u opción desconocida: nunca es documentación.
#
# Uso: clasificar-cambios.sh [--evento <github.event_name>] [--base <github.base_ref>]
# Con --evento, solo "pull_request" con base "dev" clasifica; cualquier otro caso es solo_docs=false.
# Las rutas se tratan solo como datos (sin eval, solo dentro de case).
# Toda salida temprana drena stdin para que el llamador no reciba SIGPIPE bajo pipefail.
set -euo pipefail

uso() {
  echo "uso: $0 [--evento <evento>] [--base <rama>]" >&2
  exit 2
}

salir_false() {
  cat >/dev/null || true
  echo "solo_docs=false"
  exit 0
}

evento="" base="" con_evento=0
while [ $# -gt 0 ]; do
  case "$1" in
    --evento) [ $# -ge 2 ] || uso; evento="$2"; con_evento=1; shift 2 ;;
    --base) [ $# -ge 2 ] || uso; base="$2"; shift 2 ;;
    *) uso ;;
  esac
done

if [ "$con_evento" = 1 ] && { [ "$evento" != pull_request ] || [ "$base" != dev ]; }; then
  salir_false
fi

hubo=0
while IFS= read -r ruta || [ -n "$ruta" ]; do
  [ -n "$ruta" ] || continue
  hubo=1
  case "$ruta" in
    docs/dominio/*) salir_false ;;
    .planning/* | docs/*) ;;
    */*) salir_false ;;
    *.md) ;;
    *) salir_false ;;
  esac
done

if [ "$hubo" = 1 ]; then
  echo "solo_docs=true"
else
  echo "solo_docs=false"
fi
