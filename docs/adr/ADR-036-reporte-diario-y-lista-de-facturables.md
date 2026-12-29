# ADR-036: Reporte diario y lista de facturables
**Estado:** Aceptada · **Fecha:** 2026-12-25 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 4.2
(CONTEXT D-01..D-19) · Enmienda ADR-021 (clave nueva del contrato y evento facturable) y ADR-025 (tercer origen, adjunto
Excel y reenvío); complementa ADR-004 (eventos inmutables), ADR-015 y ADR-018 (documento congelado con huella), ADR-024
(minimización), ADR-030 §4 (hora del hecho), ADR-032 (entrega propia confirmada), ADR-034 y ADR-035

## Contexto
- R52 pide un reporte diario a las cuentas y R54 que la cuenta vea la novedad desde el primer intento fallido. La fase
  pide además exportar los envíos facturables de una cuenta en un mes, sin cobrar dos veces.
- Los datos ya están en `app.eventos`. Falta saber en qué evento ocurrió cada cosa: la derivación solo da el estado final y
  FACTURABLE no guarda fecha.
- Sin estados operativos ni tipos de evento nuevos. La fase no escribe en `app.eventos`.
- «Corte» ya es el último instante del mes (ADR-018). Lo que CONTEXT llama «corte» (D-14) se llama **lista de
  facturables** en pantallas, archivos y código.
- Los apartados dicen lo que decidió el usuario (D-01 a D-19). Lo que escogió el plan y se puede revertir está aparte, en
  «Elecciones reversibles del plan».

## Decisión

### §1. Emisión (D-05, D-06, D-09)
- El reporte sale solo, sin aprobación (D-05). La consola muestra lo enviado y permite reenviar.
- Un periódico del worker corre cada 10 minutos. Desde las 7:00 de Bogotá emite el día calendario anterior completo, a la
  misma hora para todas las cuentas (D-06). Antes de las 7:00 no hace nada.
- La garantía de un reporte por cuenta y día es `unique (cuenta_id, dia)` en la base, no el horario. No se usa un cron
  diario: procrastinate descarta un disparo con más de 10 minutos de atraso.
- Se emite el día de ayer y, si nunca salió, el último día cubierto de un tramo (§2) ya cerrado, hasta 7 días atrás. Así lo
  registrado antes de apagar no se pierde por una caída del worker (D-09).
- Si el reporte ya existe, emitir de nuevo no hace nada.

### §2. Interruptor por cuenta (D-07, D-19)
- Es la clave `formato_reporte.envio_diario` del contrato, **apagada por defecto**, IMILE incluida: desplegar no envía ningún
  correo hasta que alguien la encienda (D-07).
- Una cuenta está activa en un día si está ACTIVA y el contrato vigente ese día cubierto tiene la clave encendida.
- El **tramo activo** son los contratos contiguos con la clave encendida hasta el vigente del día cubierto. Empieza a las
  00:00 de Bogotá del primer día. Un contrato nuevo que conserva la clave no reinicia nada.
- Es el único interruptor. Apagarlo rige cuando rige el contrato nuevo, desde mañana, así que el correo de la mañana
  siguiente todavía puede salir (D-19). Se acepta; no hay parada inmediata aparte.

### §3. Qué entra en un reporte (D-09)
Un movimiento entra si cumple las cuatro condiciones:
1. ocurrió hasta el final del día cubierto;
2. se registró desde el inicio del tramo activo;
3. no está informado en un reporte anterior;
4. no es un conflicto.

- Lo informado se anota en una tabla de eventos informados, con `evento_id` único. No hay marca de agua por hora del
  servidor: esa hora se asigna antes de confirmar la transacción y un evento tardío no saldría nunca.
- La `IMILE_ENTREGA` que solo confirma una entrega propia (ADR-032) no deja fila ni suma, pero también se anota al emitir: si
  no, ese envío ya terminado se volvería a leer en todos los reportes siguientes.
- Las historias se leen por lotes de 500 envíos, con dos sentencias por lote.
- Lo que ocurre hoy antes de las 7:00 no se informa todavía y sale mañana.
- **«Registrada después»** marca un movimiento cuyo día es anterior al día cubierto. Conserva su fecha real (D-09).
- **«Corrección»** sale solo cuando una CORRECCION deshace algo ya informado. Si lo deshecho nunca se informó, no sale
  ninguno de los dos. Una CORRECCION que registra una entrega sale como entrega.
