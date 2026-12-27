-- 0033 · Fase 4.4 · ADR-039 · Rol de solo lectura para las copias propias de la base (D-16).
--
-- `lucg_respaldo` lee todo (`pg_read_all_data`) y salta la RLS para que la copia esté completa. No recibe
-- ningún otro permiso: no escribe en ninguna tabla.
-- El rol nace sin clave de acceso, y con ella nadie puede entrar: la pone alguien fuera de la migración, en
-- dev por la vía que probó el plan 03 y en prod una persona. Nunca va en el repositorio.
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'lucg_respaldo') then
    create role lucg_respaldo login bypassrls;
  end if;
end $$;

grant pg_read_all_data to lucg_respaldo;
alter role lucg_respaldo set default_transaction_read_only = on;
