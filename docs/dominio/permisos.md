# Matriz de permisos por rol

Fuente única en código: `apps/api/app/core/permisos.py` (D-04, fase 2.1). Este documento la refleja y la prueba
`apps/api/tests/test_permisos.py` falla si difieren. Cambiarla es un PR con prueba; nunca se edita en base.

- Los permisos de un usuario son la unión de los permisos de sus roles (D-03).
- Un permiso que solo tienen roles internos exige además que el usuario sea de LUCG; uno que solo tienen roles
  externos exige que sea de una cuenta (D-02).
- La consola usa estos permisos (`GET /api/v1/yo`) solo para ocultar menús: es comodidad, no seguridad. La API
  responde 403 por sí sola.
- `bodega` y `repartidor` tienen permisos definidos desde ahora aunque sus pantallas lleguen en 2.3 y 3.x.

| permiso | superadministrador | coordinador | bodega | repartidor | administrador | operador | consulta |
| --- | --- | --- | --- | --- | --- | --- | --- |
| sistema.diagnostico | ✓ |  |  |  |  |  |  |
| envios.ver | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| envios.corregir | ✓ | ✓ |  |  |  |  |  |
| importacion.ver | ✓ | ✓ |  |  |  |  |  |
| importacion.ejecutar | ✓ | ✓ |  |  |  |  |  |
| seguimiento.ver | ✓ | ✓ |  |  |  |  |  |
| calidad.ver | ✓ | ✓ |  |  |  |  |  |
| catalogos.ver | ✓ | ✓ |  |  |  |  |  |
| liquidacion.ver | ✓ | ✓ |  |  |  |  |  |
| liquidacion.editar | ✓ | ✓ |  |  |  |  |  |
| liquidacion.cerrar | ✓ | ✓ |  |  |  |  |  |
| cuentas.ver | ✓ | ✓ |  |  |  |  |  |
| cuentas.editar | ✓ | ✓ |  |  |  |  |  |
| contratos.editar | ✓ | ✓ |  |  |  |  |  |
| usuarios.ver | ✓ | ✓ |  |  |  |  |  |
| usuarios.invitar | ✓ | ✓ |  |  |  |  |  |
| usuarios.invitar_superior | ✓ |  |  |  |  |  |  |
| usuarios.desactivar | ✓ | ✓ |  |  |  |  |  |
| cuenta_usuarios.gestionar |  |  |  |  | ✓ |  |  |
| aceptaciones.registrar | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| envios.crear | ✓ | ✓ | ✓ |  | ✓ | ✓ |  |
| envios.anular | ✓ | ✓ |  |  | ✓ | ✓ |  |
| envios.recibir | ✓ | ✓ | ✓ |  |  |  |  |
| envios.clasificar | ✓ | ✓ | ✓ |  |  |  |  |
| envios.bloquear | ✓ | ✓ | ✓ |  |  |  |  |
| envios.desbloquear | ✓ | ✓ |  |  |  |  |  |
| envios.asignar | ✓ | ✓ | ✓ |  |  |  |  |
| envios.custodia_repartidor | ✓ |  |  | ✓ |  |  |  |
| envios.ruta | ✓ |  |  | ✓ |  |  |  |
| envios.intentos | ✓ |  |  | ✓ |  |  |  |
| envios.reprogramar | ✓ | ✓ |  | ✓ |  |  |  |
| envios.retornar | ✓ | ✓ | ✓ |  |  |  |  |
| envios.faltante | ✓ | ✓ |  |  |  |  |  |
| envios.decidir_novedad | ✓ | ✓ | ✓ |  |  |  |  |
| envios.devolver | ✓ | ✓ | ✓ |  |  |  |  |
| envios.transportador_tercero | ✓ | ✓ |  |  |  |  |  |
| envios.siniestro | ✓ | ✓ |  |  |  |  |  |
| recaudo.cobrar | ✓ | ✓ |  | ✓ |  |  |  |
| recaudo.legalizar | ✓ | ✓ |  |  |  |  |  |
| recaudo.girar | ✓ | ✓ |  |  |  |  |  |
| relaciones.ver | ✓ | ✓ | ✓ |  |  |  |  |
| relaciones.importar | ✓ | ✓ |  |  |  |  |  |
| relaciones.cerrar | ✓ | ✓ |  |  |  |  |  |
| actas.ver | ✓ | ✓ | ✓ |  |  |  |  |
| actas.gestionar | ✓ | ✓ |  |  |  |  |  |
| envios.capturar | ✓ | ✓ |  |  |  |  |  |
| etiquetas.imprimir | ✓ | ✓ | ✓ |  |  |  |  |
| inventario.contar | ✓ | ✓ | ✓ |  |  |  |  |
| inventario.cerrar | ✓ | ✓ |  |  |  |  |  |
| vehiculos.ver | ✓ | ✓ | ✓ |  |  |  |  |
| vehiculos.editar | ✓ | ✓ |  |  |  |  |  |
| hojas_ruta.ver | ✓ | ✓ | ✓ |  |  |  |  |
| hojas_ruta.crear | ✓ | ✓ |  |  |  |  |  |
| hojas_ruta.asignar | ✓ | ✓ | ✓ |  |  |  |  |
| hojas_ruta.salida | ✓ | ✓ | ✓ |  |  |  |  |
| hojas_ruta.mia | ✓ |  |  | ✓ |  |  |  |
| dispositivos.registrar | ✓ |  |  | ✓ |  |  |  |
| sync.eventos | ✓ |  |  | ✓ |  |  |  |
| repartidores.telefono_ver | ✓ | ✓ |  |  |  |  |  |
| repartidores.telefono_revocar | ✓ | ✓ |  |  |  |  |  |
| entregas.ver | ✓ | ✓ |  |  |  |  |  |
| recaudo.ver | ✓ | ✓ |  |  |  |  |  |
| hojas_ruta.cierre | ✓ | ✓ | ✓ |  |  |  |  |
| hojas_ruta.faltante | ✓ | ✓ |  |  |  |  |  |
| hojas_ruta.legalizar | ✓ | ✓ |  |  |  |  |  |
| novedades.ver | ✓ | ✓ | ✓ |  |  |  |  |
| novedades.decidir | ✓ | ✓ |  |  |  |  |  |
| conflictos.ver | ✓ | ✓ |  |  |  |  |  |
| conflictos.resolver | ✓ | ✓ |  |  |  |  |  |
| envios.confirmar_devolucion | ✓ | ✓ |  |  |  |  |  |
| devoluciones.ver | ✓ | ✓ | ✓ |  |  |  |  |
| devoluciones.armar | ✓ | ✓ | ✓ |  |  |  |  |
| devoluciones.decidir | ✓ | ✓ |  |  |  |  |  |
| devoluciones.confirmar | ✓ | ✓ |  |  |  |  |  |
| reportes.ver | ✓ | ✓ |  |  |  |  |  |
| reportes.reenviar | ✓ | ✓ |  |  |  |  |  |
| facturables.ver | ✓ | ✓ |  |  |  |  |  |
| facturables.confirmar | ✓ | ✓ |  |  |  |  |  |
| operacion.ver | ✓ | ✓ |  |  |  |  |  |
| indicadores.ver | ✓ | ✓ |  |  |  |  |  |
| pqr.ver | ✓ | ✓ |  |  |  |  |  |
| pqr.gestionar | ✓ | ✓ |  |  |  |  |  |
| cruce.ver | ✓ | ✓ |  |  |  |  |  |
| cruce.anotar | ✓ | ✓ |  |  |  |  |  |
| cruce.corregir_error | ✓ |  |  |  |  |  |  |
| tarifas.ver | ✓ | ✓ |  |  |  |  |  |
| tarifas.editar | ✓ |  |  |  |  |  |  |
| precios.resolver | ✓ | ✓ |  |  |  |  |  |
| envios.corregir_peso | ✓ | ✓ | ✓ |  |  |  |  |

