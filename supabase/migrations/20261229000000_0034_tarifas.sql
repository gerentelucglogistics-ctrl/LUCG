-- 0034 · Fase 5.1 · ADR-040 · Tarifas de la cuenta, precio del envío y peso (R60).
--
-- Orden de operaciones:
-- (1) app.servicios (D-04): catálogo de códigos estables, con ULTIMA_MILLA.
-- (2) app.envios: peso_kg y servicio (llave al catálogo, sin `not null`: la API anterior inserta nulo).
-- (3) app.tarifas_cuenta (D-05, D-08): `cuenta_id` nulo es la tarifa general; vigencias sin traslape e inmutables.
-- (4) app.tarifa_revisiones: cada alta, edición o corrección de una tarifa.
-- (5) app.tarifa_valores (D-01 a D-03, D-13): precio de todos los destinos y excepciones.
-- (6) app.precios_envio (D-06, D-07): precio 1:1 con el envío, con su desglose.
-- (7) app.precios_envio_historial y (8) app.pesos_envio (D-09, D-10): solo agregar.
-- (9) app.lista_facturable_envios: valor y cobro único (D-13, D-15).
-- (10) Una fila de precio por cada envío existente (D-21).
-- (11) Índices, RLS solo interna, grants y revokes para lucg_api.
-- No es un evento: app.eventos no cambia y sigue inmutable (regla 2).
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- (1) Catálogo de servicios (D-04) -----------------------------------------------------------------
create table if not exists app.servicios (
  codigo text primary key,
  nombre text not null,
  activo boolean not null default true
);
insert into app.servicios (codigo, nombre) values ('ULTIMA_MILLA', 'Última milla')
on conflict (codigo) do nothing;

-- (2) Peso y servicio del envío (D-10) -------------------------------------------------------------
-- `envios.peso_kg` lo declara la propia cuenta y la política `cuenta_propia` de 0001 se lo deja leer; hasta
-- la 5.2 lo oculta solo la API. Las columnas no son de la proyección protegida (ADR-011).
alter table app.envios
  add column if not exists peso_kg numeric(10, 3) constraint envios_peso_positivo check (peso_kg > 0);

update app.envios set servicio = 'ULTIMA_MILLA' where servicio is null;
-- `not valid`: un texto libre antiguo no detiene la migración; lo nuevo sí se comprueba.
alter table app.envios drop constraint if exists envios_servicio_fk;
alter table app.envios
  add constraint envios_servicio_fk foreign key (servicio) references app.servicios (codigo) not valid;

-- (3) Tarifas (D-05, D-08) -------------------------------------------------------------------------
create table if not exists app.tarifas_cuenta (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid references app.cuentas (id),              -- null = tarifa general de LUCG
  servicio text not null default 'ULTIMA_MILLA' references app.servicios (codigo),
  vigente_desde date not null,                             -- días de Bogotá, ambos inclusive
  vigente_hasta date,
  revision_actual int not null default 1 constraint tarifas_cuenta_revision check (revision_actual >= 1),
  creado_por uuid not null references app.usuarios (id),
  creado_en timestamptz not null default now(),
  constraint tarifas_cuenta_vigencia_valida check (vigente_hasta is null or vigente_hasta >= vigente_desde),
  -- gist no compara nulos: sin el coalesce dos tarifas generales podrían traslaparse.
  constraint tarifas_cuenta_sin_traslape exclude using gist (
    (coalesce(cuenta_id, '00000000-0000-0000-0000-000000000000'::uuid)) with =,
    servicio with =,
    daterange(vigente_desde, vigente_hasta, '[]') with &&
  )
);
comment on table app.tarifas_cuenta is
  'Lo que LUCG cobra a una cuenta (ADR-040); `cuenta_id` nulo es la tarifa general, solo para cuentas que no '
  'son aliados. No es app.tarifas_repartidor. Solo interna hasta 5.2.';

