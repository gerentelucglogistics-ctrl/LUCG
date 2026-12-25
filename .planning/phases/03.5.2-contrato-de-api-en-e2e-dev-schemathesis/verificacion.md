# Verificación — Fase 3.5.2 Contrato de API en e2e-dev (Schemathesis)

**Fecha:** 2026-12-24 · **Rama:** `fase/03.5.2-contrato-api` (planes 01 a 04 en worktrees) ·
**Alcance:** criterios SC1..SC4 y decisiones D-01..D-09

Las secciones «Corridas locales» y «Suite local» no tocan dev ni prod. Solo ids técnicos, conteos, semillas y estados.

## Corridas locales

`bash scripts/contrato-api.sh local`, API y worker de la rama en `localhost`. Base local reiniciada (`just db-reset`),
sembrados el administrador y los repartidores 1..17 y cargada con `pnpm e2e` (**98 passed**). No se corrió `pytest` entre
la carga y las corridas.

- **Commit probado:** `934a2e1f`
- **Datos de partida:** 28 envíos, 78 eventos, 7 relaciones y 1 importación

| Semilla | Fases | Operaciones probadas / excluidas | Casos | 5xx | Informativos | Duración |
|---|---|---|---|---|---|---|
| 8560433903 | fuzzing | 127 / 15 | 2743 | 0 | 140 | 24 s |
| 2100705179 | fuzzing | 127 / 15 | 2743 | 0 | 136 | 24 s |
| 1868718702 | fuzzing | 127 / 15 | 2743 | 0 | 136 | 17 s |
| 9594044551 | coverage,fuzzing | 127 / 15 | 8965 | 0 | 142 | 60 s |

Las cuatro: resultado VERDE, 0 respuestas 401. Las duraciones son de esta máquina (carga media entre 17 y 28) y no dicen
cuánto tarda en dev; en la primera ronda la misma configuración tardó entre 125 y 201 s.

### Escrituras con 2xx (D-03)

| Operación | Corrida 1 | 2 | 3 | 4 |
|---|---|---|---|---|
| `POST /api/v1/bodega/clasificacion/lecturas` (no escribe) | 15 | 12 | 14 | 17 |
| `POST /api/v1/diagnostico/ping` (encola un job de prueba) | 1 | 1 | 1 | 7 |

Ninguna otra operación dio 2xx al escribir.

### Filas antes y después

Conteo y huella (`md5` de todas las filas) antes de la primera corrida y después de cada una. **Sin cambios en las cuatro.**

| Tabla | Filas |
|---|---|
| `app.cuentas` | 10 |
| `app.usuarios` | 18 |
| `app.repartidores` | 2 |
| `app.vehiculos` | 4 |
| `app.dispositivos_repartidor` (el plan la llama `app.dispositivos`) | 1 |
| `app.envios` | 28 |
| `app.eventos` | 78 |
| `app.relaciones` | 7 |
| `app.importaciones` | 1 |

`dispositivos_repartidor` se midió desde la corrida 3 hasta el final; su única fila es de la carga (08:45:56 UTC), anterior
a la primera corrida (08:48:02 UTC).

### Token inválido (D-05)

Schemathesis 4.36.5 real con `E2E_TOKEN_CONTRATO` inválido e `--include-name "GET /api/v1/cuentas"`: 25 casos, 25
respuestas 401. `resumen.py` con sesión final `ok` sale con **1**: «más del 1 % de respuestas 401 (25 de 25)».

### Primera ronda: qué encontró y cómo se corrigió (D-06)

Sobre `c1ee3fb2` (28 envíos, 54 eventos, 7 relaciones y 1 importación). Las tres corridas `fuzzing` (semillas
4365625523, 2753889489 y 2153293174) dieron 0 respuestas 5xx y no cambiaron filas. La de `coverage,fuzzing` (semilla
4367657722, 8958 casos) falló:

