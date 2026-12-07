# ADR-016: Cargos inmutables y cierre de periodo de liquidación
**Estado:** Aceptada · **Fecha:** 2026-12-07 · **Deciden:** desarrollador principal (en nombre de LUCG)

## Contexto
- La fase 1.4 liquida a los repartidores por paquete entregado. Cada entrega de IMILE genera un cargo (D-01, D-02) y
  un cargo mal calculado se corrige con un reverso, nunca editando (D-05).
- Regla 2: `app.eventos` es inmutable y las correcciones son `CORRECCION`. Regla 3: solo `modules/envios` escribe
  eventos (`registrar_evento`). Regla 4: reenviar nunca duplica. Regla 1: toda tabla de negocio lleva `cuenta_id` y
  RLS, salvo la excepción acotada de ADR-012 para las tarifas del repartidor (L-03: el pago al repartidor no depende de
  la cuenta).
- D-03, D-14, D-16 y D-17: el pago es mensual por repartidor sumando cuentas, hay un cierre de periodo que fija lo
  pagado y las entregas tardías de un periodo cerrado caen en el periodo abierto siguiente.

## Decisión
1. **Un cargo es un evento más una fila.** Cada cargo es un evento `CARGO_GENERADO` de `registrar_evento` y una fila de
   `app.cargos` en la misma transacción. El id de la fila es el id del evento (FK a `app.eventos`) y es un UUID v5
   determinista: `NAMESPACE_CARGOS = 179ae4f2-7b08-4121-a125-e76403405e60`,
   `id_cargo = uuid5(ns, "{evento_entrega_id}|{concepto}|{version}")`, `id_reverso = uuid5(ns, "{cargo_id}|REVERSO")`.
   Un reenvío es `duplicado` en `registrar_evento`; un payload distinto con el mismo id lo detecta
   `EventoIdReutilizado`. El índice parcial `cargos_version_unica` cierra el resto.
2. **`app.cargos` es inmutable** (D-01): `revoke update, delete` a `lucg_api` más el trigger `t_cargos_inmutables`
   (cubre también a `postgres` y `service_role`). Lleva `cuenta_id` y solo la política `interno_todo`, sin
   `cuenta_propia`. Está diseñada para 4.x y 6.x: `repartidor_id` queda nulo para cobros a la cuenta; `periodo` es
   `not null` en 1.4 y 4.x decide si lo vuelve nullable.
3. **El reverso es una `CORRECCION` de USUARIO** con rol coordinador o superadministrador, `corrige_evento_id` al
   `CARGO_GENERADO` y `estado_destino` igual al estado actual leído con `FOR UPDATE` (`CorreccionSinPermiso` si el rol no
   alcanza). Por eso los reversos ocurren en la petición de una persona y el job de procrastinate solo crea cargos
   faltantes e informa los «inconsistentes».
4. **Solo los envíos en ENTREGADO generan cargo.** Un cargo activo de un envío que dejó de estar ENTREGADO cuenta como
   inconsistente y lo reversa una persona (D-05).
5. **`app.periodos_liquidacion` es global, sin `cuenta_id`.** Es la segunda excepción acotada a la regla 1 y extiende
   ADR-012: hay un solo pago y un solo exportable mensual por repartidor, sumando cuentas (L-03). RLS `interno_todo`.
6. **Cierre en orden y con huella** (D-16, D-17). Se cierra un periodo solo cuando todos los anteriores con fila están
   cerrados y el mes ya terminó en Bogotá. El bloqueo `liquidacion:periodos` es compartido para generadores y reversos
   y exclusivo para el cierre; el trigger `t_cargos_periodo` es la red. La huella es el sha256 del JSON canónico de
   `[(id, repartidor_id, cantidad, valor)]` ordenado por id. Un periodo cerrado no se reabre ni se borra
   (`t_periodos_cerrado`) y exige `cerrado_en`, `huella` y `totales`. `app.cargos` guarda por separado `fecha_entrega`
   (fecha de Bogotá), `hora_entrega` (UTC), `periodo_entrega` y `periodo`, con `periodo >= periodo_entrega`.
