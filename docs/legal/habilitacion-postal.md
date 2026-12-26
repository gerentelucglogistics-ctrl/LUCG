# Habilitación postal

Este documento fija qué exige la normativa postal colombiana a LUCG LOGISTICS según la modalidad en que opere, y qué
campos y reglas debe diseñar la plataforma desde ahora para no migrar después. Cumple las decisiones D-06 (default de
LUCG como contratista de última milla), D-07 (la condición legal vive en el contrato, no en el código), D-08
(obligaciones del operador habilitado como requisito latente con su fase) y D-11 (plazo de PQR de 15 días hábiles como
parámetro). No es asesoría jurídica: toda fila está en estado «validar con abogado» o por confirmar (D-02) y lo que no
se pudo confirmar lleva la marca NO VERIFICADO. No contiene montos, tarifas ni datos de contratos (D-22); las cifras
normativas se expresan en SMLMV.

## Default de LUCG

LUCG es contratista de última milla de operadores postales habilitados: forma parte de su red de transporte
tercerizada y no ofrece servicios postales al público con guía propia (Res. MinTIC 5881/2025 art. 5 [F3]; Concepto
MinTIC 5607/2011 [F5]; Concepto MinTIC 1105846/2017 [F6]). El default aplica a todos los aliados que sean operadores
postales, actuales y futuros; no depende del nombre de ningún aliado. Ante el usuario, la entidad habilitada responde
por el servicio, también por lo que haga su red tercerizada.

El servicio propio (LUCG como remitente de guías propias para clientes directos u ocasionales) queda bloqueado hasta
que LUCG obtenga la habilitación y la inscripción en el Registro de Operadores Postales (ROP). Ese bloqueo es un
riesgo que impide la salida a prod de la fase H5 (servicio propio) y está registrado en `docs/legal/riesgos.md`.

El art. 40 de la Ley 1369 [F1] sanciona con multa de 500 a 1.000 SMLMV a quien preste servicios postales a terceros
sin inscripción en el ROP, y también a las personas jurídicas que usen servicios de quienes no están inscritos. Por eso
la pregunta GL-02 sobre clientes directos es prioritaria: un cliente directo que contrata a LUCG sin que LUCG tenga
habilitación, o un cliente que contrata a un operador no inscrito, expone a ambos.

La mensajería expresa se define para objetos de hasta 5 kg (Ley 1369 art. 3 num. 2.3 [F1]). Qué pasa con lo que pese
más de 5 kg (podría salirse del régimen postal) es NO VERIFICADO y se pregunta a gerencia y al abogado.

## Regla por contrato

La condición legal se expresa por contrato, nunca por el nombre del aliado (D-07):

- `contratos.modalidad_legal` toma un valor entre `SUBCONTRATISTA` y `SERVICIO_PROPIO`. El default es `SUBCONTRATISTA`.
- `contratos.operador_responsable` (jsonb) lleva la razón social y el NIT del operador habilitado que responde ante el
  usuario en ese contrato. Es obligatorio cuando `modalidad_legal` es `SUBCONTRATISTA`.
- El parámetro global `lucg_habilitacion_postal` guarda los datos de la habilitación de LUCG; su valor nulo significa
  «sin habilitación». Con valor nulo, la API de la fase 2.1 rechaza crear cuentas o contratos `SERVICIO_PROPIO`.
- Ninguna regla en el código nombra a un aliado: la API lee la modalidad y el operador responsable del contrato.

Estos nombres son propuestos aquí y los fijan las fases 1.1 y 2.1.

## Obligaciones

