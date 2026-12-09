-- 0014 · Fase 2.2 · Catálogo de bodegas (D-11, ADR-010, regla 8).
-- Idempotente: se puede reejecutar sin duplicar filas ni fallar. La custodia en bodega (eventos.ubicacion_id) no
-- lleva FK a este catálogo (app.eventos es inmutable); la verificación la hace el servicio de envíos.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

create table if not exists app.bodegas (
  id uuid primary key default gen_random_uuid(),
  codigo text unique not null,
  nombre text not null,
  municipio_codigo text references app.municipios (codigo),
  principal boolean not null default false,
  activo boolean not null default true,
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now()
);

-- A lo sumo una bodega principal.
create unique index if not exists bodegas_una_principal on app.bodegas (principal) where principal;

drop trigger if exists t_bodegas_touch on app.bodegas;
create trigger t_bodegas_touch before update on app.bodegas
  for each row execute function app.touch_actualizado_en();

-- La bodega principal de LUCG (sin dirección ni municipio por ahora, D-11). El código la busca por `principal`.
insert into app.bodegas (id, codigo, nombre, principal) values
  ('b0de9a00-0000-4000-8000-000000000001', 'APARTADO', 'Bodega principal Apartadó', true)
on conflict (codigo) do nothing;

alter table app.bodegas enable row level security;
drop policy if exists lectura on app.bodegas;
drop policy if exists interno_todo on app.bodegas;
create policy lectura on app.bodegas for select using (app.org_tipo() in ('lucg', 'cuenta'));
create policy interno_todo on app.bodegas for all using (app.es_interno()) with check (app.es_interno());
-- Solo lectura para la API: el catálogo cambia por migración (ADR-010). Los default privileges de 0001 dan CRUD a
-- lucg_api sobre tablas nuevas del esquema app: se quitan INSERT, UPDATE y DELETE.
grant select on app.bodegas to lucg_api;
revoke insert, update, delete on app.bodegas from lucg_api;