| Hallazgo | Causa | Corrección | Commit |
|---|---|---|---|
| 500 en `POST /repartidores/{id}/tarifas` y `PATCH .../tarifas/{tarifa_id}` con `valor` = 2^63 | `Monto` sin tope de dígitos; la columna es `numeric(12,2)` | `max_digits=12`: ahora 422 | `28619f82` |
| La misma causa en `POST /capturas`, el envío de un sobrante y la relación por archivo (no salió en la corrida: se buscó al revisar las columnas numéricas; la prueba dio 500 antes de corregir) | `valor_declarado` y `recaudo` sin tope hacia `numeric(14,2)` | `VALOR_INVALIDO` o `RECAUDO_INVALIDO` | `28619f82` |
| 162 escrituras con 2xx: `PATCH` de cuentas, repartidores, tarifas y vehículos, y lecturas, sobrantes y cierre de relaciones; cambiaron las huellas de `cuentas`, `repartidores`, `vehiculos`, `envios`, `eventos` y `relaciones` | `extra-data-sources.responses = false` solo estaba en la fase `fuzzing`; `coverage` reutilizaba ids reales | Apagado también en `coverage`, y la prueba estática lo exige | `934a2e1f` |

No llegó a dev: el paso de dev corre solo `fuzzing`. El arreglo de la configuración exigió repetir las cuatro corridas
desde cero, que son las de la tabla de arriba.

Límite que queda: sin ids reales, las corridas generadas casi no pasan de los 404 en las rutas con id. Las dos tarifas
solo dieron 500 porque la primera ronda reutilizaba ids.

No se excluyó ninguna operación: siguen las 15 de D-02.

## Suite local

Plan 05, 2026-12-24, desde cero: `just db-reset` y siembra del administrador y los repartidores 1..17. La suite corrió sobre
`c4e3f39c`; los e2e y el contrato, además, con las correcciones de la revisión (scripts, runbook y un comentario de la API).

| Comprobación | Resultado |
|---|---|
| `just test`, API | 6462 pruebas, 0 fallos |
| `just test`, apps | web 869, driver 552, ui 84; 0 fallos |
| Cobertura global | 99 % (mínimo 70 %) |
| Cobertura de `envios` | 99 % (mínimo 90 %) |
| Cobertura de `conectores/imile` | 99 % (mínimo 90 %) |
| `just test-scripts` | 0; repetido tras las correcciones, 0 |
| `just lint`, `pnpm --filter web build` | 0 y 0 |
| `pnpm e2e` (`local` y `consola-imile`) | 98 pasadas, 0 saltadas |

`test_pendientes_sin_repartidores` y `test_sin_notificacion_enviada_nunca_se_acepta` pasan sobre la base limpia: sus fallos
anteriores eran por datos sobrantes. Sin migraciones en la fase.

### Revisión de código

`03.5.2-REVIEW.md`: 0 críticos, 2 avisos y 2 informativos, los cuatro corregidos antes del ciclo 1. El principal, WR-01: el
paso daba verde con todas las respuestas en 403, 404 o 429. Ahora falla con más del 1 % de 429 o si menos de la mitad de las
lecturas sin id en la ruta tienen alguna respuesta 2xx.

Medida con la API real (semilla 5319188290, base cargada por los e2e): VERDE, 127 operaciones, 2743 casos, 0 respuestas 5xx,
38 de 41 lecturas con 2xx, 20 s. Escrituras con 2xx: solo `bodega/clasificacion/lecturas` (8) y `diagnostico/ping` (1).

## Ciclo 1

- PR del ciclo 1: #116, fusionado por el bot (`ea818808`)
- CI: https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51552953911 (success)
- deploy-dev y e2e-dev: https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51557310014 (cambios, migraciones, apps,
  desplegar-api, sembrar-e2e, sentry y `e2e / verificar` en success)
- Playwright en dev: 157 pasadas y 4 saltadas: `driver-sin-red` 6 (solo iPhone), `login` (`dev`), `rls-externos` (envío de la
  cuenta IMILE) y «No liquidable» de `consola-imile`

### Contrato en dev

Paso «Contrato de API (Schemathesis)» en **success** (no saltado): `contrato: VERDE (semilla 9138190758)`.

