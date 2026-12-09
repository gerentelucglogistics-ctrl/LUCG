# ADR-023: Estado y custodia por bulto, envío agregado y custodio verificado
**Estado:** Aceptado · enmienda D-06 de 1.1 y aclara ADR-011 · **Fecha:** 2026-12-08 · **Deciden:** desarrollador principal
(en nombre de LUCG)

## Contexto
- D-06 de la fase 1.1 dejó los bultos como copia del envío: la matriz se aplicaba al envío y un evento con `bulto_id`
  respondía 422 `EVENTO_POR_BULTO_NO_SOPORTADO`. Bastó mientras todo era IMILE (un bulto por envío), pero la recepción
  bulto a bulto (2.3), la entrega parcial y el faltante (H3) necesitan saber dónde está cada bulto.
- Hasta 2.2 cualquier usuario interno podía registrar cualquier evento; solo CORRECCION revisaba el rol, y lo leía del
  contexto, no del actor.
- La custodia REPARTIDOR aceptaba un `custodia_id` del payload: un repartidor podía adjudicar el envío a otro sin que
  ese otro lo escaneara. La custodia BODEGA de los eventos del conector quedaba con id nulo.
- La fase 2.2 (CONTEXT D-01..D-20) cierra estos frentes sin agregar estados ni tipos de evento.

## Decisión
1. **Estado por bulto y agregación (D-01..D-05).** La matriz de `docs/dominio/transiciones.md` se aplica a cada bulto
   (`derivacion.aplicar` sigue siendo la transición de una unidad). El estado y la custodia del envío se derivan de sus
   bultos con la tabla de agregación A1-A4 y el orden de flujo de `transiciones.md` (`estados.agregar_estado`,
   `estados.indice_representante`); nunca se escriben aparte. Un evento con `bulto_id` se aplica solo a ese bulto; sin
   `bulto_id`, a todos los bultos que lo admiten, y si ninguno lo admite se rechaza (o, del conector sobre un envío
   existente, queda en conflicto sin cambiar bultos). El conector no marca conflicto si algún bulto admite el evento.
   SINIESTRO y CORRECCION se registran por bulto; el envío queda SINIESTRADO solo por agregación y el cargo PERDIDO
   sigue siendo por envío. RECAUDO_* y CARGO_GENERADO son del envío y no admiten `bulto_id`. La propiedad «proyección
   guardada = derivación» (`derivar_envio`) se exige para cada bulto y para el envío; con un bulto el resultado es
   idéntico al de 1.1.
2. **Permiso por tipo de evento (D-06, D-08, D-09).** Cada tipo de evento de actor USUARIO tiene un permiso en
   `app/core/permisos.py` (ADR-020). `registrar_evento` lo revisa con el actor leído de `app.usuario_sesion`, y cuando
   hay usuario de sesión el actor debe ser ese usuario. Sin permiso → 403 `EVENTO_SIN_PERMISO` (CORRECCION conserva
   `CORRECCION_SIN_PERMISO`). CONECTOR y SISTEMA los controla su propio servicio.
3. **Custodio verificado y el actor es quien recibe (D-11, D-12, A5).** Custodia REPARTIDOR = `usuarios.id` del actor;
   un `custodia_id` del payload distinto del actor → 422 `CUSTODIO_INVALIDO`. Custodia BODEGA = `ubicacion_id`, que
   debe ser una bodega activa del catálogo `app.bodegas`. La función pura fija la identidad; el servicio verifica que
   el custodio exista y esté activo. La fila troncal `GUIA_CREADA · TRANSFERENCIA` deja VEHICULO_TRONCAL sin id.
4. **Responsable del FALTANTE (D-13, A6).** `registrar_evento` guarda el custodio anterior de cada bulto que pasa a
   FALTANTE en `payload._servidor.responsables` (`bulto_id`, `custodia_tipo`, `custodia_id`). La derivación no lo lee.
5. **CORRECCION sin `estado_destino` (A8).** No cambia estado ni custodia (por ejemplo, el reverso de un cargo): queda
   como auditoría. Con `estado_destino` se aplica como la fila `* · CORRECCION` de 1.1 (D-09).
6. **Idempotencia del conector (D-15, Pitfall 5).** El conector fija la bodega principal en sus eventos nuevos. Al
   comparar un reenvío, un `ubicacion_id` guardado nulo de un evento del CONECTOR equivale a la bodega principal; los
   eventos guardados no se editan (regla 2). Al leer, BODEGA con id nulo se presenta como la bodega principal.
7. **Cadena de custodia derivada (D-14).** Se calcula con el fold de `aplicar_envio` sobre los eventos; no hay tabla
   escrita a mano.
8. **Sin endpoints de escritura en 2.2 (D-10).** Servicio, permisos y pruebas quedan listos; cada fase siguiente agrega
   sus endpoints con nombre de negocio, `Idempotency-Key` y `requiere_permiso`.

## Alternativas descartadas
- **`repartidores.id` como custodio:** obliga a resolver el repartidor en la base dentro de la derivación, que dejaría
  de ser pura. El índice único `repartidores_usuario_unico` da la ficha a partir de `usuarios.id`.
- **Columna nueva para el responsable del FALTANTE:** `app.eventos` es inmutable y `_servidor` ya es lo que agrega el
  servidor, fuera de la comparación de idempotencia.
- **Tabla de cadena de custodia escrita a mano:** podría divergir de la proyección; la derivada no.
- **Cadena de custodia en SQL con `lag()`:** duplicaría la matriz en SQL.

## Consecuencias
+ Sin migración de envíos ni bultos: con un bulto la derivación nueva da lo mismo que la de 1.1 (prueba de regresión).
+ La recepción bulto a bulto, la entrega parcial y el faltante solo necesitan endpoints y pantallas.
− Ondas en las pruebas existentes: los actores sintéticos dejan de bastar (permisos y custodios reales).
− INTENTO_PARCIAL sin `bulto_id` lleva todos los bultos que lo admiten a ENTREGADO_PARCIAL; si debe exigir `bulto_id` o
  ceder a INTENTO_EXITOSO por bulto queda abierto para 3.3 «por confirmar: coordinación».
− El orden de flujo y la custodia del bulto representante son propuestas «por confirmar: coordinación».
