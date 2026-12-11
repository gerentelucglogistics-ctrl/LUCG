# ADR-028: Clasificación por zona, bloqueos e inventario físico vs lógico
**Estado:** Aceptada · **Fecha:** 2026-12-11 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 2.5
(CONTEXT D-01..D-19) · Complementa ADR-011 (proyección protegida) y ADR-023 (estado por bulto); ADR-004 no cambia

## Contexto
- R32 y el hito H2 piden lo que pasa con un bulto **dentro de la bodega** entre la recepción (2.3, 2.4) y la asignación
  a ruta (3.1): clasificación por zona, bloqueos y un conteo físico contra lo que la plataforma dice que hay.
- La fase 2.2 dejó el núcleo listo (matriz con `CLASIFICADO`, `BLOQUEADO` y `DESBLOQUEADO`, `PERMISO_EVENTO`,
  `envios.clasificar`, `envios.bloquear`, `envios.desbloquear`, catálogo `motivos_bloqueo`) y ningún endpoint ni
  pantalla. `app.envios.zona_id` existe desde 0001 pero ningún código lo escribe; `app.zonas` tiene una zona por
  municipio.
- La fase no agrega estados operativos ni filas a la matriz de transiciones. `docs/dominio/transiciones.md` solo gana
  notas.
- La regla 1 de CLAUDE.md exige `cuenta_id` y RLS en toda tabla de negocio, pero un conteo es de una bodega y cruza
  cuentas (D-07). Ya hay dos excepciones acotadas con ADR: tarifas de repartidor (ADR-012) y periodos de liquidación
  (ADR-016); y un precedente de `cuenta_id` nulo en filas internas (ADR-022).

## Decisión
1. **Zona por envío en la proyección (D-01, D-06, D-17).** La zona es una propiedad del destino y 3.1 asigna a ruta por
   zona, así que vive en el envío (`app.envios.zona_id`), no en el bulto; el estado sigue siendo por bulto (ADR-023).
   - Se deriva de los eventos `CLASIFICADO`, `DESBLOQUEADO` y `CORRECCION` cuando su payload trae `zona_id`; lo que no
     trae zona la conserva. `derivar_envio` parte de `zona_id` nulo.
   - Desde la migración 0020, `zona_id` forma parte de la tupla protegida por el trigger `t_envios_proyeccion`
     (ADR-011): solo cambia con `registrar_evento` (regla 3 extendida a la zona). Un envío nuevo nace con zona nula.
   - **Invariante:** todo bulto en DISPONIBLE_ASIGNACION pertenece a un envío con zona. El servicio la valida después
     de aplicar cualquier evento **salvo CORRECCION** (que no se revalida, D-09 de 1.1); sin zona da 422
     `ZONA_REQUERIDA`. Cubre también los caminos de H3 (DESASIGNADO, NOVEDAD_DECISION), que llegan a DISPONIBLE con la
     zona ya fijada.
   - Un envío con zona solo cambia de zona por CORRECCION. Un `CLASIFICADO` o `DESBLOQUEADO` con una zona distinta de
     la del envío da 409 `ZONA_DISTINTA`; la propuesta para el segundo bulto es la zona del envío, no la del municipio.
2. **Payload de CORRECCION extendido con `zona_id` opcional (D-06).** Una CORRECCION con `zona_id` y sin
   `estado_destino` ni `custodia` solo cambia la zona (no cambia estado, custodia, facturación ni marcas) y deja su
   auditoría como cualquier corrección (con `zona_id` en la proyección antes y después). La zona debe ser activa. La
   fila `* · CORRECCION` de la matriz y ADR-004 no cambian.
