-- 0007_seguimiento_calidad: hallazgos de calidad derivados y recalculables (fase 1.3, D-11..D-13) y claves nuevas de
-- contratos.reglas (D-08, D-12). No es evento ni proyección (ADR-011): no pasa por registrar_evento.
-- Sin enums nuevos: text + catálogo (regla 8).

-- Catálogo de controles (regla 8: códigos estables, descripción editable; ADR-010: idempotente) ----------------------
create table app.controles_calidad (codigo text primary key, nombre text not null, activo boolean not null default true);
alter table app.controles_calidad enable row level security;
create policy interno_todo on app.controles_calidad for all using (app.es_interno()) with check (app.es_interno());
insert into app.controles_calidad (codigo, nombre) values
 ('WEB_SIN_APP', 'Entrega registrada por web, no por la app'),
 ('SIN_COORDENADAS', 'Entrega sin coordenadas'),
 ('MISMO_PUNTO', 'Varias entregas del mismo repartidor en el mismo punto'),
 ('RAFAGA', 'Entregas consecutivas demasiado seguidas'),
 ('RECEPTOR_OTROS_SIN_NOMBRE', 'Receptor «otros» sin nombre'),
 ('FUERA_HORARIO', 'Entrega fuera del horario'),
 ('OFFLINE_TARDIO', 'Entrega sin conexión sincronizada tarde'),
 ('MUNICIPIO_DISTINTO', 'Municipio de entrega distinto al de llegada')
on conflict (codigo) do nothing;

-- Hallazgos: uno por (evento IMILE_ENTREGA, control). Se reemplazan completos por (cuenta, día) en cada recalculo. ----
create table app.hallazgos_calidad (
  id bigserial primary key,
  cuenta_id uuid not null references app.cuentas(id),
  envio_id uuid not null references app.envios(id),
  evento_id uuid not null references app.eventos(id),
  dia date not null,                         -- día de la entrega en America/Bogota (alcance del recalculo)
  control text not null references app.controles_calidad(codigo),
  da_normalizado text,                       -- filtro por DA sin abrir el payload
  detalle jsonb not null default '{}'::jsonb,
  calculado_en timestamptz not null default now(),
  unique (evento_id, control)
);
create index on app.hallazgos_calidad (cuenta_id, dia);
create index on app.hallazgos_calidad (cuenta_id, control, dia);

-- Un registro por (cuenta, día) calculado: huella de los umbrales aplicados, entregas evaluadas, hallazgos y hora del
-- cálculo aunque no haya hallazgos. Marca de agua de los eventos que leyó (ADR-015): `llegadas` = IMILE_LLEGADA de los
-- envíos entregados ese día y `marca_eventos` = max(hora_servidor) de esas entregas y llegadas. Los eventos nunca se
-- borran, así que (entregas, llegadas) solo crece: el periódico detecta entregas nuevas y llegadas tardías aunque se
-- haya perdido el encolado, y acota su búsqueda a los eventos con hora_servidor reciente respecto de `marca_eventos`
-- (índices de 0001 (cuenta_id, tipo, hora_servidor) y (envio_id, hora_servidor); no hace falta uno nuevo).
create table app.calculos_calidad (
  cuenta_id uuid not null references app.cuentas(id),
  dia date not null,
  huella_umbrales text not null,
  entregas int not null,
  llegadas int not null,
  marca_eventos timestamptz,                 -- null solo si el día no tuvo entregas al calcular
  hallazgos int not null,
  calculado_en timestamptz not null default now(),
  primary key (cuenta_id, dia)
);

alter table app.hallazgos_calidad enable row level security;
alter table app.calculos_calidad enable row level security;
create policy interno_todo on app.hallazgos_calidad for all using (app.es_interno()) with check (app.es_interno());
create policy interno_todo on app.calculos_calidad for all using (app.es_interno()) with check (app.es_interno());
-- Sin cuenta_propia: en 1.3 solo leen coordinador y superadministrador (D-16); el acceso de la cuenta aliada llega en H5
-- con otra migración. Los default privileges de 0001 ya dan CRUD a lucg_api y uso de la secuencia (bigserial).

-- El recalculo por día filtra IMILE_ENTREGA por hora_dispositivo (el índice de 0001 es por hora_servidor).
create index on app.eventos (cuenta_id, tipo, hora_dispositivo);

-- contratos.reglas: claves nuevas (D-08, D-12). Mismo patrón que 0004 §4: el default sale de d || nuevas y los contratos
-- existentes reciben solo las claves que falten (lo existente gana: la derecha pisa a la izquierda). La fusión por
-- control con los valores por defecto la hace el código (D-12). Ningún monto (D-09): flete_por_envio y multa en null.
do $$
declare
  -- d: copia LITERAL del JSON de 0004 §4; no se lee el default del catálogo del sistema.
  d jsonb := '{"intentos_max":3,"intentos_ventana_dias":3,"plazo_dias":3,"plazo_habiles":false,"plazo_corte":"fin_de_dia",
   "multa":{"tipo":null,"valor":null},"riesgo_perdido_dias":null,"semaforo_amarillo_horas":24,
   "pqr_plazo_habiles":15,"pqr_recurso_plazo_habiles":15,"evidencias_requeridas":["foto"],
   "receptores_permitidos":["DESTINATARIO"],"firma_delegada_permitida":false,"recaudo_permitido":false,
   "evento_facturable":"ENTREGADO"}'::jsonb;
  nuevas jsonb := '{"flete_por_envio":null,
   "controles_calidad":{"WEB_SIN_APP":{"activo":true},"SIN_COORDENADAS":{"activo":true},
    "MISMO_PUNTO":{"activo":true,"max_por_dia":5,"radio_m":20},"RAFAGA":{"activo":true,"min_segundos":60},
    "RECEPTOR_OTROS_SIN_NOMBRE":{"activo":true},"FUERA_HORARIO":{"activo":true,"desde":"06:00","hasta":"21:00"},
    "OFFLINE_TARDIO":{"activo":true,"max_horas":6},"MUNICIPIO_DISTINTO":{"activo":true}}}'::jsonb;
begin
  execute format('alter table app.contratos alter column reglas set default %L::jsonb', d || nuevas);
  update app.contratos set reglas = nuevas || reglas;
end $$;
