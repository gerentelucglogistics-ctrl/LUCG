-- 0025 · Fase 3.4 · Evidencia exigida por causa de novedad y causas nuevas (D-02, D-04, ADR-033 §5).
-- Migración de datos idempotente como 0005 (ADR-010): nunca pisa nombres editados por LUCG.
--
-- Orden de operaciones:
-- (1) Columnas exige_foto y exige_nota: la regla de evidencia vive en el catálogo, no en el código (regla 8).
-- (2) Primera fijación de las booleanas en las causas de 0005 (no son descripción editable).
-- (3) Causas nuevas de 3.3 D-12 y D-14 con `on conflict (codigo) do nothing`.
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- (1) Evidencia exigida por causa (D-02, D-04) ----------------------------------
alter table app.causas_novedad
  add column if not exists exige_foto boolean not null default false,
  add column if not exists exige_nota boolean not null default false;
comment on column app.causas_novedad.exige_foto is
  'La novedad con esta causa exige al menos una foto (D-02); la API lo valida, la PWA solo lo muestra.';
comment on column app.causas_novedad.exige_nota is
  'La novedad con esta causa exige una nota escrita (D-04); la API lo valida, la PWA solo lo muestra.';

-- (2) Valores iniciales (Patrón 1 de RESEARCH) -----------------------------------
update app.causas_novedad set exige_foto = true
  where codigo in ('AUSENTE', 'RECHAZADO', 'DIRECCION_INCORRECTA', 'NO_CONTACTABLE', 'RECEPTOR_NO_AUTORIZADO', 'DANO');
update app.causas_novedad set exige_nota = true
  where codigo in ('OTRO', 'ZONA_RIESGO', 'CLIMA', 'DANO');

-- (3) Causas nuevas (3.3 D-12 y D-14) --------------------------------------------
insert into app.causas_novedad (codigo, nombre, origen, categoria, alias, exige_foto, exige_nota) values
 ('RECEPTOR_NO_AUTORIZADO','Solo estaba un tercero sin autorización','DESTINATARIO','No entregado',array[]::text[],true,false),
 ('RECAUDO_INCOMPLETO','No pagó el valor completo','DESTINATARIO','No entregado',array[]::text[],false,false)
on conflict (codigo) do nothing;
