# ADR-029: Hojas de ruta, vehículos, asignación por escaneo y confirmación del repartidor
**Estado:** Aceptada · **Fecha:** 2026-12-11 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 3.1
(CONTEXT D-01..D-18) · Complementa ADR-011 (proyección protegida), ADR-023 (estado por bulto) y ADR-028 (zona e
inventario); ADR-004 no cambia

## Contexto
- R40 pide hojas de ruta por repartidor y fecha, asignación por escaneo, confirmación de la recepción física y
  transferencias con red; R34 pide el catálogo de vehículos con sus documentos, el vehículo por defecto del repartidor,
  la salida con responsable y que el historial del envío conserve el vehículo de cada etapa. El regreso del vehículo es
  de 3.4 (cierre de ruta).
- La matriz ya admite todo lo que la fase necesita: `DISPONIBLE_ASIGNACION · ASIGNADO`, `REPROGRAMADO · ASIGNADO`,
  `ASIGNADO · CUSTODIA_REPARTIDOR → EN_PODER_REPARTIDOR (REPARTIDOR)`, `ASIGNADO · DESASIGNADO → DISPONIBLE_ASIGNACION`
  y `TRANSFERENCIA` sin cambio de estado desde EN_PODER_REPARTIDOR. La fase **no agrega estados, tipos de evento ni filas
  a la matriz**; `docs/dominio/transiciones.md` solo gana una nota.
- Nada sabía de hojas: ni la proyección del bulto (estado y custodia) ni el trigger `t_bultos_proyeccion` (0004).
  `envios.asignar` era solo del superadministrador y del coordinador, y D-08 pide que bodega asigne.
- La regla 1 de CLAUDE.md exige `cuenta_id` y RLS en toda tabla de negocio, pero un vehículo y una hoja son de la
  operación de LUCG y una hoja lleva bultos de varias cuentas. Precedentes de excepción acotada: `repartidores`
  (ADR-012) y `conteos_inventario` (ADR-028).
- La licencia del repartidor (documento `LICENCIA` de 2.1) no tenía categoría, aunque PR-13 la pide; y
  `repartidores.municipios` existe desde 0001 sin que nada la escriba.

## Decisión
1. **Tablas sin `cuenta_id`, solo internas (D-14, regla 1).** `app.vehiculos`, `app.vehiculo_conductores` y
   `app.hojas_ruta` no llevan `cuenta_id`: son de la operación de LUCG, como `repartidores` (ADR-012) y
   `conteos_inventario` (ADR-028), y una hoja cruza cuentas. RLS solo interna (`interno_*`) y las tres en
   `EXCEPCIONES_SIN_CUENTA` de `test_rls_completa.py` con esta justificación. Ningún rol externo las ve.
   - `app.vehiculos`: placa única (normalizada en mayúsculas, sin espacios ni guiones), tipo, capacidad en bultos,
     propietario (`LUCG`, `REPARTIDOR` o `PROVEEDOR`), `categoria_licencia_requerida`, `soat_vence`, `rtm_vence` y
     estado activo; no se borran, se desactivan.
   - `app.vehiculo_conductores`: conductores autorizados con `por_defecto` y un índice único parcial por repartidor
     (un solo vehículo por defecto, siempre entre sus autorizados). Al editar el vehículo las filas se reemplazan y el
     cambio queda en `app.auditoria`.
   - Catálogos con código estable y lectura global (regla 8): `app.tipos_vehiculo` (MOTO, CARRO, CAMIONETA, FURGON) y
     `app.categorias_licencia` (A1, A2, B1, B2, B3, C1, C2, C3) con la columna `incluye text[]`: las categorías que cada
     una habilita. La regla la aplica la API.
