# Reglas del contrato IMILE (borrador para firma)

Cada regla vive como clave en `contratos.reglas` de la cuenta IMILE, no en el código: cambiar un valor es editar el contrato, no desplegar. El nombre exacto de las claves lo fija la fase 1.1; los valores de aquí son la propuesta por defecto y los siembra el plan 04. Ningún valor de dinero se escribe en este documento.

## Plazo

Decisión D-12. El envío vence a las 23:59 (America/Bogota) del 2.º día calendario después del `Scan Time` de llegada. El instante se guarda en UTC (regla 7) y se muestra en hora de Bogotá.

- `plazo_dias: 2`
- `plazo_habiles: false`
- `plazo_corte: "fin_de_dia"` (alternativa `"horas"`: 48 horas exactas desde la llegada)

Ejemplo sin datos reales: llegada el martes a las 10:00, vence el jueves a las 23:59 hora de Bogotá.

Si el contrato resulta en días hábiles («por confirmar: gerencia»), el calendario de festivos ya existe desde la fase 4.3 (ADR-037). No cambia a IMILE mientras su contrato cuente días calendario.

Borde de las 23:59 (fase 1.3): la fecha límite es 23:59:00 de Bogotá, no 23:59:59 ni 24:00. Una entrega a las 23:59:30 del último día es tarde por 30 s y, con FIJO_POR_DIA, cuesta 1 día de multa. En 1.3 no se corrige, porque la regla firmada dice «vence a las 23:59»; queda como pregunta para LUCG «por confirmar: gerencia».

## Contrato IMILE

Decisión D-13. El contrato no está disponible. Pedirlo es la primera pregunta de la guía de gerencia: multas, valor por perdido, plazo, intentos, exportaciones de fallidos y devoluciones.

## Multa

Decisión D-14. La multa es parametrizable y llega sin valor: `multa: {"tipo": null, "valor": null}`.

Tipos admitidos:

- `FIJO_POR_ENVIO`: valor fijo por envío vencido.
- `FIJO_POR_DIA`: valor fijo por día de retraso.
- `PORCENTAJE_FLETE`: porcentaje del flete.

Sin valor cargado no se calcula multa estimada; la fase 1.3 muestra los vencidos sin monto «por confirmar: gerencia».

### Estimación en 1.3

La multa se estima sobre dos grupos (D-06 de 1.3):

- los pendientes vencidos: la multa crece hasta la hora actual;
- los entregados tarde: la multa queda fija en la hora de entrega.

Fórmulas por envío (D-07 de 1.3), con `retraso` = hora de corte (ahora o la entrega) menos `fecha_limite`:

- `FIJO_POR_ENVIO`: `valor`, una vez por envío vencido o tarde.
- `FIJO_POR_DIA`: `valor × días`, con `días = ceil(retraso / 24 h)`. El día iniciado cuenta: un minuto después de la fecha límite ya es 1 día.
- `PORCENTAJE_FLETE`: `flete_por_envio × valor / 100`.

Supuestos que hay que confirmar con gerencia:

- A1: en PORCENTAJE_FLETE, `valor` va en escala 0–100 (10 = 10 %) y se aplica una vez por envío, sin multiplicar por días.
- A2: el monto se redondea por envío a 0,01 con HALF_UP, y el total es la suma de los montos ya redondeados.
- A3: se usa el contrato vigente hoy, no el de la fecha de entrega. No hay histórico de contratos (D-18 de 1.3), así que una estimación vieja cambia si cambia el contrato.

Cuando falta `multa.tipo`, `multa.valor` o, en PORCENTAJE_FLETE, `flete_por_envio`, no hay monto: el reporte dice «por confirmar: gerencia» y sigue listando los vencidos (D-06 y D-08 de 1.3).

## Perdidos

Decisión D-15. «Perdido» lo declara IMILE; el sistema no lo decide por tiempo. Cuando llega el reclamo o el descuento, el coordinador registra el evento SINIESTRO (el envío pasa a SINIESTRADO) con el valor cobrado y se genera el cargo PERDIDO.

La plataforma solo alerta «riesgo de perdido» para los envíos con más de `riesgo_perdido_dias` días sin cierre. Sin valor por defecto (`null`) «por confirmar: gerencia».

## Intentos

Decisión D-16. Defecto general: 3 intentos en 3 días (informe §1.8), es decir `intentos_max: 3` e `intentos_ventana_dias: 3`. IMILE propone lo mismo. El `intentos_max: 2` del seed actual se corrige en el plan 04. En H1 casi no pesa, porque los intentos IMILE ocurren en su aplicación «por confirmar: gerencia».

## Novedad y plazo

Decisión D-17. El plazo no se pausa por novedad. El reporte de vencidos separa los envíos con novedad de origen DESTINATARIO o REMITENTE (columna `origen` de la causa, D-18) para que LUCG discuta multas con IMILE.

