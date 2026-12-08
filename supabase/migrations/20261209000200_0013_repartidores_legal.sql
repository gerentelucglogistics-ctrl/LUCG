-- 0013 · Fase 2.1 · Vinculación y documentos del repartidor, unicidad ficha-usuario y aceptaciones legales (D-17, D-21, ADR-022)
-- Corre también sobre dev y prod con datos reales: el bloque de normalización avisa solo con el conteo y no detiene la migración.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- 1. Vinculación del repartidor: catálogo (ADR-010, regla 8) ---------------------------------------------
create table if not exists app.vinculaciones (
  codigo text primary key,
  nombre text not null,
  activo boolean not null default true
);
insert into app.vinculaciones (codigo, nombre) values
  ('POR_ENTREGA', 'Por entrega'),
  ('NOMINA', 'Nómina'),
  ('MIXTO', 'Mixto')
on conflict (codigo) do nothing;
alter table app.vinculaciones enable row level security;
drop policy if exists lectura on app.vinculaciones;
drop policy if exists interno_todo on app.vinculaciones;
create policy lectura on app.vinculaciones for select using (app.org_tipo() in ('lucg', 'cuenta'));
create policy interno_todo on app.vinculaciones for all using (app.es_interno()) with check (app.es_interno());
grant select on app.vinculaciones to lucg_api;

-- Antes de la FK se normaliza lo existente (D-10, dev y prod): lo desconocido pasa al default de la columna.
-- normalizar:inicio
do $normalizar$
declare
  n_normalizadas int;
begin
  update app.repartidores
     set vinculacion = case when upper(trim(vinculacion)) in ('POR_ENTREGA', 'NOMINA', 'MIXTO')
                            then upper(trim(vinculacion)) else 'POR_ENTREGA' end
   where vinculacion is distinct from
         case when upper(trim(vinculacion)) in ('POR_ENTREGA', 'NOMINA', 'MIXTO')
              then upper(trim(vinculacion)) else 'POR_ENTREGA' end;
  get diagnostics n_normalizadas = row_count;
  raise warning '0013: % repartidores con vinculación normalizada', n_normalizadas;
end $normalizar$;
-- normalizar:fin
alter table app.repartidores
  add constraint repartidores_vinculacion_fk foreign key (vinculacion) references app.vinculaciones (codigo);

-- 2. Tipos de documento del repartidor (D-21) ----------------------------------------------------------------
create table if not exists app.tipos_documento_repartidor (
  codigo text primary key,
  nombre text not null,
  vence boolean not null,
  activo boolean not null default true
);
insert into app.tipos_documento_repartidor (codigo, nombre, vence) values
  ('LICENCIA', 'Licencia de conducción', true),
  ('CONTRATO', 'Contrato', false),
  ('PILA', 'Planilla PILA', true),
  ('ARL', 'Afiliación a ARL', true)
on conflict (codigo) do nothing;
alter table app.tipos_documento_repartidor enable row level security;
drop policy if exists lectura on app.tipos_documento_repartidor;
drop policy if exists interno_todo on app.tipos_documento_repartidor;
create policy lectura on app.tipos_documento_repartidor for select using (app.org_tipo() in ('lucg', 'cuenta'));
create policy interno_todo on app.tipos_documento_repartidor for all using (app.es_interno()) with check (app.es_interno());
grant select on app.tipos_documento_repartidor to lucg_api;

-- El contenido de `documentos` lo valida la API (plan 12); aquí solo que sea una lista.
alter table app.repartidores
  add constraint repartidores_documentos_lista check (jsonb_typeof(documentos) = 'array');

-- 3. Una ficha, un usuario (D-17) ----------------------------------------------------------------------------
create unique index repartidores_usuario_unico on app.repartidores (usuario_id) where usuario_id is not null;

-- 4. Parámetro de aviso de vencimiento (A4) ------------------------------------------------------------------
insert into app.parametros (clave, valor, descripcion) values
  ('documentos_aviso_dias', '30', 'Días antes del vencimiento en que un documento del repartidor se marca POR_VENCER (A4)')
on conflict (clave) do nothing;

-- 5. Textos legales publicados: vacío hasta que un abogado los publique (ADR-022) ------------------------------
create table if not exists app.textos_legales (
  codigo text not null,
  version text not null,
  hash_texto text not null check (hash_texto ~ '^[0-9a-f]{64}$'),
  publicado_en timestamptz not null default now(),
  primary key (codigo, version)
);
alter table app.textos_legales enable row level security;
drop policy if exists lectura on app.textos_legales;
drop policy if exists interno_todo on app.textos_legales;
create policy lectura on app.textos_legales for select using (app.org_tipo() in ('lucg', 'cuenta'));
create policy interno_todo on app.textos_legales for all using (app.es_interno()) with check (app.es_interno());
grant select on app.textos_legales to lucg_api;

-- 6. Aceptaciones legales: inmutables (ADR-022) -------------------------------------------------------------
-- cuenta_id es nulo solo para usuarios internos de LUCG: no existe una «cuenta LUCG» (excepción acotada a la regla 1).
create table app.aceptaciones_legales (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid references app.cuentas (id),
  usuario_id uuid not null references app.usuarios (id),
  texto_codigo text not null,
  version text not null,
  hash_texto text not null,
  aceptado_en timestamptz not null default now(),
  aceptado_en_dispositivo timestamptz,
  foreign key (texto_codigo, version) references app.textos_legales (codigo, version),
  constraint aceptaciones_legales_unica unique (usuario_id, texto_codigo, version)
);
create index on app.aceptaciones_legales (cuenta_id);

-- Coherencia: cuenta_id es el del usuario (nulo para internos) y el hash es el del catálogo. AFTER INSERT para que
-- la RLS (WITH CHECK) responda primero; si falla, la fila se revierte con la sentencia.
create or replace function app.aceptacion_coherente() returns trigger language plpgsql as $$
declare
  cuenta_usuario uuid;
  hash_catalogo text;
begin
  select u.cuenta_id into cuenta_usuario from app.usuarios u where u.id = new.usuario_id;
  if new.cuenta_id is distinct from cuenta_usuario then
    raise exception 'La aceptación debe llevar la cuenta del usuario (nula si es interno)' using errcode = 'P0001';
  end if;
  select t.hash_texto into hash_catalogo from app.textos_legales t
   where t.codigo = new.texto_codigo and t.version = new.version;
  if new.hash_texto is distinct from hash_catalogo then
    raise exception 'El hash de la aceptación debe ser el del texto publicado' using errcode = 'P0001';
  end if;
  return null;
end $$;
create trigger t_aceptacion_coherente after insert on app.aceptaciones_legales
  for each row execute function app.aceptacion_coherente();

alter table app.aceptaciones_legales enable row level security;
create policy interno_todo on app.aceptaciones_legales for all using (app.es_interno()) with check (app.es_interno());
create policy cuenta_lee on app.aceptaciones_legales for select using (cuenta_id = app.org_id());
create policy cuenta_registra on app.aceptaciones_legales for insert
  with check (cuenta_id = app.org_id() and usuario_id = app.usuario_id());
grant select, insert on app.aceptaciones_legales to lucg_api;
revoke update, delete on app.aceptaciones_legales from lucg_api;

-- 7. Funciones nuevas ------------------------------------------------------------------------------------------
grant execute on function app.aceptacion_coherente() to lucg_api;
