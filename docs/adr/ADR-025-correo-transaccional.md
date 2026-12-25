# ADR-025: Correo transaccional por la API HTTP de Resend
**Estado:** Aceptada · **Fecha:** 2026-12-09 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 2.3
(CONTEXT D-12, D-13, D-15)

## Contexto
- D-13 de 2.3 exige notificar cada acta de recepción por correo con el PDF y un resumen; la hora en que se envió
  arranca el plazo de aceptación tácita (D-12, ADR-024).
- El worker corre en Railway (plan Hobby), que bloquea el tráfico SMTP saliente.
- CI no debe enviar correos reales ni tener secretos del proveedor; los secretos de prod los carga jaras97 (regla 9
  de CLAUDE.md).

## Decisión
1. **Proveedor: Resend, por su API HTTP, llamada con `httpx`** (ya es dependencia de la API). Sin SDK: un POST JSON a
   `https://api.resend.com/emails` con el PDF como adjunto en base64.
2. **No SMTP:** Railway Hobby lo bloquea, y la API HTTP trae idempotencia nativa que SMTP no tiene.
3. **`CORREO_PROVEEDOR` = `resend | memoria | desactivado`.** `resend` en dev y prod; `memoria` (lista en proceso) en
   pytest y CI; `desactivado` por defecto en cualquier otro ambiente. El adaptador de Resend se prueba con
   `httpx.MockTransport`.
4. **Idempotencia:** el encabezado `Idempotency-Key` es el id de la notificación (`app.notificaciones`). Si el worker cae
   después de que el proveedor aceptó y antes del commit, el reintento con la misma clave no reenvía.
5. **«Enviada» = aceptada por el proveedor.** La notificación pasa a `ENVIADA` cuando Resend responde 2xx; esa hora es
   la que arranca las 24 horas. No se espera confirmación de entrega en el buzón.
6. **El correo sale del worker, nunca dentro de la transacción del cierre.** El cierre inserta la notificación
   `PENDIENTE`; un job la envía después del commit, con reintentos con espera y tope, y la deja `FALLIDA` con código
   (sin valores) si no se puede.
7. **CI sin `RESEND_API_KEY`.** Ningún secreto de Resend vive en GitHub Actions. El job e2e-dev solo dispara acciones
   en la API de dev; quien envía es el worker de dev. Las pruebas automáticas usan solo direcciones de prueba del
   proveedor, como `delivered@resend.dev`. Un correo a una persona real solo ocurre en el simulacro de la compuerta H2
   (D-15).
8. **Secretos y dominio.** Variables del worker: `CORREO_PROVEEDOR`, `RESEND_API_KEY`, `CORREO_REMITENTE`,
   `CORREO_RESPONDER_A`; este ADR nombra variables, nunca valores. Las de dev las carga el agente en Railway dev; las de
   prod las carga jaras97. El envío sale de un subdominio verificado en Resend con sus registros DNS (DKIM/SPF) en
   Vercel DNS, donde vive el dominio.

## Enmienda (2026-12-24, fase 4.1, ADR-035)
La cola de notificaciones lleva también el correo del lote de devolución, que es informativo: la hora de envío solo arranca
el plazo de aceptación en las notificaciones de un acta de recepción (punto 5), nunca en las de un lote. Proveedor,
idempotencia y reintentos no cambian. Ver [ADR-035](ADR-035-devoluciones-lote-acta-y-recibo.md) §8.

## Enmienda (2026-12-25, fase 4.2, ADR-036)
La cola lleva un tercer origen, el reporte diario, cuyo adjunto es un Excel guardado una sola vez y comprobado por
sha256. No arranca ningún plazo. Solo en este origen se puede reenviar una notificación de un documento que ya salió
(ENVIADA): se crea otra a los destinatarios de hoy, con el mismo contenido y archivo. Actas y lotes no cambian. Ver
[ADR-036](ADR-036-reporte-diario-y-lista-de-facturables.md) §6.

## Alternativas descartadas
- **SDK `resend`:** agrega `requests` como dependencia y no aporta nada sobre un POST JSON con `httpx`.
- **Postmark:** muy buena entregabilidad, pero cuota gratuita menor; igual de válido si LUCG lo prefiere más adelante.
- **Amazon SES:** exige cuenta AWS, salir del sandbox y firma SigV4 (o boto3); demasiada fricción para el volumen.
- **SMTP (propio o del proveedor):** bloqueado desde Railway Hobby y sin idempotencia.

## Consecuencias
+ Cero dependencias nuevas para el correo; el mismo patrón de pruebas con `httpx.MockTransport` que Storage.
+ Reenviar o reprocesar nunca duplica un correo dentro de la ventana de idempotencia del proveedor.
− Los rebotes y quejas no se ven todavía: los webhooks del proveedor quedan para una fase futura.
− Supuesto: el mismo proveedor podría servir como SMTP de Supabase Auth en prod (Supabase envía desde sus servidores,
  no desde Railway); se decide cuando se aborde ese pendiente.
