# Catálogos del dominio (borrador para firma)

Los catálogos tienen códigos estables y descripciones editables (regla 8): el código no cambia nunca; el nombre, el alias y la categoría los ajusta LUCG sin tocar el código.

La columna `categoría` de las causas y las columnas `alias` de causas y receptores existen desde la migración 0004 (ver `especificacion-migracion-1.1.md`). Los catálogos llegan a cualquier base por la migración de datos idempotente 0005 (`supabase/migrations/*_0005_catalogos.sql`, ADR-010), no por el seed: los códigos de este documento son los de esa migración y el verificador del dominio exige que coincidan. Un cambio de catálogo es una migración nueva.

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
| AUSENTE | Destinatario ausente | No entregado | DESTINATARIO | No reclamado |
| NO_CONTACTABLE | No contactable | No entregado | DESTINATARIO | Apagado |
| RECHAZADO | Rechazado | No entregado | DESTINATARIO | Rehusado |
| DIRECCION_INCORRECTA | Dirección incorrecta | Debido al remitente (informe: «Debido al cliente») | REMITENTE | Dirección errada, Desconocido, No reside |
| ZONA_RIESGO | Zona peligrosa | Reprogramado | EXTERNO | — |
| CLIMA | Condiciones naturales | Reprogramado | EXTERNO | — |
| DANO | Bulto dañado | Novedad | LUCG | — |
| REPROGRAMADO_DESTINATARIO | Reprogramado por el destinatario | Reprogramado | DESTINATARIO | — |
| OTRO | Otras novedades | Novedad | OTRO | Otros |
| RECEPTOR_NO_AUTORIZADO | Solo estaba un tercero sin autorización | No entregado | DESTINATARIO | — |
| RECAUDO_INCOMPLETO | No pagó el valor completo | No entregado | DESTINATARIO | — |

Notas:

- `RECEPTOR_NO_AUTORIZADO` (cierra 3.3 D-12) y `RECAUDO_INCOMPLETO` (cierra 3.3 D-14) llegan con la migración 0025. La evidencia que exige cada causa (`exige_foto`, `exige_nota`) está en ADR-033 §5; `RECAUDO_INCOMPLETO` no cobra nada y el recaudo sigue PENDIENTE.

- «Apagado» es alias de `NO_CONTACTABLE`: el informe lista «No contactable / Apagado» como una sola razón.
- Los motivos de devolución de la CRC (Desconocido, Rehusado, No reside, No reclamado, Dirección errada, Otros) son alias, sin estados nuevos (HP-07). Mapa adoptado por el desarrollador en nombre de LUCG (A2), base de los reportes CRC de 3.3: Rehusado → `RECHAZADO`; Dirección errada, Desconocido y No reside → `DIRECCION_INCORRECTA`; No reclamado → `AUSENTE`; Otros → `OTRO`.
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

### motivos_bloqueo

Por qué un envío queda retenido en bodega; lo libera el coordinador (B-04).

Nota: valores iniciales adoptados; los confirma bodega «por confirmar: bodega». Los códigos son estables; un motivo nuevo es una migración nueva.

| código | nombre |
|---|---|
| RETENIDO_POR_CUENTA | Retenido por solicitud de la cuenta |
| DANO_EN_REVISION | Bulto dañado en revisión |
| DATOS_INCOMPLETOS | Datos incompletos |
| DIRECCION_EN_VERIFICACION | Dirección en verificación |
| OTRO | Otro motivo |
| NO_UBICADO | No ubicado en conteo |

Nota: NO_UBICADO se agrega en la 0020 (fase 2.5, D-10, ADR-028); se usa solo desde el reporte de un conteo cerrado.

### motivos_devolucion

Por qué se devuelve un envío sin intento fallido; con intento fallido el motivo sale de la causa (ADR-035 §2).

Nota: valores adoptados «por confirmar: coordinación»; se agregan en la 0029; ante la CRC son «Otros». Solo OTRO exige observación.

| código | nombre |
|---|---|
| SOLICITADO_POR_CUENTA | Solicitado por la cuenta |
| DANADO | Bulto dañado |
| FUERA_COBERTURA | Fuera de cobertura |
| OTRO | Otro motivo |

### servicios

Servicio que LUCG presta por un envío y que la tarifa de la cuenta cobra (ADR-040, D-04).

Nota: se agrega en la 0034 con un solo código; recogidas y envíos salientes agregan los suyos en sus fases. El código es estable y el nombre, editable por migración.

| código | nombre |
|---|---|
| ULTIMA_MILLA | Última milla |

### roles

Roles de usuario con su ámbito (ADR-020). Un usuario interno (`lucg`) solo recibe roles de ámbito `lucg`; uno de cuenta solo roles de ámbito `cuenta`. Los códigos son estables (los valida un trigger en `app.usuarios`); un rol nuevo es una migración nueva.

