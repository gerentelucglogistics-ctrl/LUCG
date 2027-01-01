# Verificación de la fase 5.1 — Tarifas con historial

## Mediciones

### Importación sin el cálculo del precio (medida base, plan 26)

Tomada el 2026-12-28 a las 18:57 (Bogotá), antes de conectar el precio en `envios/servicio.py`, en el commit `c9c5d319`.

- Importación base 600 filas: 3.24 s (mediana de 3; rango 3.13-3.26 s)
- Importación base 2000 filas: 10.67 s (mediana de 3; rango 10.66-10.71 s)

**Condiciones:** Apple M3 Pro, 12 núcleos, base local de Supabase con la migración 0034; sin otro ejecutor activo. Un vigilante
miró cada 2 s si entraba otra suite de pruebas o compilación y no vio ninguna. Carga de la máquina: 3,8 al empezar y 3,5 al terminar.
Base con 4.211 eventos y ninguna tarifa general. Antes y después: 0 guías `VOL…`.

**Cómo se repite** (desde `apps/api`):

```
lockf -k -t 3000 /tmp/lucg-pytest.lock uv run python -m tests.tarifas.medir_volumen importacion --filas 600 --repetir 3
```

**Qué compara:** cada fila es un savepoint sobre una transacción que se revierte. Sirve para comparar antes y después, no como
tiempo real de producción. No incluye leer el Excel ni Storage.

**Tanda descartada:** a las 18:42 la de 2.000 filas dio 15.55 s (rango 11.90-18.07 s) con la carga subiendo de 5,1 a 6,9 y otro
proceso activo al terminar. Se descartó por esa dispersión y se repitieron los dos tamaños. La de 600 había dado 3.17 s.

### Importación con el precio (plan 11)

Tomada el 2026-12-29 entre las 16:10 y las 16:44 (Bogotá), en la misma máquina, mediana de 3 repeticiones. La tarifa tiene el precio de
todos los destinos y una excepción por cada uno de los 9 municipios activos, y cobra kilo adicional. «Antes» es el commit `ecdfa74e`;
«después», el mismo con el cambio de `precios.py` de esta tarea.

- Importación con precio 600 filas: 3.97 s (+22.5 %)
- Importación con precio 2000 filas: 13.39 s (+25.5 %)

| Filas | Caso | Base | Antes (rango) | Sobre la base | Después (rango) | Sobre la base |
|---|---|---|---|---|---|---|
| 600 | Con tarifa | 3.24 s | 4.48 s (4.28-4.74) | +38.3 % | 3.97 s (3.94-4.15) | +22.5 % |
| 600 | Sin tarifa | 3.24 s | 4.13 s (4.13-4.46) | +27.5 % | 3.85 s (3.83-4.07) | +18.8 % |
| 2.000 | Con tarifa | 10.67 s | 13.76 s (13.72-13.88) | +29.0 % | 13.39 s (13.34-13.40) | +25.5 % |
| 2.000 | Sin tarifa | 10.67 s | 13.55 s (13.29-13.58) | +27.0 % | 13.01 s (12.87-13.15) | +21.9 % |

**Sigue por encima del 15 %**, que es una guía del investigador y no un requisito: son 2,7 s más por cada 2.000 filas con tarifa y 2,3 s
sin ella, entre 1,2 y 1,4 ms por envío. N01 pide 2.000 llegadas al día y la importación corre en el worker, sin nadie esperando.

**Qué se optimizó:** el destino del envío y la tarifa se leen ahora en una sola sentencia al registrar un evento. El candado compartido
sigue en la suya, anterior (ADR-040 §8, regla a). El plan no permite unir nada más.

**Condiciones:** sin otro ejecutor activo en las ocho tandas de la tabla: un vigilante miró cada segundo si entraba una suite o
compilación de cualquier proyecto y no vio ninguna. Carga de 2,4 a 4,2 al empezar y de 2,4 a 4,0 al terminar. Antes y después: 0 guías
`VOL…`.

**¿Sirve todavía la base?** Es de un día antes y la base local pasó de 4.211 a 14.216 eventos. Con el gancho del precio apagado
(`--precio sin-precio`), 600 filas dieron 3.30 s (rango 3.18-3.48 s; carga 3,0; sin intrusos), un 1,9 % sobre la base: es comparable. Con
2.000 filas, a las 17:19: 10.82 s (rango 10.76-11.08 s; carga de 3,8 a 4,7; sin intrusos), un 1,4 %.

**Diferencia con la base:** con tarifa, las llegadas son de hoy y no de ayer, porque como `lucg_api` una tarifa no puede ser retroactiva.

**Cómo se repite** (desde `apps/api`; `--precio` admite `con-tarifa`, `sin-tarifa` y `sin-precio`):

```
lockf -k -t 3000 /tmp/lucg-pytest.lock uv run python -m tests.tarifas.medir_volumen importacion --filas 2000 --repetir 3 --precio con-tarifa
```

**Tandas descartadas**, todas porque entró una suite u otra tarea pesada de otro proyecto:

- De 15:44 a 15:48, antes: 600 sin tarifa 5.65 s y con tarifa 6.68 s; 2.000 con el gancho apagado 17.58 s, sin tarifa 24.14 s y con
  tarifa 26.70 s.
