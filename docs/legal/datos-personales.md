# Datos personales

Alcance: obligaciones de habeas data que aplican a LUCG LOGISTICS según la Ley 1581 de 2012 y el DUR 1074 de 2015 (caps. 25 y 26, que compilan el Decreto 1377 de 2013). Cubre los roles de LUCG por base de datos (D-12), la retención por tipo de dato como parámetro (D-13), el RNBD (D-14), la transmisión internacional y el seguimiento público con datos mínimos (D-16).

Este documento no contiene datos reales (D-22) y todo su contenido queda en estado «validar con abogado» (D-02) hasta que un profesional lo revise. Cada obligación cita norma, artículo y fuente numerada.

## Roles de LUCG por base de datos

| base | titulares | rol de LUCG | base legal |
|------|-----------|-------------|------------|
| Repartidores | repartidores (documento, contacto, vehículo, GPS en ruta, fotos, firma propia) | responsable | autorización (AUTORIZACION_REPARTIDOR) y contrato |
| Usuarios internos y contactos de cuentas | personal de LUCG y contactos de las cuentas | responsable | autorización y relación contractual |
| Envíos de operadores aliados | remitentes, destinatarios y receptores | encargado del operador aliado del contrato | contrato de transmisión (CLAUSULA_TRANSMISION) |
| Envíos de servicio propio (latente) | remitentes, destinatarios y receptores | responsable | autorización y obligación postal, si hay habilitación |
| Infraestructura | todas las anteriores | LUCG transmite a subencargados: Supabase us-east-1, Vercel, Railway o Fly, Sentry sin IP, Resend para el correo, Backblaze B2 para las copias de seguridad (país según la región que elija LUCG al crear la cuenta; cifradas antes de salir y con la retención de ADR-039) | contrato con el proveedor y DUR 1074 art. 2.2.2.25.5.1 [F3] |

Por qué LUCG no puede declararse responsable de los destinatarios de un aliado (Pitfall 4): quien recolectó los datos del remitente y del destinatario y definió su finalidad es el operador aliado. LUCG los recibe en archivos para ejecutar la entrega, por lo que actúa como encargado y trata los datos solo conforme a las instrucciones del contrato. Si los textos legales prometieran que LUCG obtuvo la autorización de esos titulares, LUCG asumiría una obligación que no puede probar. Por eso los textos del plan 05 separan las dos posiciones: autorización propia para repartidores y usuarios; cláusula de transmisión con el aliado para sus envíos.

Textos legales con código estable (los usa la tabla `aceptaciones_legales`): POLITICA_TRATAMIENTO, AVISO_PRIVACIDAD, AUTORIZACION_REPARTIDOR, CLAUSULA_TRANSMISION.

## Obligaciones