- Marcar o quitar el daño de un bulto recibido no es otro movimiento: sigue «Recibido», y deshacer después esa lectura deshace
  la recepción.
- El reporte emitido no cambia. Todo el cálculo se hace sobre una sola foto de la base (`REPEATABLE READ`), y «datos
  registrados hasta» es la hora de esa foto.

### §4. Totales, hojas y aviso de datos (D-01, D-02, D-04, D-08)
- El correo lleva totales y el Excel adjunto; no hay PDF (D-01). Recibidos, entregados, con novedad, devueltos y pendientes
  con sus vencidos. Cuentan envíos, no bultos. «Entregados» no incluye entregas parciales ni lo entregado a otra
  transportadora.
- El Excel lleva la hoja de movimientos del día, la de todo lo pendiente al cierre del día con su fecha límite, y la de
  datos del reporte (D-02). Pendiente es todo envío en un estado no terminal al cierre, haya llegado o no por IMILE.
- Cada pendiente dice su fecha límite y si está vencido. La multa estimada no se envía (D-04).
- Si faltan datos, el reporte sale con aviso (D-08): solo en cuentas con conector, cuando no hay importación de entregas
  terminada después del final del día cubierto o hay una sin terminar.
- Sin movimientos ni pendientes no se envía correo ni se genera Excel: queda anotado como `SIN_CONTENIDO` (D-08).
- Estados del documento: `PENDIENTE`, `ENVIADO`, `FALLIDO` y `SIN_CONTENIDO`. Se derivan de sus notificaciones y del
  contenido; no son estados del envío.

### §5. Teléfono de coordinación (D-03)
- Las novedades llevan causa, número de intento y fecha acordada desde el primer intento fallido, y un solo teléfono de
  coordinación de LUCG. Nunca el celular del repartidor.
- Vive en la variable de configuración `TELEFONO_COORDINACION` de la API y el worker, **vacía por defecto**. Sin valor, el
  reporte sale sin teléfono, sin número de ejemplo, y la consola lo avisa.

### §6. Congelado, correo y reenvío
- El reporte se guarda con su contenido y su huella, y la base impide cambiarlo.
- El Excel se genera **una vez**, se guarda en el bucket privado `reportes` con su sha256 y se adjunta siempre esos bytes,
  comprobados antes de enviar. Generarlo de nuevo daría otros bytes y el proveedor rechazaría el reintento.
- Todo el cuerpo del correo sale del contenido congelado, también el nombre de la cuenta y el teléfono.
- El correo del reporte es el tercer origen de `app.notificaciones` (acta, lote o reporte). No arranca ningún plazo.
- Destinatarios: los correos de notificación de la cuenta o, si no hay, sus administradores activos.
- Se puede reenviar un reporte que ya está ENVIADO: el mismo contenido y el mismo archivo, a los destinatarios de hoy, con
  `Idempotency-Key` y sin más de uno en curso. En actas y lotes el reenvío no cambia.
- El reporte, el correo y el Excel no llevan nombre, teléfono, dirección, receptor, documento, coordenadas ni fotos del
  destinatario, datos del repartidor, observaciones ni texto libre (ADR-024).

### §7. Reconteo (D-17)
- Cada reporte se compara con un reconteo en SQL aparte, por conjuntos, desde `app.eventos` y `app.bultos`, sin usar la
  derivación, los pasos ni las consultas de seguimiento. Compara la lista de envíos de cada total, no solo la cifra.
- Corre sobre la misma foto que el reporte, en un savepoint. Si falla, queda `PENDIENTE`, el correo sale igual y el barrido
  lo repite acotado a «datos registrados hasta». Los otros resultados son `COINCIDE` y `CON_DIFERENCIAS`.
- Una diferencia se muestra en la consola y no detiene ni cambia el envío.
- **Lo que no detecta:** eventos que nunca llegaron, hora equivocada del teléfono, entregas marcadas como conflicto y
  errores en lo que las dos vías comparten (`app.hora_efectiva`, el tramo activo y la definición de cada total). «Coincide»
  no prueba que los datos estén completos.
- **Límite del reintento:** se hace sobre otra foto. Un evento confirmado tarde con hora anterior puede dar una diferencia
  que no existía al emitir.
