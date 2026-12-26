-- 0031 · Fase 4.3 · ADR-037 · PQR: registro, plazo legal e historial inmutable (R51).
--
-- Orden de operaciones:
-- (1) app.pqr: la petición, queja, reclamo o solicitud de datos personales, con su plazo (D-01, D-02).
-- (2) app.pqr_movimientos (D-05, DP-06): historial de solo inserción.
-- (3) Índices, incluido el de fecha límite de todos los envíos.
-- (4) Parámetros de los plazos de datos personales.
-- (5) RLS solo interna, grants y revokes para lucg_api: una PQR no se borra (D-05).
-- No es un evento: app.eventos no cambia y sigue inmutable (regla 2).
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- (1) PQR ------------------------------------------------------------------------------------------
create table if not exists app.pqr (
  id uuid primary key default gen_random_uuid(),
  numero int generated always as identity unique,
  cuenta_id uuid references app.cuentas (id),
  envio_id uuid references app.envios (id),
  clase text not null check (clase in ('PETICION', 'QUEJA', 'RECLAMO', 'CONSULTA_DATOS', 'RECLAMO_DATOS')),
  motivo_reclamo text check (motivo_reclamo in ('PERDIDA', 'DANO', 'OTRO')),
  descripcion text not null check (char_length(descripcion) between 1 and 4000),
  valor_declarado numeric(14,2),
  nombre text not null check (char_length(nombre) between 1 and 160),
  relacion text not null check (relacion in ('DESTINATARIO', 'REMITENTE', 'CUENTA', 'OTRA')),
  telefono text check (char_length(telefono) between 1 and 40),
  correo text check (char_length(correo) between 1 and 254),
  canal text not null check (canal in ('TELEFONO', 'WHATSAPP', 'CORREO', 'PERSONA', 'CUENTA')),
  recibida_en date not null,
  inicio_plazo date not null,
  plazo_habiles int not null check (plazo_habiles > 0),
  vence_en date not null,
  responsable_id uuid references app.usuarios (id),
  registrado_por uuid not null references app.usuarios (id),
  estado text not null default 'ABIERTA' check (estado in ('ABIERTA', 'REABIERTA', 'CERRADA')),
  version int not null default 1,
  cerrada_en timestamptz,
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now(),
  constraint pqr_reclamo_con_envio check (clase <> 'RECLAMO' or envio_id is not null),
  constraint pqr_envio_con_cuenta check (envio_id is null or cuenta_id is not null),
  constraint pqr_motivo_solo_en_reclamo check ((clase = 'RECLAMO') = (motivo_reclamo is not null)),
  -- coalesce: sin motivo, `in` da null y el check pasaría.
  constraint pqr_valor_declarado check (
    valor_declarado is null
    or (valor_declarado >= 0 and coalesce(motivo_reclamo in ('PERDIDA', 'DANO'), false))
  ),
  constraint pqr_contacto check (num_nonnulls(telefono, correo) >= 1),
  constraint pqr_cerrada check ((estado = 'CERRADA') = (cerrada_en is not null))
);
comment on table app.pqr is
  'PQR y solicitudes de datos personales con su plazo (ADR-037). No se borra. Solo interna hasta 5.2.';
comment on column app.pqr.cuenta_id is
  'Nula solo sin envío: una solicitud puede venir de alguien sin cuenta. Excepción a la regla 1 (ADR-037); '
  'ninguna cuenta externa ve esas filas.';

drop trigger if exists t_pqr_touch on app.pqr;
create trigger t_pqr_touch before update on app.pqr for each row execute function app.touch_actualizado_en();