3. **Payloads obligatorios de bodega, validados en `registrar_evento` (D-01, D-05, D-16, D-17).** Los valida
   `_validar_bodega` en el servicio, después de aplicar la matriz y antes de insertar, dentro del mismo SAVEPOINT;
   **nunca** la derivación: re-derivar eventos viejos sin zona ni motivo da lo mismo que antes (WR-02), y la derivación
   los tolera ausentes.
   - `CLASIFICADO` exige `zona_id` de una zona activa (`ZONA_INVALIDA` 422) y, si el bulto está en
     CON_DIFERENCIA_RECEPCION, `confirma_diferencia = true` (`DIFERENCIA_SIN_CONFIRMAR` 409, D-05).
   - `BLOQUEADO` exige `motivo` activo de `motivos_bloqueo` (`MOTIVO_INVALIDO` 422) y `observacion` con el motivo
     `OTRO` (`PAYLOAD_INVALIDO` 422, D-16).
   - `DESBLOQUEADO` exige `observacion` (`PAYLOAD_INVALIDO` 422, D-16) y `zona_id` si el envío no tiene zona
     (`ZONA_REQUERIDA` 422, D-17); con zona distinta de la del envío, `ZONA_DISTINTA` 409.
   - Códigos estables: `ZONA_INVALIDA` 422, `ZONA_DISTINTA` 409, `ZONA_REQUERIDA` 422, `DIFERENCIA_SIN_CONFIRMAR` 409,
     `MOTIVO_INVALIDO` 422, `PAYLOAD_INVALIDO` 422.
   - Orden de las comprobaciones en el servicio: permiso → idempotencia → matriz → bodega → custodio.
4. **Bloqueo y desbloqueo por bulto (D-14, D-15, D-10).** Un solo servicio de retención, con `Idempotency-Key`.
   - Retener un envío (D-15) registra **un `BLOQUEADO` por cada bulto** que la matriz admite (el conjunto sale de
     `MATRIZ`, no de una lista a mano); ninguno da 409. Así la vista de retenidos sabe por bulto el motivo, quién y
     desde cuándo, y un desbloqueo puede liberar un bulto sin liberar otro retenido por otro motivo.
   - Ids deterministas `uuid5(NAMESPACE_BODEGA, "<ambito>:<clave>:<bulto_id>")`: un reenvío con la misma clave devuelve
     lo guardado y, aunque la fila de idempotencia haya expirado, los eventos salen como duplicados, no como
     transición inválida.
   - El desbloqueo registra un `DESBLOQUEADO` por bulto BLOQUEADO_BODEGA del envío, o solo el del bulto pedido.
     El desbloqueo del envío entero **no libera** los bultos cuyo bloqueo vigente es `NO_UBICADO`: no están en la
     bodega. La respuesta los cuenta en `omitidos_no_ubicado` y se liberan uno a uno (revisión de 2.5, ME-01).
   - `NO_UBICADO` bloquea **solo un bulto**: exige `bulto_id` y `conteo_id` de un conteo CERRADO cuyo contenido tiene
     ese bulto en el grupo `NO_ENCONTRADO` (D-10); si no, 409. El motivo `NO_UBICADO` no se ofrece en el bloqueo
     general.
   - El reporte es inmutable, pero un `NO_ENCONTRADO` deja de valer cuando algo posterior al cierre dice que el
     bulto está. Eso es un evento del bulto o del envío que no es `BLOQUEADO` ni una CORRECCION solo de zona (por
     ejemplo, un `DESBLOQUEADO` o un `CLASIFICADO`), o una lectura IDENTIFICADO en otro conteo. Ese caso da 409
     `NO_UBICADO_INVALIDO`. El detalle del conteo cerrado trae `no_encontrados_actuales` con la misma regla, y la
     consola ofrece retener solo lo `retenible` (revisión de 2.5, ME-02).
