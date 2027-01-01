# Pendientes fuera de alcance (fase 5.1)

## Vistos en el plan 05.1-26

- `apps/api/app/core/idempotency.py`, `idempotente_sin_datos`: busca la clave sin serializar los reenvíos simultáneos. El segundo no ve la
  fila del primero, ejecuta y puede recibir un error de dominio en vez del resultado ya guardado. En el alta de tarifa se resolvió tomando
  antes el candado de tarifas. Por lectura del código, sin probarlo, `crear_contrato` (`cuentas/router.py`) tiene el mismo hueco.
  Arreglo propuesto: un `pg_advisory_xact_lock` sobre ámbito y clave antes de buscar, revisando primero que ningún llamador entre con filas
  bloqueadas. Con eso sobraría el `precios.excluir` de la ruta de alta.
- `tests/liquidacion/test_generacion.py::test_pendientes_sin_repartidores` falla si la base local tiene repartidores activos. Pasa sobre una
  base recién creada.

## Vistos en el plan 05.1-04

- Superficie 6 del UI-SPEC: «Tarifa», en la tarjeta «Precio», lleva enlace al detalle de la tarifa. Esa pantalla llega con el plan 18 y
  ningún plan nombra el enlace. Propuesta: hacerlo en el plan 20, que amplía `TarjetaPrecio.tsx`, y ahí pasar el `Dato` de `Envio.tsx` a
  `lib/componentes.tsx` para no repetir su marcado.
- Plan 17: el texto genérico para códigos desconocidos debe cubrir también `LINEA` (`textosTarifas.ts`); hoy un `concepto` nuevo sin texto
  lanza un error al pintar la tarjeta.

## Vistos en la ola 4 (planes 05, 06 y 07)

- **Plan 08:** `TarifaCambio` (409 `TARIFA_CAMBIO`) ya existe en `errores.py`. `vigencia._guardar_revision` no recibe motivo ni
  `envios_cambiados`: ampliarla o insertar la revisión aparte.
- **Plan 09:** `precios._recalcular` no escribe si no cambian el destino ni el total: al corregir el peso hay que guardar también `peso_kg` y
  `sin_peso`. `leer_peso` devuelve `None` si viene vacío; si corregir exige un peso, la ruta lo rechaza.
- **Pantalla de edición de la programada:** el PATCH exige `revision_vista`, la `revision_actual` que se cargó en el formulario.
- **Plan 21:** falta el texto de `PESO_INVALIDO` en `textosRecepcion.ts`.
- `app.auditoria` solo tiene llave primaria: el detalle de una tarifa EDITADA la recorre completa (`consulta._FECHAS`). Índice propuesto, con
  la próxima migración: `(objeto_id) where accion = 'TARIFA_EDITADA'`. Visto en el código, sin medir.
- La conversión de una fila de `app.eventos` a `EventoAplicable` está en `tarifas/completar.py`, `inventario/reporte.py` y
  `envios/cli_custodia.py`. Va en `envios/derivacion.py`, que no cambia en esta fase.

## Vistos en la ola 5 (planes 08, 09 y 10)

- **No desplegar el plan 10 sin el 13:** confirmar todavía no escribe `valor` en `lista_facturable_envios`. Una devolución cobrada quedaría
  como no cobrada y el envío podría cobrarse otra vez; las filas confirmadas no se corrigen.
- **Plan 13, fuera de su texto actual:** nadie avisa si una devolución ya cobrada se deshace y el envío no se vuelve a entregar.
  `CORREGIDO_TRAS_CONFIRMAR` solo mira renglones FACTURABLE. Decidirlo ahí.
- **Plan 13:** `confirmacion._congelada` calcula `panorama` solo para `corregidos_despues`; `/envios`, `/por-revisar` y `/excel` lo descartan
  en cada petición. Hace falta leer el contenido confirmado sin calcularlo.
- **Plan 13:** cada código nuevo de `reportes/errores.py` (LISTA_OCUPADA) necesita su texto en `textosFacturables.ts` en el mismo plan:
  `textosReportes.test.ts` falla sin él y las pruebas de la API no lo ven.
