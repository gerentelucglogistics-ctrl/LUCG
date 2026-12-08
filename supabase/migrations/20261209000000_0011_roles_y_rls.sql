-- 0011 · Fase 2.1 · Roles desde app.usuarios, contexto con usuario_id y RLS completa (D-01, D-02, D-06, D-16, D-18, D-19, ADR-020)
--
-- - app.roles: catálogo de roles con ámbito (regla 8, ADR-010); trigger que valida los roles de app.usuarios.
-- - app.usuario_sesion(uuid): lectura de la fila de sesión para la API (security definer, solo lucg_api).
-- - app.set_contexto con p_usuario_id; app.usuario_id().
-- - RLS en los 5 catálogos de 0001; cuenta_id en idempotencia y auditoria; políticas del administrador de cuenta.
-- - t_sincronizar_usuario solo crea filas que faltan: nunca pisa roles ni estado (ADR-020).
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- (1) Catálogo de roles ------------------------------------------------------
create table if not exists app.roles (
  codigo text primary key,
  nombre text not null,
  ambito text not null check (ambito in ('lucg', 'cuenta')),
  activo boolean not null default true
);
-- Catálogo por migración (ADR-010): no se edita aquí; los cambios van en una migración nueva.
insert into app.roles (codigo, nombre, ambito) values
  ('superadministrador', 'Superadministrador', 'lucg'),
  ('coordinador', 'Coordinador', 'lucg'),
  ('bodega', 'Bodega', 'lucg'),
  ('repartidor', 'Repartidor', 'lucg'),
  ('administrador', 'Administrador de cuenta', 'cuenta'),
  ('operador', 'Operador', 'cuenta'),
  ('consulta', 'Consulta', 'cuenta')
on conflict (codigo) do nothing;
alter table app.roles enable row level security;
drop policy if exists lectura on app.roles;
drop policy if exists interno_todo on app.roles;
create policy lectura on app.roles for select using (app.org_tipo() in ('lucg', 'cuenta'));
create policy interno_todo on app.roles for all using (app.es_interno()) with check (app.es_interno());
grant select, insert, update, delete on app.roles to lucg_api;

-- (2) Contexto con usuario_id -------------------------------------------------
drop function app.set_contexto(text, uuid, text[]);
create function app.set_contexto(p_org_tipo text, p_org_id uuid, p_roles text[], p_usuario_id uuid default null)
returns void language sql as $$
  select set_config('app.org_tipo', p_org_tipo, true),
         set_config('app.org_id', coalesce(p_org_id::text, ''), true),
         set_config('app.roles', array_to_string(p_roles, ','), true),
         set_config('app.usuario_id', coalesce(p_usuario_id::text, ''), true);
$$;
create or replace function app.usuario_id() returns uuid language sql stable as $$
  select nullif(current_setting('app.usuario_id', true), '')::uuid
$$;
grant execute on function app.set_contexto(text, uuid, text[], uuid) to lucg_api;
grant execute on function app.usuario_id() to lucg_api;

-- (3) Fila de sesión para la API (D-01) ---------------------------------------
create or replace function app.usuario_sesion(p_id uuid)
returns table (org_tipo text, cuenta_id uuid, roles text[], estado text, estado_cuenta text)
language sql stable security definer set search_path = ''
as $$
  select u.org_tipo, u.cuenta_id, u.roles, u.estado, c.estado
  from app.usuarios u
  left join app.cuentas c on c.id = u.cuenta_id
  where u.id = p_id
$$;
revoke execute on function app.usuario_sesion(uuid) from public, anon, authenticated;
grant execute on function app.usuario_sesion(uuid) to lucg_api;

-- (4) Búsqueda del usuario de Auth por correo (solo interno o administrador de cuenta) ------
create or replace function app.id_auth_por_correo(p_correo text)
returns uuid
language sql stable security definer set search_path = ''
as $$
  select u.id
  from auth.users u
  where (app.es_interno() or app.tiene_rol('administrador'))
    and pg_catalog.lower(u.email) = pg_catalog.lower(p_correo)
  limit 1
$$;
revoke execute on function app.id_auth_por_correo(text) from public, anon, authenticated;
grant execute on function app.id_auth_por_correo(text) to lucg_api;

