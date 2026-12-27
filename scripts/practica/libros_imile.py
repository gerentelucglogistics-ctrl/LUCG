"""Excel sintéticos de IMILE para la práctica y el ensayo (D-02, D-12 de 4.4). Solo datos ficticios.

Uso (desde apps/api, con `uv run python ../../scripts/practica/libros_imile.py`):
    --tipo llegada|entregas --dia AAAA-MM-DD --guias N --prefijo PRAC261210 --salida <libro.xlsx>
    --tipo entregas --filas <filas.csv> --salida <libro.xlsx>

`--guias` crea las guías `<prefijo>001` en adelante, todas del día dado. `--filas` lee un CSV con cabecera
`guia,hora` (hora de Bogotá `AAAA-MM-DD HH:MM:SS`) para escoger las guías y poner varios días en un mismo
archivo.

Las cabeceras son las reales de IMILE (skill imile-conector); las columnas sin uso quedan vacías. Cada fila
sale solo de su guía y su hora, y el libro no lleva la hora de generación: la misma entrada da los mismos
bytes, así la Idempotency-Key de la carga (sha256 del archivo y la cuenta) no cambia.
"""

import argparse
import csv
import hashlib
import io
import re
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.writer.excel import ExcelWriter

COLUMNAS_LLEGADA = (
    "Scan Time,Waybill Number,Bag Number,UUID,International Or Local,Weight(kg),Next Step,Scan Region Name,"
    "Scan State Name,City,Scan Station,Scan Station Code,Scan Type,Order Type,Client Code,Client Name,"
    "Consignee Province,Destination City,Consignee ZipCode,Delivery Station,Consignee Country,Route Code,"
    "Warning Reason,Operation Instruction,Operator,Data Source,Update Method,Arrival Type,Label Code,"
    "Device Code,Operator Type"
).split(",")
COLUMNAS_ENTREGAS = (
    "Scan time,Waybill No.,Order No.,Scan Type,Bag No.,Pallet No.,DA,DA Type,Delivered time,Order Type,"
    "Scan Region Name,Scan State Name,Recipient City,Scan Station Province/State,Scan Station City,"
    "Scan Station,Scan Station Code,Operator,Data source,Reason For Positional Deviation,"
    "Feedback coordinates,Consignee,"
    "Signer Name,Signer Relationship,Delivered Remark,Certificate Type,Certificate Id,Operate Device,"
    "Operate Device Is Main Device,Offline Delivered time,POD Source,POD Shoot Coordinate"
).split(",")

# Municipios de cobertura, tal como los escribe IMILE, con un punto del casco urbano.
MUNICIPIOS = (
    ("APARTADO", 7.8830, -76.6250),
    ("CAREPA", 7.7580, -76.6550),
    ("CHIGORODO", 7.6690, -76.6810),
    ("TURBO", 8.0930, -76.7280),
)
REPARTIDORES = ("Repartidor Uno", "Repartidor Dos", "Repartidor Tres", "Repartidor Cuatro")
FORMATO_HORA = "%Y-%m-%d %H:%M:%S"
FECHA_FIJA = datetime(2026, 1, 1)


def _numero(guia: str) -> int:
    """Número estable de una guía (sus dígitos finales); decide municipio, repartidor y punto."""
    digitos = re.search(r"\d+$", guia)
    return int(digitos.group()) if digitos else int(hashlib.sha256(guia.encode()).hexdigest()[:6], 16)


def _comunes(guia: str) -> tuple[int, str, float, float, str]:
    n = _numero(guia)
    municipio, lat, lng = MUNICIPIOS[n % len(MUNICIPIOS)]
    return n, municipio, lat, lng, f"Destinatario de prueba {n}"


def fila_llegada(guia: str, hora: datetime) -> dict[str, object]:
    _, municipio, _, _, _ = _comunes(guia)
    return {
        "Scan Time": hora.strftime(FORMATO_HORA),
        "Waybill Number": guia,
        "UUID": hashlib.sha256(guia.encode()).hexdigest()[:32].upper(),
        "Scan Type": "Llegar",
        "Client Code": "PRACTICA",
        "Client Name": "Cliente de prueba",
        "Destination City": municipio,
        "Operator": "Operador de prueba",
    }


