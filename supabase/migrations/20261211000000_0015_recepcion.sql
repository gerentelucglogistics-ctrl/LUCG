-- 0015 · Fase 2.3 · Relación de llegada, recepción, acta y notificación (D-04, D-08, D-11, D-12, D-13; ADR-024, ADR-025).
--
-- - app.relaciones, app.relacion_filas, app.relacion_bultos: el archivo que anuncia la llegada, su reporte por fila
--   (reanudable) y los bultos que creó, para recibirlos por escaneo.
-- - app.recepcion_novedades: sobrantes leídos en la recepción, sin envío; un acta los incluye después.
-- - app.actas_recepcion y app.acta_renglones: el acta congelada al cerrar la recepción (huella sha256) y sus renglones.
--   Las columnas congeladas no cambian nunca (trigger); el estado solo sigue las transiciones de D-12.
-- - app.notificaciones: cola del correo del acta (D-13); las 24 h de aceptación tácita corren desde el envío.
-- - app.cuentas.correos_notificacion y app.correos_administradores(p_cuenta): destinatarios del acta.
-- - Buckets privados evidencias (fotos JPEG) y actas (PDF); importaciones admite también CSV (regla 6).
-- Ninguna fila de la fase se borra: lucg_api no tiene DELETE en estas tablas.
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- (1) Relaciones de llegada ---------------------------------------------------
create table if not exists app.relaciones (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  nombre_archivo text,
  sha256 text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  formato text not null check (formato in ('XLSX', 'CSV')),
  ruta_original text not null,
  fecha_anunciada date not null,
  estado text not null default 'IMPORTANDO'
    check (estado in ('IMPORTANDO', 'ABIERTA', 'EN_RECEPCION', 'CERRADA', 'FALLIDA')),
  filas_total int,
  envios_creados int not null default 0,
  filas_repetidas int not null default 0,
  filas_error int not null default 0,
  codigo_error text,
  creado_por uuid not null,
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now(),
  cerrada_por uuid,
  cerrada_en timestamptz,
  motivo_cierre text
);
create index if not exists relaciones_cuenta_creado on app.relaciones (cuenta_id, creado_en desc);
create index if not exists relaciones_cuenta_estado on app.relaciones (cuenta_id, estado);
drop trigger if exists t_relaciones_touch on app.relaciones;
create trigger t_relaciones_touch before update on app.relaciones
  for each row execute function app.touch_actualizado_en();

create table if not exists app.relacion_filas (
  id uuid primary key default gen_random_uuid(),
  relacion_id uuid not null references app.relaciones (id),
  cuenta_id uuid not null references app.cuentas (id),
  fila int not null check (fila >= 1),
  resultado text not null check (resultado in ('creada', 'repetida', 'error')),
  referencia text,
  envio_id uuid references app.envios (id),
  motivo text,
  creado_en timestamptz not null default now(),
  unique (relacion_id, fila)  -- reanudar la importación no duplica filas
);
create index if not exists relacion_filas_cuenta on app.relacion_filas (cuenta_id);

create table if not exists app.relacion_bultos (
  relacion_id uuid not null references app.relaciones (id),
  cuenta_id uuid not null references app.cuentas (id),
  envio_id uuid not null references app.envios (id),
  bulto_id uuid not null unique references app.bultos (id),  -- un bulto llega en una sola relación
  posicion int not null check (posicion >= 1),               -- 1..n dentro del envío
  codigo_propio boolean not null,                            -- true: código LUCG; false: código del aliado
  primary key (relacion_id, bulto_id)
);
create index if not exists relacion_bultos_envio on app.relacion_bultos (relacion_id, envio_id);
create index if not exists relacion_bultos_cuenta on app.relacion_bultos (cuenta_id);

-- (2) Actas de recepción ------------------------------------------------------
create table if not exists app.actas_recepcion (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  relacion_id uuid not null references app.relaciones (id),
  numero int not null check (numero >= 1),
  tipo text not null check (tipo in ('PRINCIPAL', 'COMPLEMENTARIA')),
  contenido jsonb not null,
  huella text not null check (huella ~ '^[0-9a-f]{64}$'),
  cerrada_por uuid not null,
  cerrada_en timestamptz not null,
  estado text not null default 'EMITIDA' check (estado in ('EMITIDA', 'ACEPTADA_TACITA', 'OBJETADA', 'RESUELTA')),
  vence_en timestamptz,               -- 24 h desde la notificación efectivamente enviada (D-12)
  aceptada_en timestamptz,
  objecion_recibida_en timestamptz,
  objecion_registrada_por uuid,
  objecion_motivo text,
  resuelta_en timestamptz,
  resuelta_por uuid,
  resolucion text,
  pdf_ruta text,
  pdf_sha256 text check (pdf_sha256 ~ '^[0-9a-f]{64}$'),
  cierre_eventos_en timestamptz,      -- el job registró RECEPCION_CERRADA de los bultos del acta
  creado_en timestamptz not null default now(),
  unique (relacion_id, numero)
);
create index if not exists actas_recepcion_cuenta on app.actas_recepcion (cuenta_id, cerrada_en desc);
create index if not exists actas_recepcion_por_vencer on app.actas_recepcion (vence_en) where estado = 'EMITIDA';