-- (5) Estado válido y roles por ámbito ----------------------------------------
-- [normalizar-estado:inicio]
do $$
declare
  v_n integer;
begin
  update app.usuarios
     set estado = case when upper(btrim(estado)) in ('ACTIVO', 'INACTIVO') then upper(btrim(estado)) else 'ACTIVO' end
   where estado is distinct from
         case when upper(btrim(estado)) in ('ACTIVO', 'INACTIVO') then upper(btrim(estado)) else 'ACTIVO' end;
  get diagnostics v_n = row_count;
  if v_n > 0 then
    raise warning '0011: % usuarios con estado normalizado', v_n;
  end if;
end $$;
alter table app.usuarios add constraint usuarios_estado_check check (estado in ('ACTIVO', 'INACTIVO'));
-- [normalizar-estado:fin]

-- Aviso (no falla, D-10): filas existentes con roles fuera de catálogo o de otro ámbito.
do $$
declare
  v_n integer;
begin
  select count(*) into v_n
  from app.usuarios u
  where exists (
    select 1 from unnest(u.roles) r
    where not exists (
      select 1 from app.roles ro where ro.codigo = r and ro.activo and ro.ambito = u.org_tipo
    )
  );
  if v_n > 0 then
    raise warning '0011: % usuarios con roles fuera de catálogo', v_n;
  end if;
end $$;

create or replace function app.validar_roles_usuario()
returns trigger
language plpgsql
as $$
begin
  if exists (
    select 1 from unnest(new.roles) r
    where not exists (
      select 1 from app.roles ro where ro.codigo = r and ro.activo and ro.ambito = new.org_tipo
    )
  ) then
    raise exception 'Rol no válido para el ámbito del usuario' using errcode = 'P0001';
  end if;
  return new;
end;
$$;
drop trigger if exists t_roles_por_ambito on app.usuarios;
create trigger t_roles_por_ambito
  before insert or update of roles, org_tipo on app.usuarios
  for each row execute function app.validar_roles_usuario();

-- (6) Nunca quedarse sin superadministrador activo (D-16) ---------------------
create or replace function app.validar_ultimo_superadministrador()
returns trigger
language plpgsql
as $$
begin
  if old.org_tipo = 'lucg' and old.estado = 'ACTIVO' and 'superadministrador' = any(old.roles)
     and not (new.org_tipo = 'lucg' and new.estado = 'ACTIVO' and 'superadministrador' = any(new.roles)) then
    if not exists (
      select 1 from app.usuarios
      where org_tipo = 'lucg' and estado = 'ACTIVO' and 'superadministrador' = any(roles)
    ) then
      raise exception 'Debe quedar al menos un superadministrador activo' using errcode = 'P0001';
    end if;
  end if;
  return null;
end;
$$;
drop trigger if exists t_ultimo_superadministrador on app.usuarios;
create trigger t_ultimo_superadministrador
  after update on app.usuarios
  for each row execute function app.validar_ultimo_superadministrador();

-- (7) RLS de los catálogos de 0001 (D-19) -------------------------------------
do $$
declare
  t text;
begin
  foreach t in array array['municipios', 'zonas', 'causas_novedad', 'tipos_receptor', 'conceptos_cargo'] loop
    execute format('alter table app.%I enable row level security', t);
    execute format('drop policy if exists lectura on app.%I', t);
    execute format('drop policy if exists interno_todo on app.%I', t);
    execute format('create policy lectura on app.%I for select using (app.org_tipo() in (''lucg'', ''cuenta''))', t);
    execute format('create policy interno_todo on app.%I for all using (app.es_interno()) with check (app.es_interno())', t);
  end loop;
end $$;

-- (8) idempotencia y auditoria por cuenta -------------------------------------
alter table app.idempotencia add column if not exists cuenta_id uuid references app.cuentas(id) default app.org_id();
alter table app.auditoria add column if not exists cuenta_id uuid references app.cuentas(id) default app.org_id();
drop policy if exists cuenta_propia on app.idempotencia;
create policy cuenta_propia on app.idempotencia for all
  using (cuenta_id = app.org_id()) with check (cuenta_id = app.org_id());
