# ADR-010: Catálogos del dominio por migración de datos idempotente
**Estado:** Aceptada · **Fecha:** 2026-12-04 · **Deciden:** desarrollador principal (en nombre de LUCG)

## Contexto
- `.github/workflows/migrate.yml` aplica las migraciones a dev (y prod) **sin seed**: el seed lleva la contraseña local de
  `lucg_api`. Los catálogos (municipios, zonas, causas de novedad, tipos de receptor, conceptos de cargo) vivían en
  `supabase/seed.sql`, así que dev y prod quedaban sin catálogos y solo local y CI los tenían.
- `especificacion-migracion-1.1.md` §5 planteó dos opciones: (a) una migración de datos idempotente por `codigo`;
  (b) un seed de catálogos separado, sin la contraseña local, que habría que aplicar a mano o con otro paso del pipeline.
- La regla 8 de CLAUDE.md exige códigos estables y descripciones editables: LUCG editará nombres desde la consola y una
  recarga del catálogo no puede pisarlos.

## Decisión
- Opción (a): la migración `0005_catalogos` siembra todos los catálogos (incluidos `motivos_bloqueo` y los alias de la CRC)
  con `on conflict (codigo)`: nunca pisa `nombre`; los alias se unen; la `categoria` de las causas solo se rellena si falta.
  Al final rellena `categoria` y la vuelve `not null` (§1 pasos 2 y 3).
- `supabase/seed.sql` queda solo con lo ficticio local: contraseña de `lucg_api`, cuenta y contrato de prueba con operador
  responsable ficticio. En dev y prod el contrato real lo cargan 1.4/1.5 desde la consola (D-22).
- Cada cambio futuro de catálogo es una migración nueva con el mismo patrón; 0005 no se edita nunca.
- `scripts/tests/dominio_check.py` (job requerido `guardia`) lee los catálogos de la migración y el contrato del seed.

## Consecuencias
+ Los catálogos llegan a dev y prod por la misma vía que el esquema, sin pasos manuales; reaplicar no cambia conteos
  (probado en `apps/api/tests/test_seed_catalogos.py`).
+ Los nombres editados por LUCG sobreviven a cualquier recarga.
− Cada cambio de catálogo exige una migración nueva y revisión, aunque sea un nombre o un alias.
− Los nombres los edita LUCG desde la consola en fases posteriores; mientras tanto, los de 0005 son los del borrador firmado de 0.2.