-- (3) Novedades de recepción (sobrantes, sin envío) ---------------------------
create table if not exists app.recepcion_novedades (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  relacion_id uuid not null references app.relaciones (id),
  tipo text not null check (tipo in ('SOBRANTE')),
  codigo_leido text not null,
  observacion text,
  foto_sha256 text check (foto_sha256 ~ '^[0-9a-f]{64}$'),
  registrado_por uuid not null,
  registrado_en timestamptz not null,
  acta_id uuid references app.actas_recepcion (id),  -- null hasta que un acta la incluye
  creado_en timestamptz not null default now()
);
create index if not exists recepcion_novedades_relacion on app.recepcion_novedades (relacion_id);
create index if not exists recepcion_novedades_cuenta on app.recepcion_novedades (cuenta_id);

create table if not exists app.acta_renglones (
  id uuid primary key default gen_random_uuid(),
  acta_id uuid not null references app.actas_recepcion (id),
  cuenta_id uuid not null references app.cuentas (id),
  orden int not null check (orden >= 1),
  tipo text not null check (tipo in ('RECIBIDO', 'FALTANTE', 'SOBRANTE', 'DANADO')),
  referencia text,
  codigo_bulto text,
  envio_id uuid references app.envios (id),
  bulto_id uuid references app.bultos (id),
  causa text,
  origen text,
  observacion text,
  foto_sha256 text check (foto_sha256 ~ '^[0-9a-f]{64}$'),
  novedad_id uuid references app.recepcion_novedades (id),
  unique (acta_id, orden)
);
create index if not exists acta_renglones_cuenta on app.acta_renglones (cuenta_id);

-- (4) Notificaciones (cola del correo del acta, D-13) -------------------------
create table if not exists app.notificaciones (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  acta_id uuid not null references app.actas_recepcion (id),
  canal text not null default 'CORREO' check (canal in ('CORREO')),
  estado text not null default 'PENDIENTE' check (estado in ('PENDIENTE', 'ENVIADA', 'FALLIDA')),
  destinatarios text[] not null default '{}',
  intentos int not null default 0 check (intentos >= 0),
  siguiente_intento_en timestamptz,
  enviada_en timestamptz,
  proveedor_id text,
  codigo_error text,
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now()
);
create index if not exists notificaciones_pendientes on app.notificaciones (siguiente_intento_en)
  where estado = 'PENDIENTE';
create index if not exists notificaciones_cuenta on app.notificaciones (cuenta_id, creado_en desc);
create index if not exists notificaciones_acta on app.notificaciones (acta_id);
drop trigger if exists t_notificaciones_touch on app.notificaciones;
create trigger t_notificaciones_touch before update on app.notificaciones
  for each row execute function app.touch_actualizado_en();

-- (5) Acta congelada y transiciones de estado (D-11, D-12) --------------------
create or replace function app.acta_recepcion_congelada() returns trigger language plpgsql as $$
begin
  if new.contenido is distinct from old.contenido
     or new.huella is distinct from old.huella
     or new.numero is distinct from old.numero
     or new.tipo is distinct from old.tipo
     or new.relacion_id is distinct from old.relacion_id
     or new.cuenta_id is distinct from old.cuenta_id
     or new.cerrada_por is distinct from old.cerrada_por
     or new.cerrada_en is distinct from old.cerrada_en
     or new.creado_en is distinct from old.creado_en then
    raise exception 'app.actas_recepcion es inmutable: el acta emitida no se modifica' using errcode = 'P0001';
  end if;
  -- Columnas que se fijan una sola vez: de null a valor.
  if (old.vence_en is not null and new.vence_en is distinct from old.vence_en)
     or (old.pdf_ruta is not null and new.pdf_ruta is distinct from old.pdf_ruta)
     or (old.pdf_sha256 is not null and new.pdf_sha256 is distinct from old.pdf_sha256)
     or (old.cierre_eventos_en is not null and new.cierre_eventos_en is distinct from old.cierre_eventos_en) then
    raise exception 'app.actas_recepcion: valor ya fijado, no se cambia' using errcode = 'P0001';
  end if;
  if new.estado is distinct from old.estado and not (
       (old.estado = 'EMITIDA' and new.estado in ('ACEPTADA_TACITA', 'OBJETADA'))
    or (old.estado = 'ACEPTADA_TACITA' and new.estado = 'OBJETADA'
        and new.objecion_recibida_en is not null and new.vence_en is not null
        and new.objecion_recibida_en <= new.vence_en)
    or (old.estado = 'OBJETADA' and new.estado = 'RESUELTA')
  ) then
    raise exception 'transición de acta inválida' using errcode = 'P0001';
  end if;
  return new;
