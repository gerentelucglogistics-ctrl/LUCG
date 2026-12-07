-- 0010 · Fase 1.5 (consola) · Usuarios internos sincronizados con app.usuarios (D-15, D-18, ADR-019).
--
-- Un trigger sobre auth.users crea o actualiza la fila de app.usuarios de cada usuario interno (app_metadata.org_tipo =
-- 'lucg'). Es el servicio único de dev y prod: lo usan scripts/provisionar-usuario.sh y scripts/sembrar-usuario-e2e.sh.
-- - Al crear: roles desde app_metadata.roles (solo si es un arreglo), nombre desde user_metadata.nombre o la parte local
--   del correo, estado ACTIVO, cuenta_id nulo.
-- - En conflicto cambia roles; nombre y estado (por ejemplo INACTIVO) se conservan para 2.1, salvo que se queden
--   sin roles: entonces pasa a INACTIVO.
-- - Si un usuario interno deja de tener org_tipo 'lucg', su fila pasa a roles '{}' e INACTIVO.
-- - Ignora org_tipo 'cuenta' al crear (2.1).
-- - Nunca bloquea un alta, una invitación ni un inicio de sesión: cualquier error se vuelve un warning (P-01.5-13).
-- Solo los usuarios con la clave de servicio escriben app_metadata; los usuarios finales no pueden darse roles.

create or replace function app.sincronizar_usuario()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_roles text[];
begin
  begin
    if coalesce(new.raw_app_meta_data ->> 'org_tipo', '') = 'lucg' then
      v_roles := case
        when pg_catalog.jsonb_typeof(new.raw_app_meta_data -> 'roles') = 'array'
          then coalesce(
            array(select pg_catalog.jsonb_array_elements_text(new.raw_app_meta_data -> 'roles')),
            '{}'::text[])
        else '{}'::text[]
      end;
      insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles, estado)
      values (
        new.id,
        'lucg',
        null,
        coalesce(
          nullif(pg_catalog.btrim(new.raw_user_meta_data ->> 'nombre'), ''),
          nullif(pg_catalog.split_part(new.email, '@', 1), ''),
          'usuario'),
        v_roles,
        'ACTIVO')
      on conflict (id) do update set
        roles = excluded.roles,
        -- Sin roles queda INACTIVO; devolverle roles no lo reactiva solo (lo decide una persona, 2.1).
        estado = case when pg_catalog.cardinality(excluded.roles) = 0 then 'INACTIVO' else app.usuarios.estado end,
        actualizado_en = pg_catalog.now();
    elsif tg_op = 'UPDATE' then
      -- Dejó de ser interno: su fila interna pierde roles y queda INACTIVO (actor_interno ya no lo acepta).
      update app.usuarios set roles = '{}'::text[], estado = 'INACTIVO', actualizado_en = pg_catalog.now()
      where id = new.id and org_tipo = 'lucg';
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

-- Relleno: los usuarios internos que ya existen (e2e de dev) quedan con fila; la fila manual de 1.4 se conserva.
insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles, estado)
select
  u.id,
  'lucg',
  null,
  coalesce(nullif(btrim(u.raw_user_meta_data ->> 'nombre'), ''), nullif(split_part(u.email, '@', 1), ''), 'usuario'),
  case
    when jsonb_typeof(u.raw_app_meta_data -> 'roles') = 'array'
      then coalesce(array(select jsonb_array_elements_text(u.raw_app_meta_data -> 'roles')), '{}'::text[])
    else '{}'::text[]
  end,
  'ACTIVO'
from auth.users u
where u.raw_app_meta_data ->> 'org_tipo' = 'lucg'
on conflict (id) do nothing;
