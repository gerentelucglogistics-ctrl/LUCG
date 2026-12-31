# ADR-040: Tarifas de la cuenta y precio del envío
**Estado:** Aceptada · **Fecha:** 2026-12-28 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 5.1
(CONTEXT D-01..D-22) · Enmienda ADR-036 (§8 a §10) y ADR-037 (indemnización); complementa ADR-004 (eventos inmutables),
ADR-010 (catálogos), ADR-011 (proyección protegida), ADR-012 (tarifa del repartidor), ADR-016 (orden de bloqueos) y
ADR-021 (vigencias)

## Contexto
- R60 pide tarifas por cuenta, zona, peso y servicio con historial. Hasta hoy la plataforma no sabe cuánto cobra LUCG por un
  envío, nadie registra el peso y los facturables van sin montos (ADR-036 §9).
- `app.tarifas_repartidor` es lo que LUCG **paga** (ADR-012) y no cambia. `flete_por_envio` del contrato es la base de la
  multa (ADR-018), no lo que se cobra.
- Fuera de la fase: portal (5.2), mostrador y envíos salientes (5.3), recogidas y troncales (5.4), recaudo (6.1),
  prefacturas e impuestos (6.2) y rentabilidad (6.5).
- La base es la migración `0034_tarifas` (R60).
- Los apartados dicen lo decidido por el usuario (D-01 a D-22 de CONTEXT) y las reglas que de ello se siguen. Lo que
  escogió el plan y se puede revertir está aparte, en «Elecciones reversibles».

## Decisión

### §1. Estructura y fórmula (D-01, D-02, D-04, D-11, D-14, D-17, D-18, D-20)
- Una tarifa da, para cada destino, cinco valores: **precio base** por envío, **kilos incluidos**, **kilo adicional**,
  **bulto adicional** y **devolución**.
- Precio = base + kilos adicionales × kilo adicional + bultos adicionales × bulto adicional.
  - Se cobra **por envío**; el bulto adicional cuenta desde el segundo y en cero es precio por envío (D-01).
  - Kilos adicionales = lo que el peso pasa de los incluidos, **redondeado hacia arriba**: el kilo empezado se cobra
    completo (D-02, D-18). No hay rangos de peso. Se calcula con `Decimal`, nunca con `float`.
  - Sin kilo adicional, el peso no cambia el precio. Con kilo adicional y sin peso registrado, se cobra la base y el envío
    queda «sin peso» (D-11): no frena la operación.
- El peso es **uno por envío** (`envios.peso_kg`), opcional; bodega puede corregirlo (D-10). `app.bultos.peso` sigue sin
  usarse.
- Los valores son **pesos enteros antes de impuestos** (D-17).
- **No hay recargo por valor declarado ni por recaudo** (D-14). El intento fallido no se cobra (D-13).
- Con entrega parcial se cobra el precio completo del envío, con todos sus bultos adicionales (D-20).
- El servicio es un catálogo por migración (ADR-010) con un solo código, `ULTIMA_MILLA`, «Última milla» (D-04).
- La fórmula vive en un solo lugar, en la API. Ni SQL ni la consola la repiten (regla 5).

### §2. Destino (D-03, D-22)
- El lugar es el **destino**; el origen no cuenta hasta la 5.3.
- Gana la excepción de la **zona**, luego la del **municipio**, luego el precio de **todos los destinos**.
- Una excepción **reemplaza los cinco valores**; no hereda ninguno. El precio de todos los destinos es **obligatorio** en
  cada revisión, y la base lo exige.
- **Envío sin municipio (D-22):** si la tarifa no tiene excepciones, paga el precio de todos los destinos; si tiene alguna,
  queda «sin tarifa» con el motivo `SIN_DESTINO` y la tarifa anotada, hasta que el coordinador le asigne la tarifa, que
  aplica el precio de todos los destinos.

### §3. Vigencia, revisiones y corrección (D-08, D-09)
- Las vigencias son días de Bogotá con los dos extremos incluidos, como los contratos (ADR-021). La primera tarifa puede
  empezar hoy y las siguientes desde mañana. **Nada es retroactivo** y dos vigencias de la misma cuenta y servicio no se
  traslapan.
- Una tarifa **vigente o cerrada** no se edita: se cierra y se crea la siguiente. Una **programada** se puede editar,
  también su fecha.
- Cada alta, edición o corrección es una **revisión** (`CREADA`, `EDITADA`, `CORREGIDA`) con sus valores, autor y hora. Las
  revisiones y sus valores son de solo agregar.