-- Inmutabilidad (patrón de app.contratos_inmutables, 0012): vale también para postgres; hoy es el de Bogotá.
-- `app.tarifas_historia = 'on'` (set_config local) es la salida de las fábricas de pruebas: inserta historia
-- pasada y pasa una general a una cuenta. No sirve en una conexión que entró como `lucg_api` (`session_user`
-- no cambia con SET ROLE, y la API se conecta con ese rol).
create or replace function app.tarifas_inmutables() returns trigger language plpgsql
  set search_path = '' as $$
declare
  hoy date := (now() at time zone 'America/Bogota')::date;
  historia boolean := coalesce(current_setting('app.tarifas_historia', true), '') = 'on'
                      and session_user <> 'lucg_api';
  libres text[] := array['vigente_hasta', 'revision_actual'];
begin
  if tg_op = 'DELETE' then
    raise exception 'app.tarifas_cuenta no se borra: se cierra con vigente_hasta y se crea la siguiente'
      using errcode = 'P0001';
  end if;
  if tg_op = 'INSERT' then
    if new.vigente_desde < hoy and not historia then
      raise exception 'app.tarifas_cuenta: una tarifa nueva no puede ser retroactiva' using errcode = 'P0001';
    end if;
    return new;
  end if;
  if to_jsonb(new) = to_jsonb(old) then
    return new;
  end if;
  if historia and old.cuenta_id is null and new.cuenta_id is not null
     and to_jsonb(new) - 'cuenta_id' = to_jsonb(old) - 'cuenta_id' then
    return new;
  end if;
  if new.revision_actual < old.revision_actual then
    raise exception 'app.tarifas_cuenta es inmutable: la revisión solo avanza' using errcode = 'P0001';
  end if;
  if old.vigente_desde > hoy then
    if new.vigente_desde < hoy
       or to_jsonb(new) - (libres || 'vigente_desde'::text) <> to_jsonb(old) - (libres || 'vigente_desde'::text) then
      raise exception 'app.tarifas_cuenta futura: no se lleva al pasado ni cambia de cuenta, servicio o autor'
        using errcode = 'P0001';
    end if;
    return new;
  end if;
  if to_jsonb(new) - libres = to_jsonb(old) - libres
     and (new.vigente_hasta is not distinct from old.vigente_hasta
          or (new.vigente_hasta is not null and new.vigente_hasta >= hoy - 1
              and (old.vigente_hasta is null or old.vigente_hasta >= hoy))) then
    return new;  -- avanzar la revisión, cerrarla o volver a cerrarla mientras su siguiente no empieza
  end if;
  raise exception 'app.tarifas_cuenta vigente o cerrada es inmutable: solo se cierra con vigente_hasta'
    using errcode = 'P0001';
end $$;
drop trigger if exists t_tarifas_cuenta_inmutables on app.tarifas_cuenta;
create trigger t_tarifas_cuenta_inmutables before insert or update or delete on app.tarifas_cuenta
  for each row execute function app.tarifas_inmutables();

-- (4) Revisiones -----------------------------------------------------------------------------------
create table if not exists app.tarifa_revisiones (
  id uuid primary key default gen_random_uuid(),
  tarifa_id uuid not null references app.tarifas_cuenta (id),
  cuenta_id uuid references app.cuentas (id),              -- la de su tarifa (null = general)
  numero int not null constraint tarifa_revisiones_numero check (numero >= 1),
  tipo text not null constraint tarifa_revisiones_tipo check (tipo in ('CREADA', 'EDITADA', 'CORREGIDA')),
  motivo text constraint tarifa_revisiones_motivo_largo check (char_length(btrim(motivo)) between 10 and 1000),
  envios_cambiados int not null default 0 constraint tarifa_revisiones_envios check (envios_cambiados >= 0),
  creado_por uuid not null references app.usuarios (id),
  creado_en timestamptz not null default now(),
  constraint tarifa_revisiones_motivo_obligatorio check (tipo <> 'CORREGIDA' or motivo is not null),
  constraint tarifa_revisiones_numero_unico unique (tarifa_id, numero)
);

