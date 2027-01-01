# ADR-037: PQR, tablero Operación, indicadores y semáforo
**Estado:** Aceptada · **Fecha:** 2026-12-26 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 4.3
(CONTEXT D-01..D-17) · Enmienda ADR-015 (el semáforo no es un derivado guardado); complementa ADR-004 (eventos inmutables),
ADR-021 (reglas por vigencia), ADR-023 (estado por bulto), ADR-024 (minimización y primera llegada), ADR-029, ADR-030,
ADR-032, ADR-033, ADR-034, ADR-035 y ADR-036

## Contexto
- R51 pide PQR con responsable, plazo legal y resolución, y siniestros con valor declarado e investigación. R53 pide
  indicadores por repartidor, municipio y cuenta, y semáforo de vencimientos. R54 pide que la cuenta vea la novedad.
- Los datos operativos ya están en `app.eventos`. Lo nuevo son las PQR, el calendario de festivos y tres lecturas
  (tablero, indicadores y semáforo). Sin estados operativos ni tipos de evento nuevos.
- Fuera de la fase: portal (5.2), seguimiento y formulario público (5.5), montos, tarifas e indemnización (desde 5.1) y
  avisos por WhatsApp.
- Los apartados dicen lo decidido por el usuario (D-01 a D-17) y las reglas que de ello se siguen. Lo que escogió el plan y
  se puede revertir está aparte, en «Elecciones reversibles del plan».

## Decisión

### §1. PQR (D-01, D-02)
- La registra el coordinador en la consola, con el canal por el que llegó, quién reclama y la fecha en que se recibió. **El
  plazo corre desde esa fecha** (`recibida_en`), no desde que se digita (D-01).
- Dos grupos y cinco clases (D-02):
  - Servicio: PETICION, QUEJA y RECLAMO.
  - Datos personales: CONSULTA_DATOS y RECLAMO_DATOS.
- El envío es **obligatorio en RECLAMO** y opcional en las demás clases. Si hay envío, la cuenta sale del envío en el
  servidor, nunca de lo que mande la consola.
- La clase, la cuenta y el plazo los decide el servidor. La consola nunca manda `vence_en`.

### §2. PQR sin cuenta (excepción a la regla 1)
- `app.pqr.cuenta_id` **admite null**. Es una excepción a la regla 1 de CLAUDE.md («toda tabla de negocio lleva
  `cuenta_id` y RLS»).
- Motivo: una consulta de datos personales puede venir de alguien que no tiene envío ni cuenta (DP-06), y hay que
  registrarla y responderla con plazo.
- Límite de la excepción: la columna existe, la RLS está activa y es **solo interna**, y ninguna cuenta ve la fila. El
  portal (5.2) agregará su política de lectura.
- No se crea una cuenta ficticia «LUCG»: saldría en selectores, contratos y reportes.
- La excepción vale solo para `app.pqr` y `app.pqr_movimientos`.

### §3. Historial de la PQR (D-05)
- El historial vive en `app.pqr_movimientos`, **solo inserción** (registro, nota, responsable, corrección, respuesta,
  reapertura y siniestro). La base impide UPDATE y DELETE. `app.pqr` guarda el estado vigente.
- Ni `app.eventos` ni `app.auditoria` guardan el contenido. `app.eventos` es del envío y no se agregan tipos;
  `app.auditoria` no admite datos personales. La auditoría registra acción, ids, códigos y fechas.
- Esto reemplaza la idea de DP-06 de registrar el reclamo como evento.
- **Una PQR nunca se borra** (D-05): sin DELETE para la API.
- `cuenta_id` del movimiento es la de ese momento. Si se corrige la cuenta, lo anterior no cambia. En 5.2 la visibilidad
  debe salir de `app.pqr`, no del movimiento (DP-06).
- Nombre, contacto, descripción y notas no quedan en auditoría, idempotencia ni registros. Los adjuntos van a Storage
  privado y se sirven con URL firmada.

### §4. Respuesta y reapertura (D-04)
- Se registra la respuesta (texto, fecha, canal y adjunto opcional) y **con eso la PQR se cierra**. La fecha es la de
  entrega de la respuesta a la persona.
- LUCG responde por su canal habitual: **la plataforma no envía nada**.
- Si la persona recurre, la PQR se **reabre con un plazo nuevo** de `pqr_recurso_plazo_habiles` días hábiles (15 por
  defecto), contado desde la fecha en que recurrió. La respuesta anterior queda en el historial.

