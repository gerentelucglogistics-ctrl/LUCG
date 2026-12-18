-- 0027 · Fase 3.4 · Pendientes reportados por el teléfono del repartidor (D-11, ADR-030).
--
-- Orden de operaciones:
-- (1) Columna app.dispositivos_repartidor.pendientes_reportados (null = el teléfono aún no reporta).
-- El trigger t_dispositivos_transiciones de 0022 no limita columnas del UPDATE y lucg_api ya tiene update sobre la
-- tabla: no se toca.
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- (1) Pendientes del teléfono (D-11) ----------------------------------------------
alter table app.dispositivos_repartidor
  add column if not exists pendientes_reportados int check (pendientes_reportados >= 0);
comment on column app.dispositivos_repartidor.pendientes_reportados is
  'Ítems de la cola sin subir que reporta el teléfono en X-Cola-Restante; solo aviso para la consola (D-11).';
