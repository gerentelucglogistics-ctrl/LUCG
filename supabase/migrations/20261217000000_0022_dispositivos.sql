-- 0022 · Fase 3.2 · Teléfonos del repartidor (D-01, D-02, ADR-030).
--
-- Orden de operaciones:
-- (1) Tabla app.dispositivos_repartidor: un teléfono por (usuario, sesión de Auth), sin cuenta_id (ADR-012, ADR-030).
-- (2) Unicidades: a lo sumo un teléfono ACTIVO por usuario; una sesión en una sola fila.
-- (3) Transiciones: solo ACTIVO → REVOCADO; identidad inmutable; la revocación se fija una vez (D-02).
-- (4) RLS solo interna, grants y revokes para lucg_api (la historia de teléfonos no se borra).
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- (1) Teléfonos del repartidor (D-01) ----------------------------------------
create table if not exists app.dispositivos_repartidor (
  id uuid primary key default gen_random_uuid(),
  usuario_id uuid not null references app.usuarios (id),
  dispositivo_id text not null check (char_length(dispositivo_id) between 1 and 100),  -- lo genera el teléfono
  sesion_id uuid not null,                                 -- claim session_id del JWT (ADR-030 §1)
  estado text not null default 'ACTIVO' check (estado in ('ACTIVO', 'REVOCADO')),
  motivo_revocacion text check (motivo_revocacion in ('REEMPLAZADO', 'COORDINADOR')),
  revocado_en timestamptz,                                 -- servidor, UTC (regla 7)
  revocado_por uuid references app.usuarios (id),
  registrado_en timestamptz not null default now(),
  ultima_sincronizacion_en timestamptz,                    -- la escribe /sync/eventos (para la consola)
  modelo text check (char_length(modelo) <= 80),           -- sin IMEI ni datos personales
  sistema text check (char_length(sistema) <= 80),
  navegador text check (char_length(navegador) <= 80),
  instalada boolean not null default false,
  almacenamiento_persistente boolean,
  constraint dispositivos_revocacion check ((estado = 'ACTIVO') = (revocado_en is null))
);
comment on table app.dispositivos_repartidor is 'Teléfonos del personal de LUCG (ADR-030): sin cuenta_id porque '
  'el repartidor no pertenece a una cuenta (ADR-012); solo interno. Transiciones protegidas por '
  't_dispositivos_transiciones.';

-- (2) Unicidades (D-01) ---------------------------------------------------------
create unique index if not exists dispositivos_un_activo on app.dispositivos_repartidor (usuario_id)
  where estado = 'ACTIVO';
create unique index if not exists dispositivos_sesion on app.dispositivos_repartidor (sesion_id);

-- (3) Transiciones (D-02, ADR-030 §1) --------------------------------------------
create or replace function app.dispositivo_transiciones() returns trigger language plpgsql set search_path = '' as $$
begin
  -- Identidad del teléfono: nunca cambia (otro registro es otra fila).
  if new.id is distinct from old.id
     or new.usuario_id is distinct from old.usuario_id
     or new.dispositivo_id is distinct from old.dispositivo_id
     or new.sesion_id is distinct from old.sesion_id
     or new.registrado_en is distinct from old.registrado_en then
    raise exception 'app.dispositivos_repartidor: la identidad del teléfono es inmutable' using errcode = 'P0001';
  end if;
  if new.estado is distinct from old.estado
     and not (old.estado = 'ACTIVO' and new.estado = 'REVOCADO') then
    raise exception 'transición de teléfono inválida' using errcode = 'P0001';
  end if;
  -- Revocación: cada dato pasa de null a valor una sola vez.
  if (old.revocado_en is not null and new.revocado_en is distinct from old.revocado_en)
     or (old.revocado_por is not null and new.revocado_por is distinct from old.revocado_por)
     or (old.motivo_revocacion is not null and new.motivo_revocacion is distinct from old.motivo_revocacion) then
    raise exception 'app.dispositivos_repartidor: la revocación ya registrada no se cambia' using errcode = 'P0001';
  end if;
  return new;
end $$;
drop trigger if exists t_dispositivos_transiciones on app.dispositivos_repartidor;
create trigger t_dispositivos_transiciones before update on app.dispositivos_repartidor
  for each row execute function app.dispositivo_transiciones();
grant execute on function app.dispositivo_transiciones() to lucg_api;

-- (4) RLS: solo interna (ADR-030 §1) ---------------------------------------------
alter table app.dispositivos_repartidor enable row level security;

drop policy if exists interno_lee on app.dispositivos_repartidor;
drop policy if exists interno_inserta on app.dispositivos_repartidor;
drop policy if exists interno_actualiza on app.dispositivos_repartidor;
create policy interno_lee on app.dispositivos_repartidor for select using (app.es_interno());
create policy interno_inserta on app.dispositivos_repartidor for insert with check (app.es_interno());
create policy interno_actualiza on app.dispositivos_repartidor for update
  using (app.es_interno()) with check (app.es_interno());

-- Los default privileges de 0001 dan CRUD a lucg_api sobre tablas nuevas de app: la historia no se borra.
grant select, insert, update on app.dispositivos_repartidor to lucg_api;
revoke delete on app.dispositivos_repartidor from lucg_api;