- **Plan 11:** `lotes.calcular_filas` busca el destino en la lista por cada envío; si pesa, guardar el resultado por municipio y zona.
- **Decisión de cobro pendiente:** un envío con un bulto entregado, otro devuelto y otro siniestrado queda SINIESTRADO. La lista no cobra ni la
  entrega ni la devolución; el detalle dice ENTREGA_PARCIAL y el efecto de una corrección suma el total. D-20 pide el precio completo, pero
  no nombra el siniestro.
- **Contrato con `evento_facturable` distinto de ENTREGADO:** si el envío se devuelve completo después de ese hecho, la lista cobra el total,
  mientras el detalle y el efecto de una corrección cuentan la devolución. El valor por defecto y la semilla usan ENTREGADO.
- **Envío que se descongela:** resuelto en el plan 24. La CORRECCION que deshace la devolución recalcula el precio.
- **Efecto de una corrección:** la huella cubre todos los envíos de la tarifa; uno nuevo al que no afecta también da 409.
- **Plan 20:** una entrada DESTINO o CORRECCION del historial puede cambiar solo la devolución, y el UI-SPEC no tiene texto para eso.
- **Limpieza no aplicada:** pasar la escritura del peso de `bodega/peso.py` a `envios/servicio.py`, para que `app.envios` y `app.pesos_envio`
  tengan un solo escritor; y mover los ayudantes de `test_recorrido.py` y `test_precios.py` a `tests/fabricas_tarifas.py`.

## Vistos en la ola 6 (planes 12 y 13)

- **Ya se puede desplegar el plan 10:** confirmar escribe `valor` en cada renglón. La consola, en cambio, no está lista hasta el plan 21.
- **Plan 21, antes de desplegar:** la API deja confirmar un mes con solo devoluciones cobradas, pero la pantalla todavía dice «0 envíos», «Se
  informan, no suman» y «No hay envíos facturables para confirmar». Hay que cambiar el diálogo, la tarjeta «Devueltos» y el mensaje de
  `totales.envios === 0`.
- **Plan 15:** los textos de ENVIOS_SIN_TARIFA, ENVIOS_SIN_PESO y los motivos nuevos del precio pasan a ese plan (ya está en su texto).
- **Asignación en lote:** un envío SIN_DESTINO con otra tarifa anotada no entra y sigue en la lista. `asignables` sí lo cuenta, así que «Asignar
  tarifa a los {n}» puede decir más que el efecto. Planes 20 y 22: el diálogo muestra `envios` del efecto, no `asignables`.
- **Decisión de cobro pendiente:** al asignar tarifa a un envío ya devuelto por completo, el efecto suma su precio de entrega y no la
  devolución, que es lo que se cobra. El efecto de una corrección sí cuenta la devolución.
- **Decisión pendiente:** un envío devuelto por completo y sin peso sale en «Precios por resolver», aunque el peso no cambie lo que se cobra.
- **Plan 11:** medir también la confirmación de un mes grande. Durante el segundo cálculo retiene el candado compartido, y un alta o corrección
  de tarifa puede responder TARIFAS_OCUPADAS.
- **Plan 16:** probar dos asignaciones a la vez y la confirmación contra un lote del teléfono en orden inverso.

## Vistos en la ola 7 (plan 11)

- **Plan 14:** S-8 quedó síncrono (36.000 envíos en 3,67 s en local).
- **Plan 25:** probar una corrección grande en dev. Un ambiente 2,7 veces más lento pasaría de 10 s con 36.000 envíos.
- **Confirmar un mes muy grande:** por extrapolación, sin medir, cerca de 16.000 envíos retendría el candado compartido los 3 s que espera
  un alta o corrección de tarifa, que respondería TARIFAS_OCUPADAS.
- **Limpieza no aplicada:** el día que decide la tarifa está en SQL (`_LEER_CON_TARIFA`) y en Python (`_decidir`), porque se lee todo en una
  sentencia: quien cambie uno cambia el otro. `completar.py` repite la expresión del día de creación (`_CREADO_EL`).

## Vistos en la ola 8 (plan 14)

- **Planes 17, 18, 21 y 24:** S-8 quedó síncrono, así que no aplica lo que condicionan a «si S-8 quedó en worker»: la consulta cada 5 s,
  «Recálculo en curso», PRECIOS_RECALCULANDO y la migración 20261229000100, que no existe.

