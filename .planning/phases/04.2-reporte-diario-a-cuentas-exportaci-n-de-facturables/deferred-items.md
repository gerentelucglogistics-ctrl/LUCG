# Fase 4.2: hallazgos fuera del plan, sin arreglar

## Pruebas de la API (orquestador, olas 1 a 4)

- **`grant lucg_api to postgres` en cada prueba.** Lo ejecutan `tests/conftest.py`, `test_rls.py`, `test_rls_completa.py`,
  `test_proyeccion_protegida.py`, `test_migracion_0007.py` y `test_migracion_0008.py`. Toma un bloqueo de todo el servidor
  hasta el rollback: dos procesos de pytest a la vez se esperan entre sí. En una medición de tres grupos, evitarlo bajó el
  tiempo de 38 a 21 s. Arreglo posible: darlo una vez por sesión y omitirlo si ya está. En serie, como en CI, no espera.
- **Pruebas que cuentan tablas enteras.** Fallan si otro proceso confirma datos a la vez: `test_exhaustivo_db_*`,
  `hojas_ruta/test_hojas.py`, `liquidacion/test_cli_liquidacion.py` y otras. En serie pasan. Impide usar `pytest-xdist` sin
  cambiarlas.
- **`tests/liquidacion/test_generacion.py::test_pendientes_sin_repartidores`** falla con los repartidores e2e que quedan en la
  base local. Ya estaba en `deferred-items.md` de 3.5.2; lo resuelve `just db-reset`.

## Revisión de la consola

- **IN-05:** «Estado que se factura» del contrato muestra el código (`ENTREGADO`) y no el nombre. Es anterior a la fase; pide
  que la API mande código y nombre, como con los receptores.
- **Descargas en Safari:** `Acta.tsx`, `LoteCerrado.tsx`, `Envio.tsx` y `Conteo.tsx` abren la URL firmada después de esperar a
  la API y Safari puede bloquear la pestaña. En esta fase solo se corrige `ReporteDiario.tsx`.

## Plan 13

- **El Excel guardado de un reporte no se puede regenerar.** Si se altera o se pierde en Storage, su sha256 ya está fijado y la
  base no deja cambiarlo: el correo alterado queda FALLIDA con `INTEGRIDAD_REPORTE` y reenviar da lo mismo. El contenido
  sigue congelado en la base. Nada en el código reescribe ni borra ese archivo, así que es poco probable.

## Revisión del código (WR-02)

- **El conector IMILE acepta cualquier año.** `conectores/imile/normalizacion.hora_bogota_a_utc` valida el formato y no el
  rango: 2002 en vez de 2026, o una celda que Excel lee como 1900, quedan guardados en un evento inmutable. Los facturables ya
  no se bloquean (van a «Por revisar»), pero una fecha futura deja el envío como pendiente en el reporte diario hasta ese día.
  Arreglo posible: rechazar la fila con `ErrorFila` si la hora está fuera de un rango razonable. Es un cambio del conector, con
  sus fixtures.

## Fase nueva propuesta, sin crear (D-18)

- **WhatsApp por enlace del reporte diario.** Cierra la parte de R52 que corresponde a H4. Hoy el reporte solo sale por correo.

## Pruebas y operación

- **Ningún e2e confirma una lista de facturables con éxito:** solo se puede confirmar un mes terminado, y las cuentas de prueba
  nacen el mismo día. Está probado en la API y en la consola por separado.
- **El contrato de API en dev tardó 192 s de los 240 permitidos** en el ciclo 1. Al agregar rutas puede no alcanzar.
- **Sentry de LUCG no es accesible desde la sesión del agente:** los errores nuevos de `web` en dev no se comprobaron.
