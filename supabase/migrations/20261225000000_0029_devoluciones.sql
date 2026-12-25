-- 0029 · Fase 4.1 · ADR-035 · Devoluciones: decisión, lote con acta, recibo y correo (R50).
--
-- Orden de operaciones:
-- (1) Catálogo app.motivos_devolucion (D-04): motivo de una devolución sin intento fallido.
-- (2) app.lotes_devolucion (D-07, D-08, D-09, D-10): el lote y su acta en la misma fila; uno abierto por cuenta;
--     congelado al cerrar; transiciones del documento.
-- (3) app.devoluciones (D-01, D-03, D-06): la decisión «por devolver»; una vigente por envío.
-- (4) app.lote_devolucion_bultos (D-07): bultos leídos; solo cambian con el lote ABIERTO.
-- (5) app.recibos_devolucion y app.recibo_devolucion_bultos (D-11, D-12): inmutables.
-- (6) app.notificaciones (D-13): de un acta de recepción o de un lote, nunca de los dos; la cuenta no ve las de lote.
-- (7) Índices, RLS solo interna (A6), grants y revokes para lucg_api.
-- No es un evento: app.eventos no cambia y sigue inmutable (regla 2).
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- (1) Motivos de devolución (D-04, regla 8) --------------------------------------------------------
create table if not exists app.motivos_devolucion (
  codigo text primary key,
  nombre text not null,
  exige_observacion boolean not null default false,
  activo boolean not null default true
);
insert into app.motivos_devolucion (codigo, nombre, exige_observacion) values
  ('SOLICITADO_POR_CUENTA', 'Solicitado por la cuenta', false),
  ('DANADO', 'Bulto dañado', false),
  ('FUERA_COBERTURA', 'Fuera de cobertura', false),
  ('OTRO', 'Otro motivo', true)
on conflict (codigo) do nothing;

-- (2) Lotes de devolución (D-07..D-10) -------------------------------------------------------------
create table if not exists app.lotes_devolucion (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  numero int generated always as identity unique,          -- para la pantalla y el PDF
  estado text not null default 'ABIERTO'
    check (estado in ('ABIERTO', 'CERRADO', 'LISTO_PARA_RECOGER', 'CON_SALIDA', 'ANULADO')),
  referencia_aliado text check (char_length(referencia_aliado) <= 100),   -- D-17: fuera de la huella
  abierto_por uuid not null,
  abierto_en timestamptz not null default now(),
  cerrado_por uuid,
  cerrado_en timestamptz,
  anulado_por uuid,
  anulado_en timestamptz,
  motivo_anulacion text,
  contenido jsonb,
  huella text check (huella ~ '^[0-9a-f]{64}$'),
  pdf_ruta text,
  pdf_sha256 text check (pdf_sha256 ~ '^[0-9a-f]{64}$'),
  modalidad text check (modalidad in ('LUCG_ENVIA', 'CUENTA_RECOGE')),
  transportador text check (char_length(transportador) <= 120),
  placa text check (char_length(placa) <= 10),
  guia_transportador text check (char_length(guia_transportador) <= 60),
  listo_en timestamptz,
  salida_en timestamptz,
  salida_registrada_por uuid,
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now(),
  -- El cierre va completo en los tres estados posteriores a él y ausente en ABIERTO y ANULADO.
  constraint lotes_devolucion_cerrado_completo check (
    num_nonnulls(contenido, huella, cerrado_por, cerrado_en)
    = case when estado in ('CERRADO', 'LISTO_PARA_RECOGER', 'CON_SALIDA') then 4 else 0 end
  ),
  constraint lotes_devolucion_anulado_completo check (
    num_nonnulls(anulado_por, anulado_en, motivo_anulacion) = case when estado = 'ANULADO' then 3 else 0 end
  ),
  constraint lotes_devolucion_pdf check (num_nonnulls(pdf_ruta, pdf_sha256) = 0 or contenido is not null),
  constraint lotes_devolucion_con_salida check (
    estado <> 'CON_SALIDA' or (modalidad is not null and salida_en is not null)
  ),
  constraint lotes_devolucion_listo check (
    estado <> 'LISTO_PARA_RECOGER' or (modalidad is not distinct from 'CUENTA_RECOGE' and listo_en is not null)
  )
);
comment on table app.lotes_devolucion is
  'Lote de devolución de una cuenta con su acta (ADR-035 §4-6): congelada al cerrar (t_lotes_devolucion_congelado). '
  'CON_DIFERENCIAS, RECIBIDO y SIN_RECIBO no se guardan: se derivan al leer. Solo interna hasta 5.2.';

