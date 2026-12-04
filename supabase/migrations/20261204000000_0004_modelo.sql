-- 0004_modelo: esquema de la fase 1.1 (especificacion-migracion-1.1.md §1-4c), proyección protegida (D-02), eventos inmutables e índice del resolvedor.
-- Sin enums nuevos (§6). Los valores de los catálogos van en 0005.

-- §1 paso 1 de 3: categoría de pantalla de las causas. Nullable aquí; 0005 la rellena y la vuelve not null (Pitfall 9).
alter table app.causas_novedad add column categoria text;

-- §2: alias de catálogos (mismo patrón que municipios.alias) ----------------
alter table app.causas_novedad add column alias text[] not null default '{}';
alter table app.tipos_receptor add column alias text[] not null default '{}';

-- §3: tarifas por repartidor con vigencia (D-20) -----------------------------
-- Sin cuenta_id: la misma tarifa para todas las cuentas (L-03). Tabla interna: solo personal de LUCG.
create table app.tarifas_repartidor (
  id uuid primary key default gen_random_uuid(),
  repartidor_id uuid not null references app.repartidores(id),
  municipio_codigo text references app.municipios(codigo),  -- nulo = todos los municipios
  valor numeric(12,2) not null check (valor >= 0),
  vigente_desde date not null, vigente_hasta date,
  creado_en timestamptz not null default now(), actualizado_en timestamptz not null default now(),
  check (vigente_hasta is null or vigente_hasta >= vigente_desde)
);
create index on app.tarifas_repartidor (repartidor_id, vigente_desde desc);
create trigger t_tarifas_repartidor_touch before update on app.tarifas_repartidor for each row execute function app.touch_actualizado_en();
alter table app.tarifas_repartidor enable row level security;
create policy interno_todo on app.tarifas_repartidor for all using (app.es_interno()) with check (app.es_interno());
-- repartidores.tarifa_por_entrega se conserva un ciclo de migraciones (agregar antes de quitar).
insert into app.tarifas_repartidor (repartidor_id, valor, vigente_desde)
-- Vigente desde el alta del repartidor: las entregas anteriores a esta migración también encuentran tarifa.
select id, tarifa_por_entrega, creado_en::date from app.repartidores where tarifa_por_entrega is not null;

-- §4 y §4c: default nuevo de contratos.reglas ------------------------------
-- El JSON se declara una vez: el default y el relleno de contratos existentes salen del mismo valor.
-- Contratos existentes: se completan las claves que falten; lo existente gana (|| : la derecha pisa a la izquierda).
do $$
declare
  d jsonb := '{"intentos_max":3,"intentos_ventana_dias":3,"plazo_dias":3,"plazo_habiles":false,"plazo_corte":"fin_de_dia",
   "multa":{"tipo":null,"valor":null},"riesgo_perdido_dias":null,"semaforo_amarillo_horas":24,
   "pqr_plazo_habiles":15,"pqr_recurso_plazo_habiles":15,"evidencias_requeridas":["foto"],
   "receptores_permitidos":["DESTINATARIO"],"firma_delegada_permitida":false,"recaudo_permitido":false,
   "evento_facturable":"ENTREGADO"}'::jsonb;
begin
  execute format('alter table app.contratos alter column reglas set default %L::jsonb', d);
  update app.contratos set reglas = d || reglas;
end $$;

-- §4b: catálogo de motivos de bloqueo (B-04); valores en 0005 ---------------
create table app.motivos_bloqueo (codigo text primary key, nombre text not null, activo boolean not null default true);
alter table app.motivos_bloqueo enable row level security;
create policy interno_todo on app.motivos_bloqueo for all using (app.es_interno()) with check (app.es_interno());

-- §4c: obligaciones legales (fase 0.4) --------------------------------------
alter table app.contratos
  add column modalidad_legal text not null default 'SUBCONTRATISTA'
    check (modalidad_legal in ('SUBCONTRATISTA','SERVICIO_PROPIO')),
  -- Razón social y NIT del operador habilitado. Sin check cruzado con modalidad_legal: la regla la hace cumplir la API de 2.1 (Pitfall 10).
  add column operador_responsable jsonb;

create table app.parametros (
  clave text primary key, valor jsonb, descripcion text not null,
  actualizado_en timestamptz not null default now()
);
create trigger t_parametros_touch before update on app.parametros for each row execute function app.touch_actualizado_en();
alter table app.parametros enable row level security;
create policy interno_todo on app.parametros for all using (app.es_interno()) with check (app.es_interno());
insert into app.parametros (clave, valor, descripcion) values
 ('lucg_habilitacion_postal', null, 'Habilitación postal de LUCG; nulo = sin habilitación, la API rechaza SERVICIO_PROPIO (D-06 de 0.4)')
on conflict (clave) do nothing;

-- Índice del resolvedor (Pitfall 7): unique (cuenta_id, codigo) no sirve para buscar por código sin cuenta.
create index on app.bultos (codigo);
-- registrar_evento actualiza los bultos de un envío en cada evento (D-06): la FK no crea índice.
create index on app.bultos (envio_id);
-- La ficha del envío (GET /envios/{id}) lee sus referencias por envio_id; 0001 solo indexó (valor).
create index on app.referencias_externas (envio_id);

