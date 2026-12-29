# Pendientes fuera de alcance (fase 5.1)

## Vistos en el plan 05.1-26

- `apps/api/app/core/idempotency.py`, `idempotente_sin_datos`: busca la clave sin serializar los reenvíos simultáneos. El segundo no ve la
  fila del primero, ejecuta y puede recibir un error de dominio en vez del resultado ya guardado. En el alta de tarifa se resolvió tomando
  antes el candado de tarifas. Por lectura del código, sin probarlo, `crear_contrato` (`cuentas/router.py`) tiene el mismo hueco.
  Arreglo propuesto: un `pg_advisory_xact_lock` sobre ámbito y clave antes de buscar, revisando primero que ningún llamador entre con filas
  bloqueadas. Con eso sobraría el `precios.excluir` de la ruta de alta.
- `tests/liquidacion/test_generacion.py::test_pendientes_sin_repartidores` falla si la base local tiene repartidores activos. Pasa sobre una
  base recién creada.