## Vistos en la ola 9 (planes 15 y 16)

- **Seguimiento público:** no tiene ruta todavía, así que «sin precio» no se probó ahí. La prueba de lecturas recorre todas las rutas GET
  y la tomará cuando exista.
- **Datos en la base local:** cada corrida de `tests/tarifas/test_concurrencia.py` deja cuentas inactivas y 2 hojas de ruta abiertas. Se
  quitan con el `just db-reset` del plan 24.
- **Limpieza no aplicada:** `_en_hilo` y `_esperar_bloqueo` de `tests/hojas_ruta/test_concurrencia.py` siguen aparte de las de
  `tests/reportes/test_confirmacion_concurrencia.py`, que ya usan las tarifas.
- **Autoría:** los commits del plan 15 dicen Claude Opus 5.6, pero los hizo el ejecutor en Sonnet 5.6.

## Vistos en la ola 10 (plan 17)

- **Compuerta de cada plan de pantallas (18 a 22):** correr también `pnpm --filter web build`. `pnpm typecheck` no revisa las pruebas y
  dejó pasar un build roto.
- **Textos sin contrato:** los de la tabla «Textos que no están en el UI-SPEC» de `05.1-17-SUMMARY.md` están puestos y por revisar.
- **La consola deduce qué cambió en un recálculo por destino:** la API manda el destino de la fila de la tarifa, no el del envío, y no
  dice si cambiaron los bultos. Propuesta: que `consulta._cambio_de_precio` lo diga con códigos.
- **`textoAyudaVigencia` resta un día a la fecha mínima** para nombrar la tarifa programada. Propuesta: que `FechaMinimaOut` traiga esa
  fecha.
- **Corregir la zona cambia el precio en la API, pero `useCorregirZona` no refresca facturables:** la pantalla puede mostrar el valor
  viejo hasta 45 s. Plan 21. Por lectura del código, sin probarlo.
- **Limpieza no aplicada:** `envios(n)` está repetido en cinco módulos de textos, y el arranque de las pruebas de hooks en doce archivos.

## Vistos en la ola 11 (planes 18, 20 y 21)

- **Plan 22, antes de fusionar a dev:** falta la ruta `reportes/precios`; su enlace ya está y hoy abre en blanco. Las cuatro del
  plan 19 quedaron en la ola 12.
- **Plan 23, sin mirar en navegador:** las pantallas de la ola a 412, 1024 y 1440 px, el total de diez cifras en su tarjeta y un
  historial de veinte cambios, los dos a 412 px.
- **Facturables calcula la lista dos veces al abrir un mes en borrador:** `/envios` rehace la lista completa, con su verificación y su
  huella, y «Por revisar» lo hace otra vez. Sin medir. Propuesta: que `/envios` y `/por-revisar` no pasen por `verificar` ni la huella.
- **PESO_INVALIDO no dice su campo:** lo ponen `captura.ts` y `DialogoCorregirPeso`. Propuesta: `extra={"campo": "peso"}` en
  `envios/pesos.py`.
- **`PesoCorregidoOut` no trae `peso_origen`:** «Clasificar» muestra el peso recién corregido sin su origen.
- **«Peso guardado: … → …»** es un solo texto: el lector de pantalla lee la flecha.
- **Asignar vuelve a pedir las tarifas del diálogo que se cierra** y espera esa respuesta.
- **Limpieza no aplicada:** no poder cerrar un diálogo mientras guarda (`esperarAlGuardar`) y el foco al cerrarlo
  (`useEnfocarTrasDialogo`) irían en `Dialogo`; `CrucesDiarios` y `CruceDiario` tienen su copia del foco. `InsigniaTarifa` repite
  `InsigniaContrato`, y el enlace de la guía está en tres tablas.

## Vistos en la ola 12 (plan 19)

- **Alta de una tarifa sin revisión vista:** editar y corregir mandan `revision_vista` y la API responde TARIFA_CAMBIO; el alta no
  manda nada. La consola detecta que la última tarifa cambió y pide recargar, pero solo con el panel ya refrescado: si alguien edita la
  programada sin que la consola lo sepa, la API guarda la nueva y la revisión habrá mostrado un «antes» viejo. Propuesta: que
  `TarifaCuentaIn` lleve el id y la revisión de la última, y que la API los compare bajo el candado.
