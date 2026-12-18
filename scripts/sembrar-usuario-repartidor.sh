#!/usr/bin/env bash
# Usuario repartidor de prueba (rol repartidor, sin superadministrador). Solo dev o local: la guarda está en sembrar-usuario-e2e.sh.
# Uso: SUPABASE_URL=... SUPABASE_SECRET_KEY=... E2E_USER_REPARTIDOR=... E2E_PASS_REPARTIDOR=... ./scripts/sembrar-usuario-repartidor.sh dev|local
# Segundo repartidor de e2e (fase 3.1, transferencia entre repartidores): sufijo 2 → E2E_USER_REPARTIDOR_2 / E2E_PASS_REPARTIDOR_2.
# Repartidores de la compuerta 3.2 (Pitfall 11, uno por proyecto de Playwright para que no se revoquen el teléfono):
# sufijo 3 (Chromium) y 4 (WebKit).
# Repartidores de la compuerta de entrega 3.3 (mismo motivo): sufijo 5 (Chromium) y 6 (WebKit).
# Repartidores de 3.4 (Pitfall 8): 7 (novedad en Chromium), 8 (novedad en WebKit) y 9, 10, 11 (grupo del cierre de ruta).
# Repartidores de 3.5 (Pitfall 9, WR-09): 12, 13, 14 (grupo del conflicto sin red; cada corrida cierra una hoja) y
# 15, 16, 17 (amplían el grupo del cierre de ruta, para aguantar varios despliegues a dev en el mismo día).
#   ./scripts/sembrar-usuario-repartidor.sh dev|local 2..17
set -euo pipefail
case "${2:-}" in
  "") SUFIJO="" ;;
  2|3|4|5|6|7|8|9|10|11|12|13|14|15|16|17) SUFIJO="_${2}" ;;
  *) echo "Sufijo no permitido: '${2}'. Solo 2 a 17 (repartidores adicionales de e2e)." >&2; exit 1 ;;
esac
exec "$(dirname "$0")/sembrar-usuario-e2e.sh" "${1:-}" repartidor "E2E_USER_REPARTIDOR${SUFIJO}" "E2E_PASS_REPARTIDOR${SUFIJO}"
