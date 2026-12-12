-- 0021 · Fase 3.1 · Hojas de ruta y vehículos (D-05, D-06, D-14..D-17, ADR-029).
--
-- Orden de operaciones:
-- (1) Catálogos globales de códigos estables (regla 8): app.tipos_vehiculo y app.categorias_licencia (con incluye).
-- (2) Vehículos (D-14): app.vehiculos, sin cuenta_id porque es de la operación de LUCG (ADR-029 §1).
-- (3) Conductores autorizados con a lo sumo un vehículo por defecto por repartidor (D-14).
-- (4) Hojas de ruta (D-05, D-06, D-17): una por repartidor y fecha de Bogotá; estado guardado.
-- (5) Transiciones de la hoja: ABIERTA → EN_CURSO (con salida) → CERRADA; identidad inmutable (ADR-029 §5).
-- (6) Hoja vigente del bulto en la proyección protegida (ADR-029 §2, regla 3): app.bultos.hoja_ruta_id.
-- (7) RLS solo interna, grants y revokes para lucg_api.
-- (8) Aviso informativo: bultos asignados o en poder del repartidor que quedan con hoja nula (A5).
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- (1) Catálogos (regla 8) -----------------------------------------------------
create table if not exists app.tipos_vehiculo (
  codigo text primary key,
  nombre text not null,
  activo boolean not null default true
);
insert into app.tipos_vehiculo (codigo, nombre) values
  ('MOTO', 'Motocicleta'),
  ('CARRO', 'Automóvil'),
  ('CAMIONETA', 'Camioneta'),
  ('FURGON', 'Furgón')
on conflict (codigo) do nothing;

-- incluye: categorías que habilita cada una, incluida ella misma; la regla la aplica la API (ADR-029 §4).
-- A2 ⊇ A1; B1 ⊂ B2 ⊂ B3; C1 ⊇ B1, C2 ⊇ B2, C3 ⊇ B3 (supuesto A1 de ADR-029: B y C por validar con abogado, PR-13).
create table if not exists app.categorias_licencia (
  codigo text primary key,
  nombre text not null,
  incluye text[] not null,
  activo boolean not null default true,
  constraint categorias_licencia_se_incluye check (codigo = any (incluye))
);
insert into app.categorias_licencia (codigo, nombre, incluye) values
  ('A1', 'Motocicletas hasta 125 c.c.', '{A1}'),
  ('A2', 'Motocicletas de más de 125 c.c.', '{A2,A1}'),
  ('B1', 'Automóviles y camionetas (particular)', '{B1}'),
  ('B2', 'Camiones rígidos y busetas (particular)', '{B2,B1}'),
  ('B3', 'Vehículos articulados (particular)', '{B3,B2,B1}'),
  ('C1', 'Automóviles y camionetas (servicio público)', '{C1,B1}'),
  ('C2', 'Camiones rígidos y busetas (servicio público)', '{C2,C1,B2,B1}'),
  ('C3', 'Vehículos articulados (servicio público)', '{C3,C2,C1,B3,B2,B1}')
on conflict (codigo) do nothing;

alter table app.tipos_vehiculo enable row level security;
alter table app.categorias_licencia enable row level security;
drop policy if exists lectura on app.tipos_vehiculo;
drop policy if exists interno_todo on app.tipos_vehiculo;
create policy lectura on app.tipos_vehiculo for select using (app.org_tipo() in ('lucg', 'cuenta'));
create policy interno_todo on app.tipos_vehiculo for all using (app.es_interno()) with check (app.es_interno());
drop policy if exists lectura on app.categorias_licencia;
drop policy if exists interno_todo on app.categorias_licencia;
create policy lectura on app.categorias_licencia for select using (app.org_tipo() in ('lucg', 'cuenta'));
create policy interno_todo on app.categorias_licencia for all
  using (app.es_interno()) with check (app.es_interno());
grant select on app.tipos_vehiculo, app.categorias_licencia to lucg_api;

-- (2) Vehículos (D-14) --------------------------------------------------------
create table if not exists app.vehiculos (
  id uuid primary key default gen_random_uuid(),
  placa text not null,                                     -- normalizada por la API: mayúsculas, sin espacios ni guiones
  tipo text not null references app.tipos_vehiculo (codigo),
  capacidad int not null check (capacidad > 0),            -- en bultos
  propietario_tipo text not null check (propietario_tipo in ('LUCG', 'REPARTIDOR', 'PROVEEDOR')),
  propietario_repartidor_id uuid references app.repartidores (id),
  propietario_nombre text,                                 -- proveedor
  categoria_licencia_requerida text not null references app.categorias_licencia (codigo),
  soat_vence date,                                         -- nula = «sin fecha»: bloquea la hoja (D-15)
  rtm_vence date,
  activo boolean not null default true,                    -- no se borran, se desactivan
  creado_por uuid,
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now(),
  constraint vehiculos_propietario check (
    (propietario_tipo = 'REPARTIDOR') = (propietario_repartidor_id is not null)
    and (propietario_tipo <> 'PROVEEDOR' or propietario_nombre is not null)
  )
);
comment on table app.vehiculos is
  'Vehículo de la operación de LUCG (ADR-029): sin cuenta_id porque una hoja cruza cuentas; solo interno. '
  'No se borra, se desactiva.';
