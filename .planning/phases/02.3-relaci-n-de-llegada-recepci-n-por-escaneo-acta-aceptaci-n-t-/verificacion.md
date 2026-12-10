# Verificación — Fase 2.3 Relación de llegada, recepción por escaneo, acta y aceptación tácita

**Fecha:** 2026-12-09 (UTC) · **Rama:** `fase/02.3-relacion-recepcion-acta` · **Requisitos:** R30, R31

Nada contra prod ni `main` desde el agente: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main`. El MCP de
Supabase (solo lectura), `scripts/railway-dev.sh` y `scripts/correo-dev.sh` apuntan solo a dev. En este archivo solo hay
ids técnicos, conteos, códigos HTTP, estados y enlaces: ningún correo, token, clave ni nombre de persona.

## Suite local (plan 18, antes del ciclo 1)

Base local reiniciada desde cero (`just db-reset`: migraciones hasta `20261211000000_0015_recepcion.sql` y seed), sin
leer ningún `.env`. Commit base de la corrida: `355f8aa`.

| Comando | Resultado |
|---|---|
| `just db-reset` | exit 0; aplica `20261211000000_0015_recepcion.sql` sobre base limpia junto con el seed |
| `just test` (API) | **3983 passed**, 0 failed (396 s); cobertura global 99 % (8583 sentencias, 89 sin cubrir; umbral 70 %) |
| cobertura `app/modules/envios` | 1848 sentencias, 8 sin cubrir: 99 % (umbral 90 %) |
| cobertura `app/modules/conectores/imile` | 1456 / 4: 99 % (umbral 90 %) |
| cobertura `app/modules/liquidacion` | 1501 / 13: 99 % (umbral 90 %) |
| cobertura `app/modules/recepcion` | 1640 / 39: 98 % (umbral 90 %) |
| cobertura `app/core/auth.py` + `app/core/permisos.py` | 80 / 1: 99 % (umbral 90 %) |
| `pnpm test` (dentro de `just test`) | web 293 (31 archivos), ui 84, driver 64; `just test` exit 0 |
| `pnpm lint && pnpm typecheck && pnpm --filter web build` | exit 0; build de `web` correcto |
| `ruff check`, `ruff format --check`, `mypy app` | exit 0; mypy sin errores (120 archivos) |
| `python3 -I scripts/tests/dominio_check.py` | OK (21 estados, 51 transiciones, 32 eventos) |
| `python3 -I scripts/glosario.py --check` | OK |

## Correo real de dev (D-13, `scripts/correo-dev.sh`)

| Paso | Resultado |
|---|---|
| `correo-dev.sh estado prod` / `correo-dev.sh PROD-x` | exit 3, rechazado antes de leer el llavero |
| `correo-dev.sh dominio` | dominio `notificaciones.lucglogistics.com` creado en Resend; 4 registros agregados en Vercel DNS por la CLI (TXT `resend._domainkey.notificaciones`, MX y TXT `send.notificaciones`, CNAME `rsend.notificaciones`); estado `pending` ×4 y luego **`verified`** (≈ 80 s) |
| DNS antes / después | antes: 0 registros bajo `notificaciones`; después: solo los 4 anteriores. Apex, `www`, `api` y `api-dev` sin cambios |
| `correo-dev.sh variables` | worker de Railway, entorno `dev` (comprobado antes de escribir): `CORREO_PROVEEDOR`, `CORREO_REMITENTE`, `RESEND_API_KEY`, `CORREO_RESPONDER_A` fijadas por stdin; redespliegue del worker en `SUCCESS` |
| Comprobación sin valores | `CORREO_PROVEEDOR` = `resend`: sí; clave con formato de Resend: sí; remitente = el de D-13: sí; respuesta con formato de correo: sí |
| `correo-dev.sh estado` | `dominio notificaciones.lucglogistics.com: verified`; DKIM, SPF (MX, TXT) y CNAME `verified`; las 4 variables presentes |
| Fuga de claves | `grep -rnE "re_[A-Za-z0-9]{20,}" scripts docs` sin resultados |

## Ciclo 1 en dev

`just cierre-fase` desde el checkout principal.

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/65 |
| Fusionado por | lucglogisticsbot (`scripts/fusionar-dev.sh` vía `just cierre-fase`) |
| SHA de fusión | `32e3668c2be59772f14ecbf009c0bb73d3fbe787` (release de Sentry) |
| Run de CI | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48445080575 (cambios, guardia, api, web, e2e-preview, visual-sitio en success; `api` con cobertura ≥ 90 % en envíos, IMILE y recepción; `web` con `schema.ts` al día) |
| Run de deploy-dev (migración, API, worker, web) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48448300234 (cambios, migraciones / migrar, desplegar-api, apps, sembrar-e2e, sentry, e2e / verificar en success) |
| Run de e2e-dev (incluye `recepcion.spec.ts`, no saltado) | mismo run: **143 passed, 3 skipped** (las tres omisiones conocidas desde 2.1); `[dev] e2e/recepcion.spec.ts:74 › relación, recepción por lector y cámara, dañado, sobrante, faltante, acta, correo y aceptación` pasó en 15.5 s; Schemathesis en success |

## Esquema en dev [BLOCKING]

MCP de Supabase, solo dev, solo lectura.

| Comprobación | Resultado |
|---|---|
| `list_migrations` incluye `20261211000000` | sí (`0015_recepcion`, aplicada por migrate.yml) |
| 7 tablas (`relaciones`, `relacion_filas`, `relacion_bultos`, `recepcion_novedades`, `actas_recepcion`, `acta_renglones`, `notificaciones`) con RLS habilitada | sí, las 7 con `relrowsecurity = true` |
| Buckets `evidencias` y `actas` privados | sí (`public = false` en ambos) |
| `app.correos_administradores` existe | sí |

## Correo y aceptación tácita en dev

| Comprobación | Resultado |
|---|---|
| Notificación del acta del e2e en ENVIADA con `proveedor_id` de Resend (sin leer destinatarios) | sí: acta `39bef28b-8738-4a12-ab38-6ac237d5ab01`, notificación ENVIADA en 2026-12-10T01:32:05Z con `proveedor_id` presente; `vence_en` 2026-12-11T01:32:05Z |
| `just recepcion-dev aceptar --ahora <vence_en + 1 min>` deja el acta ACEPTADA_TACITA | sí: `just recepcion-dev aceptar --ahora 2026-12-11T01:33:05Z` → «actas aceptadas: 1»; el acta quedó ACEPTADA_TACITA con `aceptada_en` 2026-12-11T01:33:05Z |

## Sentry de dev

| Comprobación | Resultado |
|---|---|
| Sin errores nuevos de recepción ni de correo tras el despliegue | release registrado por el job `sentry` (success). Como en 2.2, la organización de Sentry no es consultable desde la sesión; sustituto: logs de Railway dev tras el despliegue, `api` (500 líneas) y `worker` (131 líneas, incluye el envío del acta y la aceptación): **0 trazas, 0 excepciones, 0 respuestas 5xx** |

## Compuerta H2 (D-15)

Recepción real con bultos físicos rotulados en la bodega, contra la consola de dev, el 2026-12-10 (plan 19). Preparación
del agente en la tarea 1 (cuenta DIRECTO «Simulacro H2», relación `.csv` sintética de 5 envíos y 8 bultos subida por la
consola como coordinador, rótulos Code128 y guion fuera del repo). Verificación del agente en la tarea 3: spec de compuerta,
consulta de solo lectura de dev (contexto de sistema, transacción `read only`, sin imprimir la conexión) y Resend por id.

| Dato | Valor |
|---|---|
| Relación | `26eb1049-b8cc-4b70-93cf-19bbee38d047`: EN_RECEPCION (esperado: el faltante sigue por recibir) |
| Acta | `1975fecf-6100-489c-be44-6b976680fe3c`, PRINCIPAL: EMITIDA al cerrar, con `huella` y `pdf_sha256` |
| Rol de quien escaneó | no indicado en la respuesta (la hizo el desarrollador del proyecto, que aprueba por LUCG) |
| Iniciales | no indicadas en la respuesta |
| Dispositivo (lector o celular) | lector y celular (cámara) |

| Comprobación | Resultado |
|---|---|
| Renglones del acta por tipo | RECIBIDO 6, DANADO 1, **FALTANTE 1**, **SOBRANTE 4** (los cuatro con el mismo código `…X01`, registrados 17:19:49, 17:23:10, 17:23:21 y 17:24:10 UTC: una sola caja física, ver la observación A) |
| FALTANTE, SOBRANTE y DANADO ≥ 1 | sí; el bulto sin rótulo es el FALTANTE, el rótulo extra es SOBRANTE y el DANADO tiene foto |
| `bash scripts/compuerta-2-3.sh verificar <carpeta privada>` (proyecto `compuerta-dev-2-3`, `COMPUERTA_PASO=verificar`) | **2 passed, 1 skipped** (setup y verificar pasan; preparar se omite por paso): la consola muestra faltantes, sobrantes y dañados ≥ 1; `huella_verificada`, `pdf_listo`, notificación ENVIADA y totales iguales a los renglones. El spec ya pedía sobrantes ≥ 1 (no un número exacto): no hubo que relajarlo |
| Notificación del acta | ENVIADA al primer intento, `proveedor_id` presente, sin `codigo_error`; `enviada_en` 2026-12-10T17:32:23Z, `vence_en` 2026-12-11T17:32:23Z |
| `scripts/correo-dev.sh correo <proveedor_id>` (subcomando nuevo: solo estado y fecha) | `delivered` (creado 2026-12-10 17:32:23 UTC); la persona confirmó además que el correo con el PDF llegó al buzón del simulacro |
| Aceptación tácita | **Método: CLI con reloj inyectado** (no habían pasado 24 h): `just recepcion-dev aceptar --ahora 2026-12-11T17:33:23Z` (= `vence_en` + 1 min) → «actas aceptadas: 1». Consulta de solo lectura: acta **ACEPTADA_TACITA** con `aceptada_en` 2026-12-11T17:33:23Z |

### Observaciones de operación (simulacro)

- **A. Sobrante duplicado y sin confirmación en pantalla.** Tras «Registrar sobrante» el diálogo se cerraba, pero el cuadro
  de resultado seguía mostrando el aviso NO_ENCONTRADO con su botón «Registrar sobrante». La persona creyó que no había
  pasado nada y tocó cuatro veces; cada diálogo trae su propia `Idempotency-Key`, así que quedaron cuatro SOBRANTE de una
  sola caja en el acta (el acta es inmutable: queda así y se explica aquí). Corregido en el plan 19 (`fix(fase-2.3)`): la
  API devuelve el sobrante pendiente del mismo código en la relación en vez de crear otro, y la consola reemplaza el aviso
  por «Sobrante registrado: <código>» sin botón y vuelve a enfocar el campo.
- **B. El daño solo se podía marcar justo después de la lectura.** «Marcar dañado» aparecía solo en el último resultado;
  después de leer otro código, la única salida era «Deshacer» y volver a leer. Corregido en el plan 19: cada lectura
  recibida de «Últimas lecturas» tiene «Marcar dañado» con el mismo diálogo y el código de ese bulto (la API ya aceptaba
  el daño de un bulto recibido de la relación abierta: DANO_REGISTRADO, sin otra recepción).
- Distribución del teclado del lector y lecturas repetidas: sin incidencias reportadas. El correo con el PDF llegó al buzón del simulacro (confirmado por la persona y por Resend: `delivered`). Durante el simulacro la persona preguntó dónde marcar el daño de un bulto ya leído y tocó cuatro veces «Registrar sobrante» porque la pantalla no confirmaba: ambos arreglados (`237b674`, `be5fbf1`).

## Cobertura de decisiones (D-01..D-16)

Planes y pruebas tomados de los SUMMARY 01 a 21. Las pruebas de la API viven en `apps/api/tests/` (`recepcion/`,
`envios/`, `conectores/imile/`, `cuentas/` y la raíz); las de la consola junto a cada pantalla de `apps/web/src/consola/`;
los e2e en `e2e/`. Suite local completa en «Suite local»; e2e de dev en «Ciclo 1 en dev» (y «Ciclo 2 en dev», pendiente).

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 Relación solo por archivo desde la consola (202 + worker, original en Storage privado, `Idempotency-Key`, reporte por fila; `RELACION_IMPORTADA`) | 05, 09, 14, 15 | `test_plantilla.py`, `test_fixtures_recepcion.py`, `test_relaciones.py`, `test_api_relaciones.py`, `test_worker.py`, `Relaciones.test.tsx`, `Relacion.test.tsx`, `e2e/recepcion.spec.ts` | ADR-024; e2e local y dev (ciclo 1: 143 passed); compuerta H2 con relación `.csv` subida por la consola; ME-02 corregido (`60c25a7`): un archivo a medias deja la relación ABIERTA |
| D-02 IMILE sin cambios (su llegada sigue siendo su recepción) | 07, 09 | `cuentas/test_conector.py` (`usa_conector`), `test_api_relaciones.py` (409 `CUENTA_CON_CONECTOR` antes de Storage), suite de `conectores/imile` | cobertura IMILE 99 %; `/relaciones/cuentas` excluye cuentas IMILE |
| D-03 Caso «IMILE_LLEGADA sobre GUIA_CREADA» cerrado: relaciones rechazan cuentas IMILE; la regla del conector queda como defensa | 02, 09 | `conectores/imile/test_servicio.py::test_llegada_sobre_envio_de_relacion_en_guia_creada_queda_en_conflicto_d03`, `envios/test_derivacion.py::test_llegada_imile_sobre_guia_creada_sigue_en_conflicto` | nota de recepción en `docs/dominio/transiciones.md`; pendiente retirado de `STATE.md` (plan 20) |
| D-04 Entidad `app.relaciones` con `cuenta_id` + RLS, estados de catálogo estable | 01 | `test_migracion_0015.py`, `test_rls.py`, `test_rls_completa.py` | migración 0015 en dev: 7 tablas con RLS («Esquema en dev») |
| D-05 Identificación de bultos: código propio o referencia (un bulto pendiente por lectura), sintético `ref#i`, sin reetiquetar | 05, 11 | `test_plantilla.py`, `test_lecturas.py`, `test_api_lecturas.py` | ME-01 y ME-06 (códigos repetidos, lectura por referencia con bultos de código propio) pasan a la fase 2.3.1 |
| D-06 Recepción en la consola web con lector (teclado) y cámara | 15, 17, 21 | `Recepcion.test.tsx`, `lib/escaner.test.ts` (paridad con la PWA), `rutas.test.ts`, `Marco.test.tsx`, `e2e/recepcion.spec.ts` (lector y cámara falsa) | compuerta H2 con lector y celular; zxing-wasm 1.3.5 local (`c88f5d9`) |
| D-07 Sesión por relación; `RECEPCION_ESCANEO` por bulto al instante, idempotente, con permiso; lectura de otra relación abierta | 11, 15 | `test_lecturas.py`, `test_api_lecturas.py`, `test_concurrencia.py`, `test_permisos_rutas.py`, `Recepcion.test.tsx` | HI-01 corregido (`86b5030`, `8ec9af8`): reintentar una lectura con otra hora del dispositivo es la misma lectura |
| D-08 Sobrante como renglón del acta, sin crear envío | 11, 12, 19 | `test_novedades.py`, `test_api_lecturas.py`, `test_actas.py` | compuerta H2: SOBRANTE en el acta; ME-05 (`ff9d99c`, 409 `CODIGO_ESPERADO`) y observación A (`be5fbf1`, un sobrante por código) corregidos |
| D-09 Daño con causa, foto obligatoria en Storage privado y origen; `DIFERENCIA_RECEPCION` | 04, 11, 15, 19 | `test_storage.py`, `test_novedades.py`, `test_lecturas.py`, `Recepcion.test.tsx` | compuerta H2: DANADO 1 con foto (URL firmada de 300 s); HI-03 (`d82459f`) y observación B (`237b674`) corregidos |
| D-10 Bultos no escaneados siguen por recibir; el acta los lista como faltantes; complementaria si llegan después | 02, 12 | `envios/test_derivacion.py`, `test_estados_vs_doc.py`, `test_actas.py` | compuerta H2: FALTANTE 1 con la relación EN_RECEPCION; sin estados ni filas nuevas en la matriz (`dominio_check` OK: 21 estados, 51 transiciones) |
| D-11 Cierre con `RECEPCION_CERRADA`; actas principal y complementarias inmutables con huella | 01, 02, 08, 12, 13 | `test_migracion_0015.py` (trigger de congelado), `test_pdf.py`, `test_actas.py`, `test_procesar_acta.py`, `test_api_actas.py` | ADR-024; acta del simulacro con `huella` y `pdf_sha256`, `huella_verificada` en la consola; ME-04 (`e49ce01`, `199dd7a`, 0017) y ME-07 (`dafee9b`) corregidos |
| D-12 Aceptación tácita a las 24 h desde la notificación enviada, periódico con `ahora` inyectable; objeción por el coordinador | 12, 13, 16 | `test_aceptacion.py`, `recepcion/test_worker.py`, `test_cli.py`, `Acta.test.tsx` | dev: ACEPTADA_TACITA en el e2e del ciclo 1 y en el simulacro (`just recepcion-dev aceptar --ahora`); se repite en el ciclo 2 sobre un acta creada después de 0016 |
| D-13 Correo transaccional con el PDF; destinatarios de la cuenta con respaldo en administradores; tabla de notificaciones con reintentos | 04, 06, 07, 10, 13, 18 | `test_correo.py`, `test_notificaciones.py`, `cuentas/test_api_cuentas.py`, `Cuenta.test.tsx` | ADR-025; dominio de envío verified en Resend; correo del simulacro `delivered`; HI-02 (`021cc88`, `8835fd2`, 0016) corregido |
| D-14 La primera `RECEPCION_ESCANEO` fija `fecha_limite` con el contrato vigente | 02, 11 | `test_plazo.py`, `envios/test_derivacion.py`, `envios/test_propiedades.py` | ME-03 (hora del servidor en lugar de la del dispositivo) pasa a la fase 2.3.1 |
| D-15 Compuerta H2: simulacro real en dev con faltante, sobrante y daño, acta, correo y aceptación tácita; runbook de prod | 18, 19 | `e2e/compuerta-2-3.spec.ts` (2 passed, 1 skipped por paso) | sección «Compuerta H2»; `docs/runbooks/primera-recepcion.md` |
| D-16 R33 fuera de 2.3 (fase 5.4) | 03 | — (documentación) | `REQUIREMENTS.md` (R33 → 5.4) y `ROADMAP.md` (H5) desde `6200d39` |

