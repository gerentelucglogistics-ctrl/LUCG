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

## Ciclo 1 en dev (pendiente: orquestador)

`just cierre-fase` desde el checkout principal.

| Evidencia | Valor |
|---|---|
| PR | pendiente: orquestador |
| Fusionado por | pendiente: orquestador |
| SHA de fusión | pendiente: orquestador |
| Run de CI | pendiente: orquestador |
| Run de deploy-dev (migración, API, worker, web) | pendiente: orquestador |
| Run de e2e-dev (incluye `recepcion.spec.ts`, no saltado) | pendiente: orquestador |

## Esquema en dev [BLOCKING] (pendiente: orquestador)

MCP de Supabase, solo dev, solo lectura.

| Comprobación | Resultado |
|---|---|
| `list_migrations` incluye `20261211000000` | pendiente: orquestador |
| 7 tablas (`relaciones`, `relacion_filas`, `relacion_bultos`, `recepcion_novedades`, `actas_recepcion`, `acta_renglones`, `notificaciones`) con RLS habilitada | pendiente: orquestador |
| Buckets `evidencias` y `actas` privados | pendiente: orquestador |
| `app.correos_administradores` existe | pendiente: orquestador |

## Correo y aceptación tácita en dev (pendiente: orquestador)

| Comprobación | Resultado |
|---|---|
| Notificación del acta del e2e en ENVIADA con `proveedor_id` de Resend (sin leer destinatarios) | pendiente: orquestador |
| `just recepcion-dev aceptar --ahora <vence_en + 1 min>` deja el acta ACEPTADA_TACITA | pendiente: orquestador |

## Sentry de dev (pendiente: orquestador)

| Comprobación | Resultado |
|---|---|
| Sin errores nuevos de recepción ni de correo tras el despliegue | pendiente: orquestador |
