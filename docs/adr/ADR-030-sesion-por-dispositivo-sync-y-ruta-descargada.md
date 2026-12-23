# ADR-030: Sesión por dispositivo, contrato de sincronización y ruta descargada
**Estado:** Aceptada · **Fecha:** 2026-12-16 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 3.2
(CONTEXT D-01..D-21) · Extiende ADR-029 §7 (driver en línea) y ADR-003 (PWA); complementa ADR-004 (eventos inmutables),
ADR-012 (repartidores sin cuenta) y ADR-022 (aceptaciones legales)

## Contexto
- R41 pide una app del repartidor instalable en Android e iPhone con la ruta, la navegación, la llamada y el WhatsApp
  al destinatario; R43 pide cola local, sincronización idempotente y la bandeja de rechazados del repartidor (la del
  coordinador y los conflictos son de 3.5).
- «Mi hoja» de 3.1 (ADR-029 §7) es solo en línea. 3.2 la extiende sin rehacerla: instalación, sesión por dispositivo,
  copia local de la ruta de hoy y una cola que sube por un endpoint genérico. La única escritura de la fase es
  CUSTODIA_REPARTIDOR, que ya existe: **no hay estados, tipos de evento ni filas nuevas en la matriz**.
- Hoy `Principal.dispositivo_id` se lee del JWT, pero Supabase nunca emite ese claim: es solo informativo. Supabase sí
  emite `session_id` en cada access token, y la sesión de Auth es lo único firmado que distingue un ingreso de otro.
- El prototipo de 0.3 (`apps/driver/src/prototipo`, `/api/v1/prueba-campo/*`) probó la cola y el escáner en un iPhone
  real, pero sus endpoints no escriben eventos por `registrar_evento` y nunca se reutilizan (0.3 D-10, 3.1 D-01).
- Los esquemas de 3.1 no exponen datos del destinatario (T-3.1-47); entregar exige nombre, teléfono y dirección.
- El archivo de llegada de IMILE no trae destinatario, teléfono ni dirección (`imile/columnas.py`, `imile/payloads.py`).

## Decisión
1. **Teléfono registrado ligado a la sesión (D-01; regla 1).** Tabla `app.dispositivos_repartidor`, **sin `cuenta_id`
   y solo interna**, como `repartidores` (ADR-012) y `hojas_ruta` (ADR-029): son teléfonos del personal de LUCG y el
   repartidor no pertenece a una cuenta. RLS solo interna (`interno_*`), en `EXCEPCIONES_SIN_CUENTA` de
   `test_rls_completa.py` con esa justificación; `lucg_api` tiene SELECT, INSERT y UPDATE, nunca DELETE.
   - Columnas: `id`, `usuario_id` (→ `app.usuarios`), `dispositivo_id` (texto 1..100 que genera el teléfono y viaja en
     la cabecera `X-Dispositivo-Id`), `sesion_id` (uuid, el claim `session_id` del JWT), `estado` (`ACTIVO` |
     `REVOCADO`), `motivo_revocacion` (`REEMPLAZADO` | `COORDINADOR`), `revocado_en`, `revocado_por`,
     `registrado_en`, `ultima_sincronizacion_en` (la escribe `/sync/eventos`), `modelo`, `sistema`, `navegador`,
     `instalada`, `almacenamiento_persistente`; sin IMEI ni datos personales. Check: `ACTIVO` ⇔ `revocado_en` nulo.
   - Índices únicos `dispositivos_un_activo` (`usuario_id` where `estado = 'ACTIVO'`: un activo por repartidor) y
     `dispositivos_sesion` (`sesion_id`).
   - Trigger `t_dispositivos_transiciones` (como el de `hojas_ruta` de 0021): solo `ACTIVO → REVOCADO`; `usuario_id`,
     `dispositivo_id`, `sesion_id` y `registrado_en` inmutables.
   - **El nuevo reemplaza:** registrar un teléfono revoca el ACTIVO anterior con `REEMPLAZADO`.
   - `app.usuarios.dispositivo_id` (0001) queda sin uso y **no se reutiliza** (no guarda historia).
     `Principal.dispositivo_id` deja de leerse del JWT (pasa a la cabecera) y `Principal.sesion_id` sale del claim
     `session_id`.
   - **La cabecera sola no autoriza:** la fila exige además el `session_id` del JWT firmado.
