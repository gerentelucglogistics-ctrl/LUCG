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

## Revisión de código

`03.2-REVIEW.md` (gsd-code-reviewer, 2026-12-16): **11 hallazgos** (1 crítico, 6 advertencias, 4 informativos). Las
correcciones de CR-01 y WR-01..WR-05 se aplicaron **antes del ciclo 1**, así que toda la evidencia de dev de arriba
(e2e-dev, compuerta sin red en los dos motores, `comparar`) ya es del código revisado. WR-06 queda diferido a 3.3.

| Hallazgo | Estado | Commit |
|---|---|---|
| CR-01 (teléfono compartido: el segundo usuario no podía salir y la cola del primero no subía) | corregido | `3b3d161` |
| WR-01 (corte de revocación con el reloj del teléfono) | corregido: rechaza la custodia de un bulto ASIGNADO después de `revocado_en` y busca el duplicado antes del corte; **decisión: sin tolerancia de 10 min (`MARGEN_HORA`) en el corte**, porque ampliaría la ventana para forjar horas; ADR-030 enmendado | `9cc86ee` |
| WR-02 (bulto rechazado quedaba «recibido (pendiente)») | corregido | `4166924` |
| WR-03 (pantalla de teléfono desactivado sin rechazos ni borrado, D-09) | corregido | `611cb23` |
| WR-04 (reinicio por cambio de usuario incompleto) | corregido | `39be3d6` |
| WR-05 (lote entero rechazado por cualquier 4xx) | corregido: un error de lote que no es de teléfono ni de idempotencia devuelve los ítems a pendiente y **se reintenta sin límite** en cada disparo (vigilar en Sentry) | `02cb206` |
| WR-06 (`hora_dispositivo_descartada` sin consumidor) | diferido a 3.3 (nota en STATE) | — |
| IN-01..IN-04 (checks de la 0022 y grant sobrante; reenvío del registro y metadatos; rechazados vistos que no se borran; `meta.persistente` tras salir) | diferidos, informativos (nota en STATE) | — |

Nota adicional de la verificación: `borrarDatosLocales` reinicia el contador `seq` de la cola aunque su comentario dice
que lo conserva; hoy no cambia nada (solo hay un tipo de evento), pero hay que revisarlo antes de los tipos de evento de
3.3 y 3.4 en que el orden importa.

## Verificación de la fase

`03.2-VERIFICATION.md` (gsd-verifier): **status `human_needed`**, 5/5 criterios de éxito del ROADMAP y 21/21 decisiones,
sin brechas. Aprobada por el usuario el 2026-12-16. Puntos humanos en `03.2-HUMAN-UAT.md` (los tres **pendientes**,
manuales, no bloquean la fase por D-19): 1. Android real sin señal; 2. iPhone real (instalación obligatoria y sin
señal); 3. lista guiada `/lista-guiada` en dev.

## Cobertura de decisiones