- **La consola calcula los cambios de una tarifa nueva o editada** (`comparar`), como pide el plan; la API ya lo hace en
  `consulta.comparar_valores`. El orden difiere: la API ordena por nombre. Propuesta: una vista previa en la API, como la de corregir.
- **Respuesta perdida al crear, editar o asignar:** dice «No pudimos guardar…» o «No pudimos asignar…», aunque pudo guardarse.
  Reintentar no duplica. Al corregir ya dice que no se sabe. Propuesta: un ayudante en `lib/` que distinga rechazo de falta de respuesta.
- **Guardar espera el refresco de las consultas** (`useEscrituraTarifas`) antes de abrir el detalle o mostrar el error. No se cambió: el
  aviso de que las tarifas cambiaron necesita el panel al día.
- **Prueba sensible a la carga:** «confirma con las cifras…» de `ReciboDevolucion.test.tsx` pasó de 5 s con el build y el lint a la vez.
  Sola pasa.
- **Limpieza no aplicada:** enfocar la primera falta está en `FormularioTarifa`, `NuevaPqr` y `DialogosCruce` (un `useEnfocarCampo`); y
  el cuerpo que se desplaza con el pie fijo está en `RevisionTarifa` y `FormularioContrato` (iría en `Dialogo`).

## Vistos en la ola 13 (plan 22)

- **Plan 23:** el backstop de 600 envíos solo se probó con la API simulada. Falta asignarlos contra la API real, y mirar la pantalla en
  navegador a 412, 1024 y 1440 px.
- **La consola deduce si ofrece «Asignar tarifa a los {n}»** de las acciones de la página visible, y {n} es un máximo (ola 6). Propuesta:
  que `PaginaPorResolver` traiga su propia acción de lote, y que los enlaces a las tarifas salgan también de `acciones_permitidas`.
- **«A un envío sin municipio…»** sale siempre en el lote, haya o no alguno. Propuesta: que `EfectoAsignacionOut` diga cuántos son.
- **Qué se refresca cuando cambia un precio** está escrito en `useCorregirZona`, `useCorregirPeso`, `useEscrituraTarifas` y el diálogo de
  asignar; `useConfirmarFacturables` no refresca «Precios por resolver». Por lectura del código, sin probarlo. Propuesta: un
  `useInvalidarPrecios`.
- **Suite web con la máquina cargada:** una corrida completa tuvo 30 fallas en seis archivos con la carga en 22; repetidos aparte,
  pasaron. Limitar los procesos de Vitest: `--minWorkers=1 --maxWorkers=5`.
- **Limpieza no aplicada:** `FiltroUrl` sirve también en `Actas`, `Importaciones`, `Retenidos` y `CruceDiario`; el enlace de la guía está
  en cuatro tablas, y el aviso de éxito con foco se repite en `Envio`.

## Vistos en la ola 14 (plan 23)

- **D-16 como bodega no se comprueba en dev:** ningún workflow define `E2E_USER_BODEGA` ni `E2E_PASS_BODEGA`, y esa parte de
  `tarifas.spec` queda anotada como omitida. En local pasó. Propuesta: sembrar un usuario de bodega de e2e en dev con sus secretos.
- **`pnpm typecheck` y `pnpm lint` no revisan `e2e/`:** no hay `tsconfig` que incluya la carpeta.
- **El detalle del envío muestra el municipio como código** («05045»). Visto en una captura.
- **La prueba usa las 00:01 y las 00:02 de hoy** (lo fija el plan): entre las 00:00 y las 00:02 de Bogotá serían horas futuras.
- **Limpieza no aplicada en los e2e:** `soloLocal` sirve también para el caso de volumen de `cruce.spec` y el de `pqr.spec`, que
  hoy solo miran el nombre del proyecto; el `beforeEach` de precondiciones está en unas doce specs; el contrato sintético, en unos
  diez archivos; la consulta a `/envios/resolver` y la sesión de otro usuario, en varios; y `testMatch` repite la misma lista en
  `local` y `dev`.