- 16:12, el control de 2.000, cortado. 16:25, 2.000 sin tarifa, antes: 13.55 s.
- 16:36, 16:37 y 16:39, 2.000 con tarifa, después: 13.40, 14.10 y 13.40 s. 16:44, el control de 2.000: 12.07 s (rango 10.79-13.16 s).

### Corrección de una tarifa con muchos envíos (plan 11)

Tomada el 2026-12-29 entre las 17:14 y las 17:19 (Bogotá), en la misma máquina, mediana de 3 repeticiones, en el código del commit de la
tarea 1 de este plan, como `lucg_api`. Es el peor caso: la corrección cambia el cobro de todos los envíos.

- Corrección 2000 envíos: efecto 0.03 s, aplicar 0.19 s (rangos 0.03-0.03 y 0.17-0.20 s)
- Corrección 12000 envíos: efecto 0.21 s, aplicar 1.13 s (rangos 0.19-0.23 y 1.06-1.21 s)
- Corrección 36000 envíos: efecto 0.64 s, aplicar 3.67 s (rangos 0.64-0.67 y 3.65-3.76 s)

Decisión S-8: síncrono. Aplicar una corrección de 36.000 envíos tarda 3,67 s, menos de los 10 s del límite; no hace falta el worker.

Recálculo en el worker: no aplica (S-8 síncrono)

- «Aplicar» incluye volver a calcular el efecto, como la ruta, y las comprobaciones que la base deja para el COMMIT. No incluye el COMMIT
  ni la red.
- Los 36.000 envíos y los 10 s son supuestos del investigador, no requisitos.
- Es la máquina local. Un ambiente 2,7 veces más lento ya pasaría de 10 s con 36.000 envíos: conviene mirar una corrección grande en dev.
- No se optimizó nada en `lotes.py`. Buscar el destino por cada envío (`calcular_filas`) cabe dentro de los 0,64 s del efecto, que además
  leen los envíos y calculan la huella: no pesa.

**Condiciones:** sin otro ejecutor activo en las tres tandas; el mismo vigilante no vio ninguna suite ni compilación. Carga al empezar y al
terminar: 4,0 y 3,8 (2.000), 3,5 y 3,3 (12.000), 2,7 y 2,8 (36.000).

**Tanda descartada:** a las 17:14 la de 36.000 dio efecto 0.72 s y aplicar 4.53 s (rango 4.20-5.38 s); al final entró una suite de otro
proyecto.

**Cómo se repite** (desde `apps/api`):

```
lockf -k -t 3000 /tmp/lucg-pytest.lock uv run python -m tests.tarifas.medir_volumen correccion --envios 36000 --repetir 3
```

**Limpieza:** después de medir, esta consulta en la base local dio 0 en las cuatro columnas:

```sql
select (select count(*) from app.referencias_externas where valor like 'VOL%') as guias,
       (select count(*) from app.bultos where codigo like 'VOL%') as bultos,
       (select count(*) from app.cuentas where nombre like 'Medición de la %') as cuentas,
       (select count(*) from app.tarifas_cuenta t join app.cuentas c on c.id = t.cuenta_id
         where c.nombre like 'Medición de la %') as tarifas;
```

### Confirmación de un mes grande (plan 11, solo como medida)

Pedida en `deferred-items.md`. Tomada el 2026-12-29 entre las 17:23 y las 17:39 (Bogotá), mediana de 3 repeticiones. Un mes con todos los
envíos entregados y con precio, de un bulto y con dos eventos cada uno. No tiene umbral ni cambia nada de la aplicación.

- Confirmación 2000 envíos: total 0.61 s, con el candado compartido 0.36 s (rangos 0.61-0.64 y 0.34-0.38 s)
- Confirmación 6000 envíos: total 1.92 s, con el candado compartido 1.10 s (rangos 1.87-2.09 y 1.10-1.23 s)

- El candado se retiene durante el segundo cálculo y la escritura, algo más de la mitad del total. No incluye el COMMIT ni la red.
- Un alta o corrección de tarifa espera 3 s como máximo (`ESPERA_MAXIMA_S`) antes de responder TARIFAS_OCUPADAS. Con 6.000 envíos no se
  llega. **Por extrapolación, sin medir,** a unos 0,18 ms por envío se llegaría cerca de los 16.000 en un mes; en una máquina más lenta o con
  más eventos por envío, antes.

**Condiciones:** sin otro ejecutor activo en las dos tandas; el vigilante no vio ninguna suite ni compilación. Carga al empezar y al
terminar: 2,8 y 2,5 (2.000), 4,3 y 2,8 (6.000).

**Tandas descartadas**, porque entró otra tarea de otro proyecto: 17:23, 2.000 envíos, total 0.65 s; 17:24, 6.000, total 2.67 s con la
carga en 8,1; 17:39, 20.000, cortada antes de medir. Un segundo intento con
20.000 se abandonó sin recoger su resultado: pide una ventana quieta de varios minutos.

**Cómo se repite** (desde `apps/api`):

```
lockf -k -t 3000 /tmp/lucg-pytest.lock uv run python -m tests.tarifas.medir_volumen confirmacion --envios 6000 --repetir 3
```

**Limpieza:** la consulta de arriba volvió a dar 0 en las cuatro columnas.

## Revisión final

2026-12-30, diff completo de la fase contra `origin/dev`, con `/code-review` (nivel alto) y `/simplify` (cuatro revisores).

**`/code-review`: tres hallazgos, los tres de lo que se cobra por un devuelto.**

