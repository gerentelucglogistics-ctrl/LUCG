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
- **WR-03 (D-02):** aceptado por el desarrollador el 2026-12-17: con la copia de la hoja ABIERTA en el teléfono, «Iniciar
  ruta» avisa y no bloquea; el servidor exige la salida (`HOJA_SIN_SALIDA`) y ninguna RUTA_INICIADA se registra sin hoja
  EN_CURSO (ADR-031, «Correcciones de la revisión confirmadas»).
- **WR-02:** confirmado: la entrega se juzga con el contrato vigente en la fecha de Bogotá de la entrega (hora del
  teléfono si es creíble), no con el del día en que sube (ADR-031 §5).
- **WR-06:** confirmado: la prueba de entrega solo sale por `GET /envios/{id}/entregas` con `entregas.ver`; `/envios/{id}`
  no la expone (ADR-031 §6).

## Verificación de la fase

`03.3-VERIFICATION.md` (gsd-verifier): **status `human_needed`**, 5/5 criterios de éxito del ROADMAP y 25/25
decisiones, sin brechas. `03.3-HUMAN-UAT.md`: los puntos 5, 6 y 7 (WR-03, WR-02 y WR-06) confirmados por el
desarrollador el 2026-12-17; los puntos 1–4 (cámara sin galería en Android 14+ e iPhone, GPS real en zona rural, firma
con el dedo en pantalla pequeña) quedan **pendientes** para la compuerta H3 con teléfonos reales en 3.5 (no bloquean la
fase, criterio 5 del ROADMAP).

## Cobertura de decisiones

