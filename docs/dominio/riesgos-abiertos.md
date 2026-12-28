# Riesgos abiertos del dominio

Decisión D-04: si LUCG no responde un punto antes de firmar, queda el valor por defecto editable (en `contratos.reglas` o en el catálogo) y se anota aquí como riesgo abierto. Un punto abierto no bloquea la firma. Cuando se resuelve, `estado` pasa a `resuelto` y se anota la respuesta.

Respuestas del 2026-12-02: LUCG no fue entrevistado. El desarrollador adoptó la «Propuesta por defecto» de las 41 preguntas (G, B, C, L). Esos valores son defaults adoptados, por confirmar con LUCG en el acta (plan 11); no son respuestas confirmadas de LUCG. Quedan `resuelto` solo los puntos de proceso o herramientas que decide el desarrollador. Las marcas «por confirmar» se conservan en los demás documentos hasta que LUCG confirme; varias marcas comparten una misma fila de esta tabla.

Riesgos legales y contables (fase 0.4): viven en `docs/legal/riesgos.md` ([enlace](../legal/riesgos.md)), con destinatario gerencia, contador o abogado. No se repiten aquí para no mezclar las áreas de este registro.

| punto | valor por defecto | dónde vive | a quién | estado |
|---|---|---|---|---|
| Hitos por estado (qué evento marca cada estado) | Los propuestos en estados.md (default adoptado G-09, por confirmar con LUCG) | estados.md | coordinación | abierto |
| Nombres propuestos de estados | Los del glosario sin sinónimos (default adoptado G-08, por confirmar con LUCG) | estados.md | gerencia | abierto |
| Partición del panel de estados | La propuesta en estados.md (default adoptado G-10, por confirmar con LUCG) | estados.md | coordinación | abierto |
| Recogida de guía ya creada | Se permite asociar a la guía existente (default adoptado G-12, por confirmar con LUCG) | transiciones.md | bodega | abierto |
| Viaje troncal entre bodegas | Un solo tramo, sin estado intermedio (default adoptado G-12, por confirmar con LUCG) | transiciones.md | coordinación | abierto |
| Diferencia aceptada al recibir | Se registra la diferencia y se acepta con nota (default adoptado B-03, por confirmar con LUCG) | transiciones.md | bodega | abierto |
| Devolución desde diferencia | Se permite iniciar devolución desde una diferencia (default adoptado B-03, por confirmar con LUCG). En uso desde 4.1 (ADR-035): decide el coordinador y bodega arma el lote; desde D-14 de 4.1 también se devuelve desde RECIBIDO_BODEGA, sin clasificar | transiciones.md, ADR-035 | coordinación | abierto |
| Destino fuera de cobertura | Fila válida marcada fuera_cobertura (default adoptado G-13, por confirmar con LUCG) | transiciones.md | gerencia | abierto |
| Reintento en la misma salida | Se permite un reintento antes de volver a bodega (default adoptado C-07, por confirmar con LUCG) | transiciones.md | coordinación | abierto |
| Faltante que aparece después | FALTANTE → DEVUELTO_BODEGA con RETORNO_BODEGA; desde ahí decide el coordinador (default adoptado C-08 corregido en 2.2, por confirmar con LUCG). Mitigado en 3.5 (ADR-034): si el bulto se entregó sin señal y la entrega sube después del cierre, queda en la bandeja de conflictos y el coordinador la aplica con una CORRECCION a ENTREGADO | transiciones.md | bodega | abierto |
| Casos de borde del conector IMILE | Fila marcada y enviada a revisión (default adoptado G-14, por confirmar con LUCG) | transiciones.md | coordinación | abierto |
| Subzonas dentro de cada municipio | Una zona por municipio (default adoptado B-02, por confirmar con LUCG) | catálogo zonas | bodega | abierto |
| Nombre «Debido al remitente» (informe: «Debido al cliente») | Debido al remitente (default adoptado G-11, por confirmar con LUCG) | catálogo causas_novedad | gerencia | abierto |
| Origen de DANO | LUCG (default adoptado B-05, por confirmar con LUCG) | catálogo causas_novedad | bodega | abierto |
| Alias de Signer Relationship en receptores | Los propuestos en catalogos.md (default adoptado C-10, por confirmar con LUCG) | catálogo tipos_receptor | coordinación | abierto |
| Tarifa del repartidor por cuenta | Una tarifa por repartidor, sin variar por cuenta (default adoptado L-03, por confirmar con LUCG) | tarifas_repartidor (1.1) | liquidación | abierto |
| Plazo y corte del contrato | 2 días calendario, corte 23:59 America/Bogota (default adoptado G-02, por confirmar con LUCG) | contratos.reglas (plazo_dias, plazo_habiles, plazo_corte) | gerencia | abierto |
| Multa por retraso | tipo null, valor null (sin cálculo) (default adoptado G-03, por confirmar con LUCG) | contratos.reglas (multa) | gerencia | abierto |
| Días de riesgo de perdido | null (sin alerta) (default adoptado G-04, por confirmar con LUCG) | contratos.reglas (riesgo_perdido_dias) | gerencia | abierto |
| Intentos máximos y ventana | 3 intentos en 3 días (default adoptado G-05, por confirmar con LUCG) | contratos.reglas (intentos_max, intentos_ventana_dias) | gerencia | abierto |
| Umbral del semáforo amarillo | 24 horas (default adoptado G-15, por confirmar con LUCG) | contratos.reglas (semaforo_amarillo_horas) | gerencia | abierto |
| Exportaciones IMILE de ruta, fallidos y devoluciones | Solo llegada y entregas (default adoptado G-06, por confirmar con LUCG) | conector IMILE | gerencia | abierto |
| Contrato IMILE (multas, plazos, valores) | El desarrollador lo recibe y lo guarda en la carpeta privada; al agente solo llegan decisiones sin montos (G-01) | carpeta privada de LUCG | gerencia | resuelto |
| Orden de las fases de la hoja de ruta | El orden vigente de STATE.md (G-16) | ROADMAP | gerencia | resuelto |
| Quién firma el acta | El gerente, manuscrita y escaneada (G-17) | acta | gerencia | resuelto |
| Lista de repartidores y alias | CSV privado con columna `nombre`; un nombre por repartidor y alias en el CSV (C-01, C-02) | carpeta privada | coordinación | resuelto |
| Operador y horario de recepción IMILE | Un operador de bodega por turno; horario como dato de operación (B-07) | operación | bodega | resuelto |
| Motivos de bloqueo en bodega | Catálogo `motivos_bloqueo`; lo libera el coordinador (default adoptado B-04, por confirmar con LUCG) | especificacion-migracion-1.1.md | bodega | abierto |
| Tarifa por vigencia vs lo liquidado | Fecha de inicio y fin; el cambio no afecta lo liquidado (default adoptado L-01, L-02, por confirmar con LUCG) | tarifas_repartidor (1.1) | liquidación | abierto |
| Conceptos de cargo INTENTO, DESCUENTO_FALTANTE, MULTA_RETRASO y PERDIDO | INTENTO sin pago; descuento solo con aprobación de gerencia; multa y perdido sin reparto automático (default adoptado L-04, L-05, L-06, por confirmar con LUCG) | catálogo conceptos_cargo | liquidación | abierto |
| Orden de flujo de la agregación de bultos | Orden de «menos avanzado» y regla A3 amplia de transiciones.md (default adoptado en 2.2, por confirmar con LUCG) | transiciones.md | coordinación | abierto |
| Terminales mixtos y facturación | ENTREGADO + DEVUELTO_REMITENTE → ENTREGADO: el envío factura como entregado (default adoptado en 2.2, por confirmar con LUCG) | transiciones.md | liquidación | abierto |
| Entregado en parte y siniestrado | ENTREGADO + SINIESTRADO → SINIESTRADO: cargo PERDIDO completo y el envío nunca factura, aunque un bulto se entregó (default adoptado en 2.2, revisión de 2.2 WR-06; por confirmar: liquidación). Alternativa: ENTREGADO_PARCIAL y prorrateo por bulto en H4/H6 | transiciones.md | liquidación | abierto |
| INTENTO_PARCIAL con estado por bulto (3.3) | La matriz no cambia; sin `bulto_id` lleva los bultos a ENTREGADO_PARCIAL; 3.3 decide si exige `bulto_id` (por confirmar con LUCG) | transiciones.md | coordinación | abierto |
| Escritura de usuarios externos en la base (5.2) | 2.2 deja permiso y pruebas con contexto interno. Con el contexto de la cuenta, la RLS solo admite `interno_inserta` en `app.eventos`, da solo SELECT sobre `app.envios` y `app.bultos` y no deja bloquear el envío, así que `registrar_evento` responde 403 antes de tocar nada (revisión de 2.2, WR-03). En 5.2 se abre la RLS de escritura para ENVIO_CREADO, RELACION_IMPORTADA y ANULADO de la propia cuenta, o un endpoint que registre con contexto interno (ADR) | permisos.md, servicio.py | coordinación | abierto |
| Vencidos en devolución y multa hasta el recibo | Siguen contando, en un grupo aparte «en devolución», con la multa corriendo hasta el recibo; al recibir, el envío sale del tablero. Recibido dentro del mes no aparece en el cierre de ese mes; recibido después del corte sigue contando al corte (D-16 de 4.1, «por confirmar: gerencia») | ADR-035 §10, seguimiento y cierre de mes | gerencia | abierto |
| Corrección de un lote de devolución cerrado | No hay puerta en la consola: el modelo admite la CORRECCION, pero ninguna ruta la registra. Si se necesita, es una fase nueva (default adoptado en 4.1, por confirmar con LUCG) | ADR-035, límites conocidos | coordinación | abierto |
| Recaudo pendiente de un envío devuelto | No se toca: el recaudo sigue PENDIENTE aunque el envío quede DEVUELTO_REMITENTE (default adoptado en 4.1, por confirmar con LUCG) | ADR-035, límites conocidos | liquidación | abierto |
| Bulto que no aparece en bodega al devolver | Detiene la devolución de su envío: el lote no se cierra si falta escanear un bulto devolvible y el siniestro solo existe para lotes con salida. El resto del lote se cierra quitando ese envío. Falta decidir si se cierra sin ese bulto o se declara perdido en bodega; es fase nueva (límite de 4.1) | ADR-035, límites conocidos | coordinación | abierto |
| Motivo CRC de DIRECCION_INCORRECTA | «Dirección errada», el primero de sus tres alias (Dirección errada, Desconocido, No reside) (default adoptado en 4.1, por confirmar con LUCG) | ADR-035 §2, catálogo causas_novedad | gerencia | abierto |
| Hora de carga del archivo de entregas de IMILE | No se conoce: el reporte diario sale a las 7:00 y, si falta el archivo, lo dice en un aviso (ADR-036). Preguntarla antes de encender el reporte de IMILE | ADR-036 §4, límites conocidos | coordinación | abierto |
| Teléfono de coordinación de LUCG | Sin valor: el reporte sale sin teléfono y la consola lo avisa. LUCG da el número y se carga en `TELEFONO_COORDINACION` | ADR-036 §5, configuración de API y worker | gerencia | abierto |
| Fecha facturable de una entrega propia que IMILE confirma | La fecha de la entrega propia; la liquidación a repartidores usa la de IMILE y el mes puede diferir (elección del plan de 4.2, por confirmar con LUCG) | ADR-036, elección reversible (a) | liquidación | abierto |
| Orden de meses en la lista de facturables | Lo tardío va al primer mes sin confirmar posterior al último confirmado (elección del plan de 4.2, por confirmar con LUCG) | ADR-036, elección reversible (b) | liquidación | abierto |
| Sábado en los plazos en días hábiles | No es hábil (PQR y entregas). Riesgo: una PQR sin responder a tiempo se resuelve a favor de quien reclama, y hay conceptos que tratan el sábado como hábil donde se labora; validar con abogado | ADR-037 §6, `envios/festivos.py` | gerencia | abierto |
| Festivo del 9 de julio (Ley 2578 de 2026) | Se cuenta como festivo desde 2026. La ley está demandada ante la Corte Constitucional; si cae, los plazos que crucen julio quedan un día largos; validar con abogado | ADR-037 §6 | gerencia | abierto |
| PQR «por vencer» | 3 días hábiles o menos (elección del plan de 4.3, por confirmar con LUCG) | ADR-037 §6 | coordinación | abierto |
| Notas de suspensión de la Res. CRC 5050 no leídas | Se aplican los plazos vigentes de 15 días hábiles; las notas de los arts. 2.2.7.3, .4, .5, .9, .12 y .13 no se pudieron leer; validar con abogado | ADR-037, `docs/legal/habilitacion-postal.md` | gerencia | abierto |
| Plazo del recurso en datos personales | El mismo de la PQR de servicio, 15 días hábiles; validar con abogado | ADR-037, elección reversible (e) | gerencia | abierto |
| Hora de carga de las entregas y cruce diario | No se conoce: el cruce no depende de la hora. Un día queda «Faltan archivos de IMILE» hasta que se cargue un archivo posterior a su cierre que llegue hasta él (ADR-038 §3). LUCG la dice en el arranque | ADR-038 §3, runbook de arranque | coordinación | abierto |
| Registro de cada entrega de IMILE en las dos aplicaciones | Se supone que el repartidor la registra en la de IMILE y en la de LUCG (ADR-032). Si no, no habrá entregas en la app contra las que cruzar y saldrán como entregas sin hoja de ruta. La guía del repartidor lo deja marcado; preguntar a LUCG y en qué orden | ADR-038 §8, guía del repartidor | coordinación | abierto |
| Retención de las copias de seguridad | Base: 30 días la diaria y 12 meses la del primer día del mes; evidencias 3 años y documentos 10 años (propuesta del plan de 4.4, por confirmar con LUCG); validar con abogado | ADR-039 §9 | gerencia | abierto |
| Copias cifradas en otro país | Se suben cifradas a Backblaze B2, en la región que elija LUCG al crear la cuenta. Cifrar no quita que sea transmisión a un subencargado; validar con abogado | ADR-039 §3 y §4, `docs/legal/datos-personales.md` | gerencia | abierto |