Pruebas de API corridas desde `apps/api` sobre la base local; los números entre paréntesis son las pruebas seleccionadas
en la re-corrida del plan 20 (2026-12-16, todas exit 0; detalle en `03.2-VALIDATION.md`). Driver: 243 pruebas en 25
archivos; consola: 613 en 46.

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 un teléfono activo, el nuevo reemplaza | 03, 06, 07, 13 | `tests/dispositivos/test_registro.py` (23), `test_dependencia.py` (24), `test_migracion_0022.py` (índice `dispositivos_un_activo`); driver `dispositivo/dispositivo.test.tsx`, `lib.test.ts` (cabecera `X-Dispositivo-Id`, plan 21) | dev: `dispositivos_un_activo` y `dispositivos_sesion` en `pg_indexes`; e2e-dev registra el teléfono de los repartidores 3 y 4 |
| D-02 el coordinador revoca, la cola pendiente sube | 06, 08, 10, 12, 13, 18 | `test_revocar.py` + `test_permisos_rutas.py` (189), `tests/sync/test_revocado.py` (6); consola `Repartidores` (vitest); driver `cola/sync.test.ts`, `dispositivo.test.tsx` | compuerta escenario 4 (teléfono revocado con un pendiente) passed en `dev-driver` y `dev-driver-webkit` |
| D-03 sesión larga, sin ingreso diario | 02, 18, 21 | driver `sesion/sesion.test.tsx` (estado `sin-red`) | compuerta escenario 7 (token vencido sin red) passed en los dos motores en dev |
| D-04 no se sale con pendientes | 14 | driver `sesion/Salir.test.tsx`, `cola/contadores.test.ts` (`deOtroUsuario`) | CR-01 corregido (`3b3d161`) |
| D-05 autorización lista, obligatoria al publicarse | 06, 13 | `test_autorizacion.py` (5: 409 `AUTORIZACION_REQUERIDA` solo con versión publicada); driver `legal/textos.test.ts`, `dispositivo.test.tsx` | texto en borrador, no bloquea; casilla única pendiente del abogado (STATE) |
| D-06 datos mínimos en la descarga | 05, 07 | `tests/hojas_ruta/test_descarga.py` (7), `test_api_descarga.py` | solo al teléfono activo (`TelefonoActivoDep`); `docs/legal/impacto-por-fase.md` (3.2) |
| D-07 descarga al abrir y «Actualizar» | 12, 16 | driver `cola/disparadores.test.ts`, `hoja/MiHoja.test.tsx` (`cicloCompleto`) | e2e-dev `driver-hoja.spec.ts` y compuerta en dev bajan la ruta al abrir |
| D-08 el servidor reemplaza y avisa | 11, 16 | driver `cola/ruta.test.ts` (`meta.cambios_ruta`), `MiHoja.test.tsx` | aviso de cambios en «Mi hoja» |
| D-09 borrado local sin pendientes | 11, 13, 14 | driver `cola/ruta.test.ts` (`borrarFechas`, `borrarDatosLocales`), `Salir.test.tsx` | WR-03 corregido (`611cb23`): la pantalla de revocado también borra la ruta |
| D-10 Google Maps, llamada y WhatsApp | 05, 14 | `tests/hojas_ruta/test_contacto.py` (21); driver `hoja/Paradas.test.tsx` | punto 1 de `03.2-HUMAN-UAT.md` (intents reales, pendiente) |
| D-11 paradas por zona y municipio, sin orden | 14 | driver `Paradas.test.tsx` (`agruparParadas`) | sin optimización de recorrido (PR-11) |
| D-12 sin red solo la recepción por escaneo | 05, 11, 16, 18 | `test_lecturas_paridad.py` (5); driver `cola/lecturas.test.ts`, `cola/eventos.test.ts`, `MiHoja.test.tsx` | compuerta escenarios 1 y 2 (2 bultos sin red suben una vez; sobrevive al cierre) passed en dev en los dos motores |
| D-13 lote genérico y el servidor resuelve la hoja | 08, 11, 12, 18 | `tests/sync/test_lote.py` (18), `test_custodia.py` (19); driver `cola/sync.test.ts` | compuerta escenario 3 (reenvío idempotente) passed; `custodia-dev comparar` 1949/1949 iguales |
| D-14 «No se pudo subir» | 08, 12, 14 | driver `hoja/NoSePudoSubir.test.tsx`, `cola/sync.test.ts` (rechazo por ítem) | WR-02 y WR-05 corregidos (`4166924`, `02cb206`) |
| D-15 hora del teléfono + hora del servidor | 04, 08, 10 | `tests/sync/test_hora.py` + `tests/envios -k anotaciones` (18), `test_servidor_sin_conflicto.py` (6) | marca en `_servidor` y la consola muestra la marca (plan 10); WR-06 diferido a 3.3 |
| D-16 código fuera de ruta avisa y no encola | 05, 16, 18 | driver `cola/lecturas.test.ts`, `MiHoja.test.tsx` | compuerta escenario 5 passed en dev en los dos motores |
| D-17 disparadores y contador, alerta a las 2 h | 12, 16 | driver `cola/disparadores.test.ts`, `cola/contadores.test.ts` (`alertaDosHoras`) | contador «N por subir» / «Todo subido» visible en la compuerta |
| D-18 instalación guiada, obligatoria en iPhone | 13, 18 | driver `instalacion/Instalar.test.tsx`; e2e `driver-offline.spec.ts` | compuerta escenario 6 «Instala la app para trabajar» passed en `dev-driver-webkit`; punto 2 de `03.2-HUMAN-UAT.md` pendiente |
| D-19 compuerta automática; teléfonos reales al final de H3 | 17, 18, 19 | `e2e/driver-sin-red.spec.ts` en `local-driver`, `local-driver-webkit`, `dev-driver`, `dev-driver-webkit` | dev: 7/7 WebKit y 6/6 Chromium (el 6 es solo WebKit); puntos 1–3 de `03.2-HUMAN-UAT.md` pendientes, no bloquean |
| D-20 GPS fuera de 3.2 | 01 | ADR-030 y `docs/legal/impacto-por-fase.md` (GPS en 3.3); `scripts/tests/sin-prototipo.test.sh` | el driver no toma ubicación (cola `gps` retirada con el prototipo en el plan 02) |
| D-21 prototipo reutilizado y retirado | 02, 15 | `sin-prototipo.test.sh`; búsqueda de `prueba-campo` vacía en driver y cliente | dev: `GET /api/v1/prueba-campo/ruta` → 404; retiro en `9dd2383` (anterior con el prototipo: `1fa50eb`) |

