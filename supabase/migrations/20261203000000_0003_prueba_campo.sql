-- 0003_prueba_campo: tablas, fotos y bucket DESECHABLES de la prueba de campo (fase 0.3, D-10/D-12). Se borran en 3.5.

create table app.prueba_campo_eventos (
  id uuid primary key,  -- generado en el teléfono (idempotencia natural)
  cuenta_id uuid not null references app.cuentas(id),
  lote_id uuid not null,
  tipo text not null check (tipo in ('RECEPCION','ENTREGA','ENTREGA_PARCIAL','NOVEDAD','CIERRE_RUTA','PASO_PRUEBA')),
  envio_ref text not null,
  bulto_ref text,
  hora_dispositivo timestamptz not null,
  hora_servidor timestamptz not null default now(),
  usuario_id uuid not null,
  dispositivo_id text not null,
  payload jsonb not null default '{}'::jsonb
);
create index on app.prueba_campo_eventos (cuenta_id);
create index on app.prueba_campo_eventos (dispositivo_id, hora_dispositivo);

create table app.prueba_campo_fotos (
  id uuid primary key,
  evento_id uuid not null references app.prueba_campo_eventos(id),
  cuenta_id uuid not null references app.cuentas(id),
  ruta text not null unique,
  bytes int,
  estado text not null default 'PENDIENTE' check (estado in ('PENDIENTE','SUBIDA')),
  creado_en timestamptz not null default now(),
  confirmada_en timestamptz
);
create index on app.prueba_campo_fotos (cuenta_id);

alter table app.prueba_campo_eventos enable row level security;
alter table app.prueba_campo_fotos enable row level security;

create policy interno_todo on app.prueba_campo_eventos for all using (app.es_interno()) with check (app.es_interno());
create policy cuenta_propia on app.prueba_campo_eventos for select using (cuenta_id = app.org_id());
create policy interno_todo on app.prueba_campo_fotos for all using (app.es_interno()) with check (app.es_interno());
create policy cuenta_propia on app.prueba_campo_fotos for select using (cuenta_id = app.org_id());

-- Los default privileges de 0001 ya dan CRUD a lucg_api sobre tablas nuevas del esquema app.
-- Bucket privado; sin políticas en storage.objects (solo la API firma con la clave de servicio).
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('prueba-campo', 'prueba-campo', false, 512000, array['image/jpeg'])
on conflict (id) do nothing;