| Hallazgo | Qué se hizo |
|---|---|
| Un devuelto ya listado, con otro bulto siniestrado, no quedaba congelado: se le podía asignar una tarifa que nunca se cobraría | Corregido en `3c20b29d`, con su prueba |
| Al deshacer una devolución ya listada, el envío se cobraba con el peso o la tarifa de antes de corregirlos | Corregido en `3c20b29d`, con su prueba. Estaba aplazado desde la ola 5 |
| Con un contrato que factura antes de la entrega, el detalle y el efecto de una corrección hablan de la devolución, pero la lista cobra el precio completo | Sin corregir: lo que se cobra está bien, lo que se muestra no. Es la decisión pendiente «Contrato con `evento_facturable` distinto de ENTREGADO» de `deferred-items.md`. Los contratos usan ENTREGADO por defecto |

**`/simplify`:** aplicado en `1d1f46be` y `7993aa18` (índice de «Precios por resolver», un solo orden canónico, valores por nombre, no
cargar listas que no se usan, `FiltroUrl`). El índice entró en la 0034 porque todavía no se había aplicado fuera de local. Lo demás está
en `deferred-items.md`, «Vistos en la revisión final».

| R | Pregunta | Respuesta | Archivo |
|---|---|---|---|
| R1 | ¿Hay una sola fórmula y ninguna suma en el navegador? | Sí. El total sale de `calcular`; facturables arma sus sumandos con `lineas`, del mismo módulo. En la consola no hay sumas: `FormularioTarifa` solo convierte los kilos escritos a número | `apps/api/app/modules/tarifas/calculo.py` |
| R2 | ¿`derivacion.py` sigue igual y ningún precio o peso es un evento? | Sí. `git diff` contra `origin/dev` vacío; `tarifas` y `bodega/peso.py` no llaman a `registrar_evento` | `apps/api/app/modules/tarifas/precios.py` |
| R3 | ¿Alguna corrección o asignación escribe en `app.envios`? | No. `tarifas` no tiene ningún `insert` ni `update` sobre esa tabla. Corregir el **peso** sí escribe `envios.peso_kg`, desde bodega, como pide D-10 | `apps/api/app/modules/tarifas/correccion.py`, `asignacion.py`, `apps/api/app/modules/bodega/peso.py` |
| R4 | ¿El precio sale en alguna respuesta sin `tarifas.ver`? | No. Una prueba recorre todas las rutas GET y otra las escrituras, por rol. El permiso lo pone cada ruta: el riesgo para rutas nuevas está en `deferred-items.md` | `apps/api/tests/tarifas/test_permisos_precio.py` |
| R5 | ¿Hay montos reales o secretos en el diff? | No. Cero claves; los montos son de ejemplo y el único correo es de `example.com` | `docs/adr/ADR-040-tarifas-de-la-cuenta-y-precio-del-envio.md` |
| R6 | ¿«Sin valores.» sale solo en la versión 1? | Sí. En el Excel, solo con el contenido de la versión 1; en la consola, solo si la API dice `con_valores: false` | `apps/api/app/modules/reportes/exportacion_facturables.py`, `apps/web/src/consola/lib/textosFacturables.ts` |
| R7 | ¿Los 47 casos del UI-SPEC, sus cuatro respaldos y los dos descartados tienen prueba o razón? | Sí, desde esta revisión: cuatro casos no tenían prueba y tres la tenían a medias. Detalle abajo | `apps/web/src/consola/pantallas/`, `e2e/tarifas.spec.ts` |
| R8 | ¿Se construyó algo aplazado? | No. No hay simulador, aviso de vencimiento, carga desde Excel, portal, origen, recargos ni indemnización. `monto_recaudo` solo se lee para reconstruir el estado del envío. El catálogo tiene un solo servicio | `supabase/migrations/20261229000000_0034_tarifas.sql` |

**R7, casos que se completaron en `7993aa18`:**

| Caso | Prueba |
|---|---|
| loading E5 | `Envio.test.tsx`, «mientras el envío carga no sale la tarjeta «Precio» ni un monto» |
| loading E7 | `Facturables.test.tsx`, «mientras carga el mes sale el esqueleto y ningún monto» y «mientras carga «Envíos» sale su esqueleto, sin filas ni conteo» |
| long-text E1 | `Cuenta.test.tsx`, «un nombre largo parte línea en el título»; `TarifasCuenta.test.tsx`, «un destino con nombre largo parte línea dentro de su celda» |
| long-text E7 | `Facturables.test.tsx`, «una referencia y un municipio largos parten línea en todas las tablas del mes». Aquí faltaba también el código en «Por municipio» y «Por revisar» |
| populated E2 | `DetalleTarifa.test.tsx`, «los cinco valores salen en «Todos los destinos» y en cada excepción» |
| overflow E2 | `e2e/tarifas.spec.ts`, E3: el detalle también se ve como tarjetas a 412 px |
| long-text E2 | `DetalleTarifa.test.tsx`, «un motivo de varias líneas sale completo y parte línea» |

Los textos largos se comprueban por su clase CSS, no por su ancho real: jsdom no mide. Los dos descartados se confirmaron en el código: una
tarifa siempre nace con el precio de todos los destinos y su entrada «Creada», y el diálogo del peso tiene un solo campo, numérico.

## Suite local