## Respuestas adoptadas por pregunta

| ID | archivo que decide | resultado |
|---|---|---|
| B-01 | estados.md | default adoptado, por confirmar con LUCG |
| B-02 | catalogos.md | default adoptado, por confirmar con LUCG |
| B-03 | transiciones.md | default adoptado, por confirmar con LUCG |
| B-04 | transiciones.md, especificacion-migracion-1.1.md | default adoptado, por confirmar con LUCG (el coordinador libera; motivos en catálogo) |
| B-05 | catalogos.md | default adoptado, por confirmar con LUCG |
| B-06 | transiciones.md | default adoptado, por confirmar con LUCG |
| B-07 | reglas-imile.md (decisión del desarrollador) | resuelto |
| C-01, C-02 | catalogos.md (decisión del desarrollador) | resuelto |
| C-03 a C-10 | transiciones.md, catalogos.md | default adoptado, por confirmar con LUCG |
| G-01 | reglas-imile.md (decisión del desarrollador) | resuelto |
| G-02 a G-15 | reglas-imile.md, estados.md, transiciones.md | default adoptado, por confirmar con LUCG |
| G-16, G-17 | roadmap y acta (decisión del desarrollador) | resuelto |
| L-01 a L-07 | catalogos.md, especificacion-migracion-1.1.md | default adoptado, por confirmar con LUCG |

Ninguna respuesta añadió estados nuevos ni pidió un cambio de alcance (D-11). Las 21 filas de `estados.md` no cambian.
