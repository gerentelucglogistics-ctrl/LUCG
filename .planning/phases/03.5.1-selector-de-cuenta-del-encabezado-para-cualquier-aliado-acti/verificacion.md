# Verificación — Fase 3.5.1 Selector de cuenta para cualquier aliado activo; sección IMILE según el conector

**Fecha:** 2026-12-23 · **Rama:** `fase/03.5.1-selector-cuenta` · **Alcance:** decisiones D-01..D-17 y criterios SC1..SC4

Nada contra prod ni `main` desde el agente. El MCP de Supabase (solo `select`) apunta a dev. En este archivo solo hay ids
técnicos, conteos, estados y enlaces: ningún correo, clave ni nombre de persona.

## Suite local (antes del ciclo 1)

Base local reiniciada desde cero, sin leer ningún `.env`; usuarios de e2e desechables solo locales. API en :8010, web en
:5183 y driver en :5184 (el :5173 lo usaba otro proyecto de la máquina).

| Comando | Resultado |
|---|---|
| `just db-reset` y siembra del administrador y los repartidores 1..17 | exit 0; sin migraciones nuevas en la fase |
| Suite de la API (`just test`, repartida en tres procesos, cada uno con una copia de la base recién reiniciada; cobertura combinada y los mismos umbrales) | **6383 passed**, 0 fallidas; cobertura global **99 %** (umbral 70 %) |
| Cobertura `envios` / `conectores/imile` / `liquidacion` | 99 % / 99 % / 99 % (umbral 90 %) |
| Cobertura del resto de módulos con umbral | recepcion 98; etiquetas, inventario, vehiculos, hojas_ruta y core 99; bodega, dispositivos, sync, entregas, novedades y conflictos 100 |
| Unitarias | web **869** (código final), driver **552**, ui **84** |
| `just test-scripts`, `just lint`, `dominio_check.py`, `glosario.py --check`, `pnpm --filter web build` | exit 0 |
| `pnpm e2e` (proyectos `local` y `consola-imile`, código final) | **98 passed**, 0 fallidas, 0 saltadas; `selector-cuenta` 6/6, `consola-sesion` 2/2, `consola-imile` 51 |
| `scripts/compuerta-ensayo.sh` (código final, `9143eefb`) | **ok** en 233 s: corrida A falla a propósito, B con diferencias=0 en 2026-10 y 2026-11, C no cierra sin confirmar, D deja los dos meses CERRADOS con huella |

La API no cambió después de su suite: lo posterior solo toca la web y la documentación.

### Corridas que fallaron antes de quedar en verde

| Qué | Causa | Resolución |
|---|---|---|
| e2e, 1.ª corrida: 96 pasadas y 2 fallidas | `recepcion`: el worker local arrancó sin `CORREO_PROVEEDOR=memoria`. `consola-sesion`: la página no cargó en 5 s, con carga media de 44 en 12 núcleos | Variable corregida; 2.ª corrida 98/98 |
| Driver: 3 de 552 por tiempo agotado | Carga de la máquina; la fase no toca esa app | Repetida: 552/552 |
| Ensayo: 2 corridas fallidas en la carga del archivo | El Storage local no arrancaba a tiempo tras el reinicio (`HealthCheckTimeoutError`, carga media 35–60). Sin bloqueos en la base ni `CUENTA_SIN_CONECTOR`: no fue la guarda | Repetido con la máquina descargada: ok |

## Revisión de código

| Revisión | Resultado |
|---|---|
| `/code-review` de la fase | 4 importantes. Corregidos tres (`8f949acf`): Liquidación pedía el total de todas las cuentas mientras cargaba la elegida; «Buscar envío» se quedaba cargando sin cuentas activas; el cierre no decía que hay que reactivar la cuenta inactiva. El cuarto (DA pendientes fuera de ALIADO) es el supuesto A1: ver la comprobación previa |
| `/simplify` | Una sola consulta del conector y estados de cuenta compartidos |
| `03.5.1-REVIEW.md` | 0 críticos, 4 advertencias corregidas (`9143eefb`) con prueba, 3 informativos (uno corregido, dos en `deferred-items.md`) |