2026-12-30, base local recreada con `just db-reset` (34 migraciones, hasta `20261229000000`) y con los usuarios de prueba sembrados.
Migraciones de la fase frente a `origin/dev`: solo `20261229000000_0034_tarifas.sql`. Se corrió por partes, sobre el código de `3c20b29d`
(la API arrancó antes de ese commit; después solo se acortaron un comentario y una docstring de `precios.py`).

| Comprobación | Resultado |
|---|---|
| API, `pytest --cov` | 10.011 en verde, 3 saltadas, 0 fallos |
| Cobertura global | 99,42 % (22.756 sentencias, 132 sin cubrir) |
| Cobertura `envios` | 99 % (2.874, 8 sin cubrir) |
| Cobertura `tarifas` | 99 % (1.205, 3 sin cubrir) |
| Cobertura `reportes` | 99 % (1.812, 5 sin cubrir) |
| Cobertura `conectores/imile` | 99 % (1.466, 4 sin cubrir) |
| Demás umbrales del `justfile` | todos cumplidos |
| `pnpm test` | web 2.114, repartidor 580, ui 135; 0 fallos |
| Lint, tipos y formato (web y API) | 0 |
| Builds de la web y del repartidor | 0 y 0 |
| `just test-scripts` | 0 |
| `pnpm e2e` (`local` y `consola-imile`) | 128 pruebas: 124 en verde en la corrida completa y las otras 4 al repetir sus archivos |
| `scripts/contrato-api.sh local` | VERDE: 204 operaciones (17 excluidas), 4.500 casos, 0 respuestas 5xx, 259 s, semilla `6283541858` |
| API otra vez, con la tarifa general que deja el e2e | 10.010 en verde, 3 saltadas, 1 fallo que no es de la tarifa |

- **e2e, los 4 fallos:** no hubo una corrida completa con todo en verde. `cruce`, `devoluciones` y `consola-imile` agotaron esperas con la
  máquina saturada (carga de 30 a 45 en 12 núcleos) y pasaron con un solo proceso, sin cambiar código. `recepcion` llama al CLI de la API y
  al entorno le faltaba `SUPABASE_JWKS_URL`; con la variable pasó. La API no dio ningún 5xx.
- **API con la tarifa general:** se corrió en tres partes, cada una con su copia temporal de la base (ya borradas). El fallo es
  `liquidacion/test_generacion.py::test_pendientes_sin_repartidores`: exige una base sin repartidores activos y el e2e deja dos. Es anterior a
  esta fase; queda en `deferred-items.md`.
- **Duración del contrato:** 259 s con la máquina saturada; en 4.4 fueron 17 s. No sirve para prever la de dev, que se mide en el ciclo 1.
- `tarifas.spec` corrió también como bodega (D-16), con un usuario de bodega local.
- Los proyectos de Playwright del repartidor corren en CI, contra `preview` y dev.

## Ciclo 1

`just cierre-fase` el 2026-12-31, de 14:35 a 15:42 de Bogotá.

PR del ciclo 1: #139 (https://github.com/gerentelucglogistics-ctrl/LUCG/pull/139), fusionado por `lucglogisticsbot`; SHA de
fusión y release `76cbe14b270d3b266e1bf48bbeb1a56d86c33731`.

| Comprobación | Resultado |
|---|---|
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/53031142037, todos los jobs en success |
| API de dev | versión `76cbe14`, `db: true`, rol `lucg_api` |
| Migraciones | `20261229000000` en la lista de dev (MCP, solo lectura). No hay `20261229000100`: S-8 quedó síncrono |
| RLS | activa en las siete tablas nuevas, todas con políticas |
| `completar_precios` | 4 vueltas terminadas en el worker de dev, la última a las 15:40 de Bogotá |
| Playwright (dev) | 180 en verde, 1 inestable y 10 saltadas, 10,9 min |
| `tarifas.spec` | 5 en verde y 2 saltadas: la tarifa general y la de 600 envíos, que solo corren en local |
| Contrato de API | VERDE: 204 operaciones (17 excluidas), 4.500 casos, 0 respuestas 5xx, 0 respuestas 401, 253 s de 360, semilla `1126931131` |

- Envíos sin fila de precio en dev: 0 (2.915 envíos y 2.915 filas, a las 15:42, después de los e2e).
- Tarifas generales en dev (`cuenta_id` nulo): 0. Hay 5 tarifas de cuenta.
- **D-16 como bodega no se probó en dev:** allá no hay usuario de bodega de e2e. Queda para «Comprobaciones en dev» (plan 25).
- **Railway:** estuvo apagado y se renovó el plan el 2026-12-31. Railway intentó reiniciar `api` y `worker` de dev sin compilar y
  fallaron. Se compilaron de nuevo con el código de `origin/dev`, sin la 5.1, antes de fusionar.
- **Primera CI del PR en rojo:** 1 fallo de 10.011, en `inventario/test_pdf.py`. El lector de PDF de las pruebas fallaba con ciertos
  bytes al azar; es anterior a la fase y no toca la aplicación. Corregido con su prueba en `2b7aae26`.
- **Prueba inestable:** `driver-sin-red.spec.ts`, caso 2, en WebKit; pasó al repetir. En `deferred-items.md`.
- La rama de la fase se recreó desde `dev` después de la fusión.

## Comprobaciones en dev

