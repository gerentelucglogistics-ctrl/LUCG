---
name: lucg-dominio
description: Glosario, estados, transiciones y reglas de custodia de la plataforma LUCG. Cárgala antes de tocar envíos, bultos, eventos, rutas, bodega, novedades o devoluciones, o cuando aparezca un término del dominio.
---

# Dominio LUCG

## Términos (usar exactamente estos)
- **Cuenta**: quien contrata y paga (aliado, cliente directo, ocasional, tienda). Nunca "cliente" a secas.
- **Aliado**: cuenta transportadora que entrega carga con sus propias guías (IMILE).
- **Remitente** / **Destinatario** / **Receptor** (quien firmó efectivamente).
- **Envío**: servicio de entrega de uno o más **bultos** a un destinatario. Guía LUCG + referencias externas.
- **Referencia externa**: guía del aliado, número de pedido o referencia del remitente. El escáner resuelve cualquiera.
- **Relación de llegada**: lo que una cuenta anuncia que entregará. No confundir con el manifiesto de carga del RNDC.
- **Acta de recepción** / **acta de devolución** / **acta de recogida**.
- **Viaje troncal**: trayecto Medellín–Urabá o entre municipios (no "despacho").
- **Hoja de ruta**: trabajo de un repartidor en una fecha. **Custodia**: quién tiene físicamente el bulto.
- **Intento**, **Novedad** (causa por la que no avanza), **Reclamación/PQR**, **Recaudo** (dinero de terceros), **Cargo**, **Prefactura**, **Liquidación**, **Evento**.
- **En clasificación**: es el evento CLASIFICADO (asigna zona), no un estado; «Recibido sin clasificar» es RECIBIDO_BODEGA (D-07).
- **Pendiente de reintento**: REPROGRAMADO cuando el evento trae fecha acordada; sin fecha se muestra «Reprogramado» (D-08).
- **Vencido**: envío pendiente cuya fecha límite ya pasó respecto de la hora actual; la multa estimada crece hasta ahora (fase 1.3).
- **Entregado tarde**: envío entregado después de su fecha límite; su retraso y su multa quedan fijos en la hora de entrega.
- **Sin plazo**: envío sin fecha límite (por ejemplo, entregado sin relación de llegada registrada); no entra en vencidos, tarde ni multa.
- **Hallazgo de calidad**: resultado de un control de calidad sobre una entrega importada (WEB_SIN_APP, SIN_COORDENADAS, MISMO_PUNTO, RAFAGA, RECEPTOR_OTROS_SIN_NOMBRE, FUERA_HORARIO, OFFLINE_TARDIO, MUNICIPIO_DISTINTO); es derivado y recalculable, no es un evento ni una marca.
- **Equivalencia de repartidor**: relación confirmada por una persona entre el nombre del repartidor que trae un aliado, normalizado, y un repartidor de LUCG; la plataforma sugiere y nunca confirma sola.
- **No liquidable**: equivalencia confirmada sin repartidor, con motivo, para quien no es de LUCG; sus entregas no generan cargo.
- **Entrega sin tarifa (repartidor)**: entrega de un repartidor confirmado sin tarifa vigente en su fecha; no genera cargo hasta que se cargue la tarifa. No es el «Envío sin tarifa», que es del precio que se cobra a la cuenta.
- **Cargo de reverso**: cargo de signo contrario que anula otro, registrado como CORRECCION con motivo; el original no se edita.
- **Periodo de liquidación**: mes calendario de Bogotá según la fecha de la entrega; se cierra de forma explícita y queda congelado.
- **Corte**: último instante del mes en Bogotá; los pendientes, vencidos y la multa del reporte de cierre IMILE se miden a esa hora, así da lo mismo cerrar el día 2 o el día 5 (ADR-018).
- **Reporte de cierre IMILE**: reporte del mes por cuenta (entregas por municipio y repartidor, pendientes, vencidos y entregados tarde al corte, multa estimada) que se congela con huella en la misma transacción que cierra el periodo de liquidación; cerrado, nunca se recalcula (ADR-018).
- **Verificación previa**: ítems que la API revisa en todas las cuentas antes de cerrar el mes; bloquean las importaciones sin terminar y los DA con entregas sin confirmar, y solo avisan las entregas sin tarifa o sin DA, los repartidores sin documento y la multa por confirmar.
- **De periodo anterior**: cargo cuya entrega es de un periodo ya cerrado y que se liquida en el primer periodo abierto con su fecha real. En la lista de facturables es el envío cuyo hecho es de un mes anterior al de la lista: entra en el primer mes por confirmar con su fecha real (ADR-036).
- **Bodega**: lugar físico de LUCG donde se reciben y guardan bultos; catálogo `app.bodegas` con código estable y descripción editable. La principal es `APARTADO` («Bodega principal Apartadó»).
- **Estado por bulto**: cada bulto tiene su propio estado y su custodia; la matriz de transiciones se aplica a cada bulto.
- **Estado agregado del envío**: estado y custodia del envío derivados de los de sus bultos con la tabla de agregación de `docs/dominio/transiciones.md`; con un bulto, son los del bulto.
- **Cadena de custodia**: tramos derivados de los eventos de un envío o bulto: quién lo tuvo (tipo e id), desde cuándo, hasta cuándo, con qué evento y qué actor; no se escribe a mano.
- **Responsable del faltante**: custodio anterior (tipo e id) que el evento FALTANTE guarda aunque la custodia pase a NINGUNA; la liquidación lo lee de ahí.
- **Referencia de la cuenta**: referencia externa con la que una cuenta sin conector (por ejemplo, un cliente directo) identifica un envío en su relación de llegada; tipo `referencia_cuenta`. El escáner la resuelve como cualquier referencia externa.
- **Faltante de recepción**: bulto anunciado en la relación que no se escaneó al cerrar; sigue por recibir con custodia de la cuenta; no es el evento FALTANTE (ADR-024).
- **Sobrante**: código leído en la recepción que no pertenece a ninguna relación abierta de la cuenta; es un renglón del acta con observación y foto opcional y por sí solo no crea envío. Una lectura desconocida no crea un sobrante sola: el operador lo confirma (ADR-024).
- **Sobrante con envío**: sobrante para el que el operador de bodega creó el envío desde la recepción, con todos sus bultos presentes ya recibidos; en el acta sigue siendo un SOBRANTE, ahora con su guía LUCG (ADR-027).
- **Etiqueta LUCG**: rótulo que LUCG imprime para un bulto sin código propio, con el código `guía-posición` (por ejemplo `LUCG000000123-02`) en Code128 y QR; identifica un bulto único y se deriva, nunca se guarda. Nunca se etiqueta un bulto de un aliado con conector (IMILE) (ADR-027).
- **Relación de captura**: relación de llegada sin archivo (origen CAPTURA) donde entra lo capturado en la consola con «Nuevo envío»; una sola abierta por cuenta, y su acta es la constancia de mostrador (ADR-027).
- **Acta complementaria**: acta de recepción adicional de una relación ya cerrada una vez, por bultos que llegaron después; cada acta (la principal y las complementarias) se congela con huella y tiene su propio plazo de aceptación (ADR-024).
- **Aceptación tácita**: el acta queda aceptada (ACEPTADA_TACITA) si la cuenta no la objeta dentro de las 24 horas corridas desde que el proveedor de correo aceptó la notificación; la marca un periódico del worker (ADR-024).
- **Objeción del acta**: respuesta de la cuenta, por correo, que no acepta el acta; el coordinador la registra en la consola con la hora de recepción y el acta queda OBJETADA hasta resolverla (RESUELTA). No crea estados operativos: lo que implique sobre los envíos se hace con los eventos existentes (ADR-024).
- **Zona**: zona de reparto de un envío (catálogo `app.zonas`, una por municipio mientras no haya subzonas); la asigna el evento CLASIFICADO, la propone la plataforma por municipio y la confirma el operador; solo cambia con una CORRECCION. Todo bulto DISPONIBLE_ASIGNACION pertenece a un envío con zona (ADR-028).
- **Conteo de inventario**: sesión por escaneo en una bodega (total o filtrada por cuenta o zona) que compara lo físico con lo lógico al cierre y deja un reporte congelado con huella (presentes, no encontrados, encontrados fuera de inventario, no identificados, movidos durante el conteo y fuera del filtro); es un documento, no registra eventos (ADR-028).
- **Retenido**: bulto en BLOQUEADO_BODEGA con un motivo de `motivos_bloqueo`; no se asigna a ruta hasta que el coordinador lo desbloquea con observación. Retener un envío retiene todos sus bultos que lo admiten (ADR-028).
- **No ubicado**: motivo de bloqueo NO_UBICADO («No ubicado en conteo») para un bulto que la plataforma tiene en bodega y un conteo cerrado no encontró; es un motivo de catálogo, no un estado (ADR-028).
- **Vehículo**: vehículo de reparto del catálogo `app.vehiculos` (placa única, tipo, capacidad en bultos, propietario LUCG, repartidor o proveedor, categoría de licencia requerida, vencimientos de SOAT y RTM, activo o inactivo); es de la operación de LUCG, sin cuenta. Con SOAT o RTM vencidos o sin fecha en la fecha de la hoja no se pone en una hoja de ruta: es un requisito legal, no una sanción (ADR-029).
- **Conductor autorizado**: repartidor que puede llevar un vehículo; una hoja solo admite un vehículo cuyo conductor esté autorizado y tenga licencia vigente de una categoría que incluya la requerida por el vehículo (ADR-029).
- **Vehículo por defecto**: el vehículo que la hoja de ruta de un repartidor toma al crearse; uno por repartidor y siempre entre los que tiene autorizados. Se puede cambiar mientras la hoja está ABIERTA (ADR-029).
- **Estados de la hoja de ruta**: ABIERTA (al crearla; se asignan y desasignan bultos y se puede cambiar el vehículo), EN_CURSO (desde la salida; se puede seguir asignando para una recarga) y CERRADA (la pone el cierre de ruta). Son estados de un documento, no del envío. Hay una hoja por repartidor y fecha de Bogotá (ADR-029).
- **Salida**: marca de la hoja de ruta que registra quién autorizó la salida del vehículo, la hora (servidor y dispositivo) y el kilometraje opcional, y pasa la hoja a EN_CURSO; no es un evento del envío. El regreso se registra al cerrar la ruta (ADR-029).
- **Hoja vigente**: hoja de ruta en la que está un bulto, derivada de sus eventos: ASIGNADO y TRANSFERENCIA la fijan, DESASIGNADO, el retorno a bodega (RETORNO_BODEGA, desde 3.4) y la vuelta a inventario la limpian; FALTANTE la conserva; no se escribe a mano (ADR-029, ADR-033).
- **Teléfono registrado**: el teléfono desde el que un repartidor usa la app, registrado en la API y ligado a su sesión de ingreso. Hay uno **activo** por repartidor; al registrar otro, el anterior queda **reemplazado**, y el coordinador puede dejarlo **revocado** (perdido, robado, cambio de equipo) con un motivo. Un teléfono reemplazado o revocado no hace escrituras nuevas, pero sube lo que ya tenía en la cola; revocar no es una sanción (ADR-030).
- **Cola local**: lo que el repartidor registró en el teléfono sin red (recepción por escaneo, inicio de ruta, entrega, novedad y reprogramación) y que sube solo cuando hay señal; el servidor decide cada ítem con `registrar_evento` y reenviar nunca duplica (ADR-030).
- **Ruta descargada**: copia en el teléfono de la hoja de ruta de hoy con los datos mínimos para entregar (guía y rótulo, destinatario, teléfono, dirección, municipio, zona, indicaciones y recaudo); lleva fecha y versión, se refresca sola con red y la del servidor manda. Se borra al cambiar de día o al salir, solo si no quedan pendientes (ADR-030).
- **No se pudo subir**: ítem de la cola local que el servidor rechazó, con su motivo en palabras simples; no se reintenta solo y queda en el teléfono hasta que el repartidor lo ve. No es un estado del envío (ADR-030).
- **Entrega** (ítem de la cola): lo que el repartidor registra en la app al entregar uno o varios bultos de un envío a un receptor, con una sola evidencia (receptor, documento digitado, firma, fotos, punto y recaudo si aplica); en el servidor es un INTENTO_EXITOSO por bulto más el RECAUDO_COBRADO, y entra completa o se rechaza completa. La entrega parcial deja los demás bultos EN_RUTA y el envío ENTREGADO_PARCIAL (ADR-031).
- **Evidencia de entrega**: foto (de 1 a 3, solo de cámara, con marca de agua de guía y hora) o firma del receptor que respalda una entrega; se declara con el ítem y sube después a Storage privado, y se ve solo con URL firmada. Mientras falte alguna, la prueba está incompleta, pero el estado del envío no cambia. Nunca una foto del documento (ADR-031).
- **Recaudo en poder del repartidor**: efectivo de recaudo que un repartidor cobró en sus entregas y aún no legalizó en caja; se deriva de los RECAUDO_COBRADO de envíos que siguen COBRADO, por hoja de ruta y repartidor, y nunca se escribe a mano (ADR-031).
- **Entregado por LUCG**: marca de envío `entregado_por_lucg` que pone la derivación cuando un repartidor de LUCG lo entrega en la app (INTENTO_EXITOSO de usuario); con ella, la entrega que después trae el archivo de IMILE confirma sin conflicto y la entrega cuenta una vez (ADR-032).
- **Novedad** (ítem de la cola): lo que el repartidor registra en la app cuando no pudo entregar un envío: una causa del catálogo, con la foto o la nota que esa causa exige y el punto si la ruta está iniciada; en el servidor es un INTENTO_FALLIDO por cada bulto del envío que siga en ruta, y entra completa o se rechaza completa. No se deshace en el teléfono (ADR-033).
- **Intentos agotados**: marca derivada, no estado, de un envío no entregado que ya usó los intentos del contrato (`intentos_max`, un intento por día de Bogotá) o cuya ventana (`intentos_ventana_dias`, contada desde el primer intento, días calendario) ya pasó; se calcula en lectura porque depende del reloj y nunca se guarda. Bloquea asignarlo a una hoja (`INTENTOS_AGOTADOS`) hasta que el coordinador autoriza un intento extra con motivo (ADR-033).
- **Fecha acordada**: fecha que el destinatario acordó para el siguiente intento, registrada con REPROGRAMADO por el repartidor o el coordinador (o con la decisión del coordinador sobre un envío en bodega); se deriva del último registro posterior al último intento, solo se muestra y orienta la próxima asignación, y no crea la hoja de ese día (ADR-033).
- **Cierre de ruta**: sección de la hoja de ruta en la consola donde bodega escanea el retorno de todo lo no entregado (RETORNO_BODEGA; si quedan intentos y la causa no es daño, el envío queda disponible para otra hoja), el coordinador confirma el FALTANTE de lo que no volvió con observación y se legaliza el recaudo; la hoja no se cierra con bultos sin resolver (ADR-033).
- **Regreso del vehículo**: marca de la hoja de ruta, espejo de la salida, que registra quién recibió, la hora (servidor y dispositivo) y el kilometraje opcional, desasigna lo asignado que nunca se recogió y pasa la hoja a CERRADA; no es un evento del envío. Con la hoja CERRADA lo que suba después del teléfono se rechaza (ADR-029, ADR-033).
- **Conflicto de sincronización**: rechazo de negocio de un ítem de la cola del teléfono (por ejemplo una entrega que sube después de que la hoja quedó CERRADA) que el servidor conserva completo, con sus evidencias, uno por ítem; queda ABIERTO, APLICADO o DESCARTADO. No es un evento ni un estado del envío; los rechazos técnicos no son conflictos (ADR-034).
- **Bandeja de conflictos**: sección «Conflictos» de la consola del coordinador donde se revisan los conflictos de sincronización y se resuelven con motivo: «Aplicar» (solo entregas; registra una CORRECCION a ENTREGADO con la prueba y el recaudo del teléfono) o «Descartar». Bodega y las cuentas no la ven (ADR-034).
- **Legalización del recaudo**: confirmación, por envío, de que quien recibe el dinero en caja recibió el efectivo que el repartidor cobró (RECAUDO_LEGALIZADO, recaudo COBRADO → LEGALIZADO); lo no confirmado sigue en poder del repartidor y no impide cerrar la hoja (ADR-033).
- **Por devolver**: marca, no estado, de un envío que el coordinador decidió devolver a su cuenta y cuyo lote no se ha cerrado; no se asigna a una hoja de ruta. La decisión lleva motivo y se puede cancelar hasta cerrar el lote (ADR-035).
- **Lote de devolución**: bultos de una sola cuenta que bodega arma por escaneo para devolverlos juntos; al cerrarlo pasan a EN_DEVOLUCION y el contenido queda fijo. Sus estados son de un documento, no del envío: ABIERTO, CERRADO, LISTO_PARA_RECOGER, CON_SALIDA, CON_DIFERENCIAS, RECIBIDO, SIN_RECIBO y ANULADO (ADR-035).
- **Acta de devolución**: lista de lo que se devuelve en un lote (guía, referencia, bultos y motivo), congelada con huella al cerrarlo; el recibo se registra aparte y no la cambia (ADR-035).
- **Recibo de la devolución**: registro del coordinador con el acta firmada adjunta, quién recibió y la fecha; genera DEVUELTO por cada bulto recibido. No hay aceptación tácita (ADR-035).
- **Diferencia de la devolución**: bulto que salió en un lote y no llegó con el recibo; sigue EN_DEVOLUCION hasta que aparece y se confirma, o se declara el siniestro (ADR-035).
- **Reporte diario**: correo con totales y Excel que cubre un día de Bogotá de una cuenta que lo tiene activo en su contrato; una vez emitido no cambia. Sus estados son de un documento, no del envío: PENDIENTE, ENVIADO, FALLIDO y SIN_CONTENIDO (ADR-036).
- **Registrada después**: marca de un movimiento del reporte diario cuyo día es anterior al día cubierto y que no salió en un reporte anterior; conserva su fecha real (ADR-036).
- **Lista de facturables**: envíos que se cobran a una cuenta en un mes; cada envío se cobra en una sola. Muestra el valor de cada envío y el total, antes de impuestos, y no es una factura; las confirmadas antes de la fase 5.1 no traen valores. Es **Borrador** mientras se recalcula y **Confirmada** cuando queda congelada con huella, y no se recalcula ni se reabre (ADR-036, ADR-040).
- **Por revisar**: envío que sigue FACTURABLE pero cuyo hecho deshizo una CORRECCION, o cuya historia no se puede leer; no suma en la lista de facturables y no es un estado del envío (ADR-036).
- **Reconteo**: conteo independiente desde los eventos que se compara con el reporte diario: PENDIENTE, COINCIDE o CON_DIFERENCIAS; una diferencia se muestra y no cambia el reporte (ADR-036).
- **Por vencer**: envío pendiente que no ha vencido y al que le quedan `semaforo_amarillo_horas` o menos; en listas, tarjetas y contadores no incluye los que están en devolución. En una PQR son 3 días hábiles o menos (ADR-037).
- **PQR**: petición, queja, reclamo o solicitud sobre datos personales que LUCG registra con su plazo legal; no cambia en plural y nunca se borra (ADR-037).
- **Clase de la PQR**: «Petición», «Queja», «Reclamo», «Consulta de datos personales» o «Reclamo de datos personales» (PETICION, QUEJA, RECLAMO, CONSULTA_DATOS, RECLAMO_DATOS); el «Reclamo» exige envío (ADR-037).
- **Estado de la PQR**: ABIERTA (registrada, sin respuesta), REABIERTA (la persona recurrió y corre un plazo nuevo) o CERRADA (con respuesta registrada). Son estados de un documento, no del envío; investigar no es un estado (ADR-037).
- **Tablero Operación**: primera pantalla del coordinador, con todas las cuentas y filtro por una; abre con lo que pide atención (ADR-037).
- **Por atender**: los envíos vencidos más los que están por vencer sin asignar, de todas las cuentas; es el contador del menú (ADR-037).
- **Sin asignar**: envío no terminal, fuera de devolución, con al menos un bulto no terminal, distinto de FALTANTE y sin hoja vigente; no dice dónde está el envío (ADR-037).
- **Indicadores**: cifras por repartidor, municipio y cuenta, en bultos, con su fórmula y su fecha a la vista; sin ranking, total, promedio ni color (ADR-037).
- **Tramo**: tiempo que una persona tuvo un bulto, derivado de sus eventos; una transferencia pasa el tramo a quien lo recibe (ADR-037).
- **Entrega sin hoja de ruta**: entrega que llegó en el archivo de IMILE sin recepción por escaneo del repartidor; suma en entregados y en cumplimiento de plazo, no en la entrega sobre recibidos (ADR-037).
- **Día hábil**: día que no es sábado, domingo ni festivo de Colombia; con él se cuentan los plazos de PQR y los de entrega en días hábiles (ADR-037).
- **Cruce diario**: comparación de un día de Bogotá entre los archivos originales de IMILE, lo que tiene la plataforma y lo que registraron bodega y los repartidores; es un documento, no registra eventos ni cambia envíos (ADR-038).
- **Tarifa de la cuenta**: lo que LUCG cobra a una cuenta por un envío, con vigencia: precio base, kilos incluidos, kilo adicional, bulto adicional, devolución y excepciones por destino. Los valores son pesos enteros antes de impuestos. No es la tarifa del repartidor ni el `flete_por_envio` del contrato (ADR-040).
- **Tarifa general**: la de LUCG para las cuentas que no son aliados y no tienen tarifa propia; nunca se aplica a un aliado (ADR-040).
- **Precio del envío**: valor guardado en el envío con su desglose; solo cambia con un recálculo registrado. Son pesos enteros antes de impuestos (ADR-040).
- **Situación del precio**: PRECIO_AL_LLEGAR (aliado que aún no se ha aceptado), CON_PRECIO o SIN_TARIFA; no son estados del envío (ADR-040).
- **Envío sin tarifa**: envío que se opera sin precio porque ninguna tarifa le aplica o porque le falta el municipio que la tarifa necesita. No es la «Entrega sin tarifa (repartidor)», que es de la liquidación (ADR-040).
- **Envío sin peso**: envío cobrado con el precio base porque su tarifa cobra kilo adicional y no hay peso registrado (ADR-040).
- **Servicio**: lo que LUCG presta por un envío, de un catálogo de códigos estables; hoy solo `ULTIMA_MILLA` («Última milla») (ADR-040).
- **Diferencia del cruce**: guía en la que las fuentes del cruce no coinciden; no es la diferencia de recepción, la de devolución ni la del reconteo (ADR-038).
- **Causa de la diferencia**: explicación que una persona anota a una diferencia del cruce, con código de catálogo y nota obligatoria; no es la causa de una novedad (ADR-038).
- **Error de la plataforma**: causa de una diferencia del cruce que hace volver a empezar los días seguidos, una vez corregido (ADR-038).
- **Días seguidos**: días de operación consecutivos sin diferencias sin explicar; la meta de la compuerta H4 son diez. En pantalla se dice «Días seguidos», ni «racha» ni «conciliación», y el verbo es «sumar» (ADR-038).
- **Copia de seguridad**: copia cifrada, fuera de Supabase y a nombre de LUCG, de la base completa de cada día y de los archivos de Storage que falten en ella (ADR-039).

