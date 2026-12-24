# ADR-033: Novedades, política de intentos y cierre de ruta
**Estado:** Aceptada · **Fecha:** 2026-12-17 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 3.4
(CONTEXT D-01..D-20) · Extiende ADR-029 §2-§3 (hoja vigente, validación de rutas, CERRADA), ADR-030 §3 (contrato de
`/sync/eventos`) y ADR-031 §8-§9 (evidencias y recaudo); complementa ADR-004 (eventos inmutables), ADR-023 (estado por
bulto), ADR-028 (retenido) y ADR-032 (marca derivada)

## Contexto
- R44 pide novedades con causa y evidencia, política de intentos, reprogramación, cierre de ruta con escaneo de retorno
  y FALTANTE; R34 pide el regreso del vehículo con responsable. 3.3 dejó la entrega sin red (ADR-031) y anunció que la
  novedad, el retorno, la legalización y CERRADA son de 3.4.
- D-18 fija «sin estados ni filas nuevas en la matriz salvo resolver notas “por confirmar”; cualquier caso borde nuevo
  en `derivacion.aplicar` → fila/nota en `docs/dominio/transiciones.md` y ADR el mismo día».
- La investigación (`03.4-RESEARCH.md`) encontró en el código cuatro huecos que el CONTEXT no ve: FALTANTE solo existe
  desde EN_RUTA y ENTREGADO_PARCIAL (Hallazgo 1); una segunda novedad el mismo día es `TRANSICION_INVALIDA` (Hallazgo 1);
  RETORNO_BODEGA **no** limpia la hoja vigente, al revés de lo que dice ADR-029 §2 (Hallazgo 2); y el reintentar
  automático de D-16 lo registra bodega, que no tiene `envios.decidir_novedad` (Hallazgo 4). Además la fila
  `CON_NOVEDAD · NOVEDAD_DECISION` deja custodia REPARTIDOR en DISPONIBLE_ASIGNACION (Hallazgo 3) y `/envios/{id}`
  mostraría la nota, las fotos y el GPS de la novedad a todos los roles (Hallazgo 5).
- La política de intentos (`intentos_max`, `intentos_ventana_dias`) vive en `contratos.reglas` (1–10 y 1–30) y nunca se
  aplicaba: ningún flujo registraba INTENTO_FALLIDO.

## Decisión
1. **Matriz: cuatro filas nuevas, sin estados nuevos (D-18, Hallazgo 1, Q1).** Este punto **enmienda la primera
   cláusula de D-18** («sin estados ni filas nuevas en la matriz») usando su propia cláusula de caso borde («cualquier
   caso borde nuevo → fila/nota en `transiciones.md` y ADR el mismo día»): sin las filas de FALTANTE la hoja con un
   bulto perdido no cierra nunca (D-11) y sin el autobucle no hay segunda novedad el mismo día (D-05). No hay estados,
   tipos de evento ni custodias nuevos.
   - `EN_PODER_REPARTIDOR · FALTANTE · USUARIO → FALTANTE · NINGUNA · H3` (recibido y nunca iniciado que no vuelve).
   - `CON_NOVEDAD · FALTANTE · USUARIO → FALTANTE · NINGUNA · H3`.
   - `REPROGRAMADO · FALTANTE · USUARIO → FALTANTE · NINGUNA · H3`.
     Las tres con «no vuelve al cerrar ruta; responsable = último custodio» (`_servidor.responsables`, 2.2).
   - `CON_NOVEDAD · INTENTO_FALLIDO · USUARIO → CON_NOVEDAD · (igual) · H3` (autobucle: otra visita; cuenta un intento
     por día, D-05).
   - `(NOVEDAD_DECISION, USUARIO)` **admitido sin cambio de estado sobre DISPONIBLE_ASIGNACION** (decisión del planner):
     un envío que se agota por ventana estando disponible necesita el intento extra de D-06/D-07, y sirve también para
     fijar la fecha acordada de uno no agotado (§7). Va a `EVENTOS_SIN_CAMBIO` y a la tabla de eventos sin cambio de
     estado de `transiciones.md`.
   - Las notas «por confirmar: coordinación» de `CON_NOVEDAD · INTENTO_EXITOSO` (reintento el mismo día, D-03) y
     `FALTANTE · RETORNO_BODEGA` (el bulto aparece, D-11) quedan **confirmadas**.
   - Las filas se escriben en `estados.py` (`FILAS`) y en `transiciones.md` en el plan 03.4-02; la paridad
     (`test_estados_vs_doc.py`) y las exhaustivas las cubren.
