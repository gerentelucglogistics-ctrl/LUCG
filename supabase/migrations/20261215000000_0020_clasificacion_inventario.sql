-- 0020 · Fase 2.5 · Clasificación, inventario y bloqueos (D-01, D-06, D-07, D-08, D-10, D-12, D-13, ADR-028).
--
-- Orden de operaciones:
-- (1) Motivo de bloqueo NO_UBICADO (D-10): se usa solo desde el reporte de un conteo cerrado.
-- (2) Zona en la proyección protegida (D-01, D-06): app.envios.zona_id solo cambia con registrar_evento.
-- (3) Índice de bultos en bodega para el lógico del conteo (N01).
-- (4) Conteo de inventario (D-07, D-08, D-13): app.conteos_inventario (cabecera de bodega, sin cuenta_id, ADR-028)
--     y app.conteo_lecturas (con cuenta_id), con sus unicidades.
-- (5) Conteo congelado al cerrar o anular; lecturas inmutables y solo en un conteo ABIERTO.
-- (6) RLS solo interna, grants y revokes para lucg_api.
-- (7) Aviso informativo: bultos disponibles para asignación cuyo envío aún no tiene zona.
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- (1) Motivo NO_UBICADO (D-10) ------------------------------------------------
insert into app.motivos_bloqueo (codigo, nombre) values ('NO_UBICADO', 'No ubicado en conteo')
on conflict (codigo) do nothing;

-- (2) Zona en la proyección protegida (D-01, D-06) ---------------------------
create or replace function app.proteger_proyeccion_envio() returns trigger language plpgsql as $$
begin
  if tg_op = 'INSERT' then
    if (new.estado_operativo, new.custodia_tipo, new.custodia_id, new.estado_recaudo, new.estado_facturacion,
        new.marcas, new.zona_id)
       is distinct from ('GUIA_CREADA'::app.estado_operativo, 'REMITENTE'::app.tipo_custodia, null::uuid,
                         case when coalesce(new.monto_recaudo, 0) <= 0 then 'NO_APLICA'::app.estado_recaudo
                              else 'PENDIENTE'::app.estado_recaudo end,
                         'NO_FACTURABLE'::app.estado_facturacion, '{}'::text[], null::uuid) then
      raise exception 'La proyección de un envío nuevo solo la fija registrar_evento' using errcode = 'P0001';
    end if;
    return new;
  end if;
  if (new.estado_operativo, new.custodia_tipo, new.custodia_id, new.estado_recaudo, new.estado_facturacion,
      new.marcas, new.zona_id)
     is distinct from (old.estado_operativo, old.custodia_tipo, old.custodia_id, old.estado_recaudo,
                       old.estado_facturacion, old.marcas, old.zona_id) then
    if not app.evento_en_curso_es_ultimo(new.id) then
      raise exception 'La proyección del envío % solo cambia con registrar_evento', new.id using errcode = 'P0001';
    end if;
  end if;
  return new;
end $$;
drop trigger if exists t_envios_proyeccion on app.envios;
create trigger t_envios_proyeccion
  before insert or update of estado_operativo, custodia_tipo, custodia_id, estado_recaudo, estado_facturacion,
    marcas, zona_id on app.envios
  for each row execute function app.proteger_proyeccion_envio();

-- (3) Lógico del conteo: bultos en bodega por estado (N01: diseñar para 2.000 por día) ----
create index if not exists bultos_en_bodega on app.bultos (estado)
  where custodia_tipo = 'BODEGA'
    and estado in ('RECIBIDO_BODEGA', 'CON_DIFERENCIA_RECEPCION', 'DISPONIBLE_ASIGNACION', 'BLOQUEADO_BODEGA');

