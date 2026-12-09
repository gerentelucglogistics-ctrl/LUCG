# Verificación — Fase 2.2 Máquina de estados completa y custodia por bulto

**Fecha:** 2026-12-09 (UTC) · **Rama:** `fase/02.2-m-quina-de-estados-completa-y-custodia-pruebas-de-toda-trans` ·
**Requisitos:** R12, R13, R14

Nada contra prod ni `main` desde el agente: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main`. El MCP de
Supabase (solo lectura) y `scripts/railway-dev.sh` apuntan solo a dev. En este archivo solo hay ids técnicos, conteos,
códigos HTTP y enlaces: ningún correo, token, clave ni nombre de persona.

## Resumen

La fase llegó a dev en el ciclo 1 (PR #61) con la suite completa en verde desde cero y la migración 0014 aplicada por el
pipeline: la bodega principal APARTADO existe en dev con RLS. D-20 quedó demostrado en dev: la derivación coincide con la
proyección en los 1819 envíos de dev (0 distintos), la siembra del envío sintético de dos bultos es idempotente, la cadena
por API coincide con el detalle del envío, y la consola la muestra (Playwright `dev`, passed).

## Suite local (plan 13, antes del ciclo 1)

Base local reiniciada desde cero (`just db-reset`: migraciones hasta `20261210000000_0014_bodegas.sql` y seed), sin leer
ningún `.env`.

| Comando | Resultado |
|---|---|
| `just db-reset` | exit 0; aplica `20261210000000_0014_bodegas.sql` sobre base limpia junto con el seed |
| `just test` (API) | **3433 passed**, 0 failed; cobertura global 99,34 % (umbral 70 %) |
| cobertura `app/modules/envios` | 1834 sentencias, 9 sin cubrir: 99 % (umbral 90 %) |
| cobertura `app/modules/conectores/imile` | 1492 / 4: 99 % (umbral 90 %) |
| cobertura `app/modules/liquidacion` | 1501 / 13: 99 % (umbral 90 %) |
| cobertura `app/core/auth.py` + `app/core/permisos.py` | 80 / 1: 99 % (umbral 90 %) |
| `pnpm test` (dentro de `just test`) | web 207, ui 84, driver 64 |
| `pnpm lint && pnpm typecheck`; `ruff check`, `ruff format --check`, `mypy app` | exit 0; mypy sin errores (106 archivos) |
| `python3 -I scripts/tests/dominio_check.py` | OK (21 estados, 51 transiciones, 32 eventos) |
| `python3 -I scripts/glosario.py --check` | OK |

## Ciclo 1 (plan 13)

`./scripts/cierre-fase.sh "Fase 2.2: máquina de estados completa y custodia por bulto"` (la receta `just cierre-fase` con
título), como el bot.

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/61 |
| Fusionado por | `lucglogisticsbot` con `scripts/fusionar-dev.sh` (2026-12-09T08:16:14Z) |
| SHA de fusión (release de Sentry) | `7f5b58983de0162beda381fb3cc41fa7d2dd66ef` |
| CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48255592141 (cambios, guardia, api, web, e2e-preview y visual-sitio en success). El job `api` corre la suite entera con cobertura, incluida la exhaustiva de transiciones y el umbral de `envios` ≥ 90 %; `web` comprueba `schema.ts` al día |
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48259284471 (cambios, migraciones / migrar, desplegar-api, apps, sembrar-e2e, sentry y e2e / verificar en success) |
| e2e-dev | proyecto `dev` + `consola-imile` + `dev-driver`: **142 passed, 3 skipped** (las mismas tres omisiones conocidas de 2.1: `login.spec.ts` contexto, `rls-externos` envío IMILE sin pendientes y la acción «No liquidable» de `consola-imile`) |
| PR hacia `main` abiertos por la sesión | 0 |

## Esquema en dev (plan 13) [BLOCKING]

`migrate.yml` (job `migraciones / migrar`, entorno `dev`) aplicó `20261210000000_0014_bodegas.sql` («Applying migration
20261210000000_0014_bodegas.sql»); nunca `supabase db push` a mano. Consultas de solo lectura con el MCP de Supabase
(solo dev):

| Comprobación | Resultado |
|---|---|
| `20261210000000` en `supabase_migrations.schema_migrations` | 1 (es la última versión aplicada) |
| `app.bodegas` con `principal` y `codigo = 'APARTADO'` | 1 (total de bodegas: 1; id `b0de9a00-0000-4000-8000-000000000001`) |
| `relrowsecurity` de `app.bodegas` | `true` |
| tablas de `app` sin RLS | 0 |

## D-20 en dev (plan 13)

Todo con el código de la fase ya desplegado (SHA `7f5b589`). El CLI corrió en local con las variables del servicio `api`
de Railway dev (`just custodia-dev ...` → `scripts/railway-dev.sh`, `APP_ENV=dev`). Ningún dato de dev se editó a mano.

### 1. Comparación global (D-05, D-15)

`just custodia-dev comparar` (toda la base de dev, solo lectura): **revisados: 1819, iguales: 1819, distintos: 0**; exit 0.
Los envíos IMILE existentes derivan con el código nuevo igual que su proyección guardada.

### 2. Actores (MCP de Supabase, solo lectura; por `roles`, sin correos)

| Actor | id |
|---|---|
| Cuenta e2e B (DIRECTO, ACTIVA, 1 contrato vigente) | `ebf0292d-fa69-4236-bc68-e42aa4627ec4` |
| Superadministrador e2e (actor interno de la siembra) | `44fce852-6cc9-41fd-9fbd-4a99e26fb8d9` |
| Repartidor e2e (ACTIVO, rol `repartidor`) | `a1240988-1321-4763-a695-e2d391f29cc2` |
| Superadministrador dedicado de dev (sesión de la API para las lecturas) | `f593a5e5-160e-41f1-93a2-30a33285ca18` |

El repartidor e2e no tenía ficha. Por la API de dev, con el superadministrador dedicado (clave aleatoria nueva puesta con
`scripts/sembrar-usuario-e2e.sh dev` vía `railway-dev.sh`; token solo en un archivo modo 600 del scratchpad, nunca
impreso): `POST /api/v1/repartidores` ficha sintética «E2E» `006b3a6b-04ff-4b32-bde9-0ceffa92630c` (vinculación
POR_ENTREGA, activa) → **201**; `PATCH /api/v1/usuarios/a1240988-…` con `roles: ["repartidor"]` y esa ficha → **200**
(repetido con la misma `Idempotency-Key` → 200). No se ligó ninguna ficha de un repartidor real.

### 3. Siembra (R13)

`just custodia-dev sembrar --cuenta ebf0292d-… --actor-interno 44fce852-… --actor-repartidor a1240988-…`:

| Corrida | Salida |
|---|---|
| 1 | `envío 01fb64fd-6fc9-4820-97f7-10ffa5401579: 6 registrados, 0 duplicados` |
| 2 | `envío 01fb64fd-6fc9-4820-97f7-10ffa5401579: 0 registrados, 6 duplicados` (idempotente) |

### 4. Cadena por API

Con el superadministrador dedicado de dev, envío `01fb64fd-6fc9-4820-97f7-10ffa5401579`:

| Llamada | HTTP | Resultado |
|---|---|---|
| `GET /api/v1/envios/{id}/custodia` | **200** | 2 bultos. Bulto 1 `69bc8dfb-…` (`E2E-CUSTODIA-2-2-1`): tramos REMITENTE → BODEGA → REPARTIDOR; último REPARTIDOR, custodio `a1240988-…`, sin `hasta` (vigente). Bulto 2 `db8efa6b-…` (`E2E-CUSTODIA-2-2-2`): REMITENTE → BODEGA; último BODEGA, custodio `b0de9a00-…0001` (principal APARTADO), vigente |
| `GET /api/v1/envios/{id}` | **200** | `estado_operativo` ASIGNADO, custodia del envío BODEGA `b0de9a00-…0001`. Bultos: 1 EN_PODER_REPARTIDOR / REPARTIDOR `a1240988-…`; 2 ASIGNADO / BODEGA `b0de9a00-…0001`. **Coinciden** con el último tramo de cada bulto de la cadena |
| `GET /api/v1/envios/{id}/custodia?bulto_id=69bc8dfb-…` | **200** | 1 bulto, 3 tramos, último REPARTIDOR `a1240988-…` |
| `GET /api/v1/envios/{id}/custodia?bulto_id=db8efa6b-…` | **200** | 1 bulto, 2 tramos, último BODEGA `b0de9a00-…0001` |

### 5. Consola de dev (Playwright)

`e2e/consola-custodia.spec.ts` en el proyecto `dev`, dentro del e2e-dev del despliegue del ciclo 1 (job `e2e / verificar`
del run https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48259284471, que corrió después de la siembra):

```
✓ 43 [dev] › e2e/consola-custodia.spec.ts:23:1 › la consola muestra la cadena de custodia de los dos bultos del envío sintético (2.6s)
```

**passed** (no skipped): la referencia resolvió ENCONTRADO, la tarjeta «Cadena de custodia» mostró los dos bultos con
sus encabezados, ≥ 5 tramos, último tramo del bulto 1 «Repartidor … vigente» y del bulto 2 «Bodega … vigente». Se usó la
corrida de CI con las variables del entorno `dev` de GitHub porque en esta máquina no existe `.env.dev` (y `.env` no se lee).

### 6. Sentry y logs de dev

- El job `sentry` del despliegue registró el release `7f5b58983de0162beda381fb3cc41fa7d2dd66ef` (success).
- La organización `lucg-logistics` de Sentry no es consultable desde esta sesión (el CLI local está autenticado en otra
  organización y el MCP de Sentry requiere OAuth interactivo): queda para la verificación de la sesión principal.
- Sustituto: logs del servicio `api` de Railway dev desde el redespliegue (553 líneas, cubren siembra, lecturas y
  e2e-dev): **0 respuestas 5xx, 0 trazas ni excepciones, 0 `CADENA_NO_DERIVABLE`**; 10 peticiones a `/custodia`.
