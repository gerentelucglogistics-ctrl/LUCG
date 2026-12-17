-- 0023 · Fase 3.3 · Hora efectiva (D-17, WR-06, ADR-030 §4).
--
-- Orden de operaciones:
-- (1) Función app.hora_efectiva(ev): la hora del hecho. Si el servidor descartó la hora del teléfono
--     (payload->'_servidor' tiene hora_dispositivo_descartada, D-15) vale hora_servidor; si no, hora_dispositivo.
--     Sin coalesce: neutra para los eventos actuales. Su par en Python es app/modules/envios/horas.py.
-- (2) Índice de expresión (cuenta_id, tipo, hora efectiva) para las consultas por día (Pitfall 11).
--     Agregar antes de quitar: el índice de 0007 (cuenta_id, tipo, hora_dispositivo) se conserva un ciclo.
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- (1) Hora efectiva (D-17) ----------------------------------------------------
-- language sql e immutable para que el planificador la aplane en un CASE y use el índice de expresión.
create or replace function app.hora_efectiva(ev app.eventos)
returns timestamptz language sql immutable parallel safe set search_path = '' as $$
  select case when ev.payload -> '_servidor' ? 'hora_dispositivo_descartada'
              then ev.hora_servidor else ev.hora_dispositivo end
$$;
comment on function app.hora_efectiva(app.eventos) is 'Hora del hecho (D-17, WR-06): hora_servidor si el servidor '
  'descartó la hora del teléfono (_servidor.hora_dispositivo_descartada), si no hora_dispositivo.';
grant execute on function app.hora_efectiva(app.eventos) to lucg_api;

-- (2) Índice de expresión (Pitfall 11) -------------------------------------------
create index if not exists eventos_cuenta_tipo_hora_efectiva
  on app.eventos (cuenta_id, tipo, app.hora_efectiva(eventos));
