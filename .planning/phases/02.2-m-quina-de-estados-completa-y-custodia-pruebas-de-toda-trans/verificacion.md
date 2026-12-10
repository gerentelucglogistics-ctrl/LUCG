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
por API coincide con el detalle del envío, y la consola la muestra (Playwright `dev`, passed). La revisión de código
(`02.2-REVIEW.md`) dejó 7 advertencias y 6 informativos: WR-01..WR-04, WR-07 e IN-05 corregidos con prueba, WR-05 y
WR-06 documentados, IN-01..IN-04 e IN-06 diferidos. El ciclo 2 lleva esas correcciones a dev y D-20 se repite sobre ese
despliegue (sección «Ciclo 2 y D-20 repetida»: 1820/0 distintos, Playwright passed, Sentry sin issues nuevos). La
promoción (PR #63) espera la aprobación de jaras97 en prod. Ningún requisito R30–R33 se cierra en 2.2: la fase endurece R12–R14.

## Criterios de éxito del ROADMAP

| # | Criterio | Evidencia |
|---|---|---|
| 1 | Toda transición de la matriz probada en dos niveles (pura desde el documento y contra Postgres con 7 roles y actores cruzados) y cobertura de `app/modules/envios` ≥ 90 % (D-19) | `test_exhaustivo_puro.py`, `test_exhaustivo_db_usuario.py`, `test_exhaustivo_db_cruzado.py`, `test_propiedades.py`; job `api` del CI de los PR #61 y del ciclo 2; cobertura de envíos 99 % |
| 2 | Estado y custodia por bulto con envío agregado; proyección = derivación (D-01..D-05) | `test_agregacion.py` (441 combinaciones), `test_derivacion.py`, `test_registrar_evento.py`; dev: `comparar` con 0 distintos en los ciclos 1 y 2 |
| 3 | Custodio verificado contra el catálogo de bodegas y los repartidores, y cadena de custodia consultable por API y consola (D-11..D-14) | 0014 en dev; `test_custodia.py`, `test_cadena.py`, `Envio.test.tsx`; dev: `GET /custodia` = `GET /envios/{id}`; Playwright `consola-custodia` passed |
| 4 | Verificación en dev por API y Playwright, con evidencia en este archivo (D-20) | Secciones «D-20 en dev» y «Ciclo 2 y D-20 repetida» |

La compuerta del hito H2 («una recepción real con diferencias documentada en acta») es de la fase 2.3 (CONTEXT D-18:
acta y `RECEPCION_CERRADA` son de 2.3); no es criterio de 2.2.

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

## Ciclo 2 y D-20 repetida (plan 14)

`./scripts/cierre-fase.sh "Fase 2.2: correcciones de la revisión y verificación (ciclo 2)"` como el bot. Lleva a dev las
correcciones de la revisión (WR-01..WR-04, WR-07, IN-05) y la documentación de cierre.

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/62 |
| Fusionado por | `lucglogisticsbot` con `scripts/fusionar-dev.sh` |
| SHA de fusión (release de Sentry) | `3a90eebe8f74bc529aef556e9c0eb48ad286593c` |
| CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48324615703 (cambios, guardia, api, web, visual-sitio y e2e-preview en success; e2e-preview tras volver a correr solo ese job, ver abajo) |
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48336031233 (cambios, migraciones / migrar, apps, desplegar-api, sentry, sembrar-e2e y e2e / verificar en success) |
| e2e-dev | **142 passed, 3 skipped** (las mismas tres omisiones conocidas del ciclo 1) |

**Incidencias del ciclo 2 (sin cambio de código):**

1. El PR #62 nació en conflicto con `dev` porque `fusionar-dev.sh` fusiona con squash: `7f5b589` (#61) tenía las mismas
   líneas que los commits de la rama. Se comprobó que el árbol de `7f5b589` es idéntico al de la cabeza del PR #61
   (`faedb91`, contenida en la rama) y se integró `origin/dev` con `git merge -s ours` (árbol de la rama sin cambios),
   sin push forzado.
2. Vercel omitió las vistas previas del commit de integración (`32f70ab`, «Skipped - Not affected»: no cambia el árbol
   de `apps/web`) y `e2e-preview` falló en la espera y en el respaldo A10. Como en el PR #53 de 1.5, se creó por la API
   de Vercel, con el token del agente, una vista previa (no producción) de `lucg-web` solo para ese sha
   (`dpl_3vAREMh5QiaXZ8cyhPifseC4YBrZ`, READY), sin cambiar la configuración del proyecto, y se volvió a correr solo el
   job fallado: success. Backlog conocido: «respaldo de preview por rama en CI».

### D-20 repetida sobre `3a90eeb`

| Comprobación | Resultado |
|---|---|
| `just custodia-dev comparar` (toda la base de dev, solo lectura; `APP_ENV=dev` desde Railway dev, guardia de WR-01) | **revisados: 1820, iguales: 1820, distintos: 0**; exit 0 |
| `just custodia-dev sembrar ...` con los mismos actores del ciclo 1 | `envío 01fb64fd-6fc9-4820-97f7-10ffa5401579: 0 registrados, 6 duplicados` (idempotente; nada nuevo escrito) |
| Playwright `e2e/consola-custodia.spec.ts` (proyecto `dev`, e2e-dev del run 48336031233) | `✓ 43 [dev] › e2e/consola-custodia.spec.ts:31:1 › la consola muestra la cadena de custodia de los dos bultos del envío sintético (3.7s)`: **passed**, no skipped; desde WR-07 la prueba falla en dev si falta el envío |

### Sentry y logs de dev (ciclo 2)

- Sentry (org `lucg-logistics`), por la API con el token del agente del llavero (`sentry-lucg`; el CLI local está en otra
  organización): proyectos `api`, `web` y `driver` con **0 issues** con `firstSeen` posterior al ciclo 1 (2026-12-09
  08:00Z) y al ciclo 2 (15:00Z); releases `7f5b589` y `3a90eeb` con `newGroups` 0; 0 issues sin resolver de `api` vistos
  desde el ciclo 2. Control: la misma consulta sin filtro devuelve los 2 issues históricos de `api` (último 2026-11-27),
  así que la lista vacía es un cero real. Esto cierra también el pendiente de Sentry del ciclo 1.
- Logs del servicio `api` de Railway dev desde el redespliegue (553 líneas, cubren comparar, siembra y e2e-dev): **0
  respuestas 5xx, 0 trazas ni excepciones, 0 `CADENA_NO_DERIVABLE`**.

## Revisión de código y suite tras las correcciones

`02.2-REVIEW.md` (gsd-code-reviewer, 65 archivos): 0 críticos, 7 advertencias, 6 informativos. Estado de cada hallazgo:

| Hallazgo | Estado | Commit | Efecto |
|---|---|---|---|
| WR-01 guardia del CLI abierta sin `APP_ENV` | corregido | `04635ba` | `cli_custodia` exige `APP_ENV` explícito (local, test o dev) igual al de la configuración y niega un host o base con «prod»; `just custodia-dev` lo recibe de Railway dev (`APP_ENV=dev`) |
| WR-02 regla D-12 dentro de la derivación pura | corregido | `a76ff5b` | ver la desviación de D-12 en la tabla de decisiones |
| WR-03 D-08 externo solo probado con contexto interno | corregido (falla segura) y documentado | `ec32740` | actor USUARIO con contexto no interno → 403 `EVENTO_SIN_PERMISO` antes de tocar nada; la escritura con la sesión de la cuenta queda para 5.2 (`riesgos-abiertos.md`, `permisos.md`) |
| WR-04 `org_tipo` y `estado_cuenta` del actor externo | corregido | `8613b84` | todo `org_tipo` ≠ `lucg` es externo; cuenta no ACTIVA → 403 |
| WR-05 el contexto de sistema actúa como cualquier `actor_id` | documentado, diferido | `f5e19ff` | comentario de `db.py` corregido; el cambio de código va a una fase con plan |
| WR-06 ENTREGADO + SINIESTRADO → SINIESTRADO | documentado, **por confirmar: liquidación** | `18ba53b` | `transiciones.md` y `riesgos-abiertos.md` con la alternativa por bulto (ENTREGADO_PARCIAL y prorrateo en H4/H6) |
| WR-07 Playwright de D-20 podía saltarse | corregido | `e792f1f` | en el proyecto `dev` falla si falta el envío sintético |
| IN-05 errores de otra cuenta antes del 403 | corregido | `a252460` | crear sobre otra cuenta es 403 antes de resolver |
| IN-01, IN-02, IN-03, IN-04, IN-06 | diferidos | — | migración (IN-01), regla de dominio (IN-02), contrato de la API (IN-03), receta de Railway (IN-04), alcance de una prueba (IN-06) |

Suite tras las correcciones (gsd-verifier, `02.2-VERIFICATION.md`): API **3451 passed**, cobertura de `app/modules/envios`
y `app/modules/conectores/imile` 99 %; `ruff` y `mypy` limpios; `Envio.test.tsx` 11 passed; `glosario.py --check` y
`dominio_check.py` OK. Veredicto: 20/20 decisiones verificadas, `human_needed` por Sentry y por repetir D-20 en el ciclo 2.

## Cobertura de decisiones (D-01..D-20)

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 Eventos con `bulto_id`; estado y custodia por bulto; envío derivado | 04, 07 | `test_derivacion.py`, `test_registrar_evento.py` | ADR-023; `EventoPorBultoNoSoportado` retirado; dev: cadena con 2 bultos en estados distintos |
| D-02 Tabla de agregación bultos → envío, documento ↔ código | 01 | `test_agregacion.py` (441 combinaciones, paridad con `transiciones.md`) | `transiciones.md` § «Agregación de bultos al envío»; `dominio_check` OK |
| D-03 Evento sin `bulto_id` → bultos que lo admiten; ninguno → 409 sin insertar | 04, 07 | `test_derivacion.py`, `test_registrar_evento.py` | SAVEPOINT revierte todo |
| D-04 SINIESTRO y CORRECCION por bulto; cargo PERDIDO por envío; reverso sin `estado_destino` | 04, 07 | `test_correccion.py`, `test_cargos.py`, `test_registrar_evento.py` | SINIESTRADO solo por agregación; WR-06 por confirmar |
| D-05 Proyección = derivación por bulto y agregada | 04, 09, 12 | `test_propiedades.py` (hypothesis, 1..3 bultos), `test_cli_custodia.py` | dev: `comparar` 1819/0 distintos (ciclo 1) y ciclo 2 (sección siguiente) |
| D-06 Permiso por tipo de evento revisado en `registrar_evento` | 03, 05, 08, 15 | `test_permisos_evento.py`, `test_permisos.py` | `PERMISO_EVENTO` (29 tipos USUARIO); actor leído de `app.usuario_sesion` |
| D-07 Reparto por rol | 03 | `test_permisos.py`, `test_permisos_evento.py` | `docs/dominio/permisos.md` (segunda tabla, evento → permiso) |
| D-08 Externos solo crear, relación y anular en su cuenta; consulta nada | 03, 08 | `test_permisos_evento.py` (incl. contexto de cuenta, WR-03), `test_exhaustivo_db_usuario.py` | WR-03, WR-04, IN-05 corregidos; escritura real con sesión de cuenta en 5.2 |
| D-09 SINIESTRO solo coordinador o superadministrador, con valor cobrado y soporte | 03, 05, 08 | `test_permisos_evento.py`, `test_registrar_evento.py` | permiso `envios.siniestro`; `_validar_siniestro` en el servicio |
| D-10 Sin endpoints de escritura de eventos | 10, 12 | `test_permisos_evento.py::test_no_hay_post_de_eventos` | router de envíos solo GET; la siembra de dev usa el servicio por CLI |
| D-11 Catálogo de bodegas y custodio verificado | 02, 05, 08, 15 | `test_migracion_0014.py`, `test_custodia.py` | dev: 0014 aplicada, APARTADO principal, RLS `true` |
| D-12 El actor es quien recibe | 04, 08 | `test_custodia.py` (rechazo en CUSTODIA_REPARTIDOR y TRANSFERENCIA), `test_derivacion.py` (tolerancia de lo guardado) | **Desviación (WR-02):** la regla pasó de `derivacion._custodia_id` a `servicio._verificar_custodios` (CORRECCION exenta). Los eventos nuevos se rechazan igual; los guardados siguen derivando (proyección = derivación, cadena 200) |
| D-13 FALTANTE con el custodio anterior como responsable | 08 | `test_custodia.py` | `payload._servidor.responsables` (`bulto_id`, `custodia_tipo`, `custodia_id`) |
| D-14 Cadena de custodia por envío y por bulto (API y consola) | 10, 11 | `test_cadena.py`, `Envio.test.tsx`, `e2e/consola-custodia.spec.ts` | dev: `GET /custodia` 200 = detalle; Playwright `dev` passed |
| D-15 IMILE fija la bodega principal; BODEGA nula se presenta como la principal | 06, 10 | `conectores/imile/test_servicio.py`, `test_payloads.py`, `test_detalle_bodega_principal.py` | dev: envíos IMILE existentes derivan igual (0 distintos); ningún evento editado |
| D-16 Filas de H3–H5 activas y probadas | 04, 09 | `test_exhaustivo_puro.py`, `test_exhaustivo_db_usuario.py` | sin interruptor por hito |
| D-17 Faltante que aparece → DEVUELTO_BODEGA | 01 | `test_exhaustivo_puro.py` (fila de la matriz) | `transiciones.md`; `riesgos-abiertos.md` por confirmar con LUCG |
| D-18 `RECEPCION_CERRADA` e IMILE_LLEGADA sobre GUIA_CREADA intactas | 01, 04 | `test_derivacion.py`, `test_estados_vs_doc.py` | semántica del acta en 2.3 |
| D-19 Exhaustiva en dos niveles; cobertura ≥ 90 % | 04, 09 | `test_exhaustivo_puro.py`, `test_exhaustivo_db_usuario.py` (22 orígenes × 29 tipos × 7 roles), `test_exhaustivo_db_cruzado.py`, `test_propiedades.py` | cobertura de envíos 99 %; job `api` del CI |
| D-20 Verificación en dev por API y Playwright | 12, 13, 14 | `cli_custodia` (`sembrar`, `comparar`), `e2e/consola-custodia.spec.ts` | secciones «D-20 en dev» (ciclo 1) y «Ciclo 2 y D-20 repetida» |

## Decisiones de arquitectura

- **ADR-023** (`docs/adr/ADR-023-estado-por-bulto-y-agregacion.md`): estado y custodia por bulto; el envío se agrega por
  la tabla de `transiciones.md`; custodio verificado (bodegas del catálogo, repartidor por `usuarios.id`); responsable del
  FALTANTE en `_servidor`; CORRECCION sin `estado_destino` como auditoría. Aclaración en ADR-011 (enmienda D-06 de 1.1).

## Supuestos adoptados (por confirmar con LUCG)

| Supuesto | Dónde vive | Área |
|---|---|---|
| Orden de flujo de la agregación («menos avanzado») y regla A3 amplia | `transiciones.md`, ADR-023 | coordinación |
| Custodia del envío = la del bulto representante | ADR-023 | coordinación |
| Reparto de permisos de eventos fuera de lo que fija D-07 | `permisos.md` | gerencia |
| Custodio REPARTIDOR identificado por `usuarios.id` del actor (la ficha por `repartidores_usuario_unico`) | ADR-023 | coordinación |
| Responsable del FALTANTE en `payload._servidor.responsables`, sin columna nueva | ADR-023 | bodega |
| CORRECCION sin `estado_destino` no cambia estado ni custodia (auditoría) | ADR-023 | coordinación |
| Terminales mixtos: ENTREGADO + DEVUELTO_REMITENTE → ENTREGADO (factura como entregado) | `transiciones.md`, `riesgos-abiertos.md` | liquidación |
| ENTREGADO + SINIESTRADO → SINIESTRADO: PERDIDO completo y sin facturación (WR-06) | `transiciones.md`, `riesgos-abiertos.md` | **por confirmar: liquidación** |
| INTENTO_PARCIAL sin `bulto_id` lleva los bultos a ENTREGADO_PARCIAL; 3.3 decide si exige `bulto_id` | ADR-023, `riesgos-abiertos.md` | coordinación |
| Escritura de usuarios externos con la sesión de la cuenta: RLS o endpoint con contexto interno en 5.2 (WR-03) | `riesgos-abiertos.md`, `permisos.md` | — (técnico, 5.2) |
| Faltante que aparece → DEVUELTO_BODEGA (D-17) | `riesgos-abiertos.md` | bodega |

## Requisitos

R12, R13 y R14 siguen Complete (desde 1.1) con la nota «endurecido en 2.2 (verificacion.md)». R31, R42 y R44 conservan su
estado con la nota «preparado en 2.2». Ningún requisito R30–R33 se cierra en 2.2.

## Después de aprobar prod (jaras97)

El agente no aprueba el entorno prod ni toca datos de prod (regla 9). No hay pasos humanos nuevos además de aprobar: la
migración 0014 (catálogo de bodegas con la principal APARTADO) la aplica `deploy-prod.yml` en su job de migraciones.

### Verificación de solo lectura del agente

Sin MCP ni credenciales de prod, después de la aprobación: `gh run list --workflow deploy-prod.yml` para ubicar el run
aprobado y `gh run view <id> --log` para confirmar «Applying migration 20261210000000_0014_bodegas.sql» y los jobs en
success. Se anota aquí. Si la migración fallara, se corrige con una migración nueva en la fase siguiente, nunca a mano.

## Promoción (plan 14)

Con el ciclo 2 en verde, `just promover-prod "Fase 2.2: Máquina de estados por bulto y custodia"` como el bot. La primera
corrida se detuvo con «El check api está en pending; no se fusiona» (sin fusionar); la segunda reutilizó el PR, esperó los
checks y lo fusionó. El agente no aprobó ni disparó prod, no usó `gh pr merge` a mano ni hizo push a `main`.

| Evidencia | Valor |
|---|---|
| PR de promoción dev → main | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/63, fusionado por `lucglogisticsbot` con `scripts/promover-prod.sh` en `main` (`75feda51d650fda4580c3fb63f73fac2134385e0`) |
| `deploy-prod.yml` (espera la aprobación de jaras97) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48341083630 |

**Cola de prod:** `deploy-prod.yml` usa `concurrency: deploy-prod` sin cancelar. El run de la promoción de 2.1
(https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48188188487, `3702905`) sigue esperando aprobación, así
que el run de 2.2 queda en `pending` detrás de él. jaras97 decide: aprobar primero el de 2.1 y luego el de 2.2, o
rechazar el de 2.1 y aprobar solo el de 2.2, que ya contiene 2.1 (las migraciones 0011–0014 se aplican en orden en una
sola corrida). Los pasos humanos de prod de 2.1 (`URL_CLAVE`, SMTP) siguen vigentes; 2.2 no agrega ninguno.

## Pendientes

1. Aprobación de prod por jaras97 (sección anterior) y, después, la lectura del log del run aprobado por el agente
   (0014 aplicada; y los avisos 0011–0013 pendientes de 2.1).
2. Confirmación de LUCG de los supuestos de la tabla «Supuestos adoptados», en especial WR-06 (por confirmar: liquidación).
3. Diferidos de `02.2-REVIEW.md`: WR-05 (contexto de sistema) e IN-01, IN-02, IN-03, IN-04, IN-06.
4. Escritura de usuarios externos con la sesión de la cuenta (WR-03), en 5.2.
5. Backlog de CI: respaldo de vista previa por rama cuando Vercel omite un commit («Not affected»).
