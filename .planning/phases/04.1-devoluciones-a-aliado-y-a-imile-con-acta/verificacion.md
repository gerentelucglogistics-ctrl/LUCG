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

## Ciclo 1

`just cierre-fase` con el árbol en `b51316f7`. PR del ciclo 1: #122 (https://github.com/gerentelucglogistics-ctrl/LUCG/pull/122),
fusionado por `lucglogisticsbot`; SHA de fusión y release `8e7f9c8ad3494bdf2a58bda27bc6739bd9d23605`.

| Paso | Run | Resultado |
|---|---|---|
| CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51691031372 | `guardia`, `api`, `web`, `visual-sitio` y `e2e-preview` en success |
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51695310784 | `cambios`, `migraciones / migrar`, `desplegar-api`, `apps`, `sembrar-e2e`, `sentry` y `e2e / verificar` en success |
| e2e-dev (job del mismo run) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51695310784/job/159804431430 | 161 en verde y 4 saltadas, ninguna de devoluciones; las 4 pruebas de `devoluciones.spec` pasaron |

Las 4 saltadas: una de `driver-sin-red`, una de `login`, una de `rls-externos` y una de `consola-imile`.

### Migración 0029 en dev

El job de migración aplicó `20261225000000_0029_devoluciones.sql` y la lista de migraciones quedó igual en local y en dev.
El MCP de Supabase no estaba disponible en la sesión: el esquema se comprobó con una consulta en transacción de solo
lectura con las variables del servicio `api` de dev (`scripts/railway-dev.sh`). Las cinco tablas tienen **RLS activa**:

| Tabla de `app` | RLS | Políticas |
|---|---|---|
| `devoluciones` | activa | 3 |
| `lotes_devolucion` | activa | 3 |
| `lote_devolucion_bultos` | activa | 3 |
| `recibos_devolucion` | activa | 2 |
| `recibo_devolucion_bultos` | activa | 2 |

### Contrato de API en dev

**VERDE**: 154 operaciones probadas (15 excluidas), 3.418 casos, **0 respuestas 5xx**, 0 respuestas 401, 85 s, semilla
`2361164602`. 28 escrituras con 2xx: `/bodega/clasificacion/lecturas` 11, `/devoluciones/consulta` 7,
`/devoluciones/marcas` 9 y `/diagnostico/ping` 1. 180 incumplimientos informativos.

### Tiempo del cierre y tope del lote

- `cierre_ms=2134` (20 bultos, del clic al aviso en pantalla; en local, 548).
- Costo por bulto en dev, tomado de las horas de servidor de los eventos del mismo lote: LOTE_DEVOLUCION 54,9 ms de media
  (mediana 52,7; máximo 68,5; 20 eventos). DEVUELTO 61,6 ms (mediana 61,8; máximo 76,4; 20 eventos, sin el intervalo
  entre los dos recibos).
- Cálculo para 500: 2.134 ms + 480 × 54,9 ms = **28,5 s**. Por debajo de 30 s.
  El margen es de 1,5 s y es una extrapolación: no se cerró un lote de 500 en dev.
- Escalar `cierre_ms` entero por bulto (106,7 ms × 500) daría 53 s y bajaría el tope a 250, pero multiplica por 25 el
  segundo, más o menos, que es fijo.
- **Hallazgo:** el recibo de 500 bultos se estima en unos 32 s en dev (500 × 61,6 ms más cerca de 1 s fijo).
- **Decisión: `MAX_BULTOS_LOTE` baja a 250**, después de este ciclo. El recibo de 500 pasa de 30 s y al cierre le queda muy
  poco margen. Con 250 se estiman 14,8 s de cierre y cerca de 16 s de recibo. Va a dev en el ciclo 2.

### Correo

El lote de prueba de dev tiene una notificación `FALLIDA`, `SIN_DESTINATARIOS`, con 0 destinatarios, 0 intentos, sin id
de proveedor y sin hora de envío: **no salió ningún correo**.

### Custodia

`just custodia-dev comparar`: revisados 2.259, iguales 2.259, **distintos 0**.

### Sentry y logs de dev

El job `sentry` registró la release. **La organización de Sentry no se consultó desde la sesión**, así que no está
comprobado que no haya errores nuevos en `web`. Sustituto para `api` y `worker`, como en fases anteriores, con los logs de
Railway dev del despliegue: `api`, últimas 5.000 líneas, con el cierre, la salida y los dos recibos del e2e: 0 trazas y
0 respuestas 5xx. `worker`, 301 líneas: 0 trazas, 0 errores y todos los trabajos terminados en `Success`, incluidos el PDF
del lote y el aviso.
