# ADR-015: Derivados persistidos recalculables, reconciliados por huella
**Estado:** Aceptada · **Fecha:** 2026-12-05 · **Deciden:** desarrollador principal (en nombre de LUCG)

## Contexto
- Los hallazgos de calidad de IMILE (R25) no son hechos del envío. Son una lectura configurable de los eventos
  `IMILE_ENTREGA`: el mismo evento da o no un hallazgo según los umbrales del contrato (D-12).
- ADR-011 reserva la proyección (`envios`, marcas) a `registrar_evento`. Un hallazgo no puede ser un evento
  (regla 2: `app.eventos` es inmutable y las correcciones son `CORRECCION`) ni un campo de la proyección.
- D-11 de 1.3: los hallazgos van en una tabla derivada que se puede recalcular, con `cuenta_id` y RLS (regla 1).
  D-14: en 1.3 solo se detecta y se lista; no hay revisión ni descarte.
- Los umbrales pueden cambiar por SQL o por migración antes de que exista la edición de contratos (2.1). Un
  encolado puede perderse si el proceso cae justo después de la importación. Llegan entregas nuevas a días ya
  calculados.
- D-01 y D-18: pendientes, vencimientos y multa se calculan al momento contra la hora actual y no tienen histórico.

## Decisión
1. **Tabla derivada por (cuenta, día de Bogotá).** `app.hallazgos_calidad` se reemplaza completa en cada
   recalculo de un (cuenta, día): se borra y se inserta en una sola transacción bajo
   `pg_advisory_xact_lock(hashtextextended('calidad:{cuenta}:{día}', 0))`. Nunca se edita a mano. Recalcular no
   escribe eventos ni marcas (regla 3).
2. **Registro de cálculo con huella y marca de agua.** `app.calculos_calidad` (uno por cuenta y día) guarda la huella
   sha256 de los umbrales efectivos, el número de hallazgos, la hora del cálculo y la marca de agua de los eventos que
   leyó: `entregas` (IMILE_ENTREGA sin conflicto del día), `llegadas` (IMILE_LLEGADA sin conflicto de esos envíos) y
   `marca_eventos` (la mayor `hora_servidor` entre todos ellos). La marca sale de la misma sentencia que las
   entregas evaluadas (misma instantánea). Como `app.eventos` nunca se borra, (entregas, llegadas) solo crece: si no
   cambia, el resultado del día tampoco. Los conteos son la comparación exacta; `marca_eventos` acota la búsqueda.
   No basta comparar solo `marca_eventos`: `hora_servidor` es el inicio de la transacción que insertó el evento
   (`now()`), no su commit, y una importación larga puede confirmar eventos «más viejos» que una marca ya registrada.
3. **Tres disparadores, el mismo servicio (`recalcular_dia`):**
   - **Encadenado al final de la importación.** El worker (`procesar_importacion_imile`), tras COMPLETADA o
     COMPLETADA_CON_ERRORES, de llegada o de entregas, encola un `recalcular_calidad_imile` por cada día afectado,
     con `lock` y `queueing_lock` = `calidad:{cuenta}:{día}` (encolar dos veces deja un solo job). Un fallo al
     encolar no cambia el resultado de la importación; va a Sentry solo con el nombre del tipo de error. El CLI
     de importación recalcula en el acto (D-02 de 1.2).
   - **Periódico `revisar_calidad`** cada 15 minutos. Compara la huella y la marca de agua de cada día con lo
     registrado y encola los días sin cálculo o desactualizados. Así repara un cambio de umbral por SQL, un encolado
     perdido (de entregas o de llegadas: una llegada tardía cambia MUNICIPIO_DISTINTO sin cambiar las entregas del
     día) y entregas nuevas, sin intervención. No recorre toda la historia cada vez: de cada cuenta solo mira los
     eventos (entregas, y llegadas con las entregas de su envío) con `hora_servidor` desde su `marca_eventos` más
     reciente menos un margen de 6 h (`MARGEN_REVISION`: cubre la transacción larga, la cadencia y la cola), con los
     índices de 0001 `(cuenta_id, tipo, hora_servidor)` y `(envio_id, hora_servidor)`. Una cuenta sin cálculos se
     mira completa; una cuyos umbrales cambiaron (alguna huella registrada distinta de la actual), todos sus días.
   - **A mano:** `just recalcular-calidad <cuenta> [--desde --hasta]`, en el acto y sin encolar.
4. **No se encola desde un disparador SQL.** Hacerlo acoplaría el esquema de negocio a las funciones internas de
   procrastinate (`procrastinate_defer_jobs_v2`). ADR-014 aplica la misma regla a las importaciones.
5. **Ubicación y ADR-006, sin excepciones.** El seguimiento (pendientes, vencimientos, multa) vive en
   `app/modules/envios`. La calidad vive en `app/modules/conectores/imile`. Lee envíos y eventos solo por funciones
   tipadas de `envios.consulta` (`entregas_imile_del_dia`, `marca_de`, `marcas_por_dia`, `dias_imile_desde`,
   `dias_de_entrega`, `entregas_por_dia`, `guias_aliado`) y el contrato por `envios.servicio.contrato_vigente`. Escribe solo
   sus dos tablas. Aplican los umbrales de cobertura del 90 % que ya existen para `envios` y para el conector.
6. **Pendientes y vencimientos no se persisten.** Se calculan al momento con `ahora` inyectado (D-01, D-18). Solo
   se persiste lo que es caro de calcular y depende de umbrales configurables.

## Consecuencias
+ Los hallazgos siempre se pueden recalcular desde los eventos: borrarlos y volver a correr el cálculo da lo mismo.
+ Un cambio de umbral surte efecto sin despliegue: el periódico lo detecta por la huella.
+ El sistema tolera encolados perdidos y caídas del worker: el siguiente ciclo del periódico repara el día.
+ El patrón vale para futuros derivados configurables (por ejemplo, el semáforo de 4.3): tabla por clave natural,
  registro con huella y los mismos tres disparadores.
− Tras cambiar umbrales por SQL puede haber hasta 15 minutos de retraso (más la cola).
+ Una llegada tardía cuyo encolado se pierde cambia la marca de agua del día y el periódico la repara.
− Un día sin calcular cuyos eventos queden más de 6 h por detrás de la marca más reciente de su cuenta (p. ej. su
  recalculo falló del todo mientras otro día posterior sí se calculó y el periódico no corrió en ese lapso) queda
  fuera de la ventana. Lo repara un cambio de umbrales o `just recalcular-calidad`.
− MISMO_PUNTO es O(n²) por grupo (DA y día). Con el volumen de IMILE (decenas de entregas por DA y día) es
  aceptable, y se vigila si crece.

## Enmienda (2026-12-26, fase 4.3, ADR-037)
El semáforo de 4.3 **no** es un derivado guardado, aunque «Consecuencias» lo nombre como ejemplo del patrón. Depende de la
hora actual y del contrato, así que se calcula en vivo, como pendientes y vencimientos (decisión 6).
