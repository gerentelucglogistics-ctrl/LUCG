# Cuestionario — Gerencia y contrato IMILE

Formato: cada pregunta trae la propuesta por defecto y el punto de `docs/dominio/` que cambia. La respuesta se
anota aparte o aquí, sin nombres ni montos (ver `guia.md`, «Qué va a la carpeta privada»).

### G-01 — Contrato IMILE

**Pregunta:** ¿Pueden compartir el contrato con IMILE o el anexo de niveles de servicio? Se guarda en la carpeta
privada; de él salen multas, valor por perdido, plazo, intentos y qué exportaciones entrega IMILE (fallidos y
devoluciones).
**Propuesta por defecto:** El desarrollador lo recibe y lo guarda en la carpeta privada; al agente solo llegan las
decisiones (tipo de multa, plazo, intentos) sin montos.
**Decide:** reglas-imile.md#fuentes
**Respuesta:**

### G-02 — Plazo de entrega

**Pregunta:** ¿El plazo son 2 días calendario o hábiles? ¿Vence al final del día (23:59 Bogotá) o a las 48 h exactas?
**Propuesta por defecto:** 2 días calendario, vence al final del día (`plazo_dias` 2, `plazo_habiles` false,
`plazo_corte` "fin_de_dia").
**Decide:** reglas-imile.md#plazo
**Respuesta:**

### G-03 — Tipo de multa

**Pregunta:** ¿La multa es fija por envío vencido, fija por día de retraso o un porcentaje del flete? (solo el
tipo; el valor va a la carpeta privada).
**Propuesta por defecto:** FIJO_POR_ENVIO.
**Decide:** reglas-imile.md#multas
**Respuesta:**

### G-04 — Perdidos

**Pregunta:** ¿Cómo avisa IMILE un perdido (reclamo, descuento en la liquidación)? ¿Cuántos días sin cierre deben
disparar «riesgo de perdido»?
**Propuesta por defecto:** El aviso llega por reclamo o descuento; `riesgo_perdido_dias` queda en null (sin alerta)
hasta que gerencia dé el número.
**Decide:** reglas-imile.md#perdidos
**Respuesta:**

### G-05 — Intentos de IMILE

**Pregunta:** ¿IMILE da 3 intentos de entrega en 3 días?
**Propuesta por defecto:** `intentos_max` 3, `intentos_ventana_dias` 3.
**Decide:** reglas-imile.md#intentos
**Respuesta:**

### G-06 — Exportaciones de IMILE

**Pregunta:** ¿IMILE puede exportar salida a ruta, fallidos y devoluciones? ¿Llegan por correo automático o por API?
**Propuesta por defecto:** Solo llegada y entregas por Excel manual (lo que ya se sabe); salida a ruta, fallidos y
devoluciones se anotan como riesgo abierto.
**Decide:** riesgos-abiertos.md#exportaciones-imile
**Respuesta:**

### G-07 — Novedad y plazo

**Pregunta:** ¿IMILE acepta descontar multas cuando la novedad es imputable al destinatario o al remitente?
**Propuesta por defecto:** Sí; la multa no aplica si la novedad es imputable al destinatario o al remitente.
**Decide:** reglas-imile.md#novedad-y-plazo
**Respuesta:**

### G-08 — Nombres de estados

**Pregunta:** Revisar la columna «nombre» de estados.md, en especial los 8 estados propuestos. ¿Los nombres son los
que usan en la operación?
**Propuesta por defecto:** Se conservan los nombres del borrador.
**Decide:** estados.md#nombres
**Respuesta:**

### G-09 — Hito por estado

**Pregunta:** Confirmar en qué hito del proyecto se usa cada estado.
**Propuesta por defecto:** El hito que figura en la columna «hito» del borrador.
**Decide:** estados.md#hito-por-estado
**Respuesta:**

### G-10 — Panel

**Pregunta:** ¿La agrupación de estados del panel refleja lo que gerencia quiere contar?
**Propuesta por defecto:** La agrupación del informe tal como está en el borrador.
**Decide:** estados.md#panel-del-informe
**Respuesta:**

### G-11 — «Debido al cliente» a «Debido al remitente»

**Pregunta:** ¿Se cambia el término «debido al cliente» por «debido al remitente»?
**Propuesta por defecto:** Sí, «Debido al remitente», para no confundir con el destinatario.
**Decide:** catalogos.md#origen-de-novedad
**Respuesta:**

### G-12 — Recogida de una guía ya creada y viaje troncal

**Pregunta:** ¿Qué pasa cuando se recoge una guía que ya existe y cuando el envío hace un viaje troncal entre sedes?
**Propuesta por defecto:** Los casos del borrador de transiciones.md, sin estados nuevos.
**Decide:** transiciones.md#recogida-y-troncal
**Respuesta:**

### G-13 — Entrega a otra transportadora fuera de cobertura

**Pregunta:** ¿Entregan envíos a otra transportadora cuando el destino queda fuera de cobertura? ¿Cómo se cierra?
**Propuesta por defecto:** Se cierra como entregado a tercero con el evento y la guía de la otra transportadora.
**Decide:** transiciones.md#fuera-de-cobertura
**Respuesta:**

### G-14 — Casos de borde del conector

**Pregunta:** ¿Cómo se tratan una entrega repetida, una entrega sobre un envío siniestrado y un reingreso?
**Propuesta por defecto:** Las reglas del borrador: la entrega repetida no duplica, la entrega sobre siniestrado se
registra como `CORRECCION`, el reingreso reabre el envío.
**Decide:** transiciones.md#casos-de-borde-del-conector
**Respuesta:**

### G-15 — Semáforo

**Pregunta:** ¿Cuántas horas antes del vencimiento se pone el semáforo en amarillo?
**Propuesta por defecto:** 24 horas (`semaforo_amarillo_horas` 24).
**Decide:** reglas-imile.md#semaforo
**Respuesta:**

### G-16 — Orden del proyecto

**Pregunta:** ¿Se confirma el orden: IMILE primero, portal de cuentas en H5 y finanzas en H6?
**Propuesta por defecto:** Sí, ese orden (pregunta abierta de STATE.md).
**Decide:** riesgos-abiertos.md#orden-del-proyecto
**Respuesta:**

### G-17 — Firma del acta

**Pregunta:** ¿Quién firma por LUCG y en qué forma (manuscrita escaneada o firma digital)? Nombre y cargo van solo
en el PDF privado.
**Propuesta por defecto:** El gerente firma, manuscrita y escaneada.
**Decide:** especificacion-migracion-1.1.md#acta
**Respuesta:**
