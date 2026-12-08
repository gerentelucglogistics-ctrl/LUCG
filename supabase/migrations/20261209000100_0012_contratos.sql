-- 0012 · Fase 2.1 · Contratos versionados por vigencia, estado de cuentas y cláusula de transmisión
-- (D-07, D-08, D-10, D-11, D-21, ADR-021).
-- Corre también sobre dev y prod con datos reales: el primer bloque normaliza lo normalizable y avisa solo con conteos
-- (nunca ids, nombres ni reglas); solo aborta en los dos casos que no se pueden corregir sin borrar ni inventar fechas.

-- 1. Normalización de datos existentes (D-10) ------------------------------------------------------------
-- normalizar:inicio
do $normalizar$
declare
  claves_reglas text[] := array['intentos_max','intentos_ventana_dias','plazo_dias','plazo_habiles','plazo_corte','multa','riesgo_perdido_dias','semaforo_amarillo_horas','pqr_plazo_habiles','pqr_recurso_plazo_habiles','ventana_horaria','evidencias_requeridas','receptores_permitidos','firma_delegada_permitida','recaudo_permitido','evento_facturable','flete_por_envio','controles_calidad'];
  claves_formato text[] := array['plantilla'];
  n_mismo_inicio int;
  n_invertidos int;
  n_estado int;
  n_recerrados int;
  n_reglas int;
  n_formato int;
begin
  -- Los dos casos imposibles de normalizar: se cuentan antes de tocar nada.
  select count(*) into n_mismo_inicio from (
    select cuenta_id from app.contratos group by cuenta_id, vigente_desde having count(*) > 1
  ) d;
  select count(*) into n_invertidos from app.contratos where vigente_hasta < vigente_desde;
  if n_mismo_inicio > 0 or n_invertidos > 0 then
    raise exception '0012: % cuentas con dos contratos del mismo inicio, % contratos con vigente_hasta < vigente_desde',
      n_mismo_inicio, n_invertidos;
  end if;

  -- Estado de cuenta: lo desconocido a ACTIVA (el default, único valor que se escribía antes de 2.1).
  update app.cuentas
     set estado = case when upper(trim(estado)) in ('ACTIVA', 'INACTIVA') then upper(trim(estado)) else 'ACTIVA' end
   where estado is distinct from
         case when upper(trim(estado)) in ('ACTIVA', 'INACTIVA') then upper(trim(estado)) else 'ACTIVA' end;
  get diagnostics n_estado = row_count;

  -- Cadena de contratos: cada uno no último se cierra el día antes de que empiece el siguiente (regla de D-07);
  -- así desaparecen traslapes y huecos.
  update app.contratos c
     set vigente_hasta = s.siguiente - 1
    from (
      select id, lead(vigente_desde) over (partition by cuenta_id order by vigente_desde) as siguiente
        from app.contratos
    ) s
   where c.id = s.id
     and s.siguiente is not null
     and c.vigente_hasta is distinct from s.siguiente - 1;
  get diagnostics n_recerrados = row_count;

  -- Reglas y formato fuera del esquema: solo se cuentan (los tipos y rangos los valida la API).
  select count(*) into n_reglas from app.contratos
   where jsonb_typeof(reglas) <> 'object'
      or exists (select 1 from jsonb_object_keys(case when jsonb_typeof(reglas) = 'object' then reglas else '{}'::jsonb end) k
                  where k <> all (claves_reglas));
  select count(*) into n_formato from app.contratos
   where jsonb_typeof(formato_reporte) <> 'object'
      or exists (select 1 from jsonb_object_keys(case when jsonb_typeof(formato_reporte) = 'object' then formato_reporte else '{}'::jsonb end) k
                  where k <> all (claves_formato));

  raise warning '0012: % cuentas con estado normalizado, % contratos re-cerrados, % contratos con reglas fuera del esquema, % con formato_reporte fuera del esquema',
    n_estado, n_recerrados, n_reglas, n_formato;
end $normalizar$;
-- normalizar:fin