## Permisos de relaciones y actas (fase 2.3)

D-07, D-11 y D-12 de la fase 2.3. Ningún rol externo recibe estos permisos (WR-03 sigue en 5.2).

- `relaciones.ver`: ver relaciones de llegada, su avance de recepción y sus renglones (bodega, coordinador).
- `relaciones.importar`: subir el archivo de relación de llegada. Los eventos `RELACION_IMPORTADA` que crea exigen
  además `envios.crear` del actor.
- `relaciones.cerrar`: dar por cerrada una relación que todavía tiene faltantes de recepción.
- `actas.ver`: ver las actas de recepción (principales y complementarias) y su PDF.
- `actas.gestionar`: registrar la objeción de la cuenta a un acta, resolverla y reenviar la notificación.
- `envios.recibir` (existente) cubre lecturas, fotos, sobrantes y cierre de la recepción con emisión del acta.

## Permisos de captura y etiquetas (fase 2.4)

D-01, D-02, D-07 y D-08 de la fase 2.4 (ADR-027). Ningún rol externo recibe `envios.capturar` ni
`etiquetas.imprimir`; la captura por la cuenta es de 5.2.

- `envios.crear` (existente) suma a bodega para que el operador de bodega cree el envío de un sobrante. Ninguna
  ruta exige `envios.crear`: solo es el permiso del evento `ENVIO_CREADO`.