## Decisiones de arquitectura

- **ADR-024** (`docs/adr/ADR-024-relacion-acta-y-aceptacion-tacita.md`): relación de llegada por archivo, acta de
  recepción congelada con huella (patrón ADR-018), actas complementarias y aceptación tácita a 24 h corridas desde el
  envío efectivo de la notificación.
- **ADR-025** (`docs/adr/ADR-025-correo-transaccional.md`): correo transaccional por la API HTTP de Resend con httpx,
  `Idempotency-Key` por notificación, transporte en memoria en pruebas y CI, desactivado por omisión.

## Supuestos adoptados (por confirmar con LUCG)

| Supuesto | Dónde vive | Área |
|---|---|---|
| A1 24 h corridas (no hábiles) desde la notificación enviada | ADR-024, `actas.py` | gerencia |
| A2 «Efectivamente enviada» = aceptada por el proveedor (no entregada); el rebote no detiene el plazo hasta los webhooks de rebote | ADR-025, `notificaciones.py` | gerencia |
| A3 `CORREO_RESPONDER_A` apunta a un buzón que LUCG lee (el dominio de envío no tiene MX de entrada) | `docs/runbooks/despliegue.md` | coordinación |
| A5 Custodia ALIADO se conserva para `RELACION_IMPORTADA` de cuentas DIRECTO | ADR-024, `transiciones.md` | coordinación |
| A6 Deshacer una lectura = CORRECCION hecha por el coordinador | `permisos.md`, `lecturas.py` | bodega |
| A7 CSV con BOM y `;` de Excel es-CO | `plantilla.py`, plantilla de relación | coordinación |
| A8 Lectores HID con distribución de teclado compatible (sin incidencias en el simulacro) | `Recepcion.tsx` | bodega |
| A11 Código sintético de bulto `{referencia}#{i}` cuando la fila no trae códigos | `plantilla.py` | bodega |

