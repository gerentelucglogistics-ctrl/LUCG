# ADR-031: Entrega, evidencias y recaudo desde la app del repartidor
**Estado:** Aceptada · **Fecha:** 2026-12-17 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 3.3
(CONTEXT D-01..D-25) · Extiende ADR-030 §3 (contrato de `/sync/eventos`) y ADR-029 §3 (hoja vigente y validación de
rutas); complementa ADR-004 (eventos inmutables), ADR-023 (estado por bulto) y ADR-032 (entrega propia confirmada por
IMILE)

## Contexto
- R42 pide que el repartidor registre la entrega (completa o parcial por bulto) con receptor, firma, fotos y
  coordenadas, sin señal; R45 pide evidencias con marca de agua en Storage privado y sin foto del documento.
- 3.2 dejó la cola local y `POST /api/v1/sync/eventos` con un solo tipo (CUSTODIA_REPARTIDOR) y anunció que 3.3 y 3.4
  agregan **tipos de ítem**, no rutas (ADR-030 §3). La matriz ya tiene RUTA_INICIADA, INTENTO_EXITOSO, INTENTO_PARCIAL
  y RECAUDO_COBRADO: **no hay estados, tipos de evento ni filas nuevas en la matriz**.
- `registrar_evento` valida hoy «la hoja de hoy, no CERRADA» y `tests/envios/conftest.py::llevar_a_ruta` registra
  RUTA_INICIADA con la hoja ABIERTA: falta exigir la salida (D-02).
- La nota de 2.2 en `docs/dominio/transiciones.md` dejaba abierto si INTENTO_PARCIAL exige `bulto_id` (D-05).
- `app.eventos` ya tiene la columna `coordenadas` (point) y `evidencia_pendiente` (bool) desde 0001; el bucket
  `evidencias` (0015) es privado, 512 KB, `image/jpeg`.
- `GET /envios/{id}` devuelve el `payload` completo de cada evento: un documento del receptor en el payload se filtraría
  sin máscara (Pitfall 3 de la investigación).

## Decisión
1. **Ítem `RUTA_INICIADA` de `/sync/eventos`, uno por bulto (D-01, D-02, D-19).** Payload `{bulto_id}`. El servidor
   toma `hoja_ruta_id` y `vehiculo_id` de la **hoja vigente del bulto**, nunca del cliente. Id del evento
   `uuid5(NAMESPACE_SYNC, "<actor>:<ítem>")`, buscado **antes** de validar nada (reenvío → `duplicado`; otro contenido →
   `ITEM_REUTILIZADO`). Rechazos estables:
   - `HOJA_SIN_SALIDA` (409): la hoja no está EN_CURSO; bodega no registró la salida (D-02). El teléfono no bloquea
     con su copia ABIERTA (puede ser de antes de la salida y el repartidor ya salió sin señal): avisa, encola y el
     servidor decide; mientras la copia siga ABIERTA con bultos recibidos, el disparador de 2 min vuelve a bajar la
     ruta (WR-03 de la revisión de 3.3).
   - `NO_LO_TIENES` (409): el bulto no está bajo custodia REPARTIDOR del actor.
   - `LO_TIENE_OTRO`: custodia REPARTIDOR de otro repartidor.
   - `NO_EN_TU_HOJA`: sin hoja vigente o la hoja es de otro repartidor.
   - Bulto ya EN_RUTA con custodia del actor → `duplicado`: la recarga vuelve a tocar «Iniciar ruta» y solo inicia los
     bultos nuevos (D-01).