2. **Registro, revocación y teléfono activo (D-01, D-02, D-05).**
   - `POST /api/v1/dispositivos` (permiso `dispositivos.registrar`, `Idempotency-Key`), con el usuario bloqueado
     (`for update`) para serializar dos registros: si el `session_id` es de una fila REVOCADA → 409 `SESION_REVOCADA`
     (la app cierra la sesión local sin tocar la cola y pide ingresar); si es de la fila ACTIVA → devuelve la misma fila
     (reenvío); si no, revoca la ACTIVA anterior con `REEMPLAZADO` y auditoría `DISPOSITIVO_REEMPLAZADO`, e inserta la
     nueva. Antes, si hay versión **publicada** de la autorización del repartidor sin aceptar por el usuario → 409
     `AUTORIZACION_REQUERIDA` (D-05); mientras el texto esté en borrador (el endpoint de ADR-022 responde 422) no
     bloquea.
   - `GET /api/v1/dispositivos/mio`: `ACTIVO | REVOCADO | NO_REGISTRADO` y el estado de la autorización
     (`BORRADOR | PENDIENTE | ACEPTADA`, con versión). La app lo consulta al abrir y en cada disparo.
   - `GET /api/v1/dispositivos/telefonos` (consola, `repartidores.telefono_ver`): el teléfono activo de cada
     repartidor (modelo, sistema, instalada, persistente, registrado, última sincronización).
   - `POST /api/v1/repartidores/{repartidor_id}/telefono/revocar` (`repartidores.telefono_revocar`,
     `Idempotency-Key`, `motivo` de al menos 10 caracteres): el usuario sale de `repartidores.usuario_id`; marca
     `COORDINADOR`, `revocado_por` y `revocado_en`; auditoría `DISPOSITIVO_REVOCADO` con actor y motivo. Sin teléfono
     activo → 409 `SIN_TELEFONO_ACTIVO`.
   - **Dependencia de teléfono activo** en todo `/hojas-ruta/mia*` (lectura de la hoja, descarga, recepciones y
     transferencias de 3.1): sin fila → 403 `DISPOSITIVO_NO_REGISTRADO`; fila revocada → 403 `DISPOSITIVO_REVOCADO`.
     Las escrituras de 3.1 guardan `dispositivo_id` en el evento (columna existente de `app.eventos`; estable por
     teléfono, así no rompe la comparación de duplicados de `registrar_evento`). `/sync/eventos` usa una variante que
     deja pasar al revocado (D-02) y el servicio decide por ítem.
   - **Revocar no cierra la sesión de Auth:** sería imposible sin el JWT de esa sesión y además impediría subir la
     cola (D-02). Revocar liga la **sesión**: ese `session_id` ya no autoriza escrituras nuevas ni la descarga, y
     volver a registrar exige ingresar con la clave (sesión nueva).
   - **Revocar no es una sanción** (PR-11): es una medida de seguridad (pérdida, robo, cambio de equipo); no hay
     indicador por repartidor ni efecto en su liquidación.
