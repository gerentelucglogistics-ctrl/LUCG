-- 0030 · Fase 4.2 · ADR-036 · Reporte diario a cuentas y listas de facturables (R52).
--
-- Orden de operaciones:
-- (1) app.reportes_diarios (D-06, D-14): uno por cuenta y día; congelado al emitir; el Excel y el reconteo se
--     escriben una vez.
-- (2) app.reporte_diario_eventos (D-09): un evento queda informado como máximo en un reporte.
-- (3) app.listas_facturables (D-14): una por cuenta y mes, congelada con huella.
-- (4) app.lista_facturable_envios (D-15): un envío entra una sola vez por clase.
-- (5) app.notificaciones: tercer origen, el reporte diario; la cuenta no ve sus correos.
-- (6) Bucket privado `reportes` (regla 6).
-- (7) Índices, RLS solo interna, grants y revokes para lucg_api.
-- No es un evento: app.eventos no cambia y sigue inmutable (regla 2).
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- (1) Reporte diario (D-06, D-14) ------------------------------------------------------------------
create table if not exists app.reportes_diarios (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  dia date not null,                                       -- día de Bogotá que cubre (regla 7)
  contenido jsonb not null,
  huella text not null check (huella ~ '^[0-9a-f]{64}$'),
  totales jsonb not null,
  con_contenido boolean not null,                          -- falso: no se envía, queda anotado (D-08)
  datos_hasta timestamptz not null,
  datos_incompletos boolean not null,
  emitido_en timestamptz not null default now(),
  xlsx_ruta text,                                          -- Storage privado (regla 6)
  xlsx_sha256 text check (xlsx_sha256 ~ '^[0-9a-f]{64}$'),
  reconteo jsonb,                                          -- D-17
  reconteo_en timestamptz,
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now(),
  constraint reportes_diarios_uno_por_dia unique (cuenta_id, dia),
  constraint reportes_diarios_id_cuenta unique (id, cuenta_id),
  constraint reportes_diarios_xlsx_completo check (num_nonnulls(xlsx_ruta, xlsx_sha256) in (0, 2)),
  constraint reportes_diarios_xlsx_con_contenido check (xlsx_ruta is null or con_contenido),
  constraint reportes_diarios_reconteo_completo check (num_nonnulls(reconteo, reconteo_en) in (0, 2))
);
comment on table app.reportes_diarios is
  'Reporte diario de una cuenta (ADR-036): congelado al emitir (t_reportes_diarios_congelado). El estado del '
  'correo no se guarda: se deriva de app.notificaciones. Solo interna hasta 5.2.';

create or replace function app.reporte_diario_congelado() returns trigger language plpgsql
  set search_path = '' as $$
begin
  if tg_op = 'DELETE'
     or new.id is distinct from old.id
     or new.cuenta_id is distinct from old.cuenta_id
     or new.dia is distinct from old.dia
     or new.contenido is distinct from old.contenido
     or new.huella is distinct from old.huella
     or new.totales is distinct from old.totales
     or new.con_contenido is distinct from old.con_contenido
     or new.datos_hasta is distinct from old.datos_hasta
     or new.datos_incompletos is distinct from old.datos_incompletos
     or new.emitido_en is distinct from old.emitido_en
     or new.creado_en is distinct from old.creado_en then
    raise exception 'app.reportes_diarios: el reporte emitido no se modifica ni se borra'
      using errcode = 'P0001';
  end if;
  if (old.xlsx_ruta is not null and new.xlsx_ruta is distinct from old.xlsx_ruta)
     or (old.xlsx_sha256 is not null and new.xlsx_sha256 is distinct from old.xlsx_sha256)
     or (old.reconteo is not null and new.reconteo is distinct from old.reconteo)
     or (old.reconteo_en is not null and new.reconteo_en is distinct from old.reconteo_en) then
    raise exception 'app.reportes_diarios: valor ya fijado, no se cambia' using errcode = 'P0001';
  end if;
  return new;
end $$;
drop trigger if exists t_reportes_diarios_congelado on app.reportes_diarios;
create trigger t_reportes_diarios_congelado before update or delete on app.reportes_diarios
  for each row execute function app.reporte_diario_congelado();
drop trigger if exists t_reportes_diarios_touch on app.reportes_diarios;
create trigger t_reportes_diarios_touch before update on app.reportes_diarios
  for each row execute function app.touch_actualizado_en();

-- (2) Eventos ya informados (D-09) -----------------------------------------------------------------
create table if not exists app.reporte_diario_eventos (
  evento_id uuid primary key references app.eventos (id),
  reporte_id uuid not null,
  cuenta_id uuid not null references app.cuentas (id),
  constraint reporte_diario_eventos_reporte foreign key (reporte_id, cuenta_id)
    references app.reportes_diarios (id, cuenta_id)
);