2. **Ítem `ENTREGA`, atómico (D-05..D-16, D-19).** Payload (≤ 8 KB, sin claves extra):
   `{envio_id, bultos[], receptor{tipo, nombre, documento_tipo, documento}, observaciones?, evidencias[{id, clase
   FOTO|FIRMA, sha256, bytes}], ubicacion{lat, lon, precision_m, hora}? | ubicacion_falta SIN_PERMISO|SIN_POSICION,
   recaudo?}` (exactamente uno de `ubicacion` y `ubicacion_falta`; `bultos` sin repetidos).
   - Un INTENTO_EXITOSO por bulto entregado: el primero con `uuid5(NAMESPACE_SYNC, "<actor>:<ítem>")`, los demás con
     `"<actor>:<ítem>:<bulto>"`; después, si corresponde, RECAUDO_COBRADO con `"<actor>:<ítem>:RECAUDO_COBRADO"`. Todo
     corre en el SAVEPOINT del ítem de `sync.servicio._procesar`: la entrega entra completa o se rechaza completa
     (D-08), sin código de transacción nuevo.
   - Payload de cada INTENTO_EXITOSO: `{hoja_ruta_id, vehiculo_id, entrega_id, receptor_tipo, receptor_nombre,
     receptor_documento_tipo, receptor_documento, observaciones?, evidencias[{id, clase, sha256}], gps{precision_m,
     hora}?, ubicacion_falta?}`; `entrega_id` es el id del ítem. Una sola evidencia sirve para todos los bultos de la
     entrega (D-08).
   - Códigos de rechazo nuevos (regla 8, estables):
     - `RECEPTOR_NO_PERMITIDO`: el tipo de receptor no está en `receptores_permitidos` o no está activo en el catálogo.
     - `FIRMA_DELEGADA_NO_PERMITIDA`: el contrato no admite firma delegada y el receptor no es DESTINATARIO (D-12).
     - `EVIDENCIA_REQUERIDA`: faltan las fotos o la firma que exige el contrato (D-09, D-11).
     - `RECAUDO_REQUERIDO`: el envío tiene recaudo PENDIENTE y el ítem no lo trae.
     - `RECAUDO_DISTINTO`: el valor recibido no es igual a `monto_recaudo` (D-14).
     - `RECAUDO_YA_COBRADO`: el envío ya está COBRADO y el ítem trae recaudo otra vez (D-15).
     - `RECAUDO_NO_PERMITIDO`: el ítem trae recaudo y el envío no lo admite (D-16).
     - `YA_ENTREGADO`: el bulto ya está ENTREGADO, incluido el caso de una IMILE_ENTREGA anterior (ADR-032).
   - Un bulto que no está EN_RUTA (ni en un estado que la matriz admita para INTENTO_EXITOSO) lo rechaza la matriz con
     `TRANSICION_INVALIDA`.
3. **Validación en `registrar_evento._validar_rutas`, en toda puerta (D-02, D-22).** Para RUTA_INICIADA e
   INTENTO_EXITOSO de USUARIO: la hoja del payload es la **hoja vigente del bulto**, del actor (`HojaDeOtroRepartidor`),
   EN_CURSO (`HOJA_SIN_SALIDA`) y no CERRADA (`HOJA_CERRADA`), y el bulto está bajo custodia REPARTIDOR del actor
   (`NO_LO_TIENES`). **No se exige «la hoja de hoy»** (D-22): una entrega hecha sin señal a las 6 p. m. que sube al
   día siguiente se valida contra la hoja en la que el repartidor tiene el bulto. Si la hoja ya se cerró (3.4), el
   ítem se rechaza `HOJA_CERRADA` y pasa a conflictos de 3.5.
4. **INTENTO_PARCIAL de USUARIO sin `bulto_id` → `PAYLOAD_INVALIDO` (D-05).** La validación va en el servicio (antes
   de aplicar al envío), no en la derivación: re-derivar lo guardado no la exige. La app no usa INTENTO_PARCIAL: la
   entrega parcial es INTENTO_EXITOSO por bulto y el envío llega a ENTREGADO_PARCIAL solo por la regla de agregación A2
   (D-05, D-07). **La matriz no cambia.**
5. **Reglas del contrato en la ruta descargada y revalidadas en el servidor (D-09, D-12; regla 5).**
   `evidencias_requeridas`, `receptores_permitidos`, `firma_delegada_permitida` y `recaudo_permitido` viajan por parada
   en `reglas_entrega` de la ruta descargada, con los receptores ya filtrados contra el catálogo activo
   `app.tipos_receptor`. La app solo ofrece esos receptores y no deja guardar sin las evidencias exigidas; el servidor
   valida igual con `reglas_vigentes`. Sin firma delegada, solo firma el DESTINATARIO (D-12); la entrega a un tercero no
   se registra (en 3.4 será una novedad).
   - **Fecha del contrato (WR-02 de la revisión de 3.3, D-22):** se juzga con el contrato vigente en la fecha de Bogotá
     de la **entrega**, no la del día en que sube: la hora del teléfono si es creíble; si el servidor la descarta
     (futura o anterior a la asignación del bulto), la del servidor. Sin contrato en esa fecha, el de hoy
     (`o_hoy`). Un cambio de contrato aplica a las entregas hechas desde su inicio, no a las capturadas antes sin
     señal; la hora del teléfono no puede elegir un contrato anterior a la asignación del bulto.
