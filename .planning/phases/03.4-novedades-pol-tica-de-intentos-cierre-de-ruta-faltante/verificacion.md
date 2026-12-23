# Verificación — Fase 3.4 Novedades, política de intentos, cierre de ruta, FALTANTE

**Fecha:** 2026-12-18 (UTC) · **Rama:** `fase/03.4-novedades` · **Requisitos:** R34 (regreso del vehículo), R43
(parcial: tipos NOVEDAD y REPROGRAMADO en la cola), R44

Nada contra prod ni `main` desde el agente: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main` fuera de
`scripts/promover-prod.sh`, sin `cli_custodia sembrar` / `custodia-dev sembrar` en dev. El MCP de Supabase (solo
`select`) y `scripts/railway-dev.sh` apuntan solo a dev. En este archivo solo hay ids técnicos, conteos, estados y
enlaces: ningún correo, token, clave ni nombre de persona.

## Suite local (antes del ciclo 1)

Base local reiniciada desde cero, sin leer ningún `.env`: variables de la pila local y usuarios de e2e desechables solo
locales en un archivo del scratchpad de la sesión. Planes 01–19 más las correcciones de la revisión (`03.4-REVIEW.md`,
status `fixed`) en la rama, HEAD `0e9c82b2`, más `224f11ec` (ver «Hallazgo durante la suite»).

| Comando | Resultado |
|---|---|
| `just db-reset` | exit 0; aplica `20261219000000_0025_causas_novedad_evidencia.sql`, `20261219000100_0026_regreso_hoja_ruta.sql` y `20261219000200_0027_pendientes_telefono.sql` sobre base limpia (cadena 0001..0027) |
| `just sembrar-local`, `just sembrar-local-repartidor`, `-2` .. `-11` | exit 0 los doce (administrador y repartidores '', 2..11) |
| `just test` (API) | exit 0; **6026 passed**; cobertura global 99 % (13759 sentencias, 107 sin cubrir; umbral 70 %) |
| cobertura `app/modules/envios` | 2434 / 8: 99 % (umbral 90 %) |
| cobertura `app/modules/conectores/imile` | 1456 / 4: 99 % |
| cobertura `app/modules/liquidacion` | 1531 / 13: 99 % |
| cobertura `app/modules/recepcion` | 1997 / 45: 98 % |
| cobertura `app/modules/etiquetas` | 273 / 2: 99 % |
| cobertura `app/modules/bodega` | 482 / 0: 100 % |
| cobertura `app/modules/inventario` | 580 / 1: 99 % |
| cobertura `app/modules/vehiculos` | 397 / 1: 99 % |
| cobertura `app/modules/hojas_ruta` | 1334 / 10: 99 % |
| cobertura `app/modules/dispositivos` | 258 / 0: 100 % |
| cobertura `app/modules/sync` | 206 / 0: 100 % |
| cobertura `app/modules/entregas` | 488 / 0: 100 % |
| cobertura `app/modules/novedades` (umbral nuevo de la fase) | 357 / 0: **100 %** (umbral 90 %) |
| cobertura `app/core/auth.py`, `app/core/permisos.py` | 81 / 1: 99 % |
| `just lint` (ruff, ruff format, mypy, `pnpm lint && pnpm typecheck`) | exit 0 |
| `python3 -I scripts/tests/dominio_check.py` | OK (21 estados, 55 transiciones, 32 eventos) tras `224f11ec`; antes fallaba (ver abajo) |
| `python3 -I scripts/glosario.py --check` | OK |
| `pnpm test` (dentro de `just test`) | exit 0; web 721 (50 archivos), driver 523 (36 archivos), ui 84 (8 archivos) |

**Hallazgo durante la suite (regla 1):** `dominio_check` (también corre en CI) fallaba: `docs/dominio/catalogos.md` no
listaba `RECEPTOR_NO_AUTORIZADO` ni `RECAUDO_INCOMPLETO`, las dos causas que agrega la 0025 (D-04). Corregido en
`224f11ec` (dos filas y una nota con la evidencia de ADR-033 §5); sin él, el check `api` del ciclo 1 habría quedado en
rojo.

### e2e locales

Pila local: API en :8010, worker, web en :5173 y driver en :5174 (build + preview), levantada con un script del
scratchpad que no lee ningún `.env`; detenida al terminar.

| Comando | Resultado |
|---|---|
| `playwright test e2e/bodega.spec.ts e2e/rutas.spec.ts e2e/cierre-ruta.spec.ts --project=local` | **17 passed** (cierre-ruta 8/8: retorno, faltante, legalización, regreso con km → CERRADA, cola tardía HOJA_CERRADA, intento extra en «Novedades») |
| `playwright test --project=local-driver` | **14 passed, 1 skipped** (escenario 6 de driver-sin-red, solo WebKit, por diseño); `driver-novedad-sin-red` 3/3, `driver-entrega-sin-red` 3/3, `driver-offline`, `driver-hoja`, `driver-sin-red` |
| `playwright test --project=local-driver-webkit` | **13 passed** (incluye `driver-novedad-sin-red` 3/3) |
| `playwright test --project=local-driver --project=local-driver-webkit` (los dos a la vez, 6 workers) | **27 passed, 1 skipped**: el inestable conocido de 3.2 (`driver-sin-red.spec.ts` prueba 2 en `local-driver`, `deferred-items.md`) pasó esta vez; sigue anotado para 3.5 |

## Comprobación A9 (ADR-033) y re-derivación previa

| Comprobación | Resultado |
|---|---|
| `just custodia-dev comparar` (solo lectura) con el código de la fase (`_LIMPIAN_HOJA`) contra los datos de dev, **antes** del ciclo 1 | revisados 1978, iguales 1978, **distintos 0**: el retorno que limpia la hoja no cambia la re-derivación de los datos existentes |
| `select count(*) from app.bultos where estado = 'DEVUELTO_BODEGA' and hoja_ruta_id is not null` (MCP, dev, solo lectura) | **0** (orquestador, antes del ciclo 1) |
| `select count(*) from app.hojas_ruta where estado = 'CERRADA'` (MCP, dev, solo lectura) | **0** (orquestador, antes del ciclo 1): A9 se cumple |

## Ciclo 1 en dev

`just cierre-fase` desde la rama `fase/03.4-novedades` en el checkout principal (el orquestador; el worktree del ejecutor
no puede tener esa rama), 2026-12-18. Después se recreó `fase/03.4-novedades` desde `dev` (`082a7d74`, sin diferencias con
`baf12a56`).

| Comprobación | Resultado |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/105, fusionado por `lucglogisticsbot` con `scripts/fusionar-dev.sh`; SHA de fusión `082a7d74456b7ecaf6793f74b9589041780f3e18` (release de Sentry) |
| Checks del PR (cambios, guardia, api con el umbral de `novedades`, web, e2e-preview, visual-sitio) | todos SUCCESS (también Vercel Preview Comments) |
| Run de deploy-dev (migraciones `20261219000000`, `20261219000100`, `20261219000200`; API, worker, web, driver) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/50272427983: cambios, migraciones / migrar, desplegar-api, apps, sembrar-e2e, sentry y e2e / verificar, todos success |
| `sembrar-e2e` (repartidores 7..11) | success: «Repartidor e2e 7..11» sembrados |
| e2e-dev: `driver-novedad-sin-red` en `dev-driver` y `dev-driver-webkit`; `cierre-ruta` en `dev` | **148 passed, 4 skipped** (las omisiones conocidas) en 5,7 min, más Humo y Schemathesis en verde. `driver-novedad-sin-red` 3/3 en `dev-driver` y 3/3 en `dev-driver-webkit`; `cierre-ruta` 8/8 en `dev` (ninguna omitida) |

## Esquema en dev (MCP, solo lectura, tras el ciclo 1)

| Comprobación | Resultado |
|---|---|
| `supabase_migrations.schema_migrations` tiene `20261219000000`, `20261219000100` y `20261219000200` |
| `app.causas_novedad`: `exige_foto`, `exige_nota` y 11 códigos | las dos columnas y **11** causas |
| `app.hojas_ruta`: columnas `regreso_*`, checks `hojas_ruta_regreso` y `hojas_ruta_regreso_datos` (validados, no NOT VALID) | 4 columnas `regreso_*`; los dos checks con `convalidated = true` |
| `app.dispositivos_repartidor.pendientes_reportados` | columna presente |

**0026 y prod:** la 0026 se editó en su lugar antes de llegar a dev (IN-03): si existen hojas CERRADA sin `regreso_en`
(o abiertas con datos de regreso) no aborta, emite un WARNING y deja el check NOT VALID. En dev se confirma con el MCP
tras el ciclo 1. **Prod no es consultable por el agente**: antes de aprobar, jaras97 decide si confirma que prod no tiene
hojas CERRADA sin `regreso_en` (con la 0021 nada escribía CERRADA, así que se espera 0; si las hubiera, el despliegue
igual termina y el check queda NOT VALID con el WARNING en el log de migrate).

## Re-derivación (regla 3)

| Comprobación | Resultado |
|---|---|
| `just custodia-dev comparar` tras el ciclo 1 (solo lectura) | revisados **2012**, iguales 2012, **distintos 0** (antes del ciclo: 1978/1978; la diferencia son los envíos que sembró e2e-dev) |

## Sentry de dev

| Comprobación | Resultado |
|---|---|
| Sin errores nuevos de novedades, hojas_ruta, sync, envios, entregas ni driver tras el despliegue | release `082a7d7` registrado por el job `sentry` (success). Como en fases anteriores, la organización de Sentry no es consultable desde la sesión; sustituto: logs de Railway dev (`scripts/railway-dev.sh logs --service …`) tras el despliegue y e2e-dev: `api` 500 líneas (466×200, 4×201, 5×202, 8×401, 4×403, 10×404, 3×422) y `worker` 197 líneas: **0 trazas, 0 excepciones, 0 respuestas 5xx** |

## Verificaciones solo manuales (no bloquean la fase)

Quedan para la compuerta H3 con teléfonos reales en 3.5 (`03.4-VALIDATION.md`, «Verificaciones solo manuales»):

- Cámara de la novedad (foto de fachada o del bulto dañado, solo cámara, guía sin rostros ni documentos) en Android 14+
  e iPhone instalados.
- GPS de la novedad en zona rural de Urabá (nunca bloquea; precisión y tiempo reales).
- Ruta completa sin señal con novedades, reprogramación y segunda visita, sincronizada sin pérdidas.

## Revisión de código

`03.4-REVIEW.md` (status `fixed`): 2 críticos, 9 advertencias y 8 informativos, en dos partes (A: API y migraciones;
B: consola, PWA, e2e y CI). **CR-01, CR-02 y WR-01..09 corregidos antes del ciclo 1**, uno por commit con su prueba
(CR-01 `bbafec55`, CR-02 `0df39833`, WR-01 `a106c139`, WR-02 `e705f5d0`, WR-03 `bb1e7a60`, WR-04 `94f659e4`, WR-05
`a3df9ba1`, WR-06 `85cc9bda`, WR-07 `d6cb6fae`, WR-08 `36df6dd4`, WR-09 `1b65309c`); IN-02 (`cc98c8b3`), IN-03
(`d81f5b60`, 0026 editada antes de dev) e IN-07 (`adb5e434`) también corregidos; IN-01, IN-04, IN-05, IN-06 e IN-08
quedan informativos. Tres reglas cambiaron y están en la enmienda de ADR-033 (2026-12-18):

- un bulto en poder del repartidor no se reasigna hasta su retorno (409 `EN_PODER_REPARTIDOR`, CR-02);
- la `fecha_acordada` debe caer dentro de la ventana de intentos (422 `FECHA_FUERA_DE_VENTANA`, WR-03);
- las decisiones de la consola se fechan con el reloj del servidor (`hora_dispositivo` nula, WR-04).

## Cobertura de decisiones

Pruebas de API corridas desde `apps/api` sobre la base local; los números entre paréntesis son las pruebas
seleccionadas en la re-corrida del plan 20 (2026-12-18, todas exit 0; detalle en `03.4-VALIDATION.md`). Driver: 523
pruebas en 36 archivos; consola: 721 en 50. e2e: `driver-novedad-sin-red.spec.ts` (plan 18) y `cierre-ruta.spec.ts`
(plan 19) en local (arriba) y en dev (ciclo 1).

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 novedad del envío entero, un INTENTO_FALLIDO por bulto, atómica | 02, 05, 08, 14, 18 | `tests/novedades/test_novedad.py -k "atomica or parcial"` (4); driver `cola/novedad.test.ts` | e2e `driver-novedad-sin-red` escenario 2: todo sube una vez, reenviar no duplica (local Chromium y WebKit; dev en el ciclo 1) |
| D-02 evidencia según la causa; GPS nunca bloquea | 03, 06, 08, 15 | `test_novedad.py -k "causa or evidencia or ubicacion"` (20), `tests/test_migracion_0025.py` + `test_seed_catalogos.py` (30); driver `entrega/Novedad.test.tsx`, `SeccionFotos.test.tsx` | escenario 1 (OTRO sin nota → error junto al campo, no encola); escenario 2 con foto de fachada; `exige_foto` / `exige_nota` en el catálogo (A1) |
| D-03 reintento el mismo día | 02, 08, 15, 18 | `tests/sync/test_entrega.py -k reintento` (1); driver `entrega/Parada.test.tsx` | escenario 3: segunda visita → ENTREGADO y el historial conserva el intento |
| D-04 causas RECEPTOR_NO_AUTORIZADO y RECAUDO_INCOMPLETO | 03 | `test_migracion_0025.py`, `test_seed_catalogos.py` (11 causas) | `docs/dominio/catalogos.md` al día (`224f11ec`); 11 códigos en dev (ciclo 1) |
| D-05 un intento por envío por día de Bogotá, hora efectiva | 04, 05 | `tests/envios/test_intentos.py` (30), `test_intentos_db.py` (8), `tests/test_hora_dispositivo_cruda.py` (3) | WR-04: las decisiones de la consola usan la hora del servidor (`coalesce(hora_efectiva, hora_servidor)`, `test_decisiones.py::test_la_consola_no_inventa_la_hora_del_dispositivo`) |
| D-06 agotado bloquea reasignar hasta la decisión | 05, 06, 11, 16, 17, 19 | `tests/hojas_ruta/test_asignacion.py -k agotado` (7), `tests/envios/test_validar_rutas.py -k agotado` (4), `tests/novedades/test_decisiones.py -k "reprogramar and agotado"` (7) | e2e `cierre-ruta`: «Autorizar intento extra» deja asignable el agotado; WR-01 (lectura INTENTOS_AGOTADOS antes de EN_OTRA_HOJA) y WR-02 (extra solo sobre agotado, `NO_AGOTADO`) |
| D-07 ventana desde el primer intento, días calendario | 04, 05 | `test_intentos.py` (A3 inclusiva), `test_asignacion.py` (CR-01: política en el día de la hoja destino) | CR-01 corregido (`bbafec55`): una hoja de mañana no toma un envío cuya ventana vence hoy |
| D-08 reprograman repartidor y coordinador, fecha acordada | 05, 08, 11, 14, 15, 17 | `tests/novedades/test_reprogramado.py` + `tests/envios/test_rutas_novedad.py -k reprogram` (40) | e2e escenario 2 con fecha acordada para mañana; WR-03: fecha fuera de la ventana → 422 `FECHA_FUERA_DE_VENTANA` (decisión, coordinador y cola) |
| D-09 bodega escanea el retorno en la consola | 09, 16, 19 | `tests/hojas_ruta/test_cierre.py -k retorno` (16); consola `CierreRuta.test.tsx` | e2e `cierre-ruta`: retorno por escaneo del agotado |
| D-10 todo lo no entregado vuelve; RETORNO_BODEGA limpia la hoja | 02, 09, 10 | `tests/envios/test_derivacion.py -k hoja` (34) | CR-02: un bulto en poder del repartidor no se reasigna sin su retorno (409 `EN_PODER_REPARTIDOR`, `test_validar_rutas.py`, `test_asignacion.py`, `test_custodia.py`); A9: `comparar` 1978/1978 iguales antes del ciclo |
| D-11 el coordinador confirma el FALTANTE; aviso del teléfono | 07, 09, 14, 16 | `test_cierre.py -k "faltante or telefono"` (14), `tests/sync/test_lote.py -k cola_restante` (6); driver `cola/sync.test.ts` | e2e `cierre-ruta`: «Marcar faltante» con observación; WR-07 (`X-Cola-Restante` cuenta solo pendientes) |
| D-12 regreso del vehículo → CERRADA; después `HOJA_CERRADA` | 03, 08, 10, 16, 19 | `tests/hojas_ruta/test_regreso.py` + `tests/test_migracion_0026.py` (37), `test_concurrencia.py -k regreso` (2), `test_novedad.py` + `test_reprogramado.py -k cerrada` (4) | e2e `cierre-ruta`: regreso con km → CERRADA; cola tardía → `HOJA_CERRADA`; 0026 sin abortar (IN-03) |
| D-13 legalización por envío, con diferencia | 10, 16, 19 | `tests/hojas_ruta/test_legalizacion.py` + `tests/entregas/test_recaudo_en_poder.py` (19); consola `CierreRuta.test.tsx` | e2e `cierre-ruta`: legalizar con el total visible |
| D-14 la legalización no bloquea el cierre | 10, 16 | `test_regreso.py -k "legaliz or en_poder"` (2); consola `HojaRuta.test.tsx`, `CierreRuta.test.tsx` | legalizar sobre hoja CERRADA; «En poder del repartidor (todas sus hojas)» |
| D-15 lista «Novedades» con decisiones del coordinador | 11, 13, 17 | `tests/novedades/test_consulta.py` + `test_decisiones.py` (68); consola `Novedades.test.tsx`, `DialogosNovedades.test.tsx` | WR-08: la fila muestra solo `decisiones_permitidas` de la API; e2e `cierre-ruta` (intento extra con motivo); prueba de la novedad solo con `entregas.ver` (`tests/entregas/test_prueba_novedad.py`, `test_api_envios.py -k novedad`, 11) |
| D-16 reintentar automático al retornar si quedan intentos | 09, 16 | `test_cierre.py -k retorno` (16) | WR-05: la excepción DANO mira el intento del bulto en esta hoja (`a3df9ba1`) |
| D-17 tipos nuevos en `sync.tipos.MANEJADORES`; reenvío no duplica | 08, 14 | `test_novedad.py -k "reenvio or reutilizado or revocado"` (8), `test_novedad.py -k retornado` (2, `YA_EN_BODEGA`) | e2e escenario 2: reenviar no duplica |
| D-18 sin estados nuevos; casos borde en `transiciones.md` y ADR | 01, 02 | `tests/envios/test_estados_vs_doc.py` + `test_exhaustivo_puro.py` + `test_exhaustivo_db_usuario.py` (174); `dominio_check` OK | enmienda de D-18 en ADR-033 §1 y enmienda de la revisión (CR-02, fila `REPROGRAMADO · ASIGNADO` solo con custodia BODEGA) |
| D-19 fase crítica: ejecutor en opus; re-derivación igual | 20 | `config.json` vuelve `gsd-executor` a `sonnet` al cierre | `custodia-dev comparar`: 1978/1978 iguales antes del ciclo 1 y 2012/2012 después |
| D-20 IN-02 e IN-04 de 3.3 | 15 | driver `entrega/Entrega.test.tsx`, `entrega/Parada.test.tsx`, `hoja/Paradas.test.tsx` | la entrega no pide posición sin bultos en ruta; la parada deja de mostrar «Cobrar» tras cobrar |

**Supuestos de ADR-033 (A1..A10), con lo observado:**
- A1 (evidencia de las causas no fijadas por D-02): adoptado en la 0025; `test_migracion_0025.py` y la ruta descargada
  (`test_descarga.py`) llevan `exige_foto` / `exige_nota`.
- A2 (causas nuevas de origen DESTINATARIO, «No entregado»): adoptado; `catalogos.md` al día (`224f11ec`).
- A3 (ventana inclusiva): `test_intentos.py`.
- A4 (contrato vigente el día del primer intento): `test_intentos_db.py`.
- A5 (el intento extra sube el máximo en 1): enmendado por WR-02: solo sobre un agotado y uno por tramo entre fallidos
  (`test_decisiones.py`, `test_intentos.py`).
- A6 (`fecha_acordada` hasta + 7 días): enmendado por WR-03: además dentro de la ventana (`FECHA_FUERA_DE_VENTANA`).
- A7 (`X-Cola-Restante` y `pendientes_reportados`): `test_lote.py -k cola_restante`, `test_migracion_0027.py`;
  WR-07 corrige el conteo en el teléfono.
- A8 (`envios.decidir_novedad` con bodega + `novedades.decidir` {S, C}): `test_permisos.py`, `test_permisos_rutas.py`.
- A9 (en dev no hay bultos DEVUELTO_BODEGA con hoja): `comparar` con el código de la fase 1978/1978 iguales antes del
  ciclo 1; los dos conteos del MCP dieron 0 (ver «Comprobación A9»).
- A10 (cambio de exigencia entre descarga y subida → rechazo aceptable): adoptado; `test_novedad.py -k evidencia`.

**Diferido:** IN-01, IN-04, IN-05, IN-06 e IN-08 de `03.4-REVIEW.md` (informativos; IN-05 se corrige solo con la
siguiente descarga y queda para 3.5); `driver-sin-red.spec.ts` prueba 2 en paralelo (3.2, `deferred-items.md`); de
CONTEXT: conflictos y bandeja del coordinador (3.5), devolución con acta (4.1), novedad visible para la cuenta y reporte
diario (H4), descuento al repartidor (liquidación de H4); cámara, GPS y ruta completa en teléfonos reales (compuerta H3
en 3.5).

## Ciclo 2 y promoción

| Comprobación | Resultado |
|---|---|
| PR del ciclo 2: #106 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/106 — fusionado por lucglogisticsbot (`just cierre-fase`), merge `2b7c5a8`; deploy-dev https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/50310451172 (cambios success; el resto saltado: solo documentación desde el ciclo 1, ADR-017). Lleva la verificación de objetivos (`03.4-VERIFICATION.md`, human_needed) y las decisiones del desarrollador (`03.4-HUMAN-UAT.md`: puntos 1–3 aprobados; `ventana_vence` pasa a 3.5) |
| PR de promoción: #107 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/107 — «Fase 3.4: Novedades, política de intentos, cierre de ruta, FALTANTE», dev → main, abierto y fusionado por `scripts/promover-prod.sh` con los checks requeridos en verde; merge `8997ff6` |
| Run de «Despliegue a prod» del merge | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/50313334382 — **pending** en la cola del grupo de concurrencia `deploy-prod` |
| Runs de prod anteriores sin resolver | **sí**: https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48188188487 (merge de #59, `3702905`) sigue en `waiting` desde el 2026-12-08. Con `concurrency: { group: deploy-prod, cancel-in-progress: false }` ese run ocupa el grupo y cada promoción nueva queda `pending` y cancela a la anterior pendiente: así se cancelaron las de #63, #75, #78, #82, #86, #91, #95 y #103 (3.3). El último despliegue exitoso a prod es el de #53 (`3428fcf`, 2026-12-07). La fila «ninguno» de `03.3-entrega/verificacion.md` miró solo runs `completed` y no vio el `waiting` |

**Para jaras97:** en el run 48188188487, Review deployments → prod → **Reject** (desplegaría `3702905`, ya superado);
el grupo queda libre y el run 50313334382 pasa a `waiting`: ahí Review deployments → prod → **Approve and deploy**.
Ese despliegue lleva a prod todo lo acumulado en main desde #53, con sus migraciones en orden (de la 0011 a la
0027). Antes de aprobar: confirmar que prod no tiene hojas CERRADA sin `regreso_en` (se espera 0; si las hubiera, la
0026 no falla, deja el check NOT VALID con un WARNING). El agente nunca aprueba, rechaza, cancela ni relanza runs de prod.
