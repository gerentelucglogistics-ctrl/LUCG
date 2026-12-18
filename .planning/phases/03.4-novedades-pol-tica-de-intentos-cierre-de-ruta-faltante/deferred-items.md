# Pendientes fuera de alcance (fase 3.4)

## Plan 18

- **`driver-sin-red.spec.ts` prueba 2 en `local-driver` falla con la suite de driver completa en paralelo (3.2, preexistente).**
  «2. lo recibido sin red sobrevive al cierre de la app y sube una vez» no ve «Todo subido» cuando corren a la vez
  `driver-offline`, `driver-hoja`, `driver-sin-red` y `driver-entrega-sin-red` en `local-driver` y `local-driver-webkit`
  (6 workers). Sola, o junto con `driver-entrega-sin-red`, pasa. Falla igual con el `e2e/rutas-datos.ts` original y sin la
  spec nueva de novedad, así que no la causa el plan 18. En la primera corrida completa del día pasó (27 de 27, 1 saltada
  por diseño). Revisar en el plan 20 (suite completa) o en 3.5: posible contención del ciclo de subida con 6 workers.
