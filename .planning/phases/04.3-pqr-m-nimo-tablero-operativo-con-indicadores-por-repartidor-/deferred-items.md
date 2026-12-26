# Fase 4.3: hallazgos fuera del plan, sin arreglar

## Indicadores

- **Entrega por un transportador tercero.** `ENTREGADO_TRANSPORTADOR_TERCERO` no genera entrega en los indicadores: contaría
  siempre como tarde en «Cumplimiento de plazo», aunque «Entregados hoy» sí la cuente. Motivo: hoy ningún módulo emite ese
  evento; la regla se decide al construir el flujo. Anotado en ADR-037, «Límites conocidos».

## PQR y siniestros

- **PQR cerrada sin notas.** La tarjeta «Investigación» queda solo con el título. Motivo: la UI-SPEC no define ese estado
  vacío.
- **La API no filtra el motivo del siniestro.** Es texto libre y va al evento como `soporte`, que no se puede corregir ni
  borrar. El diálogo avisa que no lleve datos de quien reclama (ADR-037 §5); que se cumpla depende de quien escribe.

## Interfaz

- **A 1024 px** el semáforo y la insignia de estado se parten en muchas líneas en la lista de PQR y en «Pendientes».
  Motivo: estético; todo se alcanza.
- **A 412 px** el selector «Cuenta» de la cabecera tapa el logo. Motivo: es anterior a la fase (`Marco.tsx`).

## Anteriores a la fase

- **`devoluciones/recibos.py` consulta Storage antes de la idempotencia.** Un reenvío de un recibo ya guardado responde 503
  si Storage está caído. Motivo: es anterior a la fase; no duplica nada. En PQR ya está resuelto con `ya_guardada`
  (`c181c2b5`) y sirve de molde.

- **`bodega.spec.ts`, `devoluciones.spec.ts` y `reportes.spec.ts` descargan una URL firmada con `page.request`,** que la deja
  escrita en el reporte de Playwright. Motivo: son anteriores a la fase; la URL dura poco y apunta a un archivo de prueba.
  En `pqr.spec.ts` ya se usa el `fetch` de Node y sirve de molde.

## Del ciclo 2 y la promoción

- **`driver-sin-red.spec`, prueba 2, inestable una vez en WebKit** (run 52009152395): al volver la señal no subió en 45 s.
  Motivo: la fase no cambió la subida y el reintento pasó. Falta saber si el intento de `online` se pierde y el teléfono
  espera al de los 2 minutos.
- **`promover-prod.sh` no comprueba si hay un run de prod en `waiting`** (T-4.3-68) **y descarta el error de la espera de
  checks**, por lo que salió una vez sin fusionar. Motivo: es infraestructura, fuera del plan de la fase; volver a correrlo
  bastó.
- **La vista previa del sitio antiguo en Netlify falla.** Motivo: no es un check exigido; falta decidir si se desconecta.

## Avisos de la auditoría de seguridad (`04.3-SECURITY.md`)

- **Adjunto subido y no usado.** Queda en Storage privado sin fila que lo nombre, y no hay limpieza.
- **Datos de una PQR ya registrada.** El nombre, el contacto y la descripción no se pueden corregir ni suprimir sin una
  migración. Se decide junto con la purga (abajo).
- **Hipótesis sin comprobar:** un `check` rechazado por Postgres podría llevar los valores de la fila a Sentry. No se encontró
  una entrada que lo dispare.

## Aplazados del contexto de la fase (sin fase creada aquí)

- Formulario público de PQR y consulta de su estado: 5.5.
- Respuesta de la PQR por correo desde la plataforma: sin fase asignada.
- Indemnización legal (PS-02): cuando exista servicio propio habilitado y tarifas (desde 5.1).
- Rol de gerencia de solo lectura y tablero para bodega: sin fase asignada.
- Correo diario interno a coordinadores: sin fase asignada.
- Correo a la cuenta por cada novedad: descartado para el MVP. Novedad en el portal: 5.2.
- Indicadores de costos, ingresos y rentabilidad (informe §5.2): R73.

## Pendiente legal

- **Ampliaciones de plazo.** No existen: una PQR ampliada saldría vencida.
- **Marca «reclamo en trámite»** (art. 15 de la Ley 1581): sin construir.
- **Notas de suspensión de la Res. CRC 5050:** no leídas; validar con abogado (`docs/dominio/riesgos-abiertos.md`).
- **Comprobación de identidad** de quien presenta una consulta o un reclamo de datos personales: sin construir.
- **Purga a los 3 años:** documentada, sin construir. La retención de PQR dice «Anonimizar» (`docs/legal/datos-personales.md`),
  y el disparador de la 0031 impide UPDATE y DELETE en `app.pqr_movimientos`, que guarda texto libre. La especificación de la
  purga solo prevé este choque para `app.eventos`: habrá que decidirlo con un ADR.

## Simplificaciones de la revisión que no se hicieron

- `operacion/lectura.leer()` solo construye `Lectura`. Motivo: la usan el reporte, el script de medición y las pruebas;
  cambiarla no corrige nada.
