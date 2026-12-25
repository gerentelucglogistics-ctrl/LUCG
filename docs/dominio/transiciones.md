# Transiciones de estado

Borrador para revisión de LUCG (fase 0.2). Cada fila dice: desde qué estado, con qué evento, quién lo registra, a qué
estado llega, en poder de quién queda el envío y desde qué hito se usa. Los estados están en [estados.md](estados.md).

## Cómo leer la tabla

- `(nuevo)`: el envío no existía; el evento lo crea.
- `* no terminal`: cualquiera de los 16 estados no terminales.
- `*`: cualquier estado; solo se usa con CORRECCION.
- `(igual)` en `custodia`: la custodia no cambia.
- `(corregido)` en `hacia`: el estado que indica el evento de corrección.
- Regla R14: un estado terminal (ENTREGADO, DEVUELTO_REMITENTE, ENTREGADO_TRANSPORTADOR_TERCERO, SINIESTRADO, ANULADO)
  solo sale por un evento CORRECCION; ningún otro evento parte de un terminal.
- Regla de custodia: la custodia cambia solo con el escaneo de quien recibe o con un evento del conector. Asignar un envío
  a un repartidor no mueve la custodia.
- Todo lo que no está en la matriz es una transición inválida y la API la rechaza.

## Transiciones por actor USUARIO y SISTEMA