- **Sin aplicar, por tiempo de corrida:** `tarifas.spec` siembra dos veces un mes en curso (plan 23, prueba 2 y E7).

## Vistos en la revisión final (plan 24)

De `/simplify` sobre toda la fase. No son defectos: son cambios de estructura que piden su propia prueba y, varios, volver a medir.

- **Antes de la 5.2, «qué se cobra de este envío» está escrito en cuatro sitios:** `correccion.py`, `consulta.py`, `facturables.py` y
  `asignacion.py`. Es la causa común de las decisiones de cobro pendientes de las olas 5 y 6. Propuesta: una función pura en `calculo.py`.
- **Antes de la 5.2, el permiso para ver el precio lo pone cada ruta:** `precio_de_envio` no mira permisos y la RLS no protege a bodega. Una
  ruta nueva que lo olvide muestra precios. Propuesta: que la función reciba los permisos.
- **Antes de agregar columnas al precio, hay dos escritores de `precios_envio` y su historial:** `precios._GUARDAR` y `lotes._ESCRIBIR`.
- **Dos caminos para dar el precio:** `precios.aceptar` y `tarifa_del_dia` solo los usa `completar.py`; `al_registrar` hace lo mismo con otra
  consulta. No se unieron al cierre porque es el camino de cada evento.
- **Con un segundo servicio (5.3 o 5.4):** `_HAY_GENERAL` y `_USAN_LA_GENERAL` (`consulta.py`) y `_ANTERIOR` (`vigencia.py`) no filtran por
  servicio; el cálculo sí. Propuesta: un fragmento SQL común para «la tarifa que rige ese día».
- **El worker recorre `envios`, `precios_envio` y `eventos` cada 10 minutos** aunque no haya nada pendiente: 15 ms con 22.000 eventos en
  local, y crece con la historia. Propuesta: índice parcial de los precios abiertos y buscar los envíos sin fila una vez al día.
- **Día de llegada** calculado en Python (`envios/servicio.py`) y en SQL (`completar.py`): cambiar la regla exige tocar los dos.
- **Versión de la lista de facturables:** siete `isinstance` en la ruta y el Excel. Con una versión 3 conviene convertir la 1 al leerla.
- **`_LISTAS` abre dos veces el contenido** de cada mes confirmado, y las escrituras de tarifas toman dos veces el mismo candado.
- **La consola usa `servicio` como señal de personal de LUCG** para mostrar el peso (`Envio.tsx`): cambiarlo con la 5.2.
- **Limpieza menor:** `columnasValores` repite los textos de `CAMPO_TARIFA`; `Fila.devolucion` (`lotes.py`) sobra; tres hooks de
  `consultas.ts` aceptan `undefined` sin necesitarlo; `DialogoAsignarTarifa` tiene una rama inalcanzable sin fecha; el aviso con
  «Reintentar» se copió en dos pantallas más.

De `/code-review`:

- **Contrato que factura antes de la entrega:** confirmado otra vez. El detalle y el efecto de una corrección hablan de la devolución, pero la
  lista cobra el precio completo. Lo cobrado está bien. Sigue siendo la decisión anotada en la ola 5.

De la suite local:

- **`test_pendientes_sin_repartidores` (liquidación) falla después del e2e:** exige cero repartidores activos en la base. No es de esta fase.
  Propuesta: desactivarlos dentro de la transacción de la prueba, como hace `apartar_tarifa_general` con la tarifa.

## Vistos en el ciclo 1 (plan 24)

- **`e2e/driver-sin-red.spec.ts`, caso 2, en WebKit contra dev:** esperó 45 s el aviso «Todo subido» y pasó al repetir. Causa sin
  investigar; mirarla si se repite.
- **`NuevaPqr.test.tsx`, «un 422 cae en su campo»:** falló por el foco en la CI del PR de Dependabot que actualiza librerías de npm
  (run 53001654509). En el PR #139 pasó. Revisarlo antes de fusionar esa actualización.

## Vistos al cerrar la fase (plan 25)

**Decisión de cobro pendiente (jaras97, con LUCG). Hay que tomarla antes de confirmar en prod un mes con una tarifa que tenga excepciones
por municipio:**