### §5. Siniestro desde la PQR (D-03)
- En un reclamo por pérdida o daño, la PQR guarda el valor declarado y las notas de la investigación. Si se confirma la
  pérdida, el coordinador declara el siniestro desde ahí.
- Se hace con el evento SINIESTRO existente, por `registrar_evento` (regla 3), y exige `envios.siniestro`.
- **Un `valor_cobrado` por bulto**, porque el evento es por bulto: un solo campo para varios bultos guardaría el total
  repetido. **Nunca se copia `valor_declarado`** en `valor_cobrado`, ni como valor inicial.
- `soporte` no lleva datos de quien reclama: el evento no se puede corregir ni borrar.
- Un bulto **ya entregado no se siniestra** (ENTREGADO es terminal). Un daño reclamado después de la entrega se investiga
  y se responde en la PQR, sin siniestro y sin CORRECCION.
- La PQR sigue abierta hasta que se registra la respuesta.
- **Sin indemnización** (D-03): LUCG no presta servicio propio habilitado; va desde 5.1. No se genera el cargo PERDIDO
  (es de H6, como en 4.1).

### §6. Días hábiles y plazos (D-02, D-17)
- Los festivos de Colombia se **calculan** en `app/modules/envios/festivos.py`, sin tabla ni dependencia (Ley 51 de 1983).
  Incluye el **9 de julio desde 2026** (Ley 2578), trasladado al lunes siguiente.
- No son hábiles los sábados, los domingos ni los festivos.
- El día siguiente a la recepción es el día 1. `vence_en` es una fecha de Bogotá: la PQR está vencida si hoy es posterior.
  Se guarda y no se recalcula, salvo reapertura o corrección de la clase o la fecha.
- **PQR por vencer: 3 días hábiles o menos.** La lista y el tablero usan el mismo tope.

| Clase | Días hábiles | De dónde sale |
|---|---|---|
| Petición, queja y reclamo | 15 | `pqr_plazo_habiles` del contrato vigente en `recibida_en`; sin cuenta o sin contrato, el valor por defecto |
| Reapertura | 15 | `pqr_recurso_plazo_habiles`, igual, desde la fecha en que recurrió |
| Consulta de datos personales | 10 | `app.parametros`: `datos_consulta_plazo_habiles` |
| Reclamo de datos personales | 15 | `app.parametros`: `datos_reclamo_plazo_habiles` |

Los plazos de datos personales no van en el contrato: los fija la ley, no la cuenta, y puede no haber cuenta.

### §7. Entregas en días hábiles: nada se recalcula (D-17)
- El calendario se aplica **al fijar la llegada**. Ninguna `fecha_limite` guardada se recalcula.
- El único lugar que la fija es `envios/servicio._fecha_limite`.
- Si una CORRECCION deshace todas las lecturas de un envío, la recepción siguiente es una **primera llegada nueva**
  (ADR-024 punto 11) y su plazo sale con el calendario nuevo.
- IMILE usa días calendario (`plazo_habiles: false`) y no cambia.

### §8. Semáforo de vencimientos (D-14, D-15)
- Tres niveles: vencido (`fecha_limite < ahora`), **por vencer** (faltan `semaforo_amarillo_horas` o menos, según el
  contrato de cada cuenta) y dentro del plazo. Sin fecha límite no hay nivel.
- Siempre se muestra con la fecha límite y el tiempo restante o transcurrido, nunca solo el color (D-14): tablero, lista de
  pendientes, detalle del envío, novedades, armado de la hoja de ruta y cada parada de la app.
- En la app viajan dos instantes, `fecha_limite` y `amarillo_desde`, **nunca un nivel**: un nivel envejece y cambiaría la
  versión de la ruta descargada.
- Comparar esos dos instantes en el teléfono es una **excepción acotada a la regla 5**: sin red no hay servidor. El teléfono
  no lee reglas del contrato. Usa la mayor entre su reloj y la última hora del servidor.
- Avisos solo en la consola: contador en el menú y el grupo «por vencer sin asignar» del tablero. Sin correos internos
  (D-15).
- El semáforo se calcula en vivo; no se guarda (enmienda de ADR-015).

### §9. Tablero «Operación» (D-06, D-07, D-08, D-09)
- Es un tablero nuevo y la primera pantalla del coordinador; el Tablero IMILE se conserva para la multa y el cierre de mes
  (D-06).