- **Límite de volumen:** cada reporte recorre todos los eventos de la cuenta, en la misma transacción que lo emite. Medido el
  2026-12-25 en la base local, sin confirmar nada: 100.000 envíos de un bulto y 400.000 eventos repartidos en un año, entre 3 y
  6 s. Se acepta hasta 60 s. Si pasa de ahí, se limita a los envíos con algún evento desde el inicio del tramo o con algún bulto
  sin terminar, calculado desde los eventos.
- **Falsas alarmas posibles**, solo en envíos de varios bultos: con los bultos en estados distintos, una CORRECCION sin bulto
  se cuenta en todos; y con un bulto entregado a otra transportadora y otro entregado, el agregado dice «Entregado» y el
  reconteo exige todos los bultos. Se revisan en la consola; no ocultan una diferencia real.

### §8. Hecho facturable (D-10, D-11)
La historia se recorre paso a paso con la misma función de la derivación, ordenada por `(hora_servidor, id)`, sin cambiar la
regla pegajosa de FACTURABLE. El hecho es el paso en el que el estado agregado llega a `evento_facturable`, según el contrato
vigente el día de registro de ese evento. Si llega varias veces, vale el último. La fecha es la hora efectiva del hecho en
Bogotá (D-10); en DEVUELTO manda la fecha del recibo.

| Caso | Qué cuenta |
|------|------------|
| Entrega de IMILE | `IMILE_ENTREGA`, con su hora |
| Entrega propia confirmada después por IMILE | La propia (elección reversible (a)) |
| Entrega por varios bultos | La del último, cuando el agregado llega a entregado |
| Un bulto entregado y otro devuelto | Factura como entregado, con la fecha del recibo de la devolución |
| Conflicto aplicado por el coordinador | La `CORRECCION`, con la hora del teléfono |
| Entrega deshecha y registrada otra vez | La última válida |
| Entrega deshecha y sin otra | Ninguna: «Por revisar» (D-11) |
| Evento marcado como conflicto | Nunca es un hecho |

«Deshecho» es una CORRECCION con `estado_destino` que sacó al agregado del estado del hecho. Avanzar a otro estado no
deshace.

### §9. Lista de facturables (D-12, D-13, D-14, D-15, D-16)
- Por cuenta y mes. **Borrador** mientras se recalcula, y se descarga cuando se quiera. **Confirmada** cuando queda
  congelada con huella: no se recalcula ni se reabre (D-14).
- Confirmar lleva `Idempotency-Key` y la huella que vio la consola. Si la lista cambió, no se confirma. Se bloquea por
  cuenta; si otra persona ya la confirmó, se devuelve la congelada.
- La verificación previa bloquea con `MES_NO_TERMINADO`, `MES_ANTERIOR_SIN_CONFIRMAR` e `IMPORTACIONES_SIN_TERMINAR`, y
  avisa con `CONFLICTOS_ABIERTOS` y `ENVIOS_POR_REVISAR`. Un mes sin facturables no se confirma y no bloquea a los
  siguientes.
- Lo que llega después de confirmar entra al primer mes sin confirmar, con su fecha real y la marca «de periodo anterior».
  **Cada envío entra en una sola lista** (D-15): lo garantiza un `unique` en la base.
- **Sin montos** (D-16): cantidades y detalle por municipio y fecha. `flete_por_envio` no se usa.
- **Una fila por envío**, con bultos totales y entregados; no hay facturación por bulto (D-13).
- Los **devueltos** van aparte, con motivo e intentos, y no suman (D-12).
- Una entrega corregida no suma y sale en **«Por revisar»** con su motivo, en frases fijas (D-11). Si el envío ya estaba en
  una lista confirmada, la lista no cambia: se avisa en ella y en «Por revisar» de la siguiente.
  Se avisa todo envío listado que hoy esté deshecho, sin comparar horas: así sale también la CORRECCION que se registró
  mientras se confirmaba.
- **Fecha que no es creíble:** un hecho cuyo mes está fuera de 2020 a 2099, o es posterior al mes en que se registró (con los
  10 minutos que se le aceptan al reloj del teléfono), no va a
  facturables ni a devueltos. Sale en «Por revisar» del mes en que se registró (o el primero sin confirmar), con el motivo
  `FECHA_NO_CREIBLE`: «Su fecha no es correcta: muy antigua o posterior a su registro». Un hecho corregido o una historia que
  no se lee, con una fecha así, conservan su motivo y van también al mes del registro. Así un año errado en un archivo no
  bloquea la confirmación de los demás meses.