2026-12-31, de 22:00 a 22:12 de Bogotá, versión `76cbe14`, con el coordinador del simulacro (ve tarifas y no las cambia) y desde
una Mac. El punto 3 y el formulario se completaron el 2027-01-01 con usuarios «E2E» creados para eso. Una medida del punto 1 pasó
de 2 s.

Tiempos en dev: **una de las medidas pasó de 2 s** (tope 2 s). Tres por consulta, en segundos:

| Consulta | 1 | 2 | 3 |
|---|---|---|---|
| Tarifas de la cuenta, cuenta de prueba con tarifa | 0,38 | 0,19 | 0,18 |
| Tarifas de la cuenta, IMILE | 0,34 | 0,20 | 0,20 |
| Tarifa general | 0,19 | 0,19 | 0,21 |
| Detalle de una tarifa | 0,20 | 0,18 | 0,19 |
| Por resolver, todas (2.908 envíos) | 0,25 | 0,24 | 0,28 |
| Por resolver, IMILE | 0,27 | 0,27 | 0,25 |
| Facturables, meses de IMILE | 1,43 | **2,08** | 1,17 |
| Facturables de IMILE 2026-10, resumen (1.586 envíos) | 1,04 | 1,51 | 1,10 |
| Facturables de IMILE 2026-10, envíos | 1,29 | 1,13 | 1,21 |
| Facturables de la cuenta de prueba 2026-11, resumen | 0,18 | 0,19 | 0,19 |
| Facturables de la cuenta de prueba 2026-11, envíos | 0,20 | 0,16 | 0,17 |

Todas respondieron 200. La consulta de meses se repitió diez veces después, sin cambiar nada: 1,51, 0,97, 1,04, 1,09, 1,40,
1,00, 1,53, 1,71, 1,13 y 1,56; ninguna pasó de 2 s. La medida de 2,08 sigue contando. Causa, leída en el
código: `facturables.meses` arma el `panorama` completo solo para contar por mes, y crece con lo que está sin confirmar. El tope de 2 s
es de este plan; ningún requisito lo pide para esta consulta. No frena la fase: queda en `deferred-items.md`.

Lighthouse /consola/tarifas: pestaña «Tarifas» de una cuenta: móvil performance=98 accessibility=100 best-practices=100; escritorio
performance=96 accessibility=100 best-practices=100. «Precios por resolver»: móvil performance=98 accessibility=100
best-practices=100; escritorio performance=99 accessibility=100 best-practices=100. Formulario de tarifa nueva (2027-01-01, como
superadministrador): móvil performance=98 accessibility=100 best-practices=100; escritorio performance=96 accessibility=100
best-practices=100. Los JSON quedaron fuera del repositorio.

Precio por rol en dev: bodega y una cuenta reciben el envío sin precio. El mismo envío, de una cuenta «IMILE E2E Tarifas», se pidió
a la API con tres sesiones reales el 2027-01-01 y se miró el JSON completo:

| Sesión | Envío | `precio` | Otros campos de dinero con valor | Tarifas de la cuenta y general |
|---|---|---|---|---|
| Superadministrador (control) | 200 | con desglose y total | solo los de `precio` | 200 y 200 |
| Bodega | 200 | `null` | ninguno | 403 y 403 |
| Consulta, de la cuenta dueña del envío | 200 | `null` | ninguno | 403 y 403 |

Sentry y registros (solo lectura, últimas 24 h de `dev`, versión `76cbe14`):

- **Errores causados por esta comprobación:** 102 `TimeoutError` de la cola de conexiones (`QueuePool limit of size 3 overflow
  2`) en la ruta de tarifas de cuenta, entre las 22:02 y las 22:03. Un guion mío pidió las tarifas de las 553 cuentas de dev a la
  vez; la API respondió 500 y 502 y volvió a arrancar, y a las 22:04 ya respondía bien. No se cambió código. Quedan los dos
  asuntos abiertos en Sentry.
- Fuera de esos: ningún error de las rutas de tarifas, precio o facturables. `sw.js load failed` en la app del repartidor, ya
  conocido. Seis avisos de consultas repetidas (novedades, devoluciones, operación, verificación del cierre de IMILE y los dos
  exportables de liquidación).
- **Aviso ajeno a la fase, por mirar:** «Cron failure: respaldo». El monitor marca como perdidas las copias nocturnas de dev del
  29, 30 y 31 de diciembre; la última buena es la del 28. Causa sin investigar.
- Datos personales: en el último evento de cada asunto no hay tokens; los correos que aparecen están en los datos del commit de la
  versión (autor y mensajes), no en los del evento. El usuario va sin correo, nombre ni id; tres eventos traen ubicación
  aproximada (`geo`).
- Registros de Railway dev: `worker`, 3.630 líneas, 0 trazas y 0 errores; en las últimas 4.000 de `api`, las 27 respuestas 500 son
  las de la carga descrita arriba.

`completar_precios`: 42 vueltas entre las 15:10 y las 22:00, las 42 en `Success`, la más larga de 0,65 s. **Pendientes: 0**, contados a
las 22:12 en la base de dev (MCP, solo lectura): 2.915 envíos, todos con su fila de precio; 7 con precio y 2.908 sin tarifa.