| id | obligación | norma y artículo | aplica a LUCG | fase | default | estado |
|----|------------|------------------|---------------|------|---------|--------|
| DP-01 | Distinguir y documentar los roles de responsable y de encargado del tratamiento | Ley 1581 art. 3 [F1]; DUR 1074 art. 2.2.2.25.5.2 [F3] | ambas | 2.1 | Roles por base según la tabla de esta sección: responsable para repartidores y usuarios, encargado para envíos de aliados | validar con abogado |
| DP-02 | Autorización previa, expresa e informada del titular, nunca por silencio, y con prueba conservada | Ley 1581 art. 9 [F1]; DUR 1074 arts. 2.2.2.25.2.2, 2.2.2.25.2.4 y 2.2.2.25.2.5 [F3], que compila el Decreto 1377 de 2013 [F2] | ambas | 2.1, 3.2 | Tabla `aceptaciones_legales` por cuenta (`cuenta_id`, índice y RLS con `interno_todo` y `cuenta_propia`, regla 1 de CLAUDE.md), con versión y hash del texto aceptado | validar con abogado |
| DP-03 | Datos sensibles y biométricos: respuesta facultativa y nada se condiciona a entregarlos | Ley 1581 arts. 5 y 6 [F1]; DUR 1074 art. 2.2.2.25.2.3 [F3] | ambas | 3.2 | Los datos sensibles se piden solo si son necesarios y siempre como opcionales | validar con abogado |
| DP-04 | Deber de informar al titular con aviso de privacidad de 4 ítems | Ley 1581 art. 12 [F1]; DUR 1074 arts. 2.2.2.25.3.2 a 2.2.2.25.3.4 [F3] | ambas | 3.2, 5.2, 5.5 | Texto AVISO_PRIVACIDAD visible en la PWA, el portal y el seguimiento | validar con abogado |
| DP-05 | Política de tratamiento de la información con sus 6 ítems | DUR 1074 art. 2.2.2.25.3.1 [F3] | ambas | 5.6 | Texto POLITICA_TRATAMIENTO publicado y versionado | validar con abogado |
| DP-06 | Atender consultas en 10 días hábiles y reclamos en 15 días hábiles | Ley 1581 arts. 14 y 15 [F1] | ambas | 4.3 | Cola de PQR con plazos calculados; el reclamo queda en el historial inmutable de la PQR (`app.pqr_movimientos`) | validar con abogado |
| DP-07 | Designar persona o área responsable de protección de datos | DUR 1074 art. 2.2.2.25.4.4 [F3] | ambas | 5.6 | Un cargo de la gerencia (GL-07) mientras no exista un área | por confirmar: gerencia |
| DP-08 | Transmisión a encargados y subencargados con contrato y las 3 obligaciones mínimas del encargado | DUR 1074 arts. 2.2.2.25.5.1 y 2.2.2.25.5.2 [F3] | ambas | 2.1 | Cláusula CLAUSULA_TRANSMISION con cada aliado y DPA con cada proveedor de infraestructura | validar con abogado |
| DP-09 | Transmisión internacional: la base vive en Supabase us-east-1 (EE. UU.); EE. UU. figura en la lista de países adecuados de la SIC (Circular 005 de 2017) y la Circular Externa 002 de 2025 recomienda cláusulas contractuales; la lista vigente está NO VERIFICADA | Ley 1581 art. 26 [F1]; Circular SIC 002/2025 [F11]; lista según fuente secundaria [F12] | ambas | 5.6 | Declarar la región en la política y exigir cláusulas al proveedor; revisar la lista vigente de la SIC antes de publicar | validar con abogado |
| DP-10 | Limitación temporal: suprimir los datos al cumplirse la finalidad y documentar la conservación | DUR 1074 art. 2.2.2.25.2.8 [F3] | ambas | futura | Plazos por tipo de dato de la sección de retención; la purga se construye en una fase futura | validar con abogado |
| DP-11 | RNBD solo para sociedades con activos totales mayores a 100.000 UVT (UVT 2026 según Res. DIAN 000238 de 2025) | DUR 1074 art. 2.2.2.26.1.2, modificado por Dec. 90 de 2018 [F4]; Res. DIAN 000238/2025 [F5] | ambas | futura | LUCG no está obligada; confirmar con los activos totales del balance (CT-06, D-14) | por confirmar: contador |
| DP-12 | Seguimiento público con el mínimo de datos: estado, municipio, fechas y nombre del receptor enmascarado como «J*** P***»; nunca dirección, teléfono, fotos, firma ni coordenadas; el enmascarado se hace en la API | Ley 1581 art. 4, principio de acceso y circulación restringida [F1]; Res. CRC 5050 art. 2.2.3.3 [F8] | ambas | 5.5 | Proyección en la API; el navegador anónimo nunca recibe los campos excluidos (D-16) | validar con abogado |
| DP-13 | GPS del repartidor: dato privado no listado como sensible; requiere autorización expresa, activo solo durante la ruta y con retención corta; la doctrina específica de la SIC está NO VERIFICADA | Ley 1581 art. 5 [F1] | ambas | 3.2 | Captura solo con ruta abierta y 6 meses de retención | validar con abogado |
| DP-14 | Firma y fotos de entrega: no se procesan biométricamente y el acceso es restringido con URL firmada; el pronunciamiento de la SIC sobre la firma digitalizada está NO VERIFICADO | Ley 1581 art. 5 [F1]; Circular SIC 002/2021 (sin fuente consultada, NO VERIFICADA) | ambas | 3.3 | Storage privado con URL firmada (regla 6 de CLAUDE.md); sin reconocimiento facial ni biométrico | validar con abogado |
| DP-15 | Responsabilidad demostrada, proporcional al tamaño y al riesgo del tratamiento | DUR 1074 art. 2.2.2.25.6.1 [F3] | ambas | futura | Mantener esta carpeta, las versiones de textos y las pruebas de autorización como evidencia | validar con abogado |

