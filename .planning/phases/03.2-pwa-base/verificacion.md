# Verificación — Fase 3.2 PWA base (instalación, sesión por dispositivo, descarga de ruta, cola local)

**Fecha:** 2026-12-16 (UTC) · **Rama:** `fase/03.2-pwa-base` · **Requisitos:** R41, R43

Nada contra prod ni `main` desde el agente: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main`, sin
`cli_custodia sembrar` / `custodia-dev sembrar` en dev. El MCP de Supabase (solo `select`) y `scripts/railway-dev.sh`
apuntan solo a dev. En este archivo solo hay ids técnicos, conteos, estados y enlaces: ningún correo, token, clave ni
nombre de persona.

## Suite local (antes del ciclo 1)

Base local reiniciada desde cero, sin leer ningún `.env`: variables de la pila local y usuarios de e2e desechables solo
locales en un archivo del scratchpad de la sesión. Planes 01–18 y 21 más las correcciones de la revisión
(`03.2-REVIEW.md`: CR-01, WR-01..05) en la rama, HEAD `f7a51dc` (y `b0d4328`, ver abajo).

| Comando | Resultado |
|---|---|
| `just db-reset` | exit 0; aplica `20261217000000_0022_dispositivos.sql` sobre base limpia (22 migraciones locales) |
| `just sembrar-local`, `just sembrar-local-repartidor`, `-2`, `-3`, `-4` | exit 0 los cinco (administrador y repartidores '', 2, 3 y 4) |
| `just test` (API) | **5285 passed**, 0 failed (381 s); cobertura global 99,16 % (12252 sentencias, 103 sin cubrir; umbral 70 %) |
| cobertura `app/modules/envios` | 2199 / 8: 99 % (umbral 90 %) |
| cobertura `app/modules/conectores/imile` | 1456 / 4: 99 % |
| cobertura `app/modules/liquidacion` | 1531 / 13: 99 % |
| cobertura `app/modules/recepcion` | 1997 / 45: 98 % |
| cobertura `app/modules/etiquetas` | 273 / 2: 99 % |
| cobertura `app/modules/bodega` | 482 / 0: 100 % |
| cobertura `app/modules/inventario` | 580 / 1: 99 % |
| cobertura `app/modules/vehiculos` | 397 / 1: 99 % |
| cobertura `app/modules/hojas_ruta` | 920 / 6: 99 % |
| cobertura `app/modules/dispositivos` (umbral nuevo de la fase) | 258 / 0: **100 %** (umbral 90 %) |
| cobertura `app/modules/sync` (umbral nuevo de la fase) | 197 / 0: **100 %** (umbral 90 %) |
| cobertura `app/core/auth.py` + `app/core/permisos.py` | 81 / 1: 99 % |
| `pnpm test` (dentro de `just test`) | web **613 passed** (46 archivos), ui **84** (8), driver **243** (25); exit 0 |
| `just lint` (`ruff check`, `ruff format --check`, `mypy app`, `pnpm lint`, `pnpm typecheck`) | exit 0; mypy sin errores (169 archivos); 388 archivos formateados |
| `python3 -I scripts/tests/dominio_check.py` | OK (21 estados, 51 transiciones, 32 eventos) |
| `python3 -I scripts/glosario.py --check` | OK |
| `bash scripts/tests/sin-prototipo.test.sh` | OK (driver de prod sin prototipos) |
| `playwright test e2e/bodega.spec.ts e2e/rutas.spec.ts --project=local` | **9 passed** (setup, 4 de bodega, 4 de rutas) |
| `playwright test --project=local-driver` | **8 passed, 1 skipped** (driver-offline, driver-hoja y driver-sin-red 1–5 y 7; el 6 es solo WebKit, saltado por diseño) |
| `playwright test --project=local-driver-webkit` | **7 passed** (driver-sin-red 1–7) |

Corrección antes del ciclo (regresión hallada por esta compuerta): el primer `playwright test --project=local-driver`
falló con «test file driver-sin-red.spec.ts should not import test file driver-sin-red-datos.ts»: la expresión
`/driver-sin-red/` de `testMatch` también casaba con el archivo de datos. En el plan 18 no se vio porque se corrió con el
spec como filtro; `pnpm e2e:dev` corre los proyectos completos, así que e2e-dev habría fallado. Commit `b0d4328`
(`fix(fase-3.2): ...`) ancla la expresión a `driver-sin-red\.spec` en `local-driver`, `local-driver-webkit`,
`dev-driver` y `dev-driver-webkit`; después los tres comandos de e2e pasaron como se anota arriba. Las correcciones de la
revisión (CR-01, WR-01..05) no rompieron nada.

Pila local: API en :8010, worker, consola con `vite` en :5173 y driver con `vite build` + `vite preview` en :5174, desde
el checkout principal; detenida al terminar.

## Ciclo 1 en dev

`just cierre-fase` desde el checkout principal (primer intento, exit 0). Después se recreó la rama
`fase/03.2-pwa-base` desde `origin/dev` (`1c9c10a`); la fusión borró la rama remota y el `dev` local quedó igual a
`origin/dev`.

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/93 |
| Fusionado por | lucglogisticsbot (`scripts/fusionar-dev.sh` vía `just cierre-fase`), 2026-12-16 |
| SHA de fusión | `1c9c10ad9947370ffda2861121cb3e625336b3bf` (release de Sentry) |
| Run de CI | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/49911775620 (success: cambios, guardia, api con los umbrales de `dispositivos` y `sync`, web, visual-sitio, e2e-preview) |
| Vistas previas de Vercel del PR | `lucg`, `lucg-web` y `lucg-driver`: pass |
| Run de deploy-dev (migración 0022, API, worker, web, driver) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/49917296162 (cambios, migraciones / migrar, desplegar-api, apps, sembrar-e2e, sentry, e2e / verificar: todos success) |
| `sembrar-e2e` | «Repartidor e2e 3 (Chromium)» y «Repartidor e2e 4 (WebKit)» en success, ninguno saltado (también el repartidor 1, el 2, los del simulacro 3.1 y las cuentas A y B); solo se saltaron los avisos de secretos faltantes |
| Run de e2e-dev | mismo run (job `e2e / verificar`, id 153848006897): **128 passed, 4 skipped** (las tres omisiones conocidas de `login`, `rls-externos` y `consola-imile`, más el escenario 6 de driver-sin-red en `dev-driver`, que es solo WebKit); humo y contrato de API (Schemathesis) en success |
| `dev` (consola) | `bodega.spec.ts` y `rutas.spec.ts`: 8 de 8 passed |

### Driver en dev (`dev-driver`, Chromium / Pixel 7, repartidor 3)

| Spec | Resultado |
|---|---|
| `driver-offline.spec.ts:11` manifest instalable y abre sin red | passed (2.4 s) |
| `driver-hoja.spec.ts:75` A recibe y B recibe de A por transferencia | passed (15.2 s) |
| `driver-sin-red.spec.ts:60` 1. 2 bultos sin red suben una sola vez (API y consola) | passed (13.8 s) |
| `driver-sin-red.spec.ts:103` 2. sobrevive al cierre de la app | passed (9.5 s) |
| `driver-sin-red.spec.ts:129` 3. reenvío idempotente | passed (10.4 s) |
| `driver-sin-red.spec.ts:182` 4. teléfono revocado con un pendiente | passed (12.3 s) |
| `driver-sin-red.spec.ts:213` 5. código fuera de ruta no se encola | passed (14.5 s) |
| `driver-sin-red.spec.ts:229` 6. iPhone sin instalar | saltado por diseño (solo WebKit) |
| `driver-sin-red.spec.ts:244` 7. token vencido sin red | passed (9.4 s) |

### Driver en dev (`dev-driver-webkit`, WebKit / iPhone 15, repartidor 4)

| Spec | Resultado |
|---|---|
| `driver-sin-red.spec.ts:60` escenario 1 | passed (12.8 s) |
| `driver-sin-red.spec.ts:103` escenario 2 | passed (11.8 s) |
| `driver-sin-red.spec.ts:129` escenario 3 | passed (11.2 s) |
| `driver-sin-red.spec.ts:182` escenario 4 | passed (13.6 s) |
| `driver-sin-red.spec.ts:213` escenario 5 | passed (15.6 s) |
| `driver-sin-red.spec.ts:229` escenario 6 «Instala la app para trabajar» | passed (1.1 s) |
| `driver-sin-red.spec.ts:244` escenario 7 | passed (9.2 s) |

Compuerta sin red (D-19) en verde en dev en los dos motores, sin pruebas saltadas fuera del escenario 6 en Chromium.

## Esquema en dev [BLOCKING]

MCP de Supabase, solo dev, solo lectura (`list_migrations` y un `select`), después de la migración.

| Comprobación | Resultado |
|---|---|
| `list_migrations` incluye `20261217000000` | sí (`0022_dispositivos`, aplicada por migrate.yml; última de 22) |
| `pg_class.relrowsecurity` de `app.dispositivos_repartidor` | `true` |
| `pg_indexes` (esquema `app`) | `dispositivos_un_activo` y `dispositivos_sesion` existen |
| `pg_constraint` | `dispositivos_revocacion` existe |
| `pg_trigger` | `t_dispositivos_transiciones` existe |

## Prueba de campo retirada (D-21)

`curl -s -o /dev/null -w "%{http_code}"` contra la API de dev (variable `API_URL_DEV` del repo):
`GET /api/v1/prueba-campo/ruta` → **404**; control `GET /openapi.json` → 200.

## Re-derivación (regla 3)

`just custodia-dev comparar` (toda la base de dev, solo lectura):

| Momento | Resultado |
|---|---|
| Tras la migración, durante e2e-dev | revisados: 1946, iguales: 1946, **distintos: 0** |
| Después de e2e-dev (con los eventos que subió la compuerta) | revisados: 1949, iguales: 1949, **distintos: 0** |

## Sentry de dev

| Comprobación | Resultado |
|---|---|
| Sin errores nuevos de dispositivos, sync, hojas_ruta ni driver tras el despliegue | release `1c9c10a` registrado por el job `sentry` (success). Como en fases anteriores, la organización de Sentry no es consultable desde la sesión (sin `sentry-cli` ni MCP de Sentry autenticado); sustituto: logs de Railway dev (`scripts/railway-dev.sh logs`) tras el despliegue y e2e-dev: `api` 1312 líneas (212 peticiones a `/dispositivos`, `/sync`, `/hojas…` y `/repartidor…`; códigos 200, 201, 202, 401, 403, 404, 409 y 422) y `worker` 194 líneas: **0 trazas, 0 excepciones, 0 respuestas 5xx** |

## Verificaciones manuales (D-19, no bloquean la fase)

Lista guiada (`/lista-guiada`, solo en el driver de dev) y prueba con Android e iPhone reales (app instalada, modo avión):
verificación manual que no bloquea la fase (VALIDATION §Verificaciones solo manuales). Quedan para el usuario y la
prueba de campo de 3.5.
