-- 0016 · Fase 2.3 · Hora del primer intento de la notificación del acta (HI-02 de la revisión, D-12, D-13).
-- El correo del acta anuncia hasta cuándo se puede objetar. Ese texto sale de la hora del primer intento real de
-- envío, que se fija una sola vez (de null a valor): todo reintento con la misma Idempotency-Key lleva el mismo
-- cuerpo y el proveedor no lo rechaza por cuerpo distinto. El plazo que aplica el worker sigue siendo
-- actas_recepcion.vence_en (enviada_en + 24 h), que nunca es anterior al anunciado.
-- Idempotente: se puede reejecutar sin duplicar ni fallar. Compatible hacia atrás: columna nueva y nula.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

alter table app.notificaciones add column if not exists primer_intento_en timestamptz;

comment on column app.notificaciones.primer_intento_en is
  'Hora del primer intento de envío; fija el plazo que anuncia el correo. Se fija una sola vez.';

create or replace function app.notificacion_primer_intento_fijo() returns trigger language plpgsql as $$
begin
  if old.primer_intento_en is not null and new.primer_intento_en is distinct from old.primer_intento_en then
    raise exception 'app.notificaciones: primer_intento_en ya fijado, no se cambia' using errcode = 'P0001';
  end if;
  return new;
end;
$$;

drop trigger if exists t_notificaciones_primer_intento on app.notificaciones;
create trigger t_notificaciones_primer_intento before update on app.notificaciones
  for each row execute function app.notificacion_primer_intento_fijo();

grant execute on function app.notificacion_primer_intento_fijo() to lucg_api;