- **Corregir** es para un valor mal digitado (D-09): exige motivo, cambia valores y excepciones y **no cambia la vigencia**.
  Antes de aplicar, la API dice cuántos envíos cambian y entrega una huella; si al aplicar la huella es otra, no se aplica
  nada. Los envíos ya cobrados en una lista confirmada no cambian, y el valor anterior queda en el historial.

### §4. Fecha de aceptación (D-06, D-21)
La tarifa la decide el día de Bogotá en que LUCG acepta el envío.

| Caso | Día que decide |
|---|---|
| Cuenta que no es aliado | El de la creación de la guía |
| Aliado, primera recepción por escaneo | El de la hora del servidor |
| Aliado, `IMILE_LLEGADA` | El del Scan Time, sin pasar del día en que se registra |
| Aliado entregado sin llegada registrada | El de la entrega, **provisional** (D-21) |

- Un aliado que llega a un estado terminal sin llegada registrada usa el día de ese hecho, provisional. **`ANULADO` es la
  excepción:** no se aceptó nada y se queda sin fecha.
- Si la llegada aparece después, se busca otra vez la tarifa con la fecha real, queda una entrada en el historial y la fecha
  deja de ser provisional. No cambia si el envío está congelado (§7) o su tarifa se asignó a mano.
- **Si la llegada real cae antes de la primera tarifa, el precio pasa a «sin tarifa», con su rastro.**
- Una segunda recepción, tras deshacer la primera con `CORRECCION`, no cambia un precio ya dado.

### §5. Situación del precio (D-06, D-12)
`precios_envio.situacion_precio` dice si el envío tiene precio. **No es un estado del envío** y no entra en la máquina de
estados.

| Valor | Cuándo |
|---|---|
| `PRECIO_AL_LLEGAR` | Aliado anunciado que aún no se ha aceptado: no hay fecha con la cual elegir tarifa |
| `CON_PRECIO` | Hay tarifa y total. Un total de 0 es un precio |
| `SIN_TARIFA` | Ya se aceptó y ninguna tarifa le aplica, o falta el destino (§2). El total es nulo, nunca 0 |

- `PRECIO_AL_LLEGAR` existe porque entre la relación o la captura y la recepción no hay fecha de aceptación (D-06): el envío
  no tiene precio, pero tampoco le falta una tarifa. No sale en la lista por resolver ni en los avisos.
- Un envío sin tarifa **se opera igual** (D-12). El coordinador asigna una, con motivo, a los aceptados antes de la primera
  tarifa de su cuenta.
- La única causa guardada es `SIN_DESTINO`; las demás se derivan al leer.

### §6. Tarifa fijada (D-07, D-22)
- La tarifa se busca **por fecha solo en el primer precio** y al reemplazar una fecha provisional. Una cuenta que no es
  aliado usa la suya si estaba vigente el día de aceptación y, si no, la general; **un aliado nunca usa la general** (D-05).
- Cambiar el **peso** o la **zona**, o **corregir** la tarifa, recalcula con la **tarifa guardada** y su revisión actual,
  nunca con «la vigente ese día».
- La primera tarifa propia de una cuenta no cambia los precios ya dados con la general; los envíos sin precio aceptados
  desde su fecha sí toman precio.
- Un precio ya dado a un envío sin municipio **no se pierde** porque una corrección agregue excepciones: conserva el de
  todos los destinos.

### §7. El precio vive aparte del envío (D-07)
- El precio se guarda **con su desglose** en `app.precios_envio`, una fila por envío que **nace con él**, aun sin precio. No
  son columnas de `app.envios`: la política `cuenta_propia` de esa tabla dejaría el precio al alcance de las cuentas en la
  RLS, y corregir una tarifa tendría que bloquear envíos.
- Solo cambia con un recálculo, que deja entrada en `app.precios_envio_historial` (solo agregar), con causa `INICIAL`,
  `PESO`, `DESTINO`, `CORRECCION`, `ASIGNACION` o `LLEGADA`. El peso tiene su historial en `app.pesos_envio`.
- Precio y peso **no son eventos**: los eventos los ven bodega y las cuentas. El rastro va en esas tablas y en auditoría.
- **Congelado:** el precio de un envío cobrado en una lista confirmada no cambia, ni el de un devuelto que ya salió en una
  lista y sigue devuelto por completo (todos los bultos terminados, alguno devuelto y ninguno entregado). Si una
  corrección deshace esa devolución, el precio se pone al día con el peso y la revisión actual de su tarifa, con su
  entrada en el historial. La base rechaza cambiar el primero y borrar cualquiera; el segundo lo cuida la API.