## Estados operativos del envío (lista cerrada)
GUIA_CREADA, PENDIENTE_RECOGIDA, EN_TRANSITO_A_LUCG, RECIBIDO_BODEGA, CON_DIFERENCIA_RECEPCION,
DISPONIBLE_ASIGNACION, BLOQUEADO_BODEGA, ASIGNADO, EN_PODER_REPARTIDOR, EN_RUTA, ENTREGADO,
ENTREGADO_PARCIAL, CON_NOVEDAD, REPROGRAMADO, DEVUELTO_BODEGA, FALTANTE, EN_DEVOLUCION,
DEVUELTO_REMITENTE, ENTREGADO_TRANSPORTADOR_TERCERO, SINIESTRADO, ANULADO.

Estados independientes: recaudo (NO_APLICA, PENDIENTE, COBRADO, LEGALIZADO, GIRADO) y
facturación (NO_FACTURABLE, FACTURABLE, PREFACTURADO, FACTURADO).

## Transiciones permitidas (resumen; la matriz completa vive en `docs/dominio/transiciones.md` y desde 1.1 en `apps/api/app/modules/envios/estados.py`)
Defaults adoptados por el desarrollador el 2026-12-02 (sin entrevista a LUCG), por confirmar con LUCG en el acta de 0.2. Todo lo que no está en la matriz es inválido.
- GUIA_CREADA → RECIBIDO_BODEGA | EN_TRANSITO_A_LUCG (entrega al vehículo troncal) | ANULADO
- PENDIENTE_RECOGIDA → EN_TRANSITO_A_LUCG | RECIBIDO_BODEGA | ANULADO (la guía nace PENDIENTE_RECOGIDA si el servicio incluye recogida)
- EN_TRANSITO_A_LUCG → RECIBIDO_BODEGA
- RECIBIDO_BODEGA → DISPONIBLE_ASIGNACION (evento CLASIFICADO) | CON_DIFERENCIA_RECEPCION | BLOQUEADO_BODEGA | EN_DEVOLUCION
- CON_DIFERENCIA_RECEPCION → DISPONIBLE_ASIGNACION | BLOQUEADO_BODEGA | EN_DEVOLUCION
- DISPONIBLE_ASIGNACION → ASIGNADO | BLOQUEADO_BODEGA | EN_DEVOLUCION | ENTREGADO_TRANSPORTADOR_TERCERO
- BLOQUEADO_BODEGA → DISPONIBLE_ASIGNACION | EN_DEVOLUCION
- ASIGNADO → EN_PODER_REPARTIDOR | DISPONIBLE_ASIGNACION (desasignar)
- EN_PODER_REPARTIDOR → EN_RUTA | DEVUELTO_BODEGA | FALTANTE (transferencia: sigue EN_PODER_REPARTIDOR, cambia custodia)
- EN_RUTA → ENTREGADO | ENTREGADO_PARCIAL | CON_NOVEDAD | DEVUELTO_BODEGA | FALTANTE
- ENTREGADO_PARCIAL → ENTREGADO | DEVUELTO_BODEGA | FALTANTE
- CON_NOVEDAD → REPROGRAMADO | ENTREGADO | DISPONIBLE_ASIGNACION | DEVUELTO_BODEGA | FALTANTE (otra novedad el mismo día sigue CON_NOVEDAD)
- REPROGRAMADO → EN_RUTA | ASIGNADO | DEVUELTO_BODEGA | FALTANTE
- DEVUELTO_BODEGA → DISPONIBLE_ASIGNACION | EN_DEVOLUCION | BLOQUEADO_BODEGA
- FALTANTE → DEVUELTO_BODEGA (el bulto aparece)
- EN_DEVOLUCION → DEVUELTO_REMITENTE
- SINIESTRO (declarado por IMILE o por la cuenta): desde cualquier no terminal → SINIESTRADO, y genera el cargo PERDIDO (D-15).
- Terminales: ENTREGADO, DEVUELTO_REMITENTE, ENTREGADO_TRANSPORTADOR_TERCERO, SINIESTRADO, ANULADO. Solo salen por un evento CORRECCION.
- IMILE (actor CONECTOR): IMILE_LLEGADA crea el envío en RECIBIDO_BODEGA; IMILE_ENTREGA lleva a ENTREGADO desde cualquier no terminal o crea el envío ya entregado.