2. **La hoja vigente se limpia con RETORNO_BODEGA (D-10, Hallazgo 2).** `derivacion._LIMPIAN_HOJA = {DESASIGNADO,
   RETORNO_BODEGA}`: el retorno deja el bulto sin hoja aunque DEVUELTO_BODEGA no sea del grupo «en-inventario».
   - Los retornados de una hoja se cuentan por el payload `hoja_ruta_id` del evento RETORNO_BODEGA (lo pone el servidor),
     como `recaudo_en_poder_por_hoja` cuenta los RECAUDO_COBRADO; nunca por `bultos.hoja_ruta_id`.
   - FALTANTE **conserva** la hoja (el bulto sigue siendo de esa hoja hasta que aparece); `FALTANTE → RETORNO_BODEGA`
     también la limpia.
   - Re-derivación de dev igual (D-19): antes del ciclo 1 se comprueba en dev que no hay bultos DEVUELTO_BODEGA con hoja
     (A9) y `just custodia-dev comparar` debe dar 0 distintos.
   - Enmienda la afirmación incorrecta de ADR-029 §2 (ver la enmienda en ADR-029).
3. **Ítem `NOVEDAD` de `/sync/eventos` (D-01, D-02, D-17).** Payload (≤ 8 KB, `extra="forbid"`):
   `{envio_id, bultos[], causa, nota?, evidencias[{id, clase: FOTO, sha256, bytes}] (0..3), ubicacion{lat, lon,
   precision_m, hora} | ubicacion_falta}`.
   - Un INTENTO_FALLIDO **por bulto** EN_RUTA o CON_NOVEDAD (nunca sin `bulto_id`), con payload `{hoja_ruta_id,
     vehiculo_id, novedad_id, causa, nota?, evidencias, gps | ubicacion_falta}` y las coordenadas en la columna
     `app.eventos.coordenadas` (ADR-031 §7). `novedad_id` es el id del ítem. Después de una entrega parcial aplica a los
     bultos restantes (D-01).
   - Atómico por el SAVEPOINT del ítem (entra completo o se rechaza completo). Ids `uuid5(NAMESPACE_SYNC,
     "<actor>:<ítem>")` para el primero y `"<actor>:<ítem>:<bulto>"` para los demás; el evento previo se busca
     **antes** de validar nada (reenvío → `duplicado`, también con la hoja ya cerrada; otro contenido →
     `ITEM_REUTILIZADO`).
   - Fotos por el mismo `POST /evidencias/{id}` de 3.3, con `entrega_id` = id del ítem NOVEDAD y `evento_id` = primer
     INTENTO_FALLIDO; la tabla `app.evidencias_entrega` sirve sin cambios. Una `ubicacion` inválida se guarda como
     `SIN_POSICION` y nunca rechaza (3.3 D-04).
   - Rechazos estables: `CAUSA_INVALIDA` (causa inexistente o inactiva), `EVIDENCIA_REQUERIDA` (faltan las fotos que
     exige la causa), `NOTA_REQUERIDA`, `YA_EN_BODEGA` (el bulto ya volvió a bodega, Q2), `YA_ENTREGADO`,
     `LO_TIENE_OTRO`, `NO_EN_TU_HOJA`, `HOJA_CERRADA`.
   - `HOJA_CERRADA` se comprueba **por bulto en el manejador** (NOVEDAD, REPROGRAMADO y también la ENTREGA de 3.3),
     después del previo y antes de `registrar_evento`: `aplicar_envio` corre antes de `_validar_rutas` y un bulto
     FALTANTE de una hoja cerrada daría `TRANSICION_INVALIDA` (la matriz no tiene FALTANTE · INTENTO_*).
   - `_validar_rutas` gana INTENTO_FALLIDO en su grupo de ruta (hoja vigente del actor, EN_CURSO, no CERRADA, custodia
     del actor): toda puerta futura lo hereda.
   - Sin RECAUDO_COBRADO: una novedad RECAUDO_INCOMPLETO no cobra nada y el recaudo sigue PENDIENTE (Pitfall 10).
