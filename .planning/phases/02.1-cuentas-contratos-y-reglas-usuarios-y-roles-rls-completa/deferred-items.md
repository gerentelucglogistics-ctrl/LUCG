# Fase 2.1 — pendientes fuera de alcance

- **`POST /repartidores` y `PATCH /repartidores/{id}` sin `Idempotency-Key`** (vienen de la fase 1.5; encontrado en la
  revisión de fase del plan 02.1-18). Las escrituras de la consola nuevas de 2.1 sí la llevan. Un doble envío del alta
  puede crear dos fichas. Proponer una fase o tarea para alinearlas con la regla 4 y el patrón de `cuentas`/`usuarios`.