- `envios.capturar`: la puerta «Nuevo envío» de la consola (superadministrador, coordinador).
- `etiquetas.imprimir`: generar el PDF de la etiqueta LUCG y reimprimirla (superadministrador, coordinador, bodega).
- El sobrante con envío exige `envios.recibir` en la ruta y `envios.crear` en el evento `ENVIO_CREADO`.
- «Nuevo envío» exige `envios.capturar` en la ruta y `envios.crear` en el evento `ENVIO_CREADO`, más
  `envios.recibir` en cada `RECEPCION_ESCANEO` si la caja está aquí.
- La tabla evento → permiso no cambia (D-05): la captura usa eventos existentes.

## Permisos de inventario (fase 2.5)

D-12 de la fase 2.5 (ADR-028). Ningún rol externo recibe permisos `inventario.*`: la cuenta no ve inventario hasta
el portal (5.2).

- `inventario.contar`: abrir un conteo de inventario y escanear en él (superadministrador, coordinador, bodega).
- `inventario.cerrar`: cerrar (congelar con huella) y anular un conteo (superadministrador, coordinador).
- Clasificar, retener y desbloquear usan los permisos por evento existentes (`envios.clasificar`, `envios.bloquear`,
  `envios.desbloquear`); la corrección de zona usa `envios.corregir`. La tabla evento → permiso no cambia.

## Permisos de hojas de ruta y vehículos (fase 3.1)

D-01..D-04, D-08 y D-14 de la fase 3.1 (ADR-029). Ningún rol externo recibe permisos `vehiculos.*` ni `hojas_ruta.*`:
vehículos y hojas son de la operación de LUCG.

- `envios.asignar` (existente) suma a bodega: coordinador y bodega asignan y desasignan por escaneo (eventos ASIGNADO
  y DESASIGNADO).
- `vehiculos.ver`: ver el catálogo de vehículos y descargar la relación de vehículos (superadministrador, coordinador,
  bodega).
- `vehiculos.editar`: crear y editar vehículos, sus conductores autorizados y el vehículo por defecto
  (superadministrador, coordinador).
- `hojas_ruta.ver`: ver las hojas de ruta y sus bultos (superadministrador, coordinador, bodega).
- `hojas_ruta.crear`: crear la hoja y cambiar su vehículo mientras está ABIERTA (superadministrador, coordinador).
- `hojas_ruta.asignar`: leer, asignar, desasignar y mover bultos en una hoja (superadministrador, coordinador, bodega).
- `hojas_ruta.salida`: registrar la salida del vehículo (superadministrador, coordinador, bodega).
- `hojas_ruta.mia`: el repartidor ve solo su hoja y recibe o se transfiere bultos (D-01..D-03); la recepción y la
  transferencia exigen además `envios.custodia_repartidor` en el evento. El repartidor no arma hojas ni asigna.
- No hay permiso de rechazo (D-04, PR-11): un bulto que el repartidor no escanea sigue ASIGNADO.

## Permisos de teléfono del repartidor y sincronización (fase 3.2)

D-01, D-02 y D-13 de la fase 3.2 (ADR-030). Todos son solo internos (ámbito `lucg`); ningún rol externo los tiene: los
teléfonos son del personal de LUCG.

- `dispositivos.registrar`: el repartidor registra su teléfono (uno activo; el nuevo reemplaza al anterior) y consulta
  el suyo (superadministrador, repartidor).
- `sync.eventos`: el repartidor sube su cola local por `/sync/eventos`; cada ítem exige además el permiso por evento
  (`envios.custodia_repartidor` para CUSTODIA_REPARTIDOR) (superadministrador, repartidor).