4. **Ítem `REPROGRAMADO` (D-08).** Payload `{envio_id, bultos[], fecha_acordada?: YYYY-MM-DD, novedad_id?}`; un
   REPROGRAMADO por bulto CON_NOVEDAD, ids como §3.
   - `fecha_acordada` entre la fecha de Bogotá del hecho y esa fecha + 7 días (A6); fuera de rango →
     `FECHA_ACORDADA_INVALIDA`. Con fecha se muestra «Pendiente de reintento»; sin ella, «Reprogramado» (D-08 de 0.2).
   - El repartidor reprograma con la custodia del bulto; el coordinador reprograma desde la consola **sin** custodia
     (`envios.reprogramar` {S, C, R} ya existe); en los dos, la hoja vigente no CERRADA.
   - La **fecha acordada vigente** se deriva en lectura: la del último REPROGRAMADO o NOVEDAD_DECISION con
     `fecha_acordada` posterior al último INTENTO_FALLIDO. Solo se muestra y orienta la próxima asignación; no crea hojas.
5. **Evidencia por causa en el catálogo (D-02, D-04, A1, A2, A10).** Columnas `exige_foto` y `exige_nota` (`boolean not
   null default false`) en `app.causas_novedad`, componibles (regla 8):

   | Código | exige_foto | exige_nota |
   |--------|-----------|-----------|
   | AUSENTE, RECHAZADO, DIRECCION_INCORRECTA (D-02) | sí | no |
   | NO_CONTACTABLE, RECEPTOR_NO_AUTORIZADO | sí | no |
   | OTRO (D-02, HP-07 «Otros con descripción»), ZONA_RIESGO, CLIMA | no | sí |
   | DANO | sí (el bulto dañado) | sí |
   | REPROGRAMADO_DESTINATARIO, RECAUDO_INCOMPLETO | no | no |

   - Causas nuevas `RECEPTOR_NO_AUTORIZADO` («Solo estaba un tercero sin autorización», cierra 3.3 D-12) y
     `RECAUDO_INCOMPLETO` («No pagó el valor completo», cierra 3.3 D-14), origen DESTINATARIO, categoría «No entregado»,
     sin alias, con `on conflict (codigo) do nothing`.
   - La ruta descargada lleva las causas activas con su exigencia; la app las refleja y la API **revalida contra el
     catálogo vigente** (regla 5). Si el catálogo cambió entre la descarga y la subida, se acepta el rechazo raro como
     «No se pudo subir» (A10).
6. **Política de intentos (D-05, D-06, D-07, A3, A4, A5).** Función pura `envios.intentos.politica(fallidos, extras, *,
   intentos_max, ventana_dias, entregado, ahora)` → `PoliticaIntentos{usados, maximo, primer_intento, ventana_vence,
   agotado, fecha_acordada}`, sin I/O ni reloj.
   - **Un intento por envío por día de Bogotá** con `app.hora_efectiva` (3.3 D-17): dos novedades el mismo día o dos
     bultos el mismo día cuentan uno (D-05). Solo INTENTO_FALLIDO de USUARIO sin `_servidor.conflicto`.
   - **Ventana inclusiva desde el primer intento** (D-07, A3): `ventana_vence = primer_intento + ventana_dias − 1`, días
     calendario.
   - **Contrato** vigente el día del primer intento (A4): un contrato nuevo no mueve una política en curso.
   - **Agotado** = no entregado y (`usados ≥ maximo` o hoy > `ventana_vence`). Cada NOVEDAD_DECISION `INTENTO_EXTRA`
     sube el máximo en 1 y deja el envío no agotado hasta el siguiente INTENTO_FALLIDO (A5).
   - **«Intentos agotados» es derivado en lectura** (como «Vencido» de 1.3), **nunca** en `envios.marcas` (a diferencia
     de `entregado_por_lucg`, ADR-032): depende del reloj y del contrato, y la proyección debe ser función solo de los
     eventos para re-derivar igual (D-18 dice «marca derivada»; aquí se precisa dónde).
   - **Bloquea ASIGNADO en toda puerta** (asignar y mover): `_validar_rutas` → `INTENTOS_AGOTADOS` 409; es la excepción
     a «avisos que no bloquean» de 3.1 por regla de contrato (D-06). La lectura de asignación devuelve el resultado
     `INTENTOS_AGOTADOS` (no el `AGOTADO` de 3.1, que significa otra cosa) con usados/máximo y ventana.
   - Se usa en la asignación, el retorno (D-16), la ruta descargada (solo para mostrar) y la lista de novedades.