- Confirmar **no pasa el envío a PREFACTURADO**: ese estado es de la fase 6.2.

### §10. Permisos
`reportes.ver`, `reportes.reenviar`, `facturables.ver` y `facturables.confirmar`: solo superadministrador y coordinador,
ámbito `lucg`. Bodega, repartidor y los roles externos no tienen ninguno. El interruptor usa `contratos.editar`. Las tablas
nuevas tienen `cuenta_id` y RLS solo interna.

### §11. R52 queda parcial (D-18)
La 4.2 entrega solo el correo. WhatsApp por enlace no se construye aquí: R52 queda **parcial** y se propone una fase nueva
para cerrarlo, **sin crearla**.

## Elecciones reversibles del plan (no las decidió el usuario)
- (a) Una entrega propia que IMILE confirma después se factura por la fecha de la propia. La liquidación a repartidores usa
  la fecha de IMILE, así que los meses pueden diferir.
- (b) El mes destino es el primer mes igual o posterior al del hecho, sin confirmar y posterior al último confirmado. Con
  diciembre confirmado, una entrega tardía de noviembre va a enero aunque noviembre no se hubiera confirmado.
- (c) `evento_facturable = DEVUELTO_REMITENTE` se rechaza en contratos nuevos o editados. Los viejos se leen y un devuelto
  nunca suma.
- (d) Un envío cuya historia no deriva no detiene el reporte: queda como diferencia `NO_DERIVABLE` («No se pudo leer su
  historia») y se avisa a Sentry sin datos personales. En facturables sale en «Por revisar».
- (e) La bandeja de conflictos no gana filtro por cuenta.
- (f) Un envío por revisar sale en una sola lista por motivo y evento: la corrección que lo deshizo o, si su historia no
  deriva, su último evento. Si ya quedó en «Por revisar» de una confirmada no se repite, y un evento nuevo lo vuelve a
  mostrar.
- (g) La recuperación del último día de un tramo cerrado, con su tope de 7 días.

## Límites conocidos
- Si el worker se cae un día entero y la cuenta sigue activa, los movimientos de ese día salen en el reporte siguiente y los
  pendientes de ese día no quedan en ningún documento.
- Si la cuenta ya se apagó, su último día sale tarde, hasta 7 días después, así que el correo final de D-19 puede llegar más
  de una mañana después del apagado. Pasados 7 días no sale: se avisa a Sentry sin datos personales y esos movimientos solo
  se ven en la consola.
- Un movimiento deshecho antes de informarse, y su CORRECCION, no se anotan como informados: anotar solo el primero daría una
  «Corrección» falsa al día siguiente. Lo mismo vale para una CORRECCION que no deshizo nada informado y para un envío
  terminado cuya historia no se lee. Si el envío ya terminó, se vuelve a leer en cada reporte mientras dure el tramo. Son
  casos excepcionales; no cambian lo que se informa.
- Una cuenta INACTIVA no recibe reportes, tampoco atrasados.
- **Excepción aceptada, solo en esa recuperación:** el reporte tardío del último día puede traer hechos de ese día o
  anteriores registrados después de apagar, con su marca, aunque la UI-SPEC (superficie 3, «Primer reporte y periodos
  apagados») deje fuera lo registrado con el reporte apagado. En los demás casos esa regla no cambia.
- El primer reporte no trae como movimiento lo registrado antes de activar; si sigue sin terminar, está en pendientes.
- Con el archivo de IMILE cargado después de las 7:00, el aviso de datos sale a diario y las entregas llegan un día tarde.
- Ningún flujo de la consola deshace hoy una entrega: «Por revisar» solo aparece en la práctica si se registra una
  CORRECCION por el servicio o si la fecha del hecho no es creíble (§9).
- Un envío con una fecha que no es creíble no se cobra solo: hay que corregir la entrega y registrarla otra vez por el
  servicio. El conector de IMILE todavía acepta esas fechas (`deferred-items.md` de 4.2), y una fecha futura deja el envío como
  pendiente en el reporte diario hasta ese día.
