-- 0032 · Fase 4.4 · ADR-038 · Cruce diario contra los archivos de IMILE: historial que no cambia (D-07, D-08).
--
-- Orden de operaciones:
-- (1) app.causas_cruce: catálogo de causas de una diferencia (regla 8).
-- (2) app.cruce_archivos: la lectura propia del original de cada importación.
-- (3) app.cruce_hechos: lo que dice cada archivo (guía y hora).
-- (4) app.cruce_mediciones: el resultado de un día en el momento en que se midió.
-- (5) app.cruce_diferencias: las diferencias de cada medición, por guía.
-- (6) app.cruce_causas: la causa anotada; corregirla es otra fila.
-- (7) app.cruce_inicios, app.cruce_errores_corregidos y app.cruce_logros.
-- (8) app.cruce_revisiones: marca de agua del barrido (ADR-015), la única que se actualiza.
-- (9) Trigger de inmutabilidad, RLS solo interna, grants y revokes para lucg_api.
-- No son eventos: app.eventos no cambia y sigue inmutable (regla 2).
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- (1) Causas ---------------------------------------------------------------------------------------
create table if not exists app.causas_cruce (
  codigo text primary key,
  nombre text not null,
  orden int not null,
  activo boolean not null default true
);
insert into app.causas_cruce (codigo, nombre, orden) values
  ('ARCHIVO_TARDIO', 'Archivo cargado tarde', 1),
  ('REGISTRO_TARDIO', 'Registro subido tarde desde el teléfono', 2),
  ('ERROR_OPERACION', 'Error al registrar en bodega o en ruta', 3),
  ('ERROR_IMILE', 'Error en el archivo de IMILE', 4),
  ('ERROR_PLATAFORMA', 'Error de la plataforma', 5),
  ('OTRA', 'Otra causa', 6)
on conflict (codigo) do nothing;

-- (2) Archivos leídos ------------------------------------------------------------------------------
create table if not exists app.cruce_archivos (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  importacion_id uuid not null references app.importaciones (id),
  intento int not null default 1 check (intento >= 1),
  tipo text not null check (tipo in ('LLEGADA', 'ENTREGAS')),
  sha256 text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  cargado_en timestamptz not null,
  filas int not null default 0 check (filas >= 0),
  ilegibles jsonb not null default '[]'::jsonb check (jsonb_typeof(ilegibles) = 'array'),
  primer_dia date,                                  -- nulos si ninguna hora se pudo leer
  ultimo_dia date,
  error text check (error in
    ('SHA256_NO_COINCIDE', 'ORIGINAL_NO_ENCONTRADO', 'LIBRO_ILEGIBLE', 'DEMASIADAS_FILAS')),
  leido_en timestamptz not null default clock_timestamp(),
  constraint cruce_archivos_un_intento unique (importacion_id, intento),
  constraint cruce_archivos_id_cuenta unique (id, cuenta_id)
);
-- Un original que no se encontró se puede volver a buscar con otra fila; lo demás es definitivo.
create unique index if not exists cruce_archivos_uno_definitivo on app.cruce_archivos (importacion_id)
  where error is distinct from 'ORIGINAL_NO_ENCONTRADO';
comment on table app.cruce_archivos is
  'Lectura propia del original de una importación, para que el cruce no sea circular (ADR-038).';

-- (3) Hechos ---------------------------------------------------------------------------------------
create table if not exists app.cruce_hechos (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  archivo_id uuid not null,
  tipo text not null check (tipo in ('LLEGADA', 'ENTREGAS')),
  guia text not null,
  hora timestamptz not null,
  dia date not null,                                -- día de Bogotá de `hora` (regla 7)
  constraint cruce_hechos_uno unique (cuenta_id, tipo, guia, hora),
  constraint cruce_hechos_archivo foreign key (archivo_id, cuenta_id)
    references app.cruce_archivos (id, cuenta_id)
);

-- (4) Mediciones -----------------------------------------------------------------------------------
create table if not exists app.cruce_mediciones (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  dia date not null,
  numero int not null check (numero >= 1),
  huella text not null check (huella ~ '^[0-9a-f]{64}$'),
  motivo text not null check (motivo in
    ('PRIMERA', 'ARCHIVO_LLEGADA', 'ARCHIVO_ENTREGAS', 'EVENTO_TARDIO', 'MANUAL')),
  resultado text not null check (resultado in
    ('SIN_DIFERENCIAS', 'EXPLICADO', 'POR_EXPLICAR', 'ERROR_PLATAFORMA', 'EN_ESPERA', 'SIN_MOVIMIENTO')),
  contenido jsonb not null,
  diferencias int not null check (diferencias >= 0),
  medido_en timestamptz not null default clock_timestamp(),
  constraint cruce_mediciones_numero unique (cuenta_id, dia, numero),
  constraint cruce_mediciones_id_cuenta unique (id, cuenta_id)
);
comment on table app.cruce_mediciones is
  'Resultado de un día del cruce tal como estaba al medirlo; volver a medir es otra fila (ADR-038).';