| código | nombre | ámbito |
|---|---|---|
| superadministrador | Superadministrador | lucg |
| coordinador | Coordinador | lucg |
| bodega | Bodega | lucg |
| repartidor | Repartidor | lucg |
| administrador | Administrador de cuenta | cuenta |
| operador | Operador | cuenta |
| consulta | Consulta | cuenta |

### vinculaciones

Tipo de vinculación del repartidor con LUCG (D-21, migración 0013; FK desde `app.repartidores.vinculacion`). Los códigos son estables; uno nuevo es una migración nueva.

| código | nombre |
|---|---|
| POR_ENTREGA | Por entrega |
| NOMINA | Nómina |
| MIXTO | Mixto |

### tipos_documento_repartidor

Documentos que se llevan por repartidor (D-21, migración 0013). `vence` indica si el documento tiene fecha de vencimiento; el aviso `POR_VENCER` se calcula con el parámetro `documentos_aviso_dias` (30 días). Los códigos son estables.

| código | nombre | vence |
|---|---|---|
| LICENCIA | Licencia de conducción | sí |
| CONTRATO | Contrato | no |
| PILA | Planilla PILA | sí |
| ARL | Afiliación a ARL | sí |

### bodegas

Bodegas de LUCG donde un bulto queda en custodia (D-11, migración 0014). El código es estable y el nombre editable; a lo sumo una bodega es la principal (índice único parcial). El catálogo cambia por migración (ADR-010): la API solo lo lee. Por ahora no lleva dirección y el municipio es opcional. Más bodegas se agregan cuando LUCG las tenga (idea diferida; sin traslados entre bodegas en esta fase). El código de la aplicación busca la principal por `principal`, nunca por id.

| código | nombre | principal |
|---|---|---|
| APARTADO | Bodega principal Apartadó | sí |

### tipos_vehiculo

Tipos de vehículo de la operación de LUCG (D-14, migración 0021, ADR-029; FK desde `app.vehiculos.tipo`). Lista inicial (supuesto A4 de ADR-029): un tipo nuevo es una migración nueva. Los códigos son estables y el nombre editable.

| código | nombre |
|---|---|
| MOTO | Motocicleta |
| CARRO | Automóvil |
| CAMIONETA | Camioneta |
| FURGON | Furgón |

### categorias_licencia

Categorías de la licencia de conducción (D-16, migración 0021, ADR-029; FK desde `app.vehiculos.categoria_licencia_requerida`). `incluye` lista las categorías que cada una habilita, incluida ella misma; la API comprueba que la categoría de la licencia del repartidor incluya la requerida por el vehículo en la fecha de la hoja. Es requisito legal (PS-06, PR-13), no sanción por desempeño (PR-11).

Nota: supuesto A1 de ADR-029. A2 incluye A1 (verificado, fuente secundaria); B1 ⊂ B2 ⊂ B3; C1 incluye B1, C2 incluye B2 y C3 incluye B3 (y cada C incluye las C menores). **Validar con abogado (PR-13)** las jerarquías de B y C. La columna `incluye` se corrige por migración.

| código | nombre | incluye |
|---|---|---|
| A1 | Motocicletas hasta 125 c.c. | A1 |
| A2 | Motocicletas de más de 125 c.c. | A2, A1 |
| B1 | Automóviles y camionetas (particular) | B1 |
| B2 | Camiones rígidos y busetas (particular) | B2, B1 |
| B3 | Vehículos articulados (particular) | B3, B2, B1 |
| C1 | Automóviles y camionetas (servicio público) | C1, B1 |
| C2 | Camiones rígidos y busetas (servicio público) | C2, C1, B2, B1 |
| C3 | Vehículos articulados (servicio público) | C3, C2, C1, B3, B2, B1 |

## Repartidores, equivalencias y tarifas

Sin nombres ni montos (D-22): los nombres reales y las tarifas viven en la carpeta privada de LUCG y se cargan en 1.4 y 1.5 desde la consola.

**Tarifa del repartidor (D-20).** Se define por repartidor, con fecha de inicio de vigencia y variación opcional por municipio. Si todos cobran igual, basta un solo valor. Hoy `app.repartidores.tarifa_por_entrega` es una columna; la migración de 1.1 propone la tabla `tarifas_repartidor` (repartidor, municipio opcional, valor, inicio de vigencia) para conservar el historial. Pregunta abierta: ¿la tarifa cambia por cuenta (IMILE frente a otras)? «por confirmar: liquidación».

**Equivalencias DA ↔ repartidor (D-21).** IMILE identifica al repartidor con el campo `DA`. El nombre se normaliza (trim, minúsculas, sin acentos, espacios simples) y se busca en `equivalencias_repartidor`. Sin equivalencia, se sugiere el repartidor más cercano por distancia de edición y la equivalencia queda «pendiente de confirmar» hasta que una persona la confirme. La semilla inicial sale de los Excel reales y la confirma coordinación «por confirmar: coordinación».
