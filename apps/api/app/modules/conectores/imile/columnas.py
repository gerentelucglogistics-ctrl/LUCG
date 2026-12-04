"""Columnas de los Excel IMILE y límites de lectura (skill imile-conector).

Las filas se leen por nombre de cabecera, nunca por posición: IMILE puede reordenar columnas.
"""

from enum import StrEnum


class TipoArchivo(StrEnum):
    """Tipo de archivo IMILE, detectado por su cabecera."""

    LLEGADA = "LLEGADA"
    ENTREGAS = "ENTREGAS"


# Detección: la cabecera contiene ambas columnas.
CABECERA_LLEGADA = frozenset({"Waybill Number", "Scan Type"})
CABECERA_ENTREGAS = frozenset({"Waybill No.", "Delivered time"})

# Llegada (hoja sheet1, 31 columnas).
LL_GUIA = "Waybill Number"
LL_HORA = "Scan Time"
LL_TIPO_ESCANEO = "Scan Type"
LL_LOTE = "UUID"
LL_CLIENTE_CODIGO = "Client Code"
LL_CLIENTE_NOMBRE = "Client Name"
LL_MUNICIPIO = "Destination City"
LL_CODIGO_POSTAL = "Consignee ZipCode"
LL_OPERADOR = "Operator"

# Entregas (hoja sheet1, 32 columnas; mismo formato para el archivo del día y el del mes).
EN_GUIA = "Waybill No."
EN_PEDIDO = "Order No."
EN_HORA = "Delivered time"
EN_DA = "DA"
EN_MUNICIPIO = "Recipient City"
EN_CONSIGNATARIO = "Consignee"
EN_FIRMANTE = "Signer Name"
EN_RELACION = "Signer Relationship"
EN_COORD_REPORTADAS = "Feedback coordinates"
EN_COORD_FOTO = "POD Shoot Coordinate"
EN_ORIGEN_DATOS = "Data source"
EN_DISPOSITIVO = "Operate Device"
EN_SIN_CONEXION = "Offline Delivered time"
EN_POD_ORIGEN = "POD Source"

ESCANEO_LLEGADA = "Llegar"
MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# Topes contra archivos maliciosos o fuera de escala (RESEARCH Pitfall 10).
MAX_BYTES = 10 * 1024 * 1024
MAX_DESCOMPRIMIDO = 100 * 1024 * 1024
MAX_ENTRADAS_ZIP = 200
MAX_FILAS = 20_000
