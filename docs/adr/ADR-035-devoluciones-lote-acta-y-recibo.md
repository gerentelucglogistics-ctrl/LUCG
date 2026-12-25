# ADR-035: Devoluciones: decisión, lote, acta y recibo
**Estado:** Aceptada · **Fecha:** 2026-12-24 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 4.1
(CONTEXT D-01..D-18) · Enmienda ADR-018 (supuesto A1), ADR-024 y ADR-025 (el acta de devolución no tiene plazo) y ADR-033
§9 y §11 (permiso de bodega y motivo derivado); complementa ADR-004 (eventos inmutables), ADR-010 (catálogos por
migración), ADR-023 (estado por bulto), ADR-028 (documento congelado) y ADR-032 (entrega de IMILE)

## Contexto
- R50 pide lotes de devolución con acta. Un envío que no se entrega vuelve a su cuenta, y LUCG necesita probar qué
  devolvió, cuándo y a quién. El flujo es uno solo para todas las cuentas, IMILE incluida.
- La matriz ya tenía LOTE_DEVOLUCION (→ EN_DEVOLUCION) y DEVUELTO (→ DEVUELTO_REMITENTE), pero ningún flujo los
  registraba y no había fila desde RECIBIDO_BODEGA.
- La investigación (`04.1-RESEARCH.md`) encontró once contradicciones entre el CONTEXT, la interfaz aprobada y el código
  (C1 a C11). Su salida está en la tabla «Contradicciones resueltas».
- Sin estados operativos ni tipos de evento nuevos. Una fila nueva en la matriz (§9).

## Decisión
1. **«Por devolver» es un documento propio, no un evento (D-01, D-02, D-03, D-06).** Tabla `app.devoluciones`, una fila
   por decisión, con estado `POR_DEVOLVER`, `EN_LOTE` (al cerrar el lote) o `CANCELADA`, y una sola vigente por envío.
   - Decide el coordinador; nada entra solo a devolución, tampoco un envío con intentos agotados (D-01).
   - Se puede decidir sobre todo envío con al menos un bulto en un estado que admita LOTE_DEVOLUCION en la matriz, con o
     sin intento fallido (D-02). La lista de estados sale de la matriz, nunca se escribe a mano.
   - La decisión es del envío y abarca todos sus bultos que admitan la transición; los entregados no cambian (D-03).
     Con 2 bultos entregados y 1 devuelto, el envío termina ENTREGADO por la agregación vigente (ADR-023).
   - Se cancela, con motivo, hasta que se cierra el lote; cancelar quita sus bultos del lote abierto (D-06).
   - **Por qué no NOVEDAD_DECISION:** no tiene fila desde RECIBIDO_BODEGA, BLOQUEADO_BODEGA ni
     CON_DIFERENCIA_RECEPCION; desde DEVUELTO_BODEGA lleva a DISPONIBLE_ASIGNACION; la decisión no cambia el estado y se
     puede cancelar, y un evento es inmutable. Además, la observación puede traer datos personales y en una tabla propia
     se puede restringir.
   - «Devolver» se ofrece en «Novedades», en «Retenidos», en el detalle del envío y en la pantalla «Devoluciones», donde
     se escanean o pegan varias guías con un mismo motivo (D-05). La API dice qué acciones ofrecer (regla 5).
2. **Motivo y motivo CRC (D-04, C9, C10).** El motivo queda fijado al decidir.
   - Con intento fallido, sale de la causa del último INTENTO_FALLIDO y no se puede elegir otro. Sin intento fallido, el
     coordinador elige del catálogo `app.motivos_devolucion` (ADR-010): `SOLICITADO_POR_CUENTA`, `DANADO`,
     `FUERA_COBERTURA` y `OTRO`, que exige observación.
   - `motivo_crc` es siempre uno de los seis de HP-07: Desconocido, Rehusado, No reside, No reclamado, Dirección errada
     y Otros. Con causa, es el primero de sus alias que esté entre los seis; si no hay ninguno, «Otros»: «Apagado»
     (NO_CONTACTABLE) no es un motivo CRC. DIRECCION_INCORRECTA tiene tres y se usa «Dirección errada» (A2). Con motivo
     del catálogo, siempre es «Otros».
   - `motivo` (nombre de la causa o del catálogo) y `motivo_crc` viajan por separado en el evento, el acta y el Excel. El
     texto compuesto («Rechazado · CRC: Rehusado») se arma al mostrarlo o imprimirlo y no se guarda.
   - `OTRO` del catálogo es motivo «Otro motivo» y CRC «Otros». La observación libre no se imprime ni viaja en el evento:
     la descripción que pide la CRC es el nombre del motivo (ADR-024, minimización).