-- (4) Conteo de inventario (D-07, D-08, D-13) ---------------------------------
create table if not exists app.conteos_inventario (
  id uuid primary key default gen_random_uuid(),
  numero int generated always as identity unique,          -- para la pantalla y el PDF
  bodega_id uuid not null references app.bodegas (id),
  filtro_cuenta_id uuid references app.cuentas (id),       -- D-07: total, por cuenta o por zona
  filtro_zona_id uuid references app.zonas (id),
  estado text not null default 'ABIERTO' check (estado in ('ABIERTO', 'CERRADO', 'ANULADO')),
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
  creado_en timestamptz not null default now(),
  constraint conteos_inventario_cerrado_completo
    check ((estado = 'CERRADO') = (contenido is not null and huella is not null and cerrado_en is not null)),
  constraint conteos_inventario_anulado_completo
    check ((estado = 'ANULADO') = (anulado_en is not null and anulado_por is not null
                                   and motivo_anulacion is not null))
);
comment on table app.conteos_inventario is
  'Conteo de inventario de una bodega (ADR-028): sin cuenta_id porque cruza cuentas; solo interno. '
  'Al cerrar o anular queda congelado (t_conteos_inventario_congelado).';

create table if not exists app.conteo_lecturas (
  id uuid primary key default gen_random_uuid(),
  conteo_id uuid not null references app.conteos_inventario (id),
  cuenta_id uuid references app.cuentas (id),              -- null solo si NO_IDENTIFICADO o AMBIGUO
  codigo_leido text not null,
  resultado text not null check (resultado in ('IDENTIFICADO', 'NO_IDENTIFICADO', 'AMBIGUO')),
  envio_id uuid references app.envios (id),
  bulto_id uuid references app.bultos (id),
  leido_por uuid not null,
  hora_dispositivo timestamptz,
  leido_en timestamptz not null default now(),
  constraint conteo_lecturas_identificado_completo
    check ((resultado = 'IDENTIFICADO') = (bulto_id is not null and cuenta_id is not null))
);
comment on table app.conteo_lecturas is
  'Lecturas físicas de un conteo de inventario (ADR-028): inmutables, solo en un conteo ABIERTO; solo interno.';

create unique index if not exists conteo_lecturas_bulto on app.conteo_lecturas (conteo_id, bulto_id)
  where bulto_id is not null;                               -- doble lectura = YA_LEIDO, no duplica
create index if not exists conteo_lecturas_cuenta on app.conteo_lecturas (cuenta_id);
create index if not exists conteo_lecturas_conteo on app.conteo_lecturas (conteo_id, leido_en);
create unique index if not exists conteos_uno_abierto on app.conteos_inventario (
  bodega_id,
  coalesce(filtro_cuenta_id, '00000000-0000-0000-0000-000000000000'::uuid),
  coalesce(filtro_zona_id, '00000000-0000-0000-0000-000000000000'::uuid)
) where estado = 'ABIERTO';

-- (5) Congelado e inmutabilidad (D-13) ----------------------------------------
create or replace function app.conteo_congelado() returns trigger language plpgsql set search_path = '' as $$
begin
  -- Identidad del conteo: nunca cambia.
  if new.numero is distinct from old.numero
     or new.bodega_id is distinct from old.bodega_id
     or new.filtro_cuenta_id is distinct from old.filtro_cuenta_id
     or new.filtro_zona_id is distinct from old.filtro_zona_id
     or new.abierto_por is distinct from old.abierto_por
     or new.abierto_en is distinct from old.abierto_en
     or new.creado_en is distinct from old.creado_en then
    raise exception 'app.conteos_inventario: la identidad del conteo es inmutable' using errcode = 'P0001';
  end if;
  if new.estado is distinct from old.estado
     and not (old.estado = 'ABIERTO' and new.estado in ('CERRADO', 'ANULADO')) then
    raise exception 'transición de conteo inválida' using errcode = 'P0001';
  end if;
  if old.estado <> 'ABIERTO' then
    -- Cerrado o anulado: nada cambia salvo pdf_ruta / pdf_sha256 de null a valor.
    if new.contenido is distinct from old.contenido
       or new.huella is distinct from old.huella
       or new.cerrado_por is distinct from old.cerrado_por
       or new.cerrado_en is distinct from old.cerrado_en
       or new.anulado_por is distinct from old.anulado_por
       or new.anulado_en is distinct from old.anulado_en
       or new.motivo_anulacion is distinct from old.motivo_anulacion then
      raise exception 'app.conteos_inventario es inmutable: el conteo cerrado o anulado no se modifica'
        using errcode = 'P0001';
    end if;
    if (old.pdf_ruta is not null and new.pdf_ruta is distinct from old.pdf_ruta)
       or (old.pdf_sha256 is not null and new.pdf_sha256 is distinct from old.pdf_sha256) then
      raise exception 'app.conteos_inventario: valor ya fijado, no se cambia' using errcode = 'P0001';
    end if;
  end if;
  return new;
