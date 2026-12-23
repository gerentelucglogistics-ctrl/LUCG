# ADR-034: Conflictos de sincronización y bandeja del coordinador
**Estado:** Aceptada · **Fecha:** 2026-12-18 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 3.5
(CONTEXT D-01..D-15) · Extiende ADR-030 §3-§4 (contrato de `/sync/eventos`) y ADR-031 §6 y §8 (documento del receptor y
evidencias); enmienda ADR-032 (marca de entrega propia); complementa ADR-004 (eventos inmutables), ADR-023 (estado por
bulto) y ADR-033 (cierre de ruta, FALTANTE, política de intentos)

## Contexto
- R43 pide la sincronización idempotente con bandeja de rechazados. Hasta 3.4, un ítem de la cola que el servidor
  rechaza (`HOJA_CERRADA`, `YA_EN_BODEGA`, `LO_TIENE_OTRO`, `YA_ENTREGADO`, `TELEFONO_DESACTIVADO`…) solo queda en «No
  se pudo subir» del teléfono; la respuesta idempotente guarda ids y códigos y el coordinador no se entera.
- El caso guía: el repartidor entrega sin señal, bodega cierra la hoja y el coordinador confirma FALTANTE (ADR-033 §8);
  después sube la ENTREGA, se rechaza `HOJA_CERRADA` y el hecho real de la calle se pierde.
- La investigación (`03.5-RESEARCH.md`) encontró tres hechos del código que el CONTEXT no ve:
  - `sync/servicio._procesar` hace `punto.rollback()` antes de devolver el rechazo: lo escrito dentro del SAVEPOINT del
    ítem desaparece (Pitfall 1). Además `TELEFONO_DESACTIVADO` sale antes de abrir el SAVEPOINT (Pitfall 2).
  - Una entrega aplicada por CORRECCION es invisible para los lectores de 3.3 (prueba de entrega, `entregado_en`, marca
    `entregado_por_lucg`, filtro de la prueba en `/envios/{id}`), que solo miran INTENTO_EXITOSO. No hay otra salida:
    `registrar_evento` rechaza un INTENTO_EXITOSO sobre una hoja CERRADA (Pitfall 3).
  - `app.evidencias_entrega.evento_id` es NOT NULL y FK a `app.eventos` (0024); un ítem rechazado no tiene evento
    (Pitfall 4).