-- (5) Diferencias ----------------------------------------------------------------------------------
create table if not exists app.cruce_diferencias (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  medicion_id uuid not null,
  dia date not null,
  guia text not null,
  concepto text not null check (concepto in
    ('LLEGADAS', 'ENTREGAS', 'PENDIENTES', 'RECONTEO', 'ARCHIVO')),
  situacion text not null check (situacion in
    ('ARCHIVO_SIN_PLATAFORMA', 'PLATAFORMA_SIN_ARCHIVO', 'IMILE_ENTREGADA_PLATAFORMA_NO',
     'APP_SIN_ARCHIVO', 'VISTO_SIN_ARCHIVO', 'FECHA_DISTINTA', 'PENDIENTE_DISTINTO',
     'RECONTEO_NO_COINCIDE', 'FILA_ILEGIBLE', 'HISTORIA_ILEGIBLE')),
  envio_id uuid references app.envios (id),
  valor_archivo jsonb,                              -- cada valor: nulo o una lista
  valor_plataforma jsonb,
  valor_propio jsonb,
  constraint cruce_diferencias_valores_en_lista check (
    (valor_archivo is null or jsonb_typeof(valor_archivo) = 'array')
    and (valor_plataforma is null or jsonb_typeof(valor_plataforma) = 'array')
    and (valor_propio is null or jsonb_typeof(valor_propio) = 'array')
  ),
  constraint cruce_diferencias_una_por_medicion unique (medicion_id, guia, concepto, situacion),
  constraint cruce_diferencias_medicion foreign key (medicion_id, cuenta_id)
    references app.cruce_mediciones (id, cuenta_id)
);

-- (6) Causas anotadas ------------------------------------------------------------------------------
create table if not exists app.cruce_causas (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  dia date not null,
  guia text not null,
  concepto text not null check (concepto in
    ('LLEGADAS', 'ENTREGAS', 'PENDIENTES', 'RECONTEO', 'ARCHIVO')),
  situacion text not null check (situacion in
    ('ARCHIVO_SIN_PLATAFORMA', 'PLATAFORMA_SIN_ARCHIVO', 'IMILE_ENTREGADA_PLATAFORMA_NO',
     'APP_SIN_ARCHIVO', 'VISTO_SIN_ARCHIVO', 'FECHA_DISTINTA', 'PENDIENTE_DISTINTO',
     'RECONTEO_NO_COINCIDE', 'FILA_ILEGIBLE', 'HISTORIA_ILEGIBLE')),
  causa text not null references app.causas_cruce (codigo),
  nota text not null check (char_length(nota) between 10 and 1000),
  motivo_correccion text check (char_length(motivo_correccion) between 10 and 1000),
  reemplaza_id uuid unique,
  medicion_id uuid not null,
  lote_id uuid,                                     -- las causas anotadas de una sola vez
  actor_id uuid not null references app.usuarios (id),
  registrado_en timestamptz not null default clock_timestamp(),
  constraint cruce_causas_correccion_con_motivo check ((reemplaza_id is null) = (motivo_correccion is null)),
  constraint cruce_causas_llave_id unique (id, cuenta_id, dia, guia, concepto, situacion),
  -- La corrección es de la misma cuenta y de la misma llave que la causa que reemplaza.
  constraint cruce_causas_reemplaza foreign key (reemplaza_id, cuenta_id, dia, guia, concepto, situacion)
    references app.cruce_causas (id, cuenta_id, dia, guia, concepto, situacion),
  constraint cruce_causas_medicion foreign key (medicion_id, cuenta_id)
    references app.cruce_mediciones (id, cuenta_id)
);
create unique index if not exists cruce_causas_una_inicial
  on app.cruce_causas (cuenta_id, dia, guia, concepto, situacion) where reemplaza_id is null;
comment on table app.cruce_causas is
  'Causa de una diferencia, con llave propia: sobrevive a las mediciones siguientes (D-07, ADR-038).';

