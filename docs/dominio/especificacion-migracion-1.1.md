# Especificación de la migración de la fase 1.1

Qué debe implementar la migración de 1.1 como consecuencia de la fase 0.2 (D-01e). Este documento describe qué y por
qué; no es una migración y no contiene SQL ejecutable. En 0.2 no se escribe migración (D-01). Los nombres de claves y
columnas nuevas son propuesta; los fija 1.1. Sin montos ni nombres de personas (D-22).

## 1. causas_novedad.categoria

- Agregar la columna `categoria` como nullable, rellenarla con las categorías de `docs/dominio/catalogos.md` y luego
  volverla `not null` (agregar, rellenar, endurecer).
- Valores de pantalla (los del informe): «No entregado», «Reprogramado», «Debido al remitente», «Novedad».
- `origen` ya existe y se conserva (DESTINATARIO, REMITENTE, EXTERNO, LUCG, OTRO): sirve para imputabilidad en reportes
  (D-17, D-18). `categoria` es para pantalla; `origen` es para reportes.

## 2. causas_novedad.alias y tipos_receptor.alias

- Agregar a ambas tablas `alias text[] not null default '{}'`, mismo patrón que `municipios.alias`.
- Relleno inicial: `NO_CONTACTABLE` recibe el alias «Apagado»; cada tipo de receptor recibe los valores de
  `Signer Relationship` de IMILE según la lista de `catalogos.md` (validada contra los Excel reales en el plan 08).
- Los códigos no cambian (regla 8 de CLAUDE.md); solo se editan descripciones y alias.

## 3. tarifas_repartidor (D-20)

- Tabla nueva con: `id`, `repartidor_id` (referencia a repartidores), `municipio_codigo` (nulo, referencia a
  municipios; nulo significa «todos los municipios»), `valor numeric(12,2)`, `vigente_desde date not null` y
  `vigente_hasta date` (nulo mientras esté vigente).
- RLS para personal interno (`app.es_interno()`), con las convenciones de la skill `supabase-convenciones`.
- Default adoptado (L-03): la misma tarifa para todas las cuentas, por lo que la tabla arranca sin `cuenta_id`. Si
  LUCG confirma que cambia por cuenta, la tabla lleva `cuenta_id` y su RLS (regla 1 de CLAUDE.md).
- Default adoptado (L-01, L-02): una tarifa por repartidor, editable; cada fila tiene inicio y fin de vigencia y un
  cambio no afecta lo ya liquidado.
- Mantener `repartidores.tarifa_por_entrega` durante un ciclo de migraciones: agregar la tabla y migrar datos antes de
  quitar la columna.

## 4. Claves nuevas de contratos.reglas

Claves propuestas dentro del jsonb `contratos.reglas` (caben sin cambio de esquema):

| Clave | Valores | Decisión |
|---|---|---|
| `intentos_ventana_dias` | entero (defecto 3) | D-16 |
| `plazo_corte` | `"fin_de_dia"` o `"horas"` | D-12 |
| `multa` | `{tipo, valor}`; tipo FIJO_POR_ENVIO, FIJO_POR_DIA o PORCENTAJE_FLETE; ambos nulos hasta que haya contrato | D-14 |
| `riesgo_perdido_dias` | entero o nulo | D-15 |
| `semaforo_amarillo_horas` | entero (defecto 24) | alertas de plazo |

- Actualizar el default de la columna `contratos.reglas` con: `intentos_max` 3, `intentos_ventana_dias` 3,
  `plazo_corte` `"fin_de_dia"`, `multa` con tipo y valor nulos, `riesgo_perdido_dias` nulo y
  `semaforo_amarillo_horas` 24.
- Sin valor de multa cargado no se calcula multa estimada (D-14).

## 4b. Motivos de bloqueo

Default adoptado (B-04): `BLOQUEADO_BODEGA` lleva un motivo tomado de un catálogo nuevo `motivos_bloqueo` (código estable,
descripción editable); 1.1 define la tabla y sus valores iniciales con bodega. Lo libera el coordinador.

## 5. Catálogos en bases alojadas

Hallazgo verificado: `.github/workflows/migrate.yml` aplica migraciones «sin seed» (el seed lleva la contraseña local de
`lucg_api`). Por tanto dev y prod no tienen municipios, zonas, causas, receptores ni conceptos: los cambios de
`supabase/seed.sql` de 0.2 solo llegan a local y CI.

1.1 debe elegir entre:

- (a) una migración de datos idempotente de catálogos, con `insert ... on conflict (codigo) do nothing` y actualización
  de nombres donde corresponda;
- (b) un seed de catálogos separado, sin la contraseña local.

Recomendación: (a), porque las migraciones son la única vía a bases alojadas. Si 1.1 la adopta, escribe el ADR-010 el
mismo día (CLAUDE.md, decisiones de arquitectura). La cuenta IMILE y su contrato en dev y prod los cargan 1.4/1.5 desde
la consola con datos reales (D-22); el contrato del seed es ficticio y solo local.

## 6. Enums

- `app.estado_operativo` no cambia: la lista cerrada de 21 estados se firma en 0.2 y H5 no exige migración de enum
  (D-11).
- `app.tipo_evento` no cambia, salvo que LUCG confirme que se puede pedir recogida de una guía ya creada
  (`transiciones.md`). En ese caso 1.1 agrega un evento para pasar de GUIA_CREADA a PENDIENTE_RECOGIDA.

## 7. Matriz de transiciones

`apps/api/app/modules/envios/estados.py` se genera o se escribe a partir de `docs/dominio/transiciones.md` firmada. Los
comodines `* no terminal` y `*` se expanden con la lista de estados terminales de `estados.md`. Solo
`modules/envios` escribe eventos (regla 3).

## 8. Lo que no entra

- Carga de datos reales (repartidores, tarifas, equivalencias confirmadas): fases 1.4/1.5 desde la consola.
- Calendario de festivos de Colombia: solo si el contrato IMILE resulta en días hábiles (idea diferida).
