# Fase 3.5: hallazgos fuera del alcance

## Plan 22 (WR-05)

- **`tests/test_migracion_0011.py` (2 pruebas) falla en la base local por datos residuales.** Hay dos
  `dispositivos_repartidor` REVOCADO con `revocado_por` = un superadministrador, creados a las 19:34 UTC del
  2026-12-18 (antes de este plan; probablemente una corrida e2e local que confirma). `delete from app.usuarios where
  'superadministrador' = any(roles)` choca con la FK `dispositivos_repartidor_revocado_por_fkey`. No lo causa el
  plan 22 (sus pruebas se revierten); se arregla con `just db-reset` o con una limpieza de la prueba que también
  borre esos dispositivos. No se tocó la base.
- **El reenvío (`registro.previo`) de un ítem cuyo conflicto quedó sin evidencias responde `conflicto = true`.**
  Pasa con WR-02 y con TELEFONO_DESACTIVADO (WR-05): si un teléfono reenviara el mismo ítem en un lote **nuevo**, las
  fotos se liberarían y la subida daría 404 para siempre. Es raro (la respuesta del lote es idempotente por
  `lote_id` y el teléfono no reenvía un ítem que ya recibió `conflicto = false`), pero cerrarlo exige que
  `PrevioConflicto` diga si el conflicto tiene sus evidencias y que `sync.servicio` lo use. Queda para una
  revisión posterior.