- Muestra todas las cuentas, con filtro por una y una tabla por cuenta (D-07).
- Arriba, lo que pide atención: vencidos, por vencer sin asignar, novedades sin decidir, intentos agotados y PQR por
  vencer o vencidas, cada uno con enlace a su lista. Debajo: en bodega, asignados, en ruta, entregados hoy y devueltos a
  bodega (D-08).
- Lo ven coordinador y superadministrador (D-09).
- Cada envío tiene **una sola situación** (vencido, por vencer, dentro del plazo, sin plazo o en devolución; en devolución
  manda sobre las demás). Cada cifra es **igual al total de su lista**: salen de la misma consulta.
- «Entregados hoy» cuenta por la hora del hecho.

**«Sin asignar»**: envío no terminal, fuera de devolución, con al menos un bulto no terminal, distinto de FALTANTE y sin
hoja vigente.

| Caso | ¿Sin asignar? |
|---|---|
| 1 de 3 bultos sin hoja | Sí: falta trabajo |
| Retenido (BLOQUEADO_BODEGA) | Sí: si está por vencer, alguien debe mirarlo |
| Volvió a bodega | Sí: RETORNO_BODEGA limpia la hoja |
| Aún no llega | Sí; la interfaz no dice dónde está |
| Por devolver | No: grupo aparte |
| Faltante | No: conserva su hoja y ya salió a buscarse |

### §10. Indicadores (D-10, D-11, D-12, D-13)
Cada fórmula lleva su fecha y la pantalla la dice (D-10). Se cuentan **bultos** y se atribuyen a quien los tuvo (D-12).

**Tramos.** Un tramo es el tiempo que una persona tuvo un bulto. No cuentan los eventos marcados como conflicto.

| Evento | Efecto |
|---|---|
| CUSTODIA_REPARTIDOR con hoja de ruta | Abre el tramo de quien recibe |
| CUSTODIA_REPARTIDOR sin hoja de ruta | Se ignora: es recogida (H5) |
| TRANSFERENCIA entre repartidores | Anula el tramo de quien entrega y abre el de quien recibe |
| INTENTO_FALLIDO | Suma intento y novedad, con el origen de su causa |
| INTENTO_EXITOSO | Suma intento; entregado; cierra |
| IMILE_ENTREGA con tramo abierto | Entregado por quien lo tenía; cierra; no suma intento |
| IMILE_ENTREGA sin tramo abierto, con un tramo no anulado que cubría la hora del hecho | Entregado por quien lo tenía; ese tramo cierra en entrega |
| IMILE_ENTREGA sin tramo que cubriera la hora del hecho | Entrega sin hoja de ruta |
| IMILE_ENTREGA que solo confirma la propia | No suma: ya está contada (ADR-032); si su hora es anterior, es la de la entrega |
| CORRECCION a ENTREGADO desde un conflicto | Entregado por quien tenía la hoja del conflicto, no por el actor |
| CORRECCION a ENTREGADO desde un conflicto sin hoja | Entregado por quien reportó el conflicto; su último tramo del bulto cierra en entrega |
| CORRECCION que saca de ENTREGADO | La entrega deja de contar y los tramos del bulto vuelven a como estaban antes de ella |
| RETORNO_BODEGA, FALTANTE, SINIESTRO | Cierra sin entrega |

**Conflicto sin hoja.** El conflicto no guarda hoja si al reportarlo el bulto ya no estaba en una de quien lo entregó
(se transfirió o volvió a bodega). La persona sale de `app.conflictos_sync.repartidor_usuario_id`, por el `conflicto_id`
del evento. Su último tramo del bulto cierra en entrega, también si una transferencia lo había anulado, y cuenta en sus
«Recibidos». El tramo abierto de otra persona, con hoja o sin ella, se anula si empezó desde la hora de la entrega (no
pudo recibirlo) y si no, cierra sin entrega.

**Hora de la entrega.** Es la menor entre la de la app y la de IMILE, la misma regla del detalle del envío y del tablero:
fecha «Entregados», decide si fue a tiempo y cierra el tramo.

Una **recepción** es (bulto, repartidor, día de Bogotá). Si vuelve y sale el mismo día con la misma persona es una; otro
día es otra. La misma persona es una sola, venga de un evento propio o de la equivalencia de IMILE. Los envíos distintos
se muestran al lado.