- `repartidores.telefono_ver`: ver el teléfono activo de cada repartidor en la consola (superadministrador,
  coordinador).
- `repartidores.telefono_revocar`: revocar el teléfono activo de un repartidor con motivo, en `app.auditoria`
  (superadministrador, coordinador). Bodega no revoca (D-02).
- Revocar no es una sanción ni un indicador por repartidor (PR-11): es una medida de seguridad por pérdida, robo o
  cambio de equipo, y la cola que el teléfono ya tenía se sube.

## Permisos de prueba de entrega y recaudo en poder (fase 3.3)

D-10, D-16 y D-24 de la fase 3.3 (ADR-031). Los dos son solo internos (ámbito `lucg`); ningún rol externo los tiene.

- `entregas.ver`: ver la prueba de entrega de un envío (`GET /envios/{id}/entregas`): receptor, firma y fotos con URL
  firmada, punto y marcas de ubicación (superadministrador, coordinador). El documento del receptor se ve solo
  enmascarado (`CC ••••5678`); nunca sale completo por ninguna ruta.
- `recaudo.ver`: ver el recaudo en efectivo en poder de cada repartidor en el detalle y la lista de hojas de ruta
  (superadministrador, coordinador).
- Bodega y repartidor no ven la prueba ni el dinero (supuesto A7 de la investigación). La subida de evidencias desde el
  teléfono usa `sync.eventos`, sin permiso nuevo. La publicación de la prueba de entrega a la cuenta está diferida
  (HP-06).

## Permisos de cierre de ruta y novedades (fase 3.4)

D-09..D-16 de la fase 3.4 (ADR-033 §9). Todos son solo internos (ámbito `lucg`); ningún rol externo los tiene.

- `envios.decidir_novedad` (por evento, existente) suma a bodega: el escaneo de retorno registra la decisión
  automática de reintentar (NOVEDAD_DECISION) con el operador de bodega como actor (D-16). Bodega decide solo por
  esa puerta: las decisiones de la consola exigen además `novedades.decidir`.
- `hojas_ruta.cierre`: ver el resumen del cierre de una hoja, escanear el retorno y registrar el regreso del
  vehículo (superadministrador, coordinador, bodega). El retorno exige además `envios.retornar` en el evento.
- `hojas_ruta.faltante`: confirmar el FALTANTE de un bulto con observación (superadministrador, coordinador); exige
  además `envios.faltante` en el evento (D-11).
- `hojas_ruta.legalizar`: legalizar el recaudo de los envíos de la hoja (superadministrador, coordinador); exige
  además `recaudo.legalizar` en el evento (D-13).
- `novedades.ver`: ver la lista «Novedades» con causa, intentos, ventana y fecha acordada (superadministrador,
  coordinador, bodega).
- `novedades.decidir`: reintentar, reprogramar y autorizar un intento extra con motivo desde la consola
  (superadministrador, coordinador).
- Bodega no ve la prueba de la novedad (nota, fotos, punto) ni el dinero (A7 de 3.3): la prueba sale solo con
  `entregas.ver`. Confirmar el FALTANTE y autorizar un intento extra son del coordinador.

## Permisos de la bandeja de conflictos (fase 3.5)

D-04 y D-05 de la fase 3.5 (ADR-034 §6). Solo internos (ámbito `lucg`); ningún rol externo los tiene.

- `conflictos.ver`: ver la sección «Conflictos» (lista, detalle con el documento enmascarado y las evidencias con URL
  firmada) y el contador «N conflictos» del menú, de la hoja de ruta y del envío (superadministrador, coordinador).
- `conflictos.resolver`: aplicar o descartar un conflicto con motivo (superadministrador, coordinador). Aplicar
  registra una CORRECCION a ENTREGADO por bulto y exige además `envios.corregir` en el evento (doble puerta, como 3.4);
  el RECAUDO_COBRADO que la acompaña exige `recaudo.cobrar`.
- Bodega, repartidor y las cuentas no ven la bandeja (D-04). El repartidor sube las evidencias del ítem rechazado con
  `sync.eventos`, sin permiso nuevo.

## Permisos de devoluciones (fase 4.1)

D-01, D-07 y D-11 de la fase 4.1 (ADR-035 §11). Todos son solo internos (ámbito `lucg`); ningún rol externo los tiene:
las cuentas no ven lotes hasta el portal (5.2).

