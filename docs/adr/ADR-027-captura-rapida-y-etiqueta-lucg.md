# ADR-027: Captura rápida y etiqueta LUCG
**Estado:** Aceptada · **Fecha:** 2026-12-11 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 2.4
(CONTEXT D-01..D-10) · Enmienda el orden de identificación de ADR-026

## Contexto
- R30 pide que una relación de llegada pueda entrar por archivo, API, portal o **captura rápida**, y que la etiqueta
  LUCG se imprima **solo para bultos sin código**. La fase 2.4 cubre la captura en la consola (formulario «Nuevo envío»
  y envío de un sobrante) y la etiqueta LUCG con su impresión.
- ADR-026 dejó abierto el caso de los rótulos genéricos: una cuenta puede repetir `CAJA-0001` entre relaciones y los
  escaneos operativos que usan `resolver_referencia` (clasificación en 2.5, ruta en 3.1) ven AMBIGUO. Su salida
  anunciada es una etiqueta LUCG única por bulto.
- En 2.3 un sobrante es un renglón del acta y no crea envío (ADR-024); la bodega no podía convertirlo en envío porque
  no tenía `envios.crear`.
- La fase no agrega estados operativos ni filas a la matriz de transiciones (D-05).

## Decisión
1. **Un servicio, dos puertas (D-01).** La captura es un solo servicio de `modules/recepcion` con dos rutas, ambas con
   `Idempotency-Key` (regla 4): `POST /api/v1/capturas` (formulario «Nuevo envío», permiso `envios.capturar`) y
   `POST /api/v1/relaciones/{relacion_id}/sobrantes/{novedad_id}/envio` (envío de un sobrante, permiso
   `envios.recibir`). Una cuenta con conector (IMILE) da 409 `CUENTA_CON_CONECTOR` en las dos: sus envíos entran solo
   por el conector.
2. **Eventos existentes (D-05).** La captura registra `ENVIO_CREADO` (payload con `relacion_id`, `origen`
   `SOBRANTE` | `FORMULARIO` e `incluye_recogida: false`) y, si la caja está aquí, un `RECEPCION_ESCANEO` por bulto en la
   misma transacción. La primera `RECEPCION_ESCANEO` fija `fecha_limite` con la hora del servidor (ADR-026, punto 5).
   No hay tipo de evento ni estado nuevo; `docs/dominio/transiciones.md` no gana filas y la tabla evento → permiso no
   cambia. Solo `modules/envios` escribe eventos (regla 3).
3. **Bodega crea envíos (A3).** Bodega suma `envios.crear` para que el operador cree el envío de un sobrante: es solo el
   permiso del evento `ENVIO_CREADO`, ninguna ruta lo exige. `envios.capturar` es solo de superadministrador y
   coordinador (ámbito `lucg`); la captura por la propia cuenta es de 5.2. `etiquetas.imprimir` es de superadministrador,
   coordinador y bodega.
4. **Relación de captura (D-03).** Lo capturado con el formulario entra en una relación con
   `app.relaciones.origen = 'CAPTURA'`, una sola no CERRADA por cuenta (`relaciones_captura_abierta`). Nace ABIERTA con
   `nombre_archivo = 'Captura en consola'` y `fecha_anunciada` = fecha de Bogotá. Sin «caja aquí», el envío queda
   GUIA_CREADA con custodia REMITENTE (fila `(nuevo) · ENVIO_CREADO`) y se recibe después leyendo su etiqueta; el acta de
   la relación es la constancia de mostrador.
   - **Política de cierre (sin cierre automático).** El acta se emite con la acción de siempre (`actas.cerrar`) al final
     de cada jornada con capturas en mostrador o cuando la cuenta pide su constancia (runbook §9).
   - Lo capturado sin «caja aquí» y no recibido sale como FALTANTE de recepción (ADR-024 §6: sin evento FALTANTE, el
     envío sigue GUIA_CREADA con custodia de la cuenta). La relación queda EN_RECEPCION y sigue siendo la captura
     abierta de la cuenta: las capturas de los días siguientes entran en ella y cada cierre emite un acta
     complementaria. Cuando la caja llega, leer su etiqueta la recibe ahí.
   - La notificación y la aceptación tácita de 24 h corren como en cualquier acta (ADR-024 §8): lo que la cuenta acepta
     en silencio sobre un pendiente es que LUCG no tenía esa caja al cierre, que es la constancia correcta. Una cuenta
     sin destinatarios deja la notificación FALLIDA y el acta EMITIDA sin plazo.
   - `cerrar_relacion` (cierre por el coordinador) de una relación CAPTURA con envíos por recibir da 409
     `CAPTURA_CON_PENDIENTES`: una relación de captura solo queda CERRADA sin nada por recibir.
   - Una relación de captura CERRADA no vuelve a recibir (a diferencia de la relación por archivo, que ADR-024 reabre
     de CERRADA a EN_RECEPCION): leer, registrar un sobrante, crear el envío de un sobrante o deshacer una lectura en su
     sesión da 409 `RELACION_NO_ABIERTA` (error existente) y la consola no ofrece «Iniciar recepción» para ella. Así
     nunca hay dos relaciones de captura no CERRADAS de la misma cuenta. Ya CERRADA, la siguiente captura abre otra.
   - Pendiente cuya caja nunca llega: en esta fase no hay forma de dar de baja el envío (ninguna ruta ni pantalla
     registra ANULADO). La relación de captura sigue EN_RECEPCION y ese envío sigue saliendo como FALTANTE de recepción
     en cada acta de la relación hasta que la caja llegue (ver `## Consecuencias`).