3. **Contrato de `POST /api/v1/sync/eventos` (D-13, D-14; reglas 3 y 4).** Publicado y consumido por colas de teléfonos
   ya instalados: **cambiarlo exige versionar el endpoint**.
   - Lote: `{lote_id: uuid, items: [1..50]}` con `extra="forbid"`; ítem: `{id: uuid generado en el teléfono, tipo:
     texto 1..40, hora_dispositivo: fecha con zona, payload: objeto ≤ 8 KB}`. Permiso `sync.eventos`.
   - `Idempotency-Key` igual a `lote_id` (si no, 422 `IDEMPOTENCY_KEY_DISTINTA_DEL_LOTE`); ámbito de idempotencia
     **por usuario** (`sync.eventos:{usuario}`); la respuesta guardada lleva solo ids, resultados y códigos, sin datos
     personales.
   - **El tipo se valida por ítem, no por lote:** un tipo desconocido → `rechazado` `TIPO_NO_ADMITIDO` y un payload
     inválido → `PAYLOAD_INVALIDO`, solo ese ítem; así una app más vieja o más nueva no tumba la cola. Solo la forma
     del lote produce 422 del lote. CUSTODIA_REPARTIDOR es el primer tipo; 3.3 y 3.4 agregan tipos y 3.5 los
     conflictos.
   - **Orden:** el servidor procesa en el orden recibido y el teléfono ordena por **secuencia local de creación**, no
     por `hora_dispositivo` (la hora del teléfono no es de fiar, D-15). No existe `LOTE_FUERA_DE_ORDEN`.
   - **Id del evento:** `uuid5(NAMESPACE_SYNC, "usuario:ítem")`, con `NAMESPACE_SYNC` fijo en el código. Reenviar el
     mismo ítem en otro lote cae en la idempotencia de `registrar_evento` → `duplicado`; el mismo id con otro contenido
     → `rechazado` `ITEM_REUTILIZADO`.
   - Cada ítem corre en su propio SAVEPOINT; un `ErrorDominio` se devuelve como `motivo` con su `codigo` y no deshace
     los aceptados del lote. Un error inesperado hace fallar la petición (500) y la app reintenta. El commit ocurre
     antes de responder.
   - Respuesta por ítem: `{id, resultado: aceptado | duplicado | rechazado, motivo?, hora_servidor?}`.
   - Motivos estables (regla 8): `TIPO_NO_ADMITIDO`, `PAYLOAD_INVALIDO`, `SIN_HOJA`, `BULTO_NO_ENCONTRADO`,
     `NO_EN_TU_HOJA`, `LO_TIENE_OTRO`, `HOJA_INVALIDA`, `HOJA_CERRADA`, `HOJA_DE_OTRO_REPARTIDOR`,
     `TELEFONO_DESACTIVADO`, `ITEM_REUTILIZADO` y cualquier otro `ErrorDominio.codigo` que llegue de
     `registrar_evento`. La app los traduce a palabras simples y tiene un texto por defecto para los que no conoce.
   - CUSTODIA_REPARTIDOR desde la cola: la hoja se resuelve **por el usuario de la sesión** (hoja de hoy en Bogotá),
     nunca por un id del cliente; el servidor no confía en `bulto_id` y vuelve a exigir que el bulto esté ASIGNADO en
     esa hoja. Bulto ya en poder del mismo repartidor (recibido en línea o desde otra cola suya) → `duplicado` (A4);
     en poder de otro → `LO_TIENE_OTRO` (transferir exige red); hoja de otro día → `HOJA_INVALIDA` (ADR-029 §3, WR-05).
     Se reutiliza la recepción de 3.1 (`hojas_ruta/repartidor.py`) en lugar de copiarla.
   - **Teléfono revocado (D-02):** los ítems con `hora_dispositivo <= revocado_en` se procesan y quedan anotados
     (`dispositivo_revocado`); los posteriores → `rechazado` `TELEFONO_DESACTIVADO`. Al terminar el lote se escribe
     `ultima_sincronizacion_en`. Enmienda (WR-01 de la revisión de 3.2): `revocado_en` se fija con
     `clock_timestamp()`; un ítem cuyo evento (id uuid5) ya existe es `duplicado` aunque su hora sea posterior; y la
     custodia de un bulto cuyo último `ASIGNADO.hora_servidor` es posterior a `revocado_en` se rechaza
     `TELEFONO_DESACTIVADO` sin importar la hora del teléfono (un teléfono revocado no descarga la ruta).
   - **Enmienda (fase 3.4, D-11, D-17, ADR-033 §3, §4 y §10):** el contrato admite cinco tipos de ítem:
     `CUSTODIA_REPARTIDOR` (3.2), `RUTA_INICIADA` y `ENTREGA` (3.3, ADR-031), y `NOVEDAD` y `REPROGRAMADO` (3.4). Los
     tipos nuevos siguen las mismas reglas (id uuid5 por ítem y por bulto, previo antes de validar, SAVEPOINT por ítem)
     y sus motivos de rechazo propios (`CAUSA_INVALIDA`, `EVIDENCIA_REQUERIDA`, `NOTA_REQUERIDA`, `YA_EN_BODEGA`,
     `FECHA_ACORDADA_INVALIDA`, `HOJA_CERRADA`). Se agrega la cabecera **opcional** `X-Cola-Restante: <n>` (ítems del
     usuario que quedan en la cola además de este lote); el servidor la guarda en
     `dispositivos_repartidor.pendientes_reportados` junto a `ultima_sincronizacion_en` para el aviso del cierre de
     ruta. `LoteSyncIn` no cambia; una app que no la manda sigue funcionando.
   - **Enmienda (fase 3.5, ADR-034 §1-§4):** los rechazos de negocio quedan como **conflictos de sincronización** en
     `app.conflictos_sync`, uno por ítem (id `uuid5(NAMESPACE_SYNC, "usuario:ítem")`), escritos después del rollback del
     SAVEPOINT del ítem. Un conflicto **no es un evento**: `app.eventos` no cambia. `ItemSyncOut` gana el campo
     **aditivo** `conflicto: bool = False` (el rechazo quedó en la bandeja del coordinador); `LoteSyncIn` no cambia y la
     ausencia del campo en respuestas guardadas antes de 3.5 se lee como `false`. Un ítem con conflicto no se reprocesa:
     el reenvío responde el motivo original con `conflicto = true` (misma huella) o `ITEM_REUTILIZADO` (otra huella).
     La marca `_servidor.conflicto` de §4 es otra cosa (conflicto de un evento registrado, sobre todo del conector) y
     sigue rigiendo igual.