### §8. Candados (D-09)
Todo el que escribe o decide con precios usa el candado de transacción `tarifas_cuenta`, propio y distinto del de las
tarifas del repartidor.

| Operación | Orden |
|---|---|
| Evento o corrección de peso | envío `for update` → `tarifas_cuenta` compartido → fila de precio |
| Alta, corrección y asignación | `tarifas_cuenta` exclusivo con `try` → filas de precio |
| Confirmar facturables | candado `facturables:{cuenta}` → cuenta y usuario `for key share` → calcular → envíos `for key share nowait`, por id → `tarifas_cuenta` compartido → volver a calcular → insertar |

- El exclusivo **no hace cola**: se intenta unas pocas veces y, si no se obtiene, 409 `TARIFAS_OCUPADAS` sin cambiar nada.
  Un exclusivo en cola cerraría ciclos de espera con las operaciones que registran eventos de varios envíos. PostgreSQL puede
  deshacerlos reordenando la cola, pero solo tras `deadlock_timeout` (1 s): la operación quedaría parada (medido en el plan 16).
- Alta, corrección y asignación **nunca tocan `app.envios`** ni insertan con llave hacia ella: pedirían `KEY SHARE`, que
  choca con el `for update` de un evento. Por eso la fila de precio nace con el envío y el historial apunta a
  `precios_envio`.
- Confirmar usa `nowait`: si un envío está tomado, reintenta y responde 409 `LISTA_OCUPADA`.

**S-8 resuelto: la corrección es síncrona** (medida del 2026-12-29). Corre en la misma petición y en una sola transacción: no
hay recálculo en el worker, ni recálculo «en curso», ni bloqueo de la confirmación por esa causa.
- Aplicarla tardó 0,19 s con 2.000 envíos, 1,13 s con 12.000 y 3,67 s con 36.000 (mediana de 3), con un límite de 10 s.
- **Los volúmenes y el límite son supuestos del investigador**, no requisitos.
- **La medida es local** y no incluye el COMMIT ni la red. Un ambiente 2,7 veces más lento pasaría de 10 s con 36.000 envíos:
  conviene probar una corrección grande en dev. El detalle está en `verificacion.md` de la fase.

**Comprobado al planear** en el código, sobre las operaciones que bloquean varios envíos:
- Bloquean **por id**: devoluciones (`decisiones`, `lotes`, `recibos`), la legalización del recaudo (`_legalizar`) y el
  regreso del vehículo (`_regreso`).
- **No** bloquean por id: `sync/servicio.py` (el orden del teléfono), `generar_cargos_cuenta` (el orden de la entrega, hasta
  200 envíos por transacción) y `revertir_y_regenerar` (el orden del cargo).
- No se revisaron las demás. **Por eso confirmar no puede esperar un envío mientras tiene otros.**

Dos reglas más:

**(a) Leer después del candado.** En READ COMMITTED la foto se toma al empezar la sentencia, antes de esperar. El candado va
solo en su sentencia, y toda tarifa o precio que decide algo se lee en otra posterior. Unir candado y lectura para ahorrar
una ida guardaría el precio de la revisión anterior sin ningún error.

**(b) La cuenta, antes del exclusivo.** Crear un envío toma `KEY SHARE` de `app.cuentas` por su llave foránea y luego espera
el compartido. Quien escribe una tarifa toma `for key share` de la cuenta **antes** del candado exclusivo, **nunca
`for update`**, y nada escrito con el exclusivo abre una llave foránea a otra cuenta.

### §9. Tarifa general y regla 1 (D-05)
- `app.tarifas_cuenta.cuenta_id` **nulo** es la tarifa general de LUCG, con su propio historial. Vale solo para las cuentas
  que no son aliados y no tienen tarifa propia; la base rechaza un precio de aliado con ella.
- Es la **segunda excepción a la regla 1** de CLAUDE.md, después de `app.pqr` (ADR-037 §2). Alcanza `app.tarifas_cuenta`,
  `app.tarifa_revisiones` y `app.tarifa_valores`, con la RLS activa y **solo interna**. El portal (5.2) agregará la
  lectura de cada cuenta.
- No se crea una cuenta ficticia «LUCG».

### §10. Envíos sin fila de precio (D-21)
- La migración crea la fila de los envíos que ya existen.
- Una **tarea periódica del worker** completa las que falten, también las de los envíos creados durante el despliegue, y
  reemplaza la fecha provisional de un envío que ya tiene llegada, salvo si está congelado o su tarifa se asignó a mano. Es
  también la que trata los envíos existentes en un estado terminal sin llegada.