3. **Puerta única de asignación (D-01).** Un envío por devolver no se asigna: `_validar_rutas` rechaza ASIGNADO con 409
   `POR_DEVOLVER`, en toda puerta. La lectura de la hoja muestra el mismo resultado, pero es solo presentación.
   - El retorno de otro bulto de ese envío no registra la decisión automática REINTENTAR (ADR-033 §8): queda
     DEVUELTO_BODEGA y se puede incluir en el lote. «Novedades» no ofrece ni admite otra decisión.
   - Un bulto ya ASIGNADO cuando se decide no se desasigna solo: no admite LOTE_DEVOLUCION y sigue su ruta.
   - Al cerrar el lote la decisión deja de regir. Si después vuelve de la ruta otro bulto del envío y alguno ya está
     EN_DEVOLUCION o DEVUELTO_REMITENTE, el retorno tampoco registra REINTENTAR (motivo `DEVUELTO_EN_PARTE`): el bulto
     espera en DEVUELTO_BODEGA y decide el coordinador (D-01). La puerta de ASIGNADO no cambia: puede reintentarlo a
     propósito, o devolverlo con otra decisión.
4. **Lote por escaneo, uno abierto por cuenta (D-07, D-08).** Bodega escanea cada bulto; el lote es de una sola cuenta y
   la API rechaza lo que sea de otra cuenta o no esté por devolver.
   - Con el lote abierto, agregar o quitar un bulto es libre y no deja eventos. Al cerrar se registra un LOTE_DEVOLUCION
     por bulto, en una sola transacción, y el contenido queda fijo (D-08).
   - El cierre relee todo contra la base y se niega, sin escribir nada, si el lote está vacío, si a un envío le falta
     escanear un bulto devolvible, si una decisión se canceló o si un bulto cambió (por ejemplo, IMILE lo entregó).
   - **Orden de candados en todo el módulo: el lote, después los envíos ordenados por id.** El lote se toma siempre
     `for update`, también al leer y al quitar: con `for share`, dos lectores que quisieran subir el candado se
     bloquearían entre sí. Las lecturas de un mismo lote van en fila; las de lotes distintos, no.
   - **La espera por el lote tiene límite: 5 s.** Un cierre grande lo retiene varios segundos y cada petición que espera
     ocupa una de las 5 conexiones del proceso. Pasado el límite se responde 409 `LOTE_OCUPADO` sin escribir nada, y se
     repite con la misma clave. Un reenvío que llega durante un cierre corto sigue recibiendo su misma respuesta. El
     límite no alcanza a los demás candados ni al worker. El recibo y la subida del acta firmada hablan con Storage sin
     transacción abierta, y el recibo comprueba que el archivo existe sin descargarlo.
   - **Tope de bultos por lote: 250 (`MAX_BULTOS_LOTE`).** La medición del 2026-12-24 (plan 04.1-09) daba 500 y el
     contraste en dev, más abajo, lo bajó. 500 era el mayor
     de 500, 250 y 100 cuyo cierre dura 10 s o menos en local y 30 s o menos en el estimado de dev. El estimado suma a
     los segundos locales 3 ms por sentencia SQL; ese valor es supuesto y el plan 04.1-21 lo contrasta en dev. El
     estimado usa la peor de tres corridas, con un envío por bulto (el caso más caro) y sin contar el commit:

     | Bultos | Segundos en local (tres corridas) | Sentencias SQL | Por bulto | Estimado en dev |
     |--------|-----------------------------------|----------------|-----------|-----------------|
     | 100 | 0,85 · 0,81 · 0,97 | 1.519 | 15,2 | 5,5 s |
     | 250 | 2,14 · 2,13 · 2,80 | 3.769 | 15,1 | 14,1 s |
     | 500 | 4,63 · 5,21 · 6,00 | 7.519 | 15,0 | 28,6 s |

     La máquina (12 núcleos) tenía carga de otros procesos, entre 8,5 y 10,2, que alarga los segundos locales. Casi
     todas las sentencias son de `registrar_evento`, que no se cambia.
   - **Contraste en dev (2026-12-24, plan 04.1-21): el tope baja a 250.** En el e2e de dev, cerrar 20 bultos tardó
     2.134 ms (`cierre_ms`, del clic al aviso en la pantalla). Las horas de servidor de los eventos dan el costo por
     bulto: 54,9 ms al cerrar y 61,6 ms al confirmar el recibo; cerca de 1 s es fijo.

     | Bultos | Cierre estimado en dev | Recibo estimado en dev |
     |--------|------------------------|------------------------|
     | 250 | 14,8 s | cerca de 16 s |
     | 500 | 28,5 s | cerca de 32 s |

     Con 500 el recibo pasa del límite de 30 s y al cierre le queda 1,5 s de margen, en una extrapolación desde 20
     bultos. Con 250 los dos caben con holgura. Una devolución más grande va en dos lotes, cada uno con su acta. No se
     midió un lote de 250 en dev.
   - Con el tope alcanzado, leer otro bulto responde 409 `LOTE_LLENO` y no agrega nada. Se cuenta con el lote bloqueado,
     justo antes de insertar: con varios lectores a la vez el lote nunca pasa del tope.
   - Estados del documento: se guardan ABIERTO, CERRADO, LISTO_PARA_RECOGER, CON_SALIDA y ANULADO. CON_DIFERENCIAS,
     RECIBIDO y SIN_RECIBO se derivan al leer, porque una entrega de IMILE o un siniestro cambia los bultos sin pasar por
     el lote y un valor guardado quedaría viejo.
