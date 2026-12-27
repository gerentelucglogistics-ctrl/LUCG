# Runbook: primera recepción de un cliente real en prod (fase 2.3, D-15)

Guía para la primera vez que LUCG recibe en bodega, con la plataforma, la mercancía de un cliente real (cuenta DIRECTO o
aliado sin conector). Solo se hace después de que la fase 2.3 esté en prod y el simulacro de dev (D-15) haya pasado.
Glosario: `docs/glosario.md` (relación de llegada, recepción, acta de recepción, aceptación tácita).

El orden completo del arranque de la operación está en [`arranque-mvp.md`](arranque-mvp.md).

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

## 9. Etiquetas LUCG (fase 2.4)

Prueba física de la etiqueta LUCG y primera recepción real con etiquetas (D-10). La compuerta de la fase ya leyó las
etiquetas por máquina en dev (zxing sobre el PDF, `scripts/compuerta-2-4.sh`); esta sección es la prueba con papel,
lector y cámara reales, y **no bloquea el cierre de la fase 2.4**: se hace cuando llegue la impresora y su resultado se
anota como anexo.

1. **Equipo.** Impresora térmica de 203 dpi, rollo de 100×50 mm, lector de código de barras HID (modo teclado)
   conectado al computador de bodega y un celular con la consola abierta (para leer con la cámara).
2. **Primera impresión de prueba.**
   1. Crear un envío de prueba en una cuenta sin conector («Nuevo envío») y pulsar «Imprimir etiquetas».
   2. En el diálogo de impresión: impresora térmica, papel de 100×50 mm y escala **«Tamaño real / 100 %»**. Nunca
      «Ajustar a la página» ni hoja A4: el visor escalaría la etiqueta, cambiaría el ancho de las barras y la térmica la
      cortaría (Pitfall 10, supuesto A2).
   3. Comprobar en el papel que la etiqueta no sale cortada, que el código legible (`LUCG#########-NN`) cabe completo
      bajo el Code128 y que el QR tiene su margen blanco.
3. **Lector HID.**
   1. Abrir la recepción de una relación de prueba y leer la etiqueta con el lector en el campo «Código del bulto o
      guía». Debe dar «Recibido».
   2. Si en el campo aparece `'` en lugar de `-`, o la lectura da NO_ENCONTRADO, el lector está en otro idioma de
      teclado: configurarlo con la hoja de códigos del fabricante al idioma del teclado del equipo (español
      latinoamericano) y repetir (Pitfall 6, supuesto A1). La API ya acepta `'` en lugar de `-`, pero el lector debe
      quedar bien configurado.
   3. Leer también el QR con la cámara del celular («Usar cámara» en la recepción).
   4. Si el Code128 no lee con el lector a ninguna distancia razonable, anotar el modelo del lector y la distancia
      probada (supuesto A5) y abrir un hallazgo para el desarrollador. Mientras tanto se lee el QR con la cámara.
4. **Sobrante en la recepción real.** Cuando llegue una caja que no está en la relación: registrar el sobrante, pulsar
   «Crear envío» en «Sobrantes de la sesión» con los bultos presentes, imprimir las etiquetas, pegarlas en las cajas y
   leerlas. Ya quedaron recibidas: la lectura debe decir «Este bulto ya estaba recibido». En el acta el sobrante sale con
   su guía LUCG.