## Comprobación previa en dev

Con el MCP de Supabase, solo `select`, antes de fusionar (2026-12-23):

| Consulta | Resultado |
|---|---|
| (1) DA sin confirmar por tipo de cuenta: `app.equivalencias_repartidor` con `confirmado = false` unida a `app.cuentas`, agrupada por `tipo` | **0** en todos los tipos; no bloquea |
| (2) Importaciones por tipo de cuenta: `app.importaciones` unida a `app.cuentas`, agrupada por `tipo` | ALIADO 40, DIRECTO 2 (se esperaban las de «E2E Cuenta B») |
| (3) ALIADO activas y conector de la primera con contrato vigente por nombre | 3 activas, 2 con conector; la primera **usa** el conector |

**Supuesto A1 en prod:** el desarrollador corrió la consulta (1) en prod para cuentas que no son ALIADO e informó **0** DA sin
confirmar (2026-12-23, antes de aprobar prod). El agente no accedió a prod. Las importaciones de cuentas que no son ALIADO no se
contaron en prod; si las hubiera, dejarían de verse en la consola, sin bloquear el cierre.

## Ciclo 1

PR del ciclo 1: #112

| Paso | Evidencia |
|---|---|
| Fusión | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/112, por `lucglogisticsbot` con `scripts/fusionar-dev.sh`; commit `797c4c149c91972606025f570ed9b3ff6ebcce47` |
| CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51452461324: api, web, guardia, visual-sitio y `e2e-preview` (web nueva contra la API anterior, D-17) en verde |
| deploy-dev y e2e-dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51457249283: cambios, migraciones, apps, desplegar-api, sentry, sembrar-e2e y `e2e / verificar` en success |
| Siembra | «cuentas e2e listas: A, B con su guía y la aliada sin conector» |
| e2e de dev | **157 passed, 4 skipped, 0 failed** |

| Spec | Pasadas | Saltadas |
|---|---|---|
| `selector-cuenta` | 6 | 0 |
| `consola-sesion` | 2 | 0 |
| `consola-imile` | 50 | 1 |
| `rls-externos` | 8 | 1 |

**Desviación del plan 08:** pedía cero saltadas en los cuatro specs. Las dos saltadas («un envío de la cuenta IMILE responde
404 a los usuarios de A y de B» y «No liquidable») dependen de datos de la cuenta «E2E IMILE» (sin pendientes ni nombres
por confirmar). Las mismas cuatro pruebas ya se saltaban en el despliegue de 3.5 (run 50378130619), así que no las causa la
fase. «No liquidable» sí pasó en local.

### Sentry de dev

La organización de Sentry no se consultó desde la sesión. Sustituto, como en 3.5: logs de Railway dev tras el despliegue
(versión `797c4c1`). `api` 2120 líneas (1937×200, 93×201, 29×202, 8×401, 4×403, 10×404, 29×409, 3×422) y `worker` 206:
**0 trazas, 0 excepciones, 0 respuestas 5xx**.