create unique index if not exists lotes_devolucion_uno_abierto on app.lotes_devolucion (cuenta_id)
  where estado = 'ABIERTO';

create or replace function app.lote_devolucion_congelado() returns trigger language plpgsql
  set search_path = '' as $$
begin
  -- Identidad del lote: nunca cambia.
  if new.id is distinct from old.id
     or new.cuenta_id is distinct from old.cuenta_id
     or new.numero is distinct from old.numero
     or new.abierto_por is distinct from old.abierto_por
     or new.abierto_en is distinct from old.abierto_en
     or new.creado_en is distinct from old.creado_en then
    raise exception 'app.lotes_devolucion: la identidad del lote es inmutable' using errcode = 'P0001';
  end if;
  if new.estado is distinct from old.estado and not (
       (old.estado = 'ABIERTO' and new.estado in ('CERRADO', 'ANULADO'))
    or (old.estado = 'CERRADO' and new.estado in ('LISTO_PARA_RECOGER', 'CON_SALIDA'))
    or (old.estado = 'LISTO_PARA_RECOGER' and new.estado = 'CON_SALIDA')
  ) then
    raise exception 'transición de lote de devolución inválida' using errcode = 'P0001';
  end if;
  if old.estado <> 'ABIERTO' then
    -- El acta (D-10) y la anulación no cambian; el PDF pasa de null a valor una vez.
    if new.contenido is distinct from old.contenido
       or new.huella is distinct from old.huella
       or new.cerrado_por is distinct from old.cerrado_por
       or new.cerrado_en is distinct from old.cerrado_en
       or new.anulado_por is distinct from old.anulado_por
       or new.anulado_en is distinct from old.anulado_en
       or new.motivo_anulacion is distinct from old.motivo_anulacion then
      raise exception 'app.lotes_devolucion es inmutable: el lote cerrado o anulado no se modifica'
        using errcode = 'P0001';
    end if;
  end if;
  if (old.pdf_ruta is not null and new.pdf_ruta is distinct from old.pdf_ruta)
     or (old.pdf_sha256 is not null and new.pdf_sha256 is distinct from old.pdf_sha256)
     or (old.modalidad is not null and new.modalidad is distinct from old.modalidad)
     or (old.listo_en is not null and new.listo_en is distinct from old.listo_en)
     or (old.salida_en is not null and new.salida_en is distinct from old.salida_en)
     or (old.salida_registrada_por is not null
         and new.salida_registrada_por is distinct from old.salida_registrada_por)
     or (old.transportador is not null and new.transportador is distinct from old.transportador)
     or (old.placa is not null and new.placa is distinct from old.placa)
     or (old.guia_transportador is not null
         and new.guia_transportador is distinct from old.guia_transportador) then
    raise exception 'app.lotes_devolucion: valor ya fijado, no se cambia' using errcode = 'P0001';
  end if;
  return new;
end $$;
drop trigger if exists t_lotes_devolucion_congelado on app.lotes_devolucion;
create trigger t_lotes_devolucion_congelado before update on app.lotes_devolucion
  for each row execute function app.lote_devolucion_congelado();
drop trigger if exists t_lotes_devolucion_touch on app.lotes_devolucion;
create trigger t_lotes_devolucion_touch before update on app.lotes_devolucion
  for each row execute function app.touch_actualizado_en();

