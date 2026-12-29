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
