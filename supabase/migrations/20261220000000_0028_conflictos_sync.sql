-- 0028 · fase 3.5 · ADR-034 · Conflictos de sincronización (D-02, D-03, D-05, D-07, D-09).
--
-- Orden de operaciones:
-- (1) Tabla app.conflictos_sync: el rechazo de negocio de un ítem del teléfono, para la bandeja del coordinador.
-- (2) Índices con nombre: cuenta, estado y hora, envío, hoja y el parcial de los abiertos (contador del menú).
-- (3) Transiciones: identidad inmutable; ABIERTO → APLICADO | DESCARTADO una sola vez; el documento del
--     receptor solo puede pasar a null (D-07).
-- (4) RLS solo interna (D-04) y grants por columna para lucg_api; sin delete.
-- (5) app.evidencias_entrega: evento_id nullable, conflicto_id y el check de origen (D-09); el trigger de 0024
--     se reescribe aquí con conflicto_id en la identidad. 0024 no se edita.
-- No es un evento: app.eventos no cambia y sigue inmutable (regla 2).
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.
--
-- Desviaciones de la skill supabase-convenciones (que pide `id uuid default gen_random_uuid()` y `creado_en`):
-- `id` va sin default porque es `uuid5(usuario:ítem)` (`evento_id_sync`, D-03), como `evidencias_entrega.id`:
-- un reenvío del mismo ítem cae en la misma fila; un default ocultaría un registro que no lo mande.
-- `hora_servidor` reemplaza a `creado_en` (primera vez que llegó el rechazo) y `ultimo_en` al último reenvío.

-- (1) Conflictos de sincronización (D-02, ADR-034 §2) --------------------------------------------------
create table if not exists app.conflictos_sync (
  id uuid primary key,                                     -- uuid5(usuario:ítem), sin default (D-03)
  item_id uuid not null,                                   -- id del ítem del teléfono (= entrega_id)
  cuenta_id uuid not null references app.cuentas (id),     -- la del envío real (regla 1)
  envio_id uuid not null references app.envios (id),
  bultos uuid[] not null,
  hoja_ruta_id uuid references app.hojas_ruta (id),        -- hoja vigente del primer bulto; null si no tiene
  tipo text not null,
  motivo text not null,                                    -- código del rechazo
  repartidor_usuario_id uuid not null references app.usuarios (id),
  dispositivo_id text not null,
  lote_id uuid not null,                                   -- primer lote en que llegó
  hora_dispositivo timestamptz not null,                   -- la del teléfono (regla 7)
  hora_servidor timestamptz not null default now(),        -- servidor, UTC; orden de la bandeja
  ultimo_en timestamptz not null default now(),
  veces integer not null default 1,
  huella text not null,                                    -- sha256 del contenido original (D-03)
  payload jsonb not null,                                  -- completo, sin el documento del receptor
  receptor_documento_tipo text,                            -- aparte para borrarlo al resolver (D-07)
  receptor_documento text,
  estado text not null default 'ABIERTO',
  resuelto_por uuid references app.usuarios (id),
  resuelto_en timestamptz,
  motivo_resolucion text,
  constraint conflictos_sync_estado check (estado in ('ABIERTO', 'APLICADO', 'DESCARTADO')),
  constraint conflictos_sync_resuelto check ((estado = 'ABIERTO') = (resuelto_en is null)),
  constraint conflictos_sync_resuelto_por check ((resuelto_en is null) = (resuelto_por is null)),
  constraint conflictos_sync_motivo_resolucion check (
    motivo_resolucion is null or char_length(motivo_resolucion) between 1 and 500
  ),
  constraint conflictos_sync_veces check (veces >= 1),
  constraint conflictos_sync_bultos check (cardinality(bultos) >= 1)
);
comment on table app.conflictos_sync is 'Rechazo de negocio de un ítem del teléfono; no es un evento. '
  'El coordinador lo aplica (CORRECCION) o lo descarta con motivo (D-05, ADR-034). Solo interna (D-04). '
  'Transiciones protegidas por t_conflictos_sync_transiciones.';

-- (2) Índices --------------------------------------------------------------------------------------
create index if not exists conflictos_sync_cuenta on app.conflictos_sync (cuenta_id);
create index if not exists conflictos_sync_estado on app.conflictos_sync (estado, hora_servidor);
create index if not exists conflictos_sync_envio on app.conflictos_sync (envio_id);
create index if not exists conflictos_sync_hoja on app.conflictos_sync (hoja_ruta_id);
create index if not exists conflictos_sync_abiertos on app.conflictos_sync (hora_servidor)
  where estado = 'ABIERTO';

-- (3) Transiciones (D-05, D-07) --------------------------------------------------------------------
create or replace function app.conflicto_sync_transiciones() returns trigger language plpgsql
  set search_path = '' as $$