-- (2) Historial (D-05) -----------------------------------------------------------------------------
create table if not exists app.pqr_movimientos (
  id uuid primary key default gen_random_uuid(),
  pqr_id uuid not null references app.pqr (id),
  cuenta_id uuid references app.cuentas (id),   -- la de ese momento; nula si no había
  tipo text not null check (tipo in
    ('REGISTRO', 'NOTA', 'RESPONSABLE', 'CORRECCION', 'RESPUESTA', 'REAPERTURA', 'SINIESTRO')),
  texto text,
  motivo text,
  fecha date,
  canal text check (canal in ('TELEFONO', 'WHATSAPP', 'CORREO', 'PERSONA', 'CUENTA')),
  vence_en date,                                -- la que regía
  antes jsonb,
  despues jsonb,
  archivo_ruta text,                            -- Storage privado (regla 6)
  archivo_sha256 text check (archivo_sha256 ~ '^[0-9a-f]{64}$'),
  archivo_mime text check (archivo_mime in ('image/jpeg', 'application/pdf')),
  actor_id uuid not null references app.usuarios (id),
  registrado_en timestamptz not null default clock_timestamp(),
  constraint pqr_movimientos_archivo_completo check (
    num_nonnulls(archivo_ruta, archivo_sha256, archivo_mime) in (0, 3)
  ),
  constraint pqr_movimientos_archivo_de_respuesta check (archivo_ruta is null or tipo = 'RESPUESTA')
);
comment on table app.pqr_movimientos is
  'Historial de la PQR, de solo inserción (ADR-037, D-05). cuenta_id es la del momento del movimiento.';

create or replace function app.pqr_movimientos_inmutable() returns trigger language plpgsql
  set search_path = '' as $$
begin
  raise exception 'app.% es inmutable', tg_table_name using errcode = 'P0001';
end $$;
drop trigger if exists t_pqr_movimientos_inmutable on app.pqr_movimientos;
create trigger t_pqr_movimientos_inmutable before update or delete on app.pqr_movimientos
  for each row execute function app.pqr_movimientos_inmutable();

grant execute on function app.pqr_movimientos_inmutable() to lucg_api;

-- (3) Índices --------------------------------------------------------------------------------------
create index if not exists pqr_cuenta on app.pqr (cuenta_id);
create index if not exists pqr_envio on app.pqr (envio_id);
create index if not exists pqr_vence_abiertas on app.pqr (vence_en) where estado <> 'CERRADA';
create index if not exists pqr_movimientos_pqr on app.pqr_movimientos (pqr_id, registrado_en);
create index if not exists pqr_movimientos_cuenta on app.pqr_movimientos (cuenta_id);
-- El índice de 0001 es parcial (deja fuera los estados finales): los indicadores leen todos.
create index if not exists envios_fecha_limite_completo on app.envios (fecha_limite);

-- (4) Plazos de datos personales -------------------------------------------------------------------
insert into app.parametros (clave, valor, descripcion) values
  ('datos_consulta_plazo_habiles', '10', 'Días hábiles para responder una consulta de datos personales (ADR-037)'),
  ('datos_reclamo_plazo_habiles', '15', 'Días hábiles para responder un reclamo de datos personales (ADR-037)')
on conflict (clave) do nothing;

-- (5) RLS y privilegios ----------------------------------------------------------------------------
do $$
declare
  t text;
begin
  foreach t in array array['pqr', 'pqr_movimientos'] loop
    execute format('alter table app.%I enable row level security', t);
    execute format('drop policy if exists interno_lee on app.%I', t);
    execute format('drop policy if exists interno_inserta on app.%I', t);
    execute format('create policy interno_lee on app.%I for select using (app.es_interno())', t);
    execute format('create policy interno_inserta on app.%I for insert with check (app.es_interno())', t);
  end loop;
end $$;

drop policy if exists interno_actualiza on app.pqr;
create policy interno_actualiza on app.pqr for update
  using (app.es_interno()) with check (app.es_interno());

-- Los default privileges de 0001 dan CRUD a lucg_api sobre tablas nuevas de app.
revoke update, delete on app.pqr, app.pqr_movimientos from lucg_api;
grant select, insert on app.pqr, app.pqr_movimientos to lucg_api;
grant update (clase, motivo_reclamo, valor_declarado, cuenta_id, envio_id, recibida_en, inicio_plazo,
  plazo_habiles, vence_en, responsable_id, estado, version, cerrada_en) on app.pqr to lucg_api;