R54: la novedad es visible para la cuenta desde el primer intento fallido (evento INTENTO_FALLIDO).

En 1.3 la columna `origen_novedad` del reporte de vencidos ya existe en el contrato de salida, pero sale vacía: en H1 ningún evento IMILE trae causa de novedad (D-10 de 1.3). Se llena cuando H3 defina la causa del intento fallido.

## Semáforo

Informe §1.7: verde dentro de plazo; amarillo cuando faltan `semaforo_amarillo_horas` o menos (propuesta 24); rojo vencido. Siempre se muestra la fecha límite y el tiempo restante o transcurrido, no solo el color «por confirmar: gerencia».

## Controles de calidad (1.3)

Los hallazgos se calculan sobre los eventos IMILE_ENTREGA y se guardan en `app.hallazgos_calidad`, una tabla derivada que se recalcula por cuenta y por día de entrega en Bogotá. No son eventos ni marcas del envío. Los umbrales salen de `controles_calidad`; si falta la clave o un control, rige el valor por defecto del código (D-12 de 1.3).

- `WEB_SIN_APP`: el `origen_datos` normalizado de la entrega es «web».
- `SIN_COORDENADAS`: no hay coordenadas de la foto ni coordenadas reportadas (las dos en null).
- `MISMO_PUNTO`: por (DA, día) se marca la entrega si hay más de `max_por_dia` entregas del grupo a `radio_m` metros o menos de ella, contándola a ella. Se usa el punto de la foto o, si no hay, el reportado.
- `RAFAGA`: dos entregas consecutivas del mismo DA y el mismo día separadas por menos de `min_segundos`; se marcan las dos.
- `RECEPTOR_OTROS_SIN_NOMBRE`: `tipo_receptor` es OTRO o `relacion_firmante` es «otros», y `firmante` está vacío.
- `FUERA_HORARIO`: la hora de Bogotá de la entrega es anterior a `desde` o posterior a `hasta`, comparadas al segundo.
- `OFFLINE_TARDIO`: |Delivered time − Offline Delivered time| > `max_horas` (supuesto A5: con valor absoluto). Sin hora offline no se evalúa.
- `MUNICIPIO_DISTINTO`: el municipio de la entrega es distinto del de la llegada. Sin llegada, o con alguno de los dos en null, no se evalúa.

## Lo que sigue abierto con IMILE

Las exportaciones de salida a ruta, de fallidos y de devoluciones, y si llegan por correo automático o por API. Se preguntan en la guía de gerencia.

## Claves de contratos.reglas

| clave | valor propuesto | significado | decisión | a quién |
|---|---|---|---|---|
| intentos_max | 3 | Intentos máximos por envío | D-16 | gerencia |
| intentos_ventana_dias | 3 | Ventana en días para esos intentos | D-16 | gerencia |
| plazo_dias | 2 | Días calendario de plazo desde la llegada | D-12 | gerencia |
| plazo_habiles | false | El plazo cuenta días calendario, no hábiles | D-12 | gerencia |
| plazo_corte | "fin_de_dia" | Vence a las 23:59 America/Bogota (alternativa "horas") | D-12 | gerencia |
| multa | {"tipo": null, "valor": null} | Tipo FIJO_POR_ENVIO, FIJO_POR_DIA o PORCENTAJE_FLETE; sin valor | D-14 | gerencia |
| riesgo_perdido_dias | null | Días sin cierre para alertar riesgo de perdido | D-15 | gerencia |
| semaforo_amarillo_horas | 24 | Horas restantes para pasar a amarillo | informe §1.7 | gerencia |
| evidencias_requeridas | ["foto"] | Evidencias exigidas para entregar (existente) | seed | bodega |
| receptores_permitidos | lista de tipos_receptor | Quién puede recibir (existente) | seed | bodega |
| firma_delegada_permitida | false | Firma de un tercero (existente) | seed | gerencia |
| recaudo_permitido | false | Cobro contra entrega (existente) | seed | gerencia |
| evento_facturable | "ENTREGADO" | Evento que genera el cobro (existente); no admite DEVUELTO_REMITENTE: los devueltos se informan y no se facturan (ADR-036) | seed | liquidación |
| flete_por_envio | null | Flete por envío sobre el que se aplica PORCENTAJE_FLETE; null = sin monto. Es la base de la multa, no la tarifa que LUCG cobra por el envío (ADR-040) | D-08 de 1.3 | gerencia |
| controles_calidad | `{CODIGO: {activo, ...umbral}}` con los valores por defecto: MISMO_PUNTO `max_por_dia` 5 y `radio_m` 20, RAFAGA `min_segundos` 60, FUERA_HORARIO `desde` "06:00" y `hasta` "21:00", OFFLINE_TARDIO `max_horas` 6; los demás solo `activo` | Umbrales de los 8 controles; si falta la clave o un control, rige el valor por defecto del código | D-12 de 1.3 | coordinación |