| desde | evento | actor | hacia | custodia | hito | condición |
|---|---|---|---|---|---|---|
| (nuevo) | ENVIO_CREADO | USUARIO | GUIA_CREADA | REMITENTE | H2 | guía creada en consola o portal |
| (nuevo) | ENVIO_CREADO | USUARIO | PENDIENTE_RECOGIDA | REMITENTE | H5 | el servicio incluye recogida |
| (nuevo) | RELACION_IMPORTADA | USUARIO | GUIA_CREADA | ALIADO | H2 | relación de llegada de una cuenta |
| GUIA_CREADA | RECEPCION_ESCANEO | USUARIO | RECIBIDO_BODEGA | BODEGA | H2 | la bodega escanea el envío al recibirlo |
| GUIA_CREADA | TRANSFERENCIA | USUARIO | EN_TRANSITO_A_LUCG | VEHICULO_TRONCAL | H5 | entrega al vehículo del viaje troncal «por confirmar: gerencia» |
| GUIA_CREADA | ANULADO | USUARIO | ANULADO | NINGUNA | H2 | antes de cualquier recepción física |
| PENDIENTE_RECOGIDA | CUSTODIA_REPARTIDOR | USUARIO | EN_TRANSITO_A_LUCG | REPARTIDOR | H5 | acta de recogida |
| PENDIENTE_RECOGIDA | RECEPCION_ESCANEO | USUARIO | RECIBIDO_BODEGA | BODEGA | H5 | el remitente lo lleva a bodega |
| PENDIENTE_RECOGIDA | ANULADO | USUARIO | ANULADO | NINGUNA | H5 | «por confirmar: gerencia» |
| EN_TRANSITO_A_LUCG | RECEPCION_ESCANEO | USUARIO | RECIBIDO_BODEGA | BODEGA | H5 | llegada del vehículo o del repartidor a la bodega |
| RECIBIDO_BODEGA | CLASIFICADO | USUARIO | DISPONIBLE_ASIGNACION | (igual) | H2 | asigna zona (D-07) |
| RECIBIDO_BODEGA | DIFERENCIA_RECEPCION | USUARIO | CON_DIFERENCIA_RECEPCION | (igual) | H2 | la recepción encontró una diferencia |
| RECIBIDO_BODEGA | BLOQUEADO | USUARIO | BLOQUEADO_BODEGA | (igual) | H2 | la bodega lo retiene |
| RECIBIDO_BODEGA | LOTE_DEVOLUCION | USUARIO | EN_DEVOLUCION | (igual) | H4 | se devuelve sin clasificar |
| CON_DIFERENCIA_RECEPCION | CLASIFICADO | USUARIO | DISPONIBLE_ASIGNACION | (igual) | H2 | diferencia aceptada «por confirmar: bodega» |
| CON_DIFERENCIA_RECEPCION | BLOQUEADO | USUARIO | BLOQUEADO_BODEGA | (igual) | H2 | la bodega lo retiene mientras se resuelve |
| CON_DIFERENCIA_RECEPCION | LOTE_DEVOLUCION | USUARIO | EN_DEVOLUCION | (igual) | H4 | «por confirmar: bodega» |
| DISPONIBLE_ASIGNACION | ASIGNADO | USUARIO | ASIGNADO | (igual) | H3 | asignar no mueve custodia |
| DISPONIBLE_ASIGNACION | BLOQUEADO | USUARIO | BLOQUEADO_BODEGA | (igual) | H2 | la bodega lo retiene |
| DISPONIBLE_ASIGNACION | LOTE_DEVOLUCION | USUARIO | EN_DEVOLUCION | (igual) | H4 | se incluye en un lote de devolución |
| DISPONIBLE_ASIGNACION | ENTREGA_TRANSPORTADOR_TERCERO | USUARIO | ENTREGADO_TRANSPORTADOR_TERCERO | TRANSPORTADOR_TERCERO | H5 | destino fuera de cobertura «por confirmar: gerencia» |
| BLOQUEADO_BODEGA | DESBLOQUEADO | USUARIO | DISPONIBLE_ASIGNACION | (igual) | H2 | el coordinador libera el envío (B-04) |
| BLOQUEADO_BODEGA | LOTE_DEVOLUCION | USUARIO | EN_DEVOLUCION | (igual) | H4 | se incluye en un lote de devolución |
| ASIGNADO | CUSTODIA_REPARTIDOR | USUARIO | EN_PODER_REPARTIDOR | REPARTIDOR | H3 | escaneo del repartidor |
| ASIGNADO | DESASIGNADO | USUARIO | DISPONIBLE_ASIGNACION | (igual) | H3 | se retira la asignación |
| EN_PODER_REPARTIDOR | RUTA_INICIADA | USUARIO | EN_RUTA | (igual) | H3 | el repartidor inicia la ruta |
| EN_PODER_REPARTIDOR | RETORNO_BODEGA | USUARIO | DEVUELTO_BODEGA | BODEGA | H3 | el repartidor regresa el envío sin salir a ruta |
| EN_PODER_REPARTIDOR | FALTANTE | USUARIO | FALTANTE | NINGUNA | H3 | no vuelve al cerrar ruta; responsable = último custodio (D-11) |
| EN_RUTA | INTENTO_EXITOSO | USUARIO | ENTREGADO | DESTINATARIO | H3 | entrega completa con evidencia |
| EN_RUTA | INTENTO_PARCIAL | USUARIO | ENTREGADO_PARCIAL | (igual) | H3 | los bultos restantes siguen con el repartidor |
| EN_RUTA | INTENTO_FALLIDO | USUARIO | CON_NOVEDAD | (igual) | H3 | causa del catálogo; la novedad es visible para la cuenta desde este primer intento (R54) |
| EN_RUTA | RETORNO_BODEGA | USUARIO | DEVUELTO_BODEGA | BODEGA | H3 | el repartidor regresa el envío a la bodega |
| EN_RUTA | FALTANTE | USUARIO | FALTANTE | NINGUNA | H3 | al cerrar ruta; responsable = último custodio |
| ENTREGADO_PARCIAL | INTENTO_EXITOSO | USUARIO | ENTREGADO | DESTINATARIO | H3 | se entregan los bultos restantes |
| ENTREGADO_PARCIAL | RETORNO_BODEGA | USUARIO | DEVUELTO_BODEGA | BODEGA | H3 | los bultos restantes regresan a la bodega |
| ENTREGADO_PARCIAL | FALTANTE | USUARIO | FALTANTE | NINGUNA | H3 | los bultos restantes no aparecen al cerrar ruta |
| CON_NOVEDAD | REPROGRAMADO | USUARIO | REPROGRAMADO | (igual) | H3 | D-08 |
| CON_NOVEDAD | INTENTO_EXITOSO | USUARIO | ENTREGADO | DESTINATARIO | H3 | reintento en la misma salida (D-03) |
| CON_NOVEDAD | NOVEDAD_DECISION | USUARIO | DISPONIBLE_ASIGNACION | (igual) | H3 | decisión del coordinador: reasignar |
| CON_NOVEDAD | RETORNO_BODEGA | USUARIO | DEVUELTO_BODEGA | BODEGA | H3 | el repartidor regresa el envío a la bodega |
| CON_NOVEDAD | INTENTO_FALLIDO | USUARIO | CON_NOVEDAD | (igual) | H3 | otra visita el mismo día; cuenta un intento por día (D-05) |
| CON_NOVEDAD | FALTANTE | USUARIO | FALTANTE | NINGUNA | H3 | no vuelve al cerrar ruta; responsable = último custodio (D-11) |
| REPROGRAMADO | RUTA_INICIADA | USUARIO | EN_RUTA | (igual) | H3 | sigue con el mismo repartidor |
| REPROGRAMADO | ASIGNADO | USUARIO | ASIGNADO | (igual) | H3 | nueva hoja de ruta en la fecha acordada; solo con custodia BODEGA: el que sigue con el repartidor vuelve antes por RETORNO_BODEGA (EN_PODER_REPARTIDOR, ADR-033 enmienda) |
| REPROGRAMADO | RETORNO_BODEGA | USUARIO | DEVUELTO_BODEGA | BODEGA | H3 | el repartidor regresa el envío a la bodega |
| REPROGRAMADO | FALTANTE | USUARIO | FALTANTE | NINGUNA | H3 | no vuelve al cerrar ruta; responsable = último custodio (D-11) |
| DEVUELTO_BODEGA | NOVEDAD_DECISION | USUARIO | DISPONIBLE_ASIGNACION | (igual) | H3 | decisión: reintentar |
| DEVUELTO_BODEGA | LOTE_DEVOLUCION | USUARIO | EN_DEVOLUCION | (igual) | H4 | decisión: devolver al remitente |
| DEVUELTO_BODEGA | BLOQUEADO | USUARIO | BLOQUEADO_BODEGA | (igual) | H3 | la bodega lo retiene |
| FALTANTE | RETORNO_BODEGA | USUARIO | DEVUELTO_BODEGA | BODEGA | H3 | el bulto aparece; lo escanea bodega en el cierre (D-11) |
| EN_DEVOLUCION | DEVUELTO | USUARIO | DEVUELTO_REMITENTE | REMITENTE | H4 | acta de devolución |
| * no terminal | SINIESTRO | USUARIO | SINIESTRADO | NINGUNA | H1 | declarado por IMILE o por la cuenta, con el valor cobrado; genera el cargo PERDIDO (D-15) |
| * | CORRECCION | USUARIO | (corregido) | (igual) | H1 | única salida de un terminal (R14, ADR-004) |