-- (5) Valores (D-01 a D-03, D-13) ------------------------------------------------------------------
create table if not exists app.tarifa_valores (
  id uuid primary key default gen_random_uuid(),
  revision_id uuid not null references app.tarifa_revisiones (id),
  cuenta_id uuid references app.cuentas (id),
  municipio_codigo text references app.municipios (codigo), -- nulos los dos: todos los destinos
  zona_id uuid references app.zonas (id),
  base bigint not null constraint tarifa_valores_base check (base between 1 and 1000000000),
  kilos_incluidos int constraint tarifa_valores_kilos_incluidos check (kilos_incluidos >= 0),
  kilo_adicional bigint not null default 0
    constraint tarifa_valores_kilo_adicional check (kilo_adicional between 0 and 1000000000),
  bulto_adicional bigint not null default 0
    constraint tarifa_valores_bulto_adicional check (bulto_adicional between 0 and 1000000000),
  devolucion bigint constraint tarifa_valores_devolucion check (devolucion between 1 and 1000000000),
  constraint tarifa_valores_kilos check (kilo_adicional = 0 or kilos_incluidos is not null),
  constraint tarifa_valores_zona check (zona_id is null or municipio_codigo is not null),
  constraint tarifa_valores_un_destino unique nulls not distinct (revision_id, municipio_codigo, zona_id)
);

-- La cuenta de una revisión y de sus valores es la de la tarifa: de ahí saldrá la RLS del portal (5.2).
create or replace function app.tarifa_cuenta_coherente() returns trigger language plpgsql
  set search_path = '' as $$
begin
  if tg_table_name = 'tarifa_revisiones' then
    if exists (select 1 from app.tarifas_cuenta t
                where t.id = new.tarifa_id and t.cuenta_id is distinct from new.cuenta_id) then
      raise exception 'app.tarifa_revisiones: la revisión es de la cuenta de su tarifa' using errcode = 'P0001';
    end if;
  elsif exists (select 1 from app.tarifa_revisiones r
                 where r.id = new.revision_id and r.cuenta_id is distinct from new.cuenta_id) then
    raise exception 'app.tarifa_valores: los valores son de la cuenta de su revisión' using errcode = 'P0001';
  end if;
  return new;
end $$;
drop trigger if exists t_tarifa_revisiones_cuenta on app.tarifa_revisiones;
create trigger t_tarifa_revisiones_cuenta before insert on app.tarifa_revisiones
  for each row execute function app.tarifa_cuenta_coherente();
drop trigger if exists t_tarifa_valores_cuenta on app.tarifa_valores;
create trigger t_tarifa_valores_cuenta before insert on app.tarifa_valores
  for each row execute function app.tarifa_cuenta_coherente();

-- Toda revisión termina la transacción con su fila de todos los destinos; `unique` impide la segunda.
create or replace function app.tarifa_revision_con_general() returns trigger language plpgsql
  set search_path = '' as $$
begin
  if not exists (select 1 from app.tarifa_valores v
                  where v.revision_id = new.id and v.municipio_codigo is null and v.zona_id is null) then
    raise exception 'app.tarifa_revisiones: falta el precio de todos los destinos'
      using errcode = '23514', constraint = 't_tarifa_revisiones_general';
  end if;
  return null;
end $$;
drop trigger if exists t_tarifa_revisiones_general on app.tarifa_revisiones;
create constraint trigger t_tarifa_revisiones_general after insert on app.tarifa_revisiones
  deferrable initially deferred
  for each row execute function app.tarifa_revision_con_general();

