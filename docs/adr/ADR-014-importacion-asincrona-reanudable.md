# ADR-014: Importación de conectores asíncrona, por fila y reanudable
**Estado:** Aceptada · **Fecha:** 2026-12-04 · **Deciden:** desarrollador principal (en nombre de LUCG)

## Contexto
- Los archivos de IMILE traen de cientos a miles de filas (el mes real ronda 1.600); cada fila es un evento que pasa
  por `registrar_evento` (unos 13 viajes a la base).
- `app.eventos` es inmutable (regla 2, ADR-004): lo que entra no se borra, y un error a mitad de archivo no se puede
  «deshacer» con un rollback de todo el archivo sin perder lo que ya estaba bien.
- D-05 de 1.2: una fila mala no tumba la importación; se reporta con su número y motivo y las demás entran.
- La API no debe quedarse esperando el archivo completo, y una caída del worker o de la base no puede duplicar
  eventos ni culpar a las filas.

## Decisión
- **Original primero.** El archivo se guarda en el bucket privado `importaciones` (regla 6) en
  `imile/{fecha Bogotá}/{sha256}.xlsx`, ruta armada por el servidor; después se registra la importación PENDIENTE.
  El worker verifica el sha256 de lo descargado y marca FALLIDA si no coincide.
- **Identidad por fila.** Cada fila tiene un id de evento UUID v5 determinista
  (`uuid5(NAMESPACE_EVENTOS_IMILE, "{cuenta_id}|{tipo}|{guía}|{hora UTC}")`, D-11, namespace fijado en el plan 03):
  reimportar da `repetida`, nunca un duplicado (R22).
- **Una transacción por fila.** `registrar_evento` y el INSERT en `app.importacion_filas` van en la misma transacción
  y se confirman juntos; el contexto RLS (`app.set_contexto`) se fija al comienzo de cada una.
- **Reanudable.** `unique (importacion_id, fila)`: el job salta las filas ya escritas, así que reintentarlo o
  procesar dos veces la misma importación no duplica nada. Una importación terminada no se vuelve a procesar.
- **Encolar después del commit** con `defer_async` y `lock` + `queueing_lock` = `importacion:{id}` (AlreadyEnqueued se
  ignora). No se inserta en `procrastinate_jobs` dentro de la transacción de la importación: acoplaría el código al
  esquema interno de procrastinate. Si el proceso cae entre el commit y el encolado, la importación queda PENDIENTE
  y el reenvío idempotente (misma `Idempotency-Key`) la encola.
- **Errores.** Los de infraestructura (base caída: `OperationalError` o conexión invalidada; Storage no disponible o
  sin configurar) se propagan para que el job reintente, sin escribir la fila. Los del archivo completo (original
  ausente, sha256 distinto, ilegible, otro tipo) dejan la importación FALLIDA con un código. Los de una fila
  (formato, reglas de dominio) quedan como `error` con un motivo sin valores; uno inesperado queda como
  `ERROR_INESPERADO` y va a Sentry solo con el tipo de excepción, la importación y la fila (sin `capture_exception`,
  cuyos frames llevarían datos personales).
- **Contadores = agregado** de `importacion_filas` al cerrar; no se mantienen contadores incrementales.
- El patrón vale para los conectores futuros: solo cambian la lectura, la normalización y el payload.

## Consecuencias
+ Una caída a mitad de archivo se recupera reintentando el job, sin duplicar eventos ni marcar filas buenas como error.
+ El reporte por fila es exacto y persiste (D-07): creada, aplicada, repetida, conflicto o error, con marcas.
+ El endpoint responde 202 de inmediato; el CLI y el worker usan el mismo servicio (D-02).
− Los contadores de la importación solo se actualizan al terminar; a medio camino hay que contar las filas.
− Un commit por fila es más lento que un lote; para el volumen de IMILE (miles de filas al mes) es aceptable.
− Si el archivo del mes trae otra `Delivered time` que el del día para la misma guía, el id cambia y aparece un
  conflicto en lugar de `repetida` (Pitfall 4 de 1.2): se mide con el mes real y se reporta en la verificación.
