---
name: pwa-offline
description: Protocolo sin conexión de la app del repartidor: cola local, idempotencia, qué se permite sin red, sincronización y cómo se prueba. Cárgala antes de tocar apps/driver o el endpoint /sync/eventos.
---

# PWA sin conexión

Contrato vigente desde la fase 3.2 (ADR-030). La cola admite cinco **tipos de ítem** (no rutas): `CUSTODIA_REPARTIDOR`
(3.2, recibir un bulto de la hoja), `RUTA_INICIADA` y `ENTREGA` (3.3, ADR-031), y `NOVEDAD` y `REPROGRAMADO` (3.4,
ADR-033).

## Qué se permite sin red
Ver la ruta descargada del día y los datos del destinatario; confirmar recepción física por escaneo contra la lista
local (`lecturas`); desde 3.3, registrar entrega (receptor, firma, fotos, coordenadas, recaudo); desde 3.4, registrar
novedad (causa, foto o nota según la causa, coordenadas) y reprogramar con fecha acordada opcional. **No**:
transferencias, reasignaciones, recibir nuevas asignaciones (requieren red). El cierre de ruta (retorno, FALTANTE,
legalización, regreso) es de la consola, no del teléfono (ADR-033 §8).

## Cola local (Dexie, `apps/driver/src/db.ts`)
Esquema Dexie **v3** (v1 y v2 se conservan declaradas; v3 borra `ruta` y `bultos` porque Dexie no cambia la clave
primaria, y vacía la cola v2, que solo podía traer tipos del prototipo de 0.3). Tablas:
- `rutas` (clave `fecha`): ruta descargada del día {versión, generada_en, descargada_en, hoja, paradas}. La pantalla se
  dibuja siempre desde aquí (D-07).
- `bultos_ruta` (clave `bulto_id`; índices `fecha`, `envio_id`, `estado_local`): guía, código mostrado, posición,
  estado del servidor al descargar y `estado_local` (`por_recibir` | `recibido_pendiente` | `recibido`).
- `lecturas` (clave `[fecha+codigo]`): lo que respondería el servidor a cada código leído (D-12, D-16). Se resuelve en el
  teléfono sin red; nunca se guarda el texto leído en eventos.
- `eventos_pendientes` (índices `estado`, `hora_dispositivo`, `lote_id`, `seq`, `fecha`, `usuario_id`). Ítem
  **autocontenido**: {id uuid del teléfono, `usuario_id` de la sesión que lo registró, tipo, fecha de la ruta, `seq`,
  hora_dispositivo, payload, guía, código_mostrado, estado: pendiente | enviando | aceptado | rechazado, intentos,
  motivo, lote_id, visto}. Con guía y código, «No se pudo subir» se muestra aunque la ruta ya no esté.
- `seq`: contador monotónico en `meta`; es el **orden de creación** y el único orden de envío (nunca la hora del
  dispositivo: el reloj puede retroceder).
- `meta` (clave `clave`): usuario_id, dispositivo_id, seq, ultima_descarga, persistente, telefono, motivo_revocacion,
  autorizacion, hora_servidor (`generada_en` de la última descarga; nunca retrocede).
- `eventos_enviados`: copia de aceptados y duplicados (máx. 50) para el reenvío de la prueba guiada.
- `fotos_pendientes`, `borradores`, `pasos_prueba` (lista guiada de 3.2, solo dev).

Borrado (D-09): **nada sale de la cola hasta que el servidor responde aceptado o duplicado** (única ruta de
`bulkDelete`). Los rechazados quedan con `motivo` hasta que el repartidor los ve. Las rutas y bultos de días
anteriores se limpian; un ítem pendiente nunca.
- `conReintento` reabre la base y reintenta una vez ante `DatabaseClosedError` (iOS cierra IndexedDB en segundo plano).
- Fotos y firma (**3.3**, Dexie **v4**): `fotos_pendientes` {id, usuario_id, entrega_id, clase, sha256, bytes, datos,
  estado} con índices `usuario_id`, `entrega_id` y `estado`; se escriben en la misma transacción que el ítem ENTREGA.
  Se guardan como **ArrayBuffer**, no Blob (WebKit pierde Blobs de IndexedDB), una sola vez con id nuevo (`add`, nunca
  `put`) y se releen para comprobar `byteLength` (`FOTO_NO_GUARDADA`). Máximo 3 fotos por entrega; la firma va como
  JPEG sobre fondo blanco con `clase="FIRMA"`.

## Sincronización
`POST /api/v1/sync/eventos` (permiso `sync.eventos`; cliente `@lucg/api-client`, `operation_id` `sync_eventos`).
- Cuerpo `LoteSyncIn` {`lote_id` uuid, `items` 1..50}; ítem `ItemSyncIn` {id uuid, tipo (texto 1..40), hora_dispositivo
  con zona, payload ≤ 8 KB}, sin claves extra. Cabecera `Idempotency-Key` **igual a `lote_id`** (si no, 422
  `IDEMPOTENCY_KEY_DISTINTA_DEL_LOTE`) y `X-Dispositivo-Id` (la pone `lib.ts`).
