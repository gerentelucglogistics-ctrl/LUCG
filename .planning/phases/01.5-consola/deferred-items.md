# Pendientes fuera de alcance (fase 1.5)

- **Plan 08 (Task 1):** `packages/domain/src/supabase.types.ts` no incluye `app.reportes_cierre_imile` (migración 0009, plan
  anterior). `supabase gen types typescript --local --schema app` lo agrega. La migración 0010 no cambia los tipos (solo
  una función de trigger). Regenerar en el plan que use esa tabla desde TypeScript o al cierre de la fase.