| Dato | Valor | Fuente |
|---|---|---|
| Operaciones probadas / excluidas | 127 / 15 | Rutas pedidas en los logs de la API; el VERDE exige probar todas las seleccionadas |
| Respuestas en la ventana del paso | 2751, 3 de ellas de otro origen; incluye las comprobaciones del script | Logs de la API |
| 5xx | 0 | Logs de la API y VERDE |
| 401 | 0 | Logs de la API |
| Por estado | 200 (492), 400 (85), 403 (141), 404 (915), 409 (25), 422 (1093) | Logs de la API |
| Lecturas sin id con 2xx | 38 de 41 | Logs de la API |
| Escrituras con 2xx | `bodega/clasificacion/lecturas` 10 y `diagnostico/ping` 1 (ninguna fuera de las permitidas) | Logs de la API |
| Semilla | 9138190758 | Log del paso |
| Informativos por título | **no copiados** | Solo están en el resumen del run, que pide iniciar sesión en GitHub |

El número exacto de casos y los informativos quedan para el ciclo 2: desde el commit siguiente el script escribe el resumen
completo también en el log.

**Duración (D-07):** `setup-uv` 22 s (09:47:06 a 09:47:28 UTC) y el paso 68 s (09:47:28 a 09:48:36): **90 s**, menos de los 4
minutos que obligarían a bajar casos y del tope de 5. Se queda en 25 casos por operación.

**Datos de dev:** ningún evento escrito ni envío actualizado durante la ventana del paso (consulta de solo lectura).

### Secretos en el log

El job `e2e` no contiene ningún JWT ni el correo del administrador (sale como `***`). En todo el run hay dos textos que empiezan
por ese prefijo: son el descriptor de la imagen en el despliegue de Railway, no credenciales.

### Sentry de dev

La organización de Sentry de LUCG no es accesible desde la sesión. Sustituto, como en 3.5 y 3.5.1: logs de Railway dev de 09:40 a
09:49 UTC. `api`, 4831 respuestas: **0 trazas, 0 excepciones, 0 respuestas 5xx**. `worker`, 184 líneas: 0 trazas y 0 excepciones.

## API de 3.5.1 en prod

Compuerta de D-08, comprobada el 2026-12-24 en solo lectura: el run 51471847231 («Despliegue a prod», aprobado por jaras97)
terminó en **success** el 2026-12-24 a las 13:21:40 UTC, sobre `a5ec8c20`, que contiene `797c4c14` (3.5.1).
https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51471847231

## Ciclo 2

- PR del ciclo 2: #117, fusionado por el bot (`84e408a7`)
- CI: https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51595703421 (success: `cambios`, `guardia`, `api`, `web`, `e2e-preview`, `visual-sitio`)
- deploy-dev y e2e-dev: https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51600371311 (los siete jobs en success)
- Playwright en dev: 157 pasadas y 4 saltadas, las mismas cuatro del ciclo 1.
- SC4: `consola-sesion` 2 y `selector-cuenta` 6 pasadas, ninguna saltada. `consola-imile` 50 pasadas y 1 saltada: «No
  liquidable», que depende de los datos de dev; en local pasa.

Local, antes del PR: apps 867, 552 y 84 pruebas; tipos, lint y `just test-scripts` en verde; `pnpm e2e` 98 pasadas, 0 saltadas.
La suite completa de la API la corrió CI.

### Contrato en dev (SC3)

Paso «Contrato de API (Schemathesis)» en **success**, `Resultado: VERDE`. Copiado del log del paso:

| Dato | Valor |
|---|---|
| Operaciones probadas / seleccionadas / excluidas | 127 / 127 / 15 |
| Casos | 2743 |
| 5xx | 0 |
| 401 | 0 |
| Por estado | 200 (485), 400 (102), 403 (141), 404 (928), 409 (23), 422 (1064) |
| Lecturas sin id con 2xx | 38 de 41 |
| Escrituras con 2xx | 13: `bodega/clasificacion/lecturas` 12 y `diagnostico/ping` 1 |
| Informativos | 141: código sin declarar 117, petición válida rechazada 16, Content-Type sin declarar 8 |
| Semilla | 8850531933 |

**Duración (D-07):** `setup-uv` 19 s y el paso 138 s: **157 s**. El ciclo 1 tardó 90 s con los mismos casos; sigue por debajo de
los 4 minutos que obligarían a bajar casos.

**Secretos:** el job `e2e` no contiene ningún JWT ni correos. En el resto del run, los dos textos con ese prefijo son el
descriptor de la imagen de Railway, como en el ciclo 1.

