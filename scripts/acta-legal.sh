#!/usr/bin/env bash
# Acta legal y contable en PDF (D-03f): bash scripts/acta-legal.sh <carpeta-de-salida-fuera-del-repo>
# Concatena acta.md + los documentos de docs/legal + los textos + firma.md, quita los bloques mermaid,
# renderiza con `gh api markdown` y genera el PDF con Playwright. El PDF no entra al repo (D-22).
# Códigos: 0 ok, 1 fallo, 2 uso.
set -euo pipefail

if [ $# -ne 1 ]; then
  echo "uso: bash scripts/acta-legal.sh <carpeta-de-salida>" >&2
  exit 2
fi

# La salida se resuelve desde la carpeta de quien llama, antes de pasar a la raíz del repo.
SALIDA="$(cd "$1" && pwd -P)" || { echo "acta: carpeta de salida inválida" >&2; exit 1; }
cd "$(dirname "${BASH_SOURCE[0]}")/.."
RAIZ="$(pwd -P)"
case "$SALIDA/" in
  "$RAIZ"/*) echo "acta: la salida debe estar fuera del repo (D-22)" >&2; exit 1 ;;
esac

ARCHIVOS=(
  docs/legal/acta/acta.md
  docs/legal/README.md
  docs/legal/habilitacion-postal.md
  docs/legal/datos-personales.md
  docs/legal/polizas-y-siniestros.md
  docs/legal/pago-repartidores.md
  docs/legal/impacto-por-fase.md
  docs/legal/riesgos.md
  docs/legal/textos/politica-tratamiento.md
  docs/legal/textos/aviso-privacidad.md
  docs/legal/textos/autorizacion-repartidor.md
  docs/legal/textos/clausula-transmision.md
  docs/legal/acta/firma.md
)
for f in "${ARCHIVOS[@]}"; do
  [ -f "$f" ] || { echo "acta: falta $f" >&2; exit 1; }
done
# El nombre del PDF lleva el commit: su contenido debe ser el de ese commit (D-03f, D-04).
if [ -n "$(git status --porcelain -- "${ARCHIVOS[@]}")" ]; then
  echo "acta: hay cambios sin commit en los documentos del acta; haz commit antes de generar el PDF" >&2
  exit 1
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

for f in "${ARCHIVOS[@]}"; do
  awk '/^```mermaid/ { skip=1; next } skip && /^```/ { skip=0; next } !skip { print }' "$f"
  echo
done > "$TMP/acta-completa.md"

cd "$TMP"
gh api markdown -F mode=gfm -F text=@acta-completa.md > cuerpo.html
cd "$RAIZ"

PDF="$SALIDA/acta-legal-0.4-$(git rev-parse --short HEAD).pdf"
node scripts/acta-pdf.cjs "$TMP/cuerpo.html" "$PDF" "LUCG LOGISTICS · Acta legal y contable · fase 0.4"
echo "$PDF"
shasum -a 256 "$PDF"
