#!/usr/bin/env bash
# Usuario repartidor de prueba (rol repartidor, sin superadministrador). Solo dev o local: la guarda está en sembrar-usuario-e2e.sh.
# Uso: SUPABASE_URL=... SUPABASE_SECRET_KEY=... E2E_USER_REPARTIDOR=... E2E_PASS_REPARTIDOR=... ./scripts/sembrar-usuario-repartidor.sh dev|local
exec "$(dirname "$0")/sembrar-usuario-e2e.sh" "${1:-}" repartidor E2E_USER_REPARTIDOR E2E_PASS_REPARTIDOR
