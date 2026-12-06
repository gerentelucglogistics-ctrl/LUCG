-- 0008_liquidacion: cargos inmutables y periodos de liquidación (fase 1.4, D-01, D-02, D-05, D-16, D-17),
-- equivalencias confirmables (D-09, D-13, D-14), repartidores con documento (D-11) y tarifas sin solape (D-04).
-- app.cargos se escribe solo junto a su evento de app.eventos (regla 3, ADR-016).

create extension if not exists btree_gist with schema extensions;

-- Repartidores (tabla interna, sin cuenta_id desde 0001) -----------------------------------------
alter table app.repartidores
  add column tipo_documento text check (tipo_documento in ('CC', 'CE', 'PPT', 'PEP', 'PA', 'NIT')),
  add column nombre_normalizado text;  -- lo escribe el servicio con normalizar_texto
create unique index repartidores_documento_unico on app.repartidores (tipo_documento, documento)
  where documento is not null;
create index on app.repartidores (nombre_normalizado);
-- tarifa_por_entrega ya cumplió el ciclo «agregar antes de quitar» (0004 está en prod) y ningún código la lee:
-- se retira para que no exista una segunda fuente de tarifa (la fuente es app.tarifas_repartidor).
alter table app.repartidores drop column tarifa_por_entrega;
create trigger t_repartidores_touch before update on app.repartidores
  for each row execute function app.touch_actualizado_en();

-- Equivalencias: sugerencia, motivo y quién confirmó (D-09, D-13, D-14) --------------------------
alter table app.equivalencias_repartidor
  add column sugerido_repartidor_id uuid references app.repartidores(id),
  add column distancia int check (distancia >= 0),
  add column motivo text,
  add column confirmado_por uuid,
  add column confirmado_en timestamptz,
  add column actualizado_en timestamptz not null default now(),
  add constraint equivalencia_pendiente_sin_repartidor check (confirmado or repartidor_id is null),
  add constraint equivalencia_no_liquidable_con_motivo
    check (not confirmado or repartidor_id is not null or nullif(btrim(motivo), '') is not null);
create trigger t_equivalencias_touch before update on app.equivalencias_repartidor
  for each row execute function app.touch_actualizado_en();

-- Periodos de liquidación de repartidores (interno, sin cuenta_id: ADR-016) ----------------------
create table app.periodos_liquidacion (
  periodo text primary key check (periodo ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
  estado text not null default 'ABIERTO' check (estado in ('ABIERTO', 'CERRADO')),
  cerrado_por uuid,
  cerrado_en timestamptz,
  totales jsonb,
  huella text,
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now(),
  check ((estado = 'CERRADO') = (cerrado_en is not null and huella is not null and totales is not null))
);
-- Un periodo cerrado no cambia, no se reabre ni se borra.
create function app.periodo_cerrado_inmutable() returns trigger language plpgsql as $$
begin
  if old.estado = 'CERRADO' then
    raise exception 'El periodo % está cerrado', old.periodo using errcode = 'P0001';
  end if;
  if tg_op = 'DELETE' then return old; end if;
  return new;
end $$;
create trigger t_periodos_cerrado before update or delete on app.periodos_liquidacion
  for each row execute function app.periodo_cerrado_inmutable();
create trigger t_periodos_touch before update on app.periodos_liquidacion
  for each row execute function app.touch_actualizado_en();

-- Cargos: una fila por CARGO_GENERADO o por su reverso (CORRECCION); el id ES el del evento (D-01, D-02) ----
create table app.cargos (
  id uuid primary key references app.eventos(id),
  cuenta_id uuid not null references app.cuentas(id),
  envio_id uuid not null references app.envios(id),
  evento_entrega_id uuid not null references app.eventos(id),
  concepto text not null references app.conceptos_cargo(codigo),
  repartidor_id uuid references app.repartidores(id),  -- null en cargos futuros a la cuenta (4.x/6.x)
  tarifa_id uuid references app.tarifas_repartidor(id),
  cantidad int not null check (cantidad in (1, -1)),
  valor_unitario numeric(12,2) not null check (valor_unitario >= 0),
  valor numeric(12,2) not null,
  hora_entrega timestamptz not null,  -- UTC (regla 7)
  fecha_entrega date not null,  -- fecha de Bogotá
  semana_iso text not null check (semana_iso ~ '^[0-9]{4}-W(0[1-9]|[1-4][0-9]|5[0-3])$'),
  municipio_codigo text references app.municipios(codigo),
  periodo_entrega text not null,  -- AAAA-MM de fecha_entrega
  periodo text not null references app.periodos_liquidacion(periodo),  -- periodo de liquidación (D-17)
  version int not null check (version >= 1),
  revierte_cargo_id uuid unique references app.cargos(id),
  motivo text,
  creado_en timestamptz not null default now(),
  check (valor = cantidad * valor_unitario),
  check ((cantidad = -1) = (revierte_cargo_id is not null)),
  check (periodo >= periodo_entrega)
);
create unique index cargos_version_unica on app.cargos (evento_entrega_id, concepto, version) where cantidad = 1;
create index on app.cargos (periodo, repartidor_id);
create index on app.cargos (cuenta_id, periodo);
create index on app.cargos (evento_entrega_id);

alter table app.periodos_liquidacion enable row level security;
alter table app.cargos enable row level security;
create policy interno_todo on app.periodos_liquidacion for all using (app.es_interno()) with check (app.es_interno());
create policy interno_todo on app.cargos for all using (app.es_interno()) with check (app.es_interno());
revoke update, delete on app.cargos from lucg_api;

create function app.cargos_inmutables() returns trigger language plpgsql as $$
begin
  raise exception 'app.cargos es inmutable: una corrección es un cargo de reverso' using errcode = 'P0001';
end $$;
create trigger t_cargos_inmutables before update or delete on app.cargos
  for each row execute function app.cargos_inmutables();

create function app.cargo_en_periodo_abierto() returns trigger language plpgsql as $$
begin
  if exists (select 1 from app.periodos_liquidacion where periodo = new.periodo and estado = 'CERRADO') then
    raise exception 'El periodo % está cerrado', new.periodo using errcode = 'P0001';
  end if;
  return new;
end $$;
create trigger t_cargos_periodo before insert on app.cargos
  for each row execute function app.cargo_en_periodo_abierto();

grant execute on function app.periodo_cerrado_inmutable(), app.cargos_inmutables(), app.cargo_en_periodo_abierto()
  to lucg_api;

-- Tarifas sin solape por repartidor y municipio (D-04) ---------------------------------------------
alter table app.tarifas_repartidor add constraint tarifas_sin_solape exclude using gist (
  repartidor_id with =,
  (coalesce(municipio_codigo, '*')) with =,
  daterange(vigente_desde, vigente_hasta, '[]') with &&
);
