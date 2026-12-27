#!/usr/bin/env bash
# Guías en PDF por rol (fase 4.4, D-11).
# Uso: bash scripts/guias-pdf.sh [--comprobar] [coordinacion|bodega|repartidor]
# Sin opción genera docs/guias/guia-<rol>.pdf desde docs/guias/<carpeta>/guia.html (sin rol, todas las que tengan fuente).
# Con --comprobar no escribe nada y sale con una línea por problema (sin rol, revisa las tres). Sin navegador de Playwright
# (CI) revisa solo lo que no lo necesita y lo dice en la salida.
# GUIAS_DIR (opcional): otra carpeta de guías, para probar el comprobador.
# Códigos: 0 ok, 1 fallo o problemas, 2 uso.
set -euo pipefail
exec node "$(dirname "${BASH_SOURCE[0]}")/guias-pdf.cjs" "$@"