Nota: la SIC puede sancionar con multas de hasta 2.000 SMLMV (Ley 1581 art. 23 [F1]). La Ley 2573 de 2026 no aplica directamente a LUCG según una fuente secundaria, por lo que se deja como seguimiento y no como obligación.

## Correo a las cuentas

Resend es el proveedor de correo (actas, devoluciones y reporte diario): recibe las direcciones de notificación de la
cuenta, el texto y el adjunto, y entra en la transmisión a subencargados de DP-08 y DP-09. El reporte diario y su Excel
no llevan datos del destinatario (nombre, dirección, teléfono, receptor, documento, coordenadas ni fotos) ni datos del
repartidor: solo guías, referencias, estados, fechas, causas de catálogo, cantidades, municipio y el teléfono de
coordinación de LUCG. Estado: validar con abogado.

## Retención por tipo de dato

Los plazos son parámetros propuestos, no reglas fijas. La purga automática se especifica aquí y se construye en una fase futura que se crea en ROADMAP cuando se fijen los plazos; la fase 0.4 no construye nada.

| código | tipo de dato | mínimo legal | default | después del plazo | norma |
|--------|--------------|--------------|---------|-------------------|-------|
| PRUEBA_ENTREGA | Registro de la prueba de entrega: receptor, documento, fecha y hora, intentos, motivo | 3 años desde la expedición | 3 años | Anonimizar receptor y documento; conservar el evento | Ley 1369 art. 35 [F7]; Res. CRC 5050 art. 2.2.7.14 [F8] |
| FOTOS_ENTREGA | Fotos de entrega en Storage | 3 años, como soporte de la entrega | 3 años | Borrar el objeto de Storage; el evento conserva el hash | Ley 1369 art. 35 [F7]; Res. CRC 5050 art. 2.2.7.14 [F8] |
| FIRMAS_ENTREGA | Firma del receptor en Storage | 3 años, como soporte de la entrega | 3 años | Borrar el objeto de Storage; el evento conserva el hash | Ley 1369 art. 35 [F7]; Res. CRC 5050 art. 2.2.7.14 [F8] |
| COORDENADAS_ENTREGA | Coordenadas del punto del evento de entrega | 3 años, igual que la prueba | 3 años | Reducir la precisión a nivel municipio | Ley 1369 art. 35 [F7]; DUR 1074 art. 2.2.2.25.2.8 [F3] |
| RECORRIDO_GPS | Recorrido GPS continuo del repartidor | sin mínimo legal; principio de necesidad | 6 meses (supuesto por proporcionalidad, NO VERIFICADO) | Borrar | DUR 1074 art. 2.2.2.25.2.8 [F3] |
| DATOS_DESTINATARIO | Nombre, dirección y teléfono del destinatario | 3 años como soporte postal | 3 años desde el estado terminal | Anonimizar y conservar el municipio para indicadores | Ley 1369 art. 35 [F7] |
| ARCHIVOS_ALIADOS | Archivos originales de los operadores aliados | soporte de facturación y conciliación: papeles de comercio | 10 años con acceso restringido, por confirmar con el contador | Borrar | Código de Comercio art. 60 [F9]; Ley 962 art. 28 [F10] |
| SOPORTES_LIQUIDACION | Soportes de liquidación, prefacturas y documento soporte | 10 años; tributario: término de firmeza | 10 años | Borrar | Código de Comercio art. 60 [F9]; Ley 962 arts. 28 y 46 [F10]; ET art. 632; Res. DIAN 000227/2025 art. 1.5.2.7.2 [F6] |
| PQR | PQR, solicitudes de indemnización y respuestas | 3 años | 3 años | Anonimizar | Res. CRC 5050 art. 2.2.7.14 [F8] |
| AUTORIZACIONES | Reclamos de habeas data y pruebas de autorización | mientras dure el tratamiento | mientras dure el tratamiento más 3 años (supuesto NO VERIFICADO) | Borrar | DUR 1074 arts. 2.2.2.25.2.5 y 2.2.2.25.3.4 [F3] |
| EXPEDIENTE_REPARTIDOR | Contrato, documentos y verificación de PILA del repartidor | papeles de comercio 10 años; prescripción laboral NO VERIFICADA | 10 años desde la terminación | Borrar | Código de Comercio art. 60 [F9] |
| RASTREO_PUBLICO | Página pública de seguimiento | visible al menos 3 meses desde la admisión | visible 3 meses; luego solo para usuarios autorizados | Ocultar al público | Res. CRC 5050 art. 5.4.2.12 [F8] |

