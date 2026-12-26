# Verificación de la fase 4.2: reporte diario a cuentas y exportación de facturables

Solo ids técnicos, conteos, semillas, tiempos y estados.

## Suite local

2026-12-25, desde `just db-reset` (cadena 0001 a 0030), sobre `a8d41049`, con la revisión de código de la fase aplicada
(`04.2-REVIEW-FIX.md` y `04.2-REVIEW-consola-FIX.md`). Orden: API, siembra del administrador y los repartidores 1 a 17, e2e y
contrato. `just test-scripts`, `just lint`, `pnpm test` y el build corrieron a la vez que la API.

| Comprobación | Resultado |
|---|---|
| API (`pytest --cov`, en ocho grupos) | 7.883 en verde, 3 saltadas, 0 fallos; 7.886 de 7.886 recolectadas |
| Cobertura global | 99 % (17.933 sentencias, 126 sin cubrir) |
| Cobertura `envios` | 99 % (2.697, 8 sin cubrir) |
| Cobertura `reportes` | 99 % (1.600, 4 sin cubrir) |
| Cobertura `conectores/imile` | 99 % (1.466, 4 sin cubrir) |
| Demás umbrales del `justfile` | todos cumplidos |
| `pnpm test` | web 1.302, repartidor 552, ui 87; 0 fallos |
| `just lint` (ruff, formato, mypy, eslint, typecheck) | 0 |
| `just test-scripts` | 0 |
| `pnpm --filter web build` | 0 |
| `pnpm e2e` | 105 en verde, con `reportes.spec`; `cierre_ms=1071` |

Las pruebas de `just test` se corrieron por grupos, con la cobertura combinada al final y los umbrales leídos del `justfile`.
La siembra local se hizo después de la suite de la API y no antes: con esos repartidores,
`test_pendientes_sin_repartidores` falla (`deferred-items.md`).

Migraciones de la fase frente a `origin/dev`: solo `20261226000000_0030_reportes.sql`.

### Contrato de API en local

`scripts/contrato-api.sh local`: **VERDE**. 165 operaciones probadas (15 excluidas), 3.645 casos, **0 respuestas 5xx**, 0
respuestas 401, 36 s, semilla `1364747302`. 41 escrituras con 2xx: `/bodega/clasificacion/lecturas` 14,
`/devoluciones/consulta` 13 (no escribe), `/devoluciones/marcas` 13 (con ids inexistentes solo guarda la clave de
idempotencia) y `/diagnostico/ping` 1. 178 incumplimientos informativos.

## Ciclo 1

`just cierre-fase` el 2026-12-25, de 14:55 a 15:44 de Bogotá.

PR del ciclo 1: #126 (https://github.com/gerentelucglogistics-ctrl/LUCG/pull/126), fusionado por `lucglogisticsbot`; SHA de
fusión y release `f2f90bb4ef5548aabe906bed8af7265268bc1ba2`.

| Paso | Run | Resultado |
|---|---|---|
| CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51839697920 | `cambios`, `guardia`, `api`, `web`, `visual-sitio` y `e2e-preview` en success |
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51843649811 | `cambios`, `migraciones / migrar`, `desplegar-api`, `apps`, `sentry`, `sembrar-e2e` y `e2e / verificar` en success |
| e2e-dev (job del mismo run) | mismo run | 163 en verde y 5 saltadas; `cierre_ms=3146` |

- `reportes.spec`: pasaron las dos pruebas de dev. La tercera (CLI con la hora de mañana) es solo local y se saltó.
- Las otras 4 saltadas: una de `driver-sin-red`, una de `login`, una de `rls-externos` y una de `consola-imile`.
- Contrato de API en dev: **VERDE**, 165 operaciones (15 excluidas), 3.645 casos, **0 respuestas 5xx**, 0 respuestas 401,
  192 s de los 240 permitidos, semilla `2532109322`.

### Migración 0030 en dev

El job aplicó `20261226000000_0030_reportes.sql`. Con el MCP de Supabase, solo lectura: `list_migrations` la incluye, y
`reportes_diarios`, `reporte_diario_eventos`, `listas_facturables` y `lista_facturable_envios` tienen **RLS activa**.

### Ensayo del reporte

- `just reportes-dev emitir --cuenta c1c766b8-d934-4c75-8712-8dae9c06d7bb --dia 2026-12-25 --ahora 2026-12-26T07:00:00-05:00`:
  reporte nuevo, con contenido, correo ENVIADA y reconteo **COINCIDE**.
