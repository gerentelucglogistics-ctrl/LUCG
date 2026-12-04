# Riesgos legales y contables abiertos

Regla (D-05): lo que gerencia o el contador no respondan queda como valor por defecto adoptado, editable, y como fila
abierta con su destinatario. Un riesgo abierto no bloquea el acta. Todo punto legal queda para el abogado (D-02), que
LUCG aún no tiene.

Respuestas del 2026-12-03: gerencia y contador no han respondido. El desarrollador adopta en nombre de LUCG la «Propuesta por defecto» de las 16 preguntas (memoria «El desarrollador aprueba por LUCG», D-05 de 0.2 enmendada). Son defaults adoptados, no respuestas confirmadas.

| punto | valor por defecto | dónde vive | a quién | estado |
|---|---|---|---|---|
| HP-01, HP-02, GL-01 — Servicio propio sin habilitación y art. 40 de la Ley 1369 (bloquea la salida a prod de H5) | El servicio propio no se ofrece al público sin habilitación; default propuesto, validar con abogado | habilitacion-postal.md; la API rechaza contratos de servicio propio sin habilitación | abogado | abierto |
| GL-02 — Clientes directos con guía propia o sin guía | Default adoptado «no»; si la respuesta es sí, riesgo alto y aviso a gerencia en el acta | habilitacion-postal.md | gerencia | abierto |
| HP-03, GL-03 — Tercerización y contratos con aliados | Todos los aliados son operadores habilitados; default propuesto, validar con abogado | habilitacion-postal.md | abogado | abierto |
| GL-01, GL-03 — Habilitación y operadores aliados | Default adoptado, por confirmar con gerencia | habilitacion-postal.md | gerencia | abierto |
| HP-04, GL-05 — Límite de 5 kg de la mensajería expresa (gerencia) | Peso máximo de 5 kg como parámetro del contrato; default adoptado, por confirmar con gerencia | habilitacion-postal.md (HP-04) | gerencia | abierto |
| HP-04 — Qué pasa con lo que supera 5 kg | Sin regla propia; default propuesto, validar con abogado | habilitacion-postal.md (HP-04) | abogado | abierto |
| HP-05, HP-06, HP-07, HP-09, HP-10, HP-12, HP-13, HP-14, HP-15 — Guía, prueba de entrega, devoluciones, rastreo, PQR, conservación, información y confidencialidad | Valores de las obligaciones; default propuesto, validar con abogado | habilitacion-postal.md | abogado | abierto |
| HP-08, HP-11, PS-03 — Notas de suspensión temporal de artículos de la CRC sin leer | Se aplica el texto del artículo; default propuesto, validar con abogado | habilitacion-postal.md, polizas-y-siniestros.md | abogado | abierto |
| PS-01, PS-02, PS-04, PS-05, PS-06 — Responsabilidad, indemnización, valor declarado y SOAT | Valores de las obligaciones; default propuesto, validar con abogado | polizas-y-siniestros.md | abogado | abierto |
| PS-07, GL-04 — Pólizas comerciales de LUCG o exigidas por los aliados | Ninguna salvo el SOAT; default adoptado, por confirmar con gerencia | polizas-y-siniestros.md | gerencia | abierto |
| DP-01, DP-02, DP-03, DP-04, DP-05, DP-06, DP-08, DP-10, DP-12, DP-14, DP-15 — Protección de datos: roles, autorización, avisos, plazos, transmisión y retención | Valores de las obligaciones; default propuesto, validar con abogado | datos-personales.md | abogado | abierto |
| DP-09 — Transmisión internacional a EE. UU. con la lista de la SIC sin verificar | Cláusulas contractuales con el proveedor; default propuesto, validar con abogado | datos-personales.md | abogado | abierto |
| DP-13 — GPS del repartidor sin doctrina de la SIC verificada | Activo solo durante la ruta y retención corta; default propuesto, validar con abogado | datos-personales.md | abogado | abierto |
| DP-07, GL-07 — Responsable de protección de datos | Gerencia; default adoptado, por confirmar con gerencia | datos-personales.md | gerencia | abierto |
| GL-06 — Evidencias y relación de vehículos | 3 años y sin relación; default adoptado, por confirmar con gerencia | datos-personales.md | gerencia | abierto |
| DP-11, CT-06 — RNBD | LUCG no está obligada (D-14); default adoptado, por confirmar con el contador | datos-personales.md | contador | abierto |
| PR-10 — Ley 2466/2025, plataformas digitales de reparto (revisar en 2.1 y 6.4) | No aplica mientras no se reglamente; default propuesto, validar con abogado | pago-repartidores.md | abogado | abierto |
| PR-11 — Contrato realidad | La plataforma no codifica subordinación; default propuesto, validar con abogado | pago-repartidores.md | abogado | abierto |
| PR-13, PR-14, PR-17 — Licencia, revisión técnico-mecánica y documentos del repartidor | Valores de las obligaciones; default propuesto, validar con abogado | pago-repartidores.md | abogado | abierto |
| PR-01, PR-05, PR-06, PR-07, PR-08, PR-09, PR-12, CT-01, CT-04, CT-05, CT-07 — Vinculación, contenido del documento soporte, retención, PILA, IBC, ARL y conservación | Contratistas por entrega; el contador define retención en 6.4; default adoptado, por confirmar con el contador | pago-repartidores.md | contador | abierto |
| PR-02, PR-03, PR-04, CT-02, CT-03 — Documento soporte acumulado semanal frente a pago mensual y software contable | Acumulado semanal y exportable genérico; default adoptado, por confirmar con el contador | pago-repartidores.md | contador | abierto |
| PR-15, GL-08 — Plan Estratégico de Seguridad Vial | No lo hay; default adoptado, por confirmar con gerencia | pago-repartidores.md | gerencia | abierto |
| PR-16, GL-09 — Periodicidad de pago, anticipos y descuentos | Mensual, sin anticipos, descuentos aprobados por gerencia (D-21); default adoptado, por confirmar con gerencia | pago-repartidores.md | gerencia | abierto |
| Textos legales (aviso de privacidad, política de tratamiento, términos) sin validación jurídica antes de publicar en 3.2, 5.2, 5.5 y 5.6 | Estado «Borrador — validar con abogado» obligatorio | docs/legal/textos | abogado | abierto |