-- (6) Precio del envío (D-06, D-07) ----------------------------------------------------------------
-- La columna es `situacion_precio`, no un estado del envío.
create table if not exists app.precios_envio (
  envio_id uuid primary key references app.envios (id),
  cuenta_id uuid not null references app.cuentas (id),
  situacion_precio text not null
    constraint precios_envio_situacion check (situacion_precio in ('PRECIO_AL_LLEGAR', 'CON_PRECIO', 'SIN_TARIFA')),
  motivo text constraint precios_envio_motivo check (motivo in ('SIN_DESTINO')),
  fecha_aceptacion date,                                   -- día de Bogotá que decide la tarifa
  fecha_provisional boolean not null default false,        -- D-21
  tarifa_id uuid references app.tarifas_cuenta (id),
  valores_id uuid references app.tarifa_valores (id),
  base bigint constraint precios_envio_base check (base >= 0),
  kilos_incluidos int constraint precios_envio_kilos_incluidos check (kilos_incluidos >= 0),
  kilo_adicional bigint constraint precios_envio_kilo_adicional check (kilo_adicional >= 0),
  bulto_adicional bigint constraint precios_envio_bulto_adicional check (bulto_adicional >= 0),
  devolucion bigint constraint precios_envio_devolucion check (devolucion > 0),
  kilos_adicionales int constraint precios_envio_kilos_adicionales check (kilos_adicionales >= 0),
  bultos int constraint precios_envio_bultos check (bultos >= 0),
  bultos_adicionales int constraint precios_envio_bultos_adicionales check (bultos_adicionales >= 0),
  peso_kg numeric(10, 3) constraint precios_envio_peso check (peso_kg > 0),
  total bigint constraint precios_envio_total check (total >= 0),
  sin_peso boolean not null default false,                 -- D-11
  asignada_a_mano boolean not null default false,          -- D-12
  calculado_en timestamptz not null default now(),
  constraint precios_envio_id_cuenta unique (envio_id, cuenta_id),
  constraint precios_envio_con_precio check (
    situacion_precio <> 'CON_PRECIO' or num_nonnulls(tarifa_id, valores_id, total) = 3),
  constraint precios_envio_sin_total check (situacion_precio = 'CON_PRECIO' or total is null),
  constraint precios_envio_fecha check ((situacion_precio = 'PRECIO_AL_LLEGAR') = (fecha_aceptacion is null)),
  constraint precios_envio_sin_destino check (
    motivo is null or (situacion_precio = 'SIN_TARIFA' and tarifa_id is not null))
);
comment on table app.precios_envio is
  'Precio de un envío con su desglose (ADR-040, D-07). Nace con el envío; nulo en `total` es «sin precio», 0 es '
  'un precio. Aparte de app.envios para que ninguna cuenta lo lea. Solo interna hasta 5.2.';

-- Por sentencia, con tabla de transición: una corrección de miles de filas no lo paga fila por fila. Postgres
-- no admite la tabla de transición en un trigger de dos eventos: por eso son dos sobre la misma función.
create or replace function app.precios_envio_coherentes() returns trigger language plpgsql
  set search_path = '' as $$
begin
  if tg_op = 'UPDATE' then
    if exists (select 1 from nuevas n join app.lista_facturable_envios l on l.envio_id = n.envio_id
                where l.cobrado) then
      raise exception 'app.precios_envio: el envío ya se cobró en una lista de facturables; su precio no cambia'
        using errcode = 'P0001';
    end if;
  elsif exists (select 1 from nuevas n join app.envios e on e.id = n.envio_id
                 where e.cuenta_id <> n.cuenta_id) then
    raise exception 'app.precios_envio: el precio es de la cuenta del envío' using errcode = 'P0001';
  end if;
  -- D-05: la tarifa es de la cuenta del precio, o la general si la cuenta no es un aliado.
  if exists (select 1 from nuevas n
               join app.tarifas_cuenta t on t.id = n.tarifa_id
               join app.cuentas c on c.id = n.cuenta_id
              where t.cuenta_id <> n.cuenta_id or (t.cuenta_id is null and c.tipo = 'ALIADO')) then
    raise exception 'app.precios_envio: la tarifa no es de la cuenta (un aliado nunca usa la general)'
      using errcode = 'P0001';
  end if;
  if exists (select 1 from nuevas n
               join app.tarifa_valores v on v.id = n.valores_id
               join app.tarifa_revisiones r on r.id = v.revision_id
              where r.tarifa_id is distinct from n.tarifa_id) then
    raise exception 'app.precios_envio: los valores no son de la tarifa del precio' using errcode = 'P0001';
  end if;
  return null;
