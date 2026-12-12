# Fase 3.1: pendientes fuera de alcance

## Plan 03.1-09

- **Prueba intermitente `tests/envios/test_permisos_evento.py::test_permiso_por_tipo_y_rol[DESASIGNADO-administrador]`.**
  Falló una vez en la corrida completa (`uv run pytest -q --cov=app`, 4974 pasaron) y pasó en seis corridas
  seguidas del archivo y del caso. No toca `app/modules/hojas_ruta` (el plan 09 no cambia `envios` ni sus pruebas).
  Sospecha: un dato al azar de las fábricas (p. ej. la placa sintética `Z` + 2 letras + 3 dígitos de
  `tests/fabricas_rutas.py`) que choca de vez en cuando. Revisar si vuelve a fallar en CI.
  - **Resuelto en el plan 03.1-10.** Causa: las exhaustivas de base (`exhaustivo_db_comun.py`) y `cli_custodia`
    confirman (COMMIT) hojas con vehículos de placa `Z…` sintética; quedan en la base local (76 tras la corrida
    del plan 10, unas 9 más por corrida completa) y cada corrida crea miles de vehículos con
    `placa_sintetica()` (676 000 combinaciones): de vez en cuando una repite una placa confirmada y la prueba
    que la crea (cualquiera que llame `hoja_de` / `vehiculo_apto`) falla por `vehiculos_placa`. Arreglo:
    `crear_vehiculo` toma la placa de `placa_libre(con)`, que salta las placas ya presentes en `app.vehiculos`.
    La corrida completa del plan 10 (5032 pasaron) no la reprodujo; el arreglo elimina la causa.

## Revisión de código del front (03.1-REVIEW-front.md)

- **IN-02: el vehículo por defecto se calcula en el navegador.** `DialogoNuevaHoja` lo deduce de
  `vehiculos[].conductores[].por_defecto`. Necesita que la API exponga `vehiculo_por_defecto_id` del repartidor (o
  una vista previa de la hoja) para que la consola solo lo muestre. Cambio de API: queda para el fixer de `apps/api`
  o para una fase siguiente.
- **IN-03: el límite de fecha de la hoja está escrito en un texto de la consola.** `FECHA_INVALIDA` dice «entre hoy
  y los próximos 7 días». Lo limpio es que la API mande el límite en `extra` (o un `detail` operativo) y la consola
  lo use. Cambio de API.