def fila_entrega(guia: str, hora: datetime) -> dict[str, object]:
    n, municipio, lat, lng, nombre = _comunes(guia)
    # Unos 200 m entre puntos vecinos: la práctica no nace con hallazgos de MISMO_PUNTO.
    punto = f"{lat + (n % 20) * 0.002:.5f},{lng + (n // 20 % 20) * 0.002:.5f}"
    return {
        "Scan time": hora.strftime(FORMATO_HORA),
        "Waybill No.": guia,
        "Order No.": f"PEDIDO-{guia}",
        "DA": REPARTIDORES[n % len(REPARTIDORES)],
        "Delivered time": hora.strftime(FORMATO_HORA),
        "Recipient City": municipio,
        "Operator": "Operador de prueba",
        "Data source": "REDeliveryApp",
        "Feedback coordinates": punto,
        "Consignee": nombre,
        "Signer Name": nombre,
        "Signer Relationship": "En persona",
        "Operate Device": "telefono-de-prueba",
        "POD Source": "Álbum de fotos",
        "POD Shoot Coordinate": punto,
    }


TIPOS = {
    # columnas, fila, hora de la primera guía y separación entre una y otra
    "llegada": (COLUMNAS_LLEGADA, fila_llegada, timedelta(hours=5), timedelta(seconds=20)),
    "entregas": (COLUMNAS_ENTREGAS, fila_entrega, timedelta(hours=9), timedelta(minutes=7)),
}


def generar(tipo: str, filas: list[tuple[str, datetime]]) -> bytes:
    columnas, fila, _, _ = TIPOS[tipo]
    libro = Workbook()
    hoja = libro.active
    hoja.title = "sheet1"
    hoja.append(columnas)
    for guia, hora in filas:
        valores = fila(guia, hora)
        hoja.append([valores.get(c) for c in columnas])
    libro.properties.created = libro.properties.modified = FECHA_FIJA
    crudo = io.BytesIO()
    # ExcelWriter y no libro.save(): save() vuelve a poner la hora actual en `modified`.
    ExcelWriter(libro, zipfile.ZipFile(crudo, "w")).save()
    # openpyxl fecha cada parte del zip con la hora actual: se reescriben con una fija.
    salida = io.BytesIO()
    with zipfile.ZipFile(crudo) as origen, zipfile.ZipFile(salida, "w") as destino:
        for nombre in origen.namelist():
            parte = zipfile.ZipInfo(nombre, date_time=(1980, 1, 1, 0, 0, 0))
            destino.writestr(parte, origen.read(nombre), compress_type=zipfile.ZIP_DEFLATED)
    return salida.getvalue()


def filas_por_guias(tipo: str, dia: date, guias: int, prefijo: str) -> list[tuple[str, datetime]]:
    _, _, inicio, paso = TIPOS[tipo]
    primera = datetime.combine(dia, datetime.min.time()) + inicio
    return [(f"{prefijo}{n:03d}", primera + paso * (n - 1)) for n in range(1, guias + 1)]


def filas_de_csv(ruta: Path) -> list[tuple[str, datetime]]:
    with ruta.open(newline="", encoding="utf-8") as f:
        filas = csv.DictReader(f)
        return [(r["guia"].strip(), datetime.strptime(r["hora"].strip(), FORMATO_HORA)) for r in filas]


def main() -> None:
    p = argparse.ArgumentParser(description="Excel sintéticos de IMILE (solo datos ficticios)")
    p.add_argument("--tipo", choices=sorted(TIPOS), required=True)
    p.add_argument("--salida", type=Path, required=True)
    p.add_argument("--filas", type=Path, help="CSV con cabecera guia,hora")
    p.add_argument("--dia", type=date.fromisoformat)
    p.add_argument("--guias", type=int)
    p.add_argument("--prefijo")
    a = p.parse_args()
    if a.filas is not None:
        filas = filas_de_csv(a.filas)
    elif a.dia is not None and a.guias and a.prefijo:
        filas = filas_por_guias(a.tipo, a.dia, a.guias, a.prefijo)
    else:
        p.error("faltan --filas, o --dia, --guias y --prefijo")
    a.salida.write_bytes(generar(a.tipo, filas))


if __name__ == "__main__":
    main()