5. **Acta congelada en la fila del lote (D-10, D-17).** Se emite al cerrar, con la forma de `conteos_inventario`
   (ADR-028): contenido JSON canónico, huella sha256 y PDF que genera el worker. Un trigger impide cambiarla y la lectura
   verifica la huella.
   - Lleva guía, referencia, bulto, `motivo` y `motivo_crc`; nunca destinatario, teléfono, dirección ni observación.
   - Es la misma acta para todas las cuentas. La referencia de devolución del aliado es un campo opcional del lote que se
     puede llenar después; **no entra en la huella**. El Excel sale del contenido congelado (D-17).
   - El recibo se registra aparte y nunca modifica el acta (D-10).
6. **Salida y custodia (D-09, C11).** La salida se registra en el lote, no es un evento. Hay dos modalidades: la cuenta
   recoge en bodega (`CUENTA_RECOGE`, que pasa por LISTO_PARA_RECOGER) o LUCG envía con un transportador (`LUCG_ENVIA`,
   con nombre, placa y guía opcionales).
   - La custodia sigue siendo BODEGA hasta el recibo, como dice la matriz, aunque la carga la lleve un transportador. Es
     una limitación aceptada y la pantalla lo dice. No usa hojas de ruta ni viajes troncales.
   - La hora de salida no puede ser anterior al cierre ni, si la cuenta recoge, a la hora en que quedó listo para recoger:
     ya registrada no se corrige.
