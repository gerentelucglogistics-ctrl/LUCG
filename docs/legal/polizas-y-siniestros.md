# Pólizas y siniestros

Este documento fija qué pólizas y qué responsabilidad por pérdida o avería aplican a LUCG LOGISTICS y especifica los
campos de póliza y de siniestro sin migrarlos. Cumple D-09 (default sin póliza de mercancía, pérdida con el cargo
`PERDIDO`) y D-10 (campos especificados, no migrados) y atiende el requisito R51. No es asesoría jurídica: toda fila
está en estado «validar con abogado» o por confirmar (D-02) y lo no confirmado lleva la marca NO VERIFICADO. No
contiene montos ni datos de contratos (D-22); las cifras normativas se expresan en SMLMV.

## Default de LUCG

- LUCG no tiene póliza de mercancía. Ninguna norma postal revisada la exige al operador de mensajería expresa.
- Ante el operador aliado, la pérdida se responde con el cargo `PERDIDO` del contrato (D-15 de 0.2), que ya existe en
  el catálogo de conceptos de cargo.
- El evento `SINIESTRO` y el estado `SINIESTRADO` ya existen en la máquina de estados: no se agregan estados.
- Ante el usuario responde el operador habilitado que contrató el servicio (ver `docs/legal/habilitacion-postal.md`).
- `envios.valor_declarado` ya existe desde la migración 0001; no se crea otro campo para el valor declarado.

## Obligaciones

| id | obligación | norma y artículo | aplica a LUCG | fase | default | estado |
|----|------------|------------------|---------------|------|---------|--------|
| PS-01 | Ninguna norma postal revisada exige póliza al operador de mensajería expresa; la guía lleva el «valor asegurado, cuando a ello hubiere lugar» | Ley 1369/2009 completa [F1]; Res. MinTIC 5881/2025 [F3]; Res. CRC 5050/2016 art. 5.4.2.5 num. 8 [F2] | ambas | futura | Sin póliza de mercancía | validar con abogado |
| PS-02 | Responsabilidad del operador ante el usuario e indemnización en mensajería expresa de 5 veces la tarifa, hasta 1 SMLMV, más el valor asegurado | Ley 1369/2009 arts. 25 num. 3 lit. f(i) y 30 [F1] | servicio_propio | futura | Fórmula de indemnización solo para servicio propio; con aliados rige el contrato | validar con abogado |
| PS-03 | Exenciones de responsabilidad y plazos de reclamación: 10 días calendario el remitente y 5 días el destinatario por expoliación o avería; pago en 30 días hábiles | Ley 1369/2009 art. 31 [F1]; Res. CRC 5050/2016 arts. 2.2.7.2 y 2.2.7.5 [F2]; nota de suspensión del art. 2.2.7.5 NO VERIFICADA | servicio_propio | futura | Plazos como parámetros del contrato, no constantes en código | validar con abogado |
| PS-04 | Responsabilidad de LUCG ante el operador aliado del contrato por la pérdida: cargo `PERDIDO` y evento `SINIESTRO` | Ley 1369/2009 art. 30 [F1]; el contrato del aliado | subcontratista | 4.3 | Cargo `PERDIDO` según el contrato y estado `SINIESTRADO` derivado del evento | validar con abogado |
| PS-05 | Valor declarado del envío en la guía | Res. CRC 5050/2016 art. 5.4.2.5 num. 7 [F2] | ambas | 1.1 | Ya existe `envios.valor_declarado` | validar con abogado |
| PS-06 | Seguro obligatorio de accidentes de tránsito (SOAT) por cada vehículo | Ley 769/2002 art. 42 [F4] | ambas | 3.1 | SOAT vigente como documento del vehículo del repartidor | validar con abogado |
| PS-07 | Pólizas comerciales que tenga LUCG o exijan los aliados (responsabilidad civil extracontractual, transporte de mercancías, manejo por el recaudo, cumplimiento); la práctica comercial es NO VERIFICADA | Res. CRC 5050/2016 art. 5.4.2.5 num. 8 como base del valor asegurado [F2] | ambas | futura | Sin póliza hasta que gerencia confirme (GL-04) | por confirmar: gerencia |

## Campos de póliza especificados, no migrados (D-10)

Si gerencia confirma que existe una póliza (GL-04), estos son los campos propuestos. Se especifican ahora para no
rediseñar después; no se migran hasta esa confirmación.

| campo | tipo propuesto | uso |
|-------|----------------|-----|
| `aseguradora` | texto | Nombre de la aseguradora |
| `numero_poliza` | texto | Número de la póliza |
| `tipo` | catálogo: RC, TRANSPORTE, MANEJO, CUMPLIMIENTO | Clase de cobertura |
| `tope` | numérico | Límite de cobertura |
| `deducible` | numérico | Deducible aplicable |
| `vigente_desde` | fecha | Inicio de vigencia |
| `vigente_hasta` | fecha | Fin de vigencia |

Y en el siniestro:

| campo | tipo propuesto | uso |
|-------|----------------|-----|
| `poliza_id` | referencia a la póliza | Póliza contra la que se reclama |
| `numero_reclamo` | texto | Número de reclamo ante la aseguradora |
| `valor_reclamado` | numérico | Valor que se reclama |
| `valor_pagado` | numérico | Valor que pagó la aseguradora |

Estos campos no se migran hasta que gerencia confirme que existe una póliza (GL-04). Mientras tanto, el siniestro se
registra solo con el evento `SINIESTRO` y el cargo `PERDIDO` del contrato.

## Siniestro con valor declarado (R51)

La fórmula de indemnización de la Ley 1369 (PS-02) aplica solo al servicio propio y se implementa cuando LUCG tenga servicio propio
habilitado (D-19 de 5.1). La fase 4.3 registra el siniestro y la investigación, sin indemnización (ADR-037). Con aliados se aplica lo que diga el contrato: el valor declarado en `envios.valor_declarado`
sirve de base para el cargo `PERDIDO`, no como indemnización legal.

## Fuentes

- [F1] Ley 1369 de 2009, arts. 25, 30 y 31. http://www.secretariasenado.gov.co/senado/basedoc/ley_1369_2009.html — consultado el 2026-12-03.
- [F2] Res. CRC 5050 de 2016, arts. 2.2.7.2, 2.2.7.5 y 5.4.2.5. https://normograma.crcom.gov.co/crc/compilacion/docs/resolucion_crc_5050_2016.htm — consultado el 2026-12-03.
- [F3] Res. MinTIC 5881 de 2025. https://normograma.mintic.gov.co/mintic/compilacion/docs/resolucion_mintic_5881_2025.htm — consultado el 2026-12-03.
- [F4] Ley 769 de 2002, art. 42 (SOAT). http://www.secretariasenado.gov.co/senado/basedoc/ley_0769_2002.html — consultado el 2026-12-03.