| id | obligación | norma y artículo | aplica a LUCG | fase | default | estado |
|----|------------|------------------|---------------|------|---------|--------|
| HP-01 | Habilitación de MinTIC e inscripción en el ROP para ofrecer servicios postales al público; requisitos de persona jurídica, objeto social y capital en SMLMV, y trámite | Ley 1369/2009 arts. 3 num. 4 y 4 [F1]; Res. MinTIC 5881/2025 arts. 2 y 4 [F3]; trámite MinTIC [F4]; Concepto MinTIC 1105846/2017 [F6] | servicio_propio | 1.1, 2.1 | Sin habilitación: `lucg_habilitacion_postal` nulo y servicio propio bloqueado | validar con abogado |
| HP-02 | Sanción por prestar servicios postales sin inscripción en el ROP, y a quien contrate a un no inscrito | Ley 1369/2009 arts. 37, 38 y 40 [F1] | servicio_propio | 2.1 | La API rechaza contratos `SERVICIO_PROPIO` si `lucg_habilitacion_postal` es nulo | validar con abogado |
| HP-03 | Tercerización: el operador habilitado responde ante el usuario y acredita el instrumento jurídico y la relación de vehículos de su red tercerizada | Ley 1369/2009 art. 30 [F1]; Concepto MinTIC 5607/2011 [F5]; Res. MinTIC 5881/2025 art. 5 [F3] | subcontratista | 1.1, 3.1 | `contratos.operador_responsable` obligatorio; vehículos de repartidores registrados | validar con abogado |
| HP-04 | Mensajería expresa para objetos de hasta 5 kg; qué ocurre con lo que supera ese peso es NO VERIFICADO | Ley 1369/2009 art. 3 num. 2.3 [F1] | ambas | 2.4 | Peso máximo por envío como parámetro del contrato; sin regla fija | por confirmar: gerencia |
| HP-05 | Guía con 15 campos mínimos (remitente, destinatario, contenido, fecha y hora, peso, valor declarado, identificador, código de barras, canales de PQR, entre otros) | Res. CRC 5050/2016 art. 5.4.2.5, subrogado por Res. CRC 6494/2022 [F2] | servicio_propio | 2.4 | Con aliados no se reetiqueta; la guía propia se diseña en 2.4 | validar con abogado |
| HP-06 | Prueba de entrega con nombre legible y documento de quien recibe, observaciones, fecha y hora, intentos y motivo de devolución; publicada en 1 día hábil (local) o 2 (nacional) | Res. CRC 5050/2016 arts. 5.4.2.6 y 5.4.2.9 [F2] | ambas | 3.3 | La PWA captura receptor, documento, firma y foto; publicación según contrato | validar con abogado |
| HP-07 | Seis motivos de devolución: Desconocido, Rehusado, No reside, No reclamado, Dirección errada, Otros con descripción | Res. CRC 5050/2016 art. 5.4.2.10 [F2] | ambas | 1.1, 3.3 | Alias de `causas_novedad`; no se agregan estados | validar con abogado |
| HP-08 | Al menos 2 intentos de entrega con no más de 3 días hábiles entre ellos | Res. CRC 5050/2016 art. 5.4.2.11 [F2]; nota de suspensión temporal NO VERIFICADA | ambas | 3.4 | Compatible con el default de 0.2 de 3 intentos en 3 días calendario; la regla de 0.2 no cambia | validar con abogado |
| HP-09 | Rastreo con eventos mínimos y consulta disponible al menos 3 meses desde la admisión | Res. CRC 5050/2016 art. 5.4.2.12 [F2]; Res. MinTIC 5881/2025 art. 6 [F3] | servicio_propio | 5.5 | Seguimiento público con retención mínima de 3 meses | validar con abogado |
| HP-10 | PQR tramitada como derecho de petición: respuesta en 15 días hábiles, recursos en 10, reposición en 15, silencio administrativo positivo; como subcontratista, LUCG apoya al operador aliado del contrato | Ley 1369/2009 art. 32, mod. Ley 1480/2011 art. 70 [F1]; Res. CRC 5050/2016 arts. 2.2.7.1, 2.2.7.10 y 2.2.7.11 [F2] | ambas | 4.3 | `contratos.reglas.pqr_plazo_habiles` = 15 y `contratos.reglas.pqr_recurso_plazo_habiles` = 15 | validar con abogado |
| HP-11 | Contenido de la PQR, Código Único Numérico (CUN), registro de PQR y consulta del estado por CUN | Res. CRC 5050/2016 arts. 2.2.7.3, 2.2.7.6, 2.2.7.7 y 2.2.7.8 [F2]; nota de suspensión del art. 2.2.7.3 NO VERIFICADA | servicio_propio | futura | La 4.3 registra la PQR sin CUN: LUCG no presta servicio propio y nunca genera un número con ese nombre; el CUN lo asigna el operador responsable (ADR-037) | validar con abogado |
| HP-12 | Conservación de guías, pruebas de entrega y respuestas a PQR por al menos 3 años | Ley 1369/2009 art. 35 [F1]; Res. CRC 5050/2016 art. 2.2.7.14 [F2] | ambas | futura | Retención de 3 años; ver `docs/legal/datos-personales.md` | validar con abogado |
| HP-13 | Deber de información al usuario por los operadores y sus aliados, y derecho a conocer los operadores que intervienen | Res. CRC 5050/2016 arts. 2.2.2.1 y 2.2.6.1.11 [F2] | ambas | 5.5, 5.6 | Seguimiento público muestra el operador responsable del contrato | validar con abogado |
| HP-14 | Identificación del usuario con su documento antes de la prueba de admisión o de la guía | Res. CRC 5050/2016 art. 2.2.4.1.5 [F2] | servicio_propio | 5.3 | Captura de documento del remitente al crear el envío propio | validar con abogado |
| HP-15 | Confidencialidad de los datos postales; solo los pide una autoridad judicial y no se usan con fines comerciales sin autorización | Res. CRC 5050/2016 art. 2.2.3.3, mod. Res. 5586/2019 [F2]; Ley 1369/2009 art. 51 [F1] | ambas | 5.5 | Seguimiento público sin datos personales completos del destinatario | validar con abogado |