## Decisión
1. **Clasificación de los rechazos (D-01).** Módulo `app/modules/conflictos/clasificacion.py` con tres conjuntos
   cerrados de códigos: `NEGOCIO`, `TECNICO` y `NO_ALCANZABLE` (tabla «Clasificación de códigos» de la investigación).
   - **NEGOCIO** (van a la bandeja): `SIN_HOJA`, `NO_EN_TU_HOJA`, `LO_TIENE_OTRO`, `TELEFONO_DESACTIVADO`,
     `HOJA_INVALIDA`, `HOJA_DE_OTRO_REPARTIDOR`, `HOJA_CERRADA`, `HOJA_SIN_SALIDA`, `NO_LO_TIENES`, `YA_ENTREGADO`,
     `YA_EN_BODEGA`, `TRANSICION_INVALIDA`, `CUSTODIO_INVALIDO`, los de la entrega (`RECEPTOR_NO_PERMITIDO`,
     `FIRMA_DELEGADA_NO_PERMITIDA`, `EVIDENCIA_REQUERIDA`, `RECAUDO_REQUERIDO`, `RECAUDO_DISTINTO`,
     `RECAUDO_YA_COBRADO`, `RECAUDO_NO_PERMITIDO`), los de la captura de la novedad y la reprogramación
     (`CAUSA_INVALIDA`, `NOTA_REQUERIDA`, `FECHA_ACORDADA_INVALIDA`, `FECHA_FUERA_DE_VENTANA`) y
     `REGLAS_CONTRATO_INVALIDAS` (que además va a Sentry: hay que arreglar el contrato).
   - `HOJA_SIN_SALIDA` y `TRANSICION_INVALIDA` son NEGOCIO (Pregunta abierta 3): el repartidor salió sin que bodega
     registrara la salida, o el bulto cambió de estado entre la descarga y la subida; ambos son hechos de la calle.
   - Los rechazos de captura son NEGOCIO por el criterio de D-01: la visita ocurrió, y el coordinador debe saber, por
     ejemplo, la fecha que se acordó aunque el REPROGRAMADO no entrara.
   - **TECNICO** (no van a la bandeja, van a Sentry): `TIPO_NO_ADMITIDO`, `PAYLOAD_INVALIDO`, `ITEM_REUTILIZADO`,
     `EVENTO_SIN_PERMISO`, `CORRECCION_SIN_PERMISO` y `BULTO_NO_ENCONTRADO` (A3: sin envío ni bulto no hay `cuenta_id`
     ni nada que aplicar). A Sentry va solo el código, el tipo y el id del ítem, nunca el payload.
   - **NO_ALCANZABLE**: códigos de `envios` que ningún manejador de la cola produce (`EN_PODER_REPARTIDOR`,
     `INTENTOS_AGOTADOS`, `ZONA_*`, `CORRECCION_INVALIDA`, `EVENTO_ID_REUTILIZADO`, que se traduce a `ITEM_REUTILIZADO`,
     etc.); se listan para que la guardia no falle.
   - **Guardia:** `tests/conflictos/test_clasificacion.py` recorre con `ast` los `errores.py` de `sync`, `entregas`,
     `novedades`, `envios` y `hojas_ruta` y exige que cada código esté en exactamente un conjunto y que ningún conjunto
     tenga códigos que ya no existen.
   - En ejecución, un código desconocido se trata como NEGOCIO y además se reporta a Sentry: es más seguro perder ruido
     que perder un hecho.
   - *Enmienda 2026-12-18 (WR-05 de la revisión de 3.5; decide el desarrollador principal en nombre de LUCG,
     opciones 1 + 2):* `TELEFONO_DESACTIVADO`, `SIN_HOJA` y `NO_EN_TU_HOJA` siguen siendo NEGOCIO y crean conflicto
     aunque no haya relación verificada entre el repartidor y el envío: exigirla perdería entregas tardías legítimas
     (hoja cambiada, teléfono revocado por error). La bandeja lo hace visible con dos avisos informativos que calcula
     la API (`CodigoAviso`, cambio aditivo): **`SIN_RELACION`** por cada bulto que nunca fue del repartidor del
     conflicto (ningún ASIGNADO a su ficha, ni CUSTODIA_REPARTIDOR ni TRANSFERENCIA con él como actor) y
     **`TELEFONO_REVOCADO`** una vez por conflicto (en su primer bulto) cuando el motivo es `TELEFONO_DESACTIVADO`.
     Solo con el conflicto ABIERTO; no bloquean Aplicar ni Descartar y no cambian `acciones_permitidas`.