- La forma del lote produce 422 del lote; el **tipo se valida por ítem** (`TIPO_NO_ADMITIDO`) y el payload de cada tipo
  también (`PAYLOAD_INVALIDO`): una app más vieja o más nueva no tumba la cola.
- Idempotencia con **ámbito por usuario** (`sync.eventos:<usuario>`): reenviar el mismo lote devuelve lo guardado; con
  otro cuerpo → 422 `IDEMPOTENCY_KEY_REUTILIZADA`. La app reintenta **una vez con un lote nuevo** (los ítems son
  idempotentes por su id: el mismo ítem en otro lote es `duplicado`; el mismo id con otro contenido es
  `ITEM_REUTILIZADO`).
- El servidor procesa en el orden recibido (la app manda por `seq`), cada ítem en su SAVEPOINT. Respuesta
  `LoteSyncOut` con `ItemSyncOut` {id, resultado: aceptado | duplicado | rechazado, motivo, hora_servidor}.
  Aceptado y duplicado → borrar de la cola (y `bultos_ruta.estado_local = recibido`). Rechazado → conservar, mostrar
  (bandeja del repartidor); desde 3.5 el rechazo de negocio va además a la bandeja de conflictos del coordinador.
- Motivos estables (`app/modules/sync/errores.py`, la app los traduce y tiene texto por defecto): `TIPO_NO_ADMITIDO`,
  `PAYLOAD_INVALIDO`, `SIN_HOJA`, `BULTO_NO_ENCONTRADO`, `NO_EN_TU_HOJA`, `LO_TIENE_OTRO`, `TELEFONO_DESACTIVADO`,
  `ITEM_REUTILIZADO`, más cualquier `ErrorDominio.codigo` de `registrar_evento` (p. ej. `HOJA_CERRADA`).
- **Códigos de bloqueo que no tocan la cola**: `DISPOSITIVO_NO_REGISTRADO`, `DISPOSITIVO_REVOCADO`, `SESION_REVOCADA`
  (403/409 del lote): los ítems vuelven a pendiente, se guarda el estado del teléfono en `meta.telefono` y cambia la
  pantalla. 401 → refrescar sesión sin tocar la cola. Sin red o timeout (15 s) → pendiente. Cualquier otro error del
  lote entero (4xx o 5xx) → pendiente con el mismo `lote_id` y la cola espera al siguiente disparo: no es una decisión
  sobre los ítems. Solo el `rechazado` por ítem marca un ítem rechazado (WR-05 de la revisión de 3.2).
- Solo se suben los ítems del `usuario_id` de la sesión; los de otro usuario esperan y nunca viajan con este token.
- Ciclo **«teléfono → subir → bajar»** (single-flight): `GET /dispositivos/mio`, subir la cola, y solo con teléfono
  ACTIVO descargar la ruta (`/hojas-ruta/mia/descarga`).
- Disparadores (sin Background Sync, que iPhone no tiene): al abrir, con `online`, al volver a primer plano y cada 2 min
  mientras haya pendientes del usuario. Mostrar siempre el contador de pendientes y el último intento.
- Evidencias (3.3, ADR-031 §8): el ítem ENTREGA declara sus fotos y firma (`id`, `clase`, `sha256`, `bytes`) y sube
  primero; solo con el ítem aceptado o duplicado el teléfono hace `POST /evidencias/{id}` (`/api/v1/evidencias/{id}`,
  multipart `archivo`, `Idempotency-Key` = id de la evidencia). La API comprueba JPEG ≤ 512 KB y sha256 y la guarda en
  Storage privado; con 200 se borran los bytes locales. 404 `EVIDENCIA_NO_DECLARADA` → reintentar después, nunca borrar.
- Novedad (3.4, ADR-033 §3): ítem `NOVEDAD` `{envio_id, bultos[], causa, nota?, evidencias[] (0..3 FOTO), ubicacion |
  ubicacion_falta}`; el servidor registra un INTENTO_FALLIDO por bulto EN_RUTA o CON_NOVEDAD y lo acepta completo o lo
  rechaza completo. La app ofrece solo las causas activas de la ruta descargada y pide la foto o la nota que cada causa
  exige (`exige_foto`, `exige_nota`); la API revalida. Las fotos usan `fotos_pendientes` con `entrega_id` = id del ítem
  y el mismo `POST /evidencias/{id}`. Motivos propios: `CAUSA_INVALIDA`, `EVIDENCIA_REQUERIDA`, `NOTA_REQUERIDA`,
  `YA_EN_BODEGA` (el bulto ya volvió a bodega antes de que subiera), `YA_ENTREGADO`, `HOJA_CERRADA`.