5. **Sobrante con envío (D-02; preguntas abiertas 1 y 3).** El diálogo del sobrante pide los bultos presentes y todos
   se crean y se reciben, un `RECEPCION_ESCANEO` por bulto. Sus filas en `relacion_bultos` llevan `anunciado = false` y
   la novedad guarda `recepcion_novedades.envio_id`. En el acta sigue siendo un SOBRANTE, ahora con su `guia_lucg`, y su
   envío recibe `RECEPCION_CERRADA` con el resto. Un sobrante ya incluido en un acta da 409 `SOBRANTE_EN_ACTA` (la
   huella del acta no cambia); uno ya capturado da 409 `SOBRANTE_YA_CAPTURADO`.
6. **Datos (D-04; pregunta abierta 2).** La captura valida con la misma función que la plantilla de relación
   (`validar_datos`). La referencia es opcional: sin ella se usa una referencia sintética de tipo `captura` igual al id
   del evento `ENVIO_CREADO`, y los bultos llevan códigos `{ref}#i` con `codigo_propio = false`. Una cuenta OCASIONAL
   exige remitente (`app.envios.remitente`). Lo capturado se muestra con su código de etiqueta, no con la referencia
   sintética.
7. **Código de etiqueta (D-06, D-07).** `{guia}-{posicion:02d}`, 16 caracteres (`LUCG000000123-02`). `MAX_BULTOS = 99`
   fija 2 dígitos. La posición sale de `relacion_bultos.posicion` (única por envío, migración 0019); el código se deriva
   y nunca se guarda. Al leer, se normalizan mayúsculas y `'` → `-` solo si el resto calza con el patrón (lector HID con
   distribución latinoamericana). La plantilla y la captura rechazan con `CODIGO_RESERVADO` una referencia o un código de
   bulto que tenga el patrón de la etiqueta.
8. **Identificación (D-07; enmienda ADR-026).** La etiqueta es el paso 0 del orden de identificación de ADR-026 (punto
   3), antes de la relación de la sesión: identifica un bulto único y nunca da AMBIGUO. En `resolver_referencia` (R10)
   el nivel `etiqueta` va antes de `guia_lucg`. Si el texto tiene el patrón pero no calza con un bulto, siguen los
   niveles de siempre.
9. **A qué bultos (D-08; pregunta abierta 4).** Por defecto se etiquetan los bultos con `codigo_propio = false`. A
   pedido, un bulto con código propio de una cuenta sin conector. Nunca se etiqueta ni se resuelve por etiqueta un
   bulto de una cuenta con conector: imprimir da 409 `CUENTA_CON_CONECTOR` y el resolvedor excluye el patrón para esas
   cuentas (nunca se reetiquetan bultos de IMILE).
10. **PDF (D-09; a criterio).** fpdf2, página de 100×50 mm por bulto. Code128 (X = 0,375 mm) y QR con el mismo texto,
    dibujados con `rect` (vectorial). Contenido de la variante SUBCONTRATISTA: «bulto n/N», guía, cuenta, destinatario,
    teléfono enmascarado («•••• 4567»), dirección, municipio y operador responsable. Se genera en memoria, sin Storage,
    con `Cache-Control: no-store`; `ViewerPreferences` con `PrintScaling /None`; sin ZPL.
    - Variante SERVICIO_PROPIO diseñada e inactiva: pedirla da 409 `ETIQUETA_CRC_NO_DISPONIBLE`. Su diseño explícito
      nombra los 9 campos que HP-05 enumera (`CAMPOS_CRC` en `etiquetas/pdf.py`): remitente, destinatario, contenido,
      fecha y hora de admisión, peso, valor declarado, identificador, código de barras y canales de PQR.
    - Ya los tiene la plataforma: destinatario, valor declarado, identificador (= guía LUCG) y código de barras;
      remitente solo en OCASIONAL. Faltan: contenido, fecha y hora de admisión impresas, peso y canales de PQR.
    - Quedan 6 de los 15 campos mínimos que HP-05 no enumera («entre otros», `CAMPOS_CRC_POR_IDENTIFICAR = 6`).
    - Todo se cierra en la fila «HP-05, HP-06, … — Guía, prueba de entrega…» de `docs/legal/riesgos.md` (abogado,
      abierto) antes de activar la variante.
    - El peso máximo por envío es un parámetro del contrato, sin regla fija en código (HP-04).
