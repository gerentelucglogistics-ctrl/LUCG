# Verificación — Fase 2.4 Captura rápida, etiqueta LUCG e impresión

**Fecha:** 2026-12-11 (UTC) · **Rama:** `fase/02.4-captura-etiqueta` · **Requisitos:** R30 (parte 2.4: captura rápida y
etiqueta LUCG; API y portal siguen en 5.2); R31 sin cambio de estado; R01 y R03 Complete (remitente de OCASIONAL; bodega
en `envios.crear`)

Nada contra prod ni `main` desde el agente: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main`. El MCP de
Supabase (solo lectura) y `scripts/railway-dev.sh` apuntan solo a dev. En este archivo solo hay ids técnicos, conteos,
códigos HTTP, estados y enlaces: ningún correo, token, clave ni nombre de persona.

## Suite local (antes del ciclo 1)

Base local reiniciada desde cero (`just db-reset`: migraciones hasta `20261214000000_0019_captura_etiquetas.sql` y seed),
sin leer ningún `.env`. Planes 01–11 fusionados en la rama.

| Comando | Resultado |
|---|---|
| `just db-reset` | exit 0; aplica `20261214000000_0019_captura_etiquetas.sql` sobre base limpia junto con el seed |
| `just test` (API) | **4300 passed**, 0 failed (380 s); cobertura global 98,9 % (9296 sentencias, 101 sin cubrir; umbral 70 %) |
| cobertura `app/modules/envios` | 1875 / 8: 99 % (umbral 90 %) |
| cobertura `app/modules/conectores/imile` | 1456 / 4: 99 % (umbral 90 %) |
| cobertura `app/modules/liquidacion` | 1501 / 13: 99 % (umbral 90 %) |
| cobertura `app/modules/recepcion` | 2005 / 45: 98 % (umbral 90 %) |
| cobertura `app/modules/etiquetas` (nuevo umbral de la fase) | 270 / 2: 99 % (umbral 90 %) |
| cobertura `app/core/auth.py` + `app/core/permisos.py` | 80 / 1: 99 % (umbral 90 %) |
| `pnpm test` (dentro de `just test`) | web **341 passed** (33 archivos); ui y driver en verde; exit 0 |
| `just lint` (`ruff check`, `ruff format --check`, `mypy app`, `pnpm lint`, `pnpm typecheck`) | exit 0; mypy sin errores (128 archivos); 286 archivos formateados |
| `python3 -I scripts/tests/dominio_check.py` | OK (21 estados, 51 transiciones, 32 eventos) |
| `python3 -I scripts/glosario.py --check` | OK |
| `playwright test e2e/recepcion.spec.ts e2e/captura-envio.spec.ts --project=local` | **5 passed** (setup, recepción y los 3 de captura-envio: «Nuevo envío» con la caja aquí, «Imprimir etiquetas» recibe PDF, sobrante convertido en envío con guía LUCG) |

Notas de la suite local:
- `just sembrar-local` exige `SUPABASE_URL`, `SUPABASE_SECRET_KEY` y las credenciales de e2e en el entorno; se tomaron de
  `supabase status` (pila local) con un usuario de e2e desechable solo local. La pila local (API, worker, web) corrió en
  puertos alternos porque el 8000 estaba ocupado por un proceso ajeno al proyecto.
- El primer intento del ciclo 1 (CI run 48742607861, `d312f01`) falló en `web` por `pnpm build` (`tsc -b` revisa las
  pruebas, `pnpm typecheck` no): tipo del espía de `window.open` en `apps/web/src/consola/lib/imprimir.test.ts`.
  Corregido en `71137d8` (`fix(fase-2.4)`); `pnpm build` local en verde antes de repetir.

## Ciclo 1 en dev

`just cierre-fase` desde el checkout principal (segundo intento, tras la corrección anterior).

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/80 |
| Fusionado por | lucglogisticsbot (`scripts/fusionar-dev.sh` vía `just cierre-fase`), 2026-12-11T08:53:51Z |
| SHA de fusión | `b0a6ab9270bae18271d142cdceeb4148b00a409a` (release de Sentry) |
| Run de CI | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48744765276 (success sobre `71137d8`, con los umbrales nuevos de recepción y etiquetas y `schema.ts` al día) |
| Run de deploy-dev (migración 0019, API, worker, web) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48748995245 (cambios, migraciones / migrar, desplegar-api, apps, sentry, sembrar-e2e, e2e / verificar en success) |
| Run de e2e-dev (incluye `recepcion.spec.ts` y `captura-envio.spec.ts`, no saltados) | mismo run: **146 passed, 3 skipped** (las tres omisiones conocidas: `login.spec.ts:6`, `rls-externos.spec.ts:77`, `consola-imile.spec.ts:166`) |
| `captura-envio.spec.ts` en dev | `:61` «Nuevo envío» con la caja aquí (2.6 s), `:73` «Imprimir etiquetas» recibe un PDF sin caché (2.1 s), `:85` sobrante convertido en envío con guía LUCG (8.1 s): passed |
| `recepcion.spec.ts` en dev | `:74` relación, recepción por lector y cámara, dañado, sobrante, faltante, acta, correo y aceptación (12.9 s): passed |

## Esquema en dev [BLOCKING]

MCP de Supabase, solo dev, solo lectura.

| Comprobación | Resultado |
|---|---|
| `list_migrations` incluye `20261214000000` | sí (`0019_captura_etiquetas`, aplicada por migrate.yml; última de 19) |
| Restricciones (`pg_constraint`) | `relacion_bultos_envio_posicion_key`, `relaciones_archivo_por_origen`, `relaciones_captura_estado`: 3 filas |
| Índice (`pg_indexes`) | `relaciones_captura_abierta` existe |
| RLS de `app.impresiones_etiqueta` (`pg_class.relrowsecurity`) | `true` |

## Sentry de dev

| Comprobación | Resultado |
|---|---|
| Sin errores nuevos de recepción, captura ni etiquetas tras el despliegue | release registrado por el job `sentry` (success). Como en 2.2, 2.3 y 2.3.1, la organización de Sentry no es consultable desde la sesión; sustituto: logs de Railway dev tras el despliegue (`scripts/railway-dev.sh logs`), `api` (500 líneas) y `worker` (122 líneas): **0 trazas, 0 excepciones, 0 respuestas 5xx** (las 5 coincidencias de «error» son el parámetro `resultado=error` de consultas con 200) |
