# Pago a repartidores

Este documento fija cómo se vincula, se liquida y se documenta el pago a los repartidores de LUCG LOGISTICS. Cumple D-17
a D-21 y atiende los requisitos R72 (vinculación y liquidación), R71 (exportable para el contador) y R34 (vehículos y
documentos con vencimiento). No es asesoría jurídica ni contable: lo legal queda «validar con abogado» (D-02) y lo
contable «por confirmar: contador» (D-01). Las reglas tributarias se describen como reglas; las tarifas, las bases de
retención y el concepto aplicable los confirma el contador en la fase 6.4 (no se copian cifras como hecho). No contiene
montos, datos de repartidores ni contratos (D-22 de 0.2); las cifras normativas se expresan en UVT, SMLMV o porcentaje
de IBC.

## Default de LUCG

- Los repartidores son contratistas independientes pagados por entrega (D-17). Es el valor que ya trae la migración
  0001: `repartidores.vinculacion` con default `POR_ENTREGA`.
- La fase 1.4 calcula el valor bruto por repartidor y periodo y genera el exportable para el contador (D-18). La
  retención en la fuente, el ICA y el documento soporte electrónico no se construyen en 1.4: se construyen en 6.4 con las
  reglas de este documento.
- Periodo mensual con cierre el último día del mes, sin anticipos en 1.4, y descuentos solo con aprobación de gerencia
  (D-21 y L-05 de 0.2). Los conceptos de cargo ya existen: INTENTO, DESCUENTO_FALTANTE, MULTA_RETRASO y PERDIDO
  (L-04 a L-06 de 0.2); las tarifas del repartidor tienen vigencia (`tarifas_repartidor`, D-20 de 0.2).
- El formato del exportable depende del software del contador (D-19); mientras no se sepa, es CSV o XLSX genérico con
  las columnas documentadas abajo.

## Obligaciones