end $$;
drop trigger if exists t_precios_envio_insercion on app.precios_envio;
create trigger t_precios_envio_insercion after insert on app.precios_envio
  referencing new table as nuevas for each statement execute function app.precios_envio_coherentes();
drop trigger if exists t_precios_envio_cambio on app.precios_envio;
create trigger t_precios_envio_cambio after update on app.precios_envio
  referencing new table as nuevas for each statement execute function app.precios_envio_coherentes();

-- Sin esto, la fila de un envío cobrado se podría borrar y crear otra vez con otro precio.
create or replace function app.precios_envio_sin_borrado() returns trigger language plpgsql
  set search_path = '' as $$
begin
  raise exception 'app.precios_envio no se borra' using errcode = 'P0001';
end $$;
drop trigger if exists t_precios_envio_no_se_borra on app.precios_envio;
create trigger t_precios_envio_no_se_borra before delete on app.precios_envio
  for each row execute function app.precios_envio_sin_borrado();

-- (7) Historial del precio (D-07, D-09) ------------------------------------------------------------
-- Apunta a precios_envio y no a envios ni a cuentas: insertar con esas llaves pide KEY SHARE, que choca con el
-- `for update` del envío y con los candados de la corrección de una tarifa (ADR-040 §8).
create table if not exists app.precios_envio_historial (
  id uuid primary key default gen_random_uuid(),
  envio_id uuid not null,
  cuenta_id uuid not null,
  causa text not null constraint precios_envio_historial_causa
    check (causa in ('INICIAL', 'PESO', 'DESTINO', 'CORRECCION', 'ASIGNACION', 'LLEGADA')),
  antes jsonb,
  despues jsonb not null,
  motivo text,
  revision_id uuid references app.tarifa_revisiones (id),
  actor_id uuid,                                           -- como en app.eventos: sin llave
  creado_en timestamptz not null default clock_timestamp(), -- ordena dos cambios de una misma transacción
  constraint precios_envio_historial_precio foreign key (envio_id, cuenta_id)
    references app.precios_envio (envio_id, cuenta_id)
);

-- (8) Historial del peso (D-10) --------------------------------------------------------------------
create table if not exists app.pesos_envio (
  id uuid primary key default gen_random_uuid(),
  envio_id uuid not null references app.envios (id),
  cuenta_id uuid not null references app.cuentas (id),
  anterior numeric(10, 3),
  nuevo numeric(10, 3) not null constraint pesos_envio_nuevo check (nuevo > 0),
  origen text not null constraint pesos_envio_origen check (origen in ('DECLARADO', 'CORREGIDO')),
  actor_id uuid,
  creado_en timestamptz not null default clock_timestamp()
);

-- Solo agregar (app.reporte_inmutable de 0030: «app.<tabla> es inmutable»).
do $$
declare
  t text;
begin
  foreach t in array array['tarifa_revisiones', 'tarifa_valores', 'precios_envio_historial', 'pesos_envio']
  loop
    execute format('drop trigger if exists t_%s_inmutable on app.%I', t, t);
    execute format('create trigger t_%s_inmutable before update or delete on app.%I for each row'
                   ' execute function app.reporte_inmutable()', t, t);
  end loop;
end $$;