create unique index if not exists vehiculos_placa on app.vehiculos (placa);

-- (3) Conductores autorizados (D-14) ------------------------------------------
create table if not exists app.vehiculo_conductores (
  vehiculo_id uuid not null references app.vehiculos (id),
  repartidor_id uuid not null references app.repartidores (id),
  por_defecto boolean not null default false,
  primary key (vehiculo_id, repartidor_id)
);
comment on table app.vehiculo_conductores is
  'Conductores autorizados de un vehículo (ADR-029): solo interno; las filas se reemplazan al editar el vehículo.';
-- Un solo vehículo por defecto por repartidor, y siempre entre sus autorizados (por construcción).
create unique index if not exists vehiculo_por_defecto on app.vehiculo_conductores (repartidor_id) where por_defecto;
create index if not exists vehiculo_conductores_repartidor on app.vehiculo_conductores (repartidor_id);

-- (4) Hojas de ruta (D-05, D-06, D-17) ----------------------------------------
create table if not exists app.hojas_ruta (
  id uuid primary key default gen_random_uuid(),
  numero int generated always as identity unique,          -- para la pantalla
  repartidor_id uuid not null references app.repartidores (id),
  fecha date not null,                                     -- fecha de Bogotá (D-05)
  vehiculo_id uuid not null references app.vehiculos (id),
  estado text not null default 'ABIERTA' check (estado in ('ABIERTA', 'EN_CURSO', 'CERRADA')),
  creada_por uuid not null,
  creado_en timestamptz not null default now(),
  salida_autorizada_por uuid,
  salida_en timestamptz,                                   -- servidor, UTC (regla 7)
  salida_hora_dispositivo timestamptz,
  salida_km int check (salida_km >= 0),
  constraint hojas_ruta_unica unique (repartidor_id, fecha),
  constraint hojas_ruta_salida check ((estado = 'ABIERTA') = (salida_en is null))
);
comment on table app.hojas_ruta is
  'Hoja de ruta de un repartidor en una fecha de Bogotá (ADR-029): sin cuenta_id porque lleva bultos de varias '
  'cuentas; solo interno. Transiciones protegidas por t_hojas_ruta_transiciones.';
create index if not exists hojas_ruta_fecha on app.hojas_ruta (fecha, estado);
create index if not exists hojas_ruta_vehiculo on app.hojas_ruta (vehiculo_id);

-- (5) Transiciones de la hoja (ADR-029 §5) ------------------------------------
create or replace function app.hoja_ruta_transiciones() returns trigger language plpgsql set search_path = '' as $$
begin
  -- Identidad de la hoja: nunca cambia (otra hoja se crea, ADR-029 P4).
  if new.id is distinct from old.id
     or new.numero is distinct from old.numero
     or new.repartidor_id is distinct from old.repartidor_id
     or new.fecha is distinct from old.fecha
     or new.creada_por is distinct from old.creada_por
     or new.creado_en is distinct from old.creado_en then
    raise exception 'app.hojas_ruta: la identidad de la hoja es inmutable' using errcode = 'P0001';
  end if;
  if new.estado is distinct from old.estado
     and not ((old.estado = 'ABIERTA' and new.estado = 'EN_CURSO')
              or (old.estado = 'EN_CURSO' and new.estado = 'CERRADA')) then
    raise exception 'transición de hoja de ruta inválida' using errcode = 'P0001';
  end if;
  if new.vehiculo_id is distinct from old.vehiculo_id and old.estado <> 'ABIERTA' then
    raise exception 'app.hojas_ruta: el vehículo solo cambia con la hoja abierta' using errcode = 'P0001';
  end if;
  -- Salida: cada dato pasa de null a valor una sola vez.
  if (old.salida_autorizada_por is not null and new.salida_autorizada_por is distinct from old.salida_autorizada_por)
     or (old.salida_en is not null and new.salida_en is distinct from old.salida_en)
     or (old.salida_hora_dispositivo is not null
         and new.salida_hora_dispositivo is distinct from old.salida_hora_dispositivo)
     or (old.salida_km is not null and new.salida_km is distinct from old.salida_km) then
    raise exception 'app.hojas_ruta: la salida ya registrada no se cambia' using errcode = 'P0001';
  end if;
  return new;
