"""Genera las fixtures sintéticas de la plantilla de relación de llegada (fase 2.3, D-01).

Datos inventados (nombres «Destinatario Prueba N», teléfonos 300000000N): ningún dato real. Los archivos se
versionan y solo se escriben los que falten; para regenerar uno, bórralo antes:

    cd apps/api && uv run python tests/fixtures/relaciones/generar.py

Los archivos sin `peso_kg` son de la plantilla anterior a la fase 5.1 y no se regeneran con la columna:
prueban que se siguen aceptando.
"""

import csv
from datetime import datetime
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any

from openpyxl import Workbook

AQUI = Path(__file__).parent
COLUMNAS = [
    "referencia",
    "bultos",
    "codigos_bulto",
    "destinatario",
    "telefono",
    "direccion",
    "municipio",
    "valor_declarado",
    "recaudo",
    "observaciones",
]
COLUMNAS_CON_PESO = [*COLUMNAS, "peso_kg"]
# Fecha de creación fija en las propiedades del libro.
FECHA_FIJA = datetime(2026, 12, 1, 0, 0, 0)


def _fila(
    i: int,
    referencia: str,
    bultos: Any,
    codigos: str | None = None,
    *,
    telefono: str | None = None,
    municipio: str | None = "Apartadó",
    valor: Any = 50000,
    recaudo: Any = 0,
    observaciones: str | None = None,
) -> list[Any]:
    return [
        referencia,
        bultos,
        codigos,
        f"Destinatario Prueba {i}",
        telefono or f"300000000{i % 10}",
        f"Calle {i} # {i}-{i}",
        municipio,
        valor,
        recaudo,
        observaciones,
    ]


def libro(filas: list[list[Any]], cabecera: list[str] = COLUMNAS) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "relacion"
    ws.append(cabecera)
    for fila in filas:
        ws.append(fila)
    wb.properties.created = FECHA_FIJA
    wb.properties.modified = FECHA_FIJA
    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()


VALIDA = [
    _fila(1, "REL-0001", 1),
    _fila(2, "REL-0002", 3, valor=120000, recaudo=35000),
    _fila(3, "REL-0003", 2, "PROPIO-A;PROPIO-B", observaciones="Entregar en portería"),
]

CON_CODIGOS = [
    _fila(1, "COD-0001", 1, "CAJA-001"),
    _fila(2, "COD-0002", 2, "CAJA-002; CAJA-003"),
    _fila(3, "COD-0003", 3, "CAJA-004;CAJA-005;CAJA-006"),
]

# Una fila válida y después un error por fila (filas de Excel 2..9).
CON_ERRORES = [
    _fila(1, "ERR-0001", 1),  # 2: válida
    _fila(2, "ERR-0001", 1),  # 3: REFERENCIA_REPETIDA
    _fila(3, "ERR-0003", 0),  # 4: BULTOS_FUERA_DE_RANGO
    _fila(4, "ERR-0004", 100),  # 5: BULTOS_FUERA_DE_RANGO
    _fila(5, "ERR-0005", 2, "X-1;X-2;X-3"),  # 6: CODIGOS_NO_COINCIDEN
    _fila(6, "ERR-0006", 1, telefono="30012"),  # 7: TELEFONO_INVALIDO
    _fila(7, "ERR-0007", 1, municipio=None),  # 8: MUNICIPIO_OBLIGATORIO
    _fila(8, "ERR-0008", 1, recaudo=-5000),  # 9: RECAUDO_INVALIDO
]

# Plantilla con la columna opcional `peso_kg` (fase 5.1, D-10), filas de Excel 2..5.
CON_PESO = [
    [*_fila(1, "PESO-0001", 1), "4,5"],
    [*_fila(2, "PESO-0002", 2), 7.25],  # número nativo de Excel; el peso es de todo el envío
    [*_fila(3, "PESO-0003", 1), None],  # sin peso
    [*_fila(4, "PESO-0004", 1), "4.500"],  # PESO_INVALIDO: ambiguo
]

# Excel es-CO: BOM, separador «;», cabecera con mayúsculas, acentos y espacios, coma decimal y punto de miles.
CSV_CABECERA = [
    " Referencia",
    "Bultos",
    "Códigos bulto",
    "Destinatario",
    "Teléfono",
    "Dirección",
    "Municipio",
    "Valor declarado",
    "Recaudo",
    "Observaciones ",
]
CSV_FILAS = [
    [
        "CSV-0001",
        "1",
        "",
        "Destinatario Prueba 1",
        "300 000 0001",
        "Calle 1 # 1-1",
        "Apartadó",
        "1.234,50",
        "25000",
        "",
    ],
    [
        "CSV-0002",
        "2",
        "CSV-B1;CSV-B2",
        "Destinatario Prueba 2",
        "3000000002",
        "Calle 2 # 2-2",
        "Turbo",
        "1234.50",
        "0",
        "",
    ],
]


def _csv() -> bytes:
    salida = StringIO(newline="")
    escritor = csv.writer(salida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(CSV_CABECERA)
    escritor.writerows(CSV_FILAS)
    escritor.writerow([""] * len(CSV_CABECERA))  # fila vacía de Excel: se salta
    return salida.getvalue().encode("utf-8-sig")


def generar() -> None:
    archivos = {
        "valida.xlsx": lambda: libro(VALIDA),
        "con_codigos.xlsx": lambda: libro(CON_CODIGOS),
        "con_errores.xlsx": lambda: libro(CON_ERRORES),
        "con_peso.xlsx": lambda: libro(CON_PESO, COLUMNAS_CON_PESO),
        "excel_es_co.csv": _csv,
    }
    for nombre, contenido in archivos.items():
        if not (AQUI / nombre).exists():
            (AQUI / nombre).write_bytes(contenido())


if __name__ == "__main__":
    generar()
