# Verificación — Fase 3.3 Entrega (receptor, firma, fotos, coordenadas, recaudo básico, parcial)

**Fecha:** 2026-12-17 (UTC) · **Rama:** `fase/03.3-entrega` · **Requisitos:** R42, R45

Nada contra prod ni `main` desde el agente: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main`, sin
`cli_custodia sembrar` / `custodia-dev sembrar` en dev. El MCP de Supabase (solo `select`) y `scripts/railway-dev.sh`
apuntan solo a dev. En este archivo solo hay ids técnicos, conteos, estados y enlaces: ningún correo, token, clave ni
nombre de persona.

## Suite local (antes del ciclo 1)

Base local reiniciada desde cero, sin leer ningún `.env`: variables de la pila local y usuarios de e2e desechables solo
locales en un archivo del scratchpad de la sesión. Planes 01–18 más las correcciones de la revisión (`03.3-REVIEW.md`:
CR-01, WR-01..07, `03.3-REVIEW-FIX.md`) y la confirmación de D-03 (`d93fc90`) en la rama, HEAD `d93fc90` (y `dd9a64e`,
ver «e2e locales»).

| Comando | Resultado |
|---|---|
| `just db-reset` | exit 0; aplica `20261218000000_0023_hora_efectiva.sql` y `20261218000100_0024_evidencias_entrega.sql` sobre base limpia |
| `just sembrar-local`, `just sembrar-local-repartidor`, `-2`, `-3`, `-4`, `-5`, `-6` | exit 0 los siete (administrador y repartidores '', 2, 3, 4, 5 y 6) |
| `just test` (API) | exit 0; **5619 pruebas** recolectadas, todas en verde; cobertura global 99 % (12786 sentencias, 104 sin cubrir; umbral 70 %) |
| cobertura `app/modules/envios` | 2260 / 8: 99 % (umbral 90 %) |
| cobertura `app/modules/conectores/imile` | 1456 / 4: 99 % |
| cobertura `app/modules/liquidacion` | 1531 / 13: 99 % |
| cobertura `app/modules/recepcion` | 1997 / 45: 98 % |
| cobertura `app/modules/etiquetas` | 273 / 2: 99 % |
| cobertura `app/modules/bodega` | 482 / 0: 100 % |
| cobertura `app/modules/inventario` | 580 / 1: 99 % |
| cobertura `app/modules/vehiculos` | 397 / 1: 99 % |
| cobertura `app/modules/hojas_ruta` | 961 / 7: 99 % |
| cobertura `app/modules/dispositivos` | 258 / 0: 100 % |
| cobertura `app/modules/sync` | 205 / 0: **100 %** |
| cobertura `app/modules/entregas` (umbral nuevo de la fase) | 422 / 0: **100 %** (umbral 90 %) |
| cobertura `app/core/auth.py`, `app/core/permisos.py` | 81 / 1: 99 % |
| `just lint` (ruff, mypy, typecheck) | exit 0 |
| `python3 -I scripts/tests/dominio_check.py` | OK (21 estados, 51 transiciones, 32 eventos) |
| `python3 -I scripts/glosario.py --check` | OK |
| `pnpm lint && pnpm typecheck && pnpm test` | exit 0; web 628, driver 437, ui 84 |

### e2e locales

Pila local: API en :8010, worker, web en :5173 y driver en :5174 (build + preview), levantada con un script del
scratchpad que no lee ningún `.env`; detenida al terminar.

| Comando | Resultado |
|---|---|
| `playwright test e2e/bodega.spec.ts e2e/rutas.spec.ts --project=local` | 9 passed |
| `playwright test --project=local-driver` | 11 passed, 1 skipped (escenario 6 de driver-sin-red, solo WebKit, por diseño) |
| `playwright test --project=local-driver-webkit` | 10 passed |

Hallazgo durante la suite: `driver-entrega-sin-red` (prueba 2) fallaba 3/3 en `local-driver-webkit` con «Falta la
firma». Causa raíz (gsd-debugger): en esta Mac, `page.mouse` de WebKit de Playwright entrega los eventos con coordenadas
desplazadas (fuera de la página), así que el trazo nunca llegaba al lienzo; `locator.tap()` sí funciona. La app no tenía
el defecto. Corrección en la prueba (`dd9a64e`): en WebKit la firma se traza con eventos de puntero táctiles sobre el
lienzo (como en Safari de iPhone) y en ambos motores se exige que el lienzo tenga tinta antes de guardar. Después, 6/6 dos
veces seguidas y la suite completa arriba. En dev (Linux) la misma prueba pasó en ambos motores.

## Comprobación previa D-21 (ADR-032)

| Comprobación | Resultado |
|---|---|
| `select count(*) from app.eventos where tipo = 'INTENTO_EXITOSO'` en dev (MCP, solo lectura), antes del ciclo 1 | **0** (también 0 al empezar el plan 05): ningún envío existente gana `entregado_por_lucg` al re-derivar |

## Ciclo 1 en dev

`just cierre-fase` desde la rama de la fase (exit 0). El primer intento falló antes de cualquier push porque se le pasó
un título a la receta, que no recibe argumentos; el segundo, sin argumentos, corrió completo. Después se recreó
`fase/03.3-entrega` desde `dev` actualizado (`e79970e`).

| Comprobación | Resultado |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/101 |
| Fusionado por | lucglogisticsbot (`scripts/fusionar-dev.sh` vía `just cierre-fase`), 2026-12-17 |
| SHA de fusión | `e79970e3c4e93bc5ce8f8e724df162602c7aaa70` (release de Sentry) |
| Checks del PR | cambios, guardia, api (con el umbral de `entregas`), web, e2e-preview, visual-sitio y Vercel Preview Comments: success |
| Run de deploy-dev (migraciones 0023 y 0024, API, worker, web, driver) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/50135503900 (cambios, migraciones / migrar, desplegar-api, apps, sembrar-e2e, sentry, e2e / verificar: todos success) |
| `sembrar-e2e` | «Repartidor e2e 5 (Chromium)» y «Repartidor e2e 6 (WebKit)» en success, ninguno saltado (también el 1, el 2, el 3, el 4, los del simulacro 3.1 y las cuentas A y B); solo se saltaron los avisos de secretos faltantes |
| Run de e2e-dev | mismo run (job `e2e / verificar`, id 154595453435): **134 passed, 4 skipped** (las omisiones conocidas de `login`, `rls-externos` y `consola-imile`, más el escenario 6 de driver-sin-red en `dev-driver`, que es solo WebKit); humo y contrato de API (Schemathesis) en success |
| `driver-entrega-sin-red` en `dev-driver` | 3 de 3 passed (1. hoja ABIERTA avisa y no bloquea, WR-03; 2. sin red inicia la ruta y entrega 1 de 2 bultos, todo sube una vez; 3. la segunda entrega deja el envío ENTREGADO) |
| `driver-entrega-sin-red` en `dev-driver-webkit` | 3 de 3 passed, ninguno saltado |

## Esquema en dev (MCP, solo lectura, tras el ciclo 1)

| Comprobación | Resultado |
|---|---|
| Migraciones aplicadas por `migrate.yml` | `20261218000000` y `20261218000100` en `supabase_migrations.schema_migrations` |
| `app.hora_efectiva` | existe (1 función en `app`) |
| Índices | `eventos_cuenta_tipo_hora_efectiva` y `evidencias_entrega_pendientes` |
| RLS de `app.evidencias_entrega` | `relrowsecurity` = true |
| Trigger | `t_evidencias_entrega_transiciones` existe |
| Datos de la compuerta | 4 eventos INTENTO_EXITOSO y 8 evidencias en dev, todos de las corridas de e2e (cuentas `E2E-ENT-…`) |

## Re-derivación (regla 3)

| Comprobación | Resultado |
|---|---|
| `just custodia-dev comparar` (solo lectura) | revisados 1978, iguales 1978, **distintos 0** |

## Sentry de dev

| Comprobación | Resultado |
|---|---|
| Sin errores nuevos de entregas, sync, hojas_ruta, envios ni driver tras el despliegue | release `e79970e` registrado por el job `sentry` (success). Como en fases anteriores, la organización de Sentry no es consultable desde la sesión; sustituto: logs de Railway dev (`scripts/railway-dev.sh logs`) tras el despliegue y e2e-dev: `api` 500 líneas (códigos 200, 201, 202, 401, 403, 404 y 422) y `worker` 167 líneas: **0 trazas, 0 excepciones, 0 respuestas 5xx** |

## Verificaciones solo manuales (no bloquean la fase)

Quedan para la compuerta H3 con teléfonos reales en 3.5:

- Cámara sin galería (`capture="environment"`) en Android 14+ e iPhone instalados: que el selector no ofrezca fotos de
  la galería.
- GPS real en zona rural de Urabá: precisión y tiempo de la lectura al abrir la entrega; que la escala de
  `position.timestamp` vista en WebKit de Playwright (plan 18) no se repita en un iPhone real.
- Firma con el dedo en pantallas pequeñas.

## Revisión de código

`03.3-REVIEW.md`: 1 crítico, 7 advertencias, 6 informativos. CR-01 y WR-01..07 corregidos antes del ciclo 1, uno por
commit con su prueba (`03.3-REVIEW-FIX.md`); IN-01..06 quedan como informativos. De 3.2: WR-06, IN-03, IN-04 y el
contador `seq` resueltos; IN-01 e IN-02 siguen abiertos (no tocan la entrega).

## Decisiones confirmadas durante la ejecución

- **D-03, retención de la ubicación de la entrega:** 3 años, como COORDENADAS_ENTREGA (`docs/legal/datos-personales.md`),
  confirmada por el desarrollador el 2026-12-17 (ADR-031, `d93fc90`).