4. **Anotaciones del servidor en `registrar_evento` (D-15; regla 3).** `registrar_evento(..., anotaciones=)` acepta una
   lista **cerrada** de claves que se mezclan en `payload._servidor` junto a `conflicto` y `responsables`:
   `hora_dispositivo_descartada` (`FUTURA` | `ANTERIOR_A_ASIGNACION`) y `dispositivo_revocado`. Cualquier otra clave →
   `PayloadInvalido`. Es la única forma de anotar sin romper la regla 3: el cliente no puede mandar `_servidor`.
   - **Hora absurda, margen de 10 min (A2):** `FUTURA` si `hora_dispositivo > ahora + 10 min`;
     `ANTERIOR_A_ASIGNACION` si es anterior en más de 10 min a la `hora_servidor` del último ASIGNADO del bulto.
   - **La columna `hora_dispositivo` guarda siempre la del teléfono** (regla 7): participa en la comparación de
     duplicados y, si dependiera del reloj del servidor, un reenvío dejaría de ser `duplicado`. `_servidor` no
     participa en esa comparación.
   - «Se usa la del servidor» (D-15) significa que toda pantalla o reporte que muestre la hora de custodia usa
     `hora_servidor` cuando el evento trae la marca; la consola del envío muestra la marca.
   - **Invariante:** la presencia de `_servidor` ya **no implica conflicto**. Toda consulta que excluye conflictos
     prueba `payload -> '_servidor' -> 'conflicto'`, nunca solo `payload ? '_servidor'` (`_servidor` no implica
     conflicto: las consultas que excluyen conflictos prueban `_servidor -> conflicto`).
   - **Enmienda (fase 3.3, D-17, WR-06): invariante de hora efectiva.** Toda consulta o cálculo que usa la hora del
     dispositivo como hora del hecho usa `app.hora_efectiva(v)` en SQL o `envios.horas.hora_efectiva` en Python, nunca
     la columna sola: la hora efectiva es `hora_servidor` cuando `payload._servidor` trae `hora_dispositivo_descartada`
     y `hora_dispositivo` en otro caso (sin `coalesce`: neutra para los eventos actuales). La columna
     `hora_dispositivo` se lee cruda solo para la idempotencia y para mostrarla junto a la marca. La función SQL es
     inmutable y lleva un índice de expresión `(cuenta_id, tipo, app.hora_efectiva(eventos))` para que las consultas por
     día no recorran toda la tabla. Prueba guardiana: `tests/test_hora_dispositivo_cruda.py` recorre las constantes
     `text(...)` de `app/modules` y falla si `hora_dispositivo` aparece en una comparación, `order by`, `min/max` o
     `at time zone` fuera de una lista explícita de excepciones justificadas.