- `envios.devolver` (por evento, existente) suma a bodega: al cerrar el lote registra LOTE_DEVOLUCION por bulto. Bodega
  devuelve solo por esa puerta, que exige además `devoluciones.armar`.
- `envios.confirmar_devolucion` (por evento): registrar DEVUELTO con el recibo (superadministrador, coordinador). Es
  distinto de `envios.devolver` para que bodega no pueda confirmar un recibo.
- `devoluciones.ver`: ver lo «por devolver», los lotes y sus actas (superadministrador, coordinador, bodega).
- `devoluciones.armar`: abrir o anular un lote, escanear o quitar bultos, cerrarlo y registrar su salida
  (superadministrador, coordinador, bodega).
- `devoluciones.decidir`: decidir la devolución de un envío y cancelarla antes del cierre del lote (superadministrador,
  coordinador).
- `devoluciones.confirmar`: registrar el recibo con el acta firmada, resolver sus diferencias y reenviar el correo
  (superadministrador, coordinador). Exige además `envios.confirmar_devolucion`, o `envios.siniestro` si se
  declara el siniestro.

## Permisos de reportes y facturables (fase 4.2)

D-05 y D-14 de la fase 4.2 (ADR-036 §10). Todos son solo internos (ámbito `lucg`): la cuenta recibe el reporte por
correo y no consulta reportes ni listas en la plataforma hasta el portal (5.2). Bodega y repartidor no los tienen.

- `reportes.ver`: ver la lista y el detalle del reporte diario y descargar su Excel (superadministrador, coordinador).
- `reportes.reenviar`: reenviar el correo de un reporte (superadministrador, coordinador).
- `facturables.ver`: ver la lista de facturables y descargar su Excel, en borrador o confirmada (superadministrador,
  coordinador).
- `facturables.confirmar`: confirmar la lista de facturables de una cuenta y un mes (superadministrador, coordinador).
- El interruptor del reporte diario vive en el contrato y usa `contratos.editar`, sin permiso nuevo.

## Permisos de tablero, indicadores y PQR (fase 4.3)

D-09 de la fase 4.3 (ADR-037 §13). Todos son solo internos (ámbito `lucg`): las cuentas no ven PQR ni tablero hasta el
portal (5.2). Bodega y repartidor no los tienen; bodega sigue entrando por «Buscar envío».

- `operacion.ver`: ver el tablero «Operación», la lista de pendientes y el contador del menú (superadministrador,
  coordinador).
- `indicadores.ver`: ver los indicadores por repartidor, municipio y cuenta y descargar su Excel (superadministrador,
  coordinador).
- `pqr.ver`: ver la lista y el detalle de las PQR (superadministrador, coordinador).
- `pqr.gestionar`: registrar una PQR, anotar, asignar responsable, corregir, responder y reabrir (superadministrador,
  coordinador). «Declarar siniestro» desde la PQR exige además `envios.siniestro`.

## Permisos del cruce diario (fase 4.4)

D-09 de la fase 4.4 (ADR-038 §10). Todos son solo internos (ámbito `lucg`). Bodega, repartidor y los roles externos no
tienen ninguno.

- `cruce.ver`: ver la lista de días, el cruce de un día y el avance de los días seguidos (superadministrador,
  coordinador).
- `cruce.anotar`: anotar y corregir causas, y registrar o cambiar el inicio de los diez días (superadministrador,
  coordinador).
- `cruce.corregir_error`: marcar corregido un error de la plataforma (solo superadministrador).
- Salir de ERROR_PLATAFORMA (corregir esa causa por otra) exige además `cruce.corregir_error`: con `cruce.anotar` solo,
  la API responde 403. Elegir «Error de la plataforma» sí lo puede hacer el coordinador.

## Permisos de tarifas, precio y peso (fase 5.1)

D-16 de la fase 5.1 (ADR-040 §12). Todos son solo internos (ámbito `lucg`). Repartidor y los roles externos no tienen
ninguno; cada cuenta verá su tarifa en el portal (5.2). Bodega no ve precios: la API no le manda precio, tarifa ni la
marca «sin tarifa».

- `tarifas.ver`: ver las tarifas, el precio de cada envío y «Precios por resolver» (superadministrador, coordinador).
- `tarifas.editar`: crear una tarifa, editar la programada y corregir (solo superadministrador).
- `precios.resolver`: asignar una tarifa a envíos sin precio (superadministrador, coordinador).
- `envios.corregir_peso`: corregir el peso de un envío (superadministrador, coordinador, bodega).

