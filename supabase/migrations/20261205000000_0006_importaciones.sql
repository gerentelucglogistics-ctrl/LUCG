-- 0006_importaciones: reporte persistido de las importaciones de conectores (fase 1.2, D-07) y bucket privado del original (regla 6).
-- Sin enums nuevos: text + check, como 0003.

create table app.importaciones (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas(id),
  conector text not null default 'IMILE' check (conector in ('IMILE')),
  tipo text not null check (tipo in ('LLEGADA','ENTREGAS')),
  sha256 text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  ruta_storage text not null,
  nombre_archivo text,
  origen text not null check (origen in ('API','CLI')),
  usuario_id uuid,
  estado text not null default 'PENDIENTE'
    check (estado in ('PENDIENTE','PROCESANDO','COMPLETADA','COMPLETADA_CON_ERRORES','FALLIDA')),
  filas_total int,
  creadas int not null default 0,
  aplicadas int not null default 0,
  repetidas int not null default 0,
  conflictos int not null default 0,
  errores int not null default 0,
  sin_llegada_registrada int not null default 0,
  fuera_cobertura int not null default 0,
  error text,
  creado_en timestamptz not null default now(),
  iniciado_en timestamptz,
  terminado_en timestamptz,
  actualizado_en timestamptz not null default now()
);
create index on app.importaciones (cuenta_id, creado_en desc);
create index on app.importaciones (sha256);
create trigger t_importaciones_touch before update on app.importaciones for each row execute function app.touch_actualizado_en();

create table app.importacion_filas (
  id bigserial primary key,
  importacion_id uuid not null references app.importaciones(id),
  cuenta_id uuid not null references app.cuentas(id),
  fila int not null check (fila >= 2),
  guia text,
  resultado text not null check (resultado in ('creada','aplicada','repetida','conflicto','error')),
  motivo text,
  diferencias text[] not null default '{}',
  marcas text[] not null default '{}',
  evento_id uuid references app.eventos(id),
  envio_id uuid references app.envios(id),
  creado_en timestamptz not null default now(),
  unique (importacion_id, fila)  -- reanudar una importación no duplica filas
);
create index on app.importacion_filas (cuenta_id);
create index on app.importacion_filas (importacion_id, resultado);

alter table app.importaciones enable row level security;
alter table app.importacion_filas enable row level security;

create policy interno_todo on app.importaciones for all using (app.es_interno()) with check (app.es_interno());
create policy cuenta_propia on app.importaciones for select using (cuenta_id = app.org_id());
create policy interno_todo on app.importacion_filas for all using (app.es_interno()) with check (app.es_interno());
create policy cuenta_propia on app.importacion_filas for select using (cuenta_id = app.org_id());

-- Los default privileges de 0001 ya dan CRUD a lucg_api sobre tablas nuevas del esquema app y uso de sus secuencias (bigserial).
-- Bucket privado; sin políticas en storage.objects (solo la API y el worker con la clave de servicio).
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('importaciones', 'importaciones', false, 10485760,
        array['application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'])
on conflict (id) do nothing;
