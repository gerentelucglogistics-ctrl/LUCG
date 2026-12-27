#!/usr/bin/env bash
# Copias propias de LUCG, cifradas, fuera de Supabase (ADR-039, D-16 y D-17).
#
# Variables: URL_BASE (rol de solo lectura), SUPABASE_URL, SUPABASE_SERVICE_KEY, DESTINO (ruta de rclone, por ejemplo
# «b2:<bucket>» o una carpeta), AGE_DESTINATARIOS (llaves públicas separadas por coma; mínimo dos), AMBIENTE (local, dev
# o prod), COPIAR_BASE y COPIAR_ARCHIVOS (1 por defecto), LOTE_MB (512), CUOTA_STORAGE_MB (1024) y AVISO_PORCENTAJE (60).
# Códigos: 0 listo, 1 falló una copia, 2 configuración inválida.
#
# La salida solo dice etapa, tamaño y segundos: los errores de las herramientas se descartan porque traen la dirección de
# la base, rutas de archivos o claves. Nada de trazas del shell.
# Sin `errexit` implícito dentro de las funciones: se llaman desde condiciones, así que cada paso dice `|| return 1`.
set -euo pipefail
umask 077

TRABAJO=""

decir() { printf '%s\n' "$*"; }
invalida() { decir "configuración inválida: $1"; exit 2; }
# `lsf` de una carpeta que todavía no existe sale con 3 en un destino local (B2 responde una lista vacía).
listar() { # ruta salida
  local rc=0
  rclone lsf --files-only "$1" >"$2" 2>/dev/null || rc=$?
  if [ "$rc" -eq 3 ]; then : >"$2"; return 0; fi
  return "$rc"
}
tamano() { wc -c <"$1" | tr -d ' '; }
subir() { rclone copyto "$1" "$DESTINO/$2" >/dev/null 2>&1; }
cifrar() { age -R "$TRABAJO/destinatarios" -o "$2" "$1" 2>/dev/null; }

al_salir() {
  local rc=$?
  trap - EXIT
  if [ -n "$TRABAJO" ]; then rm -rf "$TRABAJO"; fi
  exit "$rc"
}

validar() {
  local v
  for v in URL_BASE SUPABASE_URL SUPABASE_SERVICE_KEY DESTINO AGE_DESTINATARIOS AMBIENTE; do
    if [ -z "${!v:-}" ]; then invalida "falta $v"; fi
  done
  case "$AMBIENTE" in local | dev | prod) ;; *) invalida "AMBIENTE debe ser local, dev o prod" ;; esac
  COPIAR_BASE="${COPIAR_BASE:-1}"
  COPIAR_ARCHIVOS="${COPIAR_ARCHIVOS:-1}"
  for v in COPIAR_BASE COPIAR_ARCHIVOS; do
    case "${!v}" in 0 | 1) ;; *) invalida "$v debe ser 0 o 1" ;; esac
  done
  if [ "$COPIAR_BASE$COPIAR_ARCHIVOS" = "00" ]; then invalida "COPIAR_BASE y COPIAR_ARCHIVOS están en 0"; fi
  LOTE_MB="${LOTE_MB:-512}"
  CUOTA_STORAGE_MB="${CUOTA_STORAGE_MB:-1024}"
  AVISO_PORCENTAJE="${AVISO_PORCENTAJE:-60}"
  for v in LOTE_MB CUOTA_STORAGE_MB AVISO_PORCENTAJE; do
    if ! [[ "${!v}" =~ ^[1-9][0-9]*$ ]]; then invalida "$v debe ser un entero mayor que 0"; fi
  done
  DESTINO="${DESTINO%/}"
  SUPABASE_URL="${SUPABASE_URL%/}"

  printf '%s\n' "$AGE_DESTINATARIOS" | tr ',' '\n' | tr -d ' \t\r' | sed '/^$/d' | sort -u >"$TRABAJO/destinatarios"
  if [ "$(wc -l <"$TRABAJO/destinatarios" | tr -d ' ')" -lt 2 ]; then
    invalida "AGE_DESTINATARIOS necesita dos llaves públicas distintas"
  fi
}

# Volcado a un archivo, comprobado y cifrado antes de subir: en una sola tubería, un volcado cortado parecería bueno.
copiar_base() {
  local inicio=$SECONDS fecha mes volcado="$TRABAJO/base.dump"
  fecha=$(date -u +%Y%m%dT%H%M%SZ) || return 1
  mes=${fecha:0:6}
  if ! pg_dump -Fc -n app -n public -n supabase_migrations -n auth -n storage -f "$volcado" "$URL_BASE" \
    >/dev/null 2>&1; then
    decir "base: falló el volcado"
    return 1
  fi
  if ! pg_restore -l "$volcado" >/dev/null 2>&1; then
    decir "base: el volcado no se puede leer"
    return 1
  fi
  if ! cifrar "$volcado" "$volcado.age"; then
    decir "base: falló el cifrado"
    return 1
  fi
  rm -f "$volcado"
  if ! subir "$volcado.age" "base/diaria/$fecha.dump.age"; then
    decir "base: falló la subida de la copia diaria"
    return 1
  fi
  # La primera corrida del mes que llega a subir deja además la copia mensual.
  if ! listar "$DESTINO/base/mensual/" "$TRABAJO/mensuales"; then
    decir "base: no se pudo listar la copia mensual"
    return 1
  fi
  if ! grep -q "^$mes" "$TRABAJO/mensuales"; then
    if ! subir "$volcado.age" "base/mensual/$fecha.dump.age"; then
      decir "base: falló la subida de la copia mensual"
      return 1
    fi
  fi
  decir "base: lista, $(tamano "$volcado.age") bytes, $((SECONDS - inicio)) s"
  rm -f "$volcado.age"
}

trap al_salir EXIT
trap 'exit 1' INT TERM
TRABAJO=$(mktemp -d "${TMPDIR:-/tmp}/respaldo.XXXXXX")
validar

FALLO=0
if [ "$COPIAR_BASE" = 1 ]; then
  copiar_base || FALLO=1
fi
exit "$FALLO"