end $$;
drop trigger if exists t_actas_recepcion_congelada on app.actas_recepcion;
create trigger t_actas_recepcion_congelada before update on app.actas_recepcion
  for each row execute function app.acta_recepcion_congelada();

create or replace function app.acta_renglon_inmutable() returns trigger language plpgsql as $$
begin
  raise exception 'app.acta_renglones es inmutable: los renglones de un acta no cambian' using errcode = 'P0001';
end $$;
drop trigger if exists t_acta_renglones_inmutable on app.acta_renglones;
create trigger t_acta_renglones_inmutable before update or delete on app.acta_renglones
  for each row execute function app.acta_renglon_inmutable();

grant execute on function app.acta_recepcion_congelada(), app.acta_renglon_inmutable() to lucg_api;

-- (6) RLS ---------------------------------------------------------------------
alter table app.relaciones enable row level security;
alter table app.relacion_filas enable row level security;
alter table app.relacion_bultos enable row level security;
alter table app.recepcion_novedades enable row level security;
alter table app.notificaciones enable row level security;
alter table app.actas_recepcion enable row level security;
alter table app.acta_renglones enable row level security;

do $$
declare
  t text;
begin
  foreach t in array array['relaciones', 'relacion_filas', 'relacion_bultos', 'recepcion_novedades', 'notificaciones']
  loop
    execute format('drop policy if exists interno_todo on app.%I', t);
    execute format('drop policy if exists cuenta_lee on app.%I', t);
    execute format(
      'create policy interno_todo on app.%I for all using (app.es_interno()) with check (app.es_interno())', t);
    execute format('create policy cuenta_lee on app.%I for select using (cuenta_id = app.org_id())', t);
  end loop;
end $$;

-- Acta y renglones: patrón de 0009 (lectura e inserción; el acta además se actualiza bajo el trigger).
drop policy if exists interno_lee on app.actas_recepcion;
drop policy if exists interno_inserta on app.actas_recepcion;
drop policy if exists interno_actualiza on app.actas_recepcion;
drop policy if exists cuenta_lee on app.actas_recepcion;
create policy interno_lee on app.actas_recepcion for select using (app.es_interno());
create policy interno_inserta on app.actas_recepcion for insert with check (app.es_interno());
create policy interno_actualiza on app.actas_recepcion for update using (app.es_interno()) with check (app.es_interno());
create policy cuenta_lee on app.actas_recepcion for select using (cuenta_id = app.org_id());

drop policy if exists interno_lee on app.acta_renglones;
drop policy if exists interno_inserta on app.acta_renglones;
drop policy if exists cuenta_lee on app.acta_renglones;
create policy interno_lee on app.acta_renglones for select using (app.es_interno());
create policy interno_inserta on app.acta_renglones for insert with check (app.es_interno());
create policy cuenta_lee on app.acta_renglones for select using (cuenta_id = app.org_id());

-- Los default privileges de 0001 dan CRUD a lucg_api sobre tablas nuevas de app: ninguna fila de la fase se borra.
grant select, insert, update on app.relaciones, app.relacion_filas, app.relacion_bultos, app.recepcion_novedades,
  app.notificaciones, app.actas_recepcion to lucg_api;
grant select, insert on app.acta_renglones to lucg_api;
revoke delete on app.relaciones, app.relacion_filas, app.relacion_bultos, app.recepcion_novedades,
  app.notificaciones, app.actas_recepcion, app.acta_renglones from lucg_api;
revoke update on app.acta_renglones from lucg_api;

-- (7) Destinatarios del acta (D-13) -------------------------------------------
alter table app.cuentas add column if not exists correos_notificacion text[] not null default '{}'
  check (cardinality(correos_notificacion) <= 10);

-- Respaldo de destinatarios: correos de los administradores activos de la cuenta (lee auth.users).
create or replace function app.correos_administradores(p_cuenta uuid)
returns setof text
language sql stable security definer set search_path = ''
as $$
  select u.email::text
  from auth.users u
  join app.usuarios us on us.id = u.id
  where app.es_interno()
    and us.cuenta_id = p_cuenta
    and us.estado = 'ACTIVO'
    and 'administrador' = any (us.roles)
    and u.email is not null
  order by u.email
$$;
revoke execute on function app.correos_administradores(uuid) from public, anon, authenticated;
grant execute on function app.correos_administradores(uuid) to lucg_api;

-- (8) Storage privado (regla 6) -----------------------------------------------
-- Sin políticas en storage.objects: solo la API y el worker con la clave de servicio; URLs firmadas.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types) values
  ('evidencias', 'evidencias', false, 524288, array['image/jpeg']),
  ('actas', 'actas', false, 5242880, array['application/pdf'])
on conflict (id) do nothing;
update storage.buckets
   set allowed_mime_types = array['application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                                  'text/csv', 'application/vnd.ms-excel']
 where id = 'importaciones';