-- (3) Decisiones de devolver (D-01, D-03, D-04, D-06) ----------------------------------------------
create table if not exists app.devoluciones (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  envio_id uuid not null references app.envios (id),
  motivo_origen text not null check (motivo_origen in ('INTENTO', 'CATALOGO')),
  causa_codigo text references app.causas_novedad (codigo),        -- con intento fallido
  motivo_codigo text references app.motivos_devolucion (codigo),   -- sin intento fallido
  observacion text check (char_length(observacion) <= 500),        -- no se imprime ni viaja en eventos
  estado text not null default 'POR_DEVOLVER' check (estado in ('POR_DEVOLVER', 'EN_LOTE', 'CANCELADA')),
  decidido_por uuid not null,
  decidido_en timestamptz not null default now(),
  cancelado_por uuid,
  cancelado_en timestamptz,
  motivo_cancelacion text check (char_length(motivo_cancelacion) between 1 and 500),
  lote_id uuid references app.lotes_devolucion (id),
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now(),
  constraint devoluciones_motivo check (
    case motivo_origen
      when 'INTENTO' then causa_codigo is not null and motivo_codigo is null
      else motivo_codigo is not null and causa_codigo is null
    end
  ),
  constraint devoluciones_en_lote check (estado <> 'EN_LOTE' or lote_id is not null),
  constraint devoluciones_cancelada check (
    num_nonnulls(cancelado_por, cancelado_en, motivo_cancelacion)
    = case when estado = 'CANCELADA' then 3 else 0 end
  )
);
comment on table app.devoluciones is
  'Decisión de devolver un envío (ADR-035 §1): no es un evento; se cancela hasta el cierre del lote. Solo interna.';

create unique index if not exists devoluciones_una_vigente on app.devoluciones (envio_id)
  where estado = 'POR_DEVOLVER';

create or replace function app.devolucion_transiciones() returns trigger language plpgsql
  set search_path = '' as $$
begin
  if new.id is distinct from old.id
     or new.cuenta_id is distinct from old.cuenta_id
     or new.envio_id is distinct from old.envio_id
     or new.motivo_origen is distinct from old.motivo_origen
     or new.causa_codigo is distinct from old.causa_codigo
     or new.motivo_codigo is distinct from old.motivo_codigo
     or new.observacion is distinct from old.observacion
     or new.decidido_por is distinct from old.decidido_por
     or new.decidido_en is distinct from old.decidido_en
     or new.creado_en is distinct from old.creado_en then
    raise exception 'app.devoluciones: la identidad y el motivo de la decisión son inmutables'
      using errcode = 'P0001';
  end if;
  -- POR_DEVOLVER → EN_LOTE | CANCELADA; después no se toca más.
  if old.estado <> 'POR_DEVOLVER'
     and (new.estado is distinct from old.estado
          or new.lote_id is distinct from old.lote_id
          or new.cancelado_por is distinct from old.cancelado_por
          or new.cancelado_en is distinct from old.cancelado_en
          or new.motivo_cancelacion is distinct from old.motivo_cancelacion) then
    raise exception 'app.devoluciones: la decisión ya no está por devolver' using errcode = 'P0001';
  end if;
  return new;
end $$;
drop trigger if exists t_devoluciones_transiciones on app.devoluciones;
create trigger t_devoluciones_transiciones before update on app.devoluciones
  for each row execute function app.devolucion_transiciones();
drop trigger if exists t_devoluciones_touch on app.devoluciones;
create trigger t_devoluciones_touch before update on app.devoluciones
  for each row execute function app.touch_actualizado_en();

-- (4) Bultos leídos en el lote (D-07) --------------------------------------------------------------
create table if not exists app.lote_devolucion_bultos (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  lote_id uuid not null references app.lotes_devolucion (id),
  devolucion_id uuid not null references app.devoluciones (id),
  envio_id uuid not null references app.envios (id),
  bulto_id uuid not null references app.bultos (id),
  leido_por uuid not null,
  hora_dispositivo timestamptz,
  leido_en timestamptz not null default now(),
  constraint lote_devolucion_bultos_unico unique (lote_id, bulto_id)
);