7. **Recibo por bulto con acta firmada (D-11, D-12, C1, C7).** El coordinador registra quién recibió, la fecha y una foto
   o PDF del acta firmada, en Storage privado con URL firmada. Ese registro genera un DEVUELTO por bulto recibido
   (→ DEVUELTO_REMITENTE, custodia REMITENTE). No hay aceptación tácita.
   - El nombre de quien recibió queda solo en el recibo, nunca en el evento, la auditoría ni la idempotencia (C8). La
     línea de eventos lo toma del recibo.
   - **Quién lo ve:** el nombre de quien recibió y la observación de la decisión, que pueden llevar datos personales,
     salen solo con `devoluciones.confirmar`, igual en la ficha del lote que en el detalle del envío (tarjeta y eventos).
     La fecha del recibo no es un dato personal: sale con `devoluciones.ver` en los dos sitios.
   - **Hora del recibo:** solo se pide la fecha. Para los cálculos es el final de ese día en Bogotá, con tope en la hora
     del servidor del evento (C7, A4).
   - **Diferencias:** lo que salió y no llegó sigue EN_DEVOLUCION hasta que aparece, con otro recibo y su acta firmada, o
     se declara el siniestro (D-12). Ejemplo: salen 20, la cuenta firma por 19; 19 quedan devueltos y 1 es diferencia.
   - **Siniestro:** se puede declarar sobre cualquier bulto EN_DEVOLUCION de un lote con salida, **con recibo o sin él**.
     Sin esa puerta, un lote perdido completo no terminaría nunca, porque un recibo exige al menos un bulto; así termina en
     SIN_RECIBO. Exige el valor cobrado por la cuenta (admite 0) y el motivo, que se guarda como `soporte`, tal como ya
     pide `registrar_evento` (C1). La plataforma nunca inventa el valor.
8. **Correo informativo (D-13).** La cuenta recibe un correo con el PDF cuando el lote sale o queda listo para recoger, uno
   solo por lote: la salida de un lote que ya estaba listo no manda otro, ni tampoco el recibo. Usa la cola de ADR-025 y
   los destinatarios de la cuenta. Si la cuenta recoge, el texto vale también después de la recogida, porque un reenvío
   puede salir tarde y el cuerpo no cambia entre intentos. **No corre ningún plazo ni hay aceptación tácita**, y el texto
   no lo menciona.
9. **Fila nueva en la matriz (D-14) y entrega de IMILE (D-15).**
   - `RECIBIDO_BODEGA · LOTE_DEVOLUCION · USUARIO → EN_DEVOLUCION · (igual) · H4`, «se devuelve sin clasificar», para
     todas las cuentas. Los envíos de IMILE suelen quedarse en RECIBIDO_BODEGA porque sus intentos ocurren en la app de
     IMILE. Clasificarlos solo para devolverlos sería un evento falso.
   - Una IMILE_ENTREGA sobre un envío en devolución mantiene la regla vigente: pasa a ENTREGADO, sale de lo pendiente del
     lote y el lote muestra «IMILE lo reportó entregado». El acta emitida no cambia. Sobre DEVUELTO_REMITENTE queda la
     marca de conflicto de hoy, sin cambiar el estado (D-15).
10. **Vencidos y corte del mes (D-16, C5, C6).** Los envíos vencidos en devolución siguen contando, con la multa
    corriendo hasta el recibo, en un grupo aparte «en devolución». La multa estimada suma los dos grupos. La regla queda
    «por confirmar: gerencia».
    - Al recibir, el envío sale del tablero con su multa: a diferencia de un entregado tarde, no queda en otra lista (C5).
    - **Un envío recibido dentro del mes, aunque estuviera vencido, no aparece en el cierre de ese mes.** Uno recibido
      después del corte **sigue contando al corte**: confirmar un recibo no baja los vencidos de un mes anterior (C6).
    - Un envío entra al grupo «en devolución» del corte cuando **todos** sus bultos tienen LOTE_DEVOLUCION o SINIESTRO y al
      menos uno tiene LOTE_DEVOLUCION, no con el primer lote. Es la misma regla del tablero (estado agregado
      EN_DEVOLUCION): un envío entregado en parte sigue en «vencidos». La investigación proponía el primer
      LOTE_DEVOLUCION; se cambió a propósito, para que el corte y el tablero no se contradigan.
    - La salida que mira el corte es la hora en que se resolvió el último bulto: su entrega, su recibo (§7) o su
      SINIESTRO, lo primero que ocurra en cada uno. Así un envío con un bulto entregado y otro devuelto deja de contar
      como pendiente. Solo vale si el estado actual es terminal: si una CORRECCION lo reabre, sigue pendiente.
    - Los cierres ya congelados no se recalculan (ADR-018): el campo nuevo es opcional y en ellos no existe.