Nota 1. La skill de dominio decía GUIA_CREADA → PENDIENTE_RECOGIDA. Aquí la recogida se decide al crear la guía
(ENVIO_CREADO). Si LUCG necesita pedir recogida de una guía ya creada, 1.1 agrega un evento nuevo
«por confirmar: gerencia». No se inventan tipos de evento en esta tabla.

Nota 2. La skill define TRANSFERENCIA como cambio de custodia sin cambio de estado (entre repartidores). La fila
GUIA_CREADA · TRANSFERENCIA → EN_TRANSITO_A_LUCG (custodia VEHICULO_TRONCAL) es la única excepción y queda
«por confirmar: gerencia»; si gerencia no la acepta, 1.1 agrega un evento de salida troncal y la fila se quita.

## Transiciones por actor CONECTOR

| desde | evento | actor | hacia | custodia | hito | condición |
|---|---|---|---|---|---|---|
| (nuevo) | IMILE_LLEGADA | CONECTOR | RECIBIDO_BODEGA | BODEGA | H1 | crea el envío (cuenta IMILE, referencia guia_aliado) y fija fecha_limite |
| (nuevo) | IMILE_ENTREGA | CONECTOR | ENTREGADO | DESTINATARIO | H1 | crea el envío con marca sin_llegada_registrada |
| * no terminal | IMILE_ENTREGA | CONECTOR | ENTREGADO | DESTINATARIO | H1 | el repartidor entregó en la aplicación de IMILE, sin hoja de ruta LUCG |

En lenguaje operativo: los envíos de IMILE entran a bodega cuando se importa el archivo de llegada y se cierran como
entregados cuando se importa el archivo de entregas, aunque en LUCG no se haya asignado ruta, porque los repartidores
entregan en la aplicación de IMILE.

### Casos de borde del conector

| caso | evento | estado actual | efecto | marca | hito |
|---|---|---|---|---|---|
| Entrega de IMILE sobre un envío ya entregado, con otra hora | IMILE_ENTREGA | ENTREGADO | no cambia estado; se registra el evento con marca de conflicto para el coordinador | «por confirmar: gerencia» | H1 |
| Entrega de IMILE sobre un envío siniestrado | IMILE_ENTREGA | SINIESTRADO | no cambia estado; se registra el evento con marca de conflicto para el coordinador | «por confirmar: gerencia» | H1 |
| Llegada de IMILE sobre un envío que ya tiene llegada (reingreso) | IMILE_LLEGADA | RECIBIDO_BODEGA | no cambia estado; se registra el evento con marca de conflicto para el coordinador | «por confirmar: gerencia» | H1 |
| Entrega de IMILE sin llegada registrada | IMILE_ENTREGA | (nuevo) | sí crea el envío como ENTREGADO con marca sin_llegada_registrada (ya cubierto arriba) | «por confirmar: gerencia» | H1 |
| Llegada de IMILE después de su entrega (los archivos se importaron en otro orden) | IMILE_LLEGADA | ENTREGADO (con sin_llegada_registrada) | no cambia estado; fija la fecha límite desde la hora de la llegada y quita sin_llegada_registrada, sin conflicto (D-09 de 1.2) | — | H1 |
| Entrega de IMILE sobre una entrega hecha en la app de LUCG | IMILE_ENTREGA | ENTREGADO (con entregado_por_lucg) | no cambia estado ni marca conflicto; la entrega cuenta una vez (ADR-032) | — | H3 |