**Preguntas abiertas de RESEARCH (resueltas):**
1. Envíos IMILE sin datos del destinatario: la tarjeta se muestra sin mapa, llamada ni WhatsApp y no se inventan datos;
   R41 se cumple con los datos que existan (planes 05 y 14; `docs/legal/impacto-por-fase.md`).
2. Ruta de otro día sin red: solo un aviso de presentación, sin bloquear (plan 16).
3. Lista guiada: solo en el driver de dev, detrás de `PROTOTIPOS` (plan 02).
4. `GET /hojas-ruta/mia` de 3.1: se conserva un ciclo y se retira en 3.5.

**Supuestos de RESEARCH:**
- A1 (`session_id` estable al refrescar): **verificado** en el plan 01 (local, dos refresh con rotación del refresh
  token, mismo `session_id` en los tres access tokens); la tabla de teléfonos se liga a `session_id`.
- A2 (margen de 10 min para hora absurda): adoptado (`MARGEN_HORA` en `sync/tipos.py`, `test_hora.py`); solo marca, no
  rechaza. No se aplica al corte de revocación (WR-01).
- A3 (orden cronológico = orden de creación en el teléfono): adoptado; la cola sube por `seq` (plan 12).
- A4 (recepción de un bulto ya en poder del mismo repartidor = `duplicado`): adoptado (`test_custodia.py`).
- A5 (reutilización del refresh token con señal intermitente): no observado en local ni en dev; solo afecta la
  experiencia, la cola sobrevive.
- A6 (en prod ningún teléfono tiene cola v2 con datos): se mantiene; el prototipo solo existió en dev (`PROTOTIPOS`) y
  la migración Dexie v2 → v3 conserva los borradores (`db.test.ts`).
- A7 (texto de la autorización empaquetado por versión): adoptado; `legal/textos.ts` con `borrador-0.4` y
  `HASHES_PUBLICADOS = {}` hasta que se publique (plan 13).

**Diferido:** GPS y entregas (3.3, con WR-06 antes de que las entregas pasen por `/sync/eventos`); conflictos y bandeja
del coordinador (3.5, parte restante de R43); borrado de las tablas de la prueba de campo de 0.3
(`app.prueba_campo_*`, bucket y usuario `e2e-repartidor`) y retiro de `GET /hojas-ruta/mia` (3.5); PIN por
inactividad (solo si se pide); prueba con Android e iPhone reales (`03.2-HUMAN-UAT.md`, 3.5); IN-01..IN-04 de la
revisión.

## Ciclo 2 en dev (documentación de cierre)

