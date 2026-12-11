-- 0018 · Fase 2.3.1 · Códigos de bulto únicos por envío (ME-06 de la revisión de 2.3, D-01, ADR-026).
-- Una cuenta con rótulos genéricos repite códigos entre envíos: la unicidad pasa de (cuenta_id, codigo) a
-- (envio_id, codigo). Dentro de una relación la unicidad la valida la importación (CODIGO_EN_OTRA_FILA); entre
-- relaciones, la recepción resuelve el código contra la relación de la sesión.
-- Sin migración de datos: la unicidad nueva es más débil que la anterior, los datos existentes la cumplen.
-- Orden «agregar antes de quitar»: índice de búsqueda y unicidad nueva antes de soltar la vieja.
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

-- La búsqueda por (cuenta_id, codigo) conserva su índice aunque deje de ser única.
create index if not exists bultos_cuenta_codigo on app.bultos (cuenta_id, codigo);

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'bultos_envio_id_codigo_key' and conrelid = 'app.bultos'::regclass
  ) then
    alter table app.bultos add constraint bultos_envio_id_codigo_key unique (envio_id, codigo);
  end if;
end;
$$;

alter table app.bultos drop constraint if exists bultos_cuenta_id_codigo_key;

-- El comentario en línea de la 0015 está invertido; este es el que vale.
comment on column app.relacion_bultos.codigo_propio is
  'true: código impreso por la cuenta (tal cual, nunca se reetiqueta); false: sintético de LUCG (referencia o referencia#i)';