7. **El cierre por CLI exige `--actor <usuario_id>`**, validado contra `app.usuarios` con rol coordinador o
   superadministrador, para que `cerrado_por` y la auditoría siempre tengan responsable (R14). El CLI no reasigna
   equivalencias: cuenta los conflictos y remite a la API.
8. **Exportable de un periodo abierto como BORRADOR**: nombre con `-borrador` y hoja `resumen` con el estado. El que
   se entrega al contador es el del periodo cerrado.
9. **`repartidores.tarifa_por_entrega` se retira en 0008.** Ya cumplió el ciclo «agregar antes de quitar» de 0004 y
   ningún código la lee; la fuente de tarifa es `app.tarifas_repartidor`, ahora con exclusión de solape por
   repartidor, municipio (o general) y vigencia (`btree_gist`, D-04).

## Consecuencias
- La reasignación de equivalencias recalcula cargos de forma síncrona en la petición (supuesto A7, se mide en el plan 05).
- `docs/dominio/transiciones.md` marca `CARGO_GENERADO` con el hito H4; 1.4 lo adelanta a H1 sin tocar el acta firmada
  de 0.2. Se anota aquí y no se modifica el acta.
- Los tipos de documento de `repartidores.tipo_documento` (CC, CE, PPT, PEP, PA, NIT) quedan por confirmar con el
  contador (A1).
- El periodo global se revisa si L-03 cambia (A3).
- Los payloads de `CARGO_GENERADO` no llevan nombres ni documentos: `app.eventos` no se borra.
- Ningún monto vive en este ADR ni en la migración: los valores salen de `app.tarifas_repartidor`.

## Enmienda 1 (code-review de 1.4, 2026-12-06)
- **Orden global de bloqueos.** Toda transacción de liquidación toma los bloqueos en este orden y antes de bloquear
  filas: `liquidacion:periodos` → `liquidacion:tarifas` → `cargos:{cuenta}` (varias cuentas, en orden de
  `cuenta_id`) → filas (`equivalencias_repartidor`, `tarifas_repartidor`, `envios` con `FOR UPDATE`).
  - Generadores y reversos (`tomar_bloqueos`): periodos compartido, tarifas compartido y la cuenta exclusiva,
    antes de leer las tarifas.
  - Cambio de tarifa (`bloquear_tarifas`): periodos compartido y tarifas exclusivo. Espera a los generadores de
    todas las cuentas, no solo a las que ya tenían cargos del repartidor: así ningún generador crea cargos con
    la tarifa vieja que el cambio no vería. No toma `FOR UPDATE` sobre el repartidor (la FK de `app.cargos`
    pide `FOR KEY SHARE` y eso interbloqueaba con un generador que ya tenía su cuenta).
  - Cierre: periodos exclusivo; espera a todos los demás.
- **Un pago por envío** (precisa el punto 4). Se paga el envío entregado, no cada `IMILE_ENTREGA`: si una entrega
  se corrige fuera de ENTREGADO e IMILE la reporta otra vez, el envío tiene dos eventos sin conflicto.
  - Un envío con un cargo activo en cualquiera de sus entregas no genera otro.
  - Sin cargo activo, solo genera la última entrega sin conflicto del envío por (`hora_dispositivo`, id); las
    anteriores quedan «reemplazadas». El id del cargo sigue siendo `uuid5` de (evento de entrega, concepto,
    versión) y regenerar no duplica.
  - Un segundo cargo activo del mismo envío (datos previos a esta enmienda) cuenta como inconsistente.
  - El reverso de una reasignación o de una corrección de tarifa regenera solo si el generador también lo haría
    hoy: entrega sin conflicto, última de su envío y envío en ENTREGADO. Si no, queda solo el reverso.
- **Cierre en orden también sin fila** (precisa el punto 6). Un mes anterior con entregas IMILE y sin fila en
  `app.periodos_liquidacion` (solo pendientes, no liquidables o sin tarifa: la fila nace con el primer cargo)
  cuenta como abierto: hay que cerrarlo antes que los siguientes.
