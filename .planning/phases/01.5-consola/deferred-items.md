# Pendientes fuera de alcance (fase 1.5)

- **Plan 08 (Task 1):** `packages/domain/src/supabase.types.ts` no incluye `app.reportes_cierre_imile` (migración 0009, plan
  anterior). `supabase gen types typescript --local --schema app` lo agrega. La migración 0010 no cambia los tipos (solo
  una función de trigger). Regenerar en el plan que use esa tabla desde TypeScript o al cierre de la fase.
- **Plan 10 (Task 3):** el job `guardia` de `.github/workflows/ci.yml` (paso «Pruebas de scripts») no corre
  `scripts/tests/provisionar-cuenta-imile.test.sh` ni `scripts/tests/usuarios_workflow_check.py` (plan 10) ni
  `scripts/tests/provisionar-usuario.test.sh` (plan 08). Hoy solo corren en local con `just test-scripts`. Agregarlos a CI
  (el check de usuarios.yml necesita PyYAML: `cd apps/api && uv run --frozen python -I ../../scripts/tests/usuarios_workflow_check.py`).

## De la revisión de la fase 1.5 (01.5-REVISION.md, sección «Diferido»)

- **AL-2:** gancho de cierre por conector. `liquidacion` no debería depender de `conectores.imile` (hoy `cerrar_mes` llama
  directo al cierre de IMILE). Hacerlo al llegar el segundo conector.
- **AL-5:** contrato de error tipado (`Problema`, problem+json) entre la API y la web: hoy la web lee `title`, `detail` y
  `extra` con comprobaciones de forma en `errores.ts`.
- **AL-6:** nombres de eventos y de controles (`etiquetas.ts`) con prueba de paridad contra la API o servidos por ella.
  Espera la revisión de jaras97 de `etiquetas.ts`.
- **AL-8:** tabla única de workflows en `guardia_prod.py`. Recién aprobada por jaras97: no se toca en esta fase.
- **RE-9:** marco común entre `consola/Marco.tsx` y `prototipo/Marco.tsx`.
- **RE-11:** reglas del contrato IMILE en un JSON compartido por `seed.sql` y `provisionar-cuenta-imile.sh`.
- **EF-9:** caché del borrador para la descarga .xlsx del cierre y de la liquidación.
- **Tanda B (consola):** `CierreMes` conserva su propio `cuerpo()` (dos consultas y el caso 404 sin reporte) en vez de
  `EstadoConsulta`; `BuscarEnvio` y `ReporteImportacion` tampoco lo usan (estados propios). Unificarlos si crece la duplicación.
- **Tanda B (CI):** `scripts/tests/sembrar-usuario-e2e.test.sh` corre con `just test-scripts`, pero el job `guardia` de CI
  tampoco lo ejecuta (misma situación que los demás de provisión, ver plan 10).
