# Pendientes fuera de alcance — fase 3.5.1

- **`tests/conectores/imile/test_worker.py::test_cargos_reconciliar_repara_un_encolado_perdido` es inestable** (previo a la
  fase). Si la prueba coincide con un múltiplo de 15 minutos, el cron de `reconciliar_cargos` se dispara dentro de
  `run_worker_async` y encola `generar_cargos` otra vez: `['succeeded', 'succeeded'] == ['succeeded']`. Visto el 2026-12-23
  a las 19:15:00 UTC (jobs 815 y 910 de la cola); repetida, pasa. Arreglo posible: no correr los periódicos en esa prueba.
- **`apps/web/src/consola/pantallas/Repartidores.tsx`** tiene un resto de comentario sin efecto (`// Cuenta| null>(null);`),
  previo a la fase.
- **Info de `03.5.1-REVIEW.md` sin corregir:** IN-01 (Liquidación enlaza a pantallas IMILE con una cuenta sin conector; D-04
  pide no tocar su lógica) e IN-02 (tras fallar la lista de cuentas, cada refresco borra un momento la cuenta de la URL).
- **Carga, cambio manual de cuenta:** al elegir otra cuenta en el encabezado, `?importacion=` se conserva y el reporte de la
  cuenta anterior sigue visible. Es previo a la fase; el reemplazo automático sí lo quita.