## Días hábiles

La PQR (HP-10, HP-11) y los intentos de entrega (HP-08) se miden en días hábiles, no calendario. La fase 4.3 necesita
un calendario de festivos de Colombia para calcular los plazos. La regla de intentos de 0.2 (3 intentos en 3 días
calendario) no cambia: es más exigente que el mínimo de la CRC y se mantiene.

## Notas de vigencia sin leer

Algunos artículos de la Res. CRC 5050/2016 llevan nota de suspensión temporal que no se pudo leer en la fuente
consultada. Su vigencia es NO VERIFICADA hasta que el abogado la confirme: art. 2.2.7.3 (contenido de la PQR), art.
5.4.2.11 (intentos de entrega) y art. 2.2.7.5 (pago de indemnización, ver `docs/legal/polizas-y-siniestros.md`). Los
artículos de la Res. CRC 6494/2022 y Res. CRC 7811/2025 que modifican la 5050 no se leyeron completos.

## Régimen de usuarios en contratos negociados

El régimen de protección al usuario de la CRC no aplica cuando todas las condiciones del servicio se negociaron entre
las partes (Res. CRC 5050/2016 art. 2.2.1.1 par. 2 [F2]). Los contratos con aliados operadores son negociados, de modo
que ese régimen aplica sobre todo al servicio propio con clientes ocasionales. El abogado debe confirmar el alcance.

## Fuentes

- [F1] Ley 1369 de 2009, arts. 3, 4, 7, 25, 30, 31, 32, 35, 37, 38, 40 y 51. http://www.secretariasenado.gov.co/senado/basedoc/ley_1369_2009.html — consultado el 2026-12-03.
- [F2] Res. CRC 5050 de 2016, Título II Cap. 2 y Título V Cap. 4 (arts. 2.2.1.1, 2.2.2.1, 2.2.3.3, 2.2.4.1.5, 2.2.6.1.11, 2.2.7.1 a 2.2.7.14, 5.4.2.5 a 5.4.2.12). https://normograma.crcom.gov.co/crc/compilacion/docs/resolucion_crc_5050_2016.htm — consultado el 2026-12-03.
- [F3] Res. MinTIC 5881 de 2025, arts. 2, 4, 5 y 6. https://normograma.mintic.gov.co/mintic/compilacion/docs/resolucion_mintic_5881_2025.htm — consultado el 2026-12-03.
- [F4] Trámite de habilitación de mensajería expresa en MinTIC. https://www.mintic.gov.co/portal/inicio/Tramites-y-servicios/Servicios-postales/79804:Mensajeria-Expresa — consultado el 2026-12-03.
- [F5] Concepto MinTIC 5607 de 2011 (tercerización de actividades operativas). https://normograma.mintic.gov.co/mintic/compilacion/docs/concepto_mtic_0005607_2011.htm — consultado el 2026-12-03.
- [F6] Concepto MinTIC 1105846 de 2017 (quién debe habilitarse). https://normograma.mintic.gov.co/mintic/compilacion/docs/concepto_mtic_1105846_2017.htm — consultado el 2026-12-03.