-- `for share`: un insert o delete que no haya tomado el lote no se cruza con su cierre.
create or replace function app.lote_devolucion_abierto() returns trigger language plpgsql
  set search_path = '' as $$
declare
  v_lote uuid;
begin
  if tg_op = 'UPDATE' then
    raise exception 'app.lote_devolucion_bultos: el bulto leído no se actualiza' using errcode = 'P0001';
  end if;
  if tg_op = 'DELETE' then
    v_lote := old.lote_id;
  else
    v_lote := new.lote_id;
  end if;
  perform 1 from app.lotes_devolucion l where l.id = v_lote and l.estado = 'ABIERTO' for share;
  if not found then
    raise exception 'el lote no está abierto: sus bultos no cambian' using errcode = 'P0001';
  end if;
  if tg_op = 'DELETE' then
    return old;
  end if;
  return new;
end $$;
drop trigger if exists t_lote_devolucion_bultos_abierto on app.lote_devolucion_bultos;
create trigger t_lote_devolucion_bultos_abierto before insert or update or delete on app.lote_devolucion_bultos
  for each row execute function app.lote_devolucion_abierto();

-- (5) Recibos (D-11, D-12) -------------------------------------------------------------------------
create table if not exists app.recibos_devolucion (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  lote_id uuid not null references app.lotes_devolucion (id),
  recibio_nombre text not null check (char_length(recibio_nombre) between 1 and 120),
  fecha_recibo date not null,
  archivo_ruta text not null,                              -- Storage privado (regla 6)
  archivo_sha256 text not null check (archivo_sha256 ~ '^[0-9a-f]{64}$'),
  archivo_mime text not null check (archivo_mime in ('image/jpeg', 'application/pdf')),
  registrado_por uuid not null,
  registrado_en timestamptz not null default now()
);

create table if not exists app.recibo_devolucion_bultos (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  recibo_id uuid not null references app.recibos_devolucion (id),
  lote_id uuid not null references app.lotes_devolucion (id),
  bulto_id uuid not null references app.bultos (id),
  constraint recibo_devolucion_bultos_unico unique (lote_id, bulto_id)
);

create or replace function app.recibo_devolucion_inmutable() returns trigger language plpgsql
  set search_path = '' as $$
begin
  raise exception 'app.% es inmutable: el recibo no cambia', tg_table_name using errcode = 'P0001';
end $$;
drop trigger if exists t_recibos_devolucion_inmutable on app.recibos_devolucion;
create trigger t_recibos_devolucion_inmutable before update or delete on app.recibos_devolucion
  for each row execute function app.recibo_devolucion_inmutable();
drop trigger if exists t_recibo_devolucion_bultos_inmutable on app.recibo_devolucion_bultos;
create trigger t_recibo_devolucion_bultos_inmutable before update or delete on app.recibo_devolucion_bultos
  for each row execute function app.recibo_devolucion_inmutable();

grant execute on function app.lote_devolucion_congelado(), app.devolucion_transiciones(),
  app.lote_devolucion_abierto(), app.recibo_devolucion_inmutable() to lucg_api;

-- (6) Notificaciones: acta de recepción o lote (D-13) ----------------------------------------------
alter table app.notificaciones alter column acta_id drop not null;
alter table app.notificaciones
  add column if not exists lote_devolucion_id uuid references app.lotes_devolucion (id);
alter table app.notificaciones drop constraint if exists notificaciones_origen;
alter table app.notificaciones
  add constraint notificaciones_origen check (num_nonnulls(acta_id, lote_devolucion_id) = 1);
create index if not exists notificaciones_lote_devolucion on app.notificaciones (lote_devolucion_id)
  where lote_devolucion_id is not null;