## Revisión de código y seguridad

**REVIEW** (`02.3-REVIEW.md`, revisión profunda de 40 archivos): 18 hallazgos (3 high, 7 medium, 8 low; ninguno
crítico, sin fugas entre cuentas ni huecos de RLS). Estado:

| Hallazgo | Estado | Commit |
|---|---|---|
| HI-01 Reintento de lectura siempre 422 (idempotencia) | Corregido | `86b5030`, `8ec9af8` |
| HI-02 Correo enviado que queda FALLIDA y nunca arranca las 24 h | Corregido (migración 0016) | `021cc88`, `8835fd2` |
| HI-03 El acta marcaba DANADO un daño deshecho | Corregido | `d82459f` |
| ME-02 Relación FALLIDA con envíos huérfanos | Corregido | `60c25a7` |
| ME-04 Errores 4xx de Storage reintentados sin fin; PDF de más de 5 MB | Corregido (migración 0017) | `e49ce01`, `199dd7a` |
| ME-05 El navegador decidía el sobrante | Corregido | `ff9d99c` |
| ME-07 `RECEPCION_CERRADA` perdida sin permiso | Corregido | `dafee9b` |
| ME-01 Lectura por referencia con bultos de código propio | **Fase 2.3.1** (decisión del desarrollador del 2026-12-10) | — |
| ME-03 `fecha_limite` con la hora del dispositivo | **Fase 2.3.1** (decisión del desarrollador del 2026-12-10) | — |
| ME-06 Códigos de bulto repetidos por cuenta (AMBIGUO) | **Fase 2.3.1** (decisión del desarrollador del 2026-12-10) | — |
| LO-01 Trigger del acta sin set-once de objeción, resolución y `aceptada_en` | Diferido: requiere migración y pruebas propias | — |
| LO-02 Observación libre del daño en el payload inmutable | Diferido: cambia el esquema y el contenido del evento | — |
| LO-03 Dar por cerrada una relación sin acta | Diferido: reinterpreta D-11 | — |
| LO-04 Misma relación con otra fecha anunciada: 422 por 7 días | Diferido: corregir la fecha anunciada pide un flujo propio | — |
| LO-05 Diálogos de objeción y daño reusan la clave tras editar | Diferido: regenerar la clave tras un 4xx no es de una línea | — |
| LO-06 `window.open` tras un `await` bloqueado en Safari/iOS | Diferido: cambia el flujo de dos pantallas | — |
| LO-07 Catálogos de causa y origen de daño fijos en el navegador | Diferido: endpoint de catálogos en una fase posterior | — |
| LO-08 Reencolado sin límite de notificaciones sin PDF o sin transporte | Diferido: no es de una línea; el caso sin PDF lo cubre `reconciliar_actas` | — |

