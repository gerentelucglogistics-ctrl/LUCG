# ADR-012: `app.tarifas_repartidor` sin `cuenta_id` (excepción a la regla 1)
**Estado:** Aceptada · **Fecha:** 2026-12-04 · **Deciden:** desarrollador principal (en nombre de LUCG)

## Contexto
- La regla 1 de CLAUDE.md pide que toda tabla de negocio lleve `cuenta_id` y RLS.
- La migración `0004_modelo` (fase 1.1) crea `app.tarifas_repartidor`: el valor por entrega de cada repartidor, con
  vigencia, para la liquidación. `especificacion-migracion-1.1.md` §3 la define sin `cuenta_id` por el default L-03
  (`docs/dominio/riesgos-abiertos.md`): la misma tarifa para todas las cuentas, por confirmar con LUCG.
- La tarifa es un dato de LUCG con su repartidor, no de una cuenta cliente: ninguna cuenta debe verla ni editarla.
- El code-review de la ola 2 de 1.1 señaló la tabla como incumplimiento de la regla 1.

## Decisión
- `app.tarifas_repartidor` queda sin `cuenta_id`, con RLS solo para personal interno (`interno_todo`, `app.es_interno()`),
  igual que `app.repartidores`.
- Es una excepción acotada a tablas internas de LUCG que no pertenecen a una cuenta; no se extiende a tablas que
  guarden datos de envíos, clientes o evidencias.
- Si LUCG confirma que la tarifa cambia por cuenta (L-03 se cierra en contra), una migración nueva agrega
  `cuenta_id` (nulo = todas las cuentas) y su política, sin editar 0004.

## Consecuencias
+ La liquidación tiene una sola fuente de tarifas por repartidor y vigencia, invisible para las cuentas.
+ La RLS sigue activa: un usuario de cuenta no ve la tabla.
− Si L-03 cambia, hace falta una migración y ajustar la consulta de liquidación para elegir la tarifa por cuenta.