11. **Permisos (D-07, D-11, C3).** El patrón de ADR-033 §9: abrir el permiso por evento y cerrar la puerta con el de la ruta.

    | Permiso | Roles | Uso |
    |---------|-------|-----|
    | `envios.devolver` | superadministrador, coordinador, bodega | Evento LOTE_DEVOLUCION |
    | `envios.confirmar_devolucion` | superadministrador, coordinador | Evento DEVUELTO |
    | `devoluciones.ver` | superadministrador, coordinador, bodega | Ver lo por devolver, los lotes y sus actas |
    | `devoluciones.armar` | superadministrador, coordinador, bodega | Abrir, escanear, cerrar, anular y registrar la salida |
    | `devoluciones.decidir` | superadministrador, coordinador | Decidir y cancelar |
    | `devoluciones.confirmar` | superadministrador, coordinador | Recibo, siniestro, acta firmada y reenvío del correo |

    Antes `envios.devolver` cubría los dos eventos. Se separan para que bodega no tenga, ni siquiera sin ruta, el permiso
    de confirmar un recibo.
12. **Sin cargos (D-18, C2).** La fase deja registrado qué se devolvió, cuándo y por qué, para 4.2 y H6. SINIESTRO aquí
    solo registra el evento: el cargo PERDIDO que describe el dominio es de H6, y el concepto `DEVOLUCION` del catálogo
    no se usa todavía.

### Contradicciones resueltas

| # | Contradicción | Salida |
|---|---------------|--------|
| C1 | La interfaz pedía solo un motivo para el siniestro; el servicio exige `valor_cobrado` y `soporte` | Se agrega «Valor cobrado por la cuenta» y el motivo va como `soporte` (§7) |
| C2 | El dominio dice que SINIESTRO genera el cargo PERDIDO; D-18, que no hay cargos | Solo el evento; el cargo es de H6 (§12) |
| C3 | Bodega cierra el lote (D-07) y `envios.devolver` no la incluía | Permiso por evento abierto y ruta cerrada (§11) |
| C4 | D-06 dice que con el lote cerrado solo queda la CORRECCION, y no hay puerta para hacerla | No se construye en 4.1; límite conocido y riesgo abierto |
| C5 | La multa corre hasta el recibo y después desaparece del tablero | Sale del tablero; el cierre del mes la conserva si estaba pendiente al corte (§10) |
| C6 | ADR-018 daba por menor el supuesto A1 | Se enmienda y se corrige el corte (§10) |
| C7 | D-11 pide una fecha y la regla 7 trabaja con horas | Final del día en Bogotá, con tope en la hora del servidor (§7) |
| C8 | La interfaz muestra quién recibió en la línea de eventos | Se lee del recibo, no del payload (§7) |
| C9 | «Su alias CRC»: una causa tiene tres y otra ninguno válido | Filtro por los seis de HP-07 y «Dirección errada» (§2) |
| C10 | «Otros con descripción» frente a la minimización de ADR-024 | La descripción es el nombre del motivo; la observación no se imprime (§2) |
| C11 | Custodia BODEGA con la carga en manos de un transportador | Se sigue D-09; limitación aceptada (§6) |

## Supuestos
- **A1 (contrastado en dev con 20 bultos):** el tope de 250 bultos por lote sale de las mediciones de §4. Lo supuesto
  que queda es que el costo por bulto no crece de 20 a 250.