-- (7) Inicio de los diez días, errores corregidos y logro ------------------------------------------
create table if not exists app.cruce_inicios (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  dia date not null,
  motivo text check (char_length(motivo) between 10 and 1000),
  actor_id uuid not null references app.usuarios (id),
  registrado_en timestamptz not null default clock_timestamp()
);
create table if not exists app.cruce_errores_corregidos (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  dia date not null,
  nota text not null check (char_length(nota) between 10 and 1000),
  actor_id uuid not null references app.usuarios (id),
  corregido_en timestamptz not null default clock_timestamp()
);
create table if not exists app.cruce_logros (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null unique references app.cuentas (id),
  completado_el date not null,
  inicio date not null,
  registrado_en timestamptz not null default clock_timestamp()
);
comment on table app.cruce_logros is
  'Cuándo se completaron los diez días seguidos: se guarda sin retirarse (D-08).';

-- (8) Marca de agua --------------------------------------------------------------------------------
create table if not exists app.cruce_revisiones (
  id uuid not null default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas (id),
  dia date not null,
  marca text,
  revisado_en timestamptz not null default now(),
  primary key (cuenta_id, dia)
);
comment on table app.cruce_revisiones is 'Marca de agua del barrido del cruce (ADR-015), no un historial.';

-- Índices de las llaves foráneas que ninguna restricción cubre -------------------------------------
create index if not exists cruce_archivos_cuenta on app.cruce_archivos (cuenta_id);
create index if not exists cruce_hechos_archivo on app.cruce_hechos (archivo_id);
create index if not exists cruce_hechos_dia on app.cruce_hechos (cuenta_id, tipo, dia);
create index if not exists cruce_diferencias_cuenta_dia on app.cruce_diferencias (cuenta_id, dia);
create index if not exists cruce_diferencias_envio on app.cruce_diferencias (envio_id);
create index if not exists cruce_causas_cuenta_dia on app.cruce_causas (cuenta_id, dia);
create index if not exists cruce_causas_causa on app.cruce_causas (causa);
create index if not exists cruce_causas_medicion_id on app.cruce_causas (medicion_id);
create index if not exists cruce_causas_actor on app.cruce_causas (actor_id);
create index if not exists cruce_inicios_cuenta on app.cruce_inicios (cuenta_id, registrado_en);
create index if not exists cruce_inicios_actor on app.cruce_inicios (actor_id);
create index if not exists cruce_errores_corregidos_cuenta on app.cruce_errores_corregidos (cuenta_id, dia);
create index if not exists cruce_errores_corregidos_actor on app.cruce_errores_corregidos (actor_id);

-- (9) Inmutabilidad, RLS y privilegios -------------------------------------------------------------
create or replace function app.cruce_inmutable() returns trigger language plpgsql
  set search_path = '' as $$
begin
  raise exception 'app.% es inmutable', tg_table_name using errcode = 'P0001';
end $$;
grant execute on function app.cruce_inmutable() to lucg_api;

do $$
declare
  t text;
begin
  foreach t in array array['cruce_archivos', 'cruce_hechos', 'cruce_mediciones', 'cruce_diferencias',
    'cruce_causas', 'cruce_inicios', 'cruce_errores_corregidos', 'cruce_logros', 'cruce_revisiones']
  loop
    execute format('alter table app.%I enable row level security', t);
    execute format('drop policy if exists interno_lee on app.%I', t);
    execute format('drop policy if exists interno_inserta on app.%I', t);
    execute format('create policy interno_lee on app.%I for select using (app.es_interno())', t);
    execute format('create policy interno_inserta on app.%I for insert with check (app.es_interno())', t);
    -- Los default privileges de 0001 dan CRUD a lucg_api sobre tablas nuevas de app.
    execute format('revoke update, delete on app.%I from lucg_api', t);
    execute format('grant select, insert on app.%I to lucg_api', t);
    if t <> 'cruce_revisiones' then
      execute format('drop trigger if exists t_cruce_inmutable on app.%I', t);
      execute format('create trigger t_cruce_inmutable before update or delete on app.%I'
        ' for each row execute function app.cruce_inmutable()', t);
    end if;
  end loop;
end $$;

drop policy if exists interno_actualiza on app.cruce_revisiones;
create policy interno_actualiza on app.cruce_revisiones for update
  using (app.es_interno()) with check (app.es_interno());
grant update on app.cruce_revisiones to lucg_api;

alter table app.causas_cruce enable row level security;
drop policy if exists interno_todo on app.causas_cruce;
create policy interno_todo on app.causas_cruce for all
  using (app.es_interno()) with check (app.es_interno());
revoke insert, update, delete on app.causas_cruce from lucg_api;
grant select on app.causas_cruce to lucg_api;