| id | obligación | norma y artículo | aplica a LUCG | fase | default | estado |
|----|------------|------------------|---------------|------|---------|--------|
| PR-01 | Vinculación de los repartidores: la realidad de la relación prima sobre el nombre del contrato | Ley 2466/2025 art. 25 [F5] | ambas | 1.4, 2.1, 6.4 | Contratista independiente pagado por entrega; nómina y mixto como variantes (CT-01) | por confirmar: contador |
| PR-02 | Documento soporte en adquisiciones a no obligados a facturar: por operación o acumulado semanal por proveedor | Res. DIAN 000227/2025 art. 1.5.2.2.1 [F1]; ET art. 771-2 [F1] | ambas | 1.4, 6.4 | El exportable lleva la fecha de la entrega y la semana ISO de cada fila (CT-03) | por confirmar: contador |
| PR-03 | Transmisión del documento soporte en el momento de la operación o, a más tardar, el último día hábil de la semana de las operaciones acumuladas | Res. DIAN 000227/2025 art. 1.5.2.3.4 par. [F1] | ambas | 6.4 | Corte semanal de documentos soporte aunque el pago sea mensual | por confirmar: contador |
| PR-04 | El documento soporte es electrónico si LUCG es facturador electrónico o contribuyente obligado; si no, se emite en físico | Res. DIAN 000227/2025 arts. 1.5.2.2.2 y 1.5.2.6.1 [F1] | ambas | 6.4 | Se decide con el contador según la situación de LUCG | por confirmar: contador |
| PR-05 | Contenido del documento soporte en 10 ítems: denominación, fecha de generación, nombre y NIT del vendedor y del adquirente, numeración autorizada, descripción, valor total, firma, formato DIAN y CUDS | Res. DIAN 000227/2025 art. 1.5.2.2.3 [F1] | ambas | 1.4, 6.4 | El exportable trae los datos que alimentan esos ítems | por confirmar: contador |
| PR-06 | Concepto de retención en la fuente aplicable al pago a un repartidor con moto propia pagado por entrega | ET art. 383 par. 2 [F2]; DUR 1625/2016 art. 1.2.4.4.14 [F13]; Dec. 572/2025 con historia de suspensión en 2026 NO VERIFICADA [F13] | ambas | 6.4 | Sin retención calculada en 1.4; el contador define el concepto y la base (CT-04) | por confirmar: contador |
| PR-07 | Verificación de afiliación y pago de aportes del contratista como requisito para deducir el costo | ET art. 108 par. 2, texto NO VERIFICADO [F3]; doctrina DIAN oficio 25395/2017 [F3] | ambas | 2.1, 6.4 | PILA verificada por periodo como documento del repartidor con vencimiento (CT-05) | por confirmar: contador |
| PR-08 | IBC del contratista de prestación de servicios: 40 % del valor mensualizado, con mínimo de 1 SMLMV y máximo de 25 SMLMV | Ley 2277/2022 art. 89, norma exacta NO VERIFICADA [F12] | ambas | 6.4 | La base de aportes la verifica el contador; la plataforma solo entrega el valor mensualizado | por confirmar: contador |
| PR-09 | Afiliación a ARL del contratista y clase de riesgo del repartidor en moto | Dec. 723/2013 [F4]; clase de riesgo NO VERIFICADA | ambas | 2.1, 6.4 | ARL como requisito del repartidor; la clase la confirma la ARL (CT-07) | por confirmar: contador |
| PR-10 | Régimen de plataformas digitales de reparto: si aplicara, la plataforma paga 60 % de salud y pensión y 100 % de la ARL del independiente con IBC del 40 %; rige 12 meses después de su reglamentación; reglamentación NO VERIFICADA | Ley 2466/2025 arts. 24 a 30 y art. 67 [F5] | ambas | 2.1, 6.4 | No aplica: los repartidores no reciben pedidos de usuarios por la aplicación | validar con abogado |
| PR-11 | Contrato realidad: la plataforma no codifica subordinación (turnos, exclusividad, sanciones automáticas, bloqueo por desempeño) | Ley 2466/2025 art. 25 [F5] | ambas | 1.4, 2.1, 3.1, 3.2 | Se cumple la sección «Qué no debe hacer la plataforma con contratistas» | validar con abogado |
| PR-12 | Conservación de los soportes de liquidación y de pago durante 10 años | CCo art. 60 [F7]; Ley 962/2005 arts. 28 y 46 [F8]; ET art. 632 [F1]; Res. DIAN 000227/2025 art. 1.5.2.7.2 [F1] | ambas | futura | Código `SOPORTES_LIQUIDACION` de la retención de `docs/legal/datos-personales.md` | por confirmar: contador |
| PR-13 | Licencia de conducción con categoría A1 o A2 según la cilindrada y vigencia | Ley 769/2002 arts. 20 y 22 [F6]; Res. MinTransporte 1500/2005 [F11] | ambas | 2.1 | Documento `LICENCIA` con número, categoría y vencimiento | validar con abogado |
| PR-14 | Revisión técnico-mecánica de las motos: la primera a los 2 años de la matrícula y luego anual | Ley 769/2002 arts. 51 y 52 [F6] | ambas | 3.1 | `vehiculos.rtm_vence` obligatorio para asignar rutas | validar con abogado |
| PR-15 | Plan Estratégico de Seguridad Vial para quien contrate o administre conductores | Ley 1503/2011 y Ley 2050/2020, vía [F10]; Res. MinTransporte 40595/2022 [F10], fuente secundaria | ambas | 3.1 | Sin PESV hasta que gerencia confirme si aplica (GL-08) | por confirmar: gerencia |
| PR-16 | Periodicidad del pago, anticipos y descuentos | Ley 2466/2025 art. 25 [F5]; Res. DIAN 000227/2025 art. 1.5.2.2.1 para el corte semanal [F1] | ambas | 1.4 | Periodo mensual, sin anticipos, descuentos con aprobación de gerencia (GL-09, D-21) | por confirmar: gerencia |
| PR-17 | Documentos del repartidor con vencimiento: contrato firmado, PILA por periodo, licencia y autorización de datos | DUR 1074/2015 art. 2.2.2.25.2.5 [F9]; Ley 769/2002 art. 22 [F6] | ambas | 2.1 | Lista `documentos` del repartidor con tipo, número y vencimiento (D-20) | validar con abogado |

## Variantes de vinculación (D-17)

La modalidad vive en `repartidores.vinculacion`. Los nombres son propuestos y los fijan 2.1 y 6.4: `POR_ENTREGA`
(default, ya existe), `NOMINA` y `MIXTO`.

| modalidad | quién paga aportes | soporte del pago | qué cambia en la plataforma |
|-----------|--------------------|------------------|-----------------------------|
| `POR_ENTREGA` (default) | El contratista paga sobre su IBC; LUCG verifica la afiliación y el pago (PR-07) y la ARL según la clase de riesgo | Documento soporte semanal o por operación si el contratista no factura (PR-02) | 1.4 entrega valor bruto por repartidor, periodo y semana ISO; 2.1 verifica la PILA por periodo con vencimiento; sin turnos obligatorios |
| `NOMINA` | LUCG como empleador: salario, prestaciones y aportes | Nómina electrónica; su regulación dentro de la Res. DIAN 000227/2025 es NO VERIFICADA | 6.4: costo fijo del repartidor; el costo por envío es un indicador, no un pago |
| `MIXTO` (básico más variable) | LUCG como empleador | Nómina electrónica | El variable se liquida como salario; 1.4 sirve como insumo de cálculo, no como pago |