- **A2 (adoptado):** «Dirección errada» para DIRECCION_INCORRECTA, «por confirmar: gerencia».
- **A3 (adoptado):** tope de 5 MB para el PDF del acta firmada.
- **A4 (adoptado):** el recibo cuenta al final de su día.
- **A5 (a comprobar):** la foto comprimida deja leer un acta firmada; se comprueba con un acta impresa.
- **A6 (adoptado):** las cuentas no ven lotes hasta 5.2.

## Límites conocidos
- **No hay puerta para corregir un lote cerrado (C4).** El modelo admite la CORRECCION, pero ninguna ruta de
  devoluciones la registra. La única puerta es aplicar un conflicto de sincronización de una entrega (ADR-034), que deja
  el bulto ENTREGADO. Si se necesita otra, es una fase nueva.
- **Un bulto que no aparece en bodega detiene la devolución de su envío.** El lote no se cierra si a un envío le falta
  escanear un bulto devolvible, y uno retenido lo es aunque no se encuentre. El resto del lote sí se cierra, quitando los
  bultos de ese envío, que sigue por devolver. No se debe digitar el código del que falta: el acta diría que viaja. El
  siniestro solo existe para lotes con salida. Falta decidir la regla (cerrar sin ese bulto o declararlo perdido en
  bodega); es de una fase nueva.
- **La modalidad no cambia después de LISTO_PARA_RECOGER:** un lote que la cuenta iba a recoger no pasa a envío con
  transportador.
- **Candados con `/sync/eventos`:** un lote de sincronización bloquea sus envíos en el orden en que llegan los ítems, no por
  id, y podría cruzarse con un cierre. Postgres aborta uno de los dos, sin datos a medias, y se reintenta.
- **Cancelar mientras se abre un lote:** cancelar bloquea el lote abierto de la cuenta y después el envío. Si no había
  lote y se abre uno en ese instante, con bultos de ese envío leídos por dos personas, los candados pueden cruzarse. Exige
  tres operaciones a la vez sobre el mismo envío. Postgres aborta una, sin datos a medias, y se reintenta.
- **Lotes cercanos al tope:** el cierre y el recibo completo tardan cerca de 15 s en dev (§4). Mientras tanto
  las demás peticiones sobre ese lote responden `LOTE_OCUPADO` y, si se acumulan, las otras rutas del proceso pueden
  esperar unos segundos por una conexión.
- **El recaudo PENDIENTE no se toca:** un envío con recaudo que se devuelve lo conserva PENDIENTE.
- **La decisión no sale en la línea de eventos,** porque no es un evento; la muestra la tarjeta «Devolución» del envío.
- **Las cuentas no ven lotes ni actas en la plataforma hasta 5.2 (A6);** reciben el PDF por correo.

## Alternativas descartadas
- **Registrar la decisión con NOVEDAD_DECISION o con un tipo de evento nuevo:** §1. Obligaría a agregar filas y a corregir
  eventos para cancelar.
- **Pasar a EN_DEVOLUCION al escanear:** D-08 lo prohíbe, y quitar un bulto exigiría una CORRECCION.
- **Tabla de actas aparte, como `actas_recepcion`:** hay un acta por lote y con el mismo número; basta su fila.
- **Guardar CON_DIFERENCIAS, RECIBIDO y SIN_RECIBO:** quedarían viejos con la siguiente importación de IMILE.
- **Aceptación tácita, como en recepción:** la prueba es el acta firmada (D-11).
- **Llevar el lote en una hoja de ruta o en un viaje troncal:** pide custodia propia; es de 5.4.

## Consecuencias
+ Un solo flujo para todas las cuentas, con un acta verificable y un recibo que prueba quién recibió cada bulto.
+ Ninguna puerta asigna un envío por devolver, y bodega no puede confirmar un recibo.
+ El cierre de mes deja de perder los envíos devueltos después del corte.
− Una fila más en la matriz y un permiso por evento más, en paridad con sus documentos.
− El tablero y el reporte de cierre ganan un grupo, y el Excel y el reconteo cambian con ellos.
− La regla de vencidos en devolución depende de lo que confirme gerencia.