- `just reportes-dev estado --dia 2026-12-24`: 0 reportes.
- `just reportes-dev encendidas`:

```
cuenta=61c4fb0c-0a50-422e-9d9e-c47d49790384 contrato=vigente prueba=si
cuenta=c1c766b8-d934-4c75-8712-8dae9c06d7bb contrato=vigente prueba=si
```

Cuentas encendidas en dev: 2, todas de prueba

IMILE no está en la lista. Las pruebas dejaron programado el apagado de las dos desde el 2026-12-26.

Reporte real esperado: cuenta 61c4fb0c-0a50-422e-9d9e-c47d49790384, día 2026-12-25, después de las 07:00 de Bogotá del 2026-12-26

### Sentry y registros de dev

El job `sentry` registró la release. **La organización de Sentry de LUCG no se pudo consultar desde la sesión**, así que no
está comprobado que no haya errores nuevos en `web`. Sustituto para `api` y `worker`, como en la 4.1, con los registros de
Railway dev: `api`, últimas 5.000 líneas, y `worker`, 304 líneas: 0 trazas, 0 errores y 0 respuestas 5xx.

## Reporte real de las 7:00

Reporte real: ENVIADO, COINCIDE, emitido 07:00 de Bogotá

Cuenta 61c4fb0c-0a50-422e-9d9e-c47d49790384, día 2026-12-25. Comprobado el 2026-12-26 a las 07:34 de Bogotá con
`just reportes-dev estado --cuenta <esa cuenta> --dia 2026-12-25`:

```
cuenta=61c4fb0c-0a50-422e-9d9e-c47d49790384 correo=ENVIADA reconteo=COINCIDE emitido=2026-12-26T07:00-05:00 enviadas=1
```

- **Nadie lo lanzó.** El worker de dev corrió `emitir_reporte_diario` y `procesar_reporte_diario` para esa cuenta y ese día. En
  la base, el reporte se emitió a las 07:00:03 y su notificación se creó en el mismo segundo, con un solo intento.
- **Uno solo.** Un reporte y una notificación ENVIADA. Las reconciliaciones siguientes no lo repitieron.
- **Todas las cuentas:** `estado --dia 2026-12-25` da dos, las mismas de `encendidas` en el ciclo 1. La otra, c1c766b8…, es la
  del ensayo: también dice 07:00 porque se emitió a mano con `--ahora`; su notificación es del 2026-12-25 a las 15:45. El
  trabajo de las 7:00 no la duplicó.
- **Registros del worker:** últimas 1.500 líneas, 0 trazas y 0 errores. Sentry de LUCG sigue sin poder consultarse desde la sesión.
- «ENVIADA» quiere decir que el proveedor aceptó el correo. La dirección es la de entrega simulada: nadie lo leyó en un buzón real.

## Trazabilidad