## Eventos sin cambio de estado

| evento | actor | efecto | hito |
|---|---|---|---|
| RECEPCION_CERRADA | USUARIO | cierra el acta de recepción de una relación de llegada: un evento por envío incluido en el acta, sobre GUIA_CREADA (bultos por recibir), RECIBIDO_BODEGA o CON_DIFERENCIA_RECEPCION; payload relacion_id, acta_id y numero; id determinista por acta y envío; no se registra si ningún bulto lo admite | H2 |
| TRANSFERENCIA | USUARIO | entre repartidores (repartidor ↔ repartidor): sigue EN_PODER_REPARTIDOR y solo cambia custodia; exige red y escaneo de quien recibe; la entrega al vehículo del viaje troncal es la única excepción, ver la matriz | H3 |
| NOVEDAD_DECISION | USUARIO | intento extra o fecha acordada de un envío ya DISPONIBLE_ASIGNACION: no cambia estado ni custodia (D-06, D-08, ADR-033 §1) | H3 |
| RECAUDO_COBRADO | USUARIO | mueve el estado de recaudo, no el operativo | H3 |
| RECAUDO_LEGALIZADO | USUARIO | mueve el estado de recaudo, no el operativo | H3 |
| RECAUDO_GIRADO | USUARIO | mueve el estado de recaudo, no el operativo | H3 |
| CARGO_GENERADO | SISTEMA | genera un cargo a la cuenta o al repartidor | H4 |

## Agregación de bultos al envío

Desde 2.2 la matriz de arriba se aplica a cada bulto: cada bulto tiene su estado y su custodia. El estado y la custodia
del envío se derivan de sus bultos con las reglas de esta sección; nunca se escriben a mano (regla 3). Un evento sin
`bulto_id` se aplica a todos los bultos del envío para los que la transición es válida y los demás no cambian; si ningún
bulto la admite, la API la rechaza sin registrar nada. SINIESTRO y CORRECCION se pueden registrar por bulto; el cargo
PERDIDO sigue siendo por envío y se genera cuando el envío queda SINIESTRADO por agregación, no por cada bulto.

Las reglas se revisan en orden y la primera que aplica gana:

| regla | condición | estado del envío |
|---|---|---|
| A1 | todos los bultos en el mismo estado | (el mismo) |
| A2 | al menos uno ENTREGADO y al menos uno no terminal | ENTREGADO_PARCIAL |
| A3 | al menos uno por recibir (GUIA_CREADA, PENDIENTE_RECOGIDA, EN_TRANSITO_A_LUCG) y al menos uno no terminal fuera de por recibir | CON_DIFERENCIA_RECEPCION |
| A4 | ninguna de las anteriores | (menos avanzado) |

«Menos avanzado» es el estado de menor posición en el orden de flujo; el orden y la lectura amplia de A3 (cualquier no
terminal fuera de por recibir cuenta como recibido) quedan «por confirmar: coordinación».

| posición | estado |
|---|---|
| 1 | GUIA_CREADA |
| 2 | PENDIENTE_RECOGIDA |
| 3 | EN_TRANSITO_A_LUCG |
| 4 | FALTANTE |
| 5 | RECIBIDO_BODEGA |
| 6 | CON_DIFERENCIA_RECEPCION |
| 7 | BLOQUEADO_BODEGA |
| 8 | DEVUELTO_BODEGA |
| 9 | DISPONIBLE_ASIGNACION |
| 10 | ASIGNADO |
| 11 | EN_PODER_REPARTIDOR |
| 12 | CON_NOVEDAD |
| 13 | REPROGRAMADO |
| 14 | EN_RUTA |
| 15 | ENTREGADO_PARCIAL |
| 16 | EN_DEVOLUCION |
| 17 | SINIESTRADO |
| 18 | ENTREGADO |
| 19 | ENTREGADO_TRANSPORTADOR_TERCERO |
| 20 | DEVUELTO_REMITENTE |
| 21 | ANULADO |