- **El agente no corre nada contra prod.** El CLI de reportes no servía para esto porque se niega allí.

### §11. Facturables con valores (D-13, D-15)
- La lista muestra el valor por envío, el total y los avisos «sin tarifa» y «sin peso», en pantalla y en Excel, con un
  contenido versión 2. Las confirmadas antes no cambian y se siguen leyendo. No es factura ni prefactura y el envío no pasa
  a PREFACTURADO.
- La **devolución** se cobra solo si la tarifa trae ese valor (vacío: no se cobra). Con todo devuelto se cobra solo la
  devolución; con un bulto entregado y otro devuelto, solo la entrega (D-20).
- Un envío se cobra **en una sola lista**: la base lo garantiza sobre las filas cobradas. El detalle está en la enmienda de
  ADR-036.

### §12. Permisos y peso (D-10, D-16)

| Permiso | Quién | Para qué |
|---|---|---|
| `tarifas.ver` | superadministrador, coordinador | Tarifas, precio del envío y lista por resolver |
| `tarifas.editar` | superadministrador | Crear, editar la programada y corregir |
| `precios.resolver` | superadministrador, coordinador | Asignar tarifa |
| `envios.corregir_peso` | superadministrador, coordinador, bodega | Corregir el peso |

- Bodega y repartidor no ven precios (D-16). La RLS «interna» los incluye, así que **la API** omite precio, tarifa y la marca
  «sin tarifa» a quien no tenga `tarifas.ver`.
- Hasta la 5.2 **la API** no manda el peso a los usuarios de cuenta. **La base no lo impide:** `envios.peso_kg` se lee con la
  política `cuenta_propia`, y se acepta porque es un dato que la propia cuenta declara.
- Las tarifas, los precios y el historial de pesos sí los cierra la RLS: ninguna cuenta los lee.

### §13. Límites (D-03, D-19)
- Un **rol externo no puede registrar envíos** mientras el precio tenga RLS solo interna. La 5.2 lo resuelve antes de
  permitirlo.
- El **origen** entra en la 5.3, con una migración y otra búsqueda de la tarifa.
- `flete_por_envio` sigue siendo la base de la multa: no es la tarifa ni la reemplaza.
- La **indemnización legal** (PS-02, PS-03) sigue aplazada hasta que LUCG tenga servicio propio habilitado (D-19).

## Elecciones reversibles (no las decidió el usuario)
- (a) Una excepción reemplaza los cinco valores y el precio de todos los destinos es obligatorio.
- (b) Clasificar no deduce la zona antes: si la zona cambia el total, es un recálculo registrado.
- (c) Corregir no mueve la vigencia.
- (d) El día del Scan Time no pasa del día de registro, para que una fecha futura no elija una tarifa programada.
- (e) Corregir el peso de un envío congelado se permite y no cambia su precio.
- (f) Un candado global de tarifas, no uno por cuenta.
- (g) La corrección corre en la misma petición; la medición de la fase lo permitió (§8). Pasarla al worker no cambiaría la
  fórmula ni el modelo.

## Límites conocidos
- La fecha provisional puede elegir la tarifa siguiente cerca de un cambio de vigencia; la llegada la corrige.
- El archivo de llegada de IMILE no se usa como fuente de peso. Si la tarifa de IMILE cobra kilo adicional, sus envíos salen
  «sin peso» hasta que bodega los pese.
- La base permite insertar una excepción nueva en una revisión antigua: la API siempre crea una revisión nueva.

## Alternativas descartadas
- **Precio en columnas de `app.envios`:** lo leerían las cuentas y la corrección bloquearía envíos.
- **Calcular el precio al leer:** contradice D-07; lo que se vio no sería lo que se cobra.
- **Editar los valores en su lugar**, como la tarifa del repartidor: R60 pide historial.
- **Bloqueo exclusivo en cola**, como el de las tarifas del repartidor: ciclos de espera que paran la operación (§8).
- **Fórmula en SQL** para las correcciones grandes: la regla quedaría en dos lugares.
- **Lista aparte para devoluciones:** dos confirmaciones por mes y dos totales.

## Consecuencias
+ Lo que la cuenta ve es lo que se cobra, y cada cambio deja quién, cuándo y por qué.
+ Un envío no se cobra dos veces, aunque falle el código.
− Todo camino que acepta, pesa o zonifica un envío tiene que respetar el orden de candados de §8.
− La excepción a la regla 1 obliga a recordar `cuenta_id is null` en las consultas de tarifas.
− Una alta o corrección puede pedir que se intente de nuevo si hay envíos registrándose.