6. **Documento del receptor (D-10, D-23; R45).** Número **digitado**, obligatorio, con los tipos `CC, CE, PPT, PEP, PA,
   NIT` del catálogo existente (sin TI, D-23). **Nunca** una foto del documento. Vive solo en el payload del evento
   (`receptor_documento_tipo`, `receptor_documento`); se quita de toda salida (`/envios/{id}`, `/custodia`,
   seguimiento, ruta descargada) y solo sale **enmascarado** (`CC ••••5678`) en `GET /api/v1/envios/{id}/entregas`,
   con el permiso `entregas.ver` {S, C}. Nunca viaja en la ruta descargada (D-10).
   - **El resto de la prueba tampoco sale fuera de `/entregas` (WR-06 de la revisión de 3.3, A7):** en `GET
     /envios/{id}`, que ven todos los roles con `envios.ver` (bodega, repartidores y usuarios de cuenta), el
     INTENTO_EXITOSO va sin `receptor_tipo`, `receptor_nombre`, `observaciones`, `evidencias`, `gps` ni
     `ubicacion_falta`, para todos los roles. La vista interna conserva `entrega_id` como enlace neutro; la de cuenta
     tampoco lo lleva. La línea «Recibió …» de la consola sale de `/entregas` y solo con `entregas.ver`.
   - **Enmienda (fase 3.5, ADR-034 §2 y §7, D-07):** el documento de una ENTREGA rechazada se guarda en el conflicto en
     columnas aparte (`receptor_documento_tipo`, `receptor_documento`), nunca en el `payload` ni en ninguna salida: la
     bandeja solo lo muestra enmascarado. Al aplicar pasa a la CORRECCION de conflicto (que se trata como un
     INTENTO_EXITOSO para quitar la prueba de `/envios/{id}`) y se borra del conflicto; al descartar también se borra.
7. **GPS: solo el punto de la entrega (D-03, D-04; DP-13, PR-11).** `getCurrentPosition` una vez al abrir la pantalla de
   entrega, y solo con la ruta iniciada; «Iniciar ruta» lo llama una vez para pedir el permiso dentro del gesto y
   descarta el resultado. Sin `watchPosition`, sin recorrido ni rastreo del repartidor (D-03).
   - Las coordenadas van en la **columna** `app.eventos.coordenadas` con la convención `(lat, lon)` (la misma del
     `[lat, lng]` del conector IMILE); ningún endpoint expone la columna cruda. En el payload solo van `gps{precision_m,
     hora}` o `ubicacion_falta`.
   - **Nunca bloquea (D-04):** sin permiso → `ubicacion_falta = SIN_PERMISO`; sin posición a tiempo → `SIN_POSICION`;
     con precisión mala se guarda el punto igual. Una `ubicacion` inválida (precisión > 100 km de una posición por
     red, coordenadas fuera de rango, hora ilegible) tampoco rechaza la entrega: si es el único error del payload,
     el servidor la guarda como `SIN_POSICION` y el teléfono descarta esas lecturas antes de encolar (WR-01 de la
     revisión de 3.3).
   - Marcas **derivadas en la consulta**, no escritas: `SIN_COORDENADAS` (sin punto, como el hallazgo IMILE) y
     `PRECISION_BAJA` (`precision_m` > **100 m**, constante con nombre).
   - Retención: la de COORDENADAS_ENTREGA de `docs/legal/datos-personales.md` (3 años, como la prueba; purga en una
     fase futura, DP-10) porque es el punto de la prueba de entrega, no rastreo. Confirmada por el desarrollador el
     2026-12-17 (ver «Retención de la ubicación de la entrega»).