## Exportable de liquidación para el contador (D-18, D-19)

La fase 1.4 entrega, por cada periodo mensual cerrado, una fila por entrega liquidada. Así el contador puede agrupar por
repartidor y por semana para el documento soporte acumulado semanal (Pitfall 3) aunque el pago sea mensual: el
documento soporte se acumula como máximo por semana y por proveedor (Res. DIAN 000227/2025 art. 1.5.2.2.1 [F1]).

| columna | contenido |
|---------|-----------|
| `tipo_documento` | Tipo de documento del repartidor (el valor vive en la base, nunca en el repositorio) |
| `numero_documento` | Número de documento del repartidor |
| `repartidor` | Nombre del repartidor |
| `periodo` | Mes liquidado, formato AAAA-MM |
| `fecha_entrega` | Fecha de la entrega en America/Bogota (se guarda en UTC y se muestra en Bogotá, regla 7) |
| `semana_iso` | Semana ISO de la fecha de la entrega, para acumular el documento soporte por semana |
| `municipio` | Municipio de la entrega |
| `cantidad` | Cantidad liquidada en la fila |
| `valor_unitario` | Tarifa por entrega vigente en la fecha de la entrega (`tarifas_repartidor`) |
| `valor_bruto` | Cantidad por valor unitario, antes de descuentos |

Reglas del exportable:

- Cada fila lleva la fecha de la entrega y la semana ISO. Sin esas dos columnas el contador tendría que rehacer el corte
  por semana.
- Formato CSV o XLSX genérico hasta que el contador diga su software (CT-02, D-19). No lleva retención ni ICA: esos
  cálculos son de 6.4 (D-18).
- Los descuentos (DESCUENTO_FALTANTE, MULTA_RETRASO, PERDIDO) solo se aplican con aprobación de gerencia (D-21, L-05) y
  se muestran aparte del valor bruto.
- El exportable es un archivo que genera la API a demanda; no se versiona ningún archivo con datos reales.

## Requisitos del repartidor y del vehículo (D-20)

Se especifican ahora y se construyen después: se construyen con usuarios (2.1) y vehículos (3.1, R34); no van en 1.4.
Los elementos de `repartidores.documentos` (jsonb, ya existe) serían `{tipo, numero, vence}` con tipos `LICENCIA`,
`CONTRATO`, `PILA` y `AUTORIZACION_DATOS`; en vehículos, `vehiculos.soat_vence`, `vehiculos.rtm_vence` y
`vehiculos.categoria_licencia_requerida`. Los nombres definitivos los fijan 2.1 y 3.1.

| requisito | dato | vencimiento | fase | norma |
|-----------|------|-------------|------|-------|
| Licencia de conducción | Categoría (A1 hasta 125 c.c.; A2 por encima), número y vigencia | 10 años si tiene menos de 60 años; 5 años entre 60 y 80; 1 año por encima de 80, en servicio particular | 2.1 | Ley 769/2002 arts. 20 y 22 [F6]; Res. MinTransporte 1500/2005 [F11] |
| SOAT | Número, aseguradora y vigencia | Anual | 3.1 | Ley 769/2002 art. 42 [F6] |
| Revisión técnico-mecánica | Certificado y vigencia | Motos: primera a los 2 años de la matrícula y luego anual | 3.1 | Ley 769/2002 arts. 51 y 52 [F6] |
| Contrato firmado | Versión y fecha | Sin vencimiento | 2.1 | Ley 2466/2025 art. 25 [F5] |
| PILA al día | Periodo verificado | Mensual | 2.1 | ET art. 108 par. 2 [F3] |
| Autorización de datos | Versión del texto, fecha y hash | Por versión del texto | 2.1 | DUR 1074/2015 art. 2.2.2.25.2.5 [F9] |
| Plan Estratégico de Seguridad Vial | Si aplica a LUCG | Sin vencimiento | 3.1 | Res. MinTransporte 40595/2022 [F10] |

## Qué no debe hacer la plataforma con contratistas

Con la primacía de la realidad (Ley 2466/2025 art. 25 [F5]), lo que el software impone puede pesar más que lo que dice
el contrato. Por eso, y sin importar la modalidad:

- Sin turnos ni horarios obligatorios: el repartidor acepta o no las rutas que se le ofrecen.
- Sin sanciones ni descuentos automáticos: todo descuento requiere aprobación de gerencia (L-05 de 0.2).
- Sin bloqueo automático de cuentas por desempeño: cualquier suspensión la decide una persona.
- Sin exclusividad: nada en el sistema impide que el repartidor trabaje para otros.
- GPS solo durante la ruta (D-12); no se rastrea al repartidor fuera de ella.
- Los indicadores por repartidor (R53) son información operativa, no un instrumento de evaluación automática.

Cada fase que toque repartidores (1.4, 2.1, 3.x, 4.3) cita esta sección antes de definir sus reglas.

## Ley 2466/2025 y plataformas de reparto

- Los arts. 24 a 30 regulan las plataformas digitales de reparto: definiciones, modalidades dependiente o independiente,
  primacía de la realidad (art. 25), sin exclusividad, aportes a cargo de la plataforma para el independiente (60 % de
  salud y pensión, 100 % de la ARL, con IBC del 40 %, art. 27), control de la UGPP y transparencia de los sistemas
  automatizados con revisión humana (arts. 29 y 30). Rige 12 meses después de su reglamentación (art. 67); la
  reglamentación es NO VERIFICADA.
- Default de LUCG: no aplica, porque los repartidores no reciben pedidos de usuarios a través de una aplicación de
  LUCG: reciben los envíos que la operación asigna.
- Si aplicara: LUCG asumiría los aportes de la plataforma, y las reglas de transparencia y revisión humana limitarían las
  decisiones automáticas sobre repartidores. Se revisa en 2.1 y en 6.4 y queda «validar con abogado» (PR-10).

## Fuentes

- [F1] Res. DIAN 000227/2025 (documento soporte, conservación; compilación): https://normograma.dian.gov.co/dian/compilacion/docs/resolucion_dian_0227_2025.htm — consultado el 2026-12-03.
- [F2] Estatuto Tributario, art. 383 par. 2, texto de Cancillería, posiblemente desactualizado: https://cancilleria.gov.co/sites/default/files/Normograma/docs/estatuto_tributario_pr015.htm — consultado el 2026-12-03.
- [F3] Oficio DIAN 25395/2017 (doctrina sobre el art. 108 del Estatuto Tributario): https://normograma.dian.gov.co/dian/compilacion/docs/oficio_dian_25395_2017.htm — consultado el 2026-12-03.
- [F4] Decreto 723/2013 (afiliación a ARL de contratistas; fuente secundaria): https://cancilleria.gov.co/sites/default/files/Normograma/docs/decreto_0723_2013.htm — consultado el 2026-12-03.
- [F5] Ley 2466/2025 (arts. 24 a 30 y 67): http://www.secretariasenado.gov.co/senado/basedoc/ley_2466_2025.html — consultado el 2026-12-03.
- [F6] Ley 769/2002 (arts. 20, 22, 42, 51 y 52): http://www.secretariasenado.gov.co/senado/basedoc/ley_0769_2002.html — consultado el 2026-12-03.
- [F7] Código de Comercio, art. 60: http://www.secretariasenado.gov.co/senado/basedoc/codigo_comercio_pr001.html — consultado el 2026-12-03.
- [F8] Ley 962/2005 (arts. 28 y 46): http://www.secretariasenado.gov.co/senado/basedoc/ley_0962_2005.html — consultado el 2026-12-03.
- [F9] DUR 1074/2015, cap. 25 (art. 2.2.2.25.2.5): https://cancilleria.gov.co/sites/default/files/Normograma/docs/decreto_1074_2015_pr025.htm — consultado el 2026-12-03.
- [F10] Res. MinTransporte 40595/2022 (PESV; fuente secundaria, cita también las Leyes 1503/2011 y 2050/2020): https://cancilleria.gov.co/normograma/compilacion/docs/resolucion_mintransporte_40595_2022.htm — consultado el 2026-12-03.
- [F11] Res. MinTransporte 1500/2005 (categorías de licencia A1 y A2; RUNT): https://runt.gov.co/sites/default/files/normas/Resoluci%C3%B3n%201500%20de%202005%20MT%20%28Cambia%20categor%C3%ADa%20LC%29.pdf — consultado el 2026-12-03.
- [F12] Heinsohn, IBC de independientes y Decreto 0379/2026 (fuente secundaria; sobre la Ley 2277/2022 art. 89): https://www.heinsohn.co/co/blog/decreto-0379-2026-ibc-trabajadores-independientes/ — consultado el 2026-12-03.
- [F13] ItsContable, retención 2026 y Decreto 572/2025 (fuente secundaria): https://www.itscontable.com/blog/suspension-del-decreto-572-de-2025-retencion-en-la-fuente/ — consultado el 2026-12-03.