### Especificación de la purga (fase futura)

Catálogo propuesto `politicas_retencion(codigo text unique, nombre, descripcion, activo, dias, accion, base_legal)`:

- Sigue las columnas de catálogo de supabase-convenciones: `codigo` estable e igual a los códigos de la tabla anterior; `nombre` y `descripcion` editables; `activo`. Las filas no se borran, se desactivan (regla 8 de CLAUDE.md).
- Es global, como los demás catálogos.
- `accion` toma uno de: BORRAR, ANONIMIZAR, REDUCIR_PRECISION, OCULTAR_PUBLICO.
- La ejecuta el worker procrastinate. Nunca borra filas de `app.eventos` (regla 2: los eventos son inmutables); se borran objetos de Storage y se anonimizan columnas fuera de eventos.
- Riesgo abierto: anonimizar payloads de eventos choca con la regla 2. Se decide en esa fase con un ADR.

## Seguimiento público con datos mínimos (D-16)

| dato | se muestra | razón |
|------|------------|-------|
| Estado del envío | sí | es el propósito del seguimiento |
| Municipio | sí | ubica el envío sin identificar el domicilio |
| Fechas | sí | informan el avance, con hora de Bogotá |
| Nombre del receptor enmascarado («J*** P***») | sí | confirma la entrega sin exponer la identidad completa |
| Dirección | no | identifica el domicilio |
| Teléfono | no | dato de contacto privado |
| Fotos | no | pueden mostrar personas o el interior del domicilio |
| Firma | no | dato de identificación del receptor |
| Coordenadas | no | ubican el domicilio con precisión |

## Fuentes

- [F1] Ley 1581 de 2012, Secretaría del Senado. http://www.secretariasenado.gov.co/senado/basedoc/ley_1581_2012.html — consultado el 2026-12-03.
- [F2] Decreto 1377 de 2013, Función Pública. https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=53646 — consultado el 2026-12-03.
- [F3] DUR 1074 de 2015, capítulo 25, Cancillería. https://cancilleria.gov.co/sites/default/files/Normograma/docs/decreto_1074_2015_pr025.htm — consultado el 2026-12-03.
- [F4] DUR 1074 de 2015, capítulo 26 (RNBD), Cancillería. https://cancilleria.gov.co/sites/default/files/Normograma/docs/decreto_1074_2015_pr026.htm — consultado el 2026-12-03.
- [F5] Resolución DIAN 000238 de 2025 (UVT 2026). https://normograma.dian.gov.co/dian/compilacion/docs/resolucion_dian_0238_2025.htm — consultado el 2026-12-03.
- [F6] Resolución DIAN 000227 de 2025. https://normograma.dian.gov.co/dian/compilacion/docs/resolucion_dian_0227_2025.htm — consultado el 2026-12-03.
- [F7] Ley 1369 de 2009, Secretaría del Senado. http://www.secretariasenado.gov.co/senado/basedoc/ley_1369_2009.html — consultado el 2026-12-03.
- [F8] Resolución CRC 5050 de 2016. https://normograma.crcom.gov.co/crc/compilacion/docs/resolucion_crc_5050_2016.htm — consultado el 2026-12-03.
- [F9] Código de Comercio, art. 60, Secretaría del Senado. http://www.secretariasenado.gov.co/senado/basedoc/codigo_comercio_pr001.html — consultado el 2026-12-03.
- [F10] Ley 962 de 2005, Secretaría del Senado. http://www.secretariasenado.gov.co/senado/basedoc/ley_0962_2005.html — consultado el 2026-12-03.
- [F11] Circular Externa 002 de 2025 de la SIC, Cancillería. https://cancilleria.gov.co/normograma/compilacion/docs/circular_superindustria_0002_2025.htm — consultado el 2026-12-03.
- [F12] Holland & Knight, cambios en la transferencia de datos personales (2017), fuente secundaria. https://www.hklaw.com/en/insights/publications/2017/08/cambios-en-la-transferencia-de-datos-personales-a — consultado el 2026-12-03.
