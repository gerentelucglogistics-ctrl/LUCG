# Marco legal y contable de LUCG

Estado del documento: Aprobado (fase 0.4), 2026-12-03. Las respuestas de gerencia y contador son defaults adoptados por el desarrollador en nombre de LUCG; siguen abiertos en [riesgos.md](riesgos.md). Los puntos legales siguen «validar con abogado».

Este directorio reúne lo que cada fase posterior debe cumplir en habilitación postal, datos personales, pólizas y siniestros, y pago a repartidores. Cada obligación trae su norma con fuente y fecha de consulta, un valor por defecto editable y la fase que la implementa. No es asesoría jurídica ni contable: LUCG no tiene abogado, así que lo legal lo investiga el agente y queda marcado para validación; lo contable lo confirma el contador. Esta fase no hace trámites (no solicita habilitaciones, no registra bases de datos ni contrata pólizas, PROJECT.md): solo documenta qué hay que hacer y cuándo.

## Índice

- [habilitacion-postal.md](habilitacion-postal.md): habilitación MinTIC, modalidad por contrato y obligaciones de un operador postal habilitado.
- [datos-personales.md](datos-personales.md): obligaciones de la Ley 1581, retención por tipo de dato y registro de bases de datos.
- [polizas-y-siniestros.md](polizas-y-siniestros.md): pólizas, valor declarado, datos de póliza y manejo del siniestro.
- [pago-repartidores.md](pago-repartidores.md): vinculación de repartidores, exportable tributario y requisitos del repartidor y del vehículo.
- [impacto-por-fase.md](impacto-por-fase.md): qué fase implementa cada obligación y en qué campo, regla o pantalla.
- [riesgos.md](riesgos.md): puntos abiertos con su valor por defecto, dónde viven y a quién corresponden.
- [preguntas/guia.md](preguntas/guia.md): guía para conducir las preguntas a gerencia y al contador.
- [preguntas/gerencia.md](preguntas/gerencia.md): cuestionario GL para gerencia.
- [preguntas/contador.md](preguntas/contador.md): cuestionario CT para el contador.
- [textos/politica-tratamiento.md](textos/politica-tratamiento.md): borrador de la política de tratamiento de datos.
- [textos/aviso-privacidad.md](textos/aviso-privacidad.md): borrador del aviso de privacidad corto.
- [textos/autorizacion-repartidor.md](textos/autorizacion-repartidor.md): borrador de la autorización de datos del repartidor.
- [textos/clausula-transmision.md](textos/clausula-transmision.md): borrador de la cláusula de transmisión y encargo con los aliados.
- [acta/acta.md](acta/acta.md): acta de aprobación de la fase 0.4.
- [acta/firma.md](acta/firma.md): hoja de firma del acta.

## Convenciones

- Toda marca de estado es una de estas tres, con comillas latinas y sin otra variante:
  - «validar con abogado»: punto legal investigado por el agente, sin validación jurídica.
  - «por confirmar: gerencia»: lo decide gerencia.
  - «por confirmar: contador»: lo decide el contador.
- Toda afirmación normativa lleva `[Fn]` con URL y fecha de consulta en la sección «## Fuentes» del mismo documento; lo no confirmado lleva NO VERIFICADO.
- Las reglas se expresan por contrato (`modalidad_legal`) y nunca por el nombre de un aliado: se dice «el operador aliado del contrato».
- Estas marcas solo viven en `docs/legal/`: el verificador de `docs/dominio/` rechaza áreas distintas de gerencia, bodega, coordinación y liquidación.
- Los textos de `textos/` son borradores con la línea de estado y los marcadores `[RAZÓN SOCIAL]` y `[VERSIÓN]`; no se publican sin validación.

## Política de datos (D-22)

Estos documentos son públicos en el repositorio. No contienen nombres de personas, teléfonos, documentos, correos ni montos en pesos. Los valores se nombran como parámetros (por ejemplo `pqr_plazo_habiles`) y las cifras normativas se expresan en UVT o SMLMV. Los marcadores de los textos van entre corchetes `[…]` y el verificador los ignora. Los datos reales (contratos, pólizas, nómina) viven en la carpeta privada de LUCG; el acta en PDF nunca se versiona y en el repositorio solo queda su hash.

## Trazabilidad de decisiones

| decisión | qué exige | archivo que la cumple |
|---|---|---|
| D-01 | Las preguntas contables y tributarias van al contador; no hay abogado | `docs/legal/preguntas/contador.md` |
| D-02 | Investigar la norma vigente, citar fuente con fecha y dejar «validar con abogado» | `docs/legal/habilitacion-postal.md`, `docs/legal/datos-personales.md`, `docs/legal/polizas-y-siniestros.md`, `docs/legal/pago-repartidores.md` |
| D-03 | Una carpeta con un documento por tema, índice, guía, impacto, textos y acta | `docs/legal/README.md` |
| D-04 | Cierre por PR de docs a dev con el hash del acta en la verificación | `.planning/phases/00.4-legal-y-contable/verificacion.md` |
| D-05 | Defaults adoptados y fila abierta con destinatario para lo sin respuesta | `docs/legal/riesgos.md` |
| D-06 | Habilitación MinTIC por averiguar; el servicio propio queda condicionado a ella | `docs/legal/habilitacion-postal.md`, `docs/legal/impacto-por-fase.md` |
| D-07 | La condición legal va por contrato (modalidad y operador responsable) | `docs/legal/habilitacion-postal.md`, `docs/legal/impacto-por-fase.md` |
| D-08 | Obligaciones de operador habilitado como requisito latente, cada una con su fase | `docs/legal/habilitacion-postal.md`, `docs/legal/impacto-por-fase.md` |
| D-09 | Pólizas por averiguar; sin póliza de mercancía por defecto | `docs/legal/polizas-y-siniestros.md` |
| D-10 | Datos de póliza especificados pero sin migrar hasta confirmar que existe una | `docs/legal/polizas-y-siniestros.md` |
| D-11 | Plazo de PQR del régimen postal de la CRC como parámetro editable | `docs/legal/habilitacion-postal.md`, `docs/dominio/especificacion-migracion-1.1.md` |
| D-12 | Redactar los cuatro textos legales | `docs/legal/textos/politica-tratamiento.md`, `docs/legal/textos/aviso-privacidad.md`, `docs/legal/textos/autorizacion-repartidor.md`, `docs/legal/textos/clausula-transmision.md` |
| D-13 | Plazo de retención por tipo de dato como parámetro; purga solo especificada | `docs/legal/datos-personales.md` |
| D-14 | RNBD solo sobre el umbral de activos en UVT; lo confirma el contador | `docs/legal/datos-personales.md` |
| D-15 | Cada texto se publica en la fase que le corresponde | `docs/legal/impacto-por-fase.md` |
| D-16 | Seguimiento público con el mínimo de datos y receptor enmascarado | `docs/legal/datos-personales.md` |
| D-17 | Repartidores contratistas por entrega por defecto; variantes nómina y mixto | `docs/legal/pago-repartidores.md` |
| D-18 | Valor bruto por repartidor y periodo con exportable; retenciones y documento soporte a 6.4 | `docs/legal/pago-repartidores.md` |
| D-19 | Software contable por averiguar; exportable genérico por defecto | `docs/legal/pago-repartidores.md` |
| D-20 | Requisitos del repartidor y del vehículo especificados ahora y construidos después | `docs/legal/pago-repartidores.md` |
| D-21 | Periodo mensual, sin anticipos y descuentos con aprobación de gerencia | `docs/legal/pago-repartidores.md` |
