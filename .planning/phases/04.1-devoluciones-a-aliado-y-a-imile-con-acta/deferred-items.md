# Fase 4.1: hallazgos fuera del plan, sin arreglar

## Plan 11

- `tests/recepcion/test_actas.py::test_acta_pdf_muestra_la_guia_del_sobrante_capturado` falló una vez en una corrida de
  510 pruebas y no volvió a fallar: pasó sola tres veces, en la misma selección repetida y en la suite completa. No se
  guardó el error. Toca el PDF del acta de recepción, que este plan no cambia. Posible prueba inestable.
- Si falla el encolado de un correo de lote desde el worker, el aviso a Sentry dice «recepcion: no se pudo encolar el
  envío del acta» (`jobs/worker.py`, `_encadenar_notificaciones`; ya anotado en el plan 10).

## Plan 12

- El motivo del siniestro es texto libre y queda en el payload de SINIESTRO como `soporte`. La vista de cuenta de
  `/envios/{id}` lo muestra, porque `_PAYLOAD_INTERNO_POR_TIPO` (`envios/consulta.py`) no lo incluye, y también lo ven bodega
  y los repartidores con `envios.ver`. Hasta ahora ninguna ruta registraba SINIESTRO. Falta decidir si la cuenta debe verlo.
- `registrar_evento` no valida la forma del payload de DEVUELTO (`recibo_id`, `fecha_recibo`). Hoy lo registra solo
  `devoluciones/recibos.py`, que siempre lo arma bien. Si otra puerta llega a hacerlo, la validación debe ir en
  `envios/servicio.py`, como la de SINIESTRO.
- `docs/runbooks/despliegue.md`, «Contrato de API en dev»: dice 127 operaciones y que «Escrituras con 2xx» solo lista tres
  rutas. Con 4.1 son 154, y la lista suma `POST /devoluciones/consulta`, que no escribe, y `POST /devoluciones/marcas`, que
  con ids inexistentes solo guarda su clave de idempotencia. No es una alarma.
