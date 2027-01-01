# REQUIREMENTS.md — LUCG Plataforma

Numeración estable. Cada fase referencia los requisitos que cubre.

## Cuentas y reglas

- R01 Cuentas tipo aliado, cliente directo, ocasional y tienda, con contratos vigentes por fecha.
- R02 Reglas por cuenta en el contrato: intentos, plazo, ventana horaria, evidencias, receptores permitidos, firma delegada, recaudo, evento facturable, formato de reporte.
- R03 Usuarios internos (superadministrador, coordinador, bodega, repartidor; luego servicio al cliente, cartera, comercial, gerencia) y externos (administrador, operador, consulta) con separación estricta por cuenta.

## Envíos y eventos

- R10 Envío con bultos, referencias externas múltiples y guía LUCG; el escáner resuelve cualquier referencia.
- R11 Tabla de eventos inmutable con actor, hora del dispositivo y del servidor, ubicación, dispositivo y payload.
- R12 Estado operativo, de recaudo y de facturación derivados de los eventos; transiciones validadas.
- R13 Custodia explícita (aliado, vehículo troncal, bodega, repartidor, destinatario, remitente, transportador tercero).
- R14 Correcciones solo por evento CORRECCION con motivo; auditoría de acciones sensibles.

## Conector IMILE

- R20 Importar archivo de llegada: crea envíos, registra recepción, inicia plazo del contrato.
- R21 Importar archivo de entregas: cierra envíos, registra repartidor, receptor, coordenadas, dispositivo, modo offline.
- R22 Idempotencia por fila; reimportar no duplica; reporte de importación.
- R23 Equivalencias de nombres de repartidor con sugerencia y confirmación manual.
- R24 Pendientes con antigüedad y vencimientos; multa estimada por contrato.
- R25 Controles de calidad configurables sobre entregas importadas.
- R26 Liquidación de repartidores por paquete entregado y cierre de mes IMILE.
- R27 Exportación de novedades/devoluciones en formato IMILE cuando IMILE la acepte.

## Bodega

- R30 Relación de llegada por archivo, API, portal o captura rápida; etiqueta LUCG solo para bultos sin código.
- R31 Recepción por escaneo contra relación; acta con faltantes, sobrantes y daños; aceptación tácita a 24 h.
- R32 Clasificación por zona; inventario físico contra lógico; bloqueos.
- R33 Viaje troncal con modalidad (cliente, LUCG, proveedor, propio), quién entrega y quién paga.
- R34 Vehículos: placa, tipo, capacidad, propietario o proveedor, conductor autorizado, estado, documentos con vencimiento; vehículo por defecto del repartidor en la hoja de ruta; salida y regreso con responsable; el historial del envío conserva el vehículo de cada etapa.

## Rutas y app del repartidor

- R40 Hojas de ruta por repartidor y fecha; asignación por escaneo; confirmación de recepción física; transferencias con red.
- R41 PWA instalable en Android e iPhone; ruta, navegación, llamada y WhatsApp al destinatario.
- R42 Entrega con tipo de receptor (destinatario, familiar, hijo/hija, padre/madre, amigo, persona autorizada, portería, vecino, tienda autorizada, otro), nombre, firma, fotos, coordenadas; entrega parcial por bulto.
- R43 Modo sin conexión con cola local, sincronización idempotente y bandeja de rechazados.
- R44 Novedades con causa, evidencia y política de intentos; reprogramación; cierre de ruta con escaneo de retorno; FALTANTE.
- R45 Evidencias sin datos sensibles innecesarios: guía en pantalla para no fotografiar rostros ni documentos; marca de agua con guía y hora.

## Devoluciones, reclamaciones y comunicaciones

- R50 Lotes de devolución al remitente o al aliado con acta.
- R51 Reclamaciones/PQR con responsable, plazo legal y resolución; siniestros con valor declarado e investigación.
- R52 Reporte diario a cuentas por correo (y WhatsApp por enlace); avisos al destinatario desde H5.
- R53 Indicadores operativos por repartidor, municipio y cuenta con fórmulas documentadas (entrega sobre recibidos, cumplimiento de plazo, tasa de novedades, pendientes al cierre, intentos) y criterio de fecha explícito; semáforo de plazos con fecha límite y tiempo restante.
- R54 La cuenta ve la novedad desde el primer intento fallido, con el teléfono de contacto de quien tiene el envío (reporte diario en el MVP; portal en H5).