## Respuestas adoptadas por pregunta

| ID | archivo que decide | resultado |
|---|---|---|
| GL-01 | habilitacion-postal.md | default adoptado, por confirmar con gerencia |
| GL-02 | habilitacion-postal.md | default adoptado, por confirmar con gerencia |
| GL-03 | habilitacion-postal.md | default adoptado, por confirmar con gerencia |
| GL-04 | polizas-y-siniestros.md | default adoptado, por confirmar con gerencia |
| GL-05 | habilitacion-postal.md | default adoptado, por confirmar con gerencia |
| GL-06 | datos-personales.md | default adoptado, por confirmar con gerencia |
| GL-07 | datos-personales.md | default adoptado, por confirmar con gerencia |
| GL-08 | pago-repartidores.md | default adoptado, por confirmar con gerencia |
| GL-09 | pago-repartidores.md | default adoptado, por confirmar con gerencia |
| CT-01 | pago-repartidores.md | default adoptado, por confirmar con el contador |
| CT-02 | pago-repartidores.md | default adoptado, por confirmar con el contador |
| CT-03 | pago-repartidores.md | default adoptado, por confirmar con el contador |
| CT-04 | pago-repartidores.md | default adoptado, por confirmar con el contador |
| CT-05 | pago-repartidores.md | default adoptado, por confirmar con el contador |
| CT-06 | datos-personales.md | default adoptado, por confirmar con el contador |
| CT-07 | pago-repartidores.md | default adoptado, por confirmar con el contador |
