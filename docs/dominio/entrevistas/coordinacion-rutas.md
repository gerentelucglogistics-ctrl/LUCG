# Cuestionario — Coordinación de rutas

Formato y política de datos: ver `guia.md`. Sin nombres ni montos.

### C-01 — Lista de repartidores

**Pregunta:** Los 18 repartidores, con el nombre exacto que usan en IMILE. La lista va a la carpeta privada, en un
CSV con una columna `nombre`; nunca en el repo ni al agente (D-21).
**Propuesta por defecto:** CSV privado con una columna `nombre`; el script de importación lo lee desde la ruta que
indique el desarrollador.
**Decide:** especificacion-migracion-1.1.md#repartidores
**Respuesta:**

### C-02 — Variantes de nombre

**Pregunta:** ¿Un repartidor aparece con varios nombres en IMILE?
**Propuesta por defecto:** Un solo nombre por repartidor; las variantes se registran como alias en el CSV privado
(D-21, regla 5).
**Decide:** catalogos.md#alias-repartidor
**Respuesta:**

### C-03 — Reprogramado vs pendiente de reintento

**Pregunta:** ¿Cuándo se dice uno y cuándo el otro?
**Propuesta por defecto:** Con fecha acordada, «Pendiente de reintento»; sin fecha, «Reprogramado» (D-08).
**Decide:** estados.md#reprogramado
**Respuesta:**

### C-04 — Intentos en cuentas propias

**Pregunta:** ¿Son 3 intentos en 3 días para las cuentas propias?
**Propuesta por defecto:** Sí, igual que IMILE (D-16).
**Decide:** reglas-imile.md#intentos
**Respuesta:**

### C-05 — Categorías de novedad

**Pregunta:** Revisar la categoría y el origen de las 9 causas de novedad.
**Propuesta por defecto:** Las categorías y orígenes del borrador (D-18).
**Decide:** catalogos.md#causas-novedad
**Respuesta:**

### C-06 — Decisiones del coordinador ante una novedad

**Pregunta:** ¿Qué puede decidir el coordinador ante una novedad: reasignar, reprogramar, devolver a bodega, iniciar
la devolución?
**Propuesta por defecto:** Las cuatro decisiones, cada una como evento propio.
**Decide:** transiciones.md#decisiones-novedad
**Respuesta:**

### C-07 — Reintento en la misma salida

**Pregunta:** ¿El repartidor puede volver a intentar el mismo día sin pasar por bodega?
**Propuesta por defecto:** Sí, dentro de la misma salida, con un nuevo intento registrado.
**Decide:** transiciones.md#reintento-misma-salida
**Respuesta:**

### C-08 — Faltantes

**Pregunta:** ¿Qué pasa si un bulto no aparece al cerrar la ruta y luego aparece?
**Propuesta por defecto:** Queda en FALTANTE; si aparece, un evento lo regresa a bodega.
**Decide:** transiciones.md#faltante
**Respuesta:**

### C-09 — Transferencias entre repartidores

**Pregunta:** ¿Las transferencias entre repartidores se hacen en la calle?
**Propuesta por defecto:** Sí; TRANSFERENCIA exige red y escaneo de ambos.
**Decide:** transiciones.md#transferencia
**Respuesta:**

### C-10 — Receptores

**Pregunta:** ¿Quiénes pueden recibir en nombre del destinatario (portería, vecino, familiar)? ¿Qué alias usa IMILE
en Signer Relationship?
**Propuesta por defecto:** Catálogo `tipos_receptor` con los alias de Signer Relationship que traiga IMILE.
**Decide:** catalogos.md#tipos-receptor
**Respuesta:**