2. **Hoja vigente del bulto en la proyección (D-03, D-11, D-12, D-17; regla 3).** `app.bultos.hoja_ruta_id`
   (migración 0021, nula por defecto) es parte de la proyección: la escribe solo `registrar_evento`
   (`_actualizar_proyeccion`) y la protege `t_bultos_proyeccion` (un bulto nuevo nace con hoja nula; cambiarla sin
   evento falla). En la derivación, tolerante con lo guardado:
   - ASIGNADO y TRANSFERENCIA la **fijan** con `payload.hoja_ruta_id` (ausente o mal formado → nula).
   - DESASIGNADO la **limpia**.
   - Todo evento admitido que deja el bulto en un estado de `EN_INVENTARIO` o de `POR_RECIBIR` la **limpia** (cubre
     NOVEDAD_DECISION → DISPONIBLE de 3.4). *Corregido en 3.4:* esto **no** cubría RETORNO_BODEGA, porque
     DEVUELTO_BODEGA es del grupo «devueltos-bodega», no de `EN_INVENTARIO`; ver la enmienda al final de esta sección.
   - Cualquier otro la **conserva** (CUSTODIA_REPARTIDOR, los eventos de ruta de 3.3/3.4 y los terminales: 3.3 y 3.4
     cuentan entregados por hoja).
   - Re-derivar lo guardado nunca falla por la hoja: los ASIGNADO y CUSTODIA_REPARTIDOR sembrados en 2.2 sin payload
     dan hoja nula, igual que la columna. `custodia-dev comparar` compara también la hoja.
   - **Identificadores (Pitfall 12):** `hojas_ruta.repartidor_id` apunta a la ficha (`repartidores.id`), mientras que la
     custodia REPARTIDOR guarda `usuarios.id` (el actor que recibe). Para decidir «¿es mío?» se compara la custodia con
     `repartidores.usuario_id`, nunca con `repartidores.id`.
   - **Enmienda (fase 3.4, D-10, ADR-033 §2):** RETORNO_BODEGA **limpia** la hoja vigente:
     `derivacion._LIMPIAN_HOJA = {DESASIGNADO, RETORNO_BODEGA}`. La afirmación anterior de que la regla de
     `EN_INVENTARIO` ya lo cubría era incorrecta: hasta 3.4 el retorno conservaba la hoja. Los retornados de una hoja
     se cuentan por el payload `hoja_ruta_id` del evento RETORNO_BODEGA, nunca por `bultos.hoja_ruta_id`. FALTANTE
     conserva la hoja; `FALTANTE → RETORNO_BODEGA` la limpia. Re-derivación de dev igual (`custodia-dev comparar` con 0
     distintos; antes del ciclo 1 se comprueba que no hay bultos DEVUELTO_BODEGA con hoja, A9 de ADR-033).
3. **Payloads de los eventos de ruta (D-17), validados en `registrar_evento`.** Los valida `_validar_rutas` en el
   servicio, después de `_validar_bodega` y antes del custodio, dentro del mismo SAVEPOINT; así cualquier puerta futura
   (`/sync/eventos` de 3.5) hereda las reglas. **Nunca** la derivación (WR-02). Las reglas se aplican según el origen del
   bulto:
   - **ASIGNADO:** `{hoja_ruta_id, vehiculo_id, repartidor_id}`, iguales a los de una hoja existente no CERRADA.
   - **DESASIGNADO:** `{hoja_ruta_id}` igual a la hoja vigente del bulto. Caso «ASIGNADO sin hoja vigente» (un ASIGNADO
     alcanzado por `* · CORRECCION`, que no fija hoja, o sembrado sin payload): se desasigna **sin** `hoja_ruta_id`
     para poder liberarlo; con `hoja_ruta_id` en ese caso → `HOJA_INVALIDA`.
   - **CUSTODIA_REPARTIDOR desde ASIGNADO:** `{hoja_ruta_id, vehiculo_id}` de la hoja vigente del bulto, cuyo
     repartidor es el actor; si la hoja es de otro, `HOJA_DE_OTRO_REPARTIDOR`. Si ese ASIGNADO no tiene hoja vigente,
     `HOJA_INVALIDA`: primero hay que asignarlo a una hoja (se puede desasignar, no recibir).
   - **CUSTODIA_REPARTIDOR desde PENDIENTE_RECOGIDA** (acta de recogida, H5) sigue **sin hoja**, como la
     **TRANSFERENCIA troncal desde GUIA_CREADA**; con `hoja_ruta_id` en esos orígenes → `HOJA_INVALIDA`.
   - **TRANSFERENCIA desde EN_PODER_REPARTIDOR:** `{hoja_ruta_id, vehiculo_id, entrega_repartidor_id}` con la hoja
     del actor no CERRADA. `entrega_repartidor_id` es el `usuarios.id` del custodio anterior (el mismo tipo que
     `custodia_id` de la custodia REPARTIDOR, no `repartidores.id`) y debe coincidir con el `custodia_id` de la
     proyección antes del evento; si no, `HOJA_INVALIDA`. Una TRANSFERENCIA con `hoja_ruta_id` desde otro estado se
     rechaza (Pitfall 5: la fila H5 llevaría el bulto al viaje troncal).
   - **Nunca `custodia_id` en la transferencia** (Pitfall 6): la derivación lo leería como el nuevo custodio. Con
     `custodia_id` → `HOJA_INVALIDA`.
   - *Nota 2026-12-12 (revisión de 3.1, WR-05):* la regla «hoja de hoy (Bogotá) no CERRADA» de §7 la aplica también
     el servicio, no solo la pantalla del repartidor: CUSTODIA_REPARTIDOR desde ASIGNADO exige que la hoja vigente
     del bulto sea de hoy y no esté CERRADA, y TRANSFERENCIA desde EN_PODER_REPARTIDOR, que la hoja de quien recibe
     sea de hoy. Hoja de otro día → `HOJA_INVALIDA`; CERRADA → `HOJA_CERRADA`. No se recibe en la hoja de otro día:
     un bulto asignado a la hoja de mañana se recibe mañana, y uno que quedó en la de un día pasado se desasigna y
     se reasigna.
   - Códigos estables: `HOJA_INVALIDA` 422, `HOJA_DE_OTRO_REPARTIDOR` 409, `HOJA_CERRADA` 409.
   - Orden de las comprobaciones: permiso → idempotencia → matriz → bodega → rutas → custodio. Consecuencias del orden
     (rutas antes que custodio): el superadministrador o un usuario sin ficha que intenta recibir un bulto ASIGNADO de
     una hoja o transferirse uno ve `HOJA_DE_OTRO_REPARTIDOR` en lugar de `CUSTODIO_INVALIDO`, y una TRANSFERENCIA con
     `custodia_id` ve `HOJA_INVALIDA`. Las pruebas que cambian por eso llevan el comentario «ADR-029 §3» (lista cerrada
     del plan 07).
