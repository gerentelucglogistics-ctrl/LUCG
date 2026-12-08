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

-- 4. Inmutabilidad y nada retroactivo (D-07, D-08): vale también para postgres; hoy es el de Bogotá (nunca current_date)
-- INSERT: un contrato que no es el primero de su cuenta no empieza antes de hoy. UPDATE de un contrato futuro: no se
-- lleva al pasado ni cambia de cuenta, id o creado_en (creado_en decide qué hueco es una reanudación, sección 5).
-- `app.contratos_historia = 'on'` (set_config local) deja insertar historia pasada: solo lo usan las fábricas de
-- pruebas; una prueba falla si aparece en apps/api/app. Sin él, el único camino retroactivo es `disable trigger`.
-- security definer: la revisión debe ver todos los contratos de la cuenta, no solo los que deja ver la RLS.
create or replace function app.contratos_inmutables() returns trigger language plpgsql
  security definer set search_path = '' as $$
declare
  hoy date := (now() at time zone 'America/Bogota')::date;
  nuevo jsonb;
  viejo jsonb;
begin
  if tg_op = 'DELETE' then
    raise exception 'app.contratos no se borra: se cierra con vigente_hasta y se crea el siguiente' using errcode = 'P0001';
  end if;
  if tg_op = 'INSERT' then
    if new.vigente_desde < hoy
       and coalesce(current_setting('app.contratos_historia', true), '') <> 'on'
       and exists (select 1 from app.contratos c where c.cuenta_id = new.cuenta_id) then
      raise exception 'app.contratos: un contrato nuevo de una cuenta con contratos no puede ser retroactivo' using errcode = 'P0001';
    end if;
    return new;
  end if;
  nuevo := to_jsonb(new) - 'actualizado_en';
  viejo := to_jsonb(old) - 'actualizado_en';
  -- Comparación textual: en jsonb 3 = 3.0, pero el texto difiere y el esquema no acepta 3.0.
  if nuevo::text = viejo::text then
    return new;  -- no altera nada: permite rellenos idempotentes
  end if;
  if old.vigente_desde > hoy then
    if new.vigente_desde < hoy or new.id <> old.id or new.cuenta_id <> old.cuenta_id
       or new.creado_en <> old.creado_en then
      raise exception 'app.contratos futuro: no se lleva al pasado ni cambia de cuenta, id o creado_en' using errcode = 'P0001';
    end if;
    return new;  -- contrato futuro: se editan sus reglas y su inicio (desde hoy)
  end if;
  if (nuevo - 'vigente_hasta')::text = (viejo - 'vigente_hasta')::text
     and new.vigente_hasta is not null
     and new.vigente_hasta >= hoy - 1
     and (old.vigente_hasta is null or old.vigente_hasta >= hoy) then
    return new;  -- cerrarlo, o re-cerrarlo mientras su siguiente aún no empieza
  end if;
  raise exception 'app.contratos vigente o cerrado es inmutable: solo se cierra con vigente_hasta' using errcode = 'P0001';
end $$;
create trigger t_contratos_inmutables before insert or update or delete on app.contratos
  for each row execute function app.contratos_inmutables();

-- 5. Sin huecos: cadena continua y a lo sumo un contrato abierto, validada al cerrar la transacción ---------------
-- Única excepción (reanudación, ADR-021): un contrato heredado cerrado sin siguiente deja la cuenta sin contrato;
-- el siguiente se admite con hueco si el anterior ya había terminado el día en que se creó el nuevo y el nuevo no
-- empieza antes de ese día (el hueco queda entero antes de su creación, nada retroactivo).
-- security definer: la revisión debe ver todos los contratos de la cuenta, no solo los que deja ver la RLS del llamador.
-- `constraint` en el raise: la API lo mapea a CONTRATO_CON_HUECO (IN-06).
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
      select vigente_hasta,
             lead(vigente_desde) over w as siguiente,
             lead((creado_en at time zone 'America/Bogota')::date) over w as creado_siguiente
        from app.contratos where cuenta_id = cuenta
      window w as (order by vigente_desde)
    ) t
    where siguiente is not null
      and (vigente_hasta is null
           or (siguiente <> vigente_hasta + 1
               and not (vigente_hasta < creado_siguiente and siguiente >= creado_siguiente)));
    if malos > 0 then
      raise exception 'app.contratos: la cadena de contratos de la cuenta tiene huecos o más de un contrato abierto'
        using errcode = '23514', constraint = 't_contratos_sin_huecos';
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
