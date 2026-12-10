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