11. **Auditoría (D-07).** `app.impresiones_etiqueta` es inmutable: una fila por envío por petición, con motivo
    `PRIMERA` | `REIMPRESION` | `A_PEDIDO` y lote. Reenviar la misma `Idempotency-Key` regenera los mismos bytes sin
    otra fila. Resolver una etiqueta no depende de esta tabla.
12. **Dependencias.** Ejecución: python-barcode 0.16 (patrón de módulos de Code128) y segno 1.6 (matriz del QR), puro
    Python y sin dependencias. Solo desarrollo: zxing-cpp 3.2 (decodifica Code128 y QR en las pruebas y la compuerta) y
    pypdfium2 5 (rasteriza el PDF sin poppler); no entran a la imagen (`uv sync --no-dev`).

    | En lugar de | Se podría usar | Por qué no |
    | --- | --- | --- |
    | python-barcode + segno | zxing-cpp también como escritor | Metería un binario C++ en la imagen de la API, con versiones muy seguidas; para leer en pruebas sí, para producir no |
    | segno | qrcode 8.2 | Necesita Pillow o pypng y sale ráster; segno da la matriz para dibujarla vectorial |
    | Dibujar con `rect` | `pdf.image(svg)` con `SVGWriter` | Depende del parser SVG de fpdf2 y del tamaño que escribe el writer; con `rect` el ancho del módulo es exacto |
    | pypdfium2 | pdf2image | Requiere poppler instalado en el sistema (CI y Mac) |
    | Code128 | Code39 nativo de fpdf2 | D-09 fija Code128; Code39 ocupa ~40 % más ancho para el mismo texto |

## Alternativas descartadas
- **Tipo de evento nuevo para la captura (`CAPTURA_RAPIDA` o similar):** duplica lo que `ENVIO_CREADO` +
  `RECEPCION_ESCANEO` ya expresan y obliga a tocar la matriz, la tabla evento → permiso y la agregación.
- **Relación nula (envíos capturados sin relación):** el envío sin «caja aquí» no se podría recibir escaneando (la
  recepción identifica por relación) y no habría acta de mostrador.
- **Relación de archivo abierta como contenedor de capturas:** mezcla lo anunciado por la cuenta con lo capturado en
  mostrador, y reabrir una relación CERRADA rompería la regla de una captura abierta por cuenta.
- **Guardar el código de etiqueta en `app.bultos`:** duplica un dato derivable de guía y posición, y choca con la
  unicidad por envío de ADR-026.
- **zxing-cpp como escritor:** ver la tabla del punto 12.
- **qrcode / PNG incrustado:** al imprimir a 203 dpi el remuestreo empasta las barras; el vector es exacto.
- **Code39 nativo de fpdf2:** ver la tabla del punto 12.
- **ZPL para la impresora térmica:** ata la plataforma a un modelo de impresora; el PDF imprime en cualquiera.

## Consecuencias
+ Los rótulos genéricos dejan de ser un problema en la operación: cada bulto sin código propio tiene una etiqueta única
  que se resuelve sin AMBIGUO (cierra la consecuencia negativa de ADR-026).
+ Un sobrante se convierte en envío en el mismo acto, sin salir de la recepción.
+ El acta de mostrador se notifica y se acepta en silencio como cualquier acta; no hay un circuito aparte.
+ Las relaciones pueden no tener archivo (origen CAPTURA) y la consola lo muestra.
− Un pendiente de captura cuya caja nunca llega no se puede dar de baja todavía y se repite como FALTANTE de recepción en
  cada acta de la relación. Idea diferida: anular envíos desde la consola, en una fase futura.
− Bodega tiene `envios.crear`; el riesgo es acotado porque ninguna ruta lo exige (T-2.4-06).
− La etiqueta de servicio propio no se puede imprimir hasta cerrar HP-05 con el abogado.

### Riesgos
- **A1, lector HID con distribución de teclado.** Un lector configurado como teclado de EE. UU. en un equipo con
  distribución latinoamericana puede escribir `'` en lugar de `-`. Se normaliza solo cuando el resto calza; el runbook
  pide configurar el idioma del lector y el QR por cámara no tiene el problema.
- **A2, `PrintScaling`.** No todos los visores respetan `PrintScaling /None`; el runbook pide «Tamaño real / 100 %» y
  papel de 100×50 mm en el diálogo de impresión.
- **A5, ancho de módulo.** Con X = 0,25 mm el Code128 no se lee a 150 ni a 203 dpi; se fija X = 0,375 mm y la prueba del
  PDF decodifica a 203 y 300 dpi. El runbook deja la calibración de la impresora.
