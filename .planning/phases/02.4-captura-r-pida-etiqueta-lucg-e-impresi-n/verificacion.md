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

## Compuerta D-10

`bash scripts/compuerta-2-4.sh todo <carpeta privada en el scratchpad de la sesión>` contra la consola de dev, el
2026-12-11 (09:04 UTC), sufijo `REEHYDA`, **exit 0** (preparar → leer → escanear → leer → verificar). Nada de la carpeta
privada se copió al repo (PDF, códigos esperados y leídos quedan fuera); aquí solo hay códigos sintéticos, conteos e ids.

### Lectura de los PDF por máquina (zxing)

`apps/api/scripts/leer_etiquetas.py --esperados` sobre cada PDF: cada página debe tener un **Code128** y un **QR** con el
mismo texto, y el conjunto leído debe ser igual al esperado.

| PDF | Páginas | Códigos leídos (Code128 y QR) | Faltantes / sobrantes frente a lo esperado |
|---|---|---|---|
| etiquetas por defecto de un envío de la relación A | 2 | `LUCG000001853-01`, `LUCG000001853-02` | 0 / 0 |
| etiqueta a pedido del rótulo genérico repetido | 1 | `LUCG000001854-01` | 0 / 0 |
| envío del formulario «Nuevo envío» (relación de captura) | 2 | `LUCG000001857-01`, `LUCG000001857-02` | 0 / 0 |
| sobrante convertido en envío | 1 | `LUCG000001858-01` | 0 / 0 |

### Resolvedor, recepción y captura

| Paso | Resultado |
|---|---|
| Rótulo genérico repetido entre las relaciones A y B (`GEN-REEHYDA`) | resolvedor: **AMBIGUO** |
| Su etiqueta a pedido (`LUCG000001854-01`) | resolvedor: **ENCONTRADO**, nivel `etiqueta` |
| Lecturas en la recepción de A con los códigos leídos por zxing | **3 RECIBIDO** por etiqueta |
| Sobrante `SOBR-REEHYDA` convertido en envío desde la sesión | guía LUCG `LUCG000001858`; releerlo da **YA_RECIBIDO** |
| Envío del formulario (`cc461e34-3395-4cf0-997a-b279833844fa`) en la relación de captura `dbda0ccc-fdb0-4364-a0fc-97824876f20b` | recibido leyendo su etiqueta: **2 bultos recibidos** |

### Acta de la relación A (`e3c6fab4-2240-4a6d-9cdb-d6203c928271`)

| Tipo de renglón | Conteo |
|---|---|
| RECIBIDO | 3 |
| FALTANTE | 1 (`SIM24-REEHYDA-F01`) |
| SOBRANTE | 1, con guía LUCG `LUCG000001858` |
| DANADO | 0 |
| Huella | verificada |

Cuenta del simulacro: `34633303-ed8c-4744-bb54-f63f5aebba03`; relación B: `498fd62e-52fd-40a5-9099-a016aa2f9a17`.

Impresión física con lector real y primera recepción real en prod: `docs/runbooks/primera-recepcion.md` §9, no bloquean la
fase (D-10).

## Revisión de código

`02.4-REVIEW.md`: **16 hallazgos** (0 críticos, 1 alto, 3 medios, 6 bajos, 6 informativos). Corregidos después del ciclo 1
y antes del ciclo 2 (`02.4-REVIEW-FIX.md`, sin migración nueva, cada uno con una prueba que falla antes del arreglo):

| Hallazgo | Commit | Arreglo |
|---|---|---|
| HI-01 | `a5b2746` | La lectura de un bulto de sobrante con envío no se deshace: antes del acta 409 `LECTURA_NO_ANULABLE`, con acta 409 `LECTURA_EN_ACTA`; sin evento y el bulto sigue en RECIBIDO_BODEGA (`test_sobrante_con_envio_no_se_deshace_su_lectura`) |
| ME-01 | `9b5927d` | «Imprimir etiquetas» abre la pestaña en el clic, sin `opener`; si el navegador la bloquea, aviso con enlace «Abrir PDF» |
| ME-02 | `490f06c` | Capturar mientras se cierra la relación de captura crea la siguiente o da 409 `RELACION_NO_ABIERTA`, nunca 500 (`test_capturar_mientras_se_cierra_la_relacion_de_captura_crea_otra`) |
| ME-03 | `e95e4a1` | `relaciones.exige_remitente` única regla; `EstadoRecepcionOut.exige_remitente`; el diálogo del sobrante pide el remitente de OCASIONAL desde el principio |

