# Pendientes fuera de alcance (fase 4.4)

## Vistos en el plan 04.4-22

- `apps/web/src/consola/lib/textosConflictos.ts:115`: el texto de `TRANSICION_INVALIDA` dice «paquete»; el proyecto usa «Envío» o
  «bulto». Sale en la captura de conflictos de la guía de coordinación. Al cambiarlo hay que volver a tomar las capturas.
  **Resuelto en el plan 04.4-23:** dice «El envío cambió…»; captura y PDF regenerados. Otros textos de ese archivo
  (`SIN_HOJA`, `NO_EN_TU_HOJA`, `LO_TIENE_OTRO`, `NO_LO_TIENES`, `YA_ENTREGADO`, `YA_EN_BODEGA`) todavía dicen «paquete» y
  quedan pendientes.
- El campo de fecha nativo de las capturas muestra mes/día/año (diálogo «Nueva hoja de ruta»): el Chromium de las capturas sigue
  el idioma de macOS y no el `locale` del contexto. En un equipo en español se ve día/mes/año.
  En el plan 04.4-23 se probó con `--lang=es-CO` (canal `chromium`) y con `LANG`/`LANGUAGE`/`LC_ALL`: no cambia. Se deja así.

## Vistos en el plan 04.4-23

- La tabla de «Conflictos» a 1024 px deja la columna «Por qué no se aceptó» tan estrecha que el motivo sale palabra por
  palabra (página 3 de la guía de coordinación). Es la pantalla real de la consola.

## Vistos en la revisión final (plan 04.4-26)

Comportamiento, para mirar con LUCG durante el piloto:

- Un envío entregado a otra transportadora sigue pendiente en los archivos de IMILE y puede salir como «El pendiente no coincide».
  No se excluye: no se sabe si IMILE lo informa, y esconderlo taparía un error real. Se explica con una causa.
- Un bulto visto en bodega varios días sin llegada en el archivo da una diferencia cada día. Si molesta en el piloto, se
  cambia la regla en ADR-038.
- Un libro con una hoja de llegada y otra de entregas se lee solo por la primera que se reconoce. IMILE no entrega ese formato.

Rendimiento, sin efecto con el volumen actual (dev: 3 cuentas con archivos y 52 importaciones el 2026-12-27):

- Cada medición agrupa todos los hechos de la cuenta para saber el primero de cada guía. Crece con los meses.
- El barrido hace varias consultas por cuenta cada 15 minutos y busca eventos por fecha sin un índice
  `(cuenta_id, hora_servidor)`. El índice pide su migración y medir antes con `EXPLAIN`.
- `procrastinate_jobs` no se limpia y el barrido la recorre dos veces.
- Mientras un día se mide, la consola pide su detalle completo cada 5 segundos.
- Las cuentas de prueba con archivos se miden todos los días. En dev son pocas.
- Un original cuya lectura falla por algo no previsto se intenta cada 15 minutos y avisa a Sentry cada vez.

Copias (ADR-039):

- La copia incremental vuelve a mirar una hora atrás. Un archivo cuya transacción confirme más de una hora después de creado
  no entraría en ella. No se conoce ninguna subida que tarde tanto.

Código:

- `Seccion`, `CAJA`, la insignia de resultado y el aviso con foco están copiados entre las pantallas del cruce y las de
  reportes. Unirlos toca pantallas de otras fases.
- Qué archivos cubren un día está en `comparacion.cobertura` y en `medicion._archivos_usados`. Unirlas puede cambiar las huellas
  guardadas y crear mediciones nuevas de días viejos.
- El aviso del día se arma en la consola con lo que manda la API; el del avance ya llega con su código. Conviene igualarlos.

Pantalla:

- A 1440 px la tabla «Diferencias» se desplaza unos pocos píxeles.
- El rótulo «Cuenta» del encabezado se corta y el usuario sale como identificador. Ya pasaba antes de la fase.
