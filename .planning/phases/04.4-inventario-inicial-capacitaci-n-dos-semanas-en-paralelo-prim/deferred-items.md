# Pendientes fuera de alcance (fase 4.4)

## Vistos en el plan 04.4-22

- `apps/web/src/consola/lib/textosConflictos.ts:115`: el texto de `TRANSICION_INVALIDA` dice «paquete»; el proyecto usa «Envío» o
  «bulto». Sale en la captura de conflictos de la guía de coordinación. Al cambiarlo hay que volver a tomar las capturas.
  **Resuelto en el plan 04.4-23:** dice «El envío cambió…»; captura y PDF regenerados. Otros textos de ese archivo
  (`SIN_HOJA`, `NO_EN_TU_HOJA`, `LO_TIENE_OTRO`, `NO_LO_TIENES`, `YA_ENTREGADO`, `YA_EN_BODEGA`) todavía dicen «paquete» y
  quedan pendientes.
- El campo de fecha nativo de las capturas muestra mes/día/año (diálogo «Nueva hoja de ruta»): el Chromium de las capturas sigue
  el idioma de macOS y no el `locale` del contexto. En un equipo en español se ve día/mes/año.