5. **Mostrador.**
   1. «Nuevo envío» con «La caja está aquí» marcada cuando la caja está en bodega (queda recibida en el acto), o sin
      marcar cuando el cliente la trae después (queda pendiente en la relación de captura de la cuenta). Imprimir y pegar
      las etiquetas; la caja pendiente se recibe leyendo su etiqueta en la recepción de la relación de captura.
   2. Cierre de la relación de captura (ADR-027 §4): emitir su acta («Cerrar recepción y emitir acta») al final de cada
      jornada con capturas, o cuando la cuenta pida su constancia. Lo capturado sin la caja sale como faltante de
      recepción, la cuenta recibe el acta por correo y empieza la aceptación tácita de 24 h. La relación sigue abierta
      para las capturas siguientes, y el acta emitida sin faltantes es la que la deja cerrada.
   3. «Dar por cerrada» solo funciona sin pendientes (409 `CAPTURA_CON_PENDIENTES`): primero se recibe la caja leyendo
      su etiqueta. Ya cerrada, la relación de captura no vuelve a recibir: no aparece «Iniciar recepción», y la
      siguiente captura abre otra.
   4. Si la caja de un pendiente nunca llega: en esta fase no se puede anular el envío. La relación de captura sigue
      EN_RECEPCION y ese envío sigue saliendo como faltante de recepción en cada acta de la relación. Avisar a la cuenta
      y anotarlo. Anular envíos desde la consola es una idea diferida (ADR-027, Consecuencias).
6. **Rótulos genéricos repetidos.** Si un rótulo de la cuenta da AMBIGUO (el mismo código en varios envíos), pulsar
   «Etiquetar a pedido» en el candidato que corresponde y pegar la etiqueta LUCG **sin tapar el rótulo de la cuenta**.
   Desde ahí, esa caja se lee por su etiqueta.
7. **Nunca etiquetar bultos de IMILE** ni de aliados con conector: se escanean con su propio código, y reetiquetarlos
   rompe su trazabilidad. La API lo rechaza (409) y la consola no ofrece el botón, pero tampoco se pega a mano una
   etiqueta LUCG impresa para otro envío.
8. **Evidencia.** Después de la primera recepción real en prod con etiquetas, anotar en
   `.planning/phases/02.4-captura-r-pida-etiqueta-lucg-e-impresi-n/verificacion.md`, como anexo y sin datos personales:
   la fecha, el número del acta, los conteos (recibidos, faltantes, sobrantes, dañados) y si el lector leyó todas las
   etiquetas (y, si no, el modelo, la distancia y el hallazgo abierto).

## 10. Clasificación, retenidos e inventario (fase 2.5)

Lo que pasa con un bulto **dentro de la bodega**, entre la recepción y la asignación a ruta. La compuerta de la fase ya
corrió en dev por la consola (`scripts/compuerta-2-5.sh`, D-19); esta sección es el uso diario en bodega. Todo está en
Consola › Bodega: «Clasificar», «Retenidos» e «Inventario».

1. **Clasificar después de recibir.** Consola › Bodega › Clasificar. Con el cursor en «Código del bulto o guía», leer
   cada bulto con el lector (o «Usar cámara» en el celular).
   1. La consola muestra la guía, el bulto, la cuenta, el municipio y la **zona propuesta ya marcada**. Si el bulto va a
      esa zona, «Confirmar zona» (o Enter con el campo vacío). Si va a otra, elegirla en «Zona» antes de confirmar.
   2. Si la pantalla avisa que el bulto tiene diferencia de recepción, revisar la caja y marcar «Confirmo que se
      clasifica con la diferencia» antes de confirmar. Sin esa marca la consola no deja clasificar.
   3. «El envío tiene varios bultos: lee el código del bulto»: leer el rótulo de la caja, no la guía.
   4. **AMBIGUO** («El código corresponde a varios bultos»): el mismo rótulo está en varios envíos y la consola no elige.
      En cuentas **sin conector**, pulsar «Imprimir etiqueta LUCG» en el candidato que corresponde a la caja, pegar la
      etiqueta sin tapar el rótulo de la cuenta y leerla: desde ahí esa caja se lee por su etiqueta. Si no aparece el
      botón, leer otro rótulo de la caja.
   5. **IMILE se clasifica por su guía y nunca se reetiqueta**: se lee la guía IMILE del paquete (se escanea su código).
      La consola no ofrece etiqueta LUCG para IMILE ni para aliados con conector, y no se pega a mano una etiqueta de otro
      envío.
   6. «El bulto ya está clasificado» o «no se puede clasificar en su estado actual»: no insistir; si el bulto no debería
      estar ahí, retenerlo (punto 2) y avisar al coordinador.