**Sentry de dev:** sin acceso desde la sesión. Sustituto: logs de Railway dev de 14:04 a 14:16 UTC. `api`, 4848 respuestas:
0 trazas, 0 excepciones, 0 respuestas 5xx. `worker`, 202 líneas: 0 trazas y 0 excepciones. Los errores del navegador no se
pudieron revisar en Sentry; los cubren solo los e2e.

### Repetición local al cerrar

Base reiniciada, sembrada y cargada con `pnpm e2e` (98 pasadas). `contrato-api.sh local`, semilla 5389780006: VERDE, 127
operaciones, 2743 casos, 0 respuestas 5xx, 0 respuestas 401, 139 informativos, 12 s. Antes y después: 258 envíos, 310 eventos,
39 cuentas y 7 relaciones; aquí solo se compararon conteos, no huellas.

`03.5.2-VERIFICATION.md`: passed, 4 de 4 criterios. Ningún run real ha dado rojo por un 5xx: ese camino está probado en local y con
reportes de ejemplo.

## Trazabilidad

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 | 03 | `contrato-api.test.sh` | 127 operaciones probadas de 142; solo faltan las 15 excluidas |
| D-02 | 03 | `contrato-api.test.sh` exige las 15 exclusiones con motivo | `scripts/contrato-api/schemathesis.toml`; 15 excluidas en los dos ciclos |
| D-03 | 03, 04 | `contrato-api.test.sh` (`stateful` y `responses` apagados) | «Filas antes y después»: sin cambios en las cuatro corridas |
| D-04 | 03, 04 | Casos de 5xx y de solo informativos en `contrato-api.test.sh` | Ciclo 2: 141 informativos y VERDE; primera ronda local: 5xx y rojo |
| D-05 | 03, 04 | Casos de sesión rota en `contrato-api.test.sh` | «Token inválido»: 25 de 25 en 401 y salida 1 |
| D-06 | 01, 02, 04 | `test_paginacion`, `test_diagnostico`, `test_entradas_extremas`, liquidación e IMILE | 0 respuestas 5xx en los ciclos 1 y 2 |
| D-07 | 03, 05 | Corte por tiempo en `contrato-api.test.sh` | 90 s y 157 s; semillas 9138190758 y 8850531933 |
| D-08 | 06 | Compuerta de solo lectura | Run 51471847231 en success con `797c4c14` |
| D-09 | 03 | `uv lock --check`; versión exacta en `contrato-api.test.sh` | `schemathesis==4.36.5` con hashes en `uv.lock` |

| Criterio | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| SC1 | 01 a 05 | `contrato-api.test.sh`; paso de `e2e-dev.yml` sin `true` de escape | Runs 51557310014 y 51600371311 |
| SC2 | 03, 04, 05 | Token fuera de la salida en `contrato-api.test.sh` | 0 respuestas 401; ningún JWT en el job `e2e` |
| SC3 | 03, 05, 07 | `resumen.py` (35 casos) | Tabla «Contrato en dev» del ciclo 2 |
| SC4 | 06, 07 | `lib.test.tsx`, `Consola.test.tsx`, `Marco.test.tsx`, `consola-sesion`, `selector-cuenta` | Run 51600371311 |

### Supuestos de la investigación

| Supuesto | Observado |
|---|---|
| A1: 100 a 200 ms por petición en dev | No se midió por petición. 2743 casos en 132 s con 4 procesos en paralelo: cabe en D-07 |
| A2: el token dura 3600 s | No se midió el valor exacto: el script exige 600 s o más y la sesión seguía viva al final en los dos ciclos |
| A3: más del 1 % de 401 es «en masa» | 0 respuestas 401 en los dos ciclos |
| A4: excluir `POST /dispositivos` | Se mantiene: las rutas del teléfono solo prueban su 403 |
| A5: paquete legítimo sin slopcheck | slopcheck no se corrió; lo aceptó el desarrollador (D-09) |

## Ciclo 3 y promoción

- PR del ciclo 3: #118, solo documentos (`de203165`); run https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51603954088, sin despliegue ni e2e (ADR-017)
- PR de promoción: #119, `dev` → `main`, fusionado por `scripts/promover-prod.sh` (`2a11c2e9`). Sin migraciones.
- Run «Despliegue a prod»: https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51606956114, en `waiting` el 2026-12-24 a las 14:41 UTC. Lo aprueba jaras97; el agente no lo tocó.