2. **Tabla `app.conflictos_sync` (D-02, D-07).** Migración 0028. Columnas: `id` (uuid PK, sin default), `item_id`,
   `cuenta_id` (la del **envío real**, nunca del cliente; regla 1), `envio_id`, `bultos uuid[]`, `hoja_ruta_id` (hoja
   vigente del primer bulto al rechazar **si es del repartidor que reportó**; null si no tiene o si es de otro
   repartidor, CR-01 de la revisión de 3.5), `tipo`, `motivo`, `repartidor_usuario_id`,
   `dispositivo_id`, `lote_id` (primer lote en que llegó), `hora_dispositivo`, `hora_servidor` (default `now()`),
   `ultimo_en`, `veces`, `huella`, `payload` jsonb (completo **sin** el documento), `receptor_documento_tipo` y
   `receptor_documento` (columnas aparte, D-07), `estado` (`ABIERTO` | `APLICADO` | `DESCARTADO`, default `ABIERTO`),
   `resuelto_por`, `resuelto_en`, `motivo_resolucion`, con `check ((estado = 'ABIERTO') = (resuelto_en is null))`.
   - **RLS interna** (como `evidencias_entrega`, 0024): lee, inserta y actualiza solo `app.es_interno()`; la cuenta no
     la ve (D-04). **Grants por columna:** `revoke update, delete`; `grant select, insert`; `grant update (ultimo_en,
     veces, estado, resuelto_por, resuelto_en, motivo_resolucion, receptor_documento_tipo, receptor_documento)`.
   - **Trigger de transiciones:** la identidad es inmutable; ABIERTO → APLICADO | DESCARTADO una sola vez; el
     documento solo puede pasar a null.
   - Índices: `cuenta_id`, `(estado, hora_servidor)`, `envio_id`, `hoja_ruta_id` y uno parcial `where estado =
     'ABIERTO'` para el contador. La bandeja ordena por `hora_servidor`, nunca por `hora_dispositivo` (guardia de hora).
   - **No es un evento:** `app.eventos` no cambia y sigue inmutable (regla 2).
   - **Dónde se escribe:** **después** del rollback del SAVEPOINT del ítem, en un SAVEPOINT propio. Esto corrige la
     frase «en el mismo SAVEPOINT» de D-02: el rollback del ítem lo borraría (Pitfall 1). Si la escritura del conflicto
     falla, el ítem sigue rechazado. `TELEFONO_DESACTIVADO` pasa por el mismo camino en sus dos salidas (antes del
     SAVEPOINT y desde los manejadores, Pitfall 2).
   - `registrar` no escribe nada si no puede resolver el envío (por eso `BULTO_NO_ENCONTRADO` es técnico, A3).
3. **Un conflicto por ítem, idempotente (D-03).** El id es `evento_id_sync(usuario, ítem)` (uuid5 `usuario:ítem`, el
   mismo del evento). La **huella** es el sha256 del json canónico `{tipo, hora_dispositivo, payload}` (el mismo `_hash`
   de `core/idempotency.py`); va en columna aparte porque el documento se borra al resolver y la comparación debe seguir
   dando lo mismo.
   - **Un ítem con conflicto no se reprocesa nunca (A4):** antes del manejador y del corte de revocación, `previo`
     busca el conflicto. Misma huella → `veces + 1`, `ultimo_en = now()` y se responde `rechazado` con el **motivo
     original** y `conflicto = true`; otra huella → `ITEM_REUTILIZADO`.
   - `previo` lee el conflicto sin bloquearlo y cuenta el reenvío con `for update skip locked` (WR-03 de la
     revisión): la resolución bloquea conflicto → envío y el lote ya puede tener el envío bloqueado; esperar el
     conflicto invertiría el orden (deadlock). Un reenvío que llega mientras se resuelve no suma `veces`.
   - Así un conflicto APLICADO no se rechaza después con otro motivo (`YA_ENTREGADO`), y uno ABIERTO cuya causa
     desapareció no entra como INTENTO_EXITOSO dejando un conflicto huérfano (o una doble entrega al aplicarlo).
   - El `insert … on conflict (id) do update` queda como red de seguridad para dos lotes concurrentes; solo suma
     con la misma huella (`where huella = excluded.huella`): con otra, el segundo es `ITEM_REUTILIZADO` técnico,
     igual que por `previo` (WR-06 de la revisión).
4. **Contrato del lote (ADR-030 §3, D-03).** Campo **aditivo** `conflicto: bool = False` en `ItemSyncOut`: lo decide el
   servidor (regla 5), no rompe a un cliente viejo y no es un dato personal (la respuesta guardada sigue con solo ids,
   resultados, códigos y horas). `LoteSyncIn` no cambia.
   - Las respuestas guardadas antes de 3.5 no traen el campo; la app lo lee como `false` (comportamiento de 3.2).
   - Los ítems rechazados antes de 3.5 que un teléfono reenvíe en un lote nuevo se reprocesan y, si vuelven a
     rechazarse por negocio, crean conflicto. No hay migración de datos: no se reconstruyen conflictos viejos.