- **Corregir la zona a otro municipio no cambia el precio (IM-01 de `05.1-REVIEW.md`).** El destino sale del municipio declarado al crear
  el envío. Declarado para Apartadó y corregido a una zona de Turbo, sigue con el precio de Apartadó; sin municipio y ya clasificado en
  Turbo, paga el de todos los destinos. ADR-040 §2 no lo contempla. En dev no hay ningún envío así (0 de 2.915, el 2026-12-31).
  Propuesta: si el envío tiene zona, usar el municipio de la zona, y anotarlo en ADR-040.

**Conviene decidir a la vez:** un envío con un bulto entregado y otro siniestrado no se cobra nunca. Viene de la 2.2 y sigue abierto en
`docs/dominio/riesgos-abiertos.md`; D-20 no nombra el siniestro.

De la trazabilidad, sin prueba propia: crear la tarifa **general con excepciones** por la API o la pantalla, que el **intento fallido** no
se cobra, y que el envío no pasa a PREFACTURADO. El repartidor sin precios se comprobó solo en local.

De las comprobaciones en dev:

- **Meses facturables de IMILE, una medida de 2,08 s** (tope del plan: 2 s); otras doce, de 0,97 a 1,71 s. La consulta arma el
  detalle completo solo para contar por mes y crece con lo que está sin confirmar. Con 600 envíos diarios (unos 18.000 al mes) pasaría
  de 2 s: es extrapolación, sin medir. Propuesta: contar por mes en SQL.
- **La API de dev se cae con muchas lecturas a la vez:** unas 550 peticiones simultáneas a las tarifas agotaron las conexiones (3 más 2
  de reserva), dieron 500 y 502, y la API volvió a arrancar. Fue un guion de medición, no uso real. Propuesta: responder 503 con espera
  corta y revisar por qué reinicia. Quedan abiertos en Sentry los asuntos `API-D` y `API-E`.
- **Copias nocturnas de dev perdidas el 29, 30 y 31 de diciembre** (monitor `respaldo`). Es de la 4.4. Coincide con los días en que Railway
  estuvo sin plan, pero la causa no se investigó: confirmar que la próxima corrida sale bien.
- **D-16 en el pipeline:** ya existen en dev usuarios «E2E» de bodega y de consulta, con sus claves en el llavero de jaras97. Falta pasarlos
  a los secretos de dev de GitHub y al workflow para que `tarifas.spec` lo compruebe en cada despliegue.

Menores de `05.1-REVIEW.md` y avisos de `05.1-SECURITY.md`, sin corregir:

- **MN-01:** un envío que falle al completar su precio deshace el lote y se vuelve a elegir en cada vuelta. No se encontró un caso real.
- **MN-02:** los envíos creados entre la migración y el despliegue de la API quedan sin `servicio` y su ficha no muestra el peso. En dev, 0.
  Contarlos en prod después de promover.
- **MN-03:** una tarifa programada no se puede editar si uno de sus destinos se desactivó.
- **MN-04:** la migración da por aceptado un envío de aliado cuya entrega se deshizo. Contar en prod los provisionales sin estado terminal.
- **UF-5:** `app.idempotencia` guarda el precio en la respuesta de corregir el peso; hoy la API lo quita al repetir.
- **UF-7:** los motivos son texto libre en tablas que solo agregan: un dato personal escrito ahí no se puede suprimir sin una migración.
- **UF-8:** la migración 0034 no fija `lock_timeout` y bloquea `app.envios` mientras corre. Aprobar prod fuera de una importación o del
  cierre de rutas.

Aplazados de `05.1-CONTEXT.md`, sin fase nueva:

- Peso volumétrico; recargo por recaudo (6.1) y por valor declarado (póliza y abogado); cobro del intento fallido; servicio exprés;
  almacenamiento y alistamiento.
- Origen y trayectos en la tarifa: 5.3. Solicitud de cotización fuera de cobertura: 5.2 o 5.6 (R65). Rol de facturación y cartera: H6.
- Indemnización legal: con servicio propio habilitado.
- Simulador de precio, aviso de tarifas por vencer y carga de tarifas desde Excel: mencionados, sin discutir.

Para la 5.2:

- Abrir el peso y el precio a las cuentas: hoy ningún rol externo los recibe.
- Revisar que un rol externo pueda registrar envíos.