5. **Ruta descargada (D-06, D-07, D-08, D-10, D-11, D-12, D-16; regla 5).** `GET /api/v1/hojas-ruta/mia/descarga`
   (teléfono activo) devuelve una instantánea `{fecha, generada_en, version, hoja, paradas, lecturas}` de la hoja de hoy
   en Bogotá; sin hoja: `hoja: null` y listas vacías.
   - **Datos mínimos (D-06):** por parada, guía LUCG, cuenta, nombre del destinatario, teléfono, dirección, municipio,
     zona, indicaciones y valor a recaudar si es mayor que cero; por bulto, código mostrado, posición y estado.
     **Nunca** `valor_declarado`, remitente, documento ni el resto del JSON del destinatario.
   - **Excepción explícita a T-3.1-47:** esta salida rompe a propósito la regla «sin datos del destinatario» de los
     esquemas de 3.1. Va en un esquema aparte y **solo con teléfono activo**.
   - **Teléfono, WhatsApp y mapa los calcula la API (D-10, regla 5):** el teléfono se normaliza a Colombia (celular de
     10 dígitos que empieza por 3, con o sin 57 → `+57…` para `tel:`); `whatsapp` solo para celular (dígitos
     internacionales sin «+», para `wa.me`); fijo `60x` u otra forma → solo llamada. `mapa` es
     `https://www.google.com/maps/search/?api=1&query=` con dirección + municipio + «Antioquia» codificados; sin
     dirección, `mapa` es nulo (no se busca solo por municipio).
   - **Versión (D-07):** huella SHA-256 del contenido canónico (hoja, paradas y lecturas, sin `generada_en`): la misma
     ruta da la misma versión. Sin columna ni trigger nuevos. El aviso de cambios (D-08, «2 bultos ya no están en tu
     hoja») es presentación: la diferencia de bultos entre la copia vieja y la nueva. El servidor manda.
   - **Mapa de lecturas (D-12, D-16):** para cada código con que se puede leer un bulto de la hoja (código del bulto,
     etiqueta LUCG, guía LUCG y referencias externas), lo que devolvería `identificar_bulto(elegir_por_guia=False)`:
     `BULTO`, `LEER_CODIGO_BULTO` o `AMBIGUO`. Lo que señala un bulto ajeno no entra; la app dice «Este bulto no está en
     tu hoja» y no encola (D-16). Una prueba de paridad usa `identificar_bulto` como oráculo.
   - Paradas agrupadas por municipio y zona, sin orden impuesto (D-11, PR-11).