4. **Aptitud del vehículo y del conductor en la fecha de la hoja (D-15, D-16).** Función pura (`vehiculos/aptitud.py`,
   sin reloj ni base) evaluada contra **la fecha de la hoja**, no contra hoy, al crear la hoja, al cambiar el vehículo y
   otra vez en la salida (los documentos pudieron cambiar).
   - Bloquean (el día del vencimiento todavía sirve, A2):
     - SOAT sin fecha o con `vence < fecha`: `SOAT_SIN_FECHA`, `SOAT_VENCIDO`.
     - RTM sin fecha o con `vence < fecha`: `RTM_SIN_FECHA`, `RTM_VENCIDO`.
     - Vehículo inactivo: `VEHICULO_INACTIVO`; conductor fuera de los autorizados: `CONDUCTOR_NO_AUTORIZADO`.
     - Licencia ausente, vencida o de una categoría que no `incluye` la requerida por el vehículo: `LICENCIA_AUSENTE`,
       `LICENCIA_VENCIDA`, `LICENCIA_CATEGORIA`.
   - Avisan (no bloquean), con `documentos_aviso_dias` de 2.1: `SOAT_POR_VENCER`, `RTM_POR_VENCER` y, con la misma
     regla por D-16, `LICENCIA_POR_VENCER`.
   - Respuesta 409 `VEHICULO_NO_APTO` con la lista de motivos como códigos (sin placas ni nombres en el mensaje); la
     consola los traduce.
   - Es **requisito legal** (PS-06, PR-13, PR-14), no sanción por desempeño (PR-11). La licencia gana `categoria` en la
     ficha del repartidor (opcional en el esquema, exigida por esta regla).
5. **Estados de la hoja y unicidad (D-05, D-06, D-17).** ABIERTA → EN_CURSO → CERRADA, **guardado** en
   `hojas_ruta.estado` y protegido por un trigger de transiciones (como `app.conteo_congelado` de 0020): solo
   ABIERTA → EN_CURSO (con salida) y EN_CURSO → CERRADA; `repartidor_id`, `fecha`, `creada_por` y `numero` inmutables;
   `vehiculo_id` cambiable solo en ABIERTA. CERRADA queda prevista y la escribe 3.4 con el regreso (ver la enmienda de abajo). Una hoja por (repartidor, fecha de
   Bogotá), con unicidad en la base; la recarga se asigna en la misma hoja, también EN_CURSO. La **salida** es una marca
   de la hoja, sin evento del envío: `salida_autorizada_por`, `salida_en` (servidor, UTC), `salida_hora_dispositivo` y
   `salida_km` opcional, y pasa la hoja a EN_CURSO; queda en `app.auditoria`. El historial del envío conserva el
   vehículo de cada etapa por `vehiculo_id` en el payload de ASIGNADO, CUSTODIA_REPARTIDOR y TRANSFERENCIA.
   - **Enmienda (fase 3.4, D-12, ADR-033 §8): el regreso y CERRADA.** El **regreso** es la marca espejo de la salida,
     sin evento del envío: `regreso_recibido_por`, `regreso_en` (servidor, UTC), `regreso_hora_dispositivo` y
     `regreso_km` opcional (≥ 0 y ≥ `salida_km` si los dos existen), escritos una sola vez por el trigger de
     transiciones, con el check `(estado = 'CERRADA') = (regreso_en is not null)`. Registrarlo pasa la hoja de EN_CURSO
     a CERRADA; exige cero bultos sin resolver (`CIERRE_CON_PENDIENTES`) y desasigna en la misma transacción los
     ASIGNADO sin recoger. Queda en `app.auditoria` (`HOJA_REGRESO`). Con la hoja CERRADA la API rechaza lo que suba
     después (`HOJA_CERRADA`) y el retorno solo admite bultos FALTANTE de esa hoja.