**HI-01 cambia una regla** (deshacer la lectura, ADR-024): la lectura de un sobrante con envío queda definitiva, porque
D-02 lo recibe entero en el mismo acto. Necesita la confirmación humana del desarrollador (por LUCG); está anotada en
STATE.

Diferidos: LO-01..LO-06 e IN-01..IN-06 (lista en `02.4-REVIEW-FIX.md` § Diferidos).

**Suite local tras las correcciones:** API **4304 passed**, cobertura global 98,9 %; `envios` 99 %, `conectores/imile` 99 %,
`liquidacion` 99 %, `recepcion` 98 %, `etiquetas` 99 %, `auth` + `permisos` 99 %; web **348**, ui **84**, driver **64**;
lint, typecheck y build en verde.

## Verificación de la fase

`02.4-VERIFICATION.md` (gsd-verifier): **status `human_needed`**, 6/6 criterios de éxito del ROADMAP y 80/80 verdades de
los planes 01–12 verificadas. Los puntos humanos quedan en `02.4-HUMAN-UAT.md`:

1. «Imprimir etiquetas» en Safari y Chrome reales (corrección ME-01: bloqueo de ventanas emergentes, que jsdom no
   reproduce).
2. Impresión física en térmica de 203 dpi y lectura con lector HID y cámara (runbook §9; no bloquea la fase, D-10).

La evidencia del ciclo 1 y de la compuerta D-10 en dev (arriba) es anterior a las correcciones de la revisión; el ciclo 2
(plan 13, Tarea 2) vuelve a validar en dev (CI, e2e-dev con `recepcion.spec.ts` y `captura-envio.spec.ts`).

