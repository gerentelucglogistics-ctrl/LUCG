# Fase 4.1: hallazgos fuera del plan, sin arreglar

## Plan 11

- `tests/recepcion/test_actas.py::test_acta_pdf_muestra_la_guia_del_sobrante_capturado` falló una vez en una corrida de
  510 pruebas y no volvió a fallar: pasó sola tres veces, en la misma selección repetida y en la suite completa. No se
  guardó el error. Toca el PDF del acta de recepción, que este plan no cambia. Posible prueba inestable.
- Si falla el encolado de un correo de lote desde el worker, el aviso a Sentry dice «recepcion: no se pudo encolar el
  envío del acta» (`jobs/worker.py`, `_encadenar_notificaciones`; ya anotado en el plan 10).

## Plan 12

- **Arreglado después del plan 12:** el motivo del siniestro (`soporte`, texto libre) salía en la vista de cuenta de
  `/envios/{id}`. Ahora se oculta como los demás textos internos (IN-02 de 3.4); la cuenta sigue viendo el evento y el valor
  cobrado. Bodega y repartidores con `envios.ver` ven el motivo, igual que los otros textos internos.
- `registrar_evento` no valida la forma del payload de DEVUELTO (`recibo_id`, `fecha_recibo`). Hoy lo registra solo
  `devoluciones/recibos.py`, que siempre lo arma bien. Si otra puerta llega a hacerlo, la validación debe ir en
  `envios/servicio.py`, como la de SINIESTRO.
- `docs/runbooks/despliegue.md`, «Contrato de API en dev»: dice 127 operaciones y que «Escrituras con 2xx» solo lista tres
  rutas. Con 4.1 son 154, y la lista suma `POST /devoluciones/consulta`, que no escribe, y `POST /devoluciones/marcas`, que
  con ids inexistentes solo guarda su clave de idempotencia. No es una alarma.

## Plan 13

- **Arreglado después del plan 13:** la confirmación del cierre pide el número de envíos del lote abierto y la API no lo
  daba. La ficha del lote ahora trae `envios` (los que tienen algún bulto dentro) y el cliente está regenerado.
- `BultoImpedimentoOut` (`extra.bultos` de LOTE_CAMBIO y BULTOS_CAMBIARON) no sale en el OpenAPI: su forma está escrita a
  mano en `apps/web/src/consola/lib/textosDevolucion.ts` (`BultoImpedimento`).

## Plan 15

- `CierreMes.test.tsx`, «los enlaces de un bloqueo abren la cuenta del ítem»: falló una vez al correr la suite web en tres
  partes simultáneas (no encontró el enlace a tiempo). Pasó sola con su archivo y en la parte repetida. Es anterior a este
  plan. Posible prueba inestable con la máquina cargada.

## Plan 20

Vistos en Chromium al recorrer las pantallas; ninguno rompe el flujo.

- Marco de la consola (anterior a 4.1): el encabezado muestra el id del usuario de prueba en vez de su nombre y a 412 px el
  selector «Cuenta» queda recortado y tapa parte del logo.
- Detalle de un envío «Devuelto al remitente»: siguen saliendo «Retener» y «Corregir zona». No se probó qué responde la API.
- «Reenviar» sin correos en la cuenta: el 409 SIN_DESTINATARIOS añade un segundo aviso que repite el de arriba.
- «Confirmar recibo»: el error de un campo ya corregido sigue visible hasta volver a pulsar «Confirmar recibo».
- Lista de lotes a 768 y 1024 px: la página queda 1 px más ancha que la ventana.