**SECURITY** (`02.3-SECURITY.md`, auditado sobre `136b27b`): 89/89 amenazas cerradas (84 `mitigate`, 5 `accept` con su
registro de riesgos aceptados AR-2.3-01..05), 0 abiertas; 4 banderas no registradas documentadas como residuales.

**VERIFICATION** (`02.3-VERIFICATION.md`): `human_needed`, 4/5 criterios verificados en `136b27b` (el 4 espera el e2e de
dev del ciclo 2). Sus ítems humanos quedaron resueltos:
- Datos del simulacro completados en `1c65e10` (dispositivo: lector y celular; rol e iniciales no indicados por la
  persona, que es el desarrollador que aprueba por LUCG; sin incidencias del teclado del lector ni de lecturas repetidas).
- Las tres decisiones de dominio (ME-01, ME-03, ME-06) se tomaron el 2026-12-10: las tres van a la fase 2.3.1, que se
  hace antes de la primera recepción real en prod.

## Requisitos

R31 Complete (2.3, este archivo), con endurecimiento en 2.3.1. R30 sigue Pending: la parte «por archivo» quedó cumplida en
2.3; faltan captura rápida y etiqueta LUCG (2.4) y API y portal (5.2). R33 pasa a la fase 5.4 (D-16).

## Ciclo 2 en dev