7. **Decisiones del coordinador (D-06, D-15, D-16, Hallazgo 3, Q3).** NOVEDAD_DECISION con payload `{decision:
   REINTENTAR | INTENTO_EXTRA | REPROGRAMAR, motivo?, fecha_acordada?, automatica?, hoja_ruta_id?}`; `decision` se
   valida en el servicio, nunca en la derivación (WR-02).
   - **REINTENTAR** solo sobre bultos en bodega (DEVUELTO_BODEGA). Sobre CON_NOVEDAD la consola solo ofrece
     **reprogramar** (evento REPROGRAMADO): la fila `CON_NOVEDAD · NOVEDAD_DECISION` dejaría un bulto DISPONIBLE con
     custodia REPARTIDOR (Hallazgo 3). La fila no se toca; el servicio lo impone.
   - **INTENTO_EXTRA** exige `motivo` no vacío; sobre DEVUELTO_BODEGA lleva a DISPONIBLE_ASIGNACION y sobre
     DISPONIBLE_ASIGNACION no cambia el estado (§1).
   - **REPROGRAMAR** sobre DEVUELTO_BODEGA o DISPONIBLE_ASIGNACION no agotados es NOVEDAD_DECISION con
     `fecha_acordada` (Q3, opción a, más la fila sin cambio de §1).
   - REINTENTAR y REPROGRAMAR sobre un envío **agotado** → `INTENTOS_AGOTADOS`: el agotado sigue DEVUELTO_BODEGA hasta
     el INTENTO_EXTRA con motivo (D-06, D-16). La devolución con acta es de 4.1.
