# Fase 4.3: hallazgos fuera del plan, sin arreglar

## Indicadores

- **Entrega por un transportador tercero.** `ENTREGADO_TRANSPORTADOR_TERCERO` no genera entrega en los indicadores: contaría
  siempre como tarde en «Cumplimiento de plazo», aunque «Entregados hoy» sí la cuente. Motivo: hoy ningún módulo emite ese
  evento; la regla se decide al construir el flujo. Anotado en ADR-037, «Límites conocidos».

## PQR y siniestros

- **PQR cerrada sin notas.** La tarjeta «Investigación» queda solo con el título. Motivo: la UI-SPEC no define ese estado
  vacío.
- **El motivo del siniestro es texto libre y va al evento.** Es el `soporte` de `SINIESTRO`, que no se puede corregir ni
  borrar. ADR-037 §5 pide que no lleve datos de quien reclama, pero ni el diálogo lo avisa ni la API lo filtra: depende de
  quien escribe. Motivo: la UI-SPEC no pide ese aviso; sumarlo es un texto nuevo en la consola.

## Interfaz

- **A 1024 px** el semáforo y la insignia de estado se parten en muchas líneas en la lista de PQR y en «Pendientes».
  Motivo: estético; todo se alcanza.
- **A 412 px** el selector «Cuenta» de la cabecera tapa el logo. Motivo: es anterior a la fase (`Marco.tsx`).

## Anteriores a la fase

- **`devoluciones/recibos.py` consulta Storage antes de la idempotencia.** Un reenvío de un recibo ya guardado responde 503
  si Storage está caído. Motivo: es anterior a la fase; no duplica nada. En PQR ya está resuelto con `ya_guardada`
  (`c181c2b5`) y sirve de molde.

## Simplificaciones de la revisión que no se hicieron

- `operacion/lectura.leer()` solo construye `Lectura`. Motivo: la usan el reporte, el script de medición y las pruebas;
  cambiarla no corrige nada.