2. **Retener.** Desde el detalle del envío («Retener») o desde Clasificar cuando la consola ofrece «Retener».
   1. Elegir el **motivo del catálogo** (por ejemplo «Retenido por solicitud de la cuenta», «Bulto dañado en revisión»,
      «Dirección en verificación»). Con «Otro motivo» la **observación es obligatoria** y debe decir qué pasa.
   2. La **foto es opcional**: tomarla cuando el motivo es un daño o algo que se vea en la caja.
   3. El bulto retenido no sale a ruta. Aparece en Consola › Bodega › Retenidos con el motivo, quién lo retuvo, desde
      cuándo y los días retenido.
3. **Liberar.** Solo el **coordinador**, desde Retenidos › «Desbloquear» en la fila del bulto.
   1. Escribir la observación (qué se revisó y con quién).
   2. Si el envío todavía no tiene zona, el diálogo pide la **zona** con la propuesta ya marcada: confirmarla o elegir
      otra. El bulto queda disponible para asignación en esa zona.
4. **Conteo de inventario.** Consola › Bodega › Inventario › «Abrir conteo».
   1. Elegir la bodega y qué se cuenta: **toda la bodega, una cuenta o una zona**. Solo puede haber un conteo abierto
      con los mismos filtros.
   2. Recorrer los estantes y **escanear cada bulto sin mirar lo esperado**: la pantalla solo muestra cuántos van
      leídos y las últimas lecturas. Un mismo bulto leído dos veces no cuenta doble.
   3. Al terminar, el **coordinador** pulsa «Cerrar conteo». El reporte queda congelado con su huella y no cambia.
   4. **No encontrados:** bultos que el sistema tenía en bodega y nadie leyó. Buscarlos otra vez; si no aparecen, «Retener
      como no ubicado» en la fila (motivo «No ubicado en conteo»). Si aparecen después, el coordinador los libera desde
      Retenidos.
   5. **Fuera de inventario:** bultos leídos que el sistema no tenía en bodega (por ejemplo un faltante del acta que sí
      llegó). No se corrige a mano: se **decide con los eventos que ya existen** (recibirlo en su relación, registrar el
      sobrante, o lo que corresponda) y se anota en la observación.
   6. «No identificados», «Se movieron» y «Fuera del filtro» son informativos: revisar los códigos no identificados
      (rótulo mal leído, lector mal configurado, §2).
   7. «Descargar PDF» y guardarlo con la fecha; el PDF lleva la huella del reporte.

### Compuerta del hito H2 (paso humano, no bloquea la fase 2.5)

La **primera recepción real con diferencias en prod, documentada en acta**, cierra el hito H2. La hace la operación de
LUCG con la mercancía de un cliente real cuando ocurra; **no bloquea el cierre de la fase 2.5** (la compuerta de la fase
es el simulacro de dev).

1. **Qué revisar.**
   - El **acta** de esa recepción tiene al menos un **faltante o un sobrante** (o un dañado), con su huella, y la
     notificación a la cuenta quedó ENVIADA (§4 y §5).
   - **Clasificación de lo recibido:** cada bulto recibido quedó clasificado en su zona (Bodega › Clasificar) o retenido
     con su motivo; los que llegaron con diferencia se clasificaron con la confirmación.
   - **Retenidos:** lo retenido tiene motivo y observación, y lo liberado se liberó con observación y zona.
   - Si ese día se hace un conteo de la cuenta, el PDF del conteo se guarda junto al acta.
2. **Dónde dejar la evidencia.** Sin nombres, correos ni teléfonos del cliente: la fecha, el número del acta, sus conteos
   (recibidos, faltantes, sobrantes, dañados), cuántos bultos se clasificaron y cuántos quedaron retenidos (y el número
   del conteo, si lo hubo). Se anota en `.planning/STATE.md` (hito H2 cerrado) y como anexo en la verificación de la
   fase, `.planning/phases/02.5-clasificaci-n-inventario-f-sico-vs-l-gico-bloqueos/verificacion.md`.