end $$;
drop trigger if exists t_hojas_ruta_transiciones on app.hojas_ruta;
create trigger t_hojas_ruta_transiciones before update on app.hojas_ruta
  for each row execute function app.hoja_ruta_transiciones();
grant execute on function app.hoja_ruta_transiciones() to lucg_api;

-- (6) Hoja vigente del bulto en la proyección protegida (ADR-029 §2) ---------
alter table app.bultos add column if not exists hoja_ruta_id uuid references app.hojas_ruta (id);
create index if not exists bultos_hoja on app.bultos (hoja_ruta_id) where hoja_ruta_id is not null;

create or replace function app.proteger_proyeccion_bulto() returns trigger language plpgsql as $$
begin
  if tg_op = 'INSERT' then
    if (new.estado, new.custodia_tipo, new.custodia_id, new.hoja_ruta_id)
       is distinct from ('GUIA_CREADA'::app.estado_operativo, 'REMITENTE'::app.tipo_custodia, null::uuid, null::uuid) then
      raise exception 'La proyección de un bulto nuevo solo la fija registrar_evento' using errcode = 'P0001';
    end if;
    return new;
  end if;
  if (new.estado, new.custodia_tipo, new.custodia_id, new.hoja_ruta_id)
     is distinct from (old.estado, old.custodia_tipo, old.custodia_id, old.hoja_ruta_id) then
    if not app.evento_en_curso_es_ultimo(new.envio_id) then
      raise exception 'La proyección del bulto % solo cambia con registrar_evento', new.id using errcode = 'P0001';
    end if;
  end if;
  return new;
end $$;
drop trigger if exists t_bultos_proyeccion on app.bultos;
create trigger t_bultos_proyeccion before insert or update of estado, custodia_tipo, custodia_id, hoja_ruta_id
  on app.bultos for each row execute function app.proteger_proyeccion_bulto();

-- (7) RLS: solo interna (ADR-029 §1) ------------------------------------------
alter table app.vehiculos enable row level security;
alter table app.vehiculo_conductores enable row level security;
alter table app.hojas_ruta enable row level security;

drop policy if exists interno_lee on app.vehiculos;
drop policy if exists interno_inserta on app.vehiculos;
drop policy if exists interno_actualiza on app.vehiculos;
create policy interno_lee on app.vehiculos for select using (app.es_interno());
create policy interno_inserta on app.vehiculos for insert with check (app.es_interno());
create policy interno_actualiza on app.vehiculos for update using (app.es_interno()) with check (app.es_interno());

drop policy if exists interno_lee on app.vehiculo_conductores;
drop policy if exists interno_inserta on app.vehiculo_conductores;
drop policy if exists interno_actualiza on app.vehiculo_conductores;
drop policy if exists interno_borra on app.vehiculo_conductores;
create policy interno_lee on app.vehiculo_conductores for select using (app.es_interno());
create policy interno_inserta on app.vehiculo_conductores for insert with check (app.es_interno());
create policy interno_actualiza on app.vehiculo_conductores for update
  using (app.es_interno()) with check (app.es_interno());
create policy interno_borra on app.vehiculo_conductores for delete using (app.es_interno());

drop policy if exists interno_lee on app.hojas_ruta;
drop policy if exists interno_inserta on app.hojas_ruta;
drop policy if exists interno_actualiza on app.hojas_ruta;
create policy interno_lee on app.hojas_ruta for select using (app.es_interno());
create policy interno_inserta on app.hojas_ruta for insert with check (app.es_interno());
create policy interno_actualiza on app.hojas_ruta for update using (app.es_interno()) with check (app.es_interno());

-- Los default privileges de 0001 dan CRUD a lucg_api sobre tablas nuevas de app: vehículos y hojas no se borran;
-- los conductores autorizados sí (se reemplazan al editar el vehículo, con app.auditoria).
grant select, insert, update on app.vehiculos, app.hojas_ruta to lucg_api;
revoke delete on app.vehiculos, app.hojas_ruta from lucg_api;
grant select, insert, update, delete on app.vehiculo_conductores to lucg_api;

-- (8) Aviso informativo (nunca falla por datos, A5) ---------------------------
do $$
declare
  v_sin_hoja bigint;
begin
  select count(*) into v_sin_hoja
    from app.bultos
   where estado in ('ASIGNADO', 'EN_PODER_REPARTIDOR') and hoja_ruta_id is null;
  raise notice '0021: bultos asignados o en poder del repartidor con hoja nula: %', v_sin_hoja;
end $$;