8. **Cierre de ruta en la consola (D-09..D-16, Q4).** Sección «Cierre de ruta» del detalle de la hoja; **supera la
   UI-SPEC de 0.3 en ese punto** (el cierre no está en la PWA: quien recibe escanea, D-09); sus textos de «Novedad» sí
   aplican. Rutas, todas idempotentes (`Idempotency-Key`, regla 4):
   - `GET /hojas-ruta/{id}/cierre`: entregados, por retornar, retornados (por eventos, §2), sin resolver, asignados sin
     recoger, COBRADO a legalizar con su total, y el estado del teléfono (§10).
   - `POST /hojas-ruta/{id}/retornos {codigo, hora_dispositivo}`: lectura con `identificar_bulto` (admite los orígenes
     de RETORNO_BODEGA), RETORNO_BODEGA por bulto con `{hoja_ruta_id}` y la bodega principal (custodia BODEGA). En el
     mismo savepoint, si el envío no está agotado y la causa del último INTENTO_FALLIDO no es DANO, NOVEDAD_DECISION
     `{decision: REINTENTAR, automatica: true, hoja_ruta_id}` con **bodega como actor** (D-16) → DISPONIBLE_ASIGNACION.
     Agotado → queda DEVUELTO_BODEGA en la lista de novedades. **DANO no se reintenta automático**: queda
     DEVUELTO_BODEGA y bodega lo retiene con el bloqueo de 2.5 (`DEVUELTO_BODEGA · BLOQUEADO`, ADR-028). Con la hoja
     CERRADA el retorno solo admite bultos FALTANTE de esa hoja (el bulto aparece).
   - `POST /hojas-ruta/{id}/faltantes {bulto_id, observacion}`: **solo el coordinador** confirma el FALTANTE, con
     observación obligatoria (D-11); nada pasa a FALTANTE solo. Responsable = último custodio, en
     `_servidor.responsables` (2.2).
   - `POST /hojas-ruta/{id}/legalizaciones {envios[]}`: RECAUDO_LEGALIZADO por envío (D-13) con `{hoja_ruta_id, valor,
     medio: EFECTIVO}`; lo no confirmado sigue «en poder» del repartidor. **No bloquea el regreso** (D-14).
   - `POST /hojas-ruta/{id}/regreso {km?, hora_dispositivo}` (D-12, R34): hoja FOR UPDATE, EN_CURSO, **cero bultos sin
     resolver** (si no, `CIERRE_CON_PENDIENTES` con la cuenta), `km ≥ salida_km` (`KM_REGRESO_INVALIDO`). En la misma
     transacción **desasigna los ASIGNADO sin recoger** (DESASIGNADO con `payload.hoja_ruta_id`, Q4) y escribe
     `regreso_recibido_por`, `regreso_en`, `regreso_hora_dispositivo`, `regreso_km` y CERRADA; auditoría `HOJA_REGRESO`.
     Con la hoja CERRADA el teléfono deja de pedir la ubicación y la API rechaza lo que suba después (`HOJA_CERRADA`,
     conflicto de 3.5).
   - «Hojas sin cerrar» (`GET /hojas-ruta?sin_cerrar=true`): hojas EN_CURSO de días anteriores, para la hoja que espera
     un FALTANTE de un día para otro (Pitfall 5). No choca con la hoja del día siguiente (una por repartidor y fecha).
   - Lista «Novedades» de la consola (sección Rutas, D-15): por **bultos**, no por el estado agregado del envío
     (Pitfall 4), con causa, intentos usados/máximo, ventana, fecha acordada y repartidor; no es la bandeja de 3.5.
9. **Permisos (A8, Hallazgo 4, Hallazgo 5).**
   - Por evento: `envios.decidir_novedad` pasa a {S, C, B} para que bodega registre la decisión automática del retorno
     (D-16). Bodega decide **solo** por esa puerta.
   - De ruta, todos de ámbito `lucg`: `hojas_ruta.cierre` {S, C, B} (resumen, retorno, regreso), `hojas_ruta.faltante`
     {S, C}, `hojas_ruta.legalizar` {S, C}, `novedades.ver` {S, C, B} y `novedades.decidir` {S, C} (reintentar,
     intento extra, reprogramar desde la consola). Mismo patrón que 3.1: permiso de ruta sobre el permiso por evento.
   - La prueba de la novedad (nota, fotos, GPS) solo con `entregas.ver` {S, C}: INTENTO_FALLIDO entra en
     `_TIPOS_CON_PRUEBA` de `envios/consulta.py` y `novedad_id` se oculta a la cuenta como `entrega_id`. La **causa** sí
     se ve (R54 la mostrará a la cuenta en H4).
10. **«Ítems sin subir» (D-11, A7).** Cabecera opcional `X-Cola-Restante: <n>` en `POST /sync/eventos`: ítems del usuario
    en la cola que no viajan en este lote. El servidor la guarda en `dispositivos_repartidor.pendientes_reportados`
    junto a `ultima_sincronizacion_en`; `LoteSyncIn` no cambia (contrato publicado). El cierre la muestra («El teléfono
    reportó N sin subir a las HH:MM» o «Sin sincronizar desde HH:MM»). Un teléfono sin señal no reporta: por eso el
    coordinador decide entre confirmar el FALTANTE o esperar.
11. **`motivo_devolucion` (HP-07, fila 3.4 de impacto legal).** Se **deriva** del alias CRC de la causa del último
    INTENTO_FALLIDO (sin alias → «Otros» con el nombre de la causa); no se guarda. El acta de devolución es de 4.1.