**Ciclo COMPLETO, no de solo documentación (ADR-017 no aplica):** lleva código, las migraciones 0016
(`notificaciones.primer_intento_en`) y 0017 (bucket `actas` a 50 MiB), las correcciones de la revisión (HI-01..03,
ME-02/04/05/07) y los arreglos del simulacro (`237b674`, `be5fbf1`). Debe correr api, web, e2e-preview, migraciones,
despliegue de API y worker y e2e-dev con `recepcion.spec.ts`. La aceptación tácita se vuelve a comprobar sobre un acta
creada **después** de aplicar 0016 (con `primer_intento_en` fijado).

| Evidencia | Valor |
|---|---|
| PR | intento 1: https://github.com/gerentelucglogistics-ctrl/LUCG/pull/72 (CI verde y fusionado, pero e2e-dev falló: el selector `Marcar dañado` del e2e quedó ambiguo al agregar el botón en «Últimas lecturas»; arreglado en el e2e con `exact: true`). Intento 2: https://github.com/gerentelucglogistics-ctrl/LUCG/pull/73, fusionado por lucglogisticsbot |
| SHA de fusión | `6740c12ceaa5b81cceef91d17eaf8ce25c2a4c5f` (release de Sentry) |
| Run de CI | PR #73: cambios, guardia, api, web, e2e-preview y visual-sitio en success |
| Run de deploy-dev (migraciones 0016 y 0017, API, worker, web) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48632655316 (cambios, migraciones / migrar, apps, desplegar-api, sembrar-e2e, sentry y e2e / verificar en success) |
| e2e-dev (`recepcion.spec.ts`, no saltado) | **143 passed, 3 skipped** (las tres omisiones conocidas); `[dev] recepcion.spec.ts:74` pasó en 15.0 s |
| `list_migrations` de dev incluye 0016 y 0017 | sí (`0016_notificaciones_primer_intento`, `0017_bucket_actas_50mb`); bucket `actas` privado con límite 52428800 bytes |
| Aceptación tácita sobre un acta creada después de 0016 (`just recepcion-dev aceptar --ahora <vence_en + 1 min>`) | acta del e2e `48f8313b-8631-4c62-9115-260cc7c38c96`: notificación ENVIADA con `proveedor_id` y `primer_intento_en`; `aceptar --ahora 2026-12-11T19:57:13Z` → «actas aceptadas: 1», ACEPTADA_TACITA con `aceptada_en` 2026-12-11T19:57:13Z |
| Sentry o logs de Railway dev sin errores nuevos | release registrado (job `sentry` en success); logs de Railway dev tras el despliegue: `api` 500 líneas y `worker` 101 líneas, **0 trazas, 0 excepciones, 0 respuestas 5xx** |

