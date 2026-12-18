# Verificación — Fase 3.5 Sincronización idempotente, conflictos, bandeja del coordinador

**Fecha:** 2026-12-18 (UTC) · **Rama:** `fase/03.5-sincronizacion` · **Requisitos:** R43 (cierra: conflictos de
sincronización y bandeja del coordinador); compuerta H3 en teléfonos reales (planes 18–20) para R34, R40, R41, R42, R44 y
R45

Nada contra prod ni `main` desde el agente: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main` fuera de
`scripts/promover-prod.sh`, sin `cli_custodia sembrar` / `custodia-dev sembrar` en dev. El MCP de Supabase (solo
`select`) y `scripts/railway-dev.sh` apuntan solo a dev. En este archivo solo hay ids técnicos, conteos, estados y
enlaces: ningún correo, token, clave ni nombre de persona.

## Suite local (antes del ciclo 1)

Base local reiniciada desde cero, sin leer ningún `.env`: variables de la pila local y usuarios de e2e desechables solo
locales en un archivo del scratchpad de la sesión. Planes 01–16 más las correcciones de la revisión (`03.5-REVIEW.md`:
`f00053fc`, `35a54b2e`, `b771a248`, `5282d4c8`, `927fc9a6`, `746944bf`) en la rama, HEAD `8ed20219`. Sin correcciones
nuevas durante la suite.

| Comando | Resultado |
|---|---|
| `just db-reset` | exit 0; cadena 0001..0028 sobre base limpia, la última `20261220000000_0028_conflictos_sync.sql` |
| `just sembrar-local`, `just sembrar-local-repartidor`, `-2` .. `-17` | exit 0 los dieciocho (administrador y repartidores '', 2..17) |
| `just test` (API) | **6275 passed**, 0 fallidas; cobertura global 99 % (14258 sentencias, 107 sin cubrir; umbral 70 %). Las 5 pruebas que fallaban en local por usuarios de e2e sobrantes (`tests/liquidacion/test_generacion.py::test_pendientes_sin_repartidores` y 4 de `tests/test_migracion_0011.py`) pasan tras el reinicio |
| cobertura `app/modules/conflictos` (umbral de CI 100 %, plan 09) | 435 / 0: **100 %**, sin desviación |
| cobertura `app/modules/sync` | 233 / 0: **100 %** |
| cobertura `app/modules/entregas` | 489 / 0: **100 %** |
| cobertura `app/modules/novedades` | 359 / 0: **100 %** |
| cobertura `app/modules/envios` | 2463 / 8: 99 % (umbral 90 %) |
| cobertura `app/modules/hojas_ruta` | 1337 / 10: 99 % (umbral 90 %) |
| cobertura `app/modules/conectores/imile` | 1456 / 4: 99 % |
| cobertura `app/modules/liquidacion` | 1531 / 13: 99 % |
| cobertura `app/modules/recepcion` | 1997 / 45: 98 % |
| cobertura `app/modules/etiquetas` | 273 / 2: 99 % |
| cobertura `app/modules/bodega` | 482 / 0: 100 % |
| cobertura `app/modules/inventario` | 580 / 1: 99 % |
| cobertura `app/modules/vehiculos` | 397 / 1: 99 % |
| cobertura `app/modules/dispositivos` | 258 / 0: 100 % |
| cobertura `app/core/auth.py`, `app/core/permisos.py` | 81 / 1: 99 % |
| `pnpm test` | exit 0; web 787 (53 archivos), driver 552 (36 archivos), ui 84 (8 archivos). Nota: dentro de la primera corrida de `just test`, con `just lint` corriendo a la vez en la misma máquina, 1 prueba de web (`Vehiculos.test.tsx`, «el alta reintenta con la misma Idempotency-Key…») se pasó del límite de 5 s por carga de CPU; `pnpm test` solo, sin carga concurrente, quedó 787/787 |
| `just lint` (ruff, ruff format, mypy, `pnpm lint && pnpm typecheck`) | exit 0 (ruff sin hallazgos, 459 archivos formateados, mypy sin errores en 197 archivos) |
| `python3 -I scripts/tests/dominio_check.py` | OK (21 estados, 55 transiciones, 32 eventos) |
| `python3 -I scripts/glosario.py --check` | OK |

### e2e locales

Pila local: API en :8010, worker, web en :5173 y driver en :5174 (build + preview), levantada con un script del
scratchpad que no lee ningún `.env`; detenida al terminar.

| Comando | Resultado |
|---|---|
| `playwright test --project=local e2e/bodega.spec.ts e2e/rutas.spec.ts e2e/cierre-ruta.spec.ts` | **17 passed** (cierre-ruta 8/8) |
| `playwright test --project=local-driver` | **17 passed, 1 skipped** (escenario 6 de `driver-sin-red`, solo WebKit, por diseño); `driver-conflicto-sin-red` **3/3** (entrega sin red con la hoja cerrada → un conflicto en la bandeja, fotos suben; el coordinador lo aplica: ENTREGADO, reenviar no duplica), `driver-entrega-sin-red` 3/3, `driver-novedad-sin-red` 3/3, `driver-sin-red` 6, `driver-hoja` 1, `driver-offline` 1 |
| `playwright test --project=local-driver-webkit` | **16 passed**, 0 saltadas; `driver-conflicto-sin-red` **3/3**, `driver-entrega-sin-red` 3/3, `driver-novedad-sin-red` 3/3, `driver-sin-red` 7 |

## Ciclo 1 en dev (2026-12-18)

| Paso | Evidencia |
|---|---|
| Revisión de código previa | `03.5-REVIEW.md`: 1 crítico y 6 advertencias; CR-01, WR-01..04 y WR-06 corregidos con prueba de regresión antes del ciclo; WR-05 diferido (requiere decisión) |
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/109, fusionado por `lucglogisticsbot` con `scripts/fusionar-dev.sh`; SHA de fusión `dc1e74e55530c83e863da9396dab83f7960cc8dd` (release de Sentry) |
| CI de la rama (incluye cobertura de conflictos al 100 %) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/50373045394 success |
| Run de deploy-dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/50378130619. Intento 1: cambios, migraciones / migrar, apps y desplegar-api success; `sentry` y `sembrar-e2e` fallaron en `actions/checkout` por GitHub (503 / sin conexión a github.com:443), e2e saltado. Intento 2 (`gh run rerun --failed`, run de dev): todos los jobs success, incluido `e2e / verificar` |
| sembrar-e2e | repartidores e2e 12..17 sembrados (pasos «Repartidor e2e 12 (conflicto sin red)» .. «17 (cierre de ruta)» ejecutados, no saltados) |
| e2e-dev | **151 passed, 4 skipped** (5.9 min). `driver-conflicto-sin-red` en `dev-driver`: 3/3 (1. sin red entrega y el coordinador cierra la hoja con el FALTANTE; 2. la ENTREGA va a la bandeja, «El coordinador lo revisa», las fotos suben; 3. el coordinador la aplica: ENTREGADO con prueba y fotos, reenviar no duplica). `cierre-ruta` en `dev`: 8/8 |

## Esquema en dev (MCP de Supabase, solo lectura)

| Comprobación | Resultado |
|---|---|
| `list_migrations` | incluye `20261220000000` `0028_conflictos_sync` (última) |
| `app.conflictos_sync` | existe, `relrowsecurity = true`, 0 filas antes de la compuerta |
| `app.evidencias_entrega.evento_id` | nullable (`YES`) |
| `app.evidencias_entrega.conflicto_id` y check `evidencias_entrega_origen` | presentes |

## Schemathesis

El paso de `e2e-dev.yml` no aporta evidencia: `uvx schemathesis` sin versión fijada instaló la 4.36.3, que rechaza
`--hypothesis-max-examples` («No such option»), y el paso termina en `|| true`; además `E2E_TOKEN_ADMIN` llega vacío. Es
un defecto anterior a la fase (el paso ya tenía `|| true` y token vacío en 3.4); queda anotado para corregir aparte
(fijar versión, `--max-examples`, autenticación y fallar ante 5xx).
Sustituto ejecutado a mano contra dev: `uvx schemathesis run https://api-dev.lucglogistics.com/openapi.json
--include-path-regex conflictos --checks not_a_server_error -n 30` → 4/142 operaciones, **439 casos, 439 pasados, 0
respuestas 5xx**; sin autenticación (todas 401/403), así que prueba la barrera de acceso y no la lógica autenticada, que
cubren las pruebas de la API (100 % de `conflictos`) y el e2e de dev.

## Sentry de dev

Release `dc1e74e` registrado por el job `sentry` (success en el intento 2). Como en fases anteriores, la organización de
Sentry no es consultable desde la sesión; sustituto: logs de Railway dev tras el despliegue, e2e-dev y schemathesis:
`api` 500 líneas (59×200, 1×202, 2×400, 408×401 —la corrida de schemathesis sin token—, 1×404, 28×405, 1×422) y `worker`
215 líneas: **0 trazas, 0 excepciones, 0 respuestas 5xx**.

## Comparar (A1, ADR-034 §8)

`just custodia-dev comparar` (solo lectura): **revisados 2048, iguales 2048, distintos 0**. La marca de entrega propia de
la CORRECCION de conflicto no cambia la re-derivación de lo existente.

## Compuerta H3

### Preparación (2026-12-18)

`bash scripts/compuerta-3-5.sh preparar "$HOME/lucg-compuerta-3-5"` → exit 0 (Playwright `compuerta-dev-3-5`: setup y
`preparar` pasados; los pasos siguientes se saltan hasta su turno). Salida fuera del repo con permisos 700: `corrida.json`
y `codigos.html`.

| Dato | Valor |
|---|---|
| Cuenta de simulacro (sin conector) | `30cdfd85-9537-4a6f-bb2f-5d732234f82a`, prefijo `SIM-H3-MXTHMKPT7861` |
| Teléfono A (Android) | hoja 32 `f0574b90-d079-4319-8153-2c8b1b728d82`: 4 envíos (E1..E4), 5 bultos; recaudo en E3 y E4 |
| Teléfono B (iPhone) | hoja 33 `60c529b9-269b-4523-a824-2d071a7a6517`: 4 envíos (E1..E4), 5 bultos; recaudo en E3 y E4 |