## Portal y clientes directos (H5)

- R60 Tarifas por cuenta, zona, peso y servicio con historial.
- R61 Portal: crear envíos individuales y masivos, etiqueta, seguimiento, evidencias, responder novedades; portal de aliados en lectura.
- R62 Mostrador con cobro y comprobante; envíos salientes a otras ciudades con entrega a transportador tercero.
- R63 Recogidas; seguimiento público con verificación parcial del teléfono.
- R64 Modalidades de cobro: anticipado, contra entrega, crédito, periódico; pagos en línea preparados.
- R65 Sitio público (`apps/site`) integrado: identidad desde `packages/ui/tokens.css`, botón "Acceso clientes" al portal, "Rastrear envío" hacia `/t/{guia}`, y la cotización crea una solicitud en la plataforma además de WhatsApp.
- R66 Dirección de entrega con ubicación en mapa opcional al crear el envío.

## Dinero (H6)

- R70 Recaudo completo: caja por repartidor, legalización, giros, conciliación; dinero de terceros.
- R71 Cargos, prefacturas por cuenta, integración con software contable, cartera y cuentas por pagar.
- R72 Liquidación por modalidad (nómina, contratista, por entrega, ruta, jornada) y documento soporte.
- R73 Costos de transporte y personal, rentabilidad por cuenta, servicio, municipio, ruta y modalidad de negocio, tablero financiero.
- R74 Prorrateo del costo de un viaje troncal entre envíos y cuentas (por bulto, peso, volumen o combinación, según acuerdo con el proveedor).
- R75 Gastos generales (arriendo, servicios, insumos, software) con presupuesto contra ejecutado, sin duplicar personal; flujo de caja (recaudo, cartera, cuentas por pagar) separado de la rentabilidad.

## No funcionales

- N01 Picos de 600 llegadas y 600 entregas por día; diseñar para 2.000; 30 repartidores concurrentes.
- N02 Escaneo < 1 s; sincronización de un intento con 3 fotos < 10 s en 4G.
- N03 Disponibilidad 99,5 %; respaldo diario; restauración probada por trimestre.
- N04 RLS por cuenta; evidencias por URL firmada; auditoría; 2FA en roles sensibles.
- N05 UTC en base, America/Bogota en pantalla, hora del dispositivo conservada.
- N06 Cobertura de pruebas 90 % en envíos y conector IMILE, 70 % global; Playwright en vista previa y en dev.
- N07 Cada fase desplegada en dev y verificada allí antes de cerrarse; prod solo por PR `dev → main` del bot, con la aprobación de jaras97 en el entorno `prod` (ADR-013).
- N08 Identidad visual única (tokens compartidos) en sitio público, consola, portal y PWA.

