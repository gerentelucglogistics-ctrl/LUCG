-- 0019 · Fase 2.4 · Captura rápida y etiqueta LUCG (D-02, D-03, D-06, D-07, ADR-027).
--
-- Orden de operaciones:
-- (1) Relación de captura (D-03): app.relaciones.origen; sha256, formato y ruta_original solo son obligatorios
--     si origen = 'ARCHIVO'; una relación CAPTURA nunca está en IMPORTANDO ni FALLIDA y hay a lo sumo una abierta
--     por cuenta.
-- (2) Sobrante con envío (D-02): app.relacion_bultos.anunciado y app.recepcion_novedades.envio_id (se fija una vez).
-- (3) Unicidad guía-posición (D-06/D-07): (envio_id, posicion) identifica un solo bulto en app.relacion_bultos.
-- (4) Auditoría de impresión (D-07): app.impresiones_etiqueta, con RLS e inmutable para lucg_api.
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- (1) Relación de captura (D-03) ----------------------------------------------
alter table app.relaciones add column if not exists origen text not null default 'ARCHIVO';

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'relaciones_origen_valido' and conrelid = 'app.relaciones'::regclass
  ) then
    alter table app.relaciones add constraint relaciones_origen_valido check (origen in ('ARCHIVO', 'CAPTURA'));
  end if;
end;
$$;

alter table app.relaciones alter column sha256 drop not null;
alter table app.relaciones alter column formato drop not null;
alter table app.relaciones alter column ruta_original drop not null;

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'relaciones_archivo_por_origen' and conrelid = 'app.relaciones'::regclass
  ) then
    -- ARCHIVO: los tres datos del archivo; CAPTURA: ninguno (no hay archivo que describir).
    alter table app.relaciones add constraint relaciones_archivo_por_origen check (
      (origen = 'ARCHIVO' and sha256 is not null and formato is not null and ruta_original is not null)
      or (origen <> 'ARCHIVO' and sha256 is null and formato is null and ruta_original is null)
    );
  end if;
end;
$$;

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'relaciones_captura_estado' and conrelid = 'app.relaciones'::regclass
  ) then
    alter table app.relaciones add constraint relaciones_captura_estado check (
      origen = 'ARCHIVO' or estado in ('ABIERTA', 'EN_RECEPCION', 'CERRADA')
    );
  end if;
end;
$$;

create unique index if not exists relaciones_captura_abierta on app.relaciones (cuenta_id)
  where origen = 'CAPTURA' and estado <> 'CERRADA';

comment on column app.relaciones.origen is
  'ARCHIVO: anunciada por un archivo de la cuenta (sha256, formato y ruta obligatorios); '
  'CAPTURA: armada en bodega por captura rápida, sin archivo (D-03)';

-- (2) Sobrante con envío (D-02) -----------------------------------------------
alter table app.relacion_bultos add column if not exists anunciado boolean not null default true;
comment on column app.relacion_bultos.anunciado is
  'false: bulto de un envío capturado desde un sobrante; no suma a esperados ni sale como RECIBIDO o FALTANTE en el acta';

alter table app.recepcion_novedades add column if not exists envio_id uuid references app.envios (id);
comment on column app.recepcion_novedades.envio_id is
  'Envío capturado desde el sobrante (D-02); null mientras no se capture; se fija una sola vez';
create index if not exists recepcion_novedades_envio on app.recepcion_novedades (envio_id);

create or replace function app.novedad_envio_una_vez() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
  if old.envio_id is not null and new.envio_id is distinct from old.envio_id then
    raise exception 'NOVEDAD_ENVIO_INMUTABLE' using errcode = 'P0001';
  end if;
  return new;
end $$;
drop trigger if exists t_novedad_envio_una_vez on app.recepcion_novedades;
create trigger t_novedad_envio_una_vez before update of envio_id on app.recepcion_novedades
  for each row execute function app.novedad_envio_una_vez();
grant execute on function app.novedad_envio_una_vez() to lucg_api;

-- (3) Unicidad guía-posición (D-06/D-07) --------------------------------------
do $$
begin
  if exists (
    select 1 from app.relacion_bultos group by envio_id, posicion having count(*) > 1
  ) then
    raise exception 'relacion_bultos tiene (envio_id, posicion) repetidos: revisar antes de 0019' using errcode = 'P0001';
  end if;
end;
$$;

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'relacion_bultos_envio_posicion_key' and conrelid = 'app.relacion_bultos'::regclass
  ) then
    alter table app.relacion_bultos add constraint relacion_bultos_envio_posicion_key unique (envio_id, posicion);
  end if;
end;
$$;

-- (4) Auditoría de impresión (D-07) -------------------------------------------
create table if not exists app.impresiones_etiqueta (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  envio_id uuid not null references app.envios (id),
  bulto_ids uuid[] not null check (cardinality(bulto_ids) between 1 and 99),
  motivo text not null check (motivo in ('PRIMERA', 'REIMPRESION', 'A_PEDIDO')),
  lote uuid not null,
  impreso_por uuid not null,
  impreso_en timestamptz not null default now()
);
create index if not exists impresiones_etiqueta_envio on app.impresiones_etiqueta (envio_id, impreso_en desc);
create index if not exists impresiones_etiqueta_cuenta on app.impresiones_etiqueta (cuenta_id);
create index if not exists impresiones_etiqueta_lote on app.impresiones_etiqueta (lote);

alter table app.impresiones_etiqueta enable row level security;
drop policy if exists interno_lee on app.impresiones_etiqueta;
drop policy if exists interno_inserta on app.impresiones_etiqueta;
drop policy if exists cuenta_lee on app.impresiones_etiqueta;
create policy interno_lee on app.impresiones_etiqueta for select using (app.es_interno());
create policy interno_inserta on app.impresiones_etiqueta for insert with check (app.es_interno());
create policy cuenta_lee on app.impresiones_etiqueta for select using (cuenta_id = app.org_id());

-- Los default privileges de 0001 dan CRUD a lucg_api sobre tablas nuevas de app: la auditoría no se edita.
grant select, insert on app.impresiones_etiqueta to lucg_api;
revoke update, delete on app.impresiones_etiqueta from lucg_api;

comment on table app.impresiones_etiqueta is
  'Auditoría de impresión de etiquetas LUCG: quién, cuándo, qué bultos; nunca se edita; '
  'resolver una etiqueta no depende de esta tabla (D-07)';