- **Envío terminal si y solo si todos sus bultos son terminales.** A2 y A3 dan estados no terminales, A1 conserva el
  estado y en A4 los cinco terminales ocupan las posiciones 17 a 21, detrás de todos los no terminales. Así nunca queda
  un envío cerrado con un bulto todavía en la calle.
- **Custodia del envío: la del bulto representante.** Candidatos: los bultos cuyo estado es el estado agregado. Si
  ninguno lo tiene (A2 y A3 producen un estado que puede no tener ningún bulto), en A2 los bultos no terminales y en A3
  los no terminales fuera de por recibir, y de ellos los de menor posición. El representante es el primero de los
  candidatos por código e id del bulto; el envío toma su custodia. La custodia real de cada bulto se ve en la cadena de
  custodia. Regla «por confirmar: coordinación».
- Con un solo bulto (todo IMILE hoy) el envío queda exactamente como antes: el estado y la custodia de su bulto.

Resultados que conviene confirmar:

- ENTREGADO + DEVUELTO_REMITENTE → ENTREGADO por el orden (18 antes de 20): el envío factura como entregado aunque un
  bulto volvió al remitente «por confirmar: liquidación».
- ENTREGADO + SINIESTRADO → SINIESTRADO (17 antes de 18): el envío genera el cargo PERDIDO completo y nunca pasa a
  FACTURABLE (el bulto entregado primero solo dejó ENTREGADO_PARCIAL), así que LUCG no cobra la entrega y paga la
  pérdida entera de un envío en parte entregado «por confirmar: liquidación». La alternativa (ENTREGADO_PARCIAL para
  esa mezcla, y PERDIDO y facturación prorrateados por bulto en H4/H6) la decide LUCG; el código no cambia hasta
  entonces.
- ENTREGADO + FALTANTE → ENTREGADO_PARCIAL (A2): el faltante no se ve en el estado del envío, sí en el bulto y en la
  cadena de custodia.
- INTENTO_PARCIAL sin `bulto_id` lleva todos los bultos que lo admiten a ENTREGADO_PARCIAL, que como estado de un bulto
  no dice qué se entregó. Resuelto en 3.3 (D-05, ADR-031): la entrega parcial se registra con un INTENTO_EXITOSO por
  bulto entregado y el envío llega a ENTREGADO_PARCIAL por A2; un INTENTO_PARCIAL de USUARIO sin `bulto_id` se rechaza
  (`PAYLOAD_INVALIDO`) y la app no usa INTENTO_PARCIAL. Las filas de la matriz no cambian.

Nota de CORRECCION. Una CORRECCION sin `estado_destino` no cambia estado ni custodia (por ejemplo, el reverso de un
cargo): queda solo como auditoría. Con `estado_destino` se aplica como la fila `* · CORRECCION`, que no cambia.
Desde la fase 2.5 (ADR-028, D-06) el payload admite además `zona_id` (zona activa): una CORRECCION con `zona_id` y sin
`estado_destino` ni `custodia` solo cambia la zona del envío, sin tocar estado, custodia, facturación ni marcas. Es la
única forma de cambiar la zona de un envío que ya la tiene.
Desde la fase 3.5 (ADR-034 §7-§8) existe la **CORRECCION de conflicto**: el coordinador aplica desde la bandeja de
conflictos una ENTREGA que el servidor rechazó (por ejemplo `HOJA_CERRADA` después de un FALTANTE confirmado). Es una
CORRECCION de USUARIO por bulto con `estado_destino = ENTREGADO`, `custodia {tipo: DESTINATARIO}`, `conflicto_id`,
`entrega_id`, `hoja_ruta_id`, la prueba de la entrega y `corrige_evento_id` del FALTANTE si lo hay; parte de `*` como
toda CORRECCION (cubre FALTANTE y la hoja CERRADA), no fija hoja y la fila `* · CORRECCION` no cambia. La derivación
le pone la marca `entregado_por_lucg` (enmienda de ADR-032) y los lectores de entrega la cuentan como la entrega del
bulto.

Nota de bodega (fase 2.5, ADR-028). Clasificación, bloqueos e inventario usan las filas CLASIFICADO, BLOQUEADO y
DESBLOQUEADO de siempre; no hay estados ni filas nuevas en la matriz.