grant execute on function app.tarifas_inmutables(), app.tarifa_cuenta_coherente(),
  app.tarifa_revision_con_general(), app.precios_envio_coherentes(), app.precios_envio_sin_borrado()
  to lucg_api;

-- (9) Valor y cobro único en las listas (D-13, D-15) -----------------------------------------------
-- Las listas confirmadas antes quedan con `valor` nulo: son inmutables y no se rellenan.
alter table app.lista_facturable_envios
  add column if not exists valor bigint constraint lista_facturable_envios_valor check (valor >= 0);
alter table app.lista_facturable_envios
  add column if not exists cobrado boolean not null
    generated always as (clase = 'FACTURABLE' or coalesce(valor, 0) > 0) stored;
create unique index if not exists lista_facturable_un_cobro
  on app.lista_facturable_envios (envio_id) where cobrado;

-- (10) Una fila de precio por envío existente ------------------------------------------------------
-- Toda tarifa empieza hoy o después: basta la fecha de aceptación y ninguna fila queda con precio.
--   * cuenta que no es ALIADO: la creación de la guía.
--   * aliado con llegada: la primera que vio la plataforma (IMILE_LLEGADA con su hora efectiva sin pasar del
--     día de registro, o la hora del servidor de RECEPCION_ESCANEO).
--   * aliado entregado sin llegada: el día de la entrega, provisional (D-21).
--   * aliado sin llegada ni entrega: PRECIO_AL_LLEGAR.
-- Los eventos con `_servidor.conflicto` no cuentan.
insert into app.precios_envio (envio_id, cuenta_id, situacion_precio, fecha_aceptacion, fecha_provisional)
select e.id,
       e.cuenta_id,
       case when c.tipo <> 'ALIADO' or coalesce(llegada.dia, entrega.dia) is not null
            then 'SIN_TARIFA' else 'PRECIO_AL_LLEGAR' end,
       case when c.tipo <> 'ALIADO' then (e.creado_en at time zone 'America/Bogota')::date
            else coalesce(llegada.dia, entrega.dia) end,
       c.tipo = 'ALIADO' and llegada.dia is null and entrega.dia is not null
  from app.envios e
  join app.cuentas c on c.id = e.cuenta_id
  left join lateral (
    select case when ev.tipo = 'IMILE_LLEGADA'
                then least((coalesce(app.hora_efectiva(ev), ev.hora_servidor) at time zone 'America/Bogota')::date,
                           (ev.hora_servidor at time zone 'America/Bogota')::date)
                else (ev.hora_servidor at time zone 'America/Bogota')::date end as dia
      from app.eventos ev
     where ev.envio_id = e.id
       and ev.tipo in ('IMILE_LLEGADA', 'RECEPCION_ESCANEO')
       and not coalesce(ev.payload -> '_servidor' ? 'conflicto', false)
     order by ev.hora_servidor, ev.id
     limit 1
  ) llegada on true
  left join lateral (
    select (coalesce(app.hora_efectiva(ev), ev.hora_servidor) at time zone 'America/Bogota')::date as dia
      from app.eventos ev
     where ev.envio_id = e.id
       and ev.tipo in ('IMILE_ENTREGA', 'INTENTO_EXITOSO', 'INTENTO_PARCIAL')
       and not coalesce(ev.payload -> '_servidor' ? 'conflicto', false)
     order by ev.hora_servidor, ev.id
     limit 1
  ) entrega on true
on conflict (envio_id) do nothing;