| Indicador | Numerador | Divisor | Fecha |
|---|---|---|---|
| Recibidos | Recepciones | — | Recepción |
| Entrega sobre recibidos | Recepciones cuyo tramo terminó en entrega, cualquier día | Recibidos | Recepción |
| Tasa de novedades | Recepciones con al menos un INTENTO_FALLIDO | Recibidos | Recepción |
| Novedades por origen | Recepciones con novedad de ese origen; una puede contar en dos | — | Recepción |
| Intentos | INTENTO_EXITOSO e INTENTO_FALLIDO del tramo | — | Recepción |
| Pendientes al cierre | Recepciones con el tramo abierto al terminar ese día; solo de días ya terminados | — | Recepción |
| Entregados | Bultos entregados, con y sin hoja | — | Entrega (hora del hecho) |
| Entregas sin hoja de ruta | Bultos con IMILE_ENTREGA sin tramo que cubriera su hora | — | Entrega |
| Cumplimiento de plazo | Bultos entregados a más tardar en su fecha límite | Bultos con límite en el rango y ya pasada | Fecha límite |

- Las **entregas de IMILE sin hoja de ruta** van en su columna: suman en entregados y en cumplimiento, pero no en «Entrega
  sobre recibidos». Nunca se inventa el divisor (D-11). No hay una hoja ni un informe aparte para IMILE.
- **Atribución del cumplimiento:** entregado a tiempo, a quien lo entregó; tarde o sin entregar, a quien lo tenía en el
  instante del límite; sin hoja de ruta, a tiempo o tarde, a la equivalencia del archivo de IMILE; si venció sin que nadie
  lo tuviera, solo sale por municipio y por cuenta, y la pantalla lo dice. Envíos anulados o sin plazo no entran.
- **Novedades por origen: los cinco del catálogo** (DESTINATARIO, REMITENTE, EXTERNO, LUCG y OTRO), no solo los tres que
  nombra D-13.
- **«Intentos» es por bulto, no por envío.** El contador del contrato (ADR-033 §6) cuenta uno por envío y día: un envío de
  3 bultos visitado una vez da 1 allá y 3 aquí. El texto dice «por bulto».
- **Tabla sin ranking, total, promedio ni color** (D-13, PR-11): orden alfabético, numerador y divisor junto a cada
  porcentaje (45 de 50, 90 %), rango de fechas libre y descarga en Excel; tablas iguales por municipio y por cuenta.
- **Ningún otro módulo lee estos números**: no alimentan liquidación, asignación ni sanciones (PR-11).

### §11. Cálculo en vivo y rango máximo
- Los indicadores se calculan **en vivo** sobre `envios.pasos`; no hay derivado guardado. Un derivado tendría que
  invalidarse con cada corrección, conflicto y archivo tardío de IMILE.
- La API limita el rango consultado a **31 días** (`MAX_DIAS_INDICADORES`). Se partió de 92 y la medición de la consulta
  completa no alcanzó.
- Una historia que no se puede derivar se cuenta y se avisa; no tumba la consulta.

Medición: 2026-12-26, `tests/operacion/medir_indicadores.py`, base local con RLS (`lucg_api`), tres repeticiones y 18
repartidores. «Lectura» = candidatos, historias y pasos; «completa» = `indicadores`: lo anterior más identidades, las tres
tablas y la respuesta en JSON. Había otros procesos en la máquina (carga media entre 2 y 4).

| Envíos en 92 días | Rango consultado | Envíos leídos | Eventos | Lectura p50 / máx. | Completa p50 / máx. |
|---|---|---|---|---|---|
| 30.000 | 92 días | 30.000 | 135.000 | 3,99 / 4,03 s | 5,29 / 5,43 s |
| 30.000 | 31 días | 10.114 | 46.002 | 1,45 / 1,45 s | 1,91 / 1,92 s |
| 55.000 (informativo, 600 al día, N01) | 92 días | 55.000 | 247.500 | 7,28 / 7,40 s | 10,02 / 10,05 s |

**El máximo queda en 31 días:** con 30.000 envíos, 92 días tardan 5,43 s (5,51 s en una segunda corrida) y pasan de 5 s.
Con 31 días son 1,92 s (2,00 s). `explain` de un rango de un día: usa `envios_fecha_limite_completo` en las dos corridas y
`eventos_cuenta_tipo_hora_efectiva` en todas menos en la de 55.000 de la segunda, donde el planificador eligió otro plan.

### §12. Novedad visible a la cuenta, R54 (D-16)
- El reporte diario (ADR-036) basta para el MVP. Esta fase solo comprueba de punta a punta que la novedad del primer intento
  fallido llega en el reporte. Sin correo por novedad ni vista de portal.
- R54 **queda parcial** hasta que el teléfono de coordinación esté en prod.

