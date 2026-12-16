#!/usr/bin/env bash
# Usuario repartidor de prueba (rol repartidor, sin superadministrador). Solo dev o local: la guarda está en sembrar-usuario-e2e.sh.
# Uso: SUPABASE_URL=... SUPABASE_SECRET_KEY=... E2E_USER_REPARTIDOR=... E2E_PASS_REPARTIDOR=... ./scripts/sembrar-usuario-repartidor.sh dev|local
# Segundo repartidor de e2e (fase 3.1, transferencia entre repartidores): sufijo 2 → E2E_USER_REPARTIDOR_2 / E2E_PASS_REPARTIDOR_2.
# Repartidores de la compuerta 3.2 (Pitfall 11, uno por proyecto de Playwright para que no se revoquen el teléfono):
# sufijo 3 (Chromium) y 4 (WebKit).
#   ./scripts/sembrar-usuario-repartidor.sh dev|local 2|3|4
set -euo pipefail
case "${2:-}" in
  "") SUFIJO="" ;;
  2|3|4) SUFIJO="_${2}" ;;
  *) echo "Sufijo no permitido: '${2}'. Solo 2, 3 o 4 (repartidores adicionales de e2e)." >&2; exit 1 ;;
esac
exec "$(dirname "$0")/sembrar-usuario-e2e.sh" "${1:-}" repartidor "E2E_USER_REPARTIDOR${SUFIJO}" "E2E_PASS_REPARTIDOR${SUFIJO}"