begin
  -- Identidad del rechazo: nunca cambia (otro rechazo es otra fila).
  if new.id is distinct from old.id
     or new.item_id is distinct from old.item_id
     or new.cuenta_id is distinct from old.cuenta_id
     or new.envio_id is distinct from old.envio_id
     or new.bultos is distinct from old.bultos
     or new.hoja_ruta_id is distinct from old.hoja_ruta_id
     or new.tipo is distinct from old.tipo
     or new.motivo is distinct from old.motivo
     or new.repartidor_usuario_id is distinct from old.repartidor_usuario_id
     or new.dispositivo_id is distinct from old.dispositivo_id
     or new.lote_id is distinct from old.lote_id
     or new.hora_dispositivo is distinct from old.hora_dispositivo
     or new.hora_servidor is distinct from old.hora_servidor
     or new.huella is distinct from old.huella
     or new.payload is distinct from old.payload then
    raise exception 'app.conflictos_sync: la identidad del conflicto es inmutable' using errcode = 'P0001';
  end if;
  -- Resolución: ABIERTO → APLICADO | DESCARTADO una sola vez; resuelto no se toca más.
  if old.estado <> 'ABIERTO'
     and (new.estado is distinct from old.estado
          or new.resuelto_por is distinct from old.resuelto_por
          or new.resuelto_en is distinct from old.resuelto_en
          or new.motivo_resolucion is distinct from old.motivo_resolucion) then
    raise exception 'app.conflictos_sync: el conflicto ya está resuelto' using errcode = 'P0001';
  end if;
  -- Documento del receptor: solo puede pasar a null (D-07).
  if (new.receptor_documento is not null and new.receptor_documento is distinct from old.receptor_documento)
     or (new.receptor_documento_tipo is not null
         and new.receptor_documento_tipo is distinct from old.receptor_documento_tipo) then
    raise exception 'app.conflictos_sync: el documento del receptor solo puede borrarse' using errcode = 'P0001';
  end if;
  return new;
end $$;
drop trigger if exists t_conflictos_sync_transiciones on app.conflictos_sync;
create trigger t_conflictos_sync_transiciones before update on app.conflictos_sync
  for each row execute function app.conflicto_sync_transiciones();

-- (4) RLS: solo interna (D-04) ---------------------------------------------------------------------
alter table app.conflictos_sync enable row level security;

drop policy if exists interno_lee on app.conflictos_sync;
drop policy if exists interno_inserta on app.conflictos_sync;
drop policy if exists interno_actualiza on app.conflictos_sync;
create policy interno_lee on app.conflictos_sync for select using (app.es_interno());
create policy interno_inserta on app.conflictos_sync for insert with check (app.es_interno());
create policy interno_actualiza on app.conflictos_sync for update
  using (app.es_interno()) with check (app.es_interno());

-- Los default privileges de 0001 dan CRUD a lucg_api sobre tablas nuevas de app: el rechazo no se borra y de la
-- fila solo se cuentan los reenvíos, se resuelve y se borra el documento.
revoke update, delete on app.conflictos_sync from lucg_api;
grant select, insert on app.conflictos_sync to lucg_api;
grant update (ultimo_en, veces, estado, resuelto_por, resuelto_en, motivo_resolucion, receptor_documento_tipo, receptor_documento) on app.conflictos_sync to lucg_api;

-- (5) Evidencias del ítem rechazado (D-09, ADR-034 §5) ------------------------------------------------
alter table app.evidencias_entrega alter column evento_id drop not null;
alter table app.evidencias_entrega
  add column if not exists conflicto_id uuid references app.conflictos_sync (id);
alter table app.evidencias_entrega drop constraint if exists evidencias_entrega_origen;
alter table app.evidencias_entrega
  add constraint evidencias_entrega_origen check (num_nonnulls(evento_id, conflicto_id) >= 1);
create index if not exists evidencias_entrega_conflicto on app.evidencias_entrega (conflicto_id)
  where conflicto_id is not null;
comment on column app.evidencias_entrega.conflicto_id is
  'Conflicto de sincronización del ítem rechazado que declaró la evidencia (D-09); evento_id queda null.';

create or replace function app.evidencia_entrega_transiciones() returns trigger language plpgsql
  set search_path = '' as $$
begin
  -- Identidad de la evidencia declarada: nunca cambia (otra evidencia es otra fila).
  if new.id is distinct from old.id
     or new.cuenta_id is distinct from old.cuenta_id
     or new.envio_id is distinct from old.envio_id
     or new.entrega_id is distinct from old.entrega_id
     or new.evento_id is distinct from old.evento_id
     or new.conflicto_id is distinct from old.conflicto_id
     or new.clase is distinct from old.clase
     or new.sha256 is distinct from old.sha256
     or new.bytes is distinct from old.bytes
     or new.declarada_por is distinct from old.declarada_por
     or new.declarada_en is distinct from old.declarada_en then
    raise exception 'app.evidencias_entrega: la identidad de la evidencia es inmutable' using errcode = 'P0001';
  end if;
  -- Subida: pasa de null a valor una sola vez.
  if (old.subida_en is not null and new.subida_en is distinct from old.subida_en)
     or (old.subida_por is not null and new.subida_por is distinct from old.subida_por) then
    raise exception 'app.evidencias_entrega: la subida ya registrada no se cambia' using errcode = 'P0001';
  end if;
  return new;
end $$;