Tarifa general en dev: ninguna; la API responde `SIN_GENERAL`, sin vigente y con el historial vacío, así que las pruebas no
crearon ninguna; la base también da 0 a las 22:12. Las cinco tarifas de cuenta vistas son de cuentas «E2E Tarifas» e «IMILE E2E Tarifas»; IMILE no tiene. Estas
comprobaciones no crearon envíos ni tarifas. Crearon tres usuarios «E2E» en dev, autorizados por jaras97: bodega y consulta quedan
activos para repetir D-16, con sus claves en el llavero; el superadministrador temporal se desactivó por la API al terminar (su
sesión anterior responde 403 y no puede volver a entrar).

## Trazabilidad

Las pruebas de la API están en `apps/api/tests/`, las de la consola en `apps/web/src/consola/pantallas/` y el recorrido en
navegador en `e2e/tarifas.spec.ts`. «Suite local» las corrió todas; «Ciclo 1» corrió `tarifas.spec` en dev, sin los casos de la
tarifa general y de 600 envíos. «Parcial» dice qué parte no tiene prueba automática.

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 cobro por envío, con valor opcional por bulto adicional | 03, 04, 19 | `tarifas/test_calculo.py`, `test_total_con_kilo_y_bulto_adicional` | «Suite local»; «Revisión final», R1 |
| D-02 peso incluido más kilo adicional, sin rangos | 03, 19 | `tarifas/test_calculo.py`, `test_sin_kilo_adicional_el_peso_no_cambia_el_total` | «Suite local»; «Revisión final», R1 |
| D-03 destino: precio general y excepciones por municipio o zona; gana la más específica | 03, 06, 19, 23 | `tarifas/test_calculo.py`, `test_elegir_destino`; `tarifas/test_precios.py`, `test_la_zona_cambia_el_destino_y_no_la_tarifa` | «Suite local». Abierto: IM-01 de `05.1-REVIEW.md`, corregir la zona a otro municipio no cambia el precio; sin prueba de ese caso |
| D-04 catálogo de servicios con uno solo, «Última milla» | 01, 04, 24 | `test_migracion_0034.py`, `test_catalogo_de_servicios`; `scripts/tests/dominio_check.py` | «Revisión final», R8. «Uno solo» es decisión de no construir más |
| D-05 tarifa general solo para cuentas que no son aliados y no tienen propia | 01, 05, 06, 12, 18 | `tarifas/test_precios.py`, `test_un_aliado_sin_tarifa_propia_nunca_usa_la_general`; `test_migracion_0034.py`, `test_un_aliado_no_usa_la_general`; `tarifas/test_asignacion.py`, `test_a_un_aliado_ni_la_general_ni_la_de_otra_cuenta_422` | «Suite local»; «Comprobaciones en dev» (ninguna general creada por pruebas) |
| D-06 decide la fecha de aceptación: llegada a bodega en aliados, creación de la guía en las demás | 04, 05 | `tarifas/test_recorrido.py`, `test_un_aliado_espera_su_llegada` y `test_de_la_tarifa_al_precio_del_envio`; `tarifas/test_precios.py`, `test_un_aliado_anunciado_toma_precio_al_recibirse` | «Suite local» |
| D-07 precio guardado con desglose; solo cambia con recálculo registrado | 04, 05, 08, 09, 13 | `tarifas/test_recorrido.py`, `test_guarda_desglose_servicio_peso_e_historial`; `reportes/test_confirmacion.py`, `test_tras_confirmar_un_cambio_de_peso_no_mueve_el_precio` | «Suite local»; «Revisión final», R3 |
| D-08 primera tarifa desde hoy, siguientes desde mañana; nada retroactivo | 01, 26, 06 | `tarifas/test_alta.py`, `test_la_segunda_tarifa_empieza_desde_manana` y `test_una_tarifa_no_empieza_en_el_pasado`; `test_migracion_0034.py`, `test_dos_vigencias_no_se_traslapan` | «Suite local» |
| D-09 corrección con motivo y recálculo; dice cuántos cambian; no toca listas confirmadas | 08, 11, 14, 19 | `tarifas/test_correccion.py`, `test_el_efecto_dice_cuanto_cambia_sin_escribir_nada` y `test_los_congelados_no_cambian_y_se_cuentan`; `RevisionTarifa.test.tsx`; `tarifas.spec` | «Mediciones», corrección con muchos envíos; «Ciclo 1». En dev no se midió una corrección grande |
| D-10 peso declarado, opcional; bodega lo corrige y el precio se recalcula | 07, 09, 20, 21 | `recepcion/test_plantilla.py`, `test_plantilla_anterior_sin_la_columna_del_peso`; `bodega/test_peso.py`, `test_corregir_recalcula_con_rastro`; `NuevoEnvio.test.tsx` | «Suite local» |
| D-11 sin peso, precio base y marca «sin peso» solo si hay kilo adicional | 03, 12, 22 | `tarifas/test_calculo.py`, `test_sin_peso_cobra_el_base_y_marca_solo_si_hay_kilo_adicional`; `tarifas/test_por_resolver.py`, `test_sin_peso_solo_si_la_tarifa_cobra_kilo_adicional` | «Suite local» |
| D-12 sin tarifa se opera igual; lista por resolver; aviso que no bloquea; asignar con motivo | 05, 12, 13, 22 | `tarifas/test_precios.py`, `test_un_envio_sin_tarifa_se_opera_igual`; `tarifas/test_por_resolver.py`, `test_aceptado_antes_de_la_primera_tarifa`; `reportes/test_confirmacion.py`, `test_sin_tarifa_y_sin_peso_avisan_y_no_impiden_confirmar` | «Suite local»; «Ciclo 1». Abierto: asignar a un devuelto muestra el precio de entrega (`deferred-items.md`, ola 6) |
| D-13 devolución cobrable, opcional; el intento fallido no se cobra | 09, 10, 13 | `reportes/test_facturables.py`, `test_la_devolucion_suma_solo_si_su_tarifa_la_cobra`; `reportes/test_confirmacion.py`, `test_un_mes_con_solo_una_devolucion_cobrada_se_confirma_y_bloquea_al_siguiente` | «Suite local». Parcial: ninguna prueba nombra el intento fallido. Con un contrato que factura antes de la entrega, ver «Revisión final» |
| D-14 sin recargos por valor declarado ni por recaudo | 02, 24 | Parcial: es no construir. `tarifas/test_alta.py`, `test_valores_fuera_de_rango_422`, rechaza un campo `recargo`; ninguna prueba varía valor declarado o recaudo | «Revisión final», R8 |
| D-15 facturables con valor, total y avisos, en pantalla y Excel; confirmadas sin cambio; no es factura | 03, 10, 13, 21 | `reportes/test_exportacion_facturables.py`, `test_los_valores_del_libro_suman_los_totales_del_resumen`; `reportes/test_lista_v1.py`; `Facturables.test.tsx` | «Suite local»; «Revisión final», R6. Parcial: que el envío no pase a PREFACTURADO no tiene prueba propia; lo dice `reportes/facturables.py` |
| D-16 superadministrador cambia; coordinador ve y resuelve; bodega y repartidor no ven precios | 02, 07, 09, 15, 18, 20 | `test_permisos.py`, `test_permisos_de_tarifas_y_peso`; `tarifas/test_alta.py`, `test_el_coordinador_lee_y_no_crea`; `tarifas/test_permisos_precio.py` | «Revisión final», R4; «Comprobaciones en dev», precio por rol (bodega y consulta). El repartidor, solo en local |
| D-17 pesos enteros y antes de impuestos | 04, 10, 17, 21 | `tarifas/test_calculo.py` (total entero); `reportes/test_exportacion_facturables.py`, `test_el_resumen_con_valores`; `TarjetaPrecio.test.tsx` | «Suite local» |
| D-18 el kilo empezado se cobra completo | 03 | `tarifas/test_calculo.py`, `test_total_con_kilo_y_bulto_adicional` (5,001 kg cobra un kilo adicional) | «Suite local» |
| D-19 la indemnización legal sigue aplazada; ajustar la referencia «desde 5.1» | 02, 24 | Parcial: es no construir y documentar; sin prueba automática de la regla. `docs/legal/impacto-por-fase.md` y `polizas-y-siniestros.md` | «Revisión final», R8 |
| D-20 entrega parcial paga el precio completo; la devolución no se suma aparte | 03, 09, 10 | `reportes/test_facturables.py`, `test_con_entrega_parcial_se_cobra_el_precio_completo_y_ninguna_devolucion`; `tarifas/test_detalle_precio.py`, `test_parte_entregada_cobra_la_entrega_completa` | «Suite local». Abierto: con un bulto siniestrado además, la lista no cobra (`deferred-items.md`, ola 5) |
| D-21 IMILE entregado sin llegada: fecha de entrega provisional; la llegada recalcula | 05, 20 | `tarifas/test_precios.py`, `test_entregado_sin_llegada_usa_la_entrega_provisional` y `test_la_llegada_tardia_reemplaza_la_fecha_provisional` | «Suite local» |
| D-22 sin municipio: precio general si no hay excepciones; si las hay, por resolver | 03, 05, 12 | `tarifas/test_calculo.py`, `test_elegir_destino`; `tarifas/test_recorrido.py`, `test_sin_municipio_y_con_excepciones_falta_el_destino`; `tarifas/test_asignacion.py`, `test_sin_destino_aplica_los_valores_de_todos_los_destinos` | «Suite local» |

