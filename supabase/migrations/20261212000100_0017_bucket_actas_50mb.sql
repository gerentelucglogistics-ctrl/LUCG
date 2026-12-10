-- 0017 · Fase 2.3 · Tope del bucket actas a 50 MiB (ME-04 de la revisión, D-11, regla 6).
-- El PDF del acta ocupa unos 56 bytes por renglón (medido con fpdf2): el peor caso de una relación (5.000 filas de
-- 99 bultos, 495.000 renglones) da unos 28 MB y no cabía en los 5 MiB de la migración 0015; Storage lo rechazaba
-- y el acta quedaba sin PDF ni correo. 50 MiB es el tope global de Storage del proyecto (supabase/config.toml).
-- Idempotente: se puede reejecutar sin duplicar ni fallar.
-- Este archivo no se edita una vez aplicado; los cambios van en una migración nueva.

update storage.buckets set file_size_limit = 52428800 where id = 'actas';