-- (3) Listas de facturables (D-14) -----------------------------------------------------------------
create table if not exists app.listas_facturables (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  periodo text not null
    constraint listas_facturables_periodo check (periodo ~ '^20[2-9][0-9]-(0[1-9]|1[0-2])$'),
  evento_facturable text not null,                         -- el del contrato con que se armó
  contenido jsonb not null,
  huella text not null check (huella ~ '^[0-9a-f]{64}$'),
  confirmada_por uuid not null references app.usuarios (id),
  confirmada_en timestamptz not null default now(),
  constraint listas_facturables_una_por_periodo unique (cuenta_id, periodo),
  constraint listas_facturables_id_cuenta unique (id, cuenta_id)
);
comment on table app.listas_facturables is
  'Lista de facturables confirmada de una cuenta y mes (ADR-036): no se recalcula ni se reabre. Sin montos. '
  'Solo interna hasta 5.2.';

-- (4) Envíos de cada lista (D-15) ------------------------------------------------------------------
create table if not exists app.lista_facturable_envios (
  id uuid primary key default gen_random_uuid(),
  lista_id uuid not null,
  cuenta_id uuid not null references app.cuentas (id),
  envio_id uuid not null references app.envios (id),
  clase text not null
    constraint lista_facturable_envios_clase check (clase in ('FACTURABLE', 'DEVUELTO')),
  hecho_en timestamptz not null,
  constraint lista_facturable_envios_una_vez unique (envio_id, clase),
  constraint lista_facturable_envios_lista foreign key (lista_id, cuenta_id)
    references app.listas_facturables (id, cuenta_id)
);

create or replace function app.reporte_inmutable() returns trigger language plpgsql
  set search_path = '' as $$
begin
  raise exception 'app.% es inmutable', tg_table_name using errcode = 'P0001';
end $$;
drop trigger if exists t_reporte_diario_eventos_inmutable on app.reporte_diario_eventos;
create trigger t_reporte_diario_eventos_inmutable before update or delete on app.reporte_diario_eventos
  for each row execute function app.reporte_inmutable();
drop trigger if exists t_listas_facturables_inmutable on app.listas_facturables;
create trigger t_listas_facturables_inmutable before update or delete on app.listas_facturables
  for each row execute function app.reporte_inmutable();
drop trigger if exists t_lista_facturable_envios_inmutable on app.lista_facturable_envios;
create trigger t_lista_facturable_envios_inmutable before update or delete on app.lista_facturable_envios
  for each row execute function app.reporte_inmutable();

grant execute on function app.reporte_diario_congelado(), app.reporte_inmutable() to lucg_api;

-- (5) Notificaciones: acta, lote o reporte diario --------------------------------------------------
alter table app.notificaciones
  add column if not exists reporte_diario_id uuid references app.reportes_diarios (id);
alter table app.notificaciones drop constraint if exists notificaciones_origen;
alter table app.notificaciones
  add constraint notificaciones_origen
  check (num_nonnulls(acta_id, lote_devolucion_id, reporte_diario_id) = 1);
create index if not exists notificaciones_reporte_diario on app.notificaciones (reporte_diario_id)
  where reporte_diario_id is not null;

-- Las cuentas no ven lotes ni reportes hasta 5.2, tampoco sus correos.
drop policy if exists cuenta_lee on app.notificaciones;
create policy cuenta_lee on app.notificaciones for select
  using (cuenta_id = app.org_id() and lote_devolucion_id is null and reporte_diario_id is null);

-- (6) Storage privado (regla 6) --------------------------------------------------------------------
-- Sin políticas en storage.objects: solo la API y el worker con la clave de servicio; URLs firmadas.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types) values
  ('reportes', 'reportes', false, 10485760,
   array['application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'])
on conflict (id) do nothing;

-- (7) Índices, RLS y privilegios -------------------------------------------------------------------
-- cuenta_id de reportes y listas, y envio_id de los renglones, ya van primeros en sus `unique`.
create index if not exists reportes_diarios_dia on app.reportes_diarios (dia desc);
create index if not exists reporte_diario_eventos_cuenta on app.reporte_diario_eventos (cuenta_id);
create index if not exists reporte_diario_eventos_reporte on app.reporte_diario_eventos (reporte_id);
create index if not exists lista_facturable_envios_cuenta on app.lista_facturable_envios (cuenta_id);
create index if not exists lista_facturable_envios_lista on app.lista_facturable_envios (lista_id);

do $$
declare
  t text;
begin
  foreach t in array array['reportes_diarios', 'reporte_diario_eventos', 'listas_facturables',
    'lista_facturable_envios']
  loop
    execute format('alter table app.%I enable row level security', t);
    execute format('drop policy if exists interno_lee on app.%I', t);
    execute format('drop policy if exists interno_inserta on app.%I', t);
    execute format('create policy interno_lee on app.%I for select using (app.es_interno())', t);
    execute format('create policy interno_inserta on app.%I for insert with check (app.es_interno())', t);
  end loop;
end $$;

drop policy if exists interno_actualiza on app.reportes_diarios;
create policy interno_actualiza on app.reportes_diarios for update
  using (app.es_interno()) with check (app.es_interno());

-- Los default privileges de 0001 dan CRUD a lucg_api sobre tablas nuevas de app.
revoke update, delete on app.reportes_diarios, app.reporte_diario_eventos, app.listas_facturables,
  app.lista_facturable_envios from lucg_api;
grant select, insert on app.reportes_diarios, app.reporte_diario_eventos, app.listas_facturables,
  app.lista_facturable_envios to lucg_api;
grant update (xlsx_ruta, xlsx_sha256, reconteo, reconteo_en) on app.reportes_diarios to lucg_api;
