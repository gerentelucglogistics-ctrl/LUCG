# Verificación — Fase 3.5.2 Contrato de API en e2e-dev (Schemathesis)

**Fecha:** 2026-12-24 · **Rama:** `fase/3.5.2-contrato-de-api-en-e2e-dev-schemathesis` (ejecutada en un worktree) ·
**Alcance:** criterios SC1..SC4 y decisiones D-01..D-09

Todo lo de este archivo es local: nada contra dev ni prod. Solo ids técnicos, conteos, semillas y estados.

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
