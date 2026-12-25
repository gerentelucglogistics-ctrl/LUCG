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

## Comprobaciones antes del ciclo 2

En local, sobre `a2e2cbaf` (tope de 250 y aviso de lote lleno): `ruff check`, `ruff format --check` y `mypy app` en 0;
`tests/devoluciones` 334 en verde y 3 saltadas (la medición); `pnpm typecheck` y `pnpm lint` en 0; `pnpm test` con web
1.118, repartidor 552 y ui 84. Los archivos de las filas de `04.1-VALIDATION.md`, juntos: 4.811 en verde, 3 saltadas, 0
fallos; `dominio_check.py` y `legal_check.py` en OK. La suite completa y los e2e los corre CI.

## Trazabilidad de decisiones

Rutas de prueba bajo `apps/api/tests/`; las de la consola son archivos de Vitest.

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 decidir «Devolver» y no asignar por ninguna puerta | 03, 04, 13 | `devoluciones/test_decisiones.py`, `envios/test_validar_rutas.py`, `test_concurrencia.py` | ADR-035; `devoluciones/decisiones.py`, `envios/servicio.py` |
| D-02 qué admite devolverse | 03, 04 | `envios/test_devolucion.py`, `devoluciones/test_decisiones.py` | `ADMITE_DEVOLVER` derivado de la matriz |
| D-03 el lote exige todo lo devolvible del envío | 03, 08, 09 | `devoluciones/test_cierre.py`, `test_consulta_lote.py` | `devoluciones/consulta.py` (`_SIN_ESCANEAR`); límite del bulto que no aparece |
| D-04 motivos y motivo CRC | 04, 07, 14 | `devoluciones/test_motivos.py`, `DialogosDevolucion` | `devoluciones/motivos.py`, migración 0029 |
| D-05 puertas para decidir | 05, 07, 14, 16 | `novedades`, `bodega/test_retenidos.py`, `Novedades`, `Retenidos`, `Envio`, `MarcarEnvios` | consola y e2e `devoluciones.spec` |
| D-06 cancelar antes de cerrar | 04, 14 | `devoluciones/test_decisiones.py`, `test_concurrencia.py` | `decisiones.py` (cancelar) |
| D-07 lote de una cuenta, armado por escaneo | 01, 08, 09, 16, 17 | `devoluciones/test_lotes.py`, `test_lecturas.py`, `LoteAbierto` | `lotes.py`, `lecturas.py`, `core/permisos.py` |
| D-08 cierre conjunto a EN_DEVOLUCION | 08, 09, 17 | `devoluciones/test_cierre.py`, `test_concurrencia.py` | con el lote abierto no hay eventos; e2e-dev del ciclo 2 |
| D-09 salida del lote | 11, 14, 18 | `devoluciones/test_salida.py`, `LoteCerrado` | `devoluciones/salida.py` |
| D-10 acta congelada, PDF | 09, 10, 18 | `devoluciones/test_cierre.py`, `test_pdf.py`, `test_worker_lote.py` | `contenido.py`, `pdf.py` |
| D-11 recibo solo con acta firmada | 01, 05, 12, 19 | `devoluciones/test_recibos.py`, `ReciboDevolucion` | `recibos.py`; lectura en papel pendiente de campo |
| D-12 diferencias y siniestro | 12, 18, 19 | `devoluciones/test_recibos.py` (salen 20, llegan 19) | `recibos.py`; e2e `devoluciones.spec` |
| D-13 un solo correo, sin plazo | 11, 18 | `devoluciones/test_salida.py`, `recepcion/test_notificaciones.py` | `recepcion/notificaciones.py`; correo real pendiente |
| D-14 devolver desde RECIBIDO_BODEGA | 01 | `envios/test_estados_vs_doc.py`, `test_exhaustivo_puro.py` | matriz y `docs/dominio/transiciones.md` |
| D-15 la entrega de IMILE gana y el lote avisa | 09, 12, 18 | `devoluciones/test_imile.py` | `envios/estados.py`, `devoluciones/consulta.py` |
| D-16 vencidos en devolución aparte | 06, 15 | `envios/test_seguimiento.py`, `conectores/imile/test_cierre_mes_devoluciones.py`, `Tablero`, `CierreMes` | `envios/seguimiento.py`; multa «por confirmar: gerencia» |
| D-17 Excel y referencia | 08, 10, 17, 18 | `devoluciones/test_exportacion.py`, `test_lotes.py` | `exportacion.py` |
| D-18 la devolución no genera cargos | 12 | `devoluciones/test_recibos.py` | ningún `CARGO_GENERADO` en el flujo |

## Criterios de la fase

| Criterio | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| SC1 decidir, cancelar y no asignar | 03, 04, 05, 07, 14, 16 | `test_decisiones.py`, `test_marcar_varios.py`, `test_concurrencia.py`, `test_validar_rutas.py` | `04.1-VERIFICATION.md`, verificado |
| SC2 lote de una cuenta, acta con huella, PDF y Excel | 02, 08, 09, 10, 17 | `test_cierre.py`, `test_lecturas.py`, `test_pdf.py`, `test_exportacion.py`, `test_migracion_0029.py` | 0029 en dev con RLS (ciclo 1) |
| SC3 salida y un solo correo informativo | 11, 18 | `devoluciones/test_salida.py` | verificado en pruebas; ningún correo real todavía |
| SC4 DEVUELTO_REMITENTE solo con acta firmada | 12, 19 | `devoluciones/test_recibos.py` | e2e `devoluciones.spec` con 20 bultos y 19 recibidos |
| SC5 la entrega de IMILE gana | 12, 18 | `devoluciones/test_imile.py` | `04.1-VERIFICATION.md`, verificado |
| SC6 vencidos aparte y meses cerrados iguales | 06, 15 | `test_seguimiento.py`, `test_cierre_mes_devoluciones.py` | `04.1-VERIFICATION.md`, verificado; la regla, «por confirmar: gerencia» |
| SC7 sin cargos; flujo y contrato en verde en dev | 12, 20, 21, 22 | `test_recibos.py`, e2e-dev y contrato | ciclos 1 y 2 de este archivo |