### §13. Permisos (D-09)
`operacion.ver`, `indicadores.ver`, `pqr.ver` y `pqr.gestionar`: solo superadministrador y coordinador, ámbito `lucg`.
Bodega, repartidor y los roles externos no tienen ninguno. «Declarar siniestro» exige además `envios.siniestro`. Bodega
sigue entrando por «Buscar envío».

## Elecciones reversibles del plan (no las decidió el usuario)
- (a) Estados de la PQR ABIERTA, REABIERTA y CERRADA (de un documento, no del envío), y campo `version` contra cambios
  simultáneos.
- (b) «Corregir datos» solo mientras no está cerrada: en ABIERTA corrige la fecha de recepción y en REABIERTA la del
  recurso.
- (c) La marca «Responde el aliado» se deriva de `cuentas.tipo`, y corre el mismo plazo.
- (d) Sin CUN: hoy no aplica (solo servicio propio, lo asigna el operador responsable) y **nunca se genera un número propio
  con ese nombre**. No hay columna.
- (e) El plazo del recurso (`pqr_recurso_plazo_habiles`) vale también para las PQR de datos personales.
- (f) Las fechas de PQR admitidas empiezan el 2020-01-01 y no pueden ser futuras.
- (g) Un bulto que venció en bodega sale por municipio y por cuenta, no por repartidor.
- (h) «Sin municipio» y «Sin repartidor identificado» van al final de su tabla.
- (i) Con un siniestro declarado, «Corregir datos» no cambia el envío ni saca la PQR de reclamo por pérdida o
  daño: el evento ya apunta a ese envío.
- (j) En la entrega de un conflicto sin hoja se recupera como recepción el tramo que la transferencia anuló, y se anula
  el de quien lo recibió desde la hora de la entrega.
- (k) Una entrega del archivo de IMILE cargada después de cerrar el tramo (FALTANTE para cerrar la hoja, por ejemplo) se
  atribuye a quien tenía el bulto a la hora del hecho y cuenta como entrega con recepción, no «sin hoja de ruta».

## Límites conocidos
- Una entrega por un transportador tercero (ENTREGADO_TRANSPORTADOR_TERCERO) no genera entrega en los indicadores:
  contaría en el divisor de «Cumplimiento de plazo» y nunca a tiempo, aunque «Entregados hoy» sí la cuente. Hoy ningún
  módulo emite ese evento; la regla se decide cuando se construya ese flujo.
- Con IMILE sin hojas de ruta, sus envíos salen todos «sin asignar» al acercarse el límite, y el contador puede ser alto.
- «Entregados hoy» se queda corto hasta que se carga el archivo de IMILE.
- No hay ampliaciones de plazo (una PQR ampliada saldría vencida) ni la marca «reclamo en trámite» del art. 15 de la Ley 1581.
- La retención de 3 años está documentada; no hay purga.
- Con el reloj del teléfono atrasado desde antes de descargar la ruta, no se sabe cuánto tiempo pasó.
- El sábado, el festivo del 9 de julio y las notas de suspensión de la Res. CRC 5050 quedan en
  `docs/dominio/riesgos-abiertos.md`.

## Pasos humanos no bloqueantes de jaras97
- Poner el valor de prod de `TELEFONO_COORDINACION`, que da LUCG.

## Alternativas descartadas
- **Cuenta ficticia «LUCG»** para las PQR sin cuenta: ensucia selectores, contratos y reportes.
- **Tabla o librería de festivos:** la tabla hay que cargarla cada año y, si se olvida, los plazos salen mal sin aviso; la
  librería agrega una dependencia por pocas líneas.
- **Guardar indicadores o el nivel del semáforo:** envejecen y obligan a invalidar.
- **Historial en `app.auditoria` o en `app.eventos`:** la primera no admite datos personales y el segundo es del envío.

## Consecuencias
+ Los plazos legales y el plazo de entrega usan el mismo calendario.
+ Ninguna cifra del tablero puede separarse de su lista.
− La excepción a la regla 1 obliga a recordar `cuenta_id is null` en cada consulta de PQR.
− La comparación del semáforo vive en dos lenguajes (API y app), atada por los mismos casos de prueba.

## Enmienda 2026-12-28 (fase 5.1, D-19): la indemnización no llega en una fase fija

El texto anterior no se reescribe. Donde el Contexto y §5 dicen que la indemnización va «desde 5.1», vale: **cuando LUCG
tenga servicio propio habilitado**. La fase 5.1 entrega las tarifas y el precio del envío (ADR-040), no la indemnización.
