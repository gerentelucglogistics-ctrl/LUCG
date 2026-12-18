# ADR-032: Entrega propia de LUCG confirmada por IMILE, sin conflicto
**Estado:** Aceptada · **Fecha:** 2026-12-17 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 3.3
(CONTEXT D-21) · Extiende ADR-023 (estado por bulto) y la tabla «Casos de borde del conector» de
`docs/dominio/transiciones.md`; complementa ADR-031 (entrega desde la app) y ADR-018 (cierre de mes IMILE)

## Contexto
- El caso común de 3.3 es un envío IMILE: el repartidor de LUCG lo entrega en la PWA (INTENTO_EXITOSO de USUARIO) y el
  bulto queda ENTREGADO. Después, el archivo de entregas de IMILE trae el mismo envío y el conector registra su
  IMILE_ENTREGA.
- Hoy IMILE_ENTREGA sobre ENTREGADO no tiene fila en la matriz: `derivacion.aplicar` lo registra con
  `MARCA_CONFLICTO` («Entrega de IMILE sobre un envío ya entregado»). Las consultas de seguimiento (`entregado_en`),
  liquidación (`_ENTREGAS_PARA_CARGOS`) y cierre de mes excluyen los eventos en conflicto, así que la entrega **no se
  contaría nunca** y el coordinador vería un conflicto falso por cada entrega IMILE hecha en la app (Pitfall 1 de la
  investigación de 3.3).
- En el orden inverso (archivo primero), el ítem ENTREGA de la PWA cae sobre ENTREGADO y la matriz lo rechaza.

## Decisión
1. **Marca de envío `entregado_por_lucg` (D-21).** La agrega la derivación (`derivacion.aplicar`) cuando un
   INTENTO_EXITOSO de actor USUARIO entra por la matriz y deja un bulto ENTREGADO. **Nunca viene del payload** ni la
   escribe un endpoint (regla 3): sale de los eventos y se recalcula igual.
2. **IMILE_ENTREGA del CONECTOR sobre un bulto ENTREGADO cuyo envío tiene `entregado_por_lucg`:** no cambia el estado
   ni la custodia, **no marca conflicto**, no transita ni factura otra vez. El evento queda registrado como confirmación
   del aliado.
3. **La entrega cuenta una vez:** `_ENTREGAS_PARA_CARGOS`, seguimiento y el cierre IMILE siguen leyendo la
   IMILE_ENTREGA (la del archivo), que ya no está en conflicto; el INTENTO_EXITOSO no genera cargos en 3.3 (ADR-031 §10,
   D-25). Así la liquidación y el cierre del mes cuentan la entrega exactamente una vez.
4. **Orden inverso:** si la IMILE_ENTREGA llegó primero, el ítem ENTREGA de la PWA se rechaza con `YA_ENTREGADO` (texto
   claro para el repartidor: «Este envío ya figura entregado») y nada cambia.
5. **Re-derivación igual por construcción:** la marca depende solo de los eventos guardados y de su orden; re-derivar
   (`custodia-dev comparar`) da el mismo estado, las mismas marcas y los mismos conflictos.
6. **Comprobación previa en dev:** antes del ciclo 1 de la fase se consulta en dev que no haya INTENTO_EXITOSO previos.
7. **Fila nueva en «Casos de borde del conector»** de `docs/dominio/transiciones.md`: Entrega de IMILE sobre una
   entrega hecha en la app de LUCG · IMILE_ENTREGA · ENTREGADO (con `entregado_por_lucg`) · no cambia estado ni marca
   conflicto. Como los demás casos de borde, **no es una fila de la matriz**.

## Enmienda (fase 3.5, ADR-034 §8)
- La marca `entregado_por_lucg` también la pone la derivación en la rama CORRECCION cuando el actor es USUARIO y el
  payload trae `conflicto_id` y `estado_destino = ENTREGADO`: es la entrega hecha sin señal que el coordinador aplica
  desde la bandeja de conflictos. Matiza §1 («la marca sale del tipo y el actor»): aquí sale del tipo, del actor y del
  payload **guardado** del evento, igual de determinista (mismo argumento que `fuera_cobertura`). Sigue sin venir de un
  endpoint ni escribirse a mano (regla 3).
- §5 sigue valiendo: ningún evento anterior a 3.5 tiene `conflicto_id`, así que re-derivar da lo mismo; se comprueba con
  `just custodia-dev comparar` en el cierre de 3.5.
- Así la IMILE_ENTREGA que llegue después en el archivo de IMILE confirma sin conflicto (§2) también para estas
  entregas. Los lectores de entrega (prueba, `entregado_en`, filtro de la prueba de `/envios/{id}`) aceptan la
  CORRECCION de conflicto como la entrega del bulto.

## Alternativas descartadas
- **Dejar el conflicto:** la entrega no se liquidaría ni aparecería en seguimiento y el coordinador resolvería a mano
  cada entrega IMILE hecha en la app.
- **No ofrecer «Entregar» en cuentas con conector:** contradice el caso común de 3.3 (IMILE) y deja la prueba de
  entrega de LUCG fuera de la plataforma.
- **Que el INTENTO_EXITOSO genere el cargo y la IMILE_ENTREGA no:** cambia la fuente de la liquidación IMILE a mitad
  del camino y rompe la paridad del cierre de mes con el archivo del aliado.
- **Fila nueva en la matriz (ENTREGADO · IMILE_ENTREGA):** haría salir un terminal por un evento que no es CORRECCION
  (R14).

## Consecuencias
+ Una entrega IMILE hecha en la app se cuenta una vez y no genera conflictos falsos.
+ La marca permite distinguir en la consola las entregas IMILE hechas por LUCG con prueba propia.
− Un caso de borde más en `derivacion.aplicar`, con su prueba en `test_exhaustivo_*`.
− **Prod tiene 0 INTENTO_EXITOSO por construcción:** antes de 3.3 ninguna puerta podía registrarlos
  (`sync.tipos.MANEJADORES` no tenía el ítem ENTREGA, el conector IMILE solo emite IMILE_ENTREGA y la consola no ofrece
  entrega). Así ningún envío existente gana la marca `entregado_por_lucg` al re-derivar y la re-derivación de prod da
  el mismo resultado; la comprobación en dev solo lo confirma.