8. **Evidencias: el evento primero, la subida por la API después (D-11, D-20; regla 6, R45, DP-14).**
   - Tabla `app.evidencias_entrega` (`id` del teléfono, `cuenta_id`, `envio_id`, `entrega_id`, `evento_id` del primer
     INTENTO_EXITOSO, `clase`, `sha256`, `bytes`, `declarada_por`, `declarada_en`, `subida_en`, `subida_por`): el ítem
     ENTREGA inserta las evidencias **declaradas** con `subida_en` nulo; `lucg_api` sin DELETE y un trigger que solo
     deja pasar `subida_en` de nulo a una hora, una vez.
   - Subida: `POST /api/v1/evidencias/{evidencia_id}` (multipart, `Idempotency-Key` = `evidencia_id`, permiso
     `sync.eventos` y teléfono registrado), solo después de que el ítem quedó aceptado o duplicado. La API exige la fila
     declarada (`EVIDENCIA_NO_DECLARADA`, 404), que la declaró el mismo usuario, JPEG (`ff d8 ff`) ≤ 512 KB y
     `sha256(bytes)` = declarado (`EVIDENCIA_DISTINTA`, 422). Ruta `entregas/{cuenta_id}/{envio_id}/{sha256}.jpg` en el
     bucket privado `evidencias` (reenviar escribe el mismo objeto); se lee solo con URL firmada de **300 s**.
   - «Faltan N evidencias por llegar del teléfono» es un **indicador derivado** (filas con `subida_en` nulo), no un
     estado: el estado operativo lo decide el evento. `app.eventos.evidencia_pendiente` queda siempre en false: no se
     podría limpiar sin un UPDATE (regla 2).
   - En el teléfono: de 1 a 3 fotos (mínimo 1 si el contrato exige `foto`), **solo de cámara**, con marca de agua (guía
     + hora del dispositivo) grabada sin red, y una guía previa «el bulto y la puerta, sin rostros ni documentos»
     (D-11). La firma con `signature_pad`, como JPEG sobre fondo blanco. Sin procesamiento biométrico (DP-14).
   - **Enmienda (fase 3.5, ADR-034 §5, D-09):** `evento_id` pasa a nullable y se agrega `conflicto_id` (FK a
     `app.conflictos_sync`) con el check `num_nonnulls(evento_id, conflicto_id) >= 1`. Las evidencias de una ENTREGA o
     NOVEDAD rechazada por negocio se declaran contra el conflicto y suben por el mismo `POST /evidencias/{id}`, con la
     misma ruta de Storage. Así ya no quedan retenidas en el teléfono ni reintentan `EVIDENCIA_NO_DECLARADA` sin fin. Al
     aplicar no se copia nada (la prueba se une por `entrega_id`); al descartar se conservan con el conflicto.
9. **Recaudo básico (D-13..D-16, D-24).** Solo **efectivo** (D-13) y solo por el **valor completo** (D-14): el `recaudo`
   del ítem debe ser igual a `monto_recaudo`. Aplica si `recaudo_permitido` y `monto_recaudo > 0`. RECAUDO_COBRADO va
   con la **primera** entrega del envío, parcial o total, en la misma unidad atómica (D-15); las siguientes no vuelven a
   cobrar (`RECAUDO_YA_COBRADO`). Payload `{hoja_ruta_id, entrega_id, valor, medio: "EFECTIVO"}`.
   - **Recaudo en poder del repartidor (D-16, D-24):** suma de los RECAUDO_COBRADO sin conflicto de envíos que siguen
     COBRADO, por hoja y repartidor; derivado, nunca escrito. Se muestra en el detalle y la lista de hojas de ruta de la
     consola con el permiso `recaudo.ver` {S, C}. RECAUDO_LEGALIZADO es de 3.4.
10. **Sin cargos por entregas propias en 3.3 (D-25).** Un INTENTO_EXITOSO no genera cargo ni entra en la liquidación del
    repartidor en esta fase; la entrega IMILE se sigue liquidando por el archivo (ADR-032).
11. **Orden en el teléfono (D-18).** `seq` = max(`meta.seq`, último `seq` de la cola) + 1, y se conserva al salir.
    «Iniciar ruta» encola sus N ítems en una transacción con `seq` consecutivos; así una ENTREGA nunca sube antes de su
    RUTA_INICIADA ni de la CUSTODIA_REPARTIDOR que la habilita.

### Preguntas abiertas resueltas
- **D-21, PWA e IMILE sobre el mismo envío:** IMILE confirma sin conflicto. Se decide en ADR-032.
- **D-22, entrega sincronizada otro día:** se valida contra la hoja vigente del bulto (§3).
- **D-23, TI:** sin TI; solo los seis tipos ya catalogados (§6).
- **D-24, dónde se ve el recaudo en poder:** detalle y lista de hojas de ruta (§9).
- **D-25, cargos por entregas propias:** fuera de 3.3 (§10).

## Retención de la ubicación de la entrega
**Confirmada por el desarrollador el 2026-12-17** (por LUCG): 3 años, como COORDENADAS_ENTREGA. Era una interpretación
del planner sobre D-03; el razonamiento que la sostiene:
- D-03 dice «retención corta según DP-13». DP-13 (6 meses) gobierna el **GPS del repartidor como rastreo durante la
  ruta**, que 3.3 no captura: no hay recorrido ni posición periódica.
- El punto de la entrega es parte de la **prueba de entrega**, y la fila COORDENADAS_ENTREGA de
  `docs/legal/datos-personales.md` le fija 3 años, igual que la prueba (Ley 1369 art. 35), con reducción de precisión a
  nivel municipio al vencer.
- Por eso el punto de la entrega se conserva como COORDENADAS_ENTREGA (3 años), no con los 6 meses de DP-13. El punto
  de la entrega no es el GPS de DP-13.