5. **Evidencias del ítem rechazado (D-09).** En 0028: `app.evidencias_entrega.evento_id` pasa a nullable, se agrega
   `conflicto_id uuid references app.conflictos_sync(id)` y el check `num_nonnulls(evento_id, conflicto_id) >= 1`; el
   trigger de 0024 se reescribe para incluir `conflicto_id` en la identidad inmutable.
   - `conflictos.registrar` declara las evidencias del ítem contra el conflicto (`evento_id` nulo). Misma ruta de
     Storage (`entregas/{cuenta_id}/{envio_id}/{sha256}.jpg`), mismo `POST /evidencias/{id}` verificado por sha256, sin
     endpoint nuevo.
   - Si las evidencias no se pueden declarar (lista inválida, id ya usado por otro ítem), el conflicto queda sin
     ellas y el ítem responde `conflicto = false` (WR-02 de la revisión): el teléfono las retiene como en un
     rechazo técnico en vez de subirlas para siempre con 404; el caso va a Sentry sin payload.
   - *Enmienda 2026-12-18 (WR-05, opción 2):* el conflicto de un ítem rechazado con `TELEFONO_DESACTIVADO` **no
     declara evidencias** (excepción a este punto para ese motivo): queda solo con el payload y, si el ítem traía
     fotos, responde `conflicto = false` por la ruta de WR-02, con aviso a Sentry la primera vez. Así un teléfono
     revocado no sube archivos a Storage sobre envíos ajenos. `POST /evidencias/{id}` no cambia (no se agrega un
     rechazo por teléfono revocado): sin declaración, la subida ya responde 404 `EVIDENCIA_NO_DECLARADA`. Los demás
     motivos declaran sus evidencias como antes.
   - Al aplicar no se copia nada: la prueba de entrega se une por `entrega_id` (= id del ítem). Al descartar las
     evidencias se conservan con el conflicto. El coordinador las ve con URL firmada (regla 6).
6. **Bandeja del coordinador (D-04, D-05).** Rutas, todas con `responses=` declarados (schemathesis en e2e-dev):
   - `GET /conflictos` (filtros por estado, `hoja_ruta_id`, `envio_id`), `GET /conflictos/resumen` (abiertos, con los
     mismos filtros, para el contador del menú y el «N conflictos» de la hoja y del envío), `GET /conflictos/{id}`
     (documento enmascarado, evidencias firmadas y avisos por bulto).
   - `POST /conflictos/{id}/resolucion` con `Idempotency-Key` (regla 4), ámbito `conflictos.resolucion`; cuerpo
     `{accion: APLICAR | DESCARTAR, motivo}` con motivo obligatorio de 1 a 500 caracteres (D-05).
   - Permisos de ruta `conflictos.ver` y `conflictos.resolver` = {superadministrador, coordinador}, ámbito lucg (D-04);
     bodega, repartidor y cuentas no los tienen. Aplicar exige además `envios.corregir` en el evento (doble puerta).
   - **APLICAR solo para ENTREGA** (D-06). NOVEDAD tardía, REPROGRAMADO, RUTA_INICIADA y CUSTODIA_REPARTIDOR solo se
     descartan; su nota, causa y fotos quedan visibles.
   - Errores estables (regla 8): `CONFLICTO_NO_ENCONTRADO` (404), `CONFLICTO_RESUELTO` (409, ya no está ABIERTO),
     `NO_APLICABLE` (409, el tipo no es ENTREGA) y `NADA_QUE_APLICAR` (409, todos los bultos ya están ENTREGADO).
   - La resolución bloquea la fila del conflicto (`for update`) y el envío (`bodega.comun.bloquear_envio`); dos
     coordinadores o dos clics no resuelven dos veces (Pitfall 5).