Pruebas de API corridas desde `apps/api` sobre la base local; los números entre paréntesis son las pruebas
seleccionadas en la re-corrida del plan 20 (2026-12-17, todas exit 0; detalle en `03.3-VALIDATION.md`). Driver: 437
pruebas en 34 archivos; consola: 628 en 46. e2e: `driver-entrega-sin-red.spec.ts` (plan 18) en local y en dev (plan 19).

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 «Iniciar ruta» para toda la hoja | 08, 14, 17, 18 | `tests/sync/test_ruta_iniciada.py` (19); driver `cola/ruta.test.ts`, `hoja/MiHoja.test.tsx` | e2e-dev `driver-entrega-sin-red` escenario 2 (sin red inicia la ruta) en `dev-driver` y `dev-driver-webkit` |
| D-02 exige la salida registrada | 07, 08, 11, 14, 17, 18 | `tests/envios/test_rutas_entrega.py` (26, `sin_la_salida_de_bodega`), `test_ruta_iniciada.py` (`HOJA_SIN_SALIDA`); driver `MiHoja.test.tsx` | e2e-dev escenario 1 (hoja ABIERTA avisa y no bloquea; el servidor rechaza); WR-03 aceptado por el desarrollador (ADR-031) |
| D-03 GPS solo en el punto de la entrega | 09, 10, 13, 14, 16 | `tests/entregas/test_prueba_entrega.py` (12); driver `cola/gps.test.ts`, `entrega/Entrega.test.tsx`; consola `Envio.test.tsx` («Ver punto en el mapa») | coordenadas en `app.eventos.coordenadas`, nunca en la ruta descargada; retención de 3 años como COORDENADAS_ENTREGA **confirmada** por el desarrollador el 2026-12-17 (ADR-031, `d93fc90`) |
| D-04 sin posición se permite y se marca | 09, 10, 13, 16 | `test_prueba_entrega.py` (`SIN_COORDENADAS`, `PRECISION_BAJA` > 100 m); driver `gps.test.ts`, `Entrega.test.tsx` | la entrega nunca se bloquea por el GPS; punto 3 de `03.3-HUMAN-UAT.md` (zona rural real) pendiente para 3.5 |
| D-05 INTENTO_EXITOSO por bulto | 01, 07, 09, 18 | `test_rutas_entrega.py` (`por_bulto_deja_el_envio_entregado_parcial`, `intento_parcial_de_usuario_sin_bulto`), `tests/sync/test_entrega.py -k parcial` (2) | e2e-dev escenarios 2 y 3: 1 de 2 bultos → ENTREGADO_PARCIAL (A2), la segunda → ENTREGADO |
| D-06 todos marcados, se desmarca lo que no se entrega | 16 | driver `entrega/Entrega.test.tsx`, `entrega/validacion.test.ts` | e2e local y dev desmarcan un bulto en la entrega parcial |
| D-07 restantes siguen EN_RUTA, nada en el momento | 07, 09, 18 | `test_rutas_entrega.py`, `test_entrega.py -k parcial` | e2e-dev escenario 3 entrega el bulto restante sin evento intermedio |
| D-08 una evidencia por entrega, atómica | 06, 09, 14, 18 | `test_entrega.py -k atomica` (4), `tests/test_migracion_0024.py`; driver `cola/entrega.test.ts` | e2e-dev: ítem, eventos y evidencias suben una vez, 0 duplicados |
| D-09 las reglas del contrato bloquean en la app y el servidor revalida | 09, 11, 16 | `test_entrega.py -k "receptor or evidencia"` (11), `tests/hojas_ruta/test_descarga.py` (reglas en la ruta); driver `validacion.test.ts`, `Entrega.test.tsx` | receptores filtrados por `receptores_permitidos`; WR-02 confirmado (contrato de la fecha de la entrega) |
| D-10 documento del receptor digitado, nunca expuesto | 08, 09, 10, 11, 13, 16 | `tests/entregas/test_documento.py` + `test_descarga.py` (31), `tests/entregas/test_esquemas.py` (41); consola `Envio.test.tsx` (enmascarado) | solo en el payload del evento; enmascarado en `/entregas` con `entregas.ver`; WR-06 confirmado |
| D-11 de 1 a 3 fotos, solo cámara, marca de agua | 16 | driver `entrega/SeccionFotos.test.tsx`, `Entrega.test.tsx` | guía antes de la cámara (R45); puntos 1 y 2 de `03.3-HUMAN-UAT.md` (cámara sin galería) pendientes para 3.5 |
| D-12 sin firma delegada no se entrega a un tercero | 09, 11, 16 | `test_entrega.py -k receptor`; driver `validacion.test.ts` | receptor fuera del contrato → rechazo; la entrega a terceros como novedad es de 3.4 |
| D-13 solo efectivo | 09, 16 | `test_entrega.py -k recaudo` (7) | sin transferencias (diferido) |
| D-14 solo el valor completo | 09, 16 | `test_entrega.py -k recaudo` (recaudo distinto o ausente → rechazo); driver `Entrega.test.tsx` (recaudo fijo) | valor distinto del esperado diferido |
| D-15 con parcial se cobra todo en la primera | 09, 14 | `test_entrega.py -k recaudo` (`RECAUDO_YA_COBRADO`, segunda parcial sin recaudo); driver `cola/entrega.test.ts -t "recaudo viejo"`, `cola/sync.test.ts -t "recaudo cobrado local"` | parada `COBRADO` en la ruta guardada tras aceptar |
| D-16 COBRADO + dinero en poder del repartidor | 09, 11, 12, 13 | `tests/entregas/test_recaudo_en_poder.py` (8); consola `HojaRuta.test.tsx`, `HojasRuta.test.tsx` | derivado por hoja y repartidor; RECAUDO_LEGALIZADO en 3.4 |
| D-17 WR-06 de 3.2: hora efectiva antes de las entregas | 01, 02, 04 | `tests/envios/test_hora_efectiva.py` (8), `tests/test_hora_dispositivo_cruda.py` (3), `tests/test_migracion_0023.py` (7), `test_seguimiento.py -k "entrega_app or d21"` (9) | dev: `app.hora_efectiva` e índice `eventos_cuenta_tipo_hora_efectiva`; A8 confirmado con EXPLAIN |
| D-18 `seq` y `borrarDatosLocales` | 03, 14 | driver `cola/seq.test.ts`, `cola/ruta.test.ts`, `cola/eventos.test.ts`, `db.test.ts` (Dexie v4) | IN-03 e IN-04 de 3.2 resueltos |
| D-19 tipos nuevos en `sync.tipos.MANEJADORES` | 08, 09 | `test_ruta_iniciada.py`, `test_entrega.py -k "reenvio or reutilizado or revocado"` (6), `tests/sync/test_lote.py` | reenvío → `duplicado`; `ITEM_REUTILIZADO`; teléfono revocado |
| D-20 evidencias sin red | 06, 09, 10, 14, 15, 18 | `tests/entregas/test_evidencias.py` (12), `test_rls_completa.py` + `test_migracion_0024.py` (512); driver `cola/evidencias.test.ts`, `cola/entrega.test.ts`, `cola/sync.test.ts` | dev: RLS de `app.evidencias_entrega`, trigger e índice `evidencias_entrega_pendientes`; 8 evidencias de e2e en dev, subidas tras su evento |
| D-21 IMILE confirma, sin conflicto | 01, 05, 09, 19 | `tests/envios/test_derivacion.py` + `test_exhaustivo_puro.py -k imile` (95) | dev: 0 INTENTO_EXITOSO antes del ciclo 1 (ADR-032); `custodia-dev comparar` 1978/1978 iguales, 0 distintos |
| D-22 sincronización tardía contra la hoja actual del bulto | 07, 08, 09 | `test_rutas_entrega.py` (`ruta_y_entrega_en_la_hoja_en_curso_de_ayer`, `hoja_cerrada`) | sin «hoja de hoy» (A6); hoja CERRADA → rechazo, caso de conflictos de 3.5 |
| D-23 sin TI | 08 | `tests/entregas/test_esquemas.py` (TI rechazado; solo `CC, CE, PPT, PEP, PA, NIT`) | catálogo de 0008 sin cambios |
| D-24 recaudo en poder en detalle y lista de hojas | 12, 13 | `test_recaudo_en_poder.py` (8); consola `HojaRuta.test.tsx`, `HojasRuta.test.tsx` | permiso `recaudo.ver` {S, C}; IN-06 de la revisión (solo hojas de la fecha elegida) queda informativo |
| D-25 sin cargos por entregas propias en 3.3 | 01 | ADR-031 §10 (decisión documental; el código de cargos no cambió: `tests/envios/test_cargos.py`, 9, sigue en verde) | las entregas IMILE se siguen liquidando por su archivo |