- **Reversible sin costo:** 3.3 no construye ninguna purga (DP-10, fase futura) ni guarda recorrido; si más adelante se
  cambia el plazo, basta con ajustar la política de retención de la fase que construya la purga.

## Correcciones de la revisión confirmadas
El desarrollador confirmó el 2026-12-17 las decisiones que tomaron las correcciones de la revisión de 3.3
(`03.3-REVIEW-FIX.md`, `03.3-VERIFICATION.md`):
- **WR-03 frente a D-02 (§1):** «Iniciar ruta» avisa y no bloquea cuando el teléfono aún ve la hoja ABIERTA; el servidor
  sigue exigiendo la salida y, si de verdad falta, las entregas se rechazan al subir y aparecen en «No se pudo subir».
- **WR-02 (§5):** las reglas se juzgan con el contrato vigente en la fecha de la entrega.
- **WR-06 (§6):** la prueba de entrega solo sale por `/entregas` con `entregas.ver`; `/envios/{id}` no la expone a ningún
  rol.

## Supuestos
- **A1:** umbral de «precisión baja»: 100 m; se guarda el punto y se marca.
- **A2:** `ubicacion_falta` = `SIN_PERMISO` | `SIN_POSICION`; marcas de consola `SIN_COORDENADAS` y `PRECISION_BAJA`.
- **A3:** tipos de documento del receptor: los seis de 0008, sin TI (confirmado por D-23).
- **A4:** heurística de frescura de la foto: `lastModified` dentro de 2 min del toque («Toma la foto con la cámara»).
- **A5:** FastAPI/Starlette lee el multipart antes del endpoint `def`; un cliente lento no ocupa un hilo del pool.
- **A6:** la validación de la entrega no exige «hoja de hoy» (confirmado por D-22).
- **A7:** permisos nuevos `entregas.ver` {S, C} y `recaudo.ver` {S, C}; la subida de evidencias usa `sync.eventos`;
  bodega no ve la prueba ni el dinero.
- **A8:** `set search_path = ''` no impide aplanar `app.hora_efectiva`; se comprueba con `EXPLAIN` en la prueba de la
  migración y, si falla, se quita y se califican los nombres.
- **A9:** en un iPhone instalado el permiso de ubicación se puede volver a pedir y el primer fix tarda; nunca bloquea.
- **A10:** el caso PWA + IMILE se resuelve con el caso de borde de ADR-032 (confirmado por D-21).

## Alternativas descartadas
- **URL firmada de subida directa a Storage (prototipo 0.3, `/evidencias/urls`):** tres peticiones por foto (pedir la
  URL, PUT, PATCH de confirmación) y la API no ve los bytes para validar JPEG y sha256 sin descargarlos.
- **`getUserMedia` (cámara en la página):** más código, permisos distintos en iPhone y peor en gama baja que
  `<input capture>` con la marca de agua en el canvas.
- **`watchPosition` o recorrido periódico:** rastreo del repartidor que DP-13 y PR-11 no admiten (D-03).
- **Marcar el evento (`evidencia_pendiente = true`):** no se podría limpiar sin UPDATE sobre `app.eventos` (regla 2).
- **Un ítem RUTA_INICIADA sin `bulto_id`:** iniciaría también los bultos que tiene otro repartidor.
- **Validar contra `ctx.hoja` (hoja de hoy):** una entrega sin señal que sube al otro día se perdería (D-22).

## Consecuencias
+ La entrega completa o parcial funciona sin red, sube sola y reenviar nunca duplica; la matriz no cambia.
+ La prueba de entrega cumple HP-06 (receptor y documento) sin foto del documento y con evidencias en Storage privado.
+ El recaudo en poder del repartidor se ve sin escribirse a mano y sale solo al legalizar (3.4).
− **Riesgo heredado:** anonimizar el receptor y el documento del payload de un evento inmutable (PRUEBA_ENTREGA) y
  reducir la precisión de la columna `coordenadas` choca con la regla 2; se decide en la fase de purga con su ADR. Las
  fotos y la firma sí se pueden borrar de Storage (el evento conserva el sha256).
− El contrato de `/sync/eventos` gana dos tipos publicados (RUTA_INICIADA, ENTREGA); cambiarlos exige versionar.
− `capture` es una preferencia del navegador, no una garantía; la frescura de la foto es una heurística.
− La prueba en un Android de gama baja y un iPhone con la ruta completa (cámara, GPS, firma) es de 3.5 (compuerta H3);
  3.3 cierra con pruebas automáticas en Chromium y WebKit.
