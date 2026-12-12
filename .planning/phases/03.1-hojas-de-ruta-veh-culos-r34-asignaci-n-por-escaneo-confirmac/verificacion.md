# Verificación — Fase 3.1 Hojas de ruta, vehículos, asignación por escaneo y confirmación

**Fecha:** 2026-12-12 (UTC) · **Rama:** `fase/03.1-hojas-de-ruta-vehiculos` · **Requisitos:** R34, R40

Nada contra prod ni `main` desde el agente: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main`, sin
`cli_custodia sembrar` / `custodia-dev sembrar` en dev. El MCP de Supabase (solo `select`) y `scripts/railway-dev.sh`
apuntan solo a dev. En este archivo solo hay ids técnicos, conteos, códigos sintéticos, estados y enlaces: ningún correo,
token, clave, placa real ni nombre de persona.

## Suite local (antes del ciclo 1)

Base local reiniciada desde cero, sin leer ningún `.env` (no existe ninguno en el checkout): variables de la pila local
desde `supabase status` y usuarios de e2e desechables solo locales (correos sintéticos `@lucg-e2e.test`, claves al azar en
un archivo del scratchpad de la sesión). Planes 01–18 y las correcciones de la revisión de la fase (`03.1-REVIEW*.md`:
front CR-01, WR-01..10; API CR-01, WR-01..06) en la rama, HEAD `2feb844`.

| Comando | Resultado |
|---|---|
| `just db-reset` | exit 0; aplica `20261216000000_0021_hojas_ruta_vehiculos.sql` sobre base limpia junto con el seed |
| `just sembrar-local`, `just sembrar-local-repartidor`, `just sembrar-local-repartidor-2` | exit 0; superadministrador y dos repartidores de e2e locales |
| `just test` (API) | **5083 passed**, 0 failed (360 s); cobertura global 99,10 % (11835 sentencias, 107 sin cubrir; umbral 70 %) |
| cobertura `app/modules/envios` | 2190 / 8: 99 % (umbral 90 %) |
| cobertura `app/modules/conectores/imile` | 1456 / 4: 99 % (umbral 90 %) |
| cobertura `app/modules/liquidacion` | 1531 / 13: 99 % (umbral 90 %) |
| cobertura `app/modules/recepcion` | 1997 / 45: 98 % (umbral 90 %) |
| cobertura `app/modules/etiquetas` | 270 / 2: 99 % (umbral 90 %) |
| cobertura `app/modules/bodega` | 482 / 0: 100 % (umbral 90 %) |
| cobertura `app/modules/inventario` | 580 / 1: 99 % (umbral 90 %) |
| cobertura `app/modules/vehiculos` (umbral nuevo de la fase) | 397 / 1: **99 %** (umbral 90 %) |
| cobertura `app/modules/hojas_ruta` (umbral nuevo de la fase) | 710 / 3: **99 %** (umbral 90 %) |
| cobertura `app/core/auth.py` + `app/core/permisos.py` | 80 / 1: 99 % (umbral 90 %) |
| `pnpm test` (dentro de `just test`) | web **591 passed** (44 archivos), ui **84** (8), driver **104** (16); exit 0 |
| `just lint` (`ruff check`, `ruff format --check`, `mypy app`, `pnpm lint`, `pnpm typecheck`) | exit 0; mypy sin errores (161 archivos); 361 archivos formateados |
| `pnpm --filter web build` y `pnpm --filter driver build` | exit 0 (el driver genera `dist/sw.js`) |
| `python3 -I scripts/tests/dominio_check.py` | OK (21 estados, 51 transiciones, 32 eventos) |
| `bash scripts/tests/dominio_check.test.sh` | OK (4 casos) |
| `python3 -I scripts/glosario.py --check` | OK |
| `playwright test e2e/bodega.spec.ts e2e/rutas.spec.ts --project=local` | **9 passed** (setup, 4 de `bodega.spec.ts` y 4 de `rutas.spec.ts`) |
| `playwright test e2e/driver-offline.spec.ts e2e/driver-hoja.spec.ts --project=local-driver` | **2 passed** (`driver-offline` y `driver-hoja`: A recibe y B recibe de A por transferencia) |

Notas: la pila local (API, worker, consola en :5173 con `vite`, driver con `vite build` + `vite preview` en :5174) corrió con
la API en :8010 porque el :8000 lo ocupa un proceso ajeno al proyecto. `test_pendientes_sin_repartidores` y
`test_acta_pdf_muestra_la_guia_del_sobrante_capturado` pasaron en la primera corrida (la base salió limpia de `db-reset`).
No hubo que corregir nada antes del ciclo.

## Ciclo 1 en dev

`just cierre-fase` desde el checkout principal (primer intento, exit 0). Después se recreó la rama
`fase/03.1-hojas-de-ruta-vehiculos` desde `origin/dev` (`06b575a`); la fusión borró la rama remota.

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/88 |
| Fusionado por | lucglogisticsbot (`scripts/fusionar-dev.sh` vía `just cierre-fase`), 2026-12-12 |
| SHA de fusión | `06b575a49c7f03df367978d667aa6eee7f0e6fd3` (release de Sentry) |
| Run de CI | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48956484357 (success: guardia, cambios, api con los umbrales de `vehiculos` y `hojas_ruta`, web, visual-sitio, e2e-preview) |
| Vistas previas de Vercel del PR | `lucg`, `lucg-web` y `lucg-driver`: Deployment has completed |
| Run de deploy-dev (migración 0021, API, worker, web, driver) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48958612244 (cambios, migraciones / migrar, apps, desplegar-api, sentry, sembrar-e2e, e2e / verificar: todos success) |
| `sembrar-e2e` | pasos «sembrar-usuario-repartidor.sh dev», «Segundo repartidor e2e» (`sembrar-usuario-repartidor.sh dev 2`) y «Repartidores del simulacro 3.1» en success, ninguno saltado; los avisos de secretos faltantes, saltados |
| Run de e2e-dev | mismo run (job `e2e / verificar`): **155 passed, 3 skipped** (las tres omisiones conocidas: `login.spec.ts:6`, `rls-externos.spec.ts:77`, `consola-imile.spec.ts:166`) |
| `bodega.spec.ts` en dev | `:55` (5.3 s), `:74` (3.3 s), `:94` (2.5 s), `:121` (6.0 s): passed, ninguna saltada |
| `rutas.spec.ts` en dev | `:53` vehículos apto y con SOAT vencido (5.6 s), `:68` hoja en hoy + 7 con rechazo legal y hoja con el apto (2.5 s), `:99` asignar por escaneo los 2 bultos y desasignar uno (3.0 s), `:122` relación de vehículos (1.3 s): passed |
| `driver-offline.spec.ts` en dev (`dev-driver`) | `:11` manifest instalable y abre sin red (1.6 s): passed |
| `driver-hoja.spec.ts` en dev (`dev-driver`) | `:74` A recibe su bulto y B lo recibe de A por transferencia (9.7 s): passed, no saltada |

Driver en Vercel (dev): el job `apps` recibió 200 del driver de dev y `driver-hoja.spec.ts` inició sesión y operó contra la
API de dev desde el build desplegado, así que `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` y `VITE_API_URL` están
presentes en el proyecto `lucg-driver`. No hizo falta tocar variables de Vercel (los proyectos de LUCG no son visibles
desde la cuenta de la CLI de esta máquina, y no se tocó prod).

## Esquema en dev [BLOCKING]

MCP de Supabase, solo dev, solo lectura (`list_migrations` y consultas `select`), justo después de la migración.

| Comprobación | Resultado |
|---|---|
| `list_migrations` incluye `20261216000000` | sí (`0021_hojas_ruta_vehiculos`, aplicada por migrate.yml; última de 21) |
| RLS (`pg_class.relrowsecurity`) de `app.vehiculos`, `app.vehiculo_conductores`, `app.hojas_ruta`, `app.tipos_vehiculo`, `app.categorias_licencia` | las cinco `true` |
| `select count(*) from app.tipos_vehiculo` | 4 |
| `select count(*) from app.categorias_licencia` | 8 |
| `pg_indexes` (esquema `app`) | `hojas_ruta_unica`, `vehiculo_por_defecto` y `bultos_hoja` existen (`hojas_ruta_unica` también en `pg_constraint`) |
| `pg_get_triggerdef` de `t_bultos_proyeccion` contiene `hoja_ruta_id` | sí: `BEFORE INSERT OR UPDATE OF estado, custodia_tipo, custodia_id, hoja_ruta_id ON app.bultos ... app.proteger_proyeccion_bulto()` |

### Rutas sin hoja (legado)

`select count(*) from app.bultos where estado in ('ASIGNADO','EN_PODER_REPARTIDOR') and hoja_ruta_id is null` = **2**
(de 1 envío). Medido mientras corría e2e-dev y otra vez después de e2e-dev y la compuerta: 2 en ambas. Son asignaciones
de 2.2 anteriores a la 0021 (A5), sin hoja vigente; en el detalle del envío no muestran nada de rutas (`Envio.tsx`). No
se corrigen a mano ni hacen falta para la fase; `comparar` las da iguales.

## Re-derivación (regla 3)

`just custodia-dev comparar` (toda la base de dev, solo lectura; compara estado, custodia, zona y hoja vigente de cada
bulto con la proyección guardada):

| Momento | Resultado |
|---|---|
| Tras la migración, durante e2e-dev | revisados: 1918, iguales: 1918, **distintos: 0**; exit 0 |
| Después de e2e-dev y la compuerta | revisados: 1922, iguales: 1922, **distintos: 0**; exit 0 |

## Sentry de dev

| Comprobación | Resultado |
|---|---|
| Sin errores nuevos de rutas, vehículos, envíos ni driver tras el despliegue | release `06b575a` registrado por el job `sentry` (success). Como en 2.2–2.5, la organización de Sentry no es consultable desde la sesión; sustituto: logs de Railway dev (`scripts/railway-dev.sh logs`) tras el despliegue, e2e-dev y la compuerta: `api` 1049 líneas (162 peticiones a `/vehiculos`, `/hojas…` y `/repartidor…`; códigos 200, 201, 202, 401, 403, 404, 409 y 422) y `worker` 143 líneas: **0 trazas, 0 excepciones, 0 respuestas 5xx** |

## Compuerta 3.1

`bash scripts/compuerta-3-1.sh todo <carpeta privada en el scratchpad de la sesión>` contra la consola, el driver y la API de
dev, el 2026-12-12 (09:45–09:46 UTC), corrida `E2E-RUT-MXK8C0BF7763`, **exit 0** en el primer intento (preparar → hoja →
asignar → recibir → transferir → verificar, 2 passed por paso: setup y el paso). Repartidores A y B del simulacro creados en
el ciclo 1 por el paso «Repartidores del simulacro 3.1» de `sembrar-e2e` (camino 1 del plan 18). Nada de la carpeta
privada se copió al repo; aquí solo hay códigos sintéticos, conteos, números e ids. Los eventos y la hoja se
re-comprobaron con el MCP de Supabase (solo `select`).

Cuenta del simulacro `fb6086ff-a931-4266-88e7-a071d28d5af5`; envío `bff0d663-b303-4c1a-9250-6966aae2afda`
(`E2E-RUT-MXK8C0BF7763`, 2 bultos: `…3c92` y `…8124`); coordinador `3a73d973-a42e-415a-93b5-15c7d29af54f`; usuario A
`1e0fdabe-ca39-4f81-a5c6-2ad827dc7402`; usuario B `bc26bb69-f6d6-4129-9c48-5eb77d279817`.

| Paso | Resultado |
|---|---|
| Vehículos de A por la consola | 2: apto `a218954d-0f37-461d-989e-2922b399167c` (capacidad 1) y con SOAT vencido `8dfd63b5-8167-4ee7-90ae-fbc2477fdec4`; B con su vehículo apto `4b84cea0-bcf0-4615-9b26-b43d8e440c61` |
| Rechazo legal | hoja de A con el vehículo vencido → **VEHICULO_NO_APTO** con motivo **SOAT_VENCIDO** («Requisito legal») |
| Hoja de A | **N.º 4** (`d974138f-29ed-4d9b-bba9-9f34627150fe`), creada ABIERTA con el apto; `hoja_reusada` = false |
| Hoja de B | **N.º 5** (`8775bed4-e48e-417b-98bf-af56a37c241c`), ABIERTA; `hoja_reusada` = false |
| Asignación por escaneo (lector) | 2 bultos a la hoja de A; avisos vistos: bulto 1 ninguno, bulto 2 **CAPACIDAD_SUPERADA** (no bloquea); 2 eventos ASIGNADO con `hoja_ruta_id` y `vehiculo_id` de la hoja de A, actor = coordinador |
| Recepción por A en el driver (D-02) | 2 recibidos: 2 eventos **CUSTODIA_REPARTIDOR** con actor A, `hoja_ruta_id` = hoja N.º 4 y `vehiculo_id` = apto de A en el payload |
| Transferencia a B (D-03) | 1: bulto 2, evento **TRANSFERENCIA** con actor B, `hoja_ruta_id` = hoja N.º 5 y `vehiculo_id` de B, `entrega_repartidor_id` = usuario A y **sin `custodia_id`** en el payload |
| Salida de la hoja de A (D-17) | REGISTRADA: `salida_autorizada_por` = coordinador del simulacro, `salida_en` = 2026-12-12 09:46:29 UTC (hora del servidor); hoja N.º 4 en **EN_CURSO** con 1 bulto; hoja N.º 5 sigue ABIERTA con 1 bulto |
| Verificar | bulto 1 EN_PODER_REPARTIDOR con custodia REPARTIDOR de A y hoja vigente N.º 4; bulto 2 EN_PODER_REPARTIDOR con B y hoja vigente N.º 5 |
| `custodia-dev comparar --cuenta fb6086ff-…` | revisados: 1, iguales: 1, **distintos: 0** |

La corrida no reusó hojas del día (`hoja_reusada` = a:false, b:false), así que no aplica la salida «EXISTENTE».

Prueba con cámara real en Android e iPhone: verificación manual que no bloquea la fase (VALIDATION §Verificaciones solo
manuales). Revisión humana sugerida (cubierta por e2e): escaneo rápido de la consola (CR-01) y cola de lectura del driver
(WR-03/04).

## Revisión de código

`03.1-REVIEW.md` (en dos partes: `03.1-REVIEW-api.md` y `03.1-REVIEW-front.md`): **31 hallazgos** (2 críticos, 16
advertencias, 13 informativos). Corregidos antes del ciclo 1, cada uno con una prueba que falla sin el arreglo, así que
la evidencia de dev de arriba ya es del código revisado:

| Parte | Corregidos | Abiertos o diferidos |
|---|---|---|
| API, migración, scripts y CI | CR-01 (`e992a17`: ids internos de rutas fuera de la vista de cuenta), WR-01 (`b492950`), WR-02 (`c309461`), WR-03 (`b690fbc`), WR-04 (`2e0e905`), WR-05 (`bb29276`: «hoja de hoy» y hoja no CERRADA en `registrar_evento`), WR-06 (`09723c4`), IN-02 (`377c4b2`) | IN-01 (claves de idempotencia por ámbito, no por usuario), IN-03 (la lectura no mira si la hoja está CERRADA), IN-04 (detalles de la 0021), IN-05 (`cli_custodia sembrar` sin aptitud), IN-06 (robustez de la compuerta y del paso de simulacro de CI): informativos, ninguno bloquea |
| Consola web, driver y e2e | CR-01 (`e5942e3`: dos escaneos rápidos ya no pierden el primero; también IN-06), WR-01..WR-10, IN-01, IN-05 (con WR-08) e IN-07 | IN-02 (vehículo por defecto deducido en el navegador) e IN-03 (límite de fecha escrito en un texto de la consola): necesitan un campo de la API, en `deferred-items.md`; la API sigue decidiendo ambos (`_POR_DEFECTO`, `FECHA_INVALIDA`), así que no hay regla de negocio en el navegador. IN-04 (el ingreso mira el nombre del rol), informativo |

CR-01, WR-01, WR-03 y WR-04 del front cambian lógica y quedan con «requiere verificación humana» en el informe; los
cubren `rutas.spec.ts` y `driver-hoja.spec.ts` en dev y la compuerta, y el punto 1 de `03.1-HUMAN-UAT.md` (cámara real).

## Verificación de la fase

`03.1-VERIFICATION.md` (gsd-verifier): **status `human_needed`**, 6/6 criterios de éxito del ROADMAP, sin brechas que
bloqueen. Puntos humanos en `03.1-HUMAN-UAT.md`:

1. Cámara real en Android e iPhone (consola: detalle de la hoja; driver: «Mi hoja», recibir y transferir): **pendiente**,
   verificación solo manual que no bloquea la fase.
2. Zona en la tarjeta de escaneo de la consola (plan 16): **aceptada tal cual** por el usuario el 2026-12-12 (municipio
   y avisos `ZONA_FUERA` / `SIN_ZONA` calculados por la API; sin campo de zona en `LecturaAsignacionOut`).

## Cobertura de decisiones

Pruebas de API corridas desde `apps/api` sobre la base local; los números entre paréntesis son las pruebas
seleccionadas en la re-corrida del plan 20 (2026-12-12, todas exit 0; detalle en `03.1-VALIDATION.md`).

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 | 02, 11, 15 | `tests/hojas_ruta/test_repartidor.py` (27: `test_mi_hoja_b_no_ve_la_de_a`, `test_mi_hoja_sin_hoja_hoy_es_nula`); `test_api_repartidor.py` (`test_api_coordinador_bodega_y_cuenta_403`); driver `escaner entorno sesion MiHoja main` (vitest) | e2e-dev `driver-hoja.spec.ts:74` y `driver-offline.spec.ts:11` (dev-driver) passed; el driver de dev inicia sesión y opera contra la API de dev |
| D-02 | 06, 07, 11, 15, 17 | `test_repartidor.py` (`test_recibir_bulto_asignado_registra_custodia_del_repartidor`, `test_recibir_bulto_de_la_hoja_de_b_no_en_tu_hoja`, `test_recibir_misma_clave_misma_respuesta`); `tests/envios/test_validar_rutas.py` (50: `test_recibe_con_su_hoja`, `test_recibe_en_una_hoja_que_no_es_de_hoy`) | compuerta: 2 CUSTODIA_REPARTIDOR con actor A, hoja N.º 4 y vehículo apto de A en el payload |
| D-03 | 06, 07, 11, 15, 17 | `test_repartidor.py -k transfer` (11: `test_transfer_registra_transferencia_con_actor_quien_recibe`, `test_transfer_bulto_asignado_409`, `test_transfer_sin_hoja_hoy_409`); `test_validar_rutas.py` (`test_transferencia_con_la_hoja_de_quien_recibe`, `test_transferencia_a_una_hoja_que_no_es_de_hoy`) | compuerta: TRANSFERENCIA con actor B, hoja N.º 5, `entrega_repartidor_id` = A y sin `custodia_id` |
| D-04 | 01, 11, 12, 15 | `tests/test_permisos_rutas.py` (169); `test_api_repartidor.py::test_api_superficie_sin_rechazo` | no existe ruta ni dato de rechazo; un bulto no escaneado sigue ASIGNADO (compuerta: hoja N.º 4 sale con 1 bulto) |
| D-05 | 03, 09 | `tests/hojas_ruta/test_hojas.py` (35: `test_crear_dos_veces_con_claves_distintas`, `test_crear_sin_vehiculo_con_hoja_existente_gana_la_unicidad`, `test_crear_con_fecha_fuera_de_rango`); `test_migracion_0021.py::test_una_hoja_por_repartidor_y_fecha` | dev: `hojas_ruta_unica` en `pg_indexes` y `pg_constraint`; compuerta: hojas N.º 4 y 5, una por repartidor y fecha |
| D-06 | 03, 09, 16 | `test_hojas.py -k salida` + `test_migracion_0021.py` (12: `test_abierta_a_en_curso_con_salida_pasa`, `test_en_curso_sin_salida_falla`, `test_cerrada_no_reabre`, `test_vehiculo_no_cambia_en_curso`) | compuerta: hoja N.º 4 de ABIERTA a EN_CURSO con la salida |
| D-07 | 07, 10, 16 | `tests/hojas_ruta/test_asignacion.py -k "desasignar or permisos"` (9); `test_validar_rutas.py` (`test_desasignado_con_la_hoja_vigente`, `test_desasignado_de_asignado_sin_hoja_vigente_lo_libera` de WR-03) | e2e-dev `rutas.spec.ts:99` asigna 2 bultos y desasigna uno (passed) |
| D-08 | 01, 09, 10 | `tests/test_permisos.py` + `test_permisos_rutas.py` + `tests/envios/test_permisos_evento.py` (439); `test_api_hojas.py` (`test_bodega_no_crea_ni_cambia_el_vehiculo`, `test_bodega_registra_la_salida`) | `envios.asignar` y `hojas_ruta.asignar` {S, coordinador, bodega}; `hojas_ruta.salida` {S, C, B}; paridad con `docs/dominio/permisos.md` |
| D-09 | 10, 16 | `test_asignacion.py -k lectura` (18: `test_lectura_segundo_bulto_cuenta_los_del_envio_en_la_hoja`, `test_lectura_rotulo_repetido_es_ambiguo`, `test_lectura_imile_por_su_guia_es_asignable`, `test_lectura_etiqueta_lucg_da_el_bulto_de_esa_posicion`, `test_lectura_retenido_con_el_motivo`); `HojaRuta.test.tsx` | compuerta: 2 bultos asignados por el lector, «N de M» en la tarjeta |
| D-10 | 05, 10 | `test_asignacion.py -k avisos` (10: `test_avisos_zona_fuera_de_los_municipios_del_repartidor`, `test_avisos_repartidor_sin_municipios_no_compara`, `test_avisos_envio_sin_zona`); `tests/liquidacion/test_repartidores_rutas.py` (13: `test_municipios_al_crear_y_editar`) | `ZONA_FUERA` solo con lista no vacía (P5); tarjeta con municipio y avisos de zona aceptada tal cual (`03.1-HUMAN-UAT.md`) |
| D-11 | 04, 10 | `test_asignacion.py -k avisos` (`test_avisos_vencido`, `test_avisos_vence_hoy`, `test_avisos_capacidad_superada_con_las_cifras`, `test_avisos_otros_bultos_en_la_hoja_de_otro_repartidor`, `test_avisos_varios_a_la_vez_no_bloquean`) | compuerta: aviso `CAPACIDAD_SUPERADA` en el bulto 2 y la asignación se completó |
| D-12 | 10, 14, 16 | `test_asignacion.py -k mover` (7); `test_concurrencia.py` (1: `test_concurrencia_asignar_el_mismo_bulto_a_dos_hojas`) | DESASIGNADO + ASIGNADO en el mismo savepoint, idempotente |
| D-13 | 10, 12 | `tests/test_permisos_rutas.py` (169: superficie de rutas sin asignación por lista ni masiva); `AsignacionIn`/`MovimientoIn` con un solo `bulto_id` y `extra="forbid"` | gsd-verifier: no hay endpoint de lista (criterio 3) |
| D-14 | 03, 05, 08, 13 | `tests/vehiculos/test_catalogo.py` (24: `test_placa_se_normaliza_y_es_unica`, `test_crear_con_por_defecto_quita_la_marca_anterior`, `test_carrera_por_defecto_responde_409`, `test_propietario_repartidor_queda_autorizado`); `test_migracion_0021.py` (`test_un_solo_vehiculo_por_defecto_por_repartidor`); `Vehiculos.test.tsx` | e2e-dev `rutas.spec.ts:53` (vehículo apto y con SOAT vencido); compuerta: 3 vehículos creados por la consola |
| D-15 | 05, 09, 14 | `tests/vehiculos/test_aptitud.py` (36: `test_vencido_el_dia_anterior_bloquea`, `test_sin_fecha_bloquea`, `test_dia_del_vencimiento_todavia_sirve`, `test_por_vencer_avisa_sin_bloquear`); `test_hojas.py` (`test_crear_con_vehiculo_no_apto`, `test_no_apto_se_evalua_en_la_fecha_de_la_hoja`, `test_salida_reevalua_la_aptitud`) | e2e-dev `rutas.spec.ts:68` (rechazo legal); compuerta: `VEHICULO_NO_APTO` con `SOAT_VENCIDO` («Requisito legal») |
| D-16 | 05, 09, 13 | `test_aptitud.py` (`test_licencia_ausente_bloquea`, `test_licencia_vencida_o_sin_fecha_bloquea`, `test_licencia_de_categoria_que_no_incluye_la_requerida`, `test_categoria_superior_incluye_la_requerida`); `test_repartidores_rutas.py` (`test_licencia_con_categoria_se_guarda_y_se_devuelve`); `test_migracion_0021.py::test_incluye_jerarquia_de_licencias` | dev: 8 categorías de licencia; jerarquía B/C supuesta (A1, PR-13) |
| D-17 | 04, 06, 07, 09, 14 | `test_hojas.py -k salida` (`test_salida_con_un_recibido_y_dos_asignados`, `test_salida_sin_bultos_recibidos`, `test_salida_idempotente_con_la_misma_clave`); `test_migracion_0021.py::test_salida_registrada_no_cambia`; `tests/envios/test_derivacion.py` + `test_proyeccion_protegida.py` (427); `test_cli_custodia.py` + exhaustivas (145) | compuerta: salida REGISTRADA con responsable y hora del servidor; eventos con `hoja_ruta_id` y `vehiculo_id`; `custodia-dev comparar` 1922/1922 iguales con la hoja; `Envio.tsx` muestra hoja y placa |
| D-18 | 08, 13 | `tests/vehiculos/test_exportacion.py` (4: `test_cabecera_y_fila_de_generacion`, `test_nombre_con_formula_queda_como_texto`); `test_api_vehiculos.py::test_relacion_xlsx` | e2e-dev `rutas.spec.ts:122` (relación de vehículos, passed) |

**Preguntas abiertas de RESEARCH (las siete resueltas en ADR-029, «Preguntas abiertas resueltas»):**
1. Desasignar o mover un bulto «sin zona»: se conserva `ZONA_REQUERIDA` de 2.5; bodega se valida antes que rutas y la
   consola lo traduce a «corrija la zona primero» (P1; planes 07, 10 y 12; `test_desasignado_de_envio_sin_zona_pide_zona_antes_que_hoja`).
2. Lectura y escritura en el driver: recepción en una llamada y transferencia en dos pasos (lectura `TRANSFERIBLE` y
   `POST /hojas-ruta/mia/transferencias`) (P2; planes 11 y 15).
3. Requisitos de la salida: al menos un bulto EN_PODER_REPARTIDOR (`SALIDA_SIN_BULTOS`), aviso `ASIGNADOS_SIN_RECIBIR`
   y aptitud re-evaluada (P3; planes 09 y 14).
4. Cambiar el repartidor de una hoja: no se cambia ni se anula; solo se cambia el vehículo en ABIERTA; e2e y compuerta
   con obtener-o-crear (P4; planes 09, 17 y 18).
5. Municipios del repartidor: en la ficha; con la lista vacía no hay `ZONA_FUERA` (P5; planes 05, 10 y 13).
6. Fechas de hoja: de hoy a hoy + 7 en Bogotá, `FECHA_INVALIDA` fuera de ese rango; tras WR-04 tampoco se asigna ni se
   da salida en una hoja de un día pasado (P6; plan 09 y `2e0e905`).
7. Quién registra la salida: `hojas_ruta.salida` para superadministrador, coordinador y bodega (P7; planes 01 y 09).

**Supuestos de RESEARCH:**
- A1 (jerarquía de licencias: A2 incluye A1; B1 ⊂ B2 ⊂ B3; C1/C2/C3 incluyen B1/B2/B3): A1/A2 verificados; **B y C
  pendientes del abogado (PR-13)**. La columna `incluye` es un catálogo corregible por migración (VALIDATION §Verificaciones
  solo manuales).
- A2 (SOAT y RTM sirven todo el día de su vencimiento): adoptado (`test_dia_del_vencimiento_todavia_sirve`).
- A3 (placa `AAA00A` / `AAA000`): adoptado (`test_placa_de_moto_aaa00a`, `test_placa_con_otra_forma_se_rechaza`).
- A4 (tipos MOTO, CARRO, CAMIONETA, FURGON): adoptado; dev tiene 4 tipos de vehículo.
- A5 (no hay bultos ASIGNADO de antes de la 0021): en dev, **«Rutas sin hoja (legado)» = 2 bultos de 1 envío**
  (ASIGNADO o EN_PODER_REPARTIDOR sin hoja, de 2.2; ver arriba). No se corrigen a mano; tras WR-03 la consola los
  desasigna sin hoja y se reasignan. Si en prod aparece alguno, el mismo camino.
- A6 (el usuario `E2E_USER_REPARTIDOR` de dev tiene ficha con `usuario_id`): confirmado en la compuerta; el paso
  `sembrar-usuario-repartidor.sh dev` (y el `dev 2` del segundo repartidor) de `sembrar-e2e` corrió en success y
  `driver-hoja.spec.ts` operó con ambos.
- A7 (variables de Vercel del driver y CORS ya cubren el driver en dev): confirmado; el job `apps` recibió 200 del driver
  de dev y `driver-hoja.spec.ts` y la compuerta operaron contra la API de dev desde el build desplegado, sin tocar
  variables. En prod, el CORS del driver es un paso humano (`docs/runbooks/primera-hoja-ruta.md`).

**Diferido:** RETORNO_BODEGA y el regreso del vehículo con responsable y kilometraje (3.4; R34 cierra ahí); en 3.4 hay
que decidir si DEVUELTO_BODEGA limpia la hoja vigente (hoy la conserva; discrepancia con la frase de ADR-029 §2, ver
`03.1-04-SUMMARY.md`); bitácora de vehículos independiente de las hojas (solo si aparece la necesidad); varias salidas
por día con hojas separadas (descartado por ahora); asignación por lista o masiva por zona (descartada, D-13); Plan
Estratégico de Seguridad Vial (PR-15, cuando gerencia lo decida); cola sin conexión, instalación y sesión por
dispositivo del driver (3.2, extendiendo «Mi hoja» sin rehacerla); IN-02 e IN-03 del front (`deferred-items.md`, cambian
la API) e IN-01, IN-03..IN-06 de la API y IN-04 del front (informativos).

## Ciclo 2 en dev (documentación de cierre)

`just cierre-fase` desde la rama de la fase (exit 0, primer intento) con la documentación de cierre (`d706763`). Solo
`.planning/`, así que CI y deploy-dev tomaron el camino rápido de ADR-017. Después se recreó la rama
`fase/03.1-hojas-de-ruta-vehiculos` desde `origin/dev` (`ae6eb40`).

| Evidencia | Valor |
|---|---|
| PR del ciclo 2: #90 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/90, fusionado por lucglogisticsbot (`scripts/fusionar-dev.sh`) |
| SHA de fusión | `ae6eb402e357c9ab573242f61f328001ff9dc77a` |
| Run de CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48995973080 (success) |
| Run de deploy-dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48996094715 (`cambios` success; migraciones, apps, desplegar-api, sentry, sembrar-e2e y e2e saltados por ser solo documentación) |

PRs de la rama fusionados a dev: #88 (ciclo 1) y #90 (ciclo 2).

## Promoción a prod

Antes de promover no había PR dev → main abierto (`gh pr list --base main --head dev --state open` vacío). `just
promover-prod "Fase 3.1: Hojas de ruta, vehículos, asignación, recepción y transferencias"` abrió el PR del bot, esperó
los checks requeridos (api, web, guardia y visual-sitio en verde; los checks de Netlify del sitio antiguo fallan y no
son requeridos) y lo fusionó en el primer intento (exit 0).

| Evidencia | Valor |
|---|---|
| PR de promoción: #91 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/91 «Fase 3.1: Hojas de ruta, vehículos, asignación, recepción y transferencias», dev → main, abierto y fusionado por `scripts/promover-prod.sh` (lucglogisticsbot) |
| Merge commit | `8229452a247c41d66e9946adf169145c43e07947` |
| CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48996165925 (success) |
| Run de «Despliegue a prod» de ese commit | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48997554803: `pending` (espera la aprobación de jaras97) |

Runs de prod anteriores, leídos en solo lectura (2026-12-12 16:27 UTC):

| Run | SHA | Estado |
|---|---|---|
| 48188188487 | `3702905` (antiguo) | `waiting` |
| 48879720393 | `d7ead97` (2.5) | `completed / cancelled` (GitHub lo canceló al encolar el de la 3.1: un solo pendiente por grupo `deploy-prod`) |
| 48763543710, 48698481288, 48638473747, 48341083630 | 2.4, 2.3.1, 2.3, 2.2 | `completed / cancelled` |

**Para jaras97:** rechazar el run 48188188487 (SHA antiguo) y aprobar el 48997554803 de la 3.1: despliega la punta de
`main`, que incluye todo lo anterior (2.1 a 3.1), y aplica todas las migraciones pendientes, hasta la 0021. El agente
nunca aprueba, cancela ni relanza runs de prod.

Después de aprobar prod: la 0021 la aplica deploy-prod; la verificación de solo lectura del agente es leer el log del
run aprobado con `gh run view --log`.

Antes de la primera hoja real: `docs/runbooks/primera-hoja-ruta.md` (categorías de licencia, municipios, vehículos y
CORS del driver).