<!-- Sección agregada al adoptar GSD (2026-11-26). Se deriva solo de los encabezados de hito de ROADMAP.md y de las
     fases que nombran un requisito en su texto (3.1, 4.3, 5.6, 6.5). No cambia la numeración. La fase exacta de cada
     requisito se fija en /gsd:plan-phase. -->

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| R01 | 2.1 | Complete (fase 2.1 (verificacion.md): cuentas de los cuatro tipos con contratos versionados por vigencia, ADR-021; ver .planning/phases/02.1-cuentas-contratos-y-reglas-usuarios-y-roles-rls-completa/verificacion.md) |
| R02 | 2.1 | Complete (fase 2.1 (verificacion.md): reglas del contrato validadas por ReglasContrato y FormatoReporte, ADR-021; la 4.2 agrega `envio_diario`, el interruptor del reporte) |
| R03 | 2.1 | Complete (fase 2.1 (verificacion.md): roles internos y externos por permisos desde app.usuarios, ADR-020; RLS completa probada en CI y en dev) |
| R10 | 1.1 | Complete (1.5: la consola busca cualquier envío por su referencia y muestra su detalle) |
| R11 | 1.1 | Complete (1.5: línea de eventos del envío en hora de Bogotá en la consola) |
| R12 | 1.1 | Complete (endurecido en 2.2 (verificacion.md): estado por bulto con envío agregado y exhaustiva de toda transición en dos niveles, ADR-023; ver .planning/phases/02.2-m-quina-de-estados-completa-y-custodia-pruebas-de-toda-trans/verificacion.md) |
| R13 | 1.1 | Complete (endurecido en 2.2 (verificacion.md): custodio verificado contra el catálogo de bodegas y los repartidores, el actor es quien recibe y cadena de custodia por API y consola) |
| R14 | 1.1 | Complete (1.5: auditoría MES_IMILE_CERRADO, reasignación con motivo y provisión de usuarios por workflow, ADR-019; endurecido en 2.2 (verificacion.md): CORRECCION y SINIESTRO por bulto con permiso por tipo de evento) |
| R20 | 1.2 | Complete (1.5: carga del archivo de llegada desde la consola) |
| R21 | 1.2 | Complete (1.5: carga del archivo de entregas desde la consola) |
| R22 | 1.2 | Complete (1.5: re-subida idempotente por la consola, historial de importaciones y reporte por fila) |
| R23 | 1.4 | Complete (1.5: pantalla de equivalencias con sugerencia, confirmación, no liquidable y reasignación) |
| R24 | 1.3 | Complete (1.5: tablero IMILE con pendientes por rango, vencidos, tarde y multa) |
| R25 | 1.3 | Complete (1.5: pantalla de hallazgos de calidad) |
| R26 | 1.4, 1.5 | Complete (1.5, ver .planning/phases/01.5-consola/verificacion.md) |
| R27 | Sin asignar en ROADMAP | Pending |
| R30 | 2.3, 2.4, 5.2 | Pending (parte «por archivo» cumplida en 2.3, ver .planning/phases/02.3-relaci-n-de-llegada-recepci-n-por-escaneo-acta-aceptaci-n-t-/verificacion.md; parte 2.4 cumplida (captura rápida y etiqueta LUCG), ver verificacion.md de 2.4 (.planning/phases/02.4-captura-r-pida-etiqueta-lucg-e-impresi-n/verificacion.md); falta API y portal en 5.2) |
| R31 | 2.3, 2.3.1 | Complete (2.3, ver .planning/phases/02.3-relaci-n-de-llegada-recepci-n-por-escaneo-acta-aceptaci-n-t-/verificacion.md: recepción por escaneo, acta con huella y aceptación tácita, compuerta H2 en dev; endurecido en 2.3.1 (ME-01, ME-03, ME-06), ver .planning/phases/02.3.1-identificaci-n-de-bultos-en-la-recepci-n-c-digos-repetidos-p/verificacion.md; preparado en 2.2) |
| R32 | 2.5 | Complete (fase 2.5, ver verificacion.md de 2.5: .planning/phases/02.5-clasificaci-n-inventario-f-sico-vs-l-gico-bloqueos/verificacion.md; clasificación por zona con propuesta por municipio, retener y liberar con motivo y zona, conteo por escaneo congelado con huella y PDF, compuerta D-19 en dev) |
| R33 | 5.4 (D-16 de 2.3: fuera de H2; junto al prorrateo R74 de 6.5) | Pending (viaje troncal: modalidad, quién entrega y quién paga; las filas troncales de la matriz siguen en H5) |
| R34 | 3.1 y 3.4 (H3) | Complete (3.1 todo salvo el regreso del vehículo; el regreso con quién recibe, hora y km que deja la hoja CERRADA, fase 3.4; ver verificacion.md de 3.1 y de 3.4: .planning/phases/03.4-novedades-pol-tica-de-intentos-cierre-de-ruta-faltante/verificacion.md; probado con teléfonos emulados en la compuerta H3 de 3.5; teléfono real pendiente (03.5-HUMAN-UAT.md)) |
| R40 | 3.1 | Complete (fase 3.1, ver verificacion.md de 3.1: .planning/phases/03.1-hojas-de-ruta-veh-culos-r34-asignaci-n-por-escaneo-confirmac/verificacion.md; hojas por repartidor y fecha con vehículo apto, asignación por escaneo con avisos que no bloquean, recepción bulto por bulto y transferencias con red en el driver, compuerta 3.1 en dev; probado con teléfonos emulados en la compuerta H3 de 3.5; teléfono real pendiente (03.5-HUMAN-UAT.md)) |
| R41 | 3.2 | Complete (fase 3.2, ver verificacion.md de 3.2: .planning/phases/03.2-pwa-base/verificacion.md; envíos IMILE sin datos del destinatario se muestran sin mapa, llamada ni WhatsApp; probado con teléfonos emulados en la compuerta H3 de 3.5; teléfono real pendiente (03.5-HUMAN-UAT.md)) |
| R42 | 3.3 | Complete (fase 3.3, ver verificacion.md de 3.3: .planning/phases/03.3-entrega/verificacion.md; la prueba en teléfonos reales es la compuerta H3 de 3.5; probado con teléfonos emulados en la compuerta H3 de 3.5; teléfono real pendiente (03.5-HUMAN-UAT.md)) |
| R43 | 3.2, 3.4 y 3.5 | Complete (cola local, sincronización idempotente y rechazados del repartidor en 3.2; NOVEDAD y REPROGRAMADO en la cola en 3.4; conflictos de sincronización y bandeja del coordinador en 3.5 (ADR-034); compuerta H3 aprobada con teléfonos emulados por decisión del 2026-12-22, teléfono real pendiente (03.5-HUMAN-UAT.md); ver verificacion.md de 3.5: .planning/phases/03.5-sincronizaci-n-idempotente-conflictos-bandeja-del-coordinado/verificacion.md) |
| R44 | 3.4 | Complete (fase 3.4: novedad sin red con causa y evidencia, política de intentos, reprogramación, cierre de ruta con retorno por escaneo y FALTANTE confirmado; ver verificacion.md de 3.4: .planning/phases/03.4-novedades-pol-tica-de-intentos-cierre-de-ruta-faltante/verificacion.md; la prueba en teléfonos reales es la compuerta H3 de 3.5; probado con teléfonos emulados en la compuerta H3 de 3.5; teléfono real pendiente (03.5-HUMAN-UAT.md)) |
| R45 | 3.3 | Complete (fase 3.3, ver verificacion.md de 3.3: .planning/phases/03.3-entrega/verificacion.md; la prueba en teléfonos reales es la compuerta H3 de 3.5; probado con teléfonos emulados en la compuerta H3 de 3.5; teléfono real pendiente (03.5-HUMAN-UAT.md)) |
| R50 | 4.1 | Complete (fase 4.1, ver .planning/phases/04.1-devoluciones-a-aliado-y-a-imile-con-acta/verificacion.md; lectura del acta firmada en papel, pendiente de campo) |
| R51 | Phase 4.3 (H4) | Partial (fase 4.3: registro, investigación, respuesta y siniestro; indemnización cuando LUCG tenga servicio propio habilitado (D-19 de 5.1); formulario público y respuesta por correo, aplazados; ver .planning/phases/04.3-pqr-m-nimo-tablero-operativo-con-indicadores-por-repartidor-/verificacion.md) |
| R52 | Phase 4.2 (H4) | Partial (fase 4.2: correo; WhatsApp por enlace sin construir, D-18; avisos al destinatario en H5; no incluye la lista de facturables, que no tiene requisito propio) |
| R53 | Phase 4.3 (H4) | Complete (fase 4.3) |
| R54 | Phase 4.3 (H4) | Partial (reporte diario probado de punta a punta en 4.3; falta el teléfono de coordinación en prod) |
| R60 | Phase 5.1 (H5) | Complete (fase 5.1: solo última milla, en dev; origen y demás modalidades en 5.3; falta decidir qué precio paga un envío cuya zona se corrige a otro municipio; ver .planning/phases/05.1-tarifas-con-historial/verificacion.md) |
| R61 | H5 (fase por definir) | Pending |
| R62 | H5 (fase por definir) | Pending |
| R63 | H5 (fase por definir) | Pending |
| R64 | H5 (fase por definir) | Pending |
| R65 | Phase 5.6 (H5) | Pending |
| R66 | H5 (fase por definir) | Pending |
| R70 | H6 (fase por definir) | Pending |
| R71 | H6 (fase por definir) | Pending |
| R72 | H6 (fase por definir) | Pending |
| R73 | H6 (fase por definir) | Pending |
| R74 | Phase 6.5 (H6) | Pending |
| R75 | Phase 6.5 (H6) | Pending |
| N01 | Transversal (sin hito asignado) | Pending (medido solo el cruce, en local, con 2.000 llegadas y 2.000 entregas al día: un día reciente, 7 s; no cumplen los 20 s la carga inicial, hasta 71 s, ni volver a medir un día de hace 59 días, 27 s; falta medir picos y 30 repartidores a la vez) |
| N02 | Transversal (sin hito asignado) | Pending |
| N03 | Transversal (sin hito asignado) | Partial (fase 4.4: copias y restauración probadas en dev; faltan credenciales de prod, su primera restauración trimestral y medir disponibilidad) |
| N04 | Transversal (sin hito asignado) | Pending |
| N05 | Transversal (sin hito asignado) | Pending |
| N06 | Transversal (sin hito asignado) | Pending |
| N07 | Transversal (sin hito asignado) | Partial (se cumple en cada fase; transversal) |
| N08 | Transversal (sin hito asignado) | Pending |