## Reglas de custodia
- La custodia cambia solo con escaneo de quien recibe (bodega, repartidor) o con evento del conector.
- Asignar no mueve custodia. Transferir exige red y escaneo del que recibe.
- TRANSFERENCIA entre repartidores no cambia el estado (sigue EN_PODER_REPARTIDOR). La única excepción es la entrega al vehículo del viaje troncal (GUIA_CREADA → EN_TRANSITO_A_LUCG, custodia VEHICULO_TRONCAL), por confirmar con gerencia (igual que `docs/dominio/transiciones.md`).
- Un bulto que no aparece al cerrar ruta pasa a FALTANTE con responsable = último custodio.
- El custodio se verifica: una custodia BODEGA exige una bodega activa del catálogo y una custodia REPARTIDOR un repartidor activo; sin custodio válido no se registra nada.
- En CUSTODIA_REPARTIDOR y TRANSFERENCIA el actor es quien recibe: el repartidor que queda con el bulto (los eventos del conector quedan exentos).

## Reglas por cuenta (viven en `contratos.reglas`, nunca en código)
intentos_max, intentos_ventana_dias, plazo_dias, plazo_habiles, plazo_corte, multa, riesgo_perdido_dias,
semaforo_amarillo_horas, ventana_horaria, evidencias_requeridas, receptores_permitidos,
firma_delegada_permitida, recaudo_permitido, evento_facturable, formato_reporte
(los nombres intentos_ventana_dias, plazo_corte, multa, riesgo_perdido_dias y semaforo_amarillo_horas son propuestos; los fija 1.1).
Valor por defecto: 3 intentos en 3 días. IMILE: plazo de 2 días calendario que vence a las 23:59 America/Bogota (por confirmar con el contrato); perdido lo declara IMILE.

## Qué nunca se hace
- Escribir `estado_operativo` a mano. Editar o borrar eventos. Reetiquetar bultos de IMILE ni de ningún aliado con conector (la etiqueta LUCG es solo para cuentas sin conector).
- Usar "paquete" en código o UI: es envío o bulto.