## Trazabilidad

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 | 02, 07, 09 | `tests/cuentas/test_conector.py`, `test_guarda_conector.py`; runbook Paso 0 | Suite local; `docs/runbooks/arranque-prod.md` |
| D-02 | 02, 05 | `tests/cuentas`; `Cuentas.test.tsx`, `Cuenta.test.tsx` | Suite local |
| D-03 | 04, 06 | `Marco.test.tsx`, `Consola.test.tsx`, `rutas.test.ts` | `selector-cuenta` en dev |
| D-04 | 04, 06 | `Consola.test.tsx` («Liquidación no depende del conector») | `selector-cuenta` en dev |
| D-05 | 03, 09 | `test_guarda_conector.py`, `tests/liquidacion/test_api.py` | `selector-cuenta` (409) en dev |
| D-06 | 02, 03, 09 | `test_guarda_conector.py` | `selector-cuenta` (409) en dev |
| D-07 | 02, 04 | `tests/cuentas`; `lib.test.tsx` | `selector-cuenta` en dev |
| D-08 | 06 | `Consola.test.tsx` | `selector-cuenta` (enlace pegado, sin peticiones IMILE) en dev |
| D-09 | 04 | `Marco.test.tsx` | Suite local |
| D-10 | 04 | `lib.test.tsx`, `Marco.test.tsx` | `selector-cuenta` (cuenta por defecto) en dev |
| D-11 | 04, 07 | `Marco.test.tsx` | `selector-cuenta` y `consola-sesion` en dev |
| D-12 | 06, 07 | `CierreMes.test.tsx` (cuentas inactivas) | Suite local; runbook |
| D-13 | 03, 09 | `test_verificacion_del_cierre_sigue_sin_guarda`; detalle por id 404, 409 y 200 | Suite local |
| D-14 | 02, 03, 09 | `test_cuenta_inexistente_responde_como_antes`; carga: conector antes que contrato | Suite local |
| D-15 | 01, 08 | `scripts/tests/sembrar-cuentas-e2e.test.sh`; `compuerta-ensayo.sh` | Ensayo ok; siembra de dev ok |
| D-16 | 05, 06 | `Cuentas`, `Cuenta`, `Repartidores` y `CierreMes` (`.test.tsx`) | Suite local |
| D-17 | 04, 05 | `Marco.test.tsx` (API anterior), `Cuenta.test.tsx` («—») | `e2e-preview` del PR #112 |

| Criterio | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| SC1 | 02, 04, 07 | `selector-cuenta`: aliada nueva sin recargar | e2e-dev, run 51457249283 |
| SC2 | 04, 06, 07 | `selector-cuenta`: menú y enlace pegado | e2e-dev, run 51457249283 |
| SC3 | 03, 09, 07 | `selector-cuenta`: 409; `test_guarda_conector.py` | e2e-dev, run 51457249283 |
| SC4 | 04, 05, 07 | `selector-cuenta`: cuenta por defecto y `?cuenta=` | e2e-dev, run 51457249283 |

### Supuestos de RESEARCH

| Supuesto | Observado |
|---|---|
| A1 | En dev, 0 DA sin confirmar en cualquier tipo de cuenta. En prod, 0 en cuentas que no son ALIADO, según la consulta que corrió el desarrollador |
| A2 | La siembra de dev terminó con la guía de la Cuenta B lista |
| A3 | Falso en parte: se ajustaron pruebas de pantallas IMILE durante la fase |
| A4 | Hay índice por `cuenta_id` en `app.importaciones` (migración 0006) y la guarda es una consulta por clave. No se midió el tiempo |

## Ciclo 2 y promoción

PR del ciclo 2: #113

PR de promoción: #114

| Paso | Evidencia |
|---|---|
| Ciclo 2 (solo documentos) | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/113, commit `2d33fbc`; run 51467724983: sin código nuevo, migraciones, API y e2e saltados (ADR-017) |
| Promoción | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/114, fusionado por `lucglogisticsbot` con `scripts/promover-prod.sh`; merge commit `a5ec8c2094646d63b6dc12bae85ad1bbf1f8c2a5` |
| Primer intento | No fusionó: el check `web` del push a dev (run 51467724850) falló al compilar `apps/site`, que no resolvió la fuente de `next/font/google`. Las pruebas pasaron, el sitio no cambió desde prod y la otra corrida del mismo commit pasó. Se repitió ese trabajo: verde |
| Despliegue a prod | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51471847231, en `waiting` al escribir esto: espera la aprobación de jaras97 |
| Runs de prod anteriores sin resolver | Entre los 10 últimos, ninguno en espera. La fase no trae migraciones |
