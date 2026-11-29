# Cuestionario — Bodega

Formato y política de datos: ver `guia.md`. Sin nombres ni montos.

### B-01 — Clasificación

**Pregunta:** ¿La clasificación es un paso separado de la recepción?
**Propuesta por defecto:** Sí, pero como evento CLASIFICADO que asigna zona; no es un estado (D-07).
**Decide:** estados.md#clasificacion
**Respuesta:**

### B-02 — Subzonas

**Pregunta:** ¿Cómo subdividen hoy cada municipio (barrios, rutas)?
**Propuesta por defecto:** Una zona por municipio (D-19); las subdivisiones se agregan después como catálogo.
**Decide:** catalogos.md#zonas
**Respuesta:**

### B-03 — Diferencias de recepción

**Pregunta:** ¿Qué hacen cuando llega más o menos de lo anunciado? ¿Se puede aceptar la diferencia y seguir?
**Propuesta por defecto:** El envío queda CON_DIFERENCIA_RECEPCION y bodega puede aceptarlo y seguir, con evento.
**Decide:** transiciones.md#con-diferencia-recepcion
**Respuesta:**

### B-04 — Retenidos

**Pregunta:** ¿Por qué motivos se retiene un envío en bodega y quién lo libera?
**Propuesta por defecto:** BLOQUEADO_BODEGA con motivo en catálogo; lo libera el coordinador.
**Decide:** transiciones.md#bloqueado-bodega
**Respuesta:**

### B-05 — Dañados

**Pregunta:** ¿Un bulto dañado se imputa a LUCG o puede venir dañado del aliado?
**Propuesta por defecto:** El evento DANO lleva origen (aliado, LUCG, tercero) y se decide caso a caso.
**Decide:** catalogos.md#origen-dano
**Respuesta:**

### B-06 — Devoluciones

**Pregunta:** ¿Cómo arman el lote de devolución al remitente?
**Propuesta por defecto:** Se agrupan por remitente en un LOTE_DEVOLUCION que bodega cierra y despacha.
**Decide:** transiciones.md#lote-devolucion
**Respuesta:**

### B-07 — Recepción IMILE

**Pregunta:** ¿Quién escanea en la app de IMILE (columna Operator) y en qué horario?
**Propuesta por defecto:** Un operador de bodega por turno; el horario se anota como dato de operación.
**Decide:** reglas-imile.md#recepcion
**Respuesta:**