6. **Permisos (D-08).** `envios.asignar` se amplía a bodega: {superadministrador, coordinador, bodega}; ASIGNADO y
   DESASIGNADO siguen con `envios.asignar` y CUSTODIA_REPARTIDOR y TRANSFERENCIA con `envios.custodia_repartidor`
   (permisos por evento de 2.2). Permisos nuevos de las rutas de la API, todos solo internos (ámbito `lucg`):
   `vehiculos.ver` {S, C, B}, `vehiculos.editar` {S, C}, `hojas_ruta.ver` {S, C, B}, `hojas_ruta.crear` {S, C},
   `hojas_ruta.asignar` {S, C, B}, `hojas_ruta.salida` {S, C, B} y `hojas_ruta.mia` {S, R}. El repartidor no arma
   hojas ni asigna. Ningún permiso de rechazo.
7. **Driver en línea (D-01..D-04).** Pantalla mínima en `apps/driver` con sesión real del repartidor, sin cola sin
   conexión ni instalación (3.2 la extiende sin rehacerla); cada escritura lleva `Idempotency-Key` (regla 4).
   - La hoja del repartidor se resuelve por el usuario de la sesión (`repartidores.usuario_id = principal.user_id`),
     **nunca** por un id que mande el cliente.
   - La lectura usa `identificar_bulto` con `elegir_por_guia=False`: la guía de un envío de varios bultos pide el rótulo
     de la caja; la custodia se certifica caja por caja.
   - **Recepción en una sola llamada** (`POST /hojas-ruta/mia/recepciones`, D-02): la API lee y, si el bulto está
     ASIGNADO en la hoja del repartidor, registra CUSTODIA_REPARTIDOR con el repartidor como actor; lo no escaneado
     sigue ASIGNADO con custodia BODEGA.
   - **Transferencia en dos pasos** (D-03): lectura `TRANSFERIBLE` → `POST /hojas-ruta/mia/transferencias`; solo desde
     EN_PODER_REPARTIDOR de **otro** repartidor y con hoja de hoy (Bogotá) no CERRADA del que recibe; el bulto pasa a
     la hoja de quien recibe. Exige red.
   - **Sin botón ni dato de rechazo (D-04, PR-11).** No existe rechazo registrado ni indicador por repartidor: si no
     quiere llevar algo, no lo escanea y el coordinador lo desasigna o reasigna. Los únicos bloqueos de la fase son
     legales (SOAT, RTM, licencia, conductor autorizado).

### Preguntas abiertas resueltas
- **P1, desasignar o mover un bulto «sin zona»:** se conserva `ZONA_REQUERIDA` de 2.5 (ADR-028 §1) al desasignar o
  mover; bodega se valida antes que rutas. La consola traduce el 422 a «corrija la zona primero».
- **P2, lectura y escritura en el driver:** recepción en una sola llamada (velocidad en campo) y transferencia en dos
  pasos (lectura `TRANSFERIBLE` → `POST /hojas-ruta/mia/transferencias`), porque es un cambio de responsable entre dos
  contratistas y evita transferencias por un escaneo accidental.
- **P3, requisitos de la salida:** exige al menos un bulto EN_PODER_REPARTIDOR (`SALIDA_SIN_BULTOS` si no), avisa los
  ASIGNADO sin recibir (`ASIGNADOS_SIN_RECIBIR`) y re-evalúa la aptitud.
- **P4, cambiar el repartidor de una hoja:** no se cambia; se crea otra hoja. No hay anulación de hojas; solo se cambia
  el vehículo en ABIERTA. Las pruebas e2e y la compuerta usan obtener-o-crear.
- **P5, municipios del repartidor:** `municipios` entra en la ficha del repartidor; con la lista vacía no hay aviso
  `ZONA_FUERA` (sin comparación).
