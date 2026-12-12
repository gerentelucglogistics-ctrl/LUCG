# Fase 3.1: pendientes fuera de alcance

## Plan 03.1-09

- **Prueba intermitente `tests/envios/test_permisos_evento.py::test_permiso_por_tipo_y_rol[DESASIGNADO-administrador]`.**
  Falló una vez en la corrida completa (`uv run pytest -q --cov=app`, 4974 pasaron) y pasó en seis corridas
  seguidas del archivo y del caso. No toca `app/modules/hojas_ruta` (el plan 09 no cambia `envios` ni sus pruebas).
  Sospecha: un dato al azar de las fábricas (p. ej. la placa sintética `Z` + 2 letras + 3 dígitos de
  `tests/fabricas_rutas.py`) que choca de vez en cuando. Revisar si vuelve a fallar en CI.