-- (11) Índices, RLS y privilegios ------------------------------------------------------------------
-- Ya van primeros en un `unique` o en la llave primaria: tarifa_id de revisiones, revision_id de valores y
-- envio_id de precios.
create index if not exists envios_servicio on app.envios (servicio);
create index if not exists tarifas_cuenta_cuenta on app.tarifas_cuenta (cuenta_id);
create index if not exists tarifas_cuenta_servicio on app.tarifas_cuenta (servicio);
create index if not exists tarifas_cuenta_creado_por on app.tarifas_cuenta (creado_por);
create index if not exists tarifa_revisiones_cuenta on app.tarifa_revisiones (cuenta_id);
create index if not exists tarifa_revisiones_creado_por on app.tarifa_revisiones (creado_por);
create index if not exists tarifa_valores_cuenta on app.tarifa_valores (cuenta_id);
create index if not exists tarifa_valores_municipio on app.tarifa_valores (municipio_codigo);
create index if not exists tarifa_valores_zona on app.tarifa_valores (zona_id);
create index if not exists precios_envio_por_resolver
  on app.precios_envio (cuenta_id, situacion_precio, fecha_aceptacion);
-- «Precios por resolver» sin filtro de cuenta: la página ya ordenada y solo los pendientes.
create index if not exists precios_envio_pendientes on app.precios_envio (fecha_aceptacion, envio_id)
  where situacion_precio = 'SIN_TARIFA' or sin_peso;
create index if not exists precios_envio_tarifa on app.precios_envio (tarifa_id);
create index if not exists precios_envio_valores on app.precios_envio (valores_id);
create index if not exists precios_envio_historial_envio
  on app.precios_envio_historial (envio_id, creado_en desc);
create index if not exists precios_envio_historial_cuenta on app.precios_envio_historial (cuenta_id);
create index if not exists precios_envio_historial_revision on app.precios_envio_historial (revision_id);
create index if not exists pesos_envio_envio on app.pesos_envio (envio_id, creado_en desc);
create index if not exists pesos_envio_cuenta on app.pesos_envio (cuenta_id);

do $$
declare
  t text;
begin
  foreach t in array array['servicios', 'tarifas_cuenta', 'tarifa_revisiones', 'tarifa_valores', 'precios_envio',
    'precios_envio_historial', 'pesos_envio']
  loop
    execute format('alter table app.%I enable row level security', t);
    execute format('drop policy if exists interno_lee on app.%I', t);
    execute format('drop policy if exists interno_inserta on app.%I', t);
    execute format('create policy interno_lee on app.%I for select using (app.es_interno())', t);
    if t <> 'servicios' then  -- el catálogo cambia por migración (ADR-010)
      execute format('create policy interno_inserta on app.%I for insert with check (app.es_interno())', t);
    end if;
  end loop;
end $$;

drop policy if exists interno_actualiza on app.tarifas_cuenta;
create policy interno_actualiza on app.tarifas_cuenta for update
  using (app.es_interno()) with check (app.es_interno());
drop policy if exists interno_actualiza on app.precios_envio;
create policy interno_actualiza on app.precios_envio for update
  using (app.es_interno()) with check (app.es_interno());

-- Los default privileges de 0001 dan CRUD a lucg_api sobre tablas nuevas de app. Primero se quita UPDATE de
-- tabla en todas: sin eso, un permiso por columnas no restringe nada.
revoke insert, update, delete on app.servicios from lucg_api;
grant select on app.servicios to lucg_api;
revoke update, delete on app.tarifas_cuenta, app.tarifa_revisiones, app.tarifa_valores, app.precios_envio,
  app.precios_envio_historial, app.pesos_envio from lucg_api;
grant select, insert on app.tarifas_cuenta, app.tarifa_revisiones, app.tarifa_valores, app.precios_envio,
  app.precios_envio_historial, app.pesos_envio to lucg_api;
grant update (vigente_desde, vigente_hasta, revision_actual) on app.tarifas_cuenta to lucg_api;
grant update (situacion_precio, motivo, fecha_aceptacion, fecha_provisional, tarifa_id, valores_id, base,
  kilos_incluidos, kilo_adicional, bulto_adicional, devolucion, kilos_adicionales, bultos, bultos_adicionales,
  peso_kg, total, sin_peso, asignada_a_mano, calculado_en) on app.precios_envio to lucg_api;
