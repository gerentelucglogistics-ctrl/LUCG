# Verificación — Fase 4.1 Devoluciones a aliado y a IMILE con acta

**Fecha:** 2026-12-24 · **Rama:** `fase/4.1-devoluciones-a-aliado-y-a-imile-con-acta`

Solo ids técnicos, conteos, semillas, tiempos y estados.

## Suite local

Desde `just db-reset`, sobre `bd5d8f04` (con la revisión de código de la fase aplicada). Orden: suite de la API, resto de
`just test`, siembra del administrador y los repartidores 1 a 17, e2e, contrato y medidas.

| Comprobación | Resultado |
|---|---|
| API (`pytest`, en tres partes a la vez con `--cov`) | 7.141 en verde, 3 saltadas (la medición), 0 fallos; 7.144 de 7.144 recolectadas |
| Cobertura global | 99 % (16.095 sentencias, 121 sin cubrir) |
| Cobertura `envios` | 99 % (2.594, 8 sin cubrir) |
| Cobertura `devoluciones` | 99 % (1.484, 5 sin cubrir) |
| Cobertura `conectores/imile` | 99 % (1.466, 4 sin cubrir) |
| Demás umbrales del `justfile` | todos cumplidos |
| `pnpm test` | web 1.118, repartidor 552, ui 84; 0 fallos |
| `just lint` (ruff, formato, mypy, eslint, typecheck) | 0 |
| `just test-scripts` | 0 |
| `pnpm --filter web build` | 0 |
| `pnpm e2e` | 102 en verde (setup 1, local 50, consola-imile 51), con `devoluciones.spec`; `cierre_ms=548` |

La primera corrida de e2e dio 101 de 102: `recepcion.spec` lanza el CLI de recepción y el guion local no le exportaba
`DATABASE_URL` ni `SUPABASE_JWKS_URL`. Era del entorno, no del código. Se repitió desde `just db-reset` y siembra con las
variables y pasó completa.

Migraciones de la fase frente a `origin/dev`: solo `20261225000000_0029_devoluciones.sql`.

### Contrato de API en local

`scripts/contrato-api.sh local`: **VERDE**. 154 operaciones probadas (15 excluidas), 3.418 casos, **0 respuestas 5xx**, 0
respuestas 401, 13 s, semilla `7200455133`. 34 escrituras con 2xx: `/bodega/clasificacion/lecturas` 14,
`/devoluciones/consulta` 10 (no escribe), `/devoluciones/marcas` 9 (con ids inexistentes solo guarda la clave de
idempotencia) y `/diagnostico/ping` 1. 167 incumplimientos informativos.

## Medidas locales con 500 bultos

Máquina de 12 núcleos con carga de otros proyectos (entre 4 y 7).

### Guion del plan 09 (transacción revertida, sin commit)

| Bultos | Segundos | Sentencias | Estimado dev a 3 ms |
|---|---|---|---|
| 100 | 0,36 | 1.524 | 4,9 s |
| 250 | 0,91 | 3.774 | 12,2 s |
| 500 | 1,88 | 7.524 | 24,5 s |

### Por HTTP contra la API local

Lote de 500 bultos confirmado en la base; el cierre y, a los 1,0 a 3,5 s, seis reintentos con la misma `Idempotency-Key`;
cada 0,5 s una petición a `GET /devoluciones/lotes` y otra a `GET /health`. Después, salida, acta firmada y recibo de los
500. La segunda columna pasa la API por un proxy local que retrasa cada envío a la base: 4,85 ms por sentencia medidos
(0,30 ms sin proxy), más lento que los 3 ms supuestos para dev.

| Medida | Base local directa | Con 4,85 ms por sentencia |
|---|---|---|
| Cierre | 1,74 s, 200 | **39,04 s**, 200 |
| Reintentos del cierre | 6 de 6 con 200 | 6 de 6 con 409 `LOTE_OCUPADO` en 5,1 a 13,1 s |
| Otra ruta durante el cierre (peor) | 0,02 s | 4,06 s (`/devoluciones/lotes`) y 3,58 s (`/health`); 156 de 156 con 200 |
| Recibo de 500 (7.523 sentencias, 15 por bulto) | 1,73 s, 201, 500 eventos DEVUELTO | **40,56 s**, 201 |

- **(a) WR-03:** ninguna petición a otra ruta quedó sin respuesta. Con la base lenta, los reintentos llenan el pool (5
  conexiones) y las demás rutas esperan hasta 4 s, hasta que los reintentos reciben `LOTE_OCUPADO` a los 5 s.
- **(b) Hallazgo:** con 4,85 ms por sentencia, el cierre y el recibo de 500 bultos pasan de 30 s. A 3 ms quedan en unos
  24 s. Cuál vale depende del coste real en dev, que se contrasta en el ciclo 1.