7. **Aplicar = CORRECCION por bulto (D-06, D-07).** Por cada bulto del ítem, `registrar_evento` (regla 3) de una
   CORRECCION de actor USUARIO (el coordinador) con id `uuid5(NAMESPACE_CONFLICTOS, "aplicar:<conflicto>:<bulto>")`
   (namespace propio: con el id del ítem el reenvío daría `ITEM_REUTILIZADO`) y payload:
   `estado_destino = ENTREGADO`, `custodia {tipo: DESTINATARIO}`, `motivo`, `conflicto_id`, `entrega_id` (= id del
   ítem), `hoja_ruta_id`, las claves de prueba del INTENTO_EXITOSO (`receptor_tipo`, `receptor_nombre`,
   `receptor_documento_tipo`, `receptor_documento`, `evidencias`, `gps` o `ubicacion_falta`, `observaciones`) y
   `corrige_evento_id` del FALTANTE del bulto si lo hay. Hora y dispositivo del ítem original (regla 7, D-06).
   - La credibilidad de esa hora (`hora_absurda`) se juzga como al rechazar el ítem (WR-04 de la revisión):
     FUTURA contra la `hora_servidor` del conflicto y ANTERIOR_A_ASIGNACION contra los ASIGNADO registrados hasta
     entonces. Una reasignación posterior no lleva la entrega a la hora del clic del coordinador.
   - La CORRECCION parte de `*` (única salida de un terminal) y no pasa por `_validar_rutas`: la hoja CERRADA no la
     bloquea. El envío deriva ENTREGADO o ENTREGADO_PARCIAL por agregación según los bultos del ítem.
   - **Avisos por bulto** calculados por la API (Pitfall 6): ENTREGADO **bloquea** (si son todos, `NADA_QUE_APLICAR`;
     si son algunos, esos se omiten con aviso); ANULADO, SINIESTRADO, DEVUELTO_REMITENTE o
     ENTREGADO_TRANSPORTADOR_TERCERO → aviso fuerte, se permite; DEVUELTO_BODEGA o DISPONIBLE_ASIGNACION → aviso «el
     bulto está en bodega»; ASIGNADO a otra hoja → aviso.
   - **Documento (D-07):** al aplicar, el documento pasa a la CORRECCION y en la misma transacción
     `receptor_documento` y `receptor_documento_tipo` del conflicto quedan en null: pasa, no queda copiado en la
     bandeja. Al **descartar** también se ponen en null; se conservan fotos, nota y causa. Nunca sale por la API: la
     bandeja muestra solo `enmascarar_documento(...)` y la CORRECCION entra en la lista de tipos con prueba de
     `/envios/{id}` (ADR-031 §6).
   - Auditoría: la de toda CORRECCION (`app.auditoria`), más quién, cuándo y motivo en el conflicto.
8. **Marca de entrega propia (enmienda de ADR-032; Pregunta abierta 1, A1).** `derivacion.aplicar` agrega
   `MARCA_ENTREGA_PROPIA` (`entregado_por_lucg`) en la rama CORRECCION cuando el actor es USUARIO y el payload trae
   `conflicto_id` y `estado_destino = ENTREGADO`.
   - Es **determinista por el payload** guardado, el mismo argumento que `fuera_cobertura`: re-derivar da lo mismo.
   - Ningún evento existente tiene `conflicto_id`, así que la re-derivación de dev no cambia (`just custodia-dev
     comparar` en el cierre de la fase).
   - Sin la marca, la IMILE_ENTREGA que traiga después el archivo de IMILE caería en `MARCA_CONFLICTO`.
   - **Lectores de entrega:** la prueba de entrega (`/envios/{id}/entregas`), `entregado_en` del seguimiento (con
     `app.hora_efectiva`) y el filtro de la prueba de `/envios/{id}` aceptan la «CORRECCION de conflicto»: `tipo =
     CORRECCION`, `payload ? conflicto_id` y `estado_destino = ENTREGADO`. La política de intentos no cambia (lee el
     estado del envío).
9. **Recaudo al aplicar (D-08; Pitfall 7, Pregunta abierta 2, A2).** Si el ítem traía `recaudo`:
   - Con el recaudo del envío **PENDIENTE** y el conflicto con hoja: RECAUDO_COBRADO por `registrar_evento` con id
     `uuid5(NAMESPACE_CONFLICTOS, "aplicar:<conflicto>:RECAUDO_COBRADO")`, el **valor que reportó el teléfono** (el
     dinero real), `medio EFECTIVO`, `entrega_id`, `conflicto_id` y `hoja_ruta_id` del conflicto. Queda en poder del
     repartidor de esa hoja aunque esté CERRADA; la legalización por envío de 3.4 ya admite CERRADA. La respuesta
     avisa si el valor difiere del monto (`RECAUDO_DISTINTO` como aviso, no como bloqueo).
   - Si el recaudo ya no está PENDIENTE, o el conflicto no tiene hoja, o su hoja no es del repartidor que reportó
     (CR-01: el efectivo nunca queda en poder de otro repartidor): no se cobra y la respuesta lo avisa.
   - La hoja **no se reabre**.