`just cierre-fase` desde la rama de la fase (exit 0, primer intento) con la documentación de cierre (`278526e`). Solo
`.planning/`, así que CI y deploy-dev tomaron el camino rápido de ADR-017. Después se recreó la rama
`fase/03.2-pwa-base` desde `origin/dev` (`5a6073f`).

| Evidencia | Valor |
|---|---|
| PR del ciclo 2: #94 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/94, fusionado por lucglogisticsbot (`scripts/fusionar-dev.sh`) |
| SHA de fusión | `5a6073f22a43ea3a9ac04c6f4091baa3345f34cb` |
| Run de CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/49928907700 (success) |
| Run de deploy-dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/49929163978 (`cambios` success; migraciones, desplegar-api, apps, sembrar-e2e, sentry y e2e saltados por ser solo documentación) |

PRs de la rama fusionados a dev: #93 (ciclo 1) y #94 (ciclo 2).

## Promoción a prod

Antes de promover no había PR dev → main abierto (`gh pr list --base main --head dev --state open` vacío). El primer
`just promover-prod "Fase 3.2: PWA base (instalación, sesión por dispositivo, ruta descargada y cola local)"` abrió el
PR #95 y se detuvo sin fusionar (exit 1, «El check web está en fail»): el job `web` del CI del push a dev
(run 49929163871, mismo SHA `5a6073f`) falló al construir `apps/site` (`next/font/google` no pudo resolver la fuente:
descarga de Google Fonts en CI), mientras el `web` del CI del PR (49929490991) pasó con el mismo código. Ningún commit
desde la promoción de 3.1 toca `apps/site` ni `pnpm-lock.yaml`, así que se trató como intermitente: `gh run rerun
49929163871 --failed` (CI de dev, no de prod) → `web` success. El segundo `just promover-prod` con el mismo título
reutilizó el PR #95, vio los checks requeridos en verde (api, web, guardia y visual-sitio) y lo fusionó (exit 0).

| Evidencia | Valor |
|---|---|
| PR de promoción: #95 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/95 «Fase 3.2: PWA base (instalación, sesión por dispositivo, ruta descargada y cola local)», dev → main, abierto y fusionado por `scripts/promover-prod.sh` (lucglogisticsbot) |
| Merge commit | `ebd5ed16ca515bdcd5701e39e586a813b62cf0d7` |
| CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/49929490991 (success) y CI del push a dev https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/49929163871 (success tras volver a correr `web`) |
| Run de «Despliegue a prod» de ese commit | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/49933244443: `pending` (espera la aprobación de jaras97) |

Runs de prod anteriores, leídos en solo lectura (2026-12-16 23:36 UTC):

| Run | SHA | Estado |
|---|---|---|
| 48188188487 | `3702905` (antiguo) | `waiting` |
| 48997554803 | `8229452` (3.1) | `completed / cancelled` (GitHub lo canceló al encolar el de la 3.2: un solo pendiente por grupo `deploy-prod`; a las 23:15 UTC seguía `pending`) |
| 48879720393, 48763543710, 48698481288, 48638473747, 48341083630 | 2.5, 2.4, 2.3.1, 2.3, 2.2 | `completed / cancelled` |

**Para jaras97:** rechazar el run 48188188487 (SHA antiguo) y aprobar el 49933244443 de la 3.2:
https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/49933244443 (Review deployments → prod → Approve and
deploy). Despliega la punta de `main`, que incluye todo lo anterior (2.1 a 3.2), y aplica todas las migraciones
pendientes, hasta la 0022. El agente nunca aprueba, cancela ni relanza runs de prod.

Después de aprobar prod: el driver en prod pide instalar en iPhone y registrar el teléfono; los repartidores deben
actualizar la app y registrar su teléfono una vez. La 0022 la aplica deploy-prod; la verificación de solo lectura del
agente es leer el log del run aprobado con `gh run view --log`.

Antes de publicar la autorización y el aviso: validación del abogado (`docs/legal/impacto-por-fase.md`), incluida la
decisión de una sola casilla o una por finalidad.