- Payloads obligatorios, validados por `registrar_evento` y tolerados ausentes al derivar (re-derivar eventos viejos da
  lo mismo): CLASIFICADO lleva `zona_id` de una zona activa y, si el bulto está CON_DIFERENCIA_RECEPCION,
  `confirma_diferencia = true`; BLOQUEADO lleva `motivo` activo de `motivos_bloqueo` y `observacion` si el motivo es
  OTRO; DESBLOQUEADO lleva `observacion` y `zona_id` si el envío no tiene zona.
- La zona es del envío (`envios.zona_id`), se deriva de CLASIFICADO, DESBLOQUEADO y CORRECCION y la protege el trigger
  de la proyección. Invariante: todo bulto en DISPONIBLE_ASIGNACION pertenece a un envío con zona (se valida en todo
  evento salvo CORRECCION). Un CLASIFICADO o DESBLOQUEADO con una zona distinta de la del envío se rechaza.
- Retener un envío registra un BLOQUEADO por cada bulto que la matriz admite, y desbloquear un DESBLOQUEADO por bulto.
  El motivo NO_UBICADO («No ubicado en conteo») bloquea solo un bulto, desde un conteo cerrado que no lo encontró.
- El conteo de inventario es un documento: no registra eventos ni mueve estados o custodia.

Nota de rutas (fase 3.1, ADR-029). Hojas de ruta, asignación por escaneo, recepción del repartidor y transferencia
usan las filas ASIGNADO, DESASIGNADO, CUSTODIA_REPARTIDOR y TRANSFERENCIA de siempre; no hay estados, eventos ni filas
nuevas en la matriz.

- Payloads obligatorios para los eventos nuevos, validados por `registrar_evento` según el origen del bulto y tolerados
  ausentes al derivar (re-derivar los eventos sembrados en 2.2 sin hoja da lo mismo que antes):

| evento de ruta | origen del bulto | payload |
|----------------|------------------|---------|
| ASIGNADO | DISPONIBLE_ASIGNACION o REPROGRAMADO, nunca con custodia REPARTIDOR (fase 3.4, `EN_PODER_REPARTIDOR`) | `hoja_ruta_id`, `vehiculo_id`, `repartidor_id`, iguales a los de una hoja no CERRADA |
| DESASIGNADO | ASIGNADO con hoja vigente | `hoja_ruta_id` = la hoja vigente del bulto |
| DESASIGNADO | ASIGNADO sin hoja vigente (por CORRECCION o sembrado) | sin `hoja_ruta_id`, para poder liberarlo |
| CUSTODIA_REPARTIDOR | ASIGNADO | `hoja_ruta_id` (la vigente del bulto, cuyo repartidor es el actor) y `vehiculo_id`; sin hoja vigente no se recibe |
| CUSTODIA_REPARTIDOR | PENDIENTE_RECOGIDA (acta de recogida, H5) | sin hoja |
| TRANSFERENCIA | EN_PODER_REPARTIDOR | `hoja_ruta_id` (hoja del que recibe, no CERRADA), `vehiculo_id`, `entrega_repartidor_id` (usuario del custodio anterior); nunca `custodia_id` |
| TRANSFERENCIA | GUIA_CREADA (viaje troncal, H5) | sin hoja |

- Hoja vigente del bulto (`bultos.hoja_ruta_id`, parte de la proyección): ASIGNADO y TRANSFERENCIA la fijan con su
  `hoja_ruta_id`; DESASIGNADO la limpia; RETORNO_BODEGA la limpia (desde la fase 3.4, D-10, ADR-033 §2: los
  retornados de una hoja se cuentan por el payload del evento); todo evento que deja el bulto en un estado de
  inventario o por recibir la limpia; cualquier otro (CUSTODIA_REPARTIDOR, eventos de ruta, FALTANTE, terminales) la
  conserva. Solo la escribe `registrar_evento`.
- La salida del vehículo es una marca de la hoja de ruta (quién la autorizó, hora, kilometraje), no un evento del
  envío. El vehículo de cada etapa queda en el payload de ASIGNADO, CUSTODIA_REPARTIDOR y TRANSFERENCIA.
- No hay rechazo registrado ni indicador por repartidor (PR-11): si el repartidor no escanea un bulto, sigue ASIGNADO
  con custodia BODEGA y el coordinador lo desasigna o reasigna. Los únicos bloqueos de la fase son legales: SOAT, RTM,
  licencia y conductor autorizado del vehículo en la fecha de la hoja.

Nota de novedades y cierre de ruta (fase 3.4, ADR-033 §1). La regla de la fase era «sin filas nuevas»; su caso borde
(D-18) admite las que el cierre de ruta y la segunda visita necesitan, sin estados ni tipos de evento nuevos:

