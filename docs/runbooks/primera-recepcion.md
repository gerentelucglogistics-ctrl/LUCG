# Runbook: primera recepción de un cliente real en prod (fase 2.3, D-15)

Guía para la primera vez que LUCG recibe en bodega, con la plataforma, la mercancía de un cliente real (cuenta DIRECTO o
aliado sin conector). Solo se hace después de que la fase 2.3 esté en prod y el simulacro de dev (D-15) haya pasado.
Glosario: `docs/glosario.md` (relación de llegada, recepción, acta de recepción, aceptación tácita).

## 1. Antes del día (coordinador, con un día de anticipación)

- [ ] **Correo de prod listo.** jaras97 cargó las variables `CORREO_*` del worker de prod (`docs/runbooks/despliegue.md`,
  sección «Correo transaccional»). En la consola de prod, una relación de prueba no hace falta: basta con que el
  despliegue de prod esté en verde y Sentry de prod sin errores de `correo`.
- [ ] **Cuenta del cliente.** En Consola › Cuentas, la cuenta existe con su contrato y su servicio. En la ficha de la
  cuenta, campo **Correos de notificación**, se cargan los correos a los que el cliente quiere recibir el acta (hasta 10).
  Si se deja vacío, el acta se envía a los administradores activos de la cuenta; si tampoco hay, la notificación queda
  FALLIDA con `SIN_DESTINATARIOS` (ver §5).
- [ ] **Explicar al cliente el acta.** El cliente debe saber que:
  - recibirá un correo de «LUCG Actas» desde `notificaciones.lucglogistics.com` con el acta en PDF;
  - tiene **24 horas corridas desde que sale el correo** (no desde el cierre) para objetar;
  - **objeta respondiendo ese mismo correo** (la respuesta llega al buzón de LUCG configurado en `CORREO_RESPONDER_A`);
  - sin respuesta en 24 h, el acta queda **aceptada tácitamente**.
- [ ] **Plantilla.** Consola › Recepción › Relaciones › descargar la plantilla LUCG y enviarla al cliente. Él la llena
  (una fila por bulto: referencia, destinatario, municipio, dirección, teléfono) y la devuelve en Excel o CSV antes de que
  salga la mercancía. Revisar que use la plantilla sin cambiar columnas. Si trae código por bulto, cada código debe ser
  único en el archivo y no repetir la referencia de otra fila; si no, esa fila se rechaza con `CODIGO_EN_OTRA_FILA`
  (ADR-026). Un rótulo que ya se usó en una relación anterior sí se puede repetir en otro envío.
- [ ] **Subir la relación.** Consola › Recepción › Relaciones › «Archivo de la relación», elegir la cuenta y la
  «Fecha anunciada de llegada». Esperar el estado; si hay filas con error, se corrigen en el archivo y se sube una
  relación complementaria. Las referencias repetidas se informan y no se crean dos veces.

## 2. Equipo en bodega

- **Lector USB o Bluetooth en modo teclado (HID)**, configurado con **sufijo Enter** (retorno de carro después de cada
  lectura). Sin el sufijo, la consola no sabe dónde termina el código.
- **Distribución de teclado del lector igual a la del computador.** Si el computador usa distribución «Español
  (Latinoamérica)» y el lector está en «US», los guiones, barras y letras con tilde salen cambiados y las lecturas no
  coinciden con la relación. Prueba rápida: abrir un bloc de notas, escanear un rótulo con guion y comparar con el
  impreso. Si no coincide, cambiar la distribución en el lector (código de configuración del manual) o en el sistema.
- **Celular de respaldo** con la consola abierta (iniciar sesión con el usuario de bodega). Sirve para leer con la
  cámara cuando el lector falla y para tomar las **fotos de los daños**. Necesita permiso de cámara en el navegador.
- **Red estable.** La recepción en la consola necesita conexión: no hay cola sin conexión en esta fase. Si se cae la red,
  pausar y continuar cuando vuelva; las lecturas ya registradas no se pierden.

## 3. Durante la recepción