-- Las cuentas no ven lotes hasta 5.2 (A6), tampoco sus correos.
drop policy if exists cuenta_lee on app.notificaciones;
create policy cuenta_lee on app.notificaciones for select
  using (cuenta_id = app.org_id() and lote_devolucion_id is null);

-- (7) Índices, RLS y privilegios -------------------------------------------------------------------
create index if not exists lotes_devolucion_cuenta on app.lotes_devolucion (cuenta_id, creado_en desc);
create index if not exists devoluciones_cuenta on app.devoluciones (cuenta_id);
create index if not exists devoluciones_envio on app.devoluciones (envio_id);
create index if not exists devoluciones_lote on app.devoluciones (lote_id);
create index if not exists lote_devolucion_bultos_cuenta on app.lote_devolucion_bultos (cuenta_id);
create index if not exists lote_devolucion_bultos_envio on app.lote_devolucion_bultos (envio_id);
create index if not exists lote_devolucion_bultos_bulto on app.lote_devolucion_bultos (bulto_id);
create index if not exists recibos_devolucion_cuenta on app.recibos_devolucion (cuenta_id);
create index if not exists recibos_devolucion_lote on app.recibos_devolucion (lote_id);
create index if not exists recibo_devolucion_bultos_cuenta on app.recibo_devolucion_bultos (cuenta_id);
create index if not exists recibo_devolucion_bultos_recibo on app.recibo_devolucion_bultos (recibo_id);
create index if not exists recibo_devolucion_bultos_bulto on app.recibo_devolucion_bultos (bulto_id);

alter table app.motivos_devolucion enable row level security;
drop policy if exists interno_todo on app.motivos_devolucion;
create policy interno_todo on app.motivos_devolucion for all
  using (app.es_interno()) with check (app.es_interno());

do $$
declare
  t text;
begin
  foreach t in array array['lotes_devolucion', 'devoluciones', 'lote_devolucion_bultos', 'recibos_devolucion',
    'recibo_devolucion_bultos']
  loop
    execute format('alter table app.%I enable row level security', t);
    execute format('drop policy if exists interno_lee on app.%I', t);
    execute format('drop policy if exists interno_inserta on app.%I', t);
    execute format('create policy interno_lee on app.%I for select using (app.es_interno())', t);
    execute format('create policy interno_inserta on app.%I for insert with check (app.es_interno())', t);
  end loop;
end $$;

drop policy if exists interno_actualiza on app.lotes_devolucion;
create policy interno_actualiza on app.lotes_devolucion for update
  using (app.es_interno()) with check (app.es_interno());
drop policy if exists interno_actualiza on app.devoluciones;
create policy interno_actualiza on app.devoluciones for update
  using (app.es_interno()) with check (app.es_interno());
drop policy if exists interno_borra on app.lote_devolucion_bultos;
create policy interno_borra on app.lote_devolucion_bultos for delete using (app.es_interno());

-- Los default privileges de 0001 dan CRUD a lucg_api sobre tablas nuevas de app.
revoke insert, update, delete on app.motivos_devolucion from lucg_api;
grant select on app.motivos_devolucion to lucg_api;

revoke update, delete on app.lotes_devolucion, app.devoluciones from lucg_api;
grant select, insert on app.lotes_devolucion, app.devoluciones to lucg_api;
grant update (estado, referencia_aliado, cerrado_por, cerrado_en, anulado_por, anulado_en, motivo_anulacion,
  contenido, huella, pdf_ruta, pdf_sha256, modalidad, transportador, placa, guia_transportador, listo_en,
  salida_en, salida_registrada_por) on app.lotes_devolucion to lucg_api;
grant update (estado, lote_id, cancelado_por, cancelado_en, motivo_cancelacion) on app.devoluciones to lucg_api;

revoke update on app.lote_devolucion_bultos from lucg_api;
grant select, insert, delete on app.lote_devolucion_bultos to lucg_api;

revoke update, delete on app.recibos_devolucion, app.recibo_devolucion_bultos from lucg_api;
grant select, insert on app.recibos_devolucion, app.recibo_devolucion_bultos to lucg_api;
