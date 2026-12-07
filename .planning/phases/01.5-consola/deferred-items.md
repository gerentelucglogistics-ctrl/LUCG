# Pendientes fuera de alcance (fase 1.5)

- **Plan 08 (Task 1):** `packages/domain/src/supabase.types.ts` no incluye `app.reportes_cierre_imile` (migración 0009, plan
  anterior). `supabase gen types typescript --local --schema app` lo agrega. La migración 0010 no cambia los tipos (solo
  una función de trigger). Regenerar en el plan que use esa tabla desde TypeScript o al cierre de la fase.
- **Plan 10 (Task 3):** el job `guardia` de `.github/workflows/ci.yml` (paso «Pruebas de scripts») no corre
  `scripts/tests/provisionar-cuenta-imile.test.sh` ni `scripts/tests/usuarios_workflow_check.py` (plan 10) ni
  `scripts/tests/provisionar-usuario.test.sh` (plan 08). Hoy solo corren en local con `just test-scripts`. Agregarlos a CI
  (el check de usuarios.yml necesita PyYAML: `cd apps/api && uv run --frozen python -I ../../scripts/tests/usuarios_workflow_check.py`).