De `04.2-VERIFICATION.md`. Rutas: `rep/` es `apps/api/app/modules/reportes/`, `env/` es `apps/api/app/modules/envios/`, `t/` es
`apps/api/tests/` y `web/` es `apps/web/src/consola/`.

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 | 06, 13, 21 | `t/reportes/test_correo_reporte.py:83`, `:121`; `test_movimientos.py:349` | `rep/correo_diario.py:28`, `:69`; `rep/movimientos.py:236`; `rep/exportacion_diario.py:20` |
| D-02 | 06, 09 | `t/reportes/test_exportacion_diario.py:135`; `test_calculo_diario.py:167` | `rep/exportacion_diario.py:150`; `rep/calculo_diario.py:277` |
| D-03 | 05, 06, 09, 13, 19 | `t/reportes/test_exportacion_diario.py:143`, `:234`; `test_calculo_diario.py:256`; `test_contenido.py:240`; `test_correo_reporte.py:146` | `app/core/config.py:26`, `:39`; `rep/calculo_diario.py:185`; `rep/movimientos.py:222`; `rep/exportacion_diario.py:98` |
| D-04 | 06, 09 | `t/reportes/test_calculo_diario.py:234`; `test_exportacion_diario.py:178`, `:271`; `test_contenido.py:131` | `rep/calculo_diario.py:157`; `rep/exportacion_diario.py:104` |
| D-05 | 11, 13, 15, 16, 17, 19, 21 | `t/reportes/test_worker.py:113`; `test_correo_reporte.py:317`; `test_api_diarios.py:598`; `ReporteDiario.test.tsx:260`, `:292` | `app/jobs/worker.py:614`, `:663`; `app/modules/recepcion/notificaciones.py:468`; `rep/router_diarios.py:140` |
| D-06 | 02, 11, 15, 23 | `t/reportes/test_diario.py:124`, `:138`; `test_worker.py:113`; `t/test_migracion_0030.py:129` | `rep/diario.py:36`, `:94`, `:110`; migración 0030, línea 34 |
| D-07 | 03, 05, 15, 18, 21 | `t/cuentas/test_reglas.py:90`, `:97`, `:102`; `test_contratos.py:294`; `FormularioContrato.test.tsx:208`; en dev solo hay 2 cuentas encendidas, de prueba (`verificacion.md`) | `app/modules/cuentas/reglas.py:114`; `rep/activacion.py:24`; `web/pantallas/FormularioContrato.tsx:471` |
| D-08 | 06, 11, 13, 16, 19 | `t/reportes/test_calculo_diario.py:429`; `test_diario.py:269`, `:497`; `test_api_diarios.py:228`; `ReportesDiarios.test.tsx:101` | `rep/calculo_diario.py:210`; `rep/diario.py:169`, `:178`; `rep/consulta_diarios.py:46` |
| D-09 | 02, 05, 06, 11 | `t/reportes/test_movimientos.py:99`, `:122`; `test_diario.py:319`; `test_concurrencia.py:183` | `rep/movimientos.py:153`, `:168`; `rep/diario.py:53`; migración 0030, línea 79 |
| D-10 | 04, 07 | `t/envios/test_pasos.py:156` a `:195`, `:222`; `t/reportes/test_meses.py:31`; `test_facturables.py:227` | `env/pasos.py:118`, `:129`; `rep/facturables.py:152`; `rep/meses.py:15` |
| D-11 | 04, 07, 20 | `t/reportes/test_facturables.py:244`; `t/envios/test_pasos.py:180`, `:252`; `test_pasos_lectura.py:141` | `env/pasos.py:138`; `rep/facturables.py:206`; la derivación no se toca |
| D-12 | 03, 07, 12, 20 | `t/reportes/test_facturables.py:272`, `:291`; `test_exportacion_facturables.py:258`; `t/cuentas/test_contratos.py:247`, `:260` | `rep/facturables.py:134`, `:189`, `:280`; `app/modules/cuentas/reglas.py:93` |
| D-13 | 07, 12 | `t/reportes/test_facturables.py:192`; `test_exportacion_facturables.py:174` | `rep/facturables.py:225`, `:272`; `rep/exportacion_facturables.py:49` |
| D-14 | 02, 10, 12, 14, 17, 20, 21 | `t/reportes/test_confirmacion.py:200`, `:295`, `:348`, `:393`; `t/test_migracion_0030.py:261`; `Facturables.test.tsx:629`, `:640` | `rep/confirmacion.py:148`, `:169`; migración 0030, líneas 118 a 131; `web/pantallas/Facturables.tsx:277` |
| D-15 | 02, 07, 10, 20 | `t/reportes/test_meses.py:23`; `test_facturables.py:312`; `test_confirmacion.py:404`; `t/test_migracion_0030.py:234` | `rep/meses.py:32`; `rep/facturables.py:275`; migración 0030, línea 113 |
| D-16 | 07, 12, 14, 20 | `t/reportes/test_exportacion_facturables.py:183`, `:286`; `test_facturables.py:537`; `test_api_facturables.py:533` | `rep/exportacion_facturables.py:49` a `:76`, `:134`; `flete_por_envio` no aparece en `rep/` |
| D-17 | 08, 11, 16, 19, 21, 23 | `t/reportes/test_reconteo.py:361`, `:596`, `:608`, `:726`; `test_diario.py:363`; `test_concurrencia.py:215`. Los diez días de H4 se cuentan en 4.4 | `rep/reconteo.py:86`, `:211`, `:237`; `rep/diario.py:235`, `:260` |
| D-18 | 01, 23 | Revisión de documentos | ADR-036 §11, REQUIREMENTS (R52 «Partial») y la fase propuesta en `deferred-items.md` |
| D-19 | 03, 05, 11, 15, 18, 21, 23 | `t/reportes/test_activacion.py:134`, `:273`; `test_diario.py:162`; `test_worker.py:133`, `:183`; `ContratosCuenta.test.tsx:222` | `rep/activacion.py:46`, `:80`; `rep/diario.py:126`; `web/pantallas/ContratosCuenta.tsx:31` |