5. **Conteo de inventario (D-07, D-08, D-12, D-13).** Es un **documento sin eventos**: no registra eventos ni mueve
   estados o custodia; las diferencias se resuelven después con eventos existentes desde el reporte.
   - `app.conteos_inventario` (cabecera) **sin `cuenta_id`**: tercera excepción acotada a la regla 1, como ADR-012 y
     ADR-016. El conteo es de una bodega, lo hace el personal de LUCG y cruza cuentas; separarlo por cuenta rompería el
     conteo total (D-07) y duplicaría la sesión física. Solo interno (RLS `interno_*`), en `EXCEPCIONES_SIN_CUENTA` de
     `test_rls_completa.py` con esta justificación.
   - `app.conteo_lecturas` **con `cuenta_id`**, nulo solo en lecturas `NO_IDENTIFICADO` y `AMBIGUO` (precedente
     ADR-022). Solo interno hasta el portal (5.2). Inmutables.
   - Estados ABIERTO → CERRADO | ANULADO. Al cerrar se congela el contenido con huella (patrón de ADR-018); un trigger
     impide cambiarlo y rechaza lecturas en un conteo que no está ABIERTO.
   - PDF **perezoso y determinista** (fecha = `cerrado_en`) en el bucket privado `actas`, ruta `conteos/<id>.pdf`,
     generado al pedir la descarga y servido con URL firmada de 300 s (regla 6). Sin job ni correo: el conteo no
     registra eventos.
   - **Contrato del contenido congelado** (lo usan los planes 08 y 10): `version: 1`; datos del conteo (número,
     bodega, filtros, `abierto_en`, `cerrado_en`, quién abrió y quién cerró); `totales` por grupo; y `renglones[]`, cada
     uno con `grupo` en `PRESENTE` | `NO_ENCONTRADO` | `FUERA_DE_INVENTARIO` | `NO_IDENTIFICADO` | `MOVIDO` |
     `FUERA_DEL_FILTRO` y `bulto_id` (nulo solo en `NO_IDENTIFICADO`), más envío, cuenta, guía, código mostrado,
     estado y custodia actuales y zona según el grupo; los no identificados con el código leído y cuántas veces. **Sin
     datos del destinatario.**
6. **Lógico al cierre y «movido» (D-09).** El lógico se calcula en la transacción del cierre, después de bloquear la
   cabecera.
   - Lógico: bultos en estados del grupo «en-inventario» de `GRUPO_PANEL` (no una lista a mano) con custodia BODEGA
     de la bodega del conteo, tratando `custodia_id` nulo como la bodega principal (IMILE legado, D-15 de 2.2), más el
     filtro de cuenta o zona si lo hay.
   - **Fuera del lógico, a propósito (D-07; revisión de 2.5, LO-07).** DEVUELTO_BODEGA («devueltos-bodega») y
     ASIGNADO («asignados», D-11) quedan fuera aunque su custodia sea BODEGA. Un devuelto que falta no sale como
     NO_ENCONTRADO, y uno leído sale FUERA_DE_INVENTARIO con su estado y custodia. Es un hueco aceptado. El PDF lo
     dice («No incluye: devueltos a bodega ni asignados»). Si LUCG quiere controlar la mercancía devuelta en el
     conteo, se abre una fase que cambie D-07: el lógico pasaría a ser «custodia BODEGA de esta bodega y estado no
     terminal».
   - «Movido»: un candidato a `NO_ENCONTRADO` o `FUERA_DE_INVENTARIO` cuyo bulto **cambió de verdad de pertenencia al
     grupo** (estado en «en-inventario» y custodia BODEGA de la bodega del conteo) con algún evento en
     `[abierto_en, cerrado_en]`. Se comprueba re-aplicando los eventos del envío con `aplicar_envio` y comparando la
     pertenencia antes y después de cada evento de la ventana.
   - `EVENTOS_QUE_MUEVEN_INVENTARIO` (derivado de `MATRIZ`: tipos que pueden cambiar la pertenencia, más CORRECCION,
     IMILE_LLEGADA, IMILE_ENTREGA y SINIESTRO) es **solo un prefiltro** para no re-aplicar envíos sin eventos
     relevantes.
   - Un `BLOQUEADO` desde RECIBIDO_BODEGA (D-15) o una CORRECCION solo de zona (D-06) no cambian la pertenencia, así
     que un bulto no leído con esos eventos sigue `NO_ENCONTRADO` y puede pasar a `NO_UBICADO` (D-10).
   - **Salientes (D-09):** los candidatos a `MOVIDO` incluyen también los bultos no leídos y fuera del lógico al cierre
     de los envíos del filtro con algún evento del prefiltro en la ventana: si estaban en el grupo y salieron durante el
     conteo son `MOVIDO`; si no cambiaron de pertenencia en la ventana no aparecen en ningún grupo.
7. **`NO_UBICADO` es un código estable nuevo de `motivos_bloqueo`** («No ubicado en conteo», migración de catálogo,
   regla 8), no un estado. El coordinador lo libera al aparecer el bulto o decide después con eventos existentes.