-- D-02: la proyección solo cambia con registrar_evento ---------------------
-- registrar_evento inserta el evento y anuncia su id en el GUC transaccional app.evento_en_curso antes de escribir la
-- proyección. El trigger exige que ese evento sea el MÁS RECIENTE del envío y de la transacción en curso
-- (hora_servidor >= now(), que es el inicio de la transacción). No se compara xmin con el xid actual porque los
-- SAVEPOINT insertan con un subxid distinto. `marcas` también se protege: es parte de la proyección (D-01).
-- Corre como invocador (sin security definer): sin contexto interno no ve el evento y falla cerrado (ADR-011).
-- Regla única de ADR-011 para envíos y bultos: el evento anunciado es el más reciente del envío y es de esta transacción.
create or replace function app.evento_en_curso_es_ultimo(p_envio uuid) returns boolean language plpgsql stable as $$
declare
  v_evento uuid := nullif(current_setting('app.evento_en_curso', true), '')::uuid;
  v_ultimo record;
begin
  if v_evento is null then
    return false;
  end if;
  select e.id, e.hora_servidor into v_ultimo from app.eventos e
   where e.envio_id = p_envio order by e.hora_servidor desc, e.id desc limit 1;
  return v_ultimo.id is not null and v_ultimo.id = v_evento and v_ultimo.hora_servidor >= now();
end $$;

create or replace function app.proteger_proyeccion_envio() returns trigger language plpgsql as $$
begin
  if tg_op = 'INSERT' then
    if (new.estado_operativo, new.custodia_tipo, new.custodia_id, new.estado_recaudo, new.estado_facturacion, new.marcas)
       is distinct from ('GUIA_CREADA'::app.estado_operativo, 'REMITENTE'::app.tipo_custodia, null::uuid,
                         case when coalesce(new.monto_recaudo, 0) <= 0 then 'NO_APLICA'::app.estado_recaudo
                              else 'PENDIENTE'::app.estado_recaudo end,
                         'NO_FACTURABLE'::app.estado_facturacion, '{}'::text[]) then
      raise exception 'La proyección de un envío nuevo solo la fija registrar_evento' using errcode = 'P0001';
    end if;
    return new;
  end if;
  if (new.estado_operativo, new.custodia_tipo, new.custodia_id, new.estado_recaudo, new.estado_facturacion, new.marcas)
     is distinct from (old.estado_operativo, old.custodia_tipo, old.custodia_id, old.estado_recaudo, old.estado_facturacion, old.marcas) then
    if not app.evento_en_curso_es_ultimo(new.id) then
      raise exception 'La proyección del envío % solo cambia con registrar_evento', new.id using errcode = 'P0001';
    end if;
  end if;
  return new;
end $$;

create or replace function app.proteger_proyeccion_bulto() returns trigger language plpgsql as $$
begin
  if tg_op = 'INSERT' then
    if (new.estado, new.custodia_tipo, new.custodia_id)
       is distinct from ('GUIA_CREADA'::app.estado_operativo, 'REMITENTE'::app.tipo_custodia, null::uuid) then
      raise exception 'La proyección de un bulto nuevo solo la fija registrar_evento' using errcode = 'P0001';
    end if;
    return new;
  end if;
  if (new.estado, new.custodia_tipo, new.custodia_id) is distinct from (old.estado, old.custodia_tipo, old.custodia_id) then
    if not app.evento_en_curso_es_ultimo(new.envio_id) then
      raise exception 'La proyección del bulto % solo cambia con registrar_evento', new.id using errcode = 'P0001';
    end if;
  end if;
  return new;
end $$;

-- Solo se disparan si el UPDATE nombra una columna de la proyección (otras columnas no pagan la comprobación).
create trigger t_envios_proyeccion
  before insert or update of estado_operativo, custodia_tipo, custodia_id, estado_recaudo, estado_facturacion, marcas
  on app.envios
  for each row execute function app.proteger_proyeccion_envio();
create trigger t_bultos_proyeccion before insert or update of estado, custodia_tipo, custodia_id on app.bultos
  for each row execute function app.proteger_proyeccion_bulto();

-- Inmutabilidad de app.eventos para todos los roles (ADR-004, ADR-011) ------
-- El revoke de 0001 solo cubre a lucg_api; este trigger cubre también postgres y service_role.
-- TRUNCATE y supabase db reset siguen funcionando (los triggers de fila no se disparan con TRUNCATE).
create or replace function app.eventos_inmutables() returns trigger language plpgsql as $$
begin
  raise exception 'app.eventos es inmutable: las correcciones son eventos CORRECCION' using errcode = 'P0001';
end $$;
create trigger t_eventos_inmutables before update or delete on app.eventos
  for each row execute function app.eventos_inmutables();

-- Las funciones nuevas quedan ejecutables por lucg_api (el grant de 0001 solo cubrió las de entonces).
grant execute on function app.evento_en_curso_es_ultimo(uuid), app.proteger_proyeccion_envio(), app.proteger_proyeccion_bulto(), app.eventos_inmutables() to lucg_api;
