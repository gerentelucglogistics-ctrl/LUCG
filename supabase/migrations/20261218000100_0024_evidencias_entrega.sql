-- 0024 · Fase 3.3 · Evidencias de entrega (D-08, D-20, ADR-031).
--
-- Orden de operaciones:
-- (1) Tabla app.evidencias_entrega: lo que el ítem ENTREGA declara (foto o firma) y cuándo llegó a Storage.
-- (2) Índices con nombre: cuenta, envío, entrega y el parcial de las pendientes de subir.
-- (3) Transiciones: identidad inmutable; subida_en y subida_por pasan de null a valor una sola vez (D-20).
-- (4) RLS solo interna, grants mínimos para lucg_api (la prueba no se borra ni se reescribe).
-- El bucket privado `evidencias` es el de 0015 y no se toca aquí (regla 6).
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.
--
-- Desviaciones de la skill supabase-convenciones (que pide `id uuid default gen_random_uuid()` y `creado_en`):
-- `id` va sin default porque lo genera el teléfono al capturar la foto o la firma y es a la vez la
-- Idempotency-Key de POST /evidencias/{id} (regla 4); un default ocultaría un ítem que no lo mande.
-- `declarada_en` reemplaza a `creado_en`: la fila nace cuando el ítem ENTREGA declara la evidencia, antes de que
-- el archivo llegue (`subida_en`), y el par declarada_en/subida_en describe ese ciclo.

-- (1) Evidencias declaradas y subidas (D-20, ADR-031 §8) --------------------------------------------
create table if not exists app.evidencias_entrega (
  id uuid primary key,                                     -- generado en el teléfono (Idempotency-Key)
  cuenta_id uuid not null references app.cuentas (id),
  envio_id uuid not null references app.envios (id),
  entrega_id uuid not null,                                -- id del ítem ENTREGA de la cola del teléfono
  evento_id uuid not null references app.eventos (id),     -- primer INTENTO_EXITOSO de la entrega
  clase text not null check (clase in ('FOTO', 'FIRMA')),
  sha256 text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  bytes integer not null check (bytes between 1 and 524288),  -- tope del bucket `evidencias` (0015)
  declarada_por uuid not null references app.usuarios (id),
  declarada_en timestamptz not null default now(),         -- servidor, UTC (regla 7)
  subida_en timestamptz,                                   -- null mientras el archivo no llega a Storage
  subida_por uuid references app.usuarios (id),
  constraint evidencias_entrega_subida check ((subida_en is null) = (subida_por is null))
);
comment on table app.evidencias_entrega is 'Evidencias (foto, firma) declaradas en cada entrega y su llegada a '
  'Storage (D-20, ADR-031). Solo interna: datos del receptor; publicación a la cuenta diferida, HP-06. '
  'Transiciones protegidas por t_evidencias_entrega_transiciones.';

-- (2) Índices ------------------------------------------------------------------------------------
create index if not exists evidencias_entrega_cuenta on app.evidencias_entrega (cuenta_id);
create index if not exists evidencias_entrega_envio on app.evidencias_entrega (envio_id);
create index if not exists evidencias_entrega_entrega on app.evidencias_entrega (entrega_id);
create index if not exists evidencias_entrega_pendientes on app.evidencias_entrega (envio_id)
  where subida_en is null;

-- (3) Transiciones (D-20) --------------------------------------------------------------------------
create or replace function app.evidencia_entrega_transiciones() returns trigger language plpgsql
  set search_path = '' as $$
begin
  -- Identidad de la evidencia declarada: nunca cambia (otra evidencia es otra fila).
  if new.id is distinct from old.id
     or new.cuenta_id is distinct from old.cuenta_id
     or new.envio_id is distinct from old.envio_id
     or new.entrega_id is distinct from old.entrega_id
     or new.evento_id is distinct from old.evento_id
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
drop trigger if exists t_evidencias_entrega_transiciones on app.evidencias_entrega;
create trigger t_evidencias_entrega_transiciones before update on app.evidencias_entrega
  for each row execute function app.evidencia_entrega_transiciones();

-- (4) RLS: solo interna (HP-06) --------------------------------------------------------------------
alter table app.evidencias_entrega enable row level security;

drop policy if exists interno_lee on app.evidencias_entrega;
drop policy if exists interno_inserta on app.evidencias_entrega;
drop policy if exists interno_actualiza on app.evidencias_entrega;
create policy interno_lee on app.evidencias_entrega for select using (app.es_interno());
create policy interno_inserta on app.evidencias_entrega for insert with check (app.es_interno());
create policy interno_actualiza on app.evidencias_entrega for update
  using (app.es_interno()) with check (app.es_interno());

-- Los default privileges de 0001 dan CRUD a lucg_api sobre tablas nuevas de app: la prueba no se borra y de
-- la fila solo se marca la subida.
revoke update, delete on app.evidencias_entrega from lucg_api;
grant select, insert on app.evidencias_entrega to lucg_api;
grant update (subida_en, subida_por) on app.evidencias_entrega to lucg_api;
