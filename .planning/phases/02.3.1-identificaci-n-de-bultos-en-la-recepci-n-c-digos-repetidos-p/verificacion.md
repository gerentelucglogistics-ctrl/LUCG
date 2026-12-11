# Verificación — Fase 2.3.1 Identificación de bultos en la recepción

**Fecha:** 2026-12-11 (UTC) · **Rama:** `fase/02.3.1-identificacion-bultos` · **Requisitos:** R31 (endurecimiento: ME-01, ME-03, ME-06)

Nada contra prod ni `main` desde el agente: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main`. El MCP de
Supabase (solo lectura) y `scripts/railway-dev.sh` apuntan solo a dev. En este archivo solo hay ids técnicos, conteos,
códigos HTTP, estados y enlaces: ningún correo, token, clave ni nombre de persona.

## Suite local (antes del ciclo 1)

Base local reiniciada desde cero (`just db-reset`: migraciones hasta `20261213000000_0018_codigos_bulto_por_envio.sql`
y seed), sin leer ningún `.env`. La suite se corrió sobre los planes 01–06 y se repitió tras las correcciones de la
revisión (`02.3.1-REVIEW.md`, `02.3.1-REVIEW-FIX.md`); los conteos son los de la segunda corrida.

| Comando | Resultado |
|---|---|
| `just db-reset` | exit 0; aplica `20261213000000_0018_codigos_bulto_por_envio.sql` sobre base limpia junto con el seed |
| `just test` (API) | **4056 passed**, 0 failed (321 s); cobertura global 99 % (8751 sentencias, 96 sin cubrir; umbral 70 %) |
| cobertura `app/modules/envios` | 1849 / 8: 99 % (umbral 90 %) |
| cobertura `app/modules/conectores/imile` | 1456 / 4: 99 % (umbral 90 %) |
| cobertura `app/modules/liquidacion` | 1501 / 13: 99 % (umbral 90 %) |
| cobertura `app/modules/recepcion` | 1759 / 42: 98 % (umbral 90 %); `lecturas.py` 280 / 6: 98 % |
| cobertura `app/core/auth.py` + `app/core/permisos.py` | 80 / 1: 99 % (umbral 90 %) |
| `pnpm test` (dentro de `just test`) | web 303 (31 archivos), ui 84, driver 64; `just test` exit 0 |
| `just lint` (`ruff check`, `ruff format --check`, `mypy app`, `pnpm lint`, `pnpm typecheck`) | exit 0; mypy sin errores (120 archivos) |
| `python3 -I scripts/tests/dominio_check.py` | OK (21 estados, 51 transiciones, 32 eventos) |
| `python3 -I scripts/glosario.py --check` | OK |
| `playwright test e2e/recepcion.spec.ts --project=local` | **2 passed** (setup + recepción, con el paso de ME-01: leer la referencia del envío 2 pide el rótulo y deja «recibidos» en 1); repetido tras las correcciones: 2 passed |

## Ciclo 1 en dev

`just cierre-fase` desde el checkout principal.

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/76 |
| Fusionado por | lucglogisticsbot (`scripts/fusionar-dev.sh` vía `just cierre-fase`), 2026-12-11T01:58:57Z |
| SHA de fusión | `ad46b4b88eed4a246205b8ad70628e066889cd51` (release de Sentry) |
| Run de CI | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48690989286 (cambios, guardia, api, web, e2e-preview, visual-sitio en success; Vercel lucg, lucg-web y lucg-driver en success) |
| Run de deploy-dev (migración 0018, API, worker, web) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48694499588 (cambios, migraciones / migrar, desplegar-api, apps, sembrar-e2e, sentry, e2e / verificar en success) |
| Run de e2e-dev (incluye `recepcion.spec.ts`, no saltado) | mismo run: **143 passed, 3 skipped** (las tres omisiones conocidas desde 2.1); `[dev] e2e/recepcion.spec.ts:74 › relación, recepción por lector y cámara, dañado, sobrante, faltante, acta, correo y aceptación` pasó en 15.3 s |

## Esquema en dev [BLOCKING]

MCP de Supabase, solo dev, solo lectura.

| Comprobación | Resultado |
|---|---|
| `list_migrations` incluye `20261213000000` | sí (`0018_codigos_bulto_por_envio`, aplicada por migrate.yml) |
| Unicidad de `app.bultos` (`pg_constraint`, `contype = 'u'`) | solo `bultos_envio_id_codigo_key`; `bultos_cuenta_id_codigo_key` ya no existe |
| Índice de búsqueda (`pg_indexes`) | `bultos_cuenta_codigo` existe |

## Sentry de dev

| Comprobación | Resultado |
|---|---|
| Sin errores nuevos de recepción tras el despliegue (en particular ningún `MultipleResultsFound`) | release registrado por el job `sentry` (success). Como en 2.2 y 2.3, la organización de Sentry no es consultable desde la sesión; sustituto: logs de Railway dev tras el despliegue, `api` (500 líneas) y `worker` (101 líneas): **0 trazas, 0 excepciones, 0 `MultipleResultsFound`, 0 respuestas 5xx** |

## Revisión de código

`02.3.1-REVIEW.md` (profundidad standard, 22 archivos): 0 bloqueantes, 5 advertencias, 6 informativos. Corregidos antes
del ciclo 1 (`02.3.1-REVIEW-FIX.md`): WR-01 y WR-02 (`codigo_esperado` decide con la sesión, igual que la lectura),
WR-03 (D-03 se mantiene por ser decisión cerrada; riesgo documentado en ADR-026 §Riesgos y fijado con prueba), WR-04 y
WR-05 (textos de la consola), IN-01, IN-02, IN-03 e IN-06 (prueba de concurrencia con contención real). Diferidos: IN-04
(preferencia por el único por recibir a nivel envío) e IN-05 (`LEER_CODIGO_BULTO` con el envío ya recibido entero).

## Cobertura de decisiones

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 | 01, 03 | `tests/test_migracion_0018.py` (6); `test_registrar_evento.py::test_codigo_de_bulto_repetido_entre_envios_de_la_cuenta_se_admite`; `test_relaciones.py -k codigo_repetido` | 0018 en dev (`bultos_envio_id_codigo_key` sí, `bultos_cuenta_id_codigo_key` no, índice `bultos_cuenta_codigo`); suite local 4056 passed |
| D-02 | 03, 06 | `test_plantilla.py -k otra_fila` (7); `test_relaciones.py::test_codigo_repetido_en_el_archivo_al_reanudar_da_los_mismos_motivos`; `Recepcion.test.tsx` (textos de `CODIGO_EN_OTRA_FILA` y `CODIGO_DE_OTRO_ENVIO`) | motivo por fila sin el valor leído; texto corregido en WR-05 |
| D-03 | 05, 06 | `tests/recepcion/test_identificacion.py` (sesión primero, otras relaciones, AMBIGUO con `relacion_id`, sobrante por sesión de WR-01/WR-02, riesgo de WR-03); `test_concurrencia.py` (homónimos y contención real de IN-06) | sin `MultipleResultsFound` en los logs de dev; AMBIGUO con enlace por relación en la consola |
| D-04 | 02 | `dominio_check.py`, `glosario.py --check` | ADR-026 (con §Riesgos de WR-03) y nota en ADR-024; `docs/dominio/transiciones.md` y `docs/runbooks/primera-recepcion.md` |
| D-05 | 05, 06 | `test_lecturas.py -k leer_codigo` (6: 1 y 2 bultos, guía LUCG, daño, idempotencia); `Recepcion.test.tsx`; `e2e/recepcion.spec.ts` | e2e local y e2e-dev en verde con el paso de ME-01 (la referencia del envío 2 pide el rótulo y «recibidos» queda en 1) |
| D-06 | 04 | `test_registrar_evento.py::test_recepcion_hora_servidor_fija_la_fecha_limite` y `::test_recepcion_hora_servidor_elige_el_contrato_de_hoy`; `test_plazo.py`, `test_novedades.py` y `test_propiedades.py` (postgres) con `hora_servidor`; `test_fecha_limite_desde_contrato_vigente` (IMILE_LLEGADA) intacta | un reloj del dispositivo 90 días adelantado no mueve `fecha_limite`; `hora_dispositivo` se sigue guardando (regla 7) |

**Correspondencia con la revisión de 2.3:** ME-06 → D-01, D-02, D-03 · ME-01 → D-05 · ME-03 → D-06 · D-04 documenta las
tres (ADR-026).

**Supuestos de RESEARCH:**
- A1 (admitir códigos repetidos entre relaciones en lugar de rechazarlos): confirmado como D-01, decisión del desarrollador.
- A4 (sesión primero aunque el bulto esté recibido): aplicado en D-03; tras WR-01/WR-02 la decisión de sobrante sigue la
  misma regla. Riesgo residual de homónimos genéricos fuera de la sesión: ADR-026 §Riesgos; salida natural, la etiqueta
  LUCG de 2.4.

**Diferido:** LO-01..LO-08 de `02.3-REVIEW.md` (LO-04, referencias repetidas entre relaciones, no entra: ME-06 trata
códigos de bulto); hora de IMILE_LLEGADA (sigue con el Scan Time del archivo); Pitfall 8 (orden lexicográfico de
sintéticos con 10 o más bultos); IN-04 e IN-05 de `02.3.1-REVIEW.md`.

**Verificación del objetivo:** `02.3.1-VERIFICATION.md`, gsd-verifier **passed 43/43** (3 criterios del ROADMAP y 40
verdades de los planes; ciclo 2 y promoción fuera del alcance de esa verificación, registrados abajo).

## Ciclo 2 y promoción

PR del ciclo 2: #77 (https://github.com/gerentelucglogistics-ctrl/LUCG/pull/77)

| Evidencia | Valor |
|---|---|
| Ciclo 2 (`just cierre-fase`, documentación) | PR #77 fusionado por lucglogisticsbot; SHA `c215f72d6090e0ce6d304327b70ee26cdd90821f`; deploy-dev https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48696677796 (cambios en success; migraciones, API, apps y e2e en skipped por ADR-017: solo documentación) |
| PRs de la rama fusionados a dev | #76 (ciclo 1, código y 0018) y #77 (ciclo 2) |
| PR abierto dev → main antes de promover (solo lectura) | ninguno: `promover-prod.sh` abrió uno nuevo con el título de esta fase |
| PR de promoción: #78 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/78 — «Fase 2.3.1: Identificación de bultos en la recepción», dev → main, MERGED por `scripts/promover-prod.sh` con checks en verde; merge commit `49d57a85530a247d28dd653206e9d1b88afbb65a` |
| Run «Despliegue a prod» del merge commit | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48698481288 — `pending` (grupo de concurrencia `deploy-prod` ocupado por el 48188188487) |
| Run 48188188487 (2026-12-08, SHA `3702905`) | `waiting` (sin resolver; leído con `gh run view`, solo lectura) |
| Run 48638473747 (fase 2.3, SHA `ee9c534`) | `completed / cancelled`: GitHub lo canceló al encolarse el de la 2.3.1 (`concurrency: deploy-prod`, `cancel-in-progress: false`, un solo pendiente por grupo), como pasó con 48341083630 en la 2.2 |

El agente no aprobó, canceló ni relanzó ningún run de prod; no hubo `gh pr merge` fuera de los scripts ni push a `main`.

**Para jaras97:** rechazar en Actions el run 48188188487 (SHA antiguo 3702905; el run de la 2.3.1 despliega la punta de
main, que ya lo incluye y aplica todas las migraciones pendientes). El 48638473747 de la 2.3 ya lo canceló GitHub al
encolarse el de la 2.3.1. Luego aprobar el run de la 2.3.1 (48698481288). El agente nunca aprueba, cancela ni relanza
runs de prod.

**Después de aprobar prod:** la 0018 (y 0015–0017 si aún no estaban) la aplica deploy-prod; la verificación de solo
lectura del agente es leer el log del run aprobado con `gh run view --log`, sin MCP ni credenciales de prod.
