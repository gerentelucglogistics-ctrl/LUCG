---
name: imile-conector
description: Estructura de los archivos Excel de IMILE (llegada y entregas), reglas de cruce, equivalencias de repartidores y controles de calidad. Cárgala antes de tocar apps/api/app/modules/conectores/imile.
---

# Conector IMILE

## Archivos
**Llegada** (hoja `sheet1`, 31 columnas). Columnas usadas:
`Scan Time` (hora de recepción, America/Bogota), `Waybill Number` (guía IMILE = referencia externa principal),
`UUID` (lote de llegada), `Client Code`/`Client Name` (cliente final: TEMU, COLAT, Cainiao),
`Destination City` (municipio; alias en catálogo), `Consignee ZipCode`, `Operator` (quién escaneó en LUCG).
Detección: cabecera contiene `Waybill Number` y `Scan Type`.

**Entregas** (hoja `sheet1`, 32 columnas; el archivo del mes y el del día tienen la misma estructura). Columnas usadas:
`Waybill No.`, `Order No.`, `Delivered time`, `DA` (repartidor, texto libre con espacios), `Recipient City`,
`Consignee`, `Signer Name`, `Signer Relationship` (valores observados: En persona, otros, Amigo, Padres, Hijo/Hija, Vecino, Concierge y vacío),
`Feedback coordinates`, `POD Shoot Coordinate` (`0.00000,0.00000` = ausente), `Data source` (REDeliveryApp | Web),
`Operate Device`, `Offline Delivered time`, `POD Source`.
Detección: cabecera contiene `Waybill No.` y `Delivered time`. Llegada y entregas usan ambas la hoja `sheet1`: se
distinguen solo por cabecera. Otras columnas reales de entregas: `Scan time`, `Scan Type`, `Bag No.`, `Pallet No.`,
`DA Type`, `Operator`, `Delivered Remark`, `Certificate Type`, `Certificate Id` (observaciones y documento: sensibles,
el anonimizador las vacía). La llegada trae además `Data Source` (S mayúscula; no es el `Data source` de entregas),
`Bag Number`, `Device Code`, `Label Code`, `Warning Reason`, `Operation Instruction`.

## Reglas de importación
1. Guardar el archivo original en Storage `importaciones/imile/{fecha}/{sha256}.xlsx` antes de procesar.
2. Idempotencia por fila: hash(tipo, waybill, hora). Reimportar = no-op contado como "repetida".
3. Llegada: crear envío si no existe (cuenta IMILE, ref tipo `guia_aliado`), evento `IMILE_LLEGADA`,
   estado RECIBIDO_BODEGA, `fecha_limite = llegada + plazo del contrato`. Evento IMILE_LLEGADA con la bodega
   principal en `ubicacion_id` (desde 2.2, D-15; leída una vez por importación de `app.bodegas` con `principal and
   activo`; sin ella la importación queda FALLIDA `SIN_BODEGA_PRINCIPAL`); los eventos anteriores sin bodega se
   presentan como la principal (no se editan, regla 2).
4. Entrega: si el envío no existe, crearlo con marca `sin_llegada_registrada`; evento `IMILE_ENTREGA` con todo
   el payload; estado ENTREGADO; tras la importación, por job (fase 1.4, D-03): `CARGO_GENERADO` al repartidor
   solo si la equivalencia está confirmada con repartidor y hay tarifa vigente en la fecha de Bogotá; sin tarifa
   no hay cargo.
5. Nombres de `DA`: normalizar (trim, minúsculas, sin acentos, espacios simples) y buscar en `equivalencias_repartidor`;
   sin equivalencia → sugerir por distancia de edición y dejar "pendiente de confirmar".
6. Municipios: normalizar y resolver por alias; desconocido → fila válida pero marcada `fuera_cobertura`.
7. Nunca borrar ni modificar eventos importados; una corrección es un evento `CORRECCION`.

## Controles de calidad (hallazgos en `app.hallazgos_calidad`, umbral configurable por cuenta)
WEB_SIN_APP, SIN_COORDENADAS, MISMO_PUNTO (>5/día mismo repartidor dentro de un radio de 20 m), RAFAGA (<60 s entre
entregas del mismo repartidor), RECEPTOR_OTROS_SIN_NOMBRE, FUERA_HORARIO (<06:00 o >21:00 en Bogotá),
OFFLINE_TARDIO (>6 h), MUNICIPIO_DISTINTO (entrega vs destino de llegada).
- Los hallazgos se guardan en `app.hallazgos_calidad`, tabla derivada y recalculable por (cuenta, día de Bogotá)
  (ADR-015). Nunca son eventos ni `envios.marcas`.
- Los umbrales viven en `contratos.reglas.controles_calidad` (`{CODIGO: {activo, ...umbral}}`); lo que falte toma los
  valores por defecto de D-12 (los de arriba) y el radio de 20 m de MISMO_PUNTO.
- La definición fina de cada control está en `docs/dominio/reglas-imile.md`; el código, en `conectores/imile/calidad.py`.
- Se recalculan tras cada importación, cada 15 min con la tarea periódica `revisar_calidad` o a mano con
  `just recalcular-calidad <cuenta>`.

## Pruebas
Fixtures anonimizadas en `apps/api/tests/fixtures/imile/` (llegada.xlsx, entregas_mes.xlsx, entregas_dia.xlsx).
Cada regla tiene un caso. Reimportar un fixture dos veces no cambia conteos.