### Preguntas abiertas resueltas
- **Q1, filas que faltan en la matriz:** se agregan las cuatro (§1), con la enmienda explícita de la primera cláusula de
  D-18 por su cláusula de caso borde (D-05, D-11).
- **Q2, novedad que sube después del retorno:** el INTENTO_FALLIDO se rechaza con `YA_EN_BODEGA` (el reenvío de un ítem
  ya aceptado sigue siendo `duplicado`) y el cierre avisa de los ítems sin subir (§10). La reconciliación es de 3.5.
- **Q3, reprogramar del coordinador sobre un envío en bodega:** opción (a): sobre DEVUELTO_BODEGA no agotado,
  NOVEDAD_DECISION `{decision: REPROGRAMAR, fecha_acordada}`; más la fila sin cambio de estado sobre
  DISPONIBLE_ASIGNACION (§1). Sobre un agotado → `INTENTOS_AGOTADOS` (§7).
- **Q4, ASIGNADO sin recoger al cerrar:** el regreso los desasigna en la misma transacción y el resumen los lista como
  «Asignados sin recoger»; no cuentan como pendientes (§8).
- **Q5, dónde viven NOVEDAD y REPROGRAMADO:** módulo `app/modules/novedades/` (servicio de sync, consulta, decisiones,
  router) que importa utilidades de `entregas` y nunca `sync.tipos`; umbral de cobertura propio de 90 %.

## Supuestos
- **A1 (adoptado):** evidencia de las causas no fijadas por D-02: NO_CONTACTABLE y RECEPTOR_NO_AUTORIZADO foto;
  ZONA_RIESGO y CLIMA nota (sin foto por seguridad del repartidor); DANO foto y nota; REPROGRAMADO_DESTINATARIO y
  RECAUDO_INCOMPLETO nada (§5).
- **A2 (adoptado):** las causas nuevas son de origen DESTINATARIO y categoría «No entregado».
- **A3 (adoptado):** ventana inclusiva: el último día válido es primer intento + ventana − 1.
- **A4 (adoptado):** la política usa el contrato vigente el día del primer intento.
- **A5 (adoptado):** el intento extra sube el máximo en 1 y deja el envío no agotado hasta el siguiente INTENTO_FALLIDO.
- **A6 (adoptado):** `fecha_acordada` entre la fecha del hecho y + 7 días (el horizonte de las hojas).
- **A7 (adoptado):** cabecera `X-Cola-Restante` y columna `pendientes_reportados` para el aviso de D-11.
- **A8 (adoptado):** `envios.decidir_novedad` con bodega + permiso de ruta `novedades.decidir` {S, C} (§9).
- **A9 (adoptado, a comprobar):** en dev no hay bultos DEVUELTO_BODEGA con hoja; se cuenta antes del ciclo 1 y
  `custodia-dev comparar` da 0 distintos.
- **A10 (adoptado):** si el catálogo cambia la exigencia entre la descarga y la subida, el rechazo es aceptable.

## Límites conocidos
- **El intento que sube después del retorno no cuenta** (Pitfall 1): si bodega escanea el retorno antes de que suba la
  novedad hecha sin señal, el INTENTO_FALLIDO se rechaza `YA_EN_BODEGA`, la política no lo ve y D-16 ya decidió
  «reintentar» sin él. Mitigación: el aviso del cierre (§10); reconciliación en la bandeja de 3.5.
- La prueba con teléfonos reales (cámara, GPS de la novedad, ruta completa sin señal) es de la compuerta H3 de 3.5; 3.4
  cierra con Playwright en Chromium y WebKit.
- HP-08 se mide en días hábiles; la regla adoptada (3 intentos en 3 días calendario) es más exigente y la cumple.

## Alternativas descartadas
- **Marca «agotado» en la proyección (`envios.marcas`):** depende del reloj y del contrato; rompería la re-derivación
  determinista.
- **Un ítem NOVEDAD con «reprogramar» dentro:** D-08 permite reprogramar después de la novedad; un manejador por tipo es
  más simple y la app encola los dos con `seq` consecutivos.
