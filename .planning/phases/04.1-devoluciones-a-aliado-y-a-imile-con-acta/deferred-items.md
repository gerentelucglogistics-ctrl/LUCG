# Fase 4.1: hallazgos fuera del plan, sin arreglar

## Plan 11

- `tests/recepcion/test_actas.py::test_acta_pdf_muestra_la_guia_del_sobrante_capturado` falló una vez en una corrida de
  510 pruebas y no volvió a fallar: pasó sola tres veces, en la misma selección repetida y en la suite completa. No se
  guardó el error. Toca el PDF del acta de recepción, que este plan no cambia. Posible prueba inestable.
- Si falla el encolado de un correo de lote desde el worker, el aviso a Sentry dice «recepcion: no se pudo encolar el
  envío del acta» (`jobs/worker.py`, `_encadenar_notificaciones`; ya anotado en el plan 10).