- Reprogramar (3.4, ADR-033 §4): ítem `REPROGRAMADO` `{envio_id, bultos[], fecha_acordada?, novedad_id?}` después de la
  novedad, encolado con `seq` consecutivo; `fecha_acordada` entre hoy y hoy + 7 (`FECHA_ACORDADA_INVALIDA`). Para
  volver a intentar un bulto REPROGRAMADO el mismo día, la app encola antes su `RUTA_INICIADA`.
- **Sin «deshacer novedad»** en el teléfono (como la entrega de 3.3): lo registrado sube tal cual; corregir es de la
  consola.
- Cabecera opcional `X-Cola-Restante: <n>` en cada `POST /sync/eventos` (3.4, ADR-033 §10): cuántos ítems del usuario
  quedan en la cola además de los del lote y aún pueden subir (pendiente o enviando; ni rechazados ni fotos, WR-07 de
  la revisión de 3.4: así el último lote de un vaciado reporta 0). El servidor la guarda en `dispositivos_repartidor.pendientes_reportados` y
  el cierre de ruta avisa «El teléfono reportó N sin subir». Un teléfono sin señal no reporta nada.
- Con la hoja CERRADA (regreso del vehículo) el teléfono deja de pedir la ubicación y lo que suba después se rechaza
  `HOJA_CERRADA` y queda como conflicto de sincronización (3.5).
- **Rechazo con conflicto (3.5, ADR-034 §4 y §10):** `ItemSyncOut` trae el campo aditivo `conflicto` (ausente =
  `false`). Con `conflicto = true` el servidor guardó el ítem en la bandeja del coordinador: el teléfono lo guarda en
  `EventoPendiente.conflicto` (campo no indexado, sin subir la versión de Dexie) y «No se pudo subir» dice «El
  coordinador lo revisa», sin nada más que hacer. «Entendido» borra el ítem; sus fotos **no** se borran. Lo decide el
  servidor: la app nunca clasifica motivos. Un ítem con conflicto que se reenvía responde el mismo motivo con
  `conflicto = true` y nunca se reprocesa. Los rechazos técnicos (`conflicto = false`) siguen como en 3.2.
- **Fotos de un rechazado con conflicto:** el servidor las declara contra el conflicto, así que suben por el mismo
  `POST /evidencias/{id}` aunque el ítem siga en la cola, y se borran con el 200. Solo retienen sus fotos los ítems
  pendientes o enviando y los rechazados **sin** conflicto.
- `reprogramar_hasta` (3.5, D-15) viene por parada en la ruta descargada y es el `max` del selector de fecha acordada;
  `null` = la fecha la decide el coordinador (la app oculta el selector). `ventana_vence` solo se muestra.

## Reglas
- Toda hora lleva `hora_dispositivo`; el servidor añade `hora_servidor`. Hora absurda (margen 10 min): se conserva la
  del teléfono y la marca va en `payload._servidor`.
- **Sesión por dispositivo** (ADR-030 §1-2): el teléfono genera `dispositivo_id` y lo manda en `X-Dispositivo-Id`; la
  fila de `app.dispositivos_repartidor` lo liga al `session_id` del JWT (la cabecera sola no autoriza). Registrar un
  teléfono nuevo revoca el anterior (`REEMPLAZADO`); el coordinador también puede revocar (`COORDINADOR`).
- Teléfono **revocado**: sube su cola (lo registrado antes de `revocado_en` se acepta; lo posterior →
  `TELEFONO_DESACTIVADO`), no descarga la ruta y **no encola** escrituras nuevas. `SESION_REVOCADA` cierra la sesión
  local sin borrar la cola.
- Compresión de fotos (3.3) en canvas a ≤300 KB y 1600 px de lado mayor; marca de agua con guía y hora grabada en el
  teléfono sin red; de 1 a 3 fotos, solo de cámara, con la guía previa «el bulto y la puerta, sin rostros ni
  documentos»; nunca foto del documento del receptor (se digita).
- Solicitar `navigator.storage.persist()` al instalar. En iPhone no hay Background Sync: sincronizar al abrir.
- Nunca se reutilizan los endpoints de la prueba de campo de 0.3 (retirados en 3.2, D-21).

## Pruebas (Playwright)
- `e2e/driver-sin-red.spec.ts` corre en Chromium (Pixel 7) y WebKit (iPhone 15); WebKit se abre en modo `standalone`
  (instalada). Un repartidor distinto por proyecto para que las colas no se crucen.
- `context.setOffline(true)` → recibir bultos por escaneo → `setOffline(false)` → verificar eventos en la API, 0
  duplicados. Reenviar el mismo lote → solo duplicados, 0 nuevos.
- Rechazo: transferir el bulto desde consola mientras la app está sin red → al sincronizar, ítem rechazado visible.
- Revocación: revocar el teléfono con cola pendiente → sube lo previo, no descarga, no encola.
