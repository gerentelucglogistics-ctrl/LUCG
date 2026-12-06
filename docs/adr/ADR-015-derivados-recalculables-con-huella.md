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
2. **Registro de cálculo con huella.** `app.calculos_calidad` (uno por cuenta y día) guarda la huella sha256 de los
   umbrales efectivos, el número de entregas evaluadas, el número de hallazgos y la hora del cálculo.
3. **Tres disparadores, el mismo servicio (`recalcular_dia`):**
   - **Encadenado al final de la importación.** El worker (`procesar_importacion_imile`), tras COMPLETADA o
     COMPLETADA_CON_ERRORES, de llegada o de entregas, encola un `recalcular_calidad_imile` por cada día afectado,
     con `lock` y `queueing_lock` = `calidad:{cuenta}:{día}` (encolar dos veces deja un solo job). Un fallo al
     encolar no cambia el resultado de la importación; va a Sentry solo con el nombre del tipo de error. El CLI
     de importación recalcula en el acto (D-02 de 1.2).
   - **Periódico `revisar_calidad`** cada 15 minutos. Compara la huella y el número de entregas de cada día con
     lo registrado y encola los días sin cálculo o desactualizados. Así repara un cambio de umbral por SQL, un
     encolado perdido y entregas nuevas, sin intervención.
   - **A mano:** `just recalcular-calidad <cuenta> [--desde --hasta]`, en el acto y sin encolar.
4. **No se encola desde un disparador SQL.** Hacerlo acoplaría el esquema de negocio a las funciones internas de
   procrastinate (`procrastinate_defer_jobs_v2`). ADR-014 aplica la misma regla a las importaciones.
5. **Ubicación y ADR-006, sin excepciones.** El seguimiento (pendientes, vencimientos, multa) vive en
   `app/modules/envios`. La calidad vive en `app/modules/conectores/imile`. Lee envíos y eventos solo por funciones
   tipadas de `envios.consulta` (`entregas_imile_del_dia`, `dias_de_entrega`, `entregas_por_dia`,
   `cuentas_con_entregas_imile`, `guias_aliado`) y el contrato por `envios.servicio.contrato_vigente`. Escribe solo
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
− Una llegada tardía que no pase por el encadenado no cambia la huella ni el número de entregas del día. Su
  MUNICIPIO_DISTINTO depende del encadenado o del CLI de recalculo.
− MISMO_PUNTO es O(n²) por grupo (DA y día). Con el volumen de IMILE (decenas de entregas por DA y día) es
  aceptable, y se vigila si crece.