1. Consola › Recepción › Relaciones › abrir la relación del cliente › «Recepción por escaneo».
2. Con el cursor en «Código del bulto o guía», escanear cada bulto. Cada lectura queda en «Últimas lecturas» y suma en
   «Recibidos»; «Esperados» y «Faltantes» se actualizan solos.
   - Lectura equivocada: «Deshacer» en la lectura (queda registrado, no se borra).
   - Rótulo ilegible: escribir el código y pulsar Enter, o usar la cámara del celular.
   - Si el envío trae código por bulto, leer la referencia o la guía LUCG no recibe nada: la consola pide leer el
     rótulo de cada caja (también si es un solo bulto). Así nunca se da por recibida una caja que no llegó.
   - Si la consola dice que el código está por recibir en varias relaciones, abrir la relación que corresponde desde
     el enlace y leerlo allí.
   - El plazo de entrega se calcula con la hora del servidor; no importa la hora del PC de bodega ni la del celular.
3. **Bulto que no está en la relación:** «Registrar sobrante» con el código leído. No se reetiquetan paquetes de IMILE.
4. **Bulto dañado:** «Marcar dañado», elegir causa y origen, **tomar la foto** y escribir una observación concreta.
5. Revisar los conteos antes de cerrar: los faltantes de la pantalla son los que irán al acta.

## 4. Cierre y acta

1. «Cerrar recepción y emitir acta» › confirmar «Emitir acta». El acta queda **emitida** e inmutable, con faltantes,
   sobrantes y daños.
2. En Consola › Recepción › Actas › el acta: «Notificación a la cuenta» pasa de PENDIENTE a **ENVIADA** en pocos minutos
   (el worker genera el PDF y envía el correo). Desde ese momento corre el plazo de 24 h.
3. Si después llegan los bultos faltantes, se siguen recibiendo en la misma relación. Cuando ya no se espera nada más,
   «Dar por cerrada la relación».

## 5. Si el correo falla

- **PENDIENTE por más de 15 minutos:** el worker reintenta solo (esperas de 1, 5, 15, 60 y 60 min). Revisar Sentry de
  prod (errores de `correo`) y el estado del worker en Railway.
- **FALLIDA con `SIN_DESTINATARIOS`:** agregar los correos de notificación en la ficha de la cuenta y pulsar
  «Reenviar» en el acta.
- **FALLIDA con `CORREO_RECHAZADO` o `PROVEEDOR_CORREO_NO_DISPONIBLE`:** avisar a jaras97 (clave o dominio de Resend de
  prod). Cuando esté resuelto, «Reenviar» en el acta. El reenvío crea una notificación nueva; el plazo de 24 h arranca
  cuando esa sí sale.
- **ENVIADA pero el cliente dice que no la recibió:** pedirle que revise spam y el remitente `notificaciones.lucglogistics.com`.
  No se reenvía un acta ya enviada (409 `NOTIFICACION_YA_ENVIADA`): se le comparte el PDF desde la consola.

## 6. Cómo se registra una objeción

1. El cliente responde el correo del acta dentro de las 24 h. La respuesta llega al buzón de LUCG.
2. El coordinador abre el acta en la consola › «Registrar objeción», con la fecha y hora en que llegó la respuesta y el
   motivo que da el cliente (sin copiar datos personales de más). El acta queda **OBJETADA** y ya no se acepta sola.
3. Se revisa con el cliente (fotos, lecturas, relación). Cuando hay acuerdo: «Resolver objeción» con la resolución
   escrita. El acta queda **RESUELTA**. El acta emitida no se modifica: la resolución queda junto a ella.

## 7. Aceptación tácita en prod

- El periódico del worker marca **ACEPTADA_TACITA** las actas sin objeción cuando pasan 24 h desde la notificación
  enviada. **En prod no hay reloj inyectado**: el CLI `recepcion aceptar --ahora` se niega fuera de local, test o dev
  (código 3) y no debe intentarse. Hay que esperar las 24 h reales.
- Si 25 h después el acta sigue EMITIDA y sin objeción, revisar el worker de prod (Railway) y Sentry, y avisar a jaras97.

## 8. Después

- Contar al desarrollador la fecha de la primera recepción real, el número del acta y cualquier problema del lector, la
  red o el correo, sin nombres ni correos del cliente, para registrarlo en `.planning/STATE.md`.