10. **Teléfono ante el rechazo (D-10, D-09).** En «No se pudo subir», un rechazo con `conflicto = true` dice «El
    coordinador lo revisa» y que no hay nada más que hacer. «Entendido» borra el ítem de la cola; sus fotos **no** se
    borran: dejan de estar retenidas y suben (Pitfall 12). Las fotos de un rechazado con conflicto suben aunque el ítem
    siga en la cola; las de un rechazado sin conflicto siguen retenidas como en 3.2. El teléfono no recibe la decisión
    del coordinador. Los rechazos técnicos siguen como en 3.2 (D-14 de 3.2).
11. **`reprogramar_hasta` (D-15).** Lo calcula la API con `intentos.politica` y `momento_del_dia`:
    - En la **ruta descargada**, por parada, simulando el INTENTO_FALLIDO de hoy (la novedad que se está registrando
      es un intento): el último día de hoy a hoy + `HORIZONTE_FECHA_ACORDADA_DIAS` en el que la política no queda
      agotada.
    - En la lista **«Novedades»** de la consola, por fila, sin simularlo (el coordinador no registra un fallido).
    - `None` = no queda fecha posible y la fecha la decide el coordinador; la app oculta el selector y lo dice.
    - `ventana_vence` viaja también, **solo para mostrarla**; el `max` de los selectores es `reprogramar_hasta`.
    - La API sigue rechazando `FECHA_FUERA_DE_VENTANA` como red de seguridad.
12. **Cierre de ruta (Pregunta abierta 4, D-04).** Solo el contador «N conflictos» con enlace en el detalle de la hoja y
    del envío; el resumen del cierre de ruta no cambia.
13. **IN-05 de 3.4 se corrige en el driver.** En `cola/sync.ts` se confirman los bultos aceptados **antes** de revertir
    los rechazados: el caso [RUTA_INICIADA aceptada, NOVEDAD rechazada] deja el estado local EN_RUTA.
14. **Compuerta H3 con teléfonos reales (D-11..D-14).** Bloquea el cierre y la promoción de 3.5 (D-11). Corre en dev con
    datos sembrados: cuenta de simulacro sin conector, envíos con direcciones reales de Urabá y destinatarios
    ficticios, repartidores de prueba (D-12). Un Android 14+ de gama baja o media y un iPhone con modelo y versión
    anotados en la evidencia (D-13, ADR-003). Guion completo en modo avión más un conflicto provocado (cerrar la hoja
    antes de subir una entrega) que llega a la bandeja y se aplica (D-14). El agente prepara, verifica por la API (0
    pérdidas, 0 duplicados, evidencias en Storage, `custodia-dev comparar` en 0) y escribe `verificacion.md`; el humano
    solo lleva los teléfonos. Nada contra prod (regla 9).

### Preguntas abiertas resueltas
- **1, ¿la CORRECCION aplicada pone `entregado_por_lucg`?** Sí (§8), con la enmienda de ADR-032 y prueba de
  re-derivación.
- **2, ¿qué hace Aplicar con el recaudo?** Con el recaudo PENDIENTE y hoja, cobra el valor del teléfono y avisa si
  difiere del monto; si no, no cobra y avisa (§9).
- **3, ¿`HOJA_SIN_SALIDA` y `TRANSICION_INVALIDA` van a la bandeja?** Sí, NEGOCIO (§1, D-01).
- **4, ¿el cierre de ruta avisa de los conflictos abiertos?** Solo el contador «N conflictos» en la hoja y el envío; el
  resumen del cierre no cambia (§12).