-- 2. Cuentas: estado cerrado y cláusula de transmisión (D-11, D-21) ---------------------------------------
alter table app.cuentas add constraint cuentas_estado_valido check (estado in ('ACTIVA', 'INACTIVA'));
alter table app.cuentas add column clausula_transmision jsonb;
comment on column app.cuentas.clausula_transmision is
  '{version, firmada_el}; la valida la API; solo cuentas ALIADO (DP-09)';

-- 3. Contratos: vigencia válida y sin traslape (D-08; patrón tarifas_sin_solape de 0008) -----------------------
alter table app.contratos
  add constraint contratos_vigencia_valida check (vigente_hasta is null or vigente_hasta >= vigente_desde),
  add constraint contratos_sin_traslape
    exclude using gist (cuenta_id with =, daterange(vigente_desde, vigente_hasta, '[]') with &&);

-- 4. Inmutabilidad (D-07): vale también para postgres; hoy es el de Bogotá (nunca current_date) ------------------
create or replace function app.contratos_inmutables() returns trigger language plpgsql as $$
declare
  hoy date := (now() at time zone 'America/Bogota')::date;
  nuevo jsonb;
  viejo jsonb;
begin
  if tg_op = 'DELETE' then
    raise exception 'app.contratos no se borra: se cierra con vigente_hasta y se crea el siguiente' using errcode = 'P0001';
  end if;
  nuevo := to_jsonb(new) - 'actualizado_en';
  viejo := to_jsonb(old) - 'actualizado_en';
  -- Comparación textual: en jsonb 3 = 3.0, pero el texto difiere y el esquema no acepta 3.0.
  if nuevo::text = viejo::text then
    return new;  -- no altera nada: permite rellenos idempotentes
  end if;
  if old.vigente_desde > hoy then
    return new;  -- contrato futuro: se edita libremente
  end if;
  if (nuevo - 'vigente_hasta')::text = (viejo - 'vigente_hasta')::text
     and new.vigente_hasta is not null
     and new.vigente_hasta >= hoy - 1
     and (old.vigente_hasta is null or old.vigente_hasta >= hoy) then
    return new;  -- cerrarlo, o re-cerrarlo mientras su siguiente aún no empieza
  end if;
  raise exception 'app.contratos vigente o cerrado es inmutable: solo se cierra con vigente_hasta' using errcode = 'P0001';
end $$;
create trigger t_contratos_inmutables before update or delete on app.contratos
  for each row execute function app.contratos_inmutables();

-- 5. Sin huecos: cadena continua y a lo sumo un contrato abierto, validada al cerrar la transacción ---------------
-- security definer: la revisión debe ver todos los contratos de la cuenta, no solo los que deja ver la RLS del llamador.
create or replace function app.contratos_sin_huecos() returns trigger language plpgsql
  security definer set search_path = '' as $$
declare
  cuenta uuid;
  malos int;
begin
  for cuenta in
    select distinct c from unnest(array[new.cuenta_id, case when tg_op = 'UPDATE' then old.cuenta_id end]) c where c is not null
  loop
    select count(*) into malos from (
      select vigente_hasta, lead(vigente_desde) over (order by vigente_desde) as siguiente
        from app.contratos where cuenta_id = cuenta
    ) t
    where siguiente is not null and (vigente_hasta is null or siguiente <> vigente_hasta + 1);
    if malos > 0 then
      raise exception 'app.contratos: la cadena de contratos de la cuenta tiene huecos o más de un contrato abierto'
        using errcode = '23514';
    end if;
  end loop;
  return null;
end $$;
create constraint trigger t_contratos_sin_huecos after insert or update on app.contratos
  deferrable initially deferred
  for each row execute function app.contratos_sin_huecos();

-- 6. Nada se borra (T-2.1-15) --------------------------------------------------------------------------
revoke delete on app.contratos, app.cuentas, app.usuarios from lucg_api;
grant execute on function app.contratos_inmutables(), app.contratos_sin_huecos() to lucg_api;
