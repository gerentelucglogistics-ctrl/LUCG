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
- **Compuerta H1 (revisión de `ffe9cd6`):** la compuerta identifica al repartidor por `tipo|numero` de documento, pero el
  producto admite repartidores sin documento (aviso de cierre «repartidores sin documento») y el CSV de 1.4 no trae
  documentos. Con 0 DA pendientes en dev no afecta esta corrida; si aparece un DA pendiente nuevo, la compuerta falla
  cerrado con «fila incompleta». Mejora: identificar por documento si lo hay y si no por nombre normalizado.
- **Compuerta H1 (revisión de `ffe9cd6`):** las filas del CSV de los DA pendientes se revisan después de subir los
  archivos (los pendientes solo se conocen tras la carga). Aceptado: la subida es idempotente y no cambia montos; si una
  fila falla, la compuerta se detiene antes de confirmar equivalencias o cerrar.

## Del plan 15 (compuerta H1 en dev)

- **Instantánea de `totales` al cerrar (cosmético):** el JSON congelado en `periodos_liquidacion.totales` guarda el
  resumen tomado durante el cierre, así que adentro `global.estado` y `por_cuenta.*.estado` dicen `ABIERTO` y su `huella`
  es null. Los clientes no lo ven: después del cierre en dev, `GET /liquidacion/periodos` y
  `GET /liquidacion/periodos/{p}/resumen` (por cuenta y global) devuelven `CERRADO` con `cerrado_en` y `huella` para
  2026-10 y 2026-11. Mejora: congelar la instantánea con el estado final o quitar esos campos de lo congelado.
- **Cobertura en dev de `consola-imile.spec.ts:167`** («No liquidable» abre su diálogo y se cancela sin confirmar): se
  salta en dev (`test.skip` cuando no hay botón) porque la fase `cerrar` de la compuerta marcó no liquidables los 2 DA
  pendientes de «E2E IMILE» y la reimportación del fixture es idempotente (no crea DA nuevos). e2e-dev 47911960194:
  133 passed, 2 skipped (este y `login.spec.ts`, solo local). Sigue cubierta en local. Mejora: que el spec cree su propio
  DA pendiente en una cuenta de pruebas sin cerrar, o aceptar el salto en dev.

## Del plan 16 (ciclo 2)

- **«Cerrar mes» se pintaba antes de cargar la verificación — resuelto en el ciclo 3:** `CierreMes.tsx` solo pinta el
  botón cuando ya llegó la verificación y el periodo no está cerrado (revisión /simplify del fix de la prueba). Antes hizo
  carrera en `consola-imile.spec.ts:137` (e2e-dev 47923417050); la prueba además decide por `estado` de la verificación.

## Del plan 16 (promoción)

- **Vista previa del sitio ignorada por Vercel en la promoción (fase nueva):** en el PR #53 (dev → main) el check
  `visual-sitio` detectó cambios del sitio en el diff completo, pero Vercel ignoró la build del sitio para `0f8b859`
  (paso de build ignorado, despliegue CANCELED); la espera y el respaldo A10 fallaron. Se salió creando a mano, por la
  API de Vercel y solo para ese sha, una vista previa sin el paso de ignorar (`dpl_Bpu1Wa7tt81wiB3JQwyNQy65MTJC`) y
  volviendo a correr el job. Arreglo de fondo: backlog de STATE «respaldo de preview por rama en CI» (Vercel omite commits
  que no tocan sus proyectos); que `visual-sitio` compare contra el despliegue de la rama cuando el sha no tiene build, o
  que el detector mire solo el diff del último commit que Vercel construyó.

## Decisiones del cierre de fase (2026-12-07)

- **Reconteo = API (decisión del desarrollador):** `apps/api/scripts/imile_reconteo.py` pasa a contar la última entrega
  por guía hasta el corte, igual que `cierre_mes._entregas_del_mes`. Fase rápida propia con prueba de una guía con dos
  entregas en el mes. Sin efecto en la compuerta de 1.5 (0 guías con dos entregas).
- **Textos de eventos de la consola:** aprobados (AL-6 cerrado).

