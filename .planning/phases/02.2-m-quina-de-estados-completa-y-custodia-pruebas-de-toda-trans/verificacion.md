# Verificación — Fase 2.2 Máquina de estados completa y custodia por bulto

**Fecha:** 2026-12-09 (UTC) · **Rama:** `fase/02.2-m-quina-de-estados-completa-y-custodia-pruebas-de-toda-trans` ·
**Requisitos:** R12, R13, R14

Nada contra prod ni `main` desde el agente: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main`. El MCP de
Supabase (solo lectura) y `scripts/railway-dev.sh` apuntan solo a dev. En este archivo solo hay ids técnicos, conteos,
códigos HTTP y enlaces: ningún correo, token, clave ni nombre de persona.

## Resumen

(se completa al final del plan 13)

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
