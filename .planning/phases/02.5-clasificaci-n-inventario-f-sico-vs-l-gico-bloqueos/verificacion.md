# Verificación — Fase 2.5 Clasificación, inventario físico vs. lógico y bloqueos

**Fecha:** 2026-12-11 (UTC) · **Rama:** `fase/02.5-clasificacion-inventario-bloqueos` · **Requisito:** R32

Nada contra prod ni `main` desde el agente: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main`, sin
`cli_custodia sembrar` en dev. El MCP de Supabase (solo lectura) y `scripts/railway-dev.sh` apuntan solo a dev. En este
archivo solo hay ids técnicos, conteos, códigos HTTP, estados y enlaces: ningún correo, token, clave ni nombre de persona.

## Suite local (antes del ciclo 1)

Base local reiniciada desde cero (`just db-reset`: migraciones hasta `20261215000000_0020_clasificacion_inventario.sql`
y seed), sin leer ningún `.env`. Planes 01–15 y las correcciones de la revisión (`02.5-REVIEW-FIX.md`) en la rama.

| Comando | Resultado |
|---|---|
| `just db-reset` | exit 0; aplica `20261215000000_0020_clasificacion_inventario.sql` sobre base limpia junto con el seed |
| `just sembrar-local` | exit 0; usuario de e2e local (superadministrador) listo |
| `just test` (API) | **4673 passed**, 0 failed (371 s); cobertura global 99,0 % (10537 sentencias, 103 sin cubrir; umbral 70 %) |
| cobertura `app/modules/envios` | 2035 / 8: 99 % (umbral 90 %) |
| cobertura `app/modules/conectores/imile` | 1456 / 4: 99 % (umbral 90 %) |
| cobertura `app/modules/liquidacion` | 1501 / 13: 99 % (umbral 90 %) |
| cobertura `app/modules/recepcion` | 1997 / 45: 98 % (umbral 90 %) |
| cobertura `app/modules/etiquetas` | 270 / 2: 99 % (umbral 90 %) |
| cobertura `app/modules/bodega` (umbral nuevo de la fase) | 482 / 0: 100 % (umbral 90 %) |
| cobertura `app/modules/inventario` (umbral nuevo de la fase) | 580 / 1: 99 % (umbral 90 %) |
| cobertura `app/core/auth.py` + `app/core/permisos.py` | 80 / 1: 99 % (umbral 90 %) |
| `pnpm test` (dentro de `just test`) | web **451 passed** (39 archivos), ui **84**, driver **64**; exit 0 |
| `just lint` (`ruff check`, `ruff format --check`, `mypy app`, `pnpm lint`, `pnpm typecheck`) | exit 0; mypy sin errores (145 archivos); 325 archivos formateados |
| `pnpm --filter web build` y `pnpm --filter driver build` | exit 0 (tras `10c5549`, ver nota) |
| `python3 -I scripts/tests/dominio_check.py` | OK (21 estados, 51 transiciones, 32 eventos) |
| `bash scripts/tests/dominio_check.test.sh` | OK (3 casos) |
| `python3 -I scripts/glosario.py --check` | OK |
| `playwright test e2e/recepcion.spec.ts e2e/captura-envio.spec.ts e2e/bodega.spec.ts --project=local` | **9 passed** (setup, recepción, 3 de captura-envio y los 4 de `bodega.spec.ts`: clasificar con la zona propuesta, retener desde el detalle, liberar desde Retenidos con la zona y DESBLOQUEADO con `zona_id`, conteo con el no encontrado retenido como no ubicado y PDF) |

Notas de la suite local:
- `pnpm --filter web build` (`tsc -b`, que revisa las pruebas y `pnpm typecheck` no) falló antes del ciclo por un cast
  en `apps/web/src/consola/pantallas/Conteo.test.tsx` (prueba de ME-02). Corregido en `10c5549`
  (`fix(fase-2.5)`), con la prueba en verde (16 de `Conteo.test.tsx`) y el build en verde antes del ciclo 1.
- La pila local (API, worker, web) corrió en :8014 y :5184 porque el :8000 lo ocupa un proceso ajeno al proyecto; las
  credenciales de la pila local salen de `supabase status`, con un usuario de e2e desechable solo local.

## Ciclo 1 en dev

`just cierre-fase` desde el checkout principal (primer intento, exit 0). Después se recreó la rama
`fase/02.5-clasificacion-inventario-bloqueos` desde `origin/dev` (`8cd7ad3`); la fusión borró la rama remota.

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/84 |
| Fusionado por | lucglogisticsbot (`scripts/fusionar-dev.sh` vía `just cierre-fase`), 2026-12-11T20:04:37Z |
| SHA de fusión | `8cd7ad3692c02e0b840e82a067d6d7813f3292c9` (release de Sentry) |
| Run de CI | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48860867353 (success sobre `10c5549`, con los umbrales de bodega e inventario) |
| Run de deploy-dev (migración 0020, API, worker, web) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48864955865 (cambios, migraciones / migrar, apps, desplegar-api, sembrar-e2e, sentry, e2e / verificar en success) |
| Run de e2e-dev | mismo run: **150 passed, 3 skipped** (las tres omisiones conocidas: `login.spec.ts:6`, `rls-externos.spec.ts:77`, `consola-imile.spec.ts:166`) |
| `bodega.spec.ts` en dev | `:55` clasificar con la zona propuesta (7.5 s), `:74` retener desde el detalle y verlo en Retenidos (3.7 s), `:94` liberar desde Retenidos con la zona propuesta y DESBLOQUEADO con `zona_id` (3.6 s), `:121` conteo por cuenta, no encontrado retenido como no ubicado y PDF (8.7 s): passed, ninguna saltada |
| `captura-envio.spec.ts` en dev | `:61` (3.5 s), `:73` (3.1 s), `:85` (9.2 s): passed |
| `recepcion.spec.ts` en dev | `:74` relación, recepción, dañado, sobrante, faltante, acta, correo y aceptación (20.2 s): passed |

## Esquema en dev [BLOCKING]

MCP de Supabase, solo dev, solo lectura (consultas `select`).

| Comprobación | Resultado |
|---|---|
| `list_migrations` incluye `20261215000000` | sí (`0020_clasificacion_inventario`, aplicada por migrate.yml; última de 20) |
| `select count(*) from app.motivos_bloqueo where codigo = 'NO_UBICADO'` | 1 |
| RLS (`pg_class.relrowsecurity`) de `app.conteos_inventario` y `app.conteo_lecturas` | `true` y `true` |
| Índices (`pg_indexes`, esquema `app`) | `conteos_uno_abierto` (conteos_inventario), `conteo_lecturas_bulto` (conteo_lecturas), `bultos_en_bodega` (bultos): los 3 existen |
| `pg_get_triggerdef` de `t_envios_proyeccion` contiene `zona_id` | sí |

### DISPONIBLE_ASIGNACION sin zona (legado): 0 bultos, 0 envíos

`select count(*) from app.bultos b join app.envios e on e.id = b.envio_id where b.estado = 'DISPONIBLE_ASIGNACION'
and e.zona_id is null` = **0** (y 0 envíos distintos). Medido justo después de la migración, mientras corría e2e-dev
(0 bultos en DISPONIBLE_ASIGNACION en total), y otra vez después de e2e-dev y la compuerta (5 en DISPONIBLE_ASIGNACION,
los 5 con zona). La 3.1 no tiene bultos de dev que corregir con la CORRECCION de zona (D-06).

## Re-derivación (D-01)

`just custodia-dev comparar` (toda la base de dev, solo lectura; variables del servicio `api` de Railway dev; compara
estado, custodia y zona del envío con la proyección guardada): **revisados: 1889, iguales: 1889, distintos: 0**; exit 0.

## Sentry de dev

| Comprobación | Resultado |
|---|---|
| Sin errores nuevos de bodega, inventario ni envíos tras el despliegue | release registrado por el job `sentry` (success). Como en 2.2–2.4, la organización de Sentry no es consultable desde la sesión; sustituto: logs de Railway dev (`scripts/railway-dev.sh logs`) tras el despliegue, e2e-dev y la compuerta: `api` 1027 líneas (132 peticiones a `/bodega/` e `/inventario/`; códigos 200, 201, 202, 401, 403, 404 y 422) y `worker` 224 líneas: **0 trazas, 0 excepciones, 0 respuestas 5xx** |

## Compuerta D-19

`bash scripts/compuerta-2-5.sh todo <carpeta privada en el scratchpad de la sesión>` contra la consola de dev, el
2026-12-11 (20:17–20:18 UTC), corrida `FG4R950`, **exit 0** (preparar → clasificar → retener → contar → verificar,
2 passed por paso: setup y el paso). Nada de la carpeta privada se copió al repo (PDF de la etiqueta y del conteo,
estado de la corrida, guía del envío IMILE); aquí solo hay códigos sintéticos, conteos, números e ids.

Primera corrida (misma tarde): se detuvo en preparar porque la herramienta recibía E2 y E4 por su guía LUCG y la API
responde LEER_CODIGO_BULTO para un envío con código propio (D-05, ME-01; en el conteo, HI-01). Es la regla del producto,
no un defecto: se corrigió la herramienta en `87ff622` (recepción por el rótulo, con la relación de la sesión primero;
E4 contado por su etiqueta LUCG) y se repitió desde preparar con una corrida nueva. La corrida fallida solo dejó dos
relaciones sintéticas abiertas en la cuenta del simulacro.

Cuenta del simulacro: `34633303-ed8c-4744-bb54-f63f5aebba03`; relación A `8cbb3add-e39d-49aa-8ec4-3e49d510ddf9`,
relación B `3c4a8e26-bf49-41ba-a3e1-818c154b7672`.

### Acta (recepción con diferencias)

| Dato | Valor |
|---|---|
| Acta de la relación A | N.º 1 (`81fc2008-d807-4f4c-8a23-1dc275815660`), huella verificada |
| FALTANTE | 1 (E3, `SIM25-FG4R950-E3-1`), exactamente el esperado |
| Recibidos | 4 bultos: E1 por sus 2 códigos, E2 por el rótulo `ROTULO-FG4R950` en A, E4 por el mismo rótulo en B |

### Clasificación

| Paso | Resultado |
|---|---|
| Bulto 1 de E1 por su código propio | clasificado con la zona propuesta → DISPONIBLE_ASIGNACION |
| Rótulo compartido `ROTULO-FG4R950` | **AMBIGUO** con exactamente 2 candidatos (E2 y E4); la pantalla pide imprimir la etiqueta LUCG |
| Etiqueta LUCG a pedido de E2 | PDF leído por zxing (`leer_etiquetas.py`): `LUCG000001895-01`; escaneada → **IDENTIFICADO** como el bulto de E2 y clasificado |
| Envío IMILE de dev en RECIBIDO_BODEGA (1 bulto, sin zona) | clasificado por su guía, **sin oferta de etiqueta LUCG** (nunca se reetiqueta IMILE) |
| Total | 3 bultos clasificados; E4 sigue RECIBIDO_BODEGA |

### Retener y desbloquear (D-17)

| Paso | Resultado |
|---|---|
| E4 (`5b452332-b512-44b0-870a-85063b1e7f64`), RECIBIDO_BODEGA y sin zona | retenido desde su detalle con `RETENIDO_POR_CUENTA` (BLOQUEADO); visible en Retenidos |
| Desbloqueo desde Retenidos | selector de zona visible con la zona propuesta preseleccionada; liberado confirmándola |
| Después del desbloqueo | E4 con zona `889c81ef-5e23-4a3c-894e-e1f860d73e2c`, su bulto en DISPONIBLE_ASIGNACION y el evento DESBLOQUEADO con `payload.zona_id` igual a esa zona |

### Conteo (inventario físico vs. lógico)

| Dato | Valor |
|---|---|
| Conteo | N.º 2 (`598f5847-66e8-4832-9203-482f1e13fe01`), filtrado por la cuenta del simulacro, CERRADO por el coordinador; 0 ABIERTO previos anulados |
| Lecturas | 4, todas LEIDO: bulto 2 de E1, etiqueta LUCG de E2, etiqueta LUCG de E4 y el faltante E3 |
| Totales por grupo | PRESENTE 3 · **NO_ENCONTRADO 25** · **FUERA_DE_INVENTARIO 1** · MOVIDO 0 · NO_IDENTIFICADO 0 · FUERA_DEL_FILTRO 0 |
| NO_ENCONTRADO de la corrida | bulto 1 de E1 (`bf65224c-34e3-43f9-864c-6a4fb11d77b9`), retenido como **NO_UBICADO** y visible en Retenidos; los otros 24 son bultos que siguen en bodega de simulacros anteriores (2.3, 2.4 y la corrida fallida) en esa cuenta y no se tocaron |
| FUERA_DE_INVENTARIO | 1: el faltante E3 (`fce3bda7-1b27-41a1-b463-b3f7882a4384`), en GUIA_CREADA |
| Huella del reporte congelado | `f849f7c9…3fb05297`, recalculada en el spec sobre el contenido: coincide |
| PDF del conteo | descargado por URL firmada, empieza con `%PDF`, 27 625 bytes (fuera del repo) |

Recepción real con diferencias en prod (compuerta del hito H2): `docs/runbooks/primera-recepcion.md` §10, paso humano
que no bloquea la fase (D-19).

## Revisión de código

`02.5-REVIEW.md`: **18 hallazgos** (0 críticos, 1 alto, 3 medios, 7 bajos, 7 informativos). Corregidos antes del ciclo 1
(`02.5-REVIEW-FIX.md`, sin migración nueva, cada uno con una prueba que falla antes del arreglo), así que la evidencia
de dev de arriba ya es del código revisado:

| Hallazgo | Commit | Arreglo |
|---|---|---|
| HI-01 | `834e4da` | En un conteo, la guía o la referencia de un envío de varios bultos da `LEER_CODIGO_BULTO` sin renglón (`identificar_bulto(elegir_por_guia=False)`); sin código propio se cuenta con la etiqueta LUCG; en «Clasificar» sigue P1 de ADR-028 con el aviso `elegido_por_guia` (`test_guia_sin_codigo_propio_no_elige_bulto_pide_la_etiqueta`) |
| ME-01 | `65b8c90` | «Desbloquear» del envío no libera los bultos NO_UBICADO (`omitidos_no_ubicado`; solo ellos → 409 `NADA_QUE_RETENER`) (`test_desbloquear_envio_no_libera_el_bulto_no_ubicado`) |
| ME-02 | `2c81156` | «Retener como no ubicado» desde un reporte viejo responde 409 si el bulto ya se liberó, se movió o se leyó después; el detalle trae `no_encontrados_actuales` |
| ME-03 | `8526602` | Bodega filtra Retenidos y abre conteos por cuenta sin `cuentas.ver` (`GET /bodega/cuentas`, `GET /inventario/cuentas`) |
| LO-05 | `1dfbbff` | La corrección de zona exige y conserva `hora_dispositivo` (regla 7), fuera de la idempotencia |
| LO-07 | `384a268` | Un bulto DEVUELTO_BODEGA con custodia BODEGA entra al lógico del conteo |

HI-01 y ME-01 cambian lógica y quedan marcados «requiere verificación humana» en `02.5-REVIEW-FIX.md`: se cubren con el
punto 1 de `02.5-HUMAN-UAT.md` (primera operación real). Diferidos: LO-01..LO-04, LO-06 e IN-01..IN-07 (lista en
`02.5-REVIEW-FIX.md` § Diferidos; IN-03 requiere migración).

## Verificación de la fase

`02.5-VERIFICATION.md` (gsd-verifier): **status `human_needed`**, 5/5 criterios de éxito del ROADMAP y 86 verdades de
los planes 01–16 revisadas, sin brechas. Los puntos humanos quedan en `02.5-HUMAN-UAT.md`:

1. Primera recepción real con diferencias en prod, seguida de clasificar, retener/liberar y un conteo (runbook
   `docs/runbooks/primera-recepcion.md` §10; compuerta del hito H2; no bloquea la fase, D-19).
2. Lectura en «Clasificar» y «Conteo» con lector HID real y con la cámara del teléfono (rótulo IMILE, código propio,
   etiqueta LUCG impresa).

## Cobertura de decisiones

Pruebas de API corridas desde `apps/api` sobre la base local; los números entre paréntesis son las pruebas
seleccionadas en la re-corrida del plan 17 (2026-12-11, todas exit 0; detalle en `02.5-VALIDATION.md`).

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 | 04, 05, 06, 07, 12 | `tests/bodega/test_clasificacion.py` (28: `test_propuesta_unica_zona_del_municipio`, `test_propuesta_sin_zona_con_dos_zonas_activas`, `test_propuesta_es_la_zona_del_envio`, `test_clasificar_con_zona_propuesta`); `tests/test_proyeccion_protegida.py` + `tests/test_migracion_0020.py` (48); `tests/envios/test_derivacion.py` + `test_correccion.py` (403); `test_cli_custodia.py` + `test_exhaustivo_db_usuario.py` (58) | dev: E1 clasificado con la zona propuesta; `custodia-dev comparar` 1889/1889 iguales con la zona; trigger `t_envios_proyeccion` con `zona_id` |
| D-02 | 03, 07 | `test_clasificacion.py -k imile` (3: `test_leer_imile_codigo_unico_identifica_sin_etiqueta`, `test_leer_imile_ambiguo_no_admite_etiqueta`, `test_clasificar_imile_y_luego_entrega`) | compuerta: envío IMILE de dev clasificado por su guía, sin oferta de etiqueta LUCG |
| D-03 | 03, 07 | `tests/envios/test_resolver.py` + `test_clasificacion.py` (79: `test_leer_guia_con_codigo_propio_pide_rotulo`, `test_leer_guia_sin_codigo_propio_avisa_que_el_bulto_se_eligio_por_guia`, `test_clasificar_todos_los_bultos_deja_el_envio_disponible`) | se clasifica el bulto leído; `LEER_CODIGO_BULTO` con la referencia de un envío con códigos propios |
| D-04 | 03, 07, 12 | `test_clasificacion.py -k ambiguo` (2: `test_leer_ambiguo_rotulo_repetido_admite_etiqueta`, `test_leer_imile_ambiguo_no_admite_etiqueta`); `Clasificar.test.tsx` | compuerta: rótulo `ROTULO-FG4R950` AMBIGUO con 2 candidatos; etiqueta `LUCG000001895-01` leída por zxing → IDENTIFICADO |
| D-05 | 06, 07, 12 | `test_clasificacion.py -k diferencia` (4: `test_clasificar_diferencia_sin_confirmar_409`, `test_clasificar_diferencia_confirmada_queda_en_payload`, `test_leer_envio_con_diferencia_por_recibir_solo_avisa`); `test_api_clasificacion.py` | `DIFERENCIA_SIN_CONFIRMAR` en `_validar_bodega`; `confirma_diferencia` en el payload |
| D-06 | 01, 05, 06, 08, 12 | `tests/bodega/test_correccion_zona.py` (15: `test_corregir_zona_cambia_solo_la_zona`, `test_corregir_zona_bodega_403`, `test_zona_no_corregible_409`); `test_correccion.py` | CORRECCION de zona solo con `envios.corregir` (coordinador); la matriz no cambia (`dominio_check.py`: 21 estados, 51 transiciones, 32 eventos) |
| D-07 | 04, 09, 10, 13 | `tests/inventario/test_conteos.py`, `test_lecturas.py`, `test_reporte.py` (21: `test_presente_no_encontrado_y_fuera_de_inventario`, `test_codigo_inexistente_no_identificado_sin_crear_nada`, `test_filtro_cuenta_fuera_del_filtro`) | compuerta: conteo N.º 2 por cuenta con PRESENTE 3, NO_ENCONTRADO 25, FUERA_DE_INVENTARIO 1 |
| D-08 | 09, 10 | `tests/inventario -k sin_eventos` (2: `test_abrir_leer_y_anular_sin_eventos`, `test_cerrar_congela_contenido_con_huella_audita_y_sin_eventos`) | `inventario/*` sin `registrar_evento` ni escritura en eventos, envíos o bultos (gsd-verifier) |
| D-09 | 05, 10 | `test_reporte.py -k saliente` (3) y los `test_movido_*` (12, incluidos `test_movido_puro_ventana`, `test_movido_sale_y_vuelve`) | lógico al cierre; MOVIDO 0 en la compuerta |
| D-10 | 04, 08, 10, 13 | `tests/bodega/test_bloqueos.py -k no_ubicado` (13: `test_no_ubicado_bulto_de_conteo_cerrado`, `test_no_ubicado_desde_un_reporte_viejo_tras_liberarlo_409` de ME-02); `test_cierre.py::test_no_ubicado_desde_conteo_cerrado_retiene_el_no_encontrado`; `test_seed_catalogos.py` (22) | dev: motivo NO_UBICADO en el catálogo (1); bulto 1 de E1 retenido como NO_UBICADO y visible en Retenidos |
| D-11 | 10, 13 | `test_reporte.py -k fuera` (4: `test_fuera_de_otra_bodega`, `test_movido_leido_y_asignado_no_es_fuera`) | compuerta: FUERA_DE_INVENTARIO 1 (E3 en GUIA_CREADA) con estado y custodia, sin bloquearlo |
| D-12 | 01, 09, 10 | `tests/test_permisos.py` + `test_permisos_rutas.py` (169); `test_api_inventario.py` (`test_cerrar_bodega_403_coordinador_200`, `test_anular_bodega_403_coordinador_200`, `test_cuenta_y_repartidor_403_en_todas`) | `inventario.contar` {S, C, B} e `inventario.cerrar` {S, C} con paridad código-documento (`docs/dominio/permisos.md`) |
| D-13 | 04, 10, 13 | `tests/inventario -k "huella or pdf"` (9: `test_huella_alterada_da_integridad_conteo`, `test_pdf_determinista_con_grupos_y_huella`, `test_url_pdf_conteo_sube_una_vez_y_firma_300_s`) | compuerta: huella `f849f7c9…3fb05297` recalculada igual; PDF por URL firmada, `%PDF`, 27 625 bytes |
| D-14 | 08, 11, 12 | `tests/bodega -k idempot` (9: `test_clasificar_idempotente_otra_zona_misma_clave_422`, `test_retener_idempotente_otro_motivo_misma_clave_422`, `test_desbloquear_idempotente`); `test_api_bloqueos.py::test_retener_sin_idempotency_key_400` | un solo servicio para escaneo, detalle y reporte; endpoints con `Idempotency-Key` y `requiere_permiso` |
| D-15 | 08 | `test_bloqueos.py -k envio` (9: `test_retener_envio_bultos_admitidos`, `test_retener_envio_nada_que_retener_409`, `test_retencion_exactamente_envio_o_bulto`) | un BLOQUEADO por bulto que la matriz admite; NO_UBICADO solo por bulto |
| D-16 | 06, 08, 11 | `test_bloqueos.py -k "otro or foto"` (9: `test_retener_otro_sin_observacion_422`, `test_foto_en_ruta_de_bloqueos`, `test_foto_de_recepcion_no_sirve`); `test_api_bloqueos.py -k foto_ida_y_vuelta` (1); `test_desbloquear_sin_observacion_422` | foto en `bloqueos/` del Storage privado con `payload.foto_sha256`; la foto no se ve en pantalla (LO-02, diferido) |
| D-17 | 06, 08, 11 | `test_bloqueos.py -k zona` (3: `test_desbloquear_envio_sin_zona_exige_zona`, `test_desbloquear_un_bulto_deja_otro_retenido_con_zona`) | compuerta: E4 liberado con la zona propuesta preseleccionada; DESBLOQUEADO con `payload.zona_id`; dev: 0 DISPONIBLE_ASIGNACION sin zona |
| D-18 | 08, 12 | `tests/bodega/test_retenidos.py` (10: `test_retenidos_con_motivo_quien_y_dias`, `test_dias_retenido_en_dias_de_bogota`, `test_retenidos_filtro_por_cuenta_y_motivo`); `Retenidos.test.tsx` | e2e `bodega.spec.ts:74` y `:94` en local y dev (passed) |
| D-19 | 14, 15, 16 | `scripts/compuerta-2-5.sh` (proyecto `compuerta-dev-2-5`); `e2e/bodega.spec.ts` (4) | compuerta en dev exit 0 (corrida `FG4R950`); runbook `primera-recepcion.md` §10 para la recepción real con diferencias en prod (paso humano, sin bloquear) |

**Preguntas abiertas de RESEARCH (todas resueltas en ADR-028, «Preguntas abiertas resueltas»):**
1. Varios bultos sin código propio en la clasificación: se clasifica el primero que admite CLASIFICADO; para distinguir
   cajas, etiqueta LUCG (P1). Tras HI-01, P1 no aplica al conteo: allí la guía de un envío de varios bultos pide el
   rótulo o la etiqueta (planes 07 y 09; `834e4da`).
2. Lo leído fuera del filtro de un conteo: grupo informativo FUERA_DEL_FILTRO, sin diferencia (P2, ADR-028 §5; plan 10).
3. Confirmación de D-05: solo con el bulto en CON_DIFERENCIA_RECEPCION; el envío con diferencia por A3 solo avisa (P3;
   planes 06 y 07).
4. Corrección de zona: solo en envíos no terminales con un bulto DISPONIBLE_ASIGNACION, BLOQUEADO_BODEGA o ASIGNADO,
   control del endpoint (P4; plan 08).
5. Pantallas: tres entradas («Clasificar», «Retenidos», «Inventario») en la sección «Bodega» del menú (P5; plan 14).

**Supuestos de RESEARCH:**
- A1 (dev tiene muchos IMILE en RECIBIDO_BODEGA y un conteo total sería inmanejable): confirmado en la práctica; la
  compuerta contó por la cuenta del simulacro (NO_ENCONTRADO 25, todos de simulacros anteriores en esa cuenta).
- A2 (hay al menos un envío IMILE en RECIBIDO_BODEGA en dev para clasificar): confirmado; la compuerta clasificó uno
  por su guía sin importar una llegada sintética.
- A3 (una zona por envío): adoptado en ADR-028 (`envios.zona_id`); si LUCG la quisiera por bulto, fase nueva.
- A4 («días retenido» en días calendario de Bogotá): adoptado (`test_dias_retenido_en_dias_de_bogota`).
- A5 (bodega ve Retenidos con `envios.bloquear`; solo el coordinador libera): adoptado (`test_retenidos_con_bodega_200_y_cuenta_403`, `test_desbloquear_bodega_403_coordinador_200`).
- A6 (los conteos se pueden anular): adoptado (estado ANULADO con motivo, solo coordinador; `test_anular_con_motivo_audita`).

**Diferido:** subzonas reales de reparto (las carga LUCG en el catálogo; sin código nuevo); ubicación física dentro de
la bodega (fase nueva si la operación la pide); la cuenta ve sus retenidos y su inventario (portal, 5.2); conteo desde la
PWA o un lector móvil (H3 si hace falta); recepción real con diferencias en prod (runbook §10, paso humano que cierra
H2); LO-01..LO-04, LO-06 e IN-01..IN-07 de `02.5-REVIEW.md`.

## Ciclo 2 en dev (documentación de cierre y herramienta de la compuerta)

`just cierre-fase` desde la rama de la fase (exit 0), con la documentación de cierre y `87ff622` (herramienta de la
compuerta). Después se recreó la rama `fase/02.5-clasificacion-inventario-bloqueos` desde `origin/dev` (`a67946e`).

| Evidencia | Valor |
|---|---|
| PR del ciclo 2: #85 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/85, fusionado por lucglogisticsbot (`scripts/fusionar-dev.sh`) |
| SHA de fusión | `a67946e43885a970b2bcbd4a741d6dcb716a5daa` (release de Sentry) |
| Run de CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48869670953 (api y web en success) |
| Run de deploy-dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48874433594 (cambios, migraciones / migrar, desplegar-api, apps, sentry, sembrar-e2e, e2e / verificar en success) |
| e2e-dev | **150 passed, 3 skipped** (las mismas omisiones conocidas) |

## Promoción a prod

Antes de promover no había PR dev → main abierto. La primera corrida de `just promover-prod "Fase 2.5: Clasificación,
inventario y bloqueos"` abrió el PR #86 y no lo fusionó: el check `web` del CI del push a dev
(https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48874433839) falló en el build de `apps/site` al no
poder descargar las fuentes de Google (`next/font/google`, fallo de red; el mismo SHA pasó `web` en el CI del PR
48876228697). Se relanzó solo el job fallido de ese run de CI de dev (no es un run de prod; pasó en success) y la segunda
corrida del script fusionó el PR.

| Evidencia | Valor |
|---|---|
| PR de promoción: #86 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/86 «Fase 2.5: Clasificación, inventario y bloqueos», dev → main, abierto y fusionado por `scripts/promover-prod.sh` (bot) con checks en verde |
| Merge commit | `d7ead979dd68a7fdf6745adc986803a5dbb4d4a7` |
| Run de «Despliegue a prod» de ese commit | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48879720393: `pending` (espera la aprobación de jaras97) |

Runs de prod anteriores, leídos en solo lectura (2026-12-11 21:30 UTC):

| Run | SHA | Estado |
|---|---|---|
| 48188188487 | `3702905` (antiguo) | `waiting` |
| 48763543710 | `54c7fce` (2.4) | `completed / cancelled` (GitHub lo canceló al encolar el de la 2.5: un solo pendiente por grupo `deploy-prod`) |

**Para jaras97:** rechazar el run 48188188487 (SHA antiguo) y aprobar el 48879720393 de la 2.5: despliega la punta de
`main`, que incluye todo lo anterior (2.3.1, 2.4 y 2.5), y aplica todas las migraciones pendientes, hasta la 0020. El
agente nunca aprueba, cancela ni relanza runs de prod. Después de aprobar prod: la 0020 la aplica deploy-prod; la
verificación de solo lectura del agente es leer el log del run aprobado con `gh run view --log`.