## Después de aprobar prod (jaras97)

El agente no aprueba el entorno prod ni toca datos, secretos ni variables de prod (regla 9).
- Las migraciones 0015, 0016 y 0017 las aplica `deploy-prod.yml` en su job de migraciones.
- jaras97 carga en Railway › entorno `prod` › servicio `worker` las variables `CORREO_PROVEEDOR`, `RESEND_API_KEY`
  (clave nueva de prod con permiso Sending access, nunca la de dev), `CORREO_REMITENTE` y `CORREO_RESPONDER_A`
  (valores en `docs/runbooks/despliegue.md`). Sin ellas, `CORREO_PROVEEDOR` queda desactivado por omisión y las actas
  quedan EMITIDA sin plazo en lugar de fallar.
- Antes de la primera recepción real en prod: la fase 2.3.1 y `docs/runbooks/primera-recepcion.md`.

### Verificación de solo lectura del agente

Sin MCP ni credenciales de prod, después de la aprobación: `gh run list --workflow deploy-prod.yml` para ubicar el run
aprobado y `gh run view <id> --log` para confirmar «Applying migration» de 0015, 0016 y 0017 y los jobs en success.

## Promoción

`just promover-prod "Fase 2.3: Relación de llegada, recepción y acta"` con el ciclo 2 en verde. El agente no aprueba ni
dispara prod, no usa `gh pr merge` a mano ni hace push a `main`.

| Evidencia | Valor |
|---|---|
| PR de promoción dev → main | lo abre `just promover-prod` después del ciclo de docs; su URL queda en STATE.md |
| `deploy-prod.yml` (espera la aprobación de jaras97) | se dispara al fusionar el PR de promoción; espera la aprobación de jaras97 en el entorno `prod` |

## Pendientes

1. Ciclo 2 y promoción (secciones anteriores): orquestador; luego la aprobación de prod por jaras97 y la carga de las
   variables `CORREO_*` del worker de prod.
2. Fase 2.3.1 (ME-01, ME-03, ME-06) antes de la primera recepción real en prod.
3. Confirmación de LUCG de los supuestos A1, A2, A3, A5, A6, A7, A8 y A11.
4. Diferidos LO-01..LO-08 de `02.3-REVIEW.md`; webhooks de rebote de Resend en una fase futura.
