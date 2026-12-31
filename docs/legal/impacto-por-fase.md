# Impacto por fase

Este documento dice qué debe construir cada fase del plan por las obligaciones legales de los cuatro temas de la carpeta
(habilitación postal, datos personales, pólizas y siniestros, pago a repartidores). Es el insumo que cada fase lee en su
discuss-phase para no olvidar una obligación ni migrar dos veces (D-03c).

Los nombres de campos, tablas y pantallas son propuesta (convenciones de `supabase-convenciones`); los fija cada fase.
Las reglas legales van por contrato con `modalidad_legal` (`SUBCONTRATISTA` o `SERVICIO_PROPIO`), nunca por aliado. La
capa responsable es siempre el servidor: la API decide y valida, el navegador solo muestra (regla 5 de `CLAUDE.md`).
Las obligaciones de operador habilitado tienen su campo diseñado desde ya, aunque solo se activen con `SERVICIO_PROPIO`
(D-08). Las fuentes y los puntos sin validar están en `docs/legal/riesgos.md`.

## Tabla de impacto

| obligación o decisión | fase | campo, regla o pantalla | origen |
|-----------------------|------|-------------------------|--------|
| Modalidad legal del contrato | 1.1 | `contratos.modalidad_legal text not null default 'SUBCONTRATISTA'` con check (`SUBCONTRATISTA`, `SERVICIO_PROPIO`); regla dura que la API valida | D-07; HP-03 |
| Operador responsable de la guía | 1.1 | `contratos.operador_responsable jsonb` (razón social y NIT del operador habilitado; obligatorio con `SUBCONTRATISTA`) | D-07; HP-03 |
| Dato de habilitación de LUCG | 1.1 | Parámetro global `lucg_habilitacion_postal` (nulo = sin habilitación) | D-06; HP-01 |
| Plazo de respuesta de PQR | 1.1 | `contratos.reglas.pqr_plazo_habiles` = 15 y `pqr_recurso_plazo_habiles` = 15, parámetros editables | D-11; HP-10 |
| Valor declarado del envío | 1.1 | `envios.valor_declarado` ya existe; no se crea | D-10; PS-05 |
| Motivos de devolución de la CRC | 1.1 | Alias en `causas_novedad.alias` (Desconocido, Rehusado, No reside, No reclamado, Dirección errada, Otros), sin estados nuevos | HP-07 |
| Exportable de liquidación | 1.4 | Una fila por entrega o repartidor, con valor bruto, fecha de entrega y semana ISO; sin retención, ICA ni documento soporte (eso es de 6.4); sin reglas de subordinación | D-18; D-19; PR-02; PR-16 |
| Vinculación y contrato realidad | 1.4 | La liquidación no codifica turnos, exclusividad ni sanciones automáticas; periodo mensual y descuentos con aprobación | D-17; PR-01; PR-11 |
| Bloqueo del servicio propio sin habilitación | 2.1 | La API rechaza contratos `SERVICIO_PROPIO` si `lucg_habilitacion_postal` es nulo | D-06; HP-01; HP-02 |
| Vinculación del repartidor | 2.1 | `repartidores.vinculacion` ya existe (default `POR_ENTREGA`); catálogo `POR_ENTREGA`, `NOMINA`, `MIXTO` | D-17; PR-01 |
| Documentos del repartidor con vencimiento | 2.1 | `repartidores.documentos` ya existe: `LICENCIA`, `CONTRATO`, `PILA`, ARL, con número y vencimiento; alerta de vencimiento | D-20; PR-07; PR-09; PR-13; PR-17 |
| Aceptación de textos legales | 2.1 | Tabla `aceptaciones_legales(cuenta_id, usuario_id, texto_codigo, version, hash_texto, aceptado_en, aceptado_en_dispositivo)` con `cuenta_id` y RLS (`interno_todo`, `cuenta_propia`) | D-12; D-15; DP-01; DP-02; DP-08 |
| Transmisión internacional | 2.1 | Cláusulas contractuales con el proveedor de base de datos y con cada aliado (`CLAUSULA_TRANSMISION`) | DP-09 |
| Guía con 15 campos mínimos | 2.4 | Etiqueta de servicio propio con los campos de la CRC; solo para `SERVICIO_PROPIO`; con aliados no se reetiqueta | D-08; HP-05 |
| Peso máximo por envío | 2.4 | Parámetro del contrato, sin regla fija | HP-04 |
| Vehículos con SOAT y revisión técnico-mecánica | 3.1 | `vehiculos.soat_vence`, `vehiculos.rtm_vence`: vencidos o sin fecha en la fecha de la hoja bloquean la hoja de ruta (`SOAT_VENCIDO`, `SOAT_SIN_FECHA`, `RTM_VENCIDO`, `RTM_SIN_FECHA`) como requisito legal; aviso «por vencer» con `documentos_aviso_dias`; se evalúa al crear la hoja, al cambiar el vehículo y en la salida (ADR-029) | D-15; PS-06; PR-14 |
| Licencia y conductor autorizado | 3.1 | Documento `LICENCIA` con `categoria`; licencia ausente, vencida o de categoría que no incluye la requerida por el vehículo bloquea (`LICENCIA_AUSENTE`, `LICENCIA_VENCIDA`, `LICENCIA_CATEGORIA`), igual que un conductor no autorizado; la jerarquía de categorías B y C es un supuesto que valida el abogado (ADR-029, A1) | D-16; PR-13 |
| Relación de vehículos | 3.1 | Exportable XLSX bajo demanda desde la consola: placa, tipo, propietario, SOAT y RTM con vencimiento, conductores autorizados; sin archivos con datos reales en el repositorio | D-18; HP-03 |
| Seguridad vial y no subordinación | 3.1 | Sin rechazo registrado ni indicador por repartidor: si no escanea un bulto, sigue asignado y el coordinador lo desasigna; los únicos bloqueos son legales (SOAT, RTM, licencia, conductor autorizado); sin Plan Estratégico de Seguridad Vial hasta que gerencia lo decida (diferido) | D-04; PR-11; PR-15 |
| Autorización del repartidor en la PWA | 3.2 | Pantalla de aceptación al registrar el teléfono, con el aviso de privacidad visible, registrada en `aceptaciones_legales` (ADR-022); mientras el texto siga en borrador no bloquea y muestra el aviso en borrador; al publicarse la versión pasa a obligatoria sin fase nueva (409 `AUTORIZACION_REQUERIDA`); el texto ya menciona el GPS de 3.3; sin cláusulas de subordinación; datos sensibles solo si son necesarios (ADR-030) | D-12; DP-02; DP-03; DP-04; DP-13; PR-11; 3.2 D-05 |
| Revocación del teléfono del repartidor | 3.2 | El coordinador revoca el teléfono activo con motivo, en `app.auditoria`; es una medida de seguridad (pérdida, robo, cambio de equipo), no una sanción ni un indicador por repartidor (ADR-030) | PR-11; 3.2 D-02 |
| Ruta descargada con datos del destinatario | 3.2 | Solo los datos mínimos para entregar (nombre, teléfono, dirección, municipio, zona, indicaciones, recaudo), nunca documento, valor declarado ni remitente; solo al teléfono activo; borrado local al cambiar de día o salir sin pendientes; sin datos personales en la caché del service worker (ADR-030) | DP-03; 3.2 D-06; 3.2 D-09 |
| Envíos del aliado sin destinatario | 3.2 | Si el archivo de llegada del operador aliado del contrato no trae destinatario, teléfono ni dirección, la tarjeta de la parada no ofrece mapa, llamada ni WhatsApp y nunca inventa datos (ver la nota bajo la tabla; ADR-030) | 3.2 D-06; 3.2 D-10 |
| GPS solo durante la ruta | 3.3 | La PWA pide la ubicación una vez al abrir cada entrega y solo con la ruta iniciada (RUTA_INICIADA); sin recorrido ni `watchPosition`; el punto va en la columna `app.eventos.coordenadas` (lat, lon) y en el payload solo `gps{precision_m, hora}` o `ubicacion_falta`; sin posición no bloquea y la consola marca `SIN_COORDENADAS` o `PRECISION_BAJA`; retención del punto como COORDENADAS_ENTREGA, 3 años, confirmada el 2026-12-17 (ADR-031) | D-12; DP-13; 3.2 D-20; 3.3 D-03; 3.3 D-04 |
| Prueba de entrega | 3.3 | Payload de cada INTENTO_EXITOSO: `receptor_tipo`, `receptor_nombre`, `receptor_documento_tipo`, `receptor_documento` (digitado, nunca foto), `observaciones`, `evidencias` (id, clase, sha256), `entrega_id`; hora UTC y del dispositivo; el documento se quita de toda salida y solo se ve enmascarado con `entregas.ver`; firma y de 1 a 3 fotos con marca de agua en Storage privado con URL firmada, sin biometría; intentos y `motivo_devolucion`: filas 3.4 (ADR-031, ADR-033) | D-08; HP-06; HP-07; DP-14; 3.3 D-10; 3.3 D-11 |
| Intentos de entrega en días hábiles | 3.4 | Al menos 2 intentos con no más de 3 días hábiles entre ellos. Regla adoptada: la del contrato (`intentos_max`, `intentos_ventana_dias`), por defecto 3 intentos en 3 días calendario contados desde el primer intento, un intento por envío por día de Bogotá con la hora efectiva; es más exigente que HP-08 y la cumple. «Intentos agotados» es derivado en lectura y bloquea reasignar hasta que el coordinador autoriza un intento extra con motivo (ADR-033 §6) | HP-08; 3.4 D-05; 3.4 D-06; 3.4 D-07 |
| Motivo de devolución y prueba de la novedad | 3.4 | `motivo_devolucion` se deriva del alias CRC de la causa del último INTENTO_FALLIDO (sin alias, «Otros» con el nombre de la causa); no se guarda; el acta de devolución es de 4.1. La foto de fachada o puerta (sin rostros ni documentos, con marca de agua), la nota y el punto de la novedad siguen las reglas de la prueba de entrega y solo se ven con `entregas.ver`; la causa sí se ve (ADR-033 §9, §11) | HP-07; DP-13; DP-14; 3.4 D-02 |
| Reporte diario y facturables a las cuentas | 4.2 | Correo y Excel sin datos del destinatario ni del repartidor; Resend como proveedor de correo, anotado como subencargado; bucket privado y URL firmada (ADR-036) | DP-08; DP-09; 4.2 D-01; 4.2 D-03 |
| PQR y consultas | 4.3 | `app.pqr` sin CUN (hoy no aplica: es de servicio propio y lo asigna el operador responsable; nunca se genera un número propio con ese nombre), `vence_en` con calendario de festivos, respuesta y reapertura. Revisado el 2026-12-26 en el normograma de la CRC: no se encontró reforma de los plazos de 15 días hábiles; las notas de suspensión sin leer quedan «validar con abogado». Los plazos son parámetro (D-11; ADR-037) | D-11; HP-10; HP-11 |
| Consultas y reclamos de habeas data | 4.3 | Cola con plazos de 10 y 15 días hábiles; el reclamo queda en el historial inmutable de la PQR (`app.pqr_movimientos`) | DP-06 |
| Siniestro | 4.3 | Siniestro con valor declarado e investigación desde la PQR, con el evento `SINIESTRO`; el cargo `PERDIDO` frente al operador aliado no se genera todavía (H6) (ADR-037) | D-10; PS-01; PS-04 |
| Indemnización legal | futura | Cuando LUCG tenga servicio propio habilitado (D-19 de 5.1): fórmula con tope legal solo en `SERVICIO_PROPIO` y plazos de reclamación como parámetros | PS-02; PS-03 |
| Aviso de privacidad en el portal | 5.2 | Texto AVISO_PRIVACIDAD visible en el login y el registro, con aceptación registrada | D-15; DP-04 |
| Identificación del usuario en mostrador | 5.3 | Captura del documento del remitente al crear el envío propio | HP-14 |
| Seguimiento público | 5.5 | Estado, municipio, fechas y receptor enmascarado; visible al menos 3 meses desde la admisión; enmascarado en la API; aviso corto; operadores que intervienen | D-16; HP-09; HP-13; HP-15; DP-04; DP-12 |
| Política de tratamiento en el sitio | 5.6 | Texto POLITICA_TRATAMIENTO publicado con versión y fecha de vigencia; área de protección de datos en un cargo de gerencia | D-15; DP-05; DP-07; HP-13 |
| Integración contable | 6.2 | Formato del software del contador | D-19 |
| Documento soporte, retención, ICA, PILA, ARL y Ley 2466 | 6.4 | Documento soporte electrónico con corte semanal, retención en la fuente, ICA, verificación de PILA y ARL, base de aportes | D-18; PR-02; PR-03; PR-04; PR-05; PR-06; PR-07; PR-08; PR-09; PR-10 |
| Retención y purga por tipo de dato | futura | Catálogo `politicas_retencion(codigo text unique, nombre, descripcion, activo, dias, accion, base_legal)`; conservación de guías y pruebas por 3 años; soportes de pago por 10 años | D-13; HP-12; DP-10; DP-15; PR-12 |
| Registro Nacional de Bases de Datos | futura | LUCG no está obligada hoy; se revisa si cambian los activos | D-14; DP-11 |
| Campos de póliza no migrados | futura | `aseguradora`, `numero_poliza`, `tipo`, `tope`, `deducible`, `vigente_desde`, `vigente_hasta`; en el siniestro `poliza_id`, `numero_reclamo`, `valor_reclamado`, `valor_pagado` | D-10; PS-07 |

Nota de 3.2 (ADR-030): envíos IMILE: el archivo de llegada no trae destinatario, teléfono ni dirección; la tarjeta de
la parada no ofrece mapa, llamada ni WhatsApp y nunca inventa datos (3.2).

## Lo que 0.4 no construye

- Purga automática de datos: solo se documenta la retención; el catálogo y el proceso son de una fase futura.
- Trámites ante MinTIC (habilitación) y la inscripción en el RNBD: se averiguan y deciden fuera del código.
- Pólizas: no se contratan ni se migran sus campos; solo se especifican.

## Cómo usar este documento

Cada fase listada (1.1, 1.4, 2.1, 2.4, 3.1, 3.2, 3.3, 3.4, 4.2, 4.3, 5.2, 5.3, 5.5, 5.6, 6.2, 6.4) lee sus filas en su
discuss-phase y las cita en su PLAN. Si una fila cambia, se actualiza aquí y en el tema que la origina el mismo día.