**Supuestos de RESEARCH (A1..A10):**
- A1 (precisión baja > 100 m): adoptado como constante con nombre; `test_prueba_entrega.py` marca `PRECISION_BAJA`.
- A2 (`ubicacion_falta` `SIN_PERMISO` / `SIN_POSICION`; marcas `SIN_COORDENADAS` y `PRECISION_BAJA`): adoptado en ADR-031
  y en la consola (plan 13).
- A3 (seis tipos de documento, sin TI): confirmado por D-23.
- A4 (frescura de la foto por `lastModified` dentro de 2 min): adoptado como heurística en el driver; la e2e usa
  `setInputFiles`, la prueba real es de 3.5 (puntos 1 y 2 de `03.3-HUMAN-UAT.md`).
- A5 (multipart leído antes del endpoint `def`): adoptado; sin hilos bloqueados observados en local ni en dev (logs de
  Railway dev sin 5xx).
- A6 (sin «hoja de hoy»): confirmado por D-22.
- A7 (`entregas.ver` y `recaudo.ver` {S, C}; subida con `sync.eventos`): adoptado; `tests/test_permisos.py` (26).
- A8 (`set search_path = ''` no impide aplanar `app.hora_efectiva`): **verificado** en el plan 02 con EXPLAIN (Bitmap
  Index Scan sobre `eventos_cuenta_tipo_hora_efectiva`).
- A9 (permiso de ubicación en iPhone instalado): no observable en Playwright (escala de `position.timestamp` en WebKit,
  plan 18); queda para el iPhone real en 3.5.
- A10 (pregunta abierta 1 con el caso de borde recomendado): resuelto como D-21 (ADR-032, plan 05).

**Preguntas abiertas de RESEARCH:** las seis resueltas (D-21, D-24, D-22, «Entregada · por subir» del planner, D-23 y
D-25).

**Diferido:** IN-01 e IN-02 de `03.2-REVIEW.md` (CHECK de revocación de la 0022 y reenvío del registro; no tocan la
entrega); IN-01..IN-06 de `03.3-REVIEW.md` (informativos; IN-02 «la entrega pide la posición aunque la parada no tenga
bultos en ruta» e IN-04 «la tarjeta sigue con "Cobrar" después de cobrar» anotados para 3.4); de CONTEXT: pago por
transferencia, recaudo con un valor distinto del esperado, legalización del recaudo (RECAUDO_LEGALIZADO) en 3.4 con el
cierre de ruta, recorrido GPS periódico (descartado, DP-13), entrega a un tercero sin firma delegada como novedad en
3.4 y publicación de la prueba de entrega a la cuenta (HP-06, por definir en H4/H5); cámara, GPS y firma en teléfonos
reales (compuerta H3 en 3.5).

## Ciclo 2 y promoción

| Comprobación | Resultado |
|---|---|
| PR del ciclo 2: #102 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/102 — fusionado por lucglogisticsbot (`just cierre-fase`), merge `b5fa38c`; deploy-dev https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/50141516710 (cambios success; el resto saltado: solo documentación desde el ciclo 1, ADR-017) |
| PR de promoción: #103 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/103 — «Fase 3.3: Entrega (receptor, firma, fotos, coordenadas, recaudo básico y parcial)», dev → main, abierto y fusionado por `scripts/promover-prod.sh` con los checks requeridos en verde; merge `ccb514d` |
| Run de «Despliegue a prod» del merge | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/50145219700 — **pending**, esperando la aprobación de jaras97 en el entorno `prod` |
| Runs de prod anteriores sin resolver | ninguno: los runs anteriores de «Despliegue a prod» están todos en `completed` |

**Para jaras97:** aprobar el run 50145219700 (Review deployments → prod → Approve and deploy). Aplica las migraciones
0023 (`hora_efectiva`) y 0024 (`evidencias_entrega`) en prod. El agente nunca aprueba, cancela ni relanza runs de prod.
Después de aprobar prod: los repartidores actualizan la app (Dexie v4) y la primera entrega pide el permiso de ubicación
al iniciar la ruta.