## Cobertura de decisiones

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 | 06, 07, 10 | `tests/recepcion/test_captura.py` (31: formulario y sobrante, `test_imile_no_captura`, `test_idempotencia_misma_clave_un_solo_envio`); `tests/recepcion/test_api_captura.py` (10: `POST /capturas` y `/relaciones/{r}/sobrantes/{n}/envio` con permiso e `Idempotency-Key`); `NuevoEnvio.test.tsx`, `Recepcion.test.tsx` | dos puertas, un servicio (`recepcion/captura.py`); e2e `captura-envio.spec.ts` en local y dev (passed) |
| D-02 | 01, 06, 07, 10 | `test_captura.py -k sobrante` (`test_sobrante_crea_envio_recibido_sin_cambiar_lo_anunciado`, `test_sobrante_en_acta_es_409`, `test_sobrante_doble_toque_crea_un_solo_envio`, `test_sobrante_con_envio_no_se_deshace_su_lectura` de HI-01); `test_actas.py -k "sobrante or captura"` (`test_acta_sobrante_capturado_con_guia_y_fuera_de_esperados`, `test_acta_pdf_muestra_la_guia_del_sobrante_capturado`) | compuerta D-10: acta de A con SOBRANTE con guía `LUCG000001858`, esperados sin cambio, huella verificada |
| D-03 | 01, 06, 07, 09, 10 | `test_captura.py` (`test_formulario_caja_aqui_crea_y_recibe`, `test_formulario_fecha_limite_con_hora_del_servidor`, `test_formulario_sin_caja_queda_guia_creada_y_se_recibe_por_etiqueta`, `-k captura_cerrada`); `test_actas.py -k captura_cerrada`; `test_concurrencia.py` (ME-02); `test_migracion_0019.py` (9) | relación de captura `dbda0ccc-…` en dev; envío del formulario recibido leyendo su etiqueta (2 bultos) |
| D-04 | 04, 05, 06 | `test_plantilla.py -k "validar or reservado or remitente"` (`test_validar_fila_y_validar_datos_dan_el_mismo_motivo`); `test_captura.py` (`test_ocasional_sin_remitente_es_422`, `test_ocasional_con_remitente_lo_guarda`, `test_formulario_datos_invalidos_con_el_motivo_de_la_plantilla`, `test_estado_recepcion_dice_si_la_cuenta_exige_remitente` de ME-03); `test_registrar_evento.py -k remitente` | una sola validación (`plantilla.validar_datos`), referencia opcional con sintética `captura` |
| D-05 | 02, 06 | `test_permisos.py`, `test_permisos_rutas.py`, `tests/envios/test_permisos_evento.py`; `dominio_check.py` (21 estados, 51 transiciones, 32 eventos, sin tipo nuevo); `glosario.py --check` | ENVIO_CREADO + RECEPCION_ESCANEO de la matriz; ADR-027 y enmienda de ADR-026; bodega en `envios.crear`, `envios.capturar`, `etiquetas.imprimir` con paridad código-documento |
| D-06 | 03 | `tests/etiquetas/test_codigo.py` (9, con hypothesis: ida y vuelta 1..99, rechazo de 0 y 100, `'` → `-`, paridad con `MAX_BULTOS`); `test_migracion_0019.py` (`unique (envio_id, posicion)`) | códigos `LUCG000001853-01` … `LUCG000001858-01` leídos en dev |
| D-07 | 04, 05, 08 | `tests/envios/test_resolver.py -k etiqueta` (8, incluye `test_etiqueta_de_cuenta_imile_no_resuelve`); `tests/recepcion/test_identificacion.py -k etiqueta`; `test_servicio.py` (auditoría PRIMERA, REIMPRESION, A_PEDIDO) | dev: genérico repetido AMBIGUO, su etiqueta ENCONTRADO nivel `etiqueta`; 3 RECIBIDO por etiqueta; nada nuevo guardado al resolver |
| D-08 | 08, 10 | `tests/etiquetas/test_servicio.py -k "imile or a_pedido or codigo_propio"` (`test_cuenta_imile_es_409_sin_auditoria`, `test_a_pedido_imprime_el_bulto_con_codigo_propio`, `test_codigo_propio_sin_a_pedido_es_409`); `test_api_etiquetas.py` | PDF por defecto de A solo con los bultos sin código propio; etiqueta a pedido del rótulo genérico (`LUCG000001854-01`) |
| D-09 | 03, 08 | `tests/etiquetas/test_pdf.py` (12: 100×50 mm, zxing lee Code128 y QR a 203 y 300 dpi, teléfono enmascarado, operador, determinista, `test_servicio_propio_bloqueado`); `test_api_etiquetas.py` (`application/pdf`, `no-store`) | 4 PDF de dev leídos por zxing con 0 faltantes y 0 sobrantes |
| D-10 | 11, 12, 13 | `scripts/compuerta-2-4.sh` (`bash -n`), proyecto `compuerta-dev-2-4`; `apps/api/scripts/leer_etiquetas.py` (`tests/scripts/test_leer_etiquetas.py`) | compuerta en dev exit 0 (sufijo `REEHYDA`); runbook `primera-recepcion.md` §9 para la impresión física y la primera recepción real (sin bloquear) |

**Preguntas abiertas de RESEARCH (todas resueltas en ADR-027):**
1. Sobrante con varios bultos: el diálogo pide los bultos presentes y todos se crean y reciben, un `RECEPCION_ESCANEO`
   cada uno (ADR-027 §5; planes 06 y 10).
2. Códigos sintéticos sin referencia: referencia `captura` = id del ENVIO_CREADO, códigos `{ref}#i` con
   `codigo_propio = false`; la consola y el acta muestran el código de etiqueta; las actas emitidas no se tocan
   (ADR-027 §6; planes 03, 05, 06 y 07).
3. Sobrante ya en un acta: 409 `SOBRANTE_EN_ACTA`; ya capturado, 409 `SOBRANTE_YA_CAPTURADO` (ADR-027 §5; plan 06).
4. Etiquetado por defecto de la relación por archivo: los bultos con `codigo_propio = false`; a pedido, un bulto con
   código propio de una cuenta sin conector; nunca con conector (ADR-027 §9; planes 08, 09 y 10).

**Supuestos de RESEARCH:**
- A1 (lector HID con distribución latinoamericana envía `'` por `-`): normalizado en `leer_etiqueta`; la lectura real
  queda en el runbook §9.
- A2 (visores de PDF respetan `PrintScaling /None`): sin comprobar con hardware; el runbook §9 pide «Tamaño real / 100 %».
- A3 (bodega puede crear envíos): adoptado en ADR-027 y en la matriz de permisos (`envios.crear` con bodega).
- A4 (una relación de captura abierta por cuenta como constancia de mostrador): adoptado (índice
  `relaciones_captura_abierta`, ADR-027).
- A5 (X = 0,375 mm legible por lectores HID típicos): zxing lo lee a 203 y 300 dpi; la prueba física queda en el
  runbook §9.