**Coverage:**

- Requisitos: 53 en total (45 funcionales R, 8 no funcionales N)
- Asignados a un hito en ROADMAP: 44
- Sin asignar: 9 ⚠️ (R27, N01, N02, N03, N04, N05, N06, N07, N08)

---
*Trazabilidad agregada: 2026-11-26, al adoptar GSD.*
*Actualizada: 2026-12-23, cierre de la fase 3.5 (plan 03.5-21: R43 Complete; R34, R40, R41, R42, R44 y R45 probados con teléfonos emulados en la compuerta H3, teléfono real pendiente en 03.5-HUMAN-UAT.md). Antes: 2026-12-18, cierre de la fase 3.4 (plan 03.4-20: R34 y R44 Complete; R43 sigue Pending con NOVEDAD y REPROGRAMADO en la cola; teléfonos reales en la compuerta H3 de 3.5). Antes: 2026-12-17, cierre de la fase 3.3 (plan 03.3-20: R42 y R45 Complete; cámara, GPS y firma en teléfonos reales en la compuerta H3 de 3.5). Antes: 2026-12-16, cierre de la fase 3.2 (plan 03.2-20: R41 Complete; R43 sigue Pending con la parte del repartidor cumplida; conflictos y bandeja del coordinador en 3.5). Antes: 2026-12-12, cierre de la fase 3.1 (plan 03.1-20: R40 Complete; R34 sigue Pending hasta el regreso del vehículo en 3.4; R41 → 3.2, R42 → 3.3, R43 → 3.2 y 3.5, R44 → 3.4, R45 → 3.3). Antes: 2026-12-11, cierre de la fase 2.5 (plan 02.5-17: R32 Complete; R30 sigue Pending por 5.2). Antes: 2026-12-11, cierre de la fase 2.4 (plan 02.4-13: R30 sigue Pending con las partes «por archivo» (2.3) y «captura rápida y etiqueta LUCG» (2.4) cumplidas; falta API y portal en 5.2; R31 sin cambio). Antes: 2026-12-10, cierre de la fase 2.3 (plan 02.3-20: R31 Complete, endurecido en 2.3.1; R30 sigue Pending con la parte «por archivo» cumplida; R33 en 5.4). Antes: 2026-12-09, plan 02.3-03 (D-16: R33 pasa de «H2, fase por definir» a la fase 5.4, junto al prorrateo R74 de 6.5). Antes: 2026-12-09, cierre de la fase 2.2 (R12–R14 endurecidos; R31, R42 y R44 preparados; ninguno de R30–R33 se cierra). Antes: 2026-12-08, cierre de la fase 2.1 (R01–R03 Complete; R30–R32 asignados a 2.3–2.5; R33 sin fase).*
