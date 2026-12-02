# Catálogos del dominio (borrador para firma)

Los catálogos tienen códigos estables y descripciones editables (regla 8): el código no cambia nunca; el nombre, el alias y la categoría los ajusta LUCG sin tocar el código.

La columna `categoría` de las causas y las columnas `alias` de causas y receptores **no existen aún** en la base. Se agregan en la migración de 1.1 (ver `especificacion-migracion-1.1.md`) y por eso el seed de 0.2 no las usa. Los códigos de este documento son los mismos de `supabase/seed.sql`; el verificador de la fase exige que coincidan.

Marca de pendientes: `«por confirmar: gerencia|bodega|coordinación|liquidación»`. Cada una se lista en `riesgos-abiertos.md`.

### municipios

Los 9 municipios de cobertura. Un municipio desconocido en un archivo IMILE marca la fila como `fuera_cobertura` (regla 6 de la skill del conector).

| código | nombre | alias |
|---|---|---|
| 05045 | Apartadó | APARTADO |
| 05147 | Carepa | CAREPA |
| 05172 | Chigorodó | CHIGORODO |
| 05480 | Mutatá | MUTATA |
| 05490 | Necoclí | NECOCLI |
| 05665 | San Pedro de Urabá | SAN PEDRO DE URABA |
| 05659 | San Juan de Urabá | SAN JUAN DE URABA |
| 05051 | Arboletes | ARBOLETES |
| 05837 | Turbo | TURBO |

### zonas

Arranque con una zona por municipio (D-19), con el código estable que siembra el plan 04. La guía de bodega pregunta cómo subdividen hoy (barrios, rutas); las subzonas se cargan al catálogo cuando LUCG las defina, sin código nuevo en el sistema «por confirmar: bodega».

| código | municipio | nombre |
|---|---|---|
| APARTADO | 05045 | Apartadó |
| CAREPA | 05147 | Carepa |
| CHIGORODO | 05172 | Chigorodó |
| MUTATA | 05480 | Mutatá |
| NECOCLI | 05490 | Necoclí |
| SAN_PEDRO_DE_URABA | 05665 | San Pedro de Urabá |
| SAN_JUAN_DE_URABA | 05659 | San Juan de Urabá |
| ARBOLETES | 05051 | Arboletes |
| TURBO | 05837 | Turbo |

### causas_novedad

`categoría` es la del informe y sirve para pantalla; `origen` es la imputabilidad (DESTINATARIO, REMITENTE, EXTERNO, LUCG, OTRO) y sirve para reportes y para discutir multas (D-17, D-18).

| código | nombre | categoría | origen | alias |
|---|---|---|---|---|
| AUSENTE | Destinatario ausente | No entregado | DESTINATARIO | — |
| NO_CONTACTABLE | No contactable | No entregado | DESTINATARIO | Apagado |
| RECHAZADO | Rechazado | No entregado | DESTINATARIO | — |
| DIRECCION_INCORRECTA | Dirección incorrecta | Debido al remitente (informe: «Debido al cliente») | REMITENTE | — |
| ZONA_RIESGO | Zona peligrosa | Reprogramado | EXTERNO | — |
| CLIMA | Condiciones naturales | Reprogramado | EXTERNO | — |
| DANO | Bulto dañado | Novedad | LUCG | — |
| REPROGRAMADO_DESTINATARIO | Reprogramado por el destinatario | Reprogramado | DESTINATARIO | — |
| OTRO | Otras novedades | Novedad | OTRO | — |

Notas:

- «Apagado» es alias de `NO_CONTACTABLE`: el informe lista «No contactable / Apagado» como una sola razón.
- «Debido al cliente» del informe se propone como «Debido al remitente», porque el glosario no admite «cliente» a secas «por confirmar: gerencia».
- El informe escribe «No Entregado» y «No entregado»: se normaliza a «No entregado».
- `DANO` arranca con origen LUCG «por confirmar: bodega»: el bulto también puede llegar dañado desde el aliado. Default adoptado (B-05): el evento lleva el origen real (aliado, LUCG o tercero) y se decide caso a caso; con los orígenes actuales, aliado y tercero se registran como EXTERNO u OTRO.
- El nombre del informe «Paquete dañado» se firma como «Bulto dañado».

### tipos_receptor

Quién recibe el envío. El alias propuesto es el valor de `Signer Relationship` que usa IMILE; se valida con los valores reales de los Excel en el plan 08.

| código | nombre | alias |
|---|---|---|
| DESTINATARIO | Destinatario | En persona |
| FAMILIAR | Familiar | — |
| HIJO | Hijo o hija | Hijo/Hija |
| PADRE | Padre o madre | Padres |
| AMIGO | Amigo | Amigo |
| AUTORIZADO | Persona autorizada | — |
| PORTERIA | Portería | Concierge |
| VECINO | Vecino | Vecino |
| TIENDA | Tienda o establecimiento autorizado | — |
| OTRO | Otro receptor | otros |

### conceptos_cargo

Cada cargo tiene sentido COBRO (LUCG cobra) o PAGO (LUCG paga o asume). Los nombres «Paquete entregado» y «Paquete perdido» del seed actual se corrigen a «Envío entregado» y «Envío perdido» (término prohibido por el glosario).

Defaults adoptados (L-04 a L-06): `INTENTO` existe en el catálogo pero el intento fallido no se paga al repartidor (tarifa cero); `DESCUENTO_FALTANTE` se aplica solo si gerencia lo aprueba caso a caso; `MULTA_RETRASO` y `PERDIDO` se registran como conceptos, sin reparto automático «por confirmar: liquidación».

| código | nombre | sentido |
|---|---|---|
| ENTREGA | Envío entregado | COBRO |
| INTENTO | Intento fallido | COBRO |
| DEVOLUCION | Devolución gestionada | COBRO |
| MULTA_RETRASO | Multa por retraso | PAGO |
| PERDIDO | Envío perdido | PAGO |
| PAGO_ENTREGA | Pago al repartidor por entrega | PAGO |
| DESCUENTO_FALTANTE | Descuento por faltante | COBRO |

## Repartidores, equivalencias y tarifas

Sin nombres ni montos (D-22): los nombres reales y las tarifas viven en la carpeta privada de LUCG y se cargan en 1.4 y 1.5 desde la consola.

**Tarifa del repartidor (D-20).** Se define por repartidor, con fecha de inicio de vigencia y variación opcional por municipio. Si todos cobran igual, basta un solo valor. Hoy `app.repartidores.tarifa_por_entrega` es una columna; la migración de 1.1 propone la tabla `tarifas_repartidor` (repartidor, municipio opcional, valor, inicio de vigencia) para conservar el historial. Pregunta abierta: ¿la tarifa cambia por cuenta (IMILE frente a otras)? «por confirmar: liquidación».

**Equivalencias DA ↔ repartidor (D-21).** IMILE identifica al repartidor con el campo `DA`. El nombre se normaliza (trim, minúsculas, sin acentos, espacios simples) y se busca en `equivalencias_repartidor`. Sin equivalencia, se sugiere el repartidor más cercano por distancia de edición y la equivalencia queda «pendiente de confirmar» hasta que una persona la confirme. La semilla inicial sale de los Excel reales y la confirma coordinación «por confirmar: coordinación».