| Criterio | Prueba | Evidencia |
|---|---|---|
| SC1 | `t/reportes/test_worker.py:113`, `:288`; `test_concurrencia.py:136`; `test_correo_reporte.py:83`; `test_diario.py:231` | `app/jobs/worker.py:612` (cada 10 min), `rep/diario.py:110` (`por_emitir`, desde las 7), `rep/diario.py:137` (`emitir`), `rep/correo_diario.py:69`; `unique (cuenta_id, dia)` en la migración 0030, línea 34 |
| SC2 | `t/reportes/test_exportacion_diario.py:143`, `:178`, `:234`; `test_diario.py:319` | `rep/exportacion_diario.py:35`, `:48`, `:98`, `:121`; `rep/movimientos.py:86`, `:168` |
| SC3 | `t/cuentas/test_contratos.py:294`; `t/reportes/test_activacion.py:134`; `test_calculo_diario.py:429`; `test_diario.py:497` | `app/modules/cuentas/reglas.py:114`; `rep/activacion.py:75`; `rep/calculo_diario.py:210`; `rep/diario.py:169` |
| SC4 | `t/reportes/test_reconteo.py:361`, `:596`, `:608`, `:726`; `test_api_diarios.py:367`, `:598`; `ReporteDiario.test.tsx:146`, `:152`, `:279` | `rep/reconteo.py:86`, `:211`, `:237`; `rep/router_diarios.py:67`, `:92`, `:140`; `web/pantallas/ReporteDiario.tsx:39`, `:182` |
| SC5 | `t/reportes/test_facturables.py:192`, `:244`, `:272`; `test_exportacion_facturables.py:164`, `:286` | `rep/facturables.py:177`, `:230`, `:303`; `env/pasos.py:129`; `rep/exportacion_facturables.py:177` |
| SC6 | `t/reportes/test_confirmacion.py:295`, `:348`, `:404`; `test_confirmacion_concurrencia.py:114`, `:143`; `test_facturables.py:312`; `Facturables.test.tsx:606` | `rep/confirmacion.py:169`; `rep/meses.py:32`; migración 0030, líneas 97, 113 y 126 a 131; `rep/router_facturables.py:189`; `web/pantallas/Facturables.tsx:277` |
| SC7 | `reportes.spec` en dev, contrato de API en dev y el reporte real | Ciclo 1 (PR #126) y sección «Reporte real de las 7:00»; ciclo 2 y promoción, abajo |

- La lista de facturables (D-10 a D-16, SC5 y SC6) no tiene requisito propio en REQUIREMENTS: sale de la meta de la fase. El
  «Partial» de R52 habla solo del reporte diario y del WhatsApp, no de ella.
- «Por revisar» no se puede provocar por la consola, porque ningún flujo deshace hoy una entrega: se probó por el servicio.
- Confirmar una lista con éxito se probó en la API contra la base local y en la consola con la API simulada, no en un e2e.

### Límites aceptados (ADR-036)

- El reconteo prueba la aritmética, no que los datos estén completos. Recorre todos los eventos de la cuenta: 400.000 en 3 a 6 s
  en local.
- Si el archivo de IMILE se carga después de las 7:00, el aviso de datos sale a diario y las entregas llegan un día tarde.
- El reporte del último día de una cuenta apagada sale hasta 7 días después; pasado ese plazo solo se avisa.
- Un envío con una fecha que no es creíble va a «Por revisar» y no se cobra solo.
- Lo «Por revisar» y los devueltos de un mes sin facturables pasan a una lista posterior.
- Mientras falte `TELEFONO_COORDINACION`, el reporte sale sin teléfono.

## Ciclo 2

PR del ciclo 2: #127

Solo documentos: fusionado por el bot en `66f285b`; «Despliegue a dev» run 51948733235, success. Migraciones, API, siembra y
e2e se saltaron porque no hay código nuevo desde el ciclo 1 (ADR-017).

## Promoción

PR de promoción: #128

- Fusionado en `main` por el bot con `just promover-prod`; merge commit `2eca95355731a769b2ca99ea6d5fa7c8ab7ed464`. Antes no
  había ningún run de prod en `waiting` ni un PR abierto de `dev` a `main`.
- «Despliegue a prod» run 51951136428: `waiting` el 2026-12-26, a la espera de jaras97. El agente no lo aprobó ni lo tocó.
- Al aprobarlo se aplica en prod la migración 0030 (`20261226000000_0030_reportes.sql`).
- **En prod no sale ningún correo del reporte** hasta que alguien encienda el interruptor en el contrato de una cuenta (D-07).