## Supuestos
- **A1 (adoptado):** la entrega aplicada lleva `entregado_por_lucg` para que el archivo de IMILE la confirme sin
  conflicto (§8; enmienda de ADR-032).
- **A2 (adoptado):** Aplicar cobra el valor reportado por el teléfono aunque difiera del monto, con aviso (§9).
- **A3 (adoptado):** `BULTO_NO_ENCONTRADO` es técnico: sin envío no hay `cuenta_id` ni nada que aplicar (§1).
- **A4 (adoptado):** un ítem con conflicto no se reprocesa nunca, esté ABIERTO o resuelto (§3).
- **A5 (adoptado):** ningún cargo de liquidación depende hoy de FALTANTE; una CORRECCION posterior al FALTANTE no deja
  cargos sin revertir.
- **A6 (adoptado):** los repartidores de e2e se amplían con un grupo propio para el spec del conflicto (WR-09 de 3.4),
  que en `dev` falla en vez de saltar.

## Límites conocidos
- Los teléfonos con la app de 3.4 retienen las fotos de los ítems rechazados hasta que se actualicen; mientras tanto el
  coordinador ve «faltan N evidencias» en el conflicto.
- Un conflicto sin hoja (`SIN_HOJA`, bulto sin hoja vigente, o bulto ya en la hoja de otro repartidor) no cobra el recaudo al aplicar; el coordinador lo resuelve
  con los flujos de recaudo existentes.
- El teléfono no recibe la decisión del coordinador (diferido, D-10). Los conflictos abiertos no vencen solos ni
  notifican (fuera de la fase).
- Cualquier repartidor con teléfono, o uno revocado, puede seguir sembrando conflictos sobre envíos ajenos (WR-05). Se
  acepta: no escriben eventos ni (el revocado) evidencias, la bandeja los marca `SIN_RELACION` / `TELEFONO_REVOCADO` y
  el coordinador decide. No hay tope de conflictos ABIERTO por repartidor (opción 3 de WR-05): se vigila por Sentry
  (los avisos «evidencias sin declarar TELEFONO_DESACTIVADO») y se agrega solo si se ve abuso, con su propia decisión.

## Alternativas descartadas
- **El conflicto como evento:** rompería la regla 2 (habría que «cerrarlo» con UPDATE o con eventos que no son del
  envío) y mezclaría un rechazo con la historia del bulto.
- **Registrar un INTENTO_EXITOSO al aplicar:** `registrar_evento` lo rechaza sobre una hoja CERRADA y sobre FALTANTE;
  forzarlo rompería la matriz. La CORRECCION desde `*` es la salida prevista.
- **Lista de motivos «de bandeja» en el cliente:** pone una regla de negocio en el navegador (regla 5) y una app vieja
  diría algo falso si el servidor reclasifica un código.
- **Reprocesar el ítem si el conflicto sigue ABIERTO:** si la causa desaparece, entra la entrega y queda un conflicto
  huérfano, o se registra dos veces al aplicarlo.
- **Escribir el conflicto dentro del SAVEPOINT del ítem:** el rollback lo borra (Pitfall 1).

## Consecuencias
+ Ningún hecho de la calle se pierde: todo rechazo de negocio queda en la bandeja con su prueba, y la entrega hecha sin
  señal después del cierre se aplica con prueba completa y recaudo en poder (R43, caso guía).
+ Se acaba el reintento infinito de `EVIDENCIA_NO_DECLARADA` para ítems rechazados.
+ El contrato de `/sync/eventos` solo gana un campo aditivo; los teléfonos instalados siguen funcionando.
− Una tabla nueva con RLS y trigger, y `evidencias_entrega.evento_id` deja de ser obligatorio.
− La entrega ya no es solo INTENTO_EXITOSO: los lectores de entrega aceptan la CORRECCION de conflicto y la derivación
  gana un caso (la marca por payload); fase crítica, ejecutor en opus y `custodia-dev comparar` en el cierre.
− La compuerta H3 depende de dos teléfonos reales y de una persona que los lleve.