| Criterio | Prueba | Evidencia |
|---|---|---|
| SC1 tarifa de cuenta y general con excepciones; hoy, luego mañana; sin traslape | `tarifas/test_alta.py`; `tarifas/test_general.py`; `tarifas/test_vigencia.py`, `test_la_base_impide_el_traslape_aunque_no_se_vea_la_otra`; `tarifas.spec` | «Suite local»; «Ciclo 1». Parcial: la general con excepciones solo se siembra por fábrica (`tarifas/test_precios.py`); ninguna prueba la crea por la API o la pantalla |
| SC2 precio con desglose según la vigente al aceptar; aliado sin propia, «sin tarifa»; IMILE sin llegada, provisional | `tarifas/test_recorrido.py`; `tarifas/test_precios.py`; `tarifas/test_completar.py` | «Suite local»; «Comprobaciones en dev» (2.915 envíos con fila de precio, 0 pendientes). Ver IM-01 en D-03 |
| SC3 peso en «Nuevo envío» y plantilla; bodega corrige sin ver precios; historial; kilo completo | `recepcion/test_precio_captura.py`; `recepcion/test_relaciones.py`, `test_con_peso_guarda_el_declarado_y_reporta_el_ambiguo`; `bodega/test_peso.py`, `test_a_bodega_nada_le_habla_del_precio`; `tarifas/test_calculo.py`; `tarifas.spec` | «Suite local» (incluye `tarifas.spec` como bodega); «Ciclo 1» |
| SC4 corregir muestra cuántos cambian, exige motivo y no toca listas confirmadas | `tarifas/test_correccion.py`, `test_el_efecto_dice_cuanto_cambia_sin_escribir_nada`, `test_el_motivo_lleva_al_menos_diez_caracteres` y `test_los_congelados_no_cambian_y_se_cuentan`; `tarifas.spec` | «Suite local»; «Ciclo 1»; «Mediciones» |
| SC5 el coordinador ve y asigna con motivo, uno o varios; sin municipio y sin excepciones, precio general | `tarifas/test_asignacion.py`, `test_asignar_a_uno_deja_precio_y_rastro` y `test_seiscientos_en_una_vez`; `PreciosPorResolver.test.tsx`; `tarifas/test_calculo.py`, `test_elegir_destino` | «Suite local»; «Ciclo 1»; «Comprobaciones en dev» (tiempos de «Por resolver») |
| SC6 facturables con valor, total antes de impuestos y avisos, en pantalla y Excel; confirmadas sin cambio | `reportes/test_api_facturables.py`, `test_los_envios_de_todas_las_paginas_suman_el_total_de_la_lista`; `reportes/test_exportacion_facturables.py`; `reportes/test_lista_v1.py`; `Facturables.test.tsx`; `tarifas.spec` | «Suite local»; «Revisión final», R6; «Ciclo 1» |
| SC7 devolución solo si la tarifa la trae; parcial paga completo; ningún envío en dos listas | `reportes/test_facturables.py`, `test_la_devolucion_suma_solo_si_su_tarifa_la_cobra` y `test_con_entrega_parcial_se_cobra_el_precio_completo_y_ninguna_devolucion`; `test_migracion_0034.py`, `test_un_envio_no_se_cobra_en_dos_listas` | «Suite local». Abiertos: los casos de cobro anotados en D-13 y D-20 |
| SC8 bodega, repartidor y roles externos no reciben precios en ninguna respuesta | `tarifas/test_permisos_precio.py`, `test_ninguna_lectura_de_la_api_lleva_el_precio` y `test_ninguna_escritura_responde_con_el_precio` | «Revisión final», R4; «Comprobaciones en dev», precio por rol. El seguimiento público no tiene ruta todavía (`deferred-items.md`, ola 9) |

