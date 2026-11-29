# Cuestionario — Liquidación

Formato y política de datos: ver `guia.md`. Los valores (tarifas, multas) van a la carpeta privada; aquí solo se
decide la regla.

### L-01 — Tarifa del repartidor

**Pregunta:** ¿La tarifa es por repartidor, igual para todos o por municipio? (los valores van a la carpeta
privada) (D-20).
**Propuesta por defecto:** Una tarifa por repartidor, editable.
**Decide:** catalogos.md#repartidores-equivalencias-y-tarifas
**Respuesta:**

### L-02 — Vigencia

**Pregunta:** ¿Desde qué fecha rige cada tarifa y cada cuánto cambia? (D-20).
**Propuesta por defecto:** Cada tarifa tiene fecha de inicio y fin; el cambio no afecta lo ya liquidado.
**Decide:** catalogos.md#repartidores-equivalencias-y-tarifas
**Respuesta:**

### L-03 — Tarifa por cuenta

**Pregunta:** ¿Cambia la tarifa si el envío es de IMILE o de otra cuenta?
**Propuesta por defecto:** La misma tarifa para todas las cuentas hasta que se diga lo contrario.
**Decide:** catalogos.md#repartidores-equivalencias-y-tarifas
**Respuesta:**

### L-04 — Pago por intento fallido

**Pregunta:** ¿Se paga algo al repartidor por intento fallido?
**Propuesta por defecto:** No se paga; el concepto INTENTO existe en el catálogo pero con tarifa cero.
**Decide:** catalogos.md#conceptos_cargo
**Respuesta:**

### L-05 — Descuento por faltante

**Pregunta:** ¿Se descuenta al repartidor un faltante y cómo?
**Propuesta por defecto:** DESCUENTO_FALTANTE aplicado solo si gerencia lo aprueba caso a caso.
**Decide:** catalogos.md#conceptos_cargo
**Respuesta:**

### L-06 — Multas IMILE

**Pregunta:** ¿Cómo se reparten internamente las multas por retraso y los perdidos?
**Propuesta por defecto:** MULTA_RETRASO y PERDIDO se registran como conceptos, sin reparto automático.
**Decide:** reglas-imile.md#multa
**Respuesta:**

### L-07 — Novedad imputable

**Pregunta:** ¿Qué reporte necesitan para discutir multas con IMILE cuando la novedad es imputable a otro (D-17)?
**Propuesta por defecto:** Lista de envíos vencidos con su novedad, origen y evidencia.
**Decide:** reglas-imile.md#novedad-y-plazo
**Respuesta:**