**Diferido:** captura por la propia cuenta (API y portal, fase 5.2; R30 sigue Pending por eso); plantilla CRC
`SERVICIO_PROPIO` activa (diseñada e inactiva hasta la habilitación postal, D-08 legal); ZPL (fuera, D-09 y
discreción); IN-04 e IN-05 de `02.3.1-REVIEW.md`; Pitfall 8 de 2.3.1 (orden de sintéticos con 10 o más bultos);
LO-01..LO-06 e IN-01..IN-06 de `02.4-REVIEW.md`; AMBIGUO de rótulos genéricos en `resolver_referencia` para 2.5 y 3.1,
con la etiqueta LUCG como salida (el resolvedor ya la reconoce).

## Ciclo 2 en dev (código revisado y documentación)

`just cierre-fase` desde la rama de la fase, con las correcciones de la revisión (HI-01, ME-01..ME-03) y la
documentación de cierre.

| Evidencia | Valor |
|---|---|
| PR del ciclo 2: #81 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/81, fusionado por lucglogisticsbot (`scripts/fusionar-dev.sh`) |
| SHA de fusión | `f9920c8dc7db69c2bedf2d95331f323c86bd11e9` (release de Sentry) |
| Run de deploy-dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48760193705 (cambios, migraciones / migrar, desplegar-api, apps, sentry, sembrar-e2e, e2e / verificar en success) |
| e2e-dev | **146 passed, 3 skipped** (las mismas omisiones conocidas); `captura-envio.spec.ts:61`, `:73` y `:85` pasados |

### Compuerta D-10 repetida con el código revisado

| Corrida | Resultado |
|---|---|
| 1.ª (2026-12-11 10:13 UTC) | exit 1 en `escanear`: el contador «recibidos» de la recepción de A quedó en 2 de 3 tras leer los 3 códigos leídos por zxing (lector en modo teclado, código tras código) |
| 2.ª (2026-12-11 10:14 UTC, sufijo nuevo) | **exit 0**: 4 PDF con Code128 y QR, 0 faltantes o sobrantes; genérico AMBIGUO; etiqueta a pedido ENCONTRADO nivel `etiqueta`; 3 RECIBIDO por etiqueta; sobrante con guía y YA_RECIBIDO; formulario recibido por etiqueta (2 bultos); acta de A (`f9a0d34f-0399-480c-996a-781344cdc10f`) con RECIBIDO 3, FALTANTE 1, SOBRANTE 1 con guía LUCG, DANADO 0, huella verificada |

**Observación abierta (no corregida):** en la 1.ª corrida una de tres lecturas seguidas no quedó registrada. La
herramienta espera solo el primer aviso «Recibido:» (`.first()`), así que una lectura perdida no se detecta hasta el
conteo. Puede venir de la herramienta o de la consola (una lectura del lector que llega mientras la anterior sigue en
curso). No se ajustó la prueba para no ocultarlo; queda para investigar con `/gsd:debug` antes de la primera recepción
real con lector HID, junto con el runbook §9.

## Promoción a prod

| Evidencia | Valor |
|---|---|
| PR de promoción: #82 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/82 «Fase 2.4: Captura rápida, etiqueta LUCG e impresión», dev → main, abierto y fusionado por `scripts/promover-prod.sh` (bot) con checks en verde |
| Merge commit | `54c7fce9303f54a1fbfb3ffe227f50912390a88a` |
| Run de «Despliegue a prod» de ese commit | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48763543710: `pending` (espera la aprobación de jaras97) |

Runs de prod anteriores, leídos en solo lectura (2026-12-11 10:26 UTC):

| Run | SHA | Estado |
|---|---|---|
| 48188188487 | `3702905` (antiguo) | `waiting` |
| 48698481288 | `49d57a8` (2.3.1) | `completed / cancelled` (GitHub lo canceló al encolar el de la 2.4: un solo pendiente por grupo `deploy-prod`) |

**Para jaras97:** rechazar el run 48188188487 (SHA antiguo) y aprobar el 48763543710 de la 2.4: despliega la punta de
`main`, que incluye todo lo anterior, y aplica las migraciones pendientes (0018 y 0019). El agente nunca aprueba,
cancela ni relanza runs de prod. Después de aprobar prod: la 0019 la aplica deploy-prod; la verificación de solo lectura
del agente es leer el log del run aprobado.