- **Cierre de ruta en la PWA (UI-SPEC 0.3):** D-09 lo fija en la consola; quien recibe escanea.
- **Cambiar `LoteSyncIn` para reportar pendientes:** el contrato del lote está publicado para teléfonos instalados;
  cambiarlo exige versionar el endpoint. Se usa una cabecera opcional.
- **Actor SISTEMA para la decisión automática:** no hay fila de SISTEMA para NOVEDAD_DECISION y D-16 pide bodega como
  actor.
- **Exigir desasignar los ASIGNADO sin recoger antes del regreso:** un paso más sin valor; el regreso los desasigna.

## Enmienda (2026-12-18, revisión de código de 3.4)
La revisión de la fase (`03.4-REVIEW.md`) encontró reglas de §6-§8 que no se cumplían en toda puerta. Sin estados,
eventos ni filas nuevas en la matriz.
- **CR-01, política en el día de la hoja (§6).** El ASIGNADO y la lectura de asignación evalúan la política en el día
  de Bogotá de la hoja destino, no «ahora» (`intentos.momento_del_dia`: «ahora» si la hoja es de hoy o pasada; el
  mediodía de su fecha si es futura). Una hoja de mañana, que se llena la noche anterior, ya no recibe un envío cuya
  ventana vence hoy (D-07).
- **CR-02, nunca se asigna desde la custodia de un repartidor (§8, D-10, D-11).** Un bulto REPROGRAMADO sigue con el
  repartidor (`CON_NOVEDAD · REPROGRAMADO`, custodia `(igual)`). Asignarlo a otra hoja (o a la misma) sin el retorno
  dejaba la hoja de origen cerrando sin resolverlo y la custodia mal. El ASIGNADO con algún bulto bajo custodia
  REPARTIDOR responde 409 `EN_PODER_REPARTIDOR`, en toda puerta y antes que la política. La lectura de asignación da
  el resultado `EN_PODER_REPARTIDOR` con la hoja vigente y la fecha acordada. Primero RETORNO_BODEGA en el cierre
  (D-16 o la decisión del coordinador), después la asignación. La fila `REPROGRAMADO · ASIGNADO` se conserva solo con
  custodia BODEGA (un REPROGRAMADO llevado a bodega por una CORRECCION); su condición en `transiciones.md` lo dice.
- **WR-02, el intento extra solo sobre un envío agotado (§7, A5).** `INTENTO_EXTRA` sobre un envío no agotado
  responde 409 `NO_AGOTADO`: es la salida del bloqueo (D-06), no un aumento general del máximo. La política cuenta
  una autorización por tramo entre fallidos (cuántos INTENTO_FALLIDO la preceden), no por evento ni por hora: los
  eventos de una decisión sobre varios bultos, o dos decisiones antes del siguiente fallido, suben el máximo en uno.
  La decisión bloquea el envío antes de leer la política, así que dos pulsaciones seguidas se serializan.
- **WR-03, la fecha acordada cabe en la ventana (§4, §7, A6).** Además del horizonte de A6, `registrar_evento` rechaza
  con 422 `FECHA_FUERA_DE_VENTANA` (`extra.ventana_vence`) la fecha acordada de un REPROGRAMADO o una
  NOVEDAD_DECISION si la política la bloquearía ese día (`momento_del_dia(fecha, hora del hecho)`): fuera de la
  ventana o sin intentos, salvo un intento extra sin usar. Rige igual para la decisión de la consola, el REPROGRAMADO
  del coordinador y el ítem REPROGRAMADO de la cola (que se rechaza entero). Reprogramar sin fecha sigue valiendo.
- **WR-04, la consola no inventa la hora del dispositivo (regla 7, §7).** Las decisiones de `POST
  /novedades/decisiones` (NOVEDAD_DECISION y el REPROGRAMADO del coordinador) se guardan con `hora_dispositivo` nula,
  como el FALTANTE del cierre, en vez de copiar el reloj de la API. Su hora del hecho es la del servidor: la política
  lee esos eventos con `coalesce(app.hora_efectiva(v), v.hora_servidor)`. Un INTENTO_FALLIDO sin hora efectiva sigue
  sin contar. `app.hora_efectiva` no cambia. El retorno y el regreso siguen pidiendo la hora del dispositivo de la
  consola, porque son escaneos.
