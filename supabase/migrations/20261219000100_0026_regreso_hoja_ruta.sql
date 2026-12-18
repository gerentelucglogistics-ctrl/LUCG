-- 0026 · Fase 3.4 · Regreso del vehículo y cierre de la hoja de ruta (D-12, R34, ADR-029 enmienda, ADR-033 §8).
--
-- Orden de operaciones:
-- (1) Columnas regreso_* de app.hojas_ruta: el regreso se registra como la salida (quién recibe, hora del
--     servidor en UTC, hora del dispositivo y kilometraje).
-- (2) Check hojas_ruta_regreso: la hoja está CERRADA si y solo si tiene regreso_en. Hasta 3.4 ninguna puerta
--     escribía CERRADA (el plan 20 lo confirma en dev antes del ciclo 1), pero el trigger de 0021 lo permitía
--     a mano: se agrega NOT VALID y se valida solo si no hay una CERRADA sin regreso_en; si la hay, queda NOT
--     VALID con un WARNING (rige para filas nuevas y cambios) en vez de abortar la migración, y no se inventa
--     un regreso (IN-03 de la revisión de 3.4). Check hojas_ruta_regreso_datos: los demás datos del regreso
--     (quién recibe, hora del dispositivo, km) solo con la hoja CERRADA; mismo trato. Ambos checks se
--     agregaron en la revisión de 3.4, antes de que 0026 llegara a dev.
-- (3) app.hoja_ruta_transiciones(): todo el cuerpo de 0021 más «el regreso pasa de null a valor una sola vez».
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- (1) Regreso del vehículo (D-12) ------------------------------------------------
alter table app.hojas_ruta
  add column if not exists regreso_recibido_por uuid,
  add column if not exists regreso_en timestamptz,
  add column if not exists regreso_hora_dispositivo timestamptz,
  add column if not exists regreso_km int check (regreso_km >= 0);
comment on column app.hojas_ruta.regreso_recibido_por is 'Usuario de LUCG que recibe el vehículo al regreso (D-12).';
comment on column app.hojas_ruta.regreso_en is 'Hora del servidor (UTC, regla 7) del regreso; fija el cierre de la hoja.';
comment on column app.hojas_ruta.regreso_hora_dispositivo is 'Hora del dispositivo al registrar el regreso (regla 7).';
comment on column app.hojas_ruta.regreso_km is 'Kilometraje del vehículo al regreso (opcional, >= 0).';

-- (2) CERRADA si y solo si hay regreso (R34); el regreso, solo en la CERRADA (IN-03) -----
alter table app.hojas_ruta drop constraint if exists hojas_ruta_regreso;
alter table app.hojas_ruta add constraint hojas_ruta_regreso
  check ((estado = 'CERRADA') = (regreso_en is not null)) not valid;
alter table app.hojas_ruta drop constraint if exists hojas_ruta_regreso_datos;
alter table app.hojas_ruta add constraint hojas_ruta_regreso_datos
  check (estado = 'CERRADA'
         or (regreso_recibido_por is null and regreso_hora_dispositivo is null and regreso_km is null)) not valid;
do $$
begin
  if exists (select 1 from app.hojas_ruta where (estado = 'CERRADA') <> (regreso_en is not null)) then
    raise warning '0026: hay hojas de ruta CERRADA sin regreso_en; hojas_ruta_regreso queda NOT VALID';
  else
    alter table app.hojas_ruta validate constraint hojas_ruta_regreso;
  end if;
  if exists (select 1 from app.hojas_ruta where estado <> 'CERRADA' and (regreso_recibido_por is not null
             or regreso_hora_dispositivo is not null or regreso_km is not null)) then
    raise warning '0026: hay hojas de ruta abiertas con datos de regreso; hojas_ruta_regreso_datos queda NOT VALID';
  else
    alter table app.hojas_ruta validate constraint hojas_ruta_regreso_datos;
  end if;
end $$;

-- (3) Transiciones de la hoja (ADR-029 §5, ADR-033 §8) -----------------------------
create or replace function app.hoja_ruta_transiciones() returns trigger language plpgsql set search_path = '' as $$
begin
  -- Identidad de la hoja: nunca cambia (otra hoja se crea, ADR-029 P4).
  if new.id is distinct from old.id
     or new.numero is distinct from old.numero
     or new.repartidor_id is distinct from old.repartidor_id
     or new.fecha is distinct from old.fecha
     or new.creada_por is distinct from old.creada_por
     or new.creado_en is distinct from old.creado_en then
    raise exception 'app.hojas_ruta: la identidad de la hoja es inmutable' using errcode = 'P0001';
  end if;
  if new.estado is distinct from old.estado
     and not ((old.estado = 'ABIERTA' and new.estado = 'EN_CURSO')
              or (old.estado = 'EN_CURSO' and new.estado = 'CERRADA')) then
    raise exception 'transición de hoja de ruta inválida' using errcode = 'P0001';
  end if;
  if new.vehiculo_id is distinct from old.vehiculo_id and old.estado <> 'ABIERTA' then
    raise exception 'app.hojas_ruta: el vehículo solo cambia con la hoja abierta' using errcode = 'P0001';
  end if;
  -- Salida: cada dato pasa de null a valor una sola vez.
  if (old.salida_autorizada_por is not null and new.salida_autorizada_por is distinct from old.salida_autorizada_por)
     or (old.salida_en is not null and new.salida_en is distinct from old.salida_en)
     or (old.salida_hora_dispositivo is not null
         and new.salida_hora_dispositivo is distinct from old.salida_hora_dispositivo)
     or (old.salida_km is not null and new.salida_km is distinct from old.salida_km) then
    raise exception 'app.hojas_ruta: la salida ya registrada no se cambia' using errcode = 'P0001';
  end if;
  -- Regreso: cada dato pasa de null a valor una sola vez.
  if (old.regreso_recibido_por is not null and new.regreso_recibido_por is distinct from old.regreso_recibido_por)
     or (old.regreso_en is not null and new.regreso_en is distinct from old.regreso_en)
     or (old.regreso_hora_dispositivo is not null
         and new.regreso_hora_dispositivo is distinct from old.regreso_hora_dispositivo)
     or (old.regreso_km is not null and new.regreso_km is distinct from old.regreso_km) then
    raise exception 'app.hojas_ruta: el regreso ya registrado no se cambia' using errcode = 'P0001';
  end if;
  return new;
end $$;
drop trigger if exists t_hojas_ruta_transiciones on app.hojas_ruta;
create trigger t_hojas_ruta_transiciones before update on app.hojas_ruta
  for each row execute function app.hoja_ruta_transiciones();
grant execute on function app.hoja_ruta_transiciones() to lucg_api;
