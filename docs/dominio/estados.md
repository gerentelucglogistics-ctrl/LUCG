# Estados del envío

Borrador para revisión de LUCG (fase 0.2). La lista de 21 estados es cerrada (D-11): lo que no está aquí no existe como estado.
El estado de un envío se deriva de sus eventos (regla 3, ADR-004); nunca se escribe a mano. La columna `hito` indica el
hito del roadmap desde el cual el estado se usa; toda la columna es una propuesta «por confirmar: gerencia».

Los nombres de los 13 estados con pareja en el informe de requerimientos llevan el texto del informe (D-10). Los 8 restantes
llevan un nombre propuesto, marcado «por confirmar: gerencia» en la descripción.

| código | nombre | descripción | hito | grupo del panel | custodia típica | terminal |
|---|---|---|---|---|---|---|
| GUIA_CREADA | Guía creada | El envío existe en el sistema (creado en consola o portal, o por relación de llegada) y la mercancía aún no ha llegado a la bodega. | H2 | Por recibir | REMITENTE | no |
| PENDIENTE_RECOGIDA | Pendiente de recogida | El servicio incluye recogida y LUCG aún no ha pasado por la mercancía. | H5 | Por recibir | REMITENTE | no |
| EN_TRANSITO_A_LUCG | En viaje troncal hacia LUCG | La mercancía viaja en un vehículo troncal hacia la bodega de LUCG. «por confirmar: gerencia» | H5 | Por recibir | VEHICULO_TRONCAL | no |
| RECIBIDO_BODEGA | Recibido en bodega | La bodega escaneó el envío al recibirlo; todavía no se clasifica ni se le asigna zona. Es «Recibido sin clasificar» (D-07). | H1 | En inventario | BODEGA | no |
| CON_DIFERENCIA_RECEPCION | Recibido con diferencia | La recepción encontró una diferencia (bultos de menos, daño visible, rótulo ilegible). «por confirmar: gerencia» | H2 | En inventario | BODEGA | no |
| DISPONIBLE_ASIGNACION | Disponible para asignación | Clasificado, con zona asignada y listo para asignarse a un repartidor. | H2 | En inventario | BODEGA | no |
| BLOQUEADO_BODEGA | Retenido en bodega | La bodega lo retiene y no puede asignarse hasta desbloquearlo. «por confirmar: gerencia» | H2 | En inventario | BODEGA | no |
| ASIGNADO | Asignado al repartidor | Tiene repartidor asignado, pero sigue físicamente en bodega: asignar no mueve la custodia. | H3 | Asignados a repartidores | BODEGA | no |
| EN_PODER_REPARTIDOR | Recibido por repartidor | El repartidor escaneó el envío y asumió la custodia. | H3 | Asignados a repartidores | REPARTIDOR | no |
| EN_RUTA | En ruta de entrega | El repartidor inició la ruta con el envío a bordo. | H3 | En ruta | REPARTIDOR | no |
| ENTREGADO | Entregado | Entrega completa al destinatario, con evidencia, o entrega registrada por IMILE en su propia aplicación. | H1 | Entregados | DESTINATARIO | sí |
| ENTREGADO_PARCIAL | Entregado parcialmente | Se entregó una parte de los bultos; el resto sigue con el repartidor. «por confirmar: gerencia» | H3 | En ruta | REPARTIDOR | no |
| CON_NOVEDAD | Novedad reportada | Un intento de entrega falló y quedó una causa del catálogo; el envío espera decisión. | H3 | Con novedades | REPARTIDOR | no |
| REPROGRAMADO | Pendiente de reintento / Reprogramado | Se acordó un nuevo intento. Se muestra «Pendiente de reintento» si el evento trae fecha acordada y «Reprogramado» si no (D-08). | H3 | Con novedades | REPARTIDOR | no |
| DEVUELTO_BODEGA | Devuelto a bodega | El repartidor regresó el envío a la bodega sin entregarlo. | H3 | Devueltos a bodega | BODEGA | no |
| FALTANTE | Faltante | El envío no apareció al cerrar la ruta; el responsable es el último custodio. «por confirmar: gerencia» | H3 | Con novedades | NINGUNA | no |
| EN_DEVOLUCION | En proceso de devolución al remitente | Está en un lote de devolución hacia el remitente. | H4 | En devolución | BODEGA | no |
| DEVUELTO_REMITENTE | Devuelto al remitente | El remitente recibió el envío de vuelta, con acta de devolución. | H4 | Cerrados sin entrega | REMITENTE | sí |
| ENTREGADO_TRANSPORTADOR_TERCERO | Entregado a otra transportadora | LUCG lo entregó a otra transportadora para destino fuera de su cobertura. «por confirmar: gerencia» | H5 | Entregados | TRANSPORTADOR_TERCERO | sí |
| SINIESTRADO | Siniestrado (perdido o dañado sin reparación) | Se declaró siniestro: genera un cargo por pérdida a la cuenta o al responsable. «por confirmar: gerencia» | H1 | Cerrados sin entrega | NINGUNA | sí |
| ANULADO | Anulado | Se anuló la guía antes de cualquier recepción física. «por confirmar: gerencia» | H2 | Cerrados sin entrega | NINGUNA | sí |

## Panel del informe

El panel de la consola reparte los 21 estados en 9 grupos (partición: cada estado está en un solo grupo).

- Por recibir: GUIA_CREADA, PENDIENTE_RECOGIDA, EN_TRANSITO_A_LUCG.
- En inventario: RECIBIDO_BODEGA, CON_DIFERENCIA_RECEPCION, DISPONIBLE_ASIGNACION, BLOQUEADO_BODEGA.
- Asignados a repartidores: ASIGNADO, EN_PODER_REPARTIDOR.
- En ruta: EN_RUTA, ENTREGADO_PARCIAL.
- Con novedades: CON_NOVEDAD, REPROGRAMADO, FALTANTE.
- Devueltos a bodega: DEVUELTO_BODEGA.
- En devolución: EN_DEVOLUCION.
- Entregados: ENTREGADO, ENTREGADO_TRANSPORTADOR_TERCERO.
- Cerrados sin entrega: DEVUELTO_REMITENTE, SINIESTRADO, ANULADO.

«Pendientes de entrega» es la suma de los grupos no terminales. «Paquetes recibidos» (término del informe) se calcula como
acumulado de eventos de recepción; no es un grupo. «Entrega urgente» y «PQR» son marcas transversales sobre el envío, no
grupos (R53). Toda esta partición queda «por confirmar: gerencia».

## Aclaraciones

- **D-07, «En clasificación» no es un estado.** Es el evento `CLASIFICADO`, visible en el seguimiento, que asigna zona y lleva
  el envío de RECIBIDO_BODEGA a DISPONIBLE_ASIGNACION. «Recibido sin clasificar» es RECIBIDO_BODEGA.
- **D-08, REPROGRAMADO tiene dos nombres de pantalla.** Muestra «Pendiente de reintento» cuando el payload del evento
  REPROGRAMADO trae fecha acordada y «Reprogramado» cuando no. El código no cambia; la descripción es editable (regla 8).
- **Fuera de los 21.** El recaudo (no aplica, pendiente, cobrado, legalizado, girado) y la facturación (no facturable,
  facturable, prefacturado, facturado) son estados independientes del operativo y no forman parte de esta lista.