- **WR-08, la lista dice qué decisiones aplican (§7, regla 5).** Cada fila de `GET /novedades` trae
  `decisiones_permitidas`, calculada con la misma validación pura del POST (`novedades.decisiones.validar_decision`:
  estados de los bultos y política). La consola muestra solo esas y ya no deduce las reglas. Además, si lo que
  queda del envío sigue con el repartidor (CON_NOVEDAD o REPROGRAMADO sin bultos elegibles), toda decisión
  responde NO_REINTENTABLE, también REPROGRAMAR sobre lo ya reprogramado; antes daba un SIN_NOVEDAD falso.
- **IN-02, los textos internos no van a la cuenta (§9).** La vista de cuenta de `GET /envios/{id}` quita la
  `observacion` del FALTANTE y el `motivo` de la NOVEDAD_DECISION, porque son texto libre de LUCG que puede
  nombrar al repartidor. La cuenta sigue viendo los eventos y la decisión. El motivo y la observación de
  BLOQUEADO y DESBLOQUEADO no cambian.
- **IN-03, el regreso solo en la hoja cerrada (§8).** 0026, editada antes de llegar a dev, agrega
  `hojas_ruta_regreso_datos`: quién recibe, la hora del dispositivo y el km del regreso solo pueden tener valor
  con la hoja CERRADA. Así el trigger ya no congela datos escritos sobre una hoja abierta. Los dos checks del
  regreso se agregan NOT VALID y se validan solo si no hay filas viejas que los violen. Si las hay (una CERRADA
  hecha a mano con el trigger de 0021), quedan NOT VALID con un WARNING en vez de abortar la migración, y no se
  inventa el regreso. Antes de promover a prod hay que confirmar que prod no tiene hojas CERRADA sin `regreso_en`.

## Enmienda (2026-12-24, fase 4.1, ADR-035)
- **§11, motivo derivado.** `motivo_devolucion` no existía en el código; se construye en 4.1. Con intento fallido sale de
  la causa del último, y su motivo CRC es el primer alias que esté entre los seis de HP-07 («Otros» si no hay). A diferencia
  de lo que dice §11, se fija al decidir la devolución y se congela en el evento y en el acta. Sin intento fallido sale del
  catálogo `motivos_devolucion`. Ver [ADR-035](ADR-035-devoluciones-lote-acta-y-recibo.md) §2.
- **§9, permisos.** Bodega recibe `envios.devolver` por el mismo patrón que `envios.decidir_novedad`: registra
  LOTE_DEVOLUCION solo por la puerta que exige `devoluciones.armar`. DEVUELTO pasa a `envios.confirmar_devolucion`, sin
  bodega. Ver ADR-035 §11.
- **§8, retorno.** Si el envío está por devolver, el retorno no registra la decisión automática REINTENTAR. Ver ADR-035 §3.

## Consecuencias
+ La novedad funciona sin red, entra completa o nada y reenviar nunca duplica; la política de intentos se aplica en toda
  puerta de asignación sin escribir nada a mano.
+ Ningún bulto duerme con el repartidor: todo vuelve, se confirma FALTANTE con responsable o la hoja no cierra.
+ El regreso del vehículo cierra R34 y la hoja CERRADA bloquea lo que suba después.
− Cuatro filas nuevas en la matriz y un cambio de derivación (la hoja vigente con RETORNO_BODEGA): las exhaustivas de
  base necesitan payloads nuevos y dev se re-deriva (D-19).
− El contrato de `/sync/eventos` gana dos tipos publicados (NOVEDAD, REPROGRAMADO) y una cabecera opcional.
− `envios.decidir_novedad` incluye a bodega; la protección de las decisiones de la consola depende del permiso de ruta
  `novedades.decidir`.
