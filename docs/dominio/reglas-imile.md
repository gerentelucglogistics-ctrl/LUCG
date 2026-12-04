# Reglas del contrato IMILE (borrador para firma)

Cada regla vive como clave en `contratos.reglas` de la cuenta IMILE, no en el código: cambiar un valor es editar el contrato, no desplegar. El nombre exacto de las claves lo fija la fase 1.1; los valores de aquí son la propuesta por defecto y los siembra el plan 04. Ningún valor de dinero se escribe en este documento.

## Plazo

Decisión D-12. El envío vence a las 23:59 (America/Bogota) del 2.º día calendario después del `Scan Time` de llegada. El instante se guarda en UTC (regla 7) y se muestra en hora de Bogotá.

- `plazo_dias: 2`
- `plazo_habiles: false`
- `plazo_corte: "fin_de_dia"` (alternativa `"horas"`: 48 horas exactas desde la llegada)

Ejemplo sin datos reales: llegada el martes a las 10:00, vence el jueves a las 23:59 hora de Bogotá.

Si el contrato resulta en días hábiles, se necesita un calendario de festivos (idea diferida) «por confirmar: gerencia».

## Contrato IMILE

Decisión D-13. El contrato no está disponible. Pedirlo es la primera pregunta de la guía de gerencia: multas, valor por perdido, plazo, intentos, exportaciones de fallidos y devoluciones.

## Multa

Decisión D-14. La multa es parametrizable y llega sin valor: `multa: {"tipo": null, "valor": null}`.

Tipos admitidos:

- `FIJO_POR_ENVIO`: valor fijo por envío vencido.
- `FIJO_POR_DIA`: valor fijo por día de retraso.
- `PORCENTAJE_FLETE`: porcentaje del flete.

Sin valor cargado no se calcula multa estimada; la fase 1.3 muestra los vencidos sin monto «por confirmar: gerencia».

## Perdidos

Decisión D-15. «Perdido» lo declara IMILE; el sistema no lo decide por tiempo. Cuando llega el reclamo o el descuento, el coordinador registra el evento SINIESTRO (el envío pasa a SINIESTRADO) con el valor cobrado y se genera el cargo PERDIDO.

La plataforma solo alerta «riesgo de perdido» para los envíos con más de `riesgo_perdido_dias` días sin cierre. Sin valor por defecto (`null`) «por confirmar: gerencia».

## Intentos

Decisión D-16. Defecto general: 3 intentos en 3 días (informe §1.8), es decir `intentos_max: 3` e `intentos_ventana_dias: 3`. IMILE propone lo mismo. El `intentos_max: 2` del seed actual se corrige en el plan 04. En H1 casi no pesa, porque los intentos IMILE ocurren en su aplicación «por confirmar: gerencia».

## Novedad y plazo

Decisión D-17. El plazo no se pausa por novedad. El reporte de vencidos separa los envíos con novedad de origen DESTINATARIO o REMITENTE (columna `origen` de la causa, D-18) para que LUCG discuta multas con IMILE.

R54: la novedad es visible para la cuenta desde el primer intento fallido (evento INTENTO_FALLIDO).

## Semáforo

Informe §1.7: verde dentro de plazo; amarillo cuando faltan `semaforo_amarillo_horas` o menos (propuesta 24); rojo vencido. Siempre se muestra la fecha límite y el tiempo restante o transcurrido, no solo el color «por confirmar: gerencia».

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
| evento_facturable | "ENTREGADO" | Evento que genera el cobro (existente) | seed | liquidación |
