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