-- Auditoría de solo escritura para cuentas: el registro lo consulta LUCG (ADR-020).
drop policy if exists cuenta_inserta on app.auditoria;
create policy cuenta_inserta on app.auditoria for insert
  with check (cuenta_id = app.org_id() and app.tiene_rol('administrador'));

-- (9) Usuarios: el administrador de cuenta gestiona operador y consulta -------
drop policy if exists usuario_propio on app.usuarios;
drop policy if exists cuenta_lee on app.usuarios;
drop policy if exists cuenta_admin_inserta on app.usuarios;
drop policy if exists cuenta_admin_actualiza on app.usuarios;
create policy cuenta_lee on app.usuarios for select
  using (cuenta_id = app.org_id() and (app.tiene_rol('administrador') or id = app.usuario_id()));
create policy cuenta_admin_inserta on app.usuarios for insert
  with check (org_tipo = 'cuenta' and cuenta_id = app.org_id() and app.tiene_rol('administrador')
              and roles <@ array['operador', 'consulta']::text[] and cardinality(roles) > 0);
create policy cuenta_admin_actualiza on app.usuarios for update
  using (cuenta_id = app.org_id() and app.tiene_rol('administrador') and roles <@ array['operador', 'consulta']::text[])
  with check (org_tipo = 'cuenta' and cuenta_id = app.org_id() and roles <@ array['operador', 'consulta']::text[]);

-- (10) Trigger de auth.users: solo crea la fila si falta (D-18, ADR-020) -------
create or replace function app.sincronizar_usuario()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_org_tipo text := coalesce(new.raw_app_meta_data ->> 'org_tipo', '');
  v_roles text[];
  v_cuenta uuid;
begin
  begin
    if v_org_tipo in ('lucg', 'cuenta') then
      v_roles := case
        when pg_catalog.jsonb_typeof(new.raw_app_meta_data -> 'roles') = 'array'
          then coalesce(
            array(select pg_catalog.jsonb_array_elements_text(new.raw_app_meta_data -> 'roles')),
            '{}'::text[])
        else '{}'::text[]
      end;
      if v_org_tipo = 'cuenta' then
        -- Solo para el arranque e2e: la cuenta debe existir y debe haber al menos un rol (el trigger de ámbito lo valida).
        select c.id into v_cuenta from app.cuentas c where c.id::text = new.raw_app_meta_data ->> 'org_id';
        if v_cuenta is null or pg_catalog.cardinality(v_roles) = 0 then
          return new;
        end if;
      end if;
      insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles, estado)
      values (
        new.id,
        v_org_tipo,
        v_cuenta,
        coalesce(
          nullif(pg_catalog.btrim(new.raw_user_meta_data ->> 'nombre'), ''),
          nullif(pg_catalog.split_part(new.email, '@', 1), ''),
          'usuario'),
        v_roles,
        'ACTIVO')
      on conflict (id) do nothing;
    end if;
  exception when others then
    raise warning 'sincronizar_usuario: %', sqlstate;
  end;
  return new;
end;
$$;
revoke execute on function app.sincronizar_usuario() from public, anon, authenticated;

drop trigger if exists t_sincronizar_usuario on auth.users;
create trigger t_sincronizar_usuario
  after insert or update of raw_app_meta_data on auth.users
  for each row execute function app.sincronizar_usuario();

-- (11) Relleno idempotente: usuarios lucg sin fila ------------------------------
insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles, estado)
select
  u.id,
  'lucg',
  null,
  coalesce(nullif(btrim(u.raw_user_meta_data ->> 'nombre'), ''), nullif(split_part(u.email, '@', 1), ''), 'usuario'),
  case
    when jsonb_typeof(u.raw_app_meta_data -> 'roles') = 'array'
      then coalesce(
        array(
          select r from jsonb_array_elements_text(u.raw_app_meta_data -> 'roles') r
          where r in (select codigo from app.roles where ambito = 'lucg' and activo)),
        '{}'::text[])
    else '{}'::text[]
  end,
  'ACTIVO'
from auth.users u
where u.raw_app_meta_data ->> 'org_tipo' = 'lucg'
on conflict (id) do nothing;