- FALTANTE también desde EN_PODER_REPARTIDOR, CON_NOVEDAD y REPROGRAMADO (D-11): la hoja cierra aunque el bulto
  perdido tuviera una novedad o no hubiera salido a ruta. El FALTANTE lo confirma el coordinador en el cierre, nunca es
  automático; el responsable (último custodio) queda en el `_servidor` del evento, como en 2.2.
- CON_NOVEDAD · INTENTO_FALLIDO → CON_NOVEDAD (D-05): otra visita el mismo día; la política de intentos cuenta un
  intento por día de Bogotá, no por evento.
- CON_NOVEDAD · INTENTO_EXITOSO (D-03) y FALTANTE · RETORNO_BODEGA (D-11) quedan confirmadas.
- NOVEDAD_DECISION sin cambio de estado sobre DISPONIBLE_ASIGNACION (D-06, D-08): el intento extra o la fecha acordada
  de un envío que ya está disponible se registran como decisión sin moverlo (tabla «Eventos sin cambio de estado»).
- REPROGRAMADO · ASIGNADO se conserva, pero solo con custodia BODEGA (un REPROGRAMADO llevado a bodega por una
  CORRECCION). El reprogramado que sigue con el repartidor (su caso normal: custodia `(igual)` desde CON_NOVEDAD) no
  se asigna a otra hoja ni a la misma: `registrar_evento` responde 409 `EN_PODER_REPARTIDOR` y la lectura de
  asignación da ese mismo resultado. Vuelve antes por RETORNO_BODEGA en el cierre de su hoja (D-10, D-11) y conserva
  su fecha acordada (revisión de código de 3.4, CR-02; enmienda de ADR-033).

Nota de recepción (fase 2.3). La recepción por relación de llegada, escaneo y acta es para las cuentas sin conector
IMILE; IMILE sigue recibiéndose con su archivo de llegada (IMILE_LLEGADA). No hay estados ni filas nuevas en la matriz.

- RELACION_IMPORTADA crea cada envío de la relación en GUIA_CREADA con custodia ALIADO. En esta fila «ALIADO» significa
  la cuenta que entrega la carga en bodega: el aliado o, en una cuenta DIRECTO u OCASIONAL, el remitente directo. La
  custodia no cambia de nombre por el tipo de cuenta (decisión de discreción documentada).
- Cada lectura registra RECEPCION_ESCANEO por bulto (GUIA_CREADA → RECIBIDO_BODEGA, custodia BODEGA). La primera
  RECEPCION_ESCANEO del envío (antes de ella ningún bulto había salido de GUIA_CREADA, PENDIENTE_RECOGIDA o
  EN_TRANSITO_A_LUCG) fija fecha_limite con la hora del servidor de ese evento y el contrato vigente en esa fecha en
  Bogotá (ADR-021; D-06 de 2.3.1, ADR-026); la hora del dispositivo se guarda en el evento como dato (regla 7) pero no
  mueve el plazo. IMILE_LLEGADA sigue usando el Scan Time de su archivo. Las siguientes recepciones del mismo envío y el
  acta no la mueven (D-14). Si una CORRECCION deshace todas las recepciones de un envío, la siguiente
  RECEPCION_ESCANEO es una nueva primera llegada y vuelve a fijar fecha_limite: decisión consciente, también en ADR-024.
- Identificación de la lectura (fase 2.3.1, ADR-026). Un código de bulto es único dentro de su envío, no en toda la
  cuenta: una cuenta puede repetir rótulos entre relaciones. La recepción busca primero en la relación que se está
  recibiendo, aunque el bulto ya esté recibido (así un daño o una doble lectura caen en el bulto correcto); después en
  las otras relaciones de la cuenta que siguen recibiendo; y en cada paso prefiere el bulto al envío. Si el código está
  por recibir en varias relaciones, la lectura no recibe nada (resultado AMBIGUO) y la consola ofrece abrir cada
  relación candidata. Si el envío trae código por bulto, leer su referencia o su guía LUCG no recibe ningún bulto
  (resultado LEER_CODIGO_BULTO) y la consola pide el rótulo de la caja, también cuando el envío tiene un solo bulto (D-05 de 2.3.1); sin códigos propios sigue D-05 de 2.3. Son
  resultados de la lectura, no estados: no registran eventos ni agregan filas a la matriz.