R60 se sondeó como `unclassified` y sigue así: es un supuesto, no algo cubierto. El servicio es solo última milla; el origen y las
demás modalidades son de la 5.3.

## Ciclo 2

`just cierre-fase` el 2027-01-01; fusión a las 05:34 de Bogotá y despliegue terminado a las 05:55.

PR del ciclo 2: #140 (https://github.com/gerentelucglogistics-ctrl/LUCG/pull/140), fusionado por `lucglogisticsbot`; SHA de
fusión y release `93949d2d60c3d028bf98bfa6c10d903f777376ba`.

| Comprobación | Resultado |
|---|---|
| CI del PR y de `dev` | en verde; en `dev` se saltan `visual-sitio` y `e2e-preview`, que corrieron en el PR |
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/53126306907, todos los jobs en success |
| API de dev | versión `93949d2`, `db: true`, rol `lucg_api` |
| Playwright (dev) | 181 en verde, 0 inestables y 10 saltadas, 10,5 min |
| `tarifas.spec` | 5 en verde y 2 saltadas, las mismas del ciclo 1 |
| Contrato de API | VERDE: 204 operaciones (17 excluidas), 4.500 casos, 0 respuestas 5xx, 0 respuestas 401, 322 s de 360, semilla `5226442031` |

- **El contrato se acerca a su límite:** 253 s en el ciclo 1 y 322 s en este, de 360.
- **«Salud diaria» en rojo del 28 al 31 de diciembre, en dev y en prod.** En la del 31, a las 13:48 de Bogotá, la API de prod no
  respondió (https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/53019842229). Ese día Railway estuvo apagado. Dev ya
  responde; prod no se comprobó desde aquí.
- La rama de la fase se recreó desde `dev` después de la fusión.

## Cierre

`just promover-prod "Fase 5.1: tarifas con historial"` el 2027-01-01, sin otro run de prod en espera ni PR abiertos hacia `main`.

PR de promoción: #141 (https://github.com/gerentelucglogistics-ctrl/LUCG/pull/141), `dev` → `main`, fusionado por
`lucglogisticsbot` a las 13:20 de Bogotá; merge `a251e32e7d559cb7630f373bbb1df9cc94c8b556`.

- **Run de prod de la 5.1:** https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/53179639855, en `waiting` al escribir esto. Lo aprueba jaras97.
- **Migraciones que lleva:** solo `20261229000000_0034_tarifas.sql`. Bloquea los envíos mientras corre: conviene aprobarlo fuera de
  una importación o del cierre de rutas.
- **Run de la 4.4 (52258765671):** aprobado por una persona, terminó en success a las 12:51 de Bogotá. Aplicó la 0032 y la 0033 y
  prod volvió a responder: versión `eb70e80`, `db: true`, leído en el registro del run. El paso de las copias se saltó porque
  `RESPALDO_ACTIVO` no está activa; es un pendiente de la 4.4.
- El agente no aprobó, canceló ni relanzó ningún run de prod.
- Sin comprobar: la 5.1 en prod, que depende de esa aprobación.