### Preguntas abiertas resueltas
- **P1, varios bultos sin código propio:** se clasifica el primer bulto, por (código, id), que admite la operación
  (mismo criterio que D-05 de 2.3 en la recepción); para distinguir cajas, la etiqueta LUCG (ADR-027).
  - Leer dos veces la misma caja por la guía clasifica otra caja que tal vez no llegó. Por eso la lectura lo dice
    (`elegido_por_guia`) y la consola pide imprimir la etiqueta LUCG (revisión de 2.5, HI-01).
  - **No aplica al conteo.** El conteo certifica presencia caja por caja. Ahí la guía o la referencia de un envío
    de varios bultos, con o sin código propio, da `LEER_CODIGO_BULTO` y nunca elige un bulto. Si eligiera, la misma
    caja leída N veces daría N bultos PRESENTE y escondería un faltante. Sin código propio se cuenta con la etiqueta
    LUCG `guía-NN`.
- **P2, lo leído fuera del filtro:** va al grupo informativo `FUERA_DEL_FILTRO`, sin diferencia.
- **P3, confirmación de D-05:** se exige solo con el **bulto** en CON_DIFERENCIA_RECEPCION (es la fila de la matriz);
  un envío CON_DIFERENCIA_RECEPCION por A3 (bulto por recibir) solo muestra un aviso.
- **P4, corrección de zona:** solo en envíos no terminales con algún bulto DISPONIBLE_ASIGNACION, BLOQUEADO_BODEGA o
  ASIGNADO; es un control del endpoint, no de la derivación.
- **P5, pantallas:** tres pantallas («Clasificar», «Retenidos», «Inventario») en una sección «Bodega» de la consola.

### Supuestos
- **A3:** la zona es una por envío (nunca bultos del mismo envío a zonas distintas). Si LUCG la quisiera por bulto,
  columna en `bultos` y otra regla de agregación.
- **A4:** «días retenido» se cuentan en días calendario de Bogotá, calculados en la API.
- **A5:** la vista de retenidos se ve con `envios.bloquear`; desbloquear exige `envios.desbloquear`.
- **A6:** los conteos se pueden anular (abiertos por error) por el coordinador, con motivo, sin borrar filas.

## Alternativas descartadas
- **Zona por bulto:** no tiene sentido operativo (3.1 asigna a ruta por zona y un envío va a un destino) y obligaría a
  otra regla de agregación.
- **Estado o evento nuevo para la clasificación o para «no ubicado»:** la matriz ya tiene `CLASIFICADO`; un estado
  `NO_UBICADO` duplica BLOQUEADO_BODEGA con un motivo.
- **Validar los payloads en la derivación:** re-derivar eventos viejos sin zona fallaría o daría otro resultado.
- **Un evento `BLOQUEADO` sin `bulto_id` por envío:** la vista de retenidos no sabría qué bloqueo retuvo cada bulto y
  no se podría liberar un bulto sin liberar otro.
- **Un conteo por cuenta (cabecera con `cuenta_id`):** rompe el conteo total de la bodega y duplica la sesión física.
- **Conteo que registra eventos o corrige estados al cerrar:** mezcla constancia y decisión; D-08 lo prohíbe.
- **«Movido» = cualquier evento en la ventana:** un CLASIFICADO o un BLOQUEADO hecho desde el detalle ocultaría un
  faltante real; por eso se exige cambio real de pertenencia.

## Consecuencias
+ 3.1 asigna a ruta desde DISPONIBLE_ASIGNACION siempre con zona (invariante del punto 1).
+ La zona queda derivada y protegida como el resto de la proyección; un cambio de zona queda auditado.
+ El reporte de conteo se congela y se puede descargar como constancia sin mover nada.
− Las pruebas que registran CLASIFICADO, BLOQUEADO o DESBLOQUEADO sin payload (exhaustiva, concurrencia, custodia) se
  ajustan antes de tocar el servicio.
− `cli_custodia sembrar` no se reejecuta en dev (Pitfall 4): sus ids son deterministas y su CLASIFICADO no trae zona; el
  envío sintético E2E-CUSTODIA-2-2 conserva su CLASIFICADO sin zona, válido al re-derivar porque la derivación tolera la
  ausencia.
− Tercera excepción a la regla 1 (`app.conteos_inventario`), acotada a una cabecera interna.
