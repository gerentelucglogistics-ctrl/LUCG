-- 0009_cierre_imile: reporte IMILE del mes congelado con el cierre del periodo de liquidación
-- (fase 1.5, D-06..D-09; ADR-018). Una fila por cuenta y periodo, escrita en la misma transacción que cierra
-- el periodo global de 1.4 (ADR-016). Inmutable: sin UPDATE ni DELETE, ni para lucg_api (revoke) ni para
-- postgres o service_role (trigger). Solo se inserta con el periodo ya CERRADO.

create table app.reportes_cierre_imile (
  id uuid primary key default gen_random_uuid(),
  cuenta_id uuid not null references app.cuentas(id),
  periodo text not null references app.periodos_liquidacion(periodo),
  corte timestamptz not null,  -- último instante del mes en Bogotá, en UTC (regla 7)
  reporte jsonb not null,      -- entregas (total, por municipio, por repartidor con DA), vencidos, tarde, multa, aviso
  huella text not null check (huella ~ '^[0-9a-f]{64}$'),
  cerrado_por uuid not null,
  cerrado_en timestamptz not null,
  creado_en timestamptz not null default now(),
  unique (cuenta_id, periodo)  -- su índice empieza por cuenta_id: sirve también para filtrar por cuenta
);
create index on app.reportes_cierre_imile (periodo);  -- huellas del periodo al leer lo congelado

-- Verificación previa del cierre (D-09): importaciones sin terminar de todas las cuentas. Parcial: la tabla crece
-- con cada carga y casi todas quedan terminadas.
create index importaciones_en_curso on app.importaciones (estado) where estado in ('PENDIENTE', 'PROCESANDO');

alter table app.reportes_cierre_imile enable row level security;
-- Patrón de app.eventos: lectura e inserción, nunca UPDATE ni DELETE.
create policy interno_lee on app.reportes_cierre_imile for select using (app.es_interno());
create policy interno_inserta on app.reportes_cierre_imile for insert with check (app.es_interno());
create policy cuenta_lee on app.reportes_cierre_imile for select using (cuenta_id = app.org_id());  -- portal (H5)

-- Los default privileges de 0001 dan CRUD a lucg_api sobre tablas nuevas del esquema app: se quitan UPDATE y DELETE.
revoke update, delete on app.reportes_cierre_imile from lucg_api;

create function app.reporte_cierre_inmutable() returns trigger language plpgsql as $$
begin
  raise exception 'app.reportes_cierre_imile es inmutable: un periodo cerrado no se reabre' using errcode = 'P0001';
end $$;
create trigger t_reportes_cierre_inmutable before update or delete on app.reportes_cierre_imile
  for each row execute function app.reporte_cierre_inmutable();

-- Solo se congela el reporte de un periodo ya cerrado (en la misma transacción del cierre).
create function app.reporte_cierre_periodo_cerrado() returns trigger language plpgsql as $$
begin
  if not exists (select 1 from app.periodos_liquidacion where periodo = new.periodo and estado = 'CERRADO') then
    raise exception 'El periodo % no está cerrado', new.periodo using errcode = 'P0001';
  end if;
  return new;
end $$;
create trigger t_reportes_cierre_periodo before insert on app.reportes_cierre_imile
  for each row execute function app.reporte_cierre_periodo_cerrado();

grant execute on function app.reporte_cierre_inmutable(), app.reporte_cierre_periodo_cerrado() to lucg_api;