end $$;
drop trigger if exists t_conteos_inventario_congelado on app.conteos_inventario;
create trigger t_conteos_inventario_congelado before update on app.conteos_inventario
  for each row execute function app.conteo_congelado();

create or replace function app.conteo_lectura_inmutable() returns trigger language plpgsql set search_path = '' as $$
begin
  raise exception 'app.conteo_lecturas es inmutable: las lecturas de un conteo no cambian' using errcode = 'P0001';
end $$;
drop trigger if exists t_conteo_lecturas_inmutable on app.conteo_lecturas;
create trigger t_conteo_lecturas_inmutable before update or delete on app.conteo_lecturas
  for each row execute function app.conteo_lectura_inmutable();

create or replace function app.conteo_lectura_en_abierto() returns trigger language plpgsql set search_path = '' as $$
begin
  if not exists (
    select 1 from app.conteos_inventario c where c.id = new.conteo_id and c.estado = 'ABIERTO'
  ) then
    raise exception 'el conteo no está abierto: no admite lecturas' using errcode = 'P0001';
  end if;
  return new;
end $$;
drop trigger if exists t_conteo_lecturas_en_abierto on app.conteo_lecturas;
create trigger t_conteo_lecturas_en_abierto before insert on app.conteo_lecturas
  for each row execute function app.conteo_lectura_en_abierto();

grant execute on function app.conteo_congelado(), app.conteo_lectura_inmutable(), app.conteo_lectura_en_abierto()
  to lucg_api;

-- (6) RLS: solo interna (ADR-028) ---------------------------------------------
alter table app.conteos_inventario enable row level security;
alter table app.conteo_lecturas enable row level security;

drop policy if exists interno_lee on app.conteos_inventario;
drop policy if exists interno_inserta on app.conteos_inventario;
drop policy if exists interno_actualiza on app.conteos_inventario;
create policy interno_lee on app.conteos_inventario for select using (app.es_interno());
create policy interno_inserta on app.conteos_inventario for insert with check (app.es_interno());
create policy interno_actualiza on app.conteos_inventario for update
  using (app.es_interno()) with check (app.es_interno());

drop policy if exists interno_lee on app.conteo_lecturas;
drop policy if exists interno_inserta on app.conteo_lecturas;
create policy interno_lee on app.conteo_lecturas for select using (app.es_interno());
create policy interno_inserta on app.conteo_lecturas for insert with check (app.es_interno());

-- Los default privileges de 0001 dan CRUD a lucg_api sobre tablas nuevas de app: aquí nada se borra.
grant select, insert, update on app.conteos_inventario to lucg_api;
revoke delete on app.conteos_inventario from lucg_api;
grant select, insert on app.conteo_lecturas to lucg_api;
revoke update, delete on app.conteo_lecturas from lucg_api;

-- (7) Aviso informativo (nunca falla por datos) -------------------------------
do $$
declare
  v_sin_zona bigint;
begin
  select count(*) into v_sin_zona
    from app.bultos b join app.envios e on e.id = b.envio_id
   where b.estado = 'DISPONIBLE_ASIGNACION' and e.zona_id is null;
  raise notice '0020: bultos disponibles para asignación con envío sin zona: %', v_sin_zona;
end $$;