## Permisos por evento

Fuente en código: `apps/api/app/modules/envios/permisos_evento.py` (`PERMISO_EVENTO`, fase 2.2); la prueba
`apps/api/tests/envios/test_permisos_evento.py` falla si esta tabla y el código difieren.

- D-06: `registrar_evento` revisa el permiso del actor para el tipo de evento, además de la matriz de estados.
  Los eventos de actor CONECTOR y SISTEMA no pasan por roles.
- D-07: bodega recibe, clasifica, bloquea y escanea los retornos; coordinador hace lo de bodega y además desbloquea,
  asigna, decide novedades, devuelve, entrega a transportador tercero, declara siniestros, corrige y maneja recaudos;
  repartidor recibe la custodia, inicia ruta, registra intentos, reprograma y cobra recaudos. Desde la fase 2.4
  (D-02, ADR-027) bodega también crea envíos (`envios.crear`) para el envío de un sobrante, y desde la fase 3.1
  (D-08, ADR-029) asigna y desasigna (`envios.asignar`). Desde la fase 3.4 (D-16, ADR-033) bodega registra la
  decisión automática de reintentar al escanear el retorno (`envios.decidir_novedad`). Desde la fase 4.1 (D-07, ADR-035)
  bodega registra LOTE_DEVOLUCION al cerrar el lote (`envios.devolver`); decidir la devolución y confirmar el recibo
  (`envios.confirmar_devolucion`) siguen siendo del coordinador.
- D-08: los roles externos (administrador, operador) solo crean y anulan guías de su cuenta; consulta no registra
  eventos. Un externo de una cuenta INACTIVA no registra nada, y todo `org_tipo` distinto de `lucg` cuenta como
  externo. Hoy D-08 solo corre con contexto interno: con el contexto de la propia cuenta la RLS no deja escribir
  eventos ni envíos, y `registrar_evento` responde 403 (EVENTO_SIN_PERMISO) antes de tocar nada. La escritura
  en la base para externos se abre con sus pantallas en 5.2: o políticas de RLS de cuenta para esos tres tipos o
  un endpoint que registre con contexto interno (riesgos-abiertos.md).
- D-09: el siniestro solo lo declaran superadministrador y coordinador.
- D-12: CUSTODIA_REPARTIDOR y TRANSFERENCIA exigen además que el actor sea el repartidor que recibe; RETORNO_BODEGA lo
  escanea quien recibe en bodega.
- El reparto de asignar, faltante, reprogramar y recaudos es «por confirmar: coordinación».

| evento | permiso |
| --- | --- |
| ENVIO_CREADO | envios.crear |
| RELACION_IMPORTADA | envios.crear |
| RECEPCION_ESCANEO | envios.recibir |
| RECEPCION_CERRADA | envios.recibir |
| DIFERENCIA_RECEPCION | envios.recibir |
| CLASIFICADO | envios.clasificar |
| BLOQUEADO | envios.bloquear |
| DESBLOQUEADO | envios.desbloquear |
| ASIGNADO | envios.asignar |
| DESASIGNADO | envios.asignar |
| CUSTODIA_REPARTIDOR | envios.custodia_repartidor |
| RUTA_INICIADA | envios.ruta |
| INTENTO_EXITOSO | envios.intentos |
| INTENTO_PARCIAL | envios.intentos |
| INTENTO_FALLIDO | envios.intentos |
| NOVEDAD_DECISION | envios.decidir_novedad |
| REPROGRAMADO | envios.reprogramar |
| TRANSFERENCIA | envios.custodia_repartidor |
| RETORNO_BODEGA | envios.retornar |
| FALTANTE | envios.faltante |
| LOTE_DEVOLUCION | envios.devolver |
| DEVUELTO | envios.confirmar_devolucion |
| ENTREGA_TRANSPORTADOR_TERCERO | envios.transportador_tercero |
| SINIESTRO | envios.siniestro |
| ANULADO | envios.anular |
| RECAUDO_COBRADO | recaudo.cobrar |
| RECAUDO_LEGALIZADO | recaudo.legalizar |
| RECAUDO_GIRADO | recaudo.girar |
| CORRECCION | envios.corregir |
