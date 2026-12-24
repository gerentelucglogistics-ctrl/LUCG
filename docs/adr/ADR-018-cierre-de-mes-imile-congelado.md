# ADR-018: Cierre de mes IMILE que congela el periodo y el reporte en una transacción
**Estado:** Aceptada · **Fecha:** 2026-12-07 · **Deciden:** desarrollador principal (en nombre de LUCG)

## Contexto
- Fase 1.5 (D-06 a D-10): el botón «Cerrar mes» de la consola cierra el periodo de liquidación de 1.4 y congela el
  reporte IMILE del mes, para que la cifra que se discute con IMILE ya no se mueva. CONTEXT pide un ADR nuevo el mismo
  día, que puede enmendar ADR-016.
- ADR-016: `app.periodos_liquidacion` es global (sin `cuenta_id`), se cierra en orden, con huella de los cargos y sin
  reapertura. El reporte IMILE, en cambio, es por cuenta (regla 1: `cuenta_id` y RLS).
- 1.3 calcula pendientes, vencidos y tarde contra la hora actual y con el estado actual del envío, y la multa con el
  contrato vigente hoy. Congelar ese cálculo tal cual haría que el reporte dependiera del día en que se cierra.

## Decisión
1. **Un solo cierre que congela** (D-06). `conectores/imile/cierre_mes.cerrar_mes` es la única vía de cierre: la
   usan el CLI de 1.4 (`just cerrar-periodo` / `cli_liquidacion cerrar`), el `POST` de 1.4
   (`/liquidacion/periodos/{periodo}/cerrar`) y el `POST` de 1.5 (`/cierres/imile/{periodo}/cerrar`). Las dos rutas HTTP
   pasan a delegar en el plan 05. En una sola transacción:
   1. toma el bloqueo exclusivo `liquidacion:periodos` (`periodos.BLOQUEO_CIERRE`);
   2. si el periodo ya está CERRADO devuelve lo congelado sin recalcular (idempotente);
   3. valida actor, mes terminado y periodo anterior cerrado una sola vez, y clasifica las entregas una sola vez
      sobre la unión de las cuentas del reporte y de la liquidación (verificación previa y totales salen de ahí);
   4. calcula el reporte de cada cuenta del cierre y su huella;
   5. llama `periodos.cerrar_con(..., reportes_imile={cuenta_id: huella})`, el paso de liquidación sin bloqueo ni
      validaciones propias (revisión de 1.5, EF-1: ya no existe `periodos.cerrar_periodo`);
   6. inserta un reporte por cuenta en `app.reportes_cierre_imile`.
   Si el insert falla, el rollback deja el periodo ABIERTO. El cierre nunca escribe en `app.eventos` (reglas 2 y 3).
2. **Tabla por cuenta con RLS frente al periodo global** (matiz de D-06). `app.reportes_cierre_imile` (migración 0009)
   lleva `cuenta_id`, `periodo` (FK al periodo global), `corte`, `reporte jsonb`, `huella` (64 hex), `cerrado_por` y
   `cerrado_en`, con `unique (cuenta_id, periodo)`. RLS con `interno_lee`, `interno_inserta` y `cuenta_lee`
   (`cuenta_id = app.org_id()`, para el portal de H5). Es inmutable: `revoke update, delete` a `lucg_api` más el trigger
   `t_reportes_cierre_inmutable` (cubre `postgres` y `service_role`). El trigger `t_reportes_cierre_periodo` solo deja
   insertar con el periodo ya CERRADO.
3. **`totales.reportes_imile` encadenado en la fila del periodo.** El mismo `UPDATE` que cierra el periodo guarda
   `totales.reportes_imile = {cuenta_id: huella}`. La fila del periodo es inmutable (`t_periodos_cerrado`), así que
   encadena la huella de cargos de ADR-016 (que no cambia) con la de cada reporte. Enmienda la regla de ADR-016 sobre
   `totales`: además de `global` y `por_cuenta`, un periodo cerrado desde 1.5 trae `reportes_imile` (un mapa vacío si
   ninguna cuenta tuvo eventos IMILE). Los periodos cerrados antes no la tienen.
4. **Huella del reporte.** sha256 del JSON canónico (`sort_keys`, separadores sin espacios, montos y horas como
   texto) del reporte entero, sin exclusiones (revisión de 1.5, CR-8 y AL-1). El aviso se mide dentro del periodo
   hasta el corte: `ultima_entrega_importada` es la última entrega del mes hasta el corte y
   `ultima_importacion_entregas` la última importación de entregas terminada entre el inicio del mes y el corte, así
   que nada del mes siguiente lo mueve. La hora del congelado no va en el JSON: es `cerrado_en` de la fila (y
   `congelado_en` de la respuesta). Así el borrador y lo congelado tienen la misma huella, y una importación del mes
   siguiente no la mueve. Al leer un reporte CERRADO se recalcula la huella y se compara con
   la de la fila y con `totales.reportes_imile`; si no coincide, Sentry recibe un mensaje sin valores (solo el tag
   `periodo`) y la lectura falla con `INTEGRIDAD_REPORTE`.