- **Mes sin facturables, con devueltos o envíos por revisar:** no se confirma ni bloquea, y `ENVIOS_POR_REVISAR` solo cuenta
  los del mes que se mira. Si noviembre solo tiene un devuelto y uno por revisar, al confirmar diciembre no se avisa de ellos y
  pasan a la lista de enero. No se pierden ni se cobran; la cuenta los ve dos meses después.

## Pasos humanos no bloqueantes de jaras97
- Poner el valor de prod de `TELEFONO_COORDINACION`, que da LUCG. Mientras falte, la parte de R54 en el reporte está
  incompleta.
- Decidir el nombre visible del remitente en prod (hoy «LUCG Actas»), que es el que verá la cuenta en el reporte.

## Alternativas descartadas
- **Cron diario a las 7:00:** un despliegue o una caída a esa hora dejaría el día sin reporte.
- **Marca de agua por `hora_servidor`:** pierde los eventos confirmados tarde.
- **Guardar la fecha del hecho en la proyección:** cambia la derivación, que D-11 pide no tocar.
- **Reconteo con las mismas consultas del reporte:** no probaría nada (D-17).
- **Reutilizar el periodo de liquidación para los facturables:** cierra todas las cuentas a la vez y es de repartidores.

## Consecuencias
+ Ningún movimiento se pierde ni se repite mientras el reporte está activo y el worker corre.
+ Un envío no se cobra dos veces, aunque falle el código.
− Dos vías de cálculo que hay que mantener de acuerdo.
− El mes de un envío en facturables puede no coincidir con el de la liquidación a repartidores.

## Enmienda 2026-12-28 (fase 5.1, ADR-040): la lista con valores

El texto anterior no se reescribe. Lo que sigue vale para las listas que se confirmen desde la 5.1; las confirmadas antes
no cambian, se siguen leyendo como contenido versión 1 y conservan «sin montos».

- **§8, hecho facturable.** No cambia. La devolución sigue sin ser hecho facturable y entra por los devueltos.
- **§9, valores (D-15 de 5.1).** Deja de regir «Sin montos» (D-16 de 4.2): la lista nueva muestra el valor de cada envío
  tomado de su precio guardado, el total y los avisos «sin tarifa» y «sin peso», en pantalla y en Excel. Los valores son
  pesos enteros antes de impuestos. Sigue sin ser factura ni prefactura, y `flete_por_envio` sigue sin usarse.
- **§9, contenido versión 2.** La versión 1 no se toca. La huella cubre los valores: si un precio cambia entre ver y
  confirmar, la lista cambió y no se confirma.
- **§9, devolución cobrable (D-13 de 5.1).** Los devueltos ya no «no suman» siempre: si la tarifa del envío trae valor de
  devolución, suma al total como devolución, sin contar como envío facturable. Sin ese valor no se cobra. Con un bulto
  entregado y otro devuelto se cobra solo la entrega.
- **§9, un solo cobro.** La base garantiza una sola fila cobrada por envío entre todas las listas. Lo ya cobrado como
  entrega sale después en «Devueltos» sin valor; lo ya cobrado como devolución que ahora sería entrega sale en «Por
  revisar» con el motivo `YA_COBRADO_EN_OTRA_LISTA`.
- **§9, corregido después de confirmar.** El aviso vale también para una devolución cobrada que una CORRECCION deshace: sale
  en la lista confirmada y en «Por revisar» de la siguiente, con el motivo `CORREGIDO_TRAS_CONFIRMAR`. Si el envío después
  se entrega, el motivo es `YA_COBRADO_EN_OTRA_LISTA`.
- **§9, mes solo con devoluciones cobradas.** Se confirma, y bloquea a los siguientes como cualquier otro: la
  confirmación, `MES_ANTERIOR_SIN_CONFIRMAR` y el mes inicial cuentan también las devoluciones con valor. Un mes sin nada
  que cobrar sigue sin confirmarse.
- **§9, avisos.** `ENVIOS_SIN_TARIFA` y `ENVIOS_SIN_PESO` avisan y no bloquean. Un devuelto sin tarifa cuenta en
  `ENVIOS_SIN_TARIFA`. Si un envío de la lista está en uso, 409 `LISTA_OCUPADA` y no se confirma nada (ADR-040 §8).
- **§10, permisos.** No cambian: facturables sigue siendo de superadministrador y coordinador, que también tienen
  `tarifas.ver`.