- **P6, fechas de hoja:** de hoy a hoy + 7 días en Bogotá, nunca pasadas; fuera de ese rango, 422 `FECHA_INVALIDA`.
  - *Nota 2026-12-12 (revisión de 3.1, WR-04):* una hoja que quedó ABIERTA o EN_CURSO de un día ya pasado tampoco
    admite asignaciones, movimientos hacia ella ni la salida: 422 `FECHA_INVALIDA`. El repartidor solo ve y recibe
    la de hoy (§7), y la aptitud de la salida (§4) se evalúa en la fecha de la hoja, que así nunca es anterior al
    día de la salida.
- **P7, quién registra la salida:** permiso propio `hojas_ruta.salida` para superadministrador, coordinador y bodega
  (bodega despacha).

### Supuestos
- **A1:** jerarquía de licencias: A2 incluye A1 (verificado, fuente secundaria); B1 ⊂ B2 ⊂ B3; C1 incluye B1, C2
  incluye B2 y C3 incluye B3. **Supuesto para B y C, validar con abogado (PR-13).** La columna `incluye` es un catálogo
  corregible por migración.
- **A2:** el SOAT y la RTM sirven todo el día de su vencimiento (`vence < fecha` = vencido). Si no, se corrige con `<=`.
- **A3:** formato de placa `AAA00A` (moto) y `AAA000` (carro); si aparece otra forma, la validación se relaja con ADR.
- **A4:** tipos de vehículo iniciales MOTO, CARRO, CAMIONETA, FURGON; se agregan por migración (catálogo).
- **A5:** en prod no hay bultos ASIGNADO hoy; si los hubiera, quedan con hoja nula, no se ven en ninguna hoja y se
  desasignan y reasignan.
  - *Nota 2026-12-12 (revisión de 3.1, WR-03):* desde la consola, desasignar uno de esos bultos manda el
    DESASIGNADO sin `hoja_ruta_id` (§3), y leerlo para asignar lo da ASIGNABLE: asignarlo registra DESASIGNADO sin
    hoja y ASIGNADO a la hoja en la misma transacción. Mover no aplica (no hay hoja de origen: `HOJA_INVALIDA`).
- **A6:** el usuario repartidor de las pruebas E2E en dev tiene ficha con `usuario_id`; si no, la compuerta la crea.
- **A7:** las variables de Vercel del driver y CORS ya cubren el driver en dev (lo usa el prototipo); si no, ajuste de
  infraestructura en dev antes del e2e.

## Alternativas descartadas
- **Tabla `hoja_ruta_bultos` escrita por el módulo de rutas:** podría divergir de los eventos y no la cubriría la regla
  3; la proyección da atomicidad con el evento y la verificación de `comparar`.
- **Derivar la hoja en cada lectura desde `app.eventos`:** una subconsulta lateral por lectura en la pantalla caliente
  del escaneo.
- **Vehículos y hojas con `cuenta_id`:** una hoja mezcla bultos de varias cuentas y el vehículo es de la operación.
- **Estado de la hoja derivado:** las listas necesitarían subconsultas; con columna y trigger filtran directo.
- **Validar los payloads en la derivación:** re-derivar los eventos sembrados sin hoja fallaría (WR-02).
- **Botón de rechazo o registro de «no recibidos» por repartidor:** prohibido por PR-11 y D-04.
- **Bloquear la asignación por zona, vencimiento o capacidad:** son avisos (D-10, D-11); la decisión es de quien arma
  la hoja.
- **Confirmar toda la hoja de una vez:** D-02 pide bulto por bulto.

## Consecuencias
+ Bodega asigna y desasigna por escaneo con el mismo permiso por evento.
+ La hoja vigente queda derivada y protegida como el resto de la proyección; cada etapa del envío guarda su vehículo.
+ Los bloqueos de la fase son solo legales y se explican con códigos.
− Los ASIGNADO y CUSTODIA_REPARTIDOR sembrados en 2.2 sin hoja quedan con hoja nula; las exhaustivas y
  `cli_custodia sembrar` necesitan sembrar una hoja y los payloads nuevos.
− Prod necesita categorías de licencia, municipios del repartidor y vehículos cargados antes de la primera hoja real
  (runbook del plan 18).
− Cuarta excepción acotada a la regla 1 (vehículos, conductores autorizados y hojas, solo internas).
+ 3.2 extiende la pantalla del driver (cola, descarga de la ruta) sin rehacerla; 3.4 escribe CERRADA y el regreso (ADR-033).