5. **Corte = último instante del mes en Bogotá** (D-08; regla 7, guardado en UTC). Pendientes, vencidos y tarde se
   miden al corte con `seguimiento.al_corte`, nunca con el estado actual (Pitfall 1):
   - pendiente al corte: llegó hasta el corte y no tenía entrega hasta el corte;
   - vencido al corte: pendiente al corte con `fecha_limite < corte`, retraso = corte − fecha límite, sin la entrega
     posterior;
   - tarde del mes: entregado dentro del mes de Bogotá después de su fecha límite, retraso hasta la entrega.
   Da lo mismo cerrar el día 2 o el día 5 del mes siguiente. El borrador de un mes que aún no termina se mide a
   `min(corte, ahora)`.
6. **Borde de las 23:59.** La fecha límite vence a las 23:59:00 de Bogotá (`plazos._HORA_CORTE`) y el vencimiento es
   estricto (1.3). Un envío pendiente que vence el último día del mes queda vencido al corte por 59,999 s y suma un día
   de multa con FIJO_POR_DIA. Es coherente con el borde de 23:59 de 1.3 (`reglas-imile.md`, «por confirmar:
   gerencia») y se deja así hasta que gerencia confirme el corte del plazo.
7. **Contrato vigente en el corte** (Pitfall 2). La multa usa el contrato vigente en la fecha de Bogotá del corte:
   `contratos_vigentes`, `contrato_vigente` y `reglas_vigentes` aceptan `en: date`; sin él siguen usando hoy. Si
   gerencia carga la multa en diciembre, el reporte de noviembre sigue «por confirmar: gerencia».
8. **Reporte por `periodo_entrega`, liquidación por `periodo_destino`.** Las entregas del reporte son una por envío:
   la última IMILE_ENTREGA sin conflicto entre el inicio del mes y el corte (revisión de 1.5, CR-6: no la última
   de toda la historia, así una entrega del mismo envío después del corte no la saca del mes y cerrar más tarde
   da la misma huella). La clase del DA (LIQUIDABLE, NO_LIQUIDABLE, PENDIENTE) sale de la misma regla de la
   liquidación (`cargos_servicio.repartidor_de`). La liquidación cuenta por
   `periodo_destino` (D-17 de 1.4: lo que llega tarde de un mes cerrado cae en el primer periodo abierto). En el primer
   cierre coinciden; después pueden diferir y la pantalla lo dice.
9. **Cuentas incluidas** (resolución 4 de la investigación): toda cuenta con algún IMILE_LLEGADA o IMILE_ENTREGA sin
   conflicto hasta el corte, aunque solo tenga pendientes viejos. Las cuentas sin eventos IMILE no tienen reporte.
10. **Actor.** El CLI ya valida `--actor` contra `app.usuarios` (ADR-016, punto 7). El cierre por HTTP valida también
    al usuario contra `app.usuarios` (activo, interno, rol permitido; resolución 3) y audita `MES_IMILE_CERRADO`: lo
    implementa el plan 05 junto con los bloqueos de D-09.
11. **Cierre sin reapertura.** Un periodo cerrado no se reabre y su reporte no se recalcula ni se sobrescribe: la lectura y
    el .xlsx salen de lo congelado.

## Supuestos
- **A1:** en H1 los únicos terminales sin entrega son SINIESTRADO y ANULADO, y no se pueden fechar sin leer el evento
  que los produjo. El cálculo al corte los excluye por su estado actual: un envío que pasó a terminal después del corte
  sale de «vencidos al corte». Impacto bajo en H1.
- El tamaño del `reporte jsonb` (unos cientos de filas por mes en dev) es aceptable; con decenas de miles de vencidos
  convendría una tabla hija.

## Enmienda (2026-12-24, fase 4.1, ADR-035)
El supuesto A1 deja de ser cierto: desde 4.1 DEVUELTO_REMITENTE también es un terminal sin entrega, y excluirlo por su
estado actual haría que confirmar un recibo en enero bajara los vencidos del corte de diciembre. El corte pasa a fechar la
salida de cada bulto (entrega, DEVUELTO o SINIESTRO): lo devuelto o siniestrado después del corte sigue contando, y los
vencidos en devolución van en un grupo aparte. ANULADO sigue excluido. Los reportes ya congelados no se recalculan. Ver
[ADR-035](ADR-035-devoluciones-lote-acta-y-recibo.md) §10.

## Alternativas descartadas
- **Tabla hija de filas** (`reportes_cierre_imile_filas`): duplica la inmutabilidad y la huella sin beneficio con el
  volumen actual; el .xlsx sale igual del JSON congelado.
- **Cambiar la huella de cargos de ADR-016** para incluir el reporte: rompería la verificación de los periodos ya
  cerrados.
- **Periodo de cierre por cuenta:** contradice ADR-016 (un solo pago mensual por repartidor sumando cuentas).
- **Congelar el cálculo de 1.3 con `ahora = corte`:** usa el estado actual (Pitfall 1) y el reporte cambiaría con
  cada importación posterior.

## Consecuencias
- Cerrar en dev es irreversible (Pitfall 7): primero se cuadra el borrador contra el reconteo independiente y recién
  después se cierra.
- El cierre calcula el reporte de todas las cuentas del cierre en la petición: es síncrono (milisegundos a segundos
  con la carga de dev).
- `totales` de los periodos cerrados desde 1.5 tiene la clave `reportes_imile`; los cerrados antes no.