6. **Driver local primero (D-03, D-04, D-07, D-09, D-17, D-18).**
   - Dexie v3: tablas `rutas`, `bultos_ruta`, `lecturas`, `eventos_pendientes` con secuencia local y fecha de la
     ruta; la migración desde v2 limpia la cola del prototipo y conserva `lucg.dispositivo_id`. La pantalla se dibuja
     siempre desde Dexie.
   - **Borrado (D-09):** la ruta de un día anterior se borra al guardar la de hoy, al salir y al confirmar la
     revocación, **solo si su cola está vacía**; nunca se borra nada con pendientes.
   - **Disparadores (D-07, D-17):** al abrir, al volver la red, al volver a primer plano, cada 2 min con pendientes y
     con el botón «Actualizar», en el orden **teléfono → subir → bajar** (la ruta nueva ya refleja lo subido).
     Contador de pendientes siempre visible y alerta cuando el más antiguo pasa 2 h.
   - **`NetworkOnly` en todo `/api/`** del service worker: la copia local es Dexie, nunca la caché `api` (sus datos
     personales quedarían fuera del borrado de D-09). La caché vieja se borra al activar el SW nuevo.
   - **Sesión larga sin PIN (D-03):** el repartidor ingresa una vez; sin red y con el token vencido sigue trabajando con
     la ruta descargada (estado «con sesión, sin red») y la cola sube al renovarse.
   - **No se sale con pendientes (D-04):** «Cerrar sesión» con la cola no vacía muestra cuántos hay y pide conectarse.
   - **Instalación (D-18):** Android, botón «Instalar» con el aviso nativo, recomendado y sin bloqueo; iPhone,
     instrucciones con dibujo y **obligatoria antes del ingreso** (iOS separa el almacenamiento de Safari y de la app
     de inicio). `navigator.storage.persist()` se pide y su resultado se registra con el teléfono.
   - Lista «No se pudo subir» (D-14): rechazados con su motivo, sin reintento automático, hasta que el repartidor los ve.
7. **Retiro del prototipo (D-21).** En 3.2 se retiran las pantallas de `apps/driver/src/prototipo`,
   `e2e/prototipo-pwa.spec.ts`, el código del módulo `prueba_campo` (`/api/v1/prueba-campo/*`) y su permiso
   `prueba_campo.registrar`; las tablas `app.prueba_campo_*` y el bucket `prueba-campo` se borran en 3.5 con su
   migración. La cola, el escáner y la lista guiada pasan a la app real; la lista guiada solo en dev.
8. **Sin GPS en 3.2 (D-20).** La ubicación va con la entrega en 3.3, solo con la ruta iniciada (DP-13). La
   autorización de D-05 ya lo menciona para no pedir otra en 3.3.
9. **Permisos nuevos, todos solo internos (ámbito `lucg`):** `dispositivos.registrar` {S, R}, `sync.eventos` {S, R},
   `repartidores.telefono_ver` {S, C}, `repartidores.telefono_revocar` {S, C}. El coordinador revoca; bodega no.
   Ningún rol externo los tiene.

### Preguntas abiertas resueltas
- **P1, envíos IMILE sin datos del destinatario:** R41 se cumple con los datos que existan (los clientes directos y
  ocasionales los traen). La tarjeta de un envío IMILE va **sin mapa, llamada ni WhatsApp**, con guía, municipio y
  zona; **nunca se inventan datos**. Queda anotado en `docs/legal/impacto-por-fase.md`.
- **P2, ruta de otro día sin red:** la app muestra la ruta guardada con su fecha y un aviso grande («Esta ruta es del
  16 dic. Conéctate para bajar la de hoy») **sin bloquear**; bloquear sería una regla en el navegador. Lo que se encole
  contra una hoja de otro día lo rechaza el servidor con `HOJA_INVALIDA`.
- **P3, lista guiada:** solo en dev, detrás de la bandera de prototipos; la prueba en teléfonos reales de 3.5 se hace
  contra dev.
- **P4, `GET /hojas-ruta/mia` de 3.1:** se conserva un ciclo (PWAs que aún no se actualizaron) y se retira en 3.5.

### Supuestos
- **A1 (verificado, resultado: igual):** el claim `session_id` del access token no cambia al refrescar la sesión.
  Comprobado el 2026-12-16 en la base local (GoTrue de Supabase local, rotación de refresh token activa): un ingreso
  por clave y dos refresh sucesivos dieron el mismo `session_id` en los tres access tokens. El script vivió fuera del
  repositorio, usó un usuario desechable que borró al terminar y no imprimió tokens, correos ni claves.