- Etiqueta LUCG (fase 2.4, ADR-027). Antes de ese orden, la lectura prueba la etiqueta LUCG (`guía-posición`, por
  ejemplo `LUCG000000123-02`): identifica un bulto único y nunca da AMBIGUO. Si el texto tiene el patrón pero no calza
  con un bulto, sigue el orden de ADR-026. Nunca se etiqueta ni se resuelve por etiqueta un bulto de una cuenta con
  conector.
- Captura rápida (fase 2.4, ADR-027). El formulario «Nuevo envío» y el envío de un sobrante usan los eventos existentes:
  ENVIO_CREADO (fila `(nuevo) · ENVIO_CREADO`, GUIA_CREADA con custodia REMITENTE) y, si la caja está aquí, un
  RECEPCION_ESCANEO por bulto en la misma transacción. No hay tipo de evento, estado ni filas nuevas en la matriz.
- Bultos no escaneados al cerrar (D-10): siguen GUIA_CREADA con custodia ALIADO, porque LUCG nunca los tuvo. El acta
  los lista como faltantes; no se registra FALTANTE, que imputa a un custodio de LUCG. En un envío de varios bultos con
  unos recibidos y otros no, A3 deja el envío CON_DIFERENCIA_RECEPCION, tanto durante la recepción como después del
  cierre. Si llegan después, se reciben normal y generan un acta complementaria.
- RECEPCION_CERRADA (D-11) se admite sin cambio de estado sobre GUIA_CREADA, RECIBIDO_BODEGA y
  CON_DIFERENCIA_RECEPCION (tabla «Eventos sin cambio de estado»): el acta cierra también envíos con bultos por recibir.
- IMILE_LLEGADA sobre un envío en GUIA_CREADA (D-03): la importación de relaciones rechaza las cuentas con conector
  IMILE, así que el caso no ocurre. Si ocurriera, la regla del conector queda como defensa: no cambia el estado y se
  registra con marca de conflicto para el coordinador.

## Diagrama

Flujo principal, sin comodines ni CORRECCION. En el acta manda la tabla, no el diagrama.

```mermaid
stateDiagram-v2
    [*] --> GUIA_CREADA: ENVIO_CREADO
    [*] --> PENDIENTE_RECOGIDA: ENVIO_CREADO
    [*] --> RECIBIDO_BODEGA: IMILE_LLEGADA
    GUIA_CREADA --> RECIBIDO_BODEGA: RECEPCION_ESCANEO
    GUIA_CREADA --> ANULADO: ANULADO
    PENDIENTE_RECOGIDA --> EN_TRANSITO_A_LUCG: CUSTODIA_REPARTIDOR
    EN_TRANSITO_A_LUCG --> RECIBIDO_BODEGA: RECEPCION_ESCANEO
    RECIBIDO_BODEGA --> DISPONIBLE_ASIGNACION: CLASIFICADO
    RECIBIDO_BODEGA --> CON_DIFERENCIA_RECEPCION: DIFERENCIA_RECEPCION
    RECIBIDO_BODEGA --> BLOQUEADO_BODEGA: BLOQUEADO
    RECIBIDO_BODEGA --> EN_DEVOLUCION: LOTE_DEVOLUCION
    BLOQUEADO_BODEGA --> DISPONIBLE_ASIGNACION: DESBLOQUEADO
    DISPONIBLE_ASIGNACION --> ASIGNADO: ASIGNADO
    ASIGNADO --> EN_PODER_REPARTIDOR: CUSTODIA_REPARTIDOR
    EN_PODER_REPARTIDOR --> EN_RUTA: RUTA_INICIADA
    EN_RUTA --> ENTREGADO: INTENTO_EXITOSO
    EN_RUTA --> ENTREGADO_PARCIAL: INTENTO_PARCIAL
    EN_RUTA --> CON_NOVEDAD: INTENTO_FALLIDO
    EN_RUTA --> DEVUELTO_BODEGA: RETORNO_BODEGA
    EN_RUTA --> FALTANTE: FALTANTE
    CON_NOVEDAD --> REPROGRAMADO: REPROGRAMADO
    REPROGRAMADO --> EN_RUTA: RUTA_INICIADA
    DEVUELTO_BODEGA --> EN_DEVOLUCION: LOTE_DEVOLUCION
    EN_DEVOLUCION --> DEVUELTO_REMITENTE: DEVUELTO
    DISPONIBLE_ASIGNACION --> ENTREGADO_TRANSPORTADOR_TERCERO: ENTREGA_TRANSPORTADOR_TERCERO
    ENTREGADO --> [*]
    DEVUELTO_REMITENTE --> [*]
    ENTREGADO_TRANSPORTADOR_TERCERO --> [*]
    SINIESTRADO --> [*]
    ANULADO --> [*]
```
