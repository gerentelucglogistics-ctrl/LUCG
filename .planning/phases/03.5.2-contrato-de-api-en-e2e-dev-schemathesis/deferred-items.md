# Pendientes fuera de alcance — fase 3.5.2

- **Un ítem inválido de `/sync/eventos` hace fallar el lote entero** y el teléfono reintenta sin fin. Pasa con un ítem con
  un carácter NUL (antes 500, ahora 422 `TEXTO_INVALIDO`), con un sustituto suelto (422 antes y ahora) o con una hora que no
  cabe en UTC o en Bogotá (ahora 422; antes se aceptaba y dejaba un evento ilegible). El driver deja el lote en pendiente
  (`apps/driver/src/cola/sync.ts`). La solución es rechazar solo ese ítem en `_procesar`
  (`apps/api/app/modules/sync/servicio.py`).
  - Por qué queda fuera: Schemathesis no llega a esa lógica (403 sin teléfono registrado) y no es un hallazgo de D-06.
  - Qué cambia en esta fase: con el NUL la cola se traba igual que antes, pero el 500 llegaba solo a Sentry y el 422 no. Por
    eso el manejador de `apps/api/app/core/errors.py` manda un aviso `sync: lote rechazado <código>`, sin nada de lo enviado.
  - Exige un texto o una hora que la app no produce. Se propone como fase nueva del ROADMAP al cerrar (plan 07).
- **`tests/liquidacion/test_generacion.py::test_pendientes_sin_repartidores` falla con datos e2e en la base local** (previo
  al plan 02): exige cero repartidores activos y había dos «E2E repartidor» confirmados el 2026-12-23 22:21 UTC. Con una base
  recién creada (`just db-reset`) no debería pasar; no se comprobó.
  - Plan 04: comprobado, con la base recién creada pasa.
- **`tests/recepcion/test_aceptacion.py::test_sin_notificacion_enviada_nunca_se_acepta` falla con datos en la base local**
  (plan 04, sobre la base cargada con `pnpm e2e` y con filas modificadas por una corrida del contrato). Con la base recién
  creada pasa. No se investigó de qué filas depende.
- **Filas ya guardadas con una hora extrema:** antes de este arreglo, `/sync/eventos` y la objeción de un acta podían
  guardarla. En dev no hay ninguna (2026-12-24, solo lectura: 3491 eventos, 18 actas y 0 aceptaciones). En prod no se revisó.