- **A2:** margen de 10 min para la hora absurda; solo marca, no rechaza.
- **A3:** «orden cronológico» de D-13 = orden de creación en el teléfono (secuencia local).
- **A4:** un ítem de recepción de un bulto que ya está en poder del mismo repartidor es `duplicado`, no `rechazado`
  (no hay nada que corregir).
- **A5:** con señal intermitente, la detección de reutilización del refresh token puede cerrar la sesión; la cola
  sobrevive en Dexie, el repartidor ingresa de nuevo y el registro crea una fila nueva (la anterior, `REEMPLAZADO`).
- **A6:** en prod ningún teléfono tiene la cola v2 del prototipo con datos (el prototipo solo existe en dev).
- **A7:** el texto de la autorización del repartidor se empaqueta en el driver por versión (el catálogo guarda solo
  el hash, ADR-022 §1); publicar una versión es una migración con el hash más el texto en el driver, y una prueba
  compara el SHA-256 del texto empaquetado con el del catálogo.

## Alternativas descartadas
- **Teléfono ligado solo al `dispositivo_id` del cliente:** cualquiera puede mandar la cabecera; sin el `session_id`
  firmado no autoriza nada.
- **Revocar cerrando la sesión en Auth:** imposible sin el JWT de esa sesión y bloquearía subir la cola (D-02).
- **Reutilizar `app.usuarios.dispositivo_id`:** un solo valor sin historia ni estado.
- **Validar el tipo del ítem en el esquema del lote (`Literal`):** un tipo nuevo de una app más nueva tumbaría el lote
  entero con 422.
- **Ordenar y validar el lote por `hora_dispositivo` (`LOTE_FUERA_DE_ORDEN` de 0.3):** un reloj corregido rechazaría
  el lote entero.
- **Reemplazar la columna `hora_dispositivo` por la del servidor cuando es absurda:** rompe la detección de duplicados
  en el reenvío.
- **Usar la caché del service worker como copia de la ruta:** contradice D-07 y deja datos personales fuera del
  borrado de D-09.
- **Otro `identificar_bulto` en TypeScript:** duplicaría reglas de la API en el navegador (regla 5); el mapa de lecturas
  lo calcula el servidor.
- **Reutilizar los endpoints de `prueba_campo`:** no escriben por `registrar_evento` (regla 3).

## Consecuencias
+ La recepción por escaneo funciona sin red y sube sola, sin duplicar; 3.3 y 3.4 solo agregan tipos a la misma cola.
+ El coordinador puede desactivar un teléfono perdido o robado sin perder lo que ya estaba en su cola.
+ El repartidor ve la ruta con mapa, llamada y WhatsApp sin que el navegador decida nada.
− Quinta excepción acotada a la regla 1 (teléfonos del personal de LUCG, solo internos).
− El contrato de `/sync/eventos` queda publicado; cambiarlo exige una versión nueva del endpoint.
− Riesgo residual: un teléfono robado y desbloqueado con sesión viva deja leer la ruta del día guardada en Dexie hasta
  que el coordinador lo revoca y la cola se vacía; tras la revocación la API rechaza escrituras nuevas y la descarga,
  y no se puede volver a registrar sin la clave.
− Riesgo residual aceptado: en un teléfono revocado se podrían fabricar ítems con hora anterior a la revocación; solo
  sirven para CUSTODIA_REPARTIDOR de bultos ASIGNADO en la hoja **de hoy** del mismo repartidor (WR-05) y quedan
  anotados `dispositivo_revocado` para revisión en 3.5.
− Los envíos IMILE no tienen datos del destinatario: su tarjeta va sin acciones.
− La prueba en un Android de gama baja y un iPhone con la ruta completa (ADR-003) es de 3.5; 3.2 cierra con pruebas
  automáticas sin red en Chromium y WebKit.