## Supuestos

| Supuesto | Lo observado |
|---|---|
| A1 tope de bultos | 500 pasaba de 30 s en el recibo; baja a 250. Contrastado en dev con 20 bultos; un lote cercano a 250 no se midió en dev |
| A2 «Dirección errada» para DIRECCION_INCORRECTA | Adoptado, «por confirmar: gerencia» (`riesgos-abiertos.md`) |
| A3 tope de 5 MB para el acta firmada | Adoptado |
| A4 el recibo cuenta al final de su día | Adoptado |
| A5 la foto comprimida deja leer el acta firmada | Sin comprobar: pendiente de campo |
| A6 las cuentas no ven lotes hasta 5.2 | Adoptado |

## Límites conocidos (ADR-035, sin resolver)

- Corrección de un lote cerrado: no hay puerta en las rutas de devoluciones; es fase nueva.
- La multa corre hasta el recibo y al recibir el envío sale del tablero.
- El recaudo PENDIENTE de un envío devuelto no se toca.
- Un bulto que no aparece en bodega detiene la devolución de su envío (también en `riesgos-abiertos.md`).

## Pendientes de una persona

Ninguno está hecho y ninguno detiene el cierre.

| Pendiente | Quién |
|---|---|
| Decidir la regla del bulto que no aparece en bodega (ADR-035, límites; propuesta de fase en `deferred-items.md`) | LUCG / desarrollador |
| Imprimir un acta, firmarla, fotografiarla y leer guías, nombre y firma en el archivo guardado (A5) | campo |
| Registrar la salida de un lote de una cuenta con destinatarios y confirmar que llega un solo correo con el PDF | campo |
| Revisar en Sentry de dev los errores de las releases de los ciclos 1 y 2 (no accesible desde la sesión) | desarrollador |
| Armar un lote en bodega con el lector y con la cámara del teléfono | bodega |

`04.1-VERIFICATION.md` queda en `human_needed`.

## Ciclo 2

`just cierre-fase` con `4e052bdf`. PR del ciclo 2: #123 (https://github.com/gerentelucglogistics-ctrl/LUCG/pull/123), fusionado por `lucglogisticsbot`; SHA de fusión y
release `fd04f65789d5a17bb9e229bf748d7b41ae7173a7`. El primer intento de e2e-dev falló por
falta de repartidores de prueba; el segundo, ya en otro día de Bogotá, terminó en success.

| Paso | Run | Resultado |
|---|---|---|
| CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51699159268 | success |
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51703032298 | success en el intento 2; en el intento 1, `cambios`, `migraciones / migrar`, `desplegar-api`, `apps`, `sembrar-e2e` y `sentry` en success |
| e2e-dev (job) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51703032298/job/159829875071 | intento 1, **failure**: 158 en verde, 1 fallida, 4 saltadas y 2 sin correr |

- Las 4 pruebas de `devoluciones.spec` **pasaron**, ninguna saltada. `cierre_ms=3086` (20 bultos; en el ciclo 1, 2.134).
- La fallida es `driver-conflicto-sin-red.spec` prueba 1 (las 2 y 3 no corrieron): «sin repartidor libre del grupo del
  conflicto: ya cerraron hoy _12, _13, _14». Es el límite WR-09 de 3.4 y 3.5: una hoja CERRADA por repartidor y día, y
  este era el cuarto e2e-dev del mismo día de Bogotá (2026-12-24). No toca código de la 4.1.
- Contrato de API en dev: **VERDE**, 154 operaciones (15 excluidas), 3.418 casos, **0 respuestas 5xx**, 0 respuestas 401,
  semilla `7650498975`.
- **Intento 2** (`gh run rerun 51703032298 --failed`, 2026-12-25 05:06 UTC, mismo código): e2e-dev en **success**, 161 en
  verde y 4 saltadas. `driver-conflicto-sin-red.spec` 3/3 y `devoluciones.spec` 4/4; `cierre_ms=2115`. Contrato: 154
  operaciones, 3.418 casos, **0 respuestas 5xx**, semilla `6299136011`.

## Promoción

El run de prod 51606956114 (3.5.2) terminó en success el 2026-12-25, tras su aprobación; no quedaba ninguno en `waiting`.
`just promover-prod "Fase 4.1: Devoluciones a aliado y a IMILE con acta"`:

- PR de promoción: #124 (https://github.com/gerentelucglogistics-ctrl/LUCG/pull/124), fusionado por `lucglogisticsbot`; merge commit
  `a22271d4f12a18a8c480968dec0859ca9fd96c49`.
- Run «Despliegue a prod»: https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51733038850, en `waiting` a la espera de jaras97 (leído el 2026-12-25
  05:36 UTC). El agente no lo aprobó, canceló ni relanzó.
- Lleva los PR #120 (documentos de 3.5.2), #122 y #123 (4.1), con la migración 0029, que aplica el pipeline tras la
  aprobación.
