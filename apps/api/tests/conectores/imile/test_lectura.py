"""Lector de Excel IMILE: detección por cabecera, fixtures y topes de seguridad (plan 01.2-02).

Las pruebas `seguridad` cubren bombas zip/XML, firmas ajenas y que ningún mensaje copie valores
de celdas. Los libros se arman en memoria; las fixtures son las anonimizadas de `tests/fixtures/imile`.
"""

from __future__ import annotations

import importlib
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

import openpyxl.xml
import pytest
from imile_da import tipo_de_archivo
from openpyxl import Workbook, load_workbook

from app.core.errors import ErrorDominio
from app.modules.conectores.imile import lectura
from app.modules.conectores.imile.columnas import (
    CABECERA_ENTREGAS,
    CABECERA_LLEGADA,
    EN_GUIA,
    LL_GUIA,
    MAX_BYTES,
    TipoArchivo,
)
from app.modules.conectores.imile.errores import (
    ArchivoDemasiadoGrande,
    ArchivoInvalido,
    ArchivoNoReconocido,
    CuentaSinContrato,
    ErrorFila,
    ImportacionNoEncontrada,
    OriginalNoEncontrado,
    StorageNoConfigurado,
    StorageNoDisponible,
)

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "imile"
CENTINELA = "CENTINELA-7f3a-NO-DEBE-SALIR"
LLEGADA = ["Scan Time", "Waybill Number", "Scan Type", "Destination City"]
ENTREGAS = ["Waybill No.", "Delivered time", "DA"]
PARIDAD = {TipoArchivo.LLEGADA: "llegada", TipoArchivo.ENTREGAS: "entregas", None: "no reconocido"}


def libro(*hojas: list[list[Any]]) -> bytes:
    """Libro .xlsx en memoria con una hoja por lista de filas."""
    wb = Workbook()
    wb.remove(wb.active)  # type: ignore[arg-type]
    for i, filas in enumerate(hojas):
        ws = wb.create_sheet(f"hoja{i}")
        for fila in filas:
            ws.append(fila)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def zip_con(entradas: dict[str, bytes]) -> bytes:
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, contenido in entradas.items():
            z.writestr(nombre, contenido)
    return buf.getvalue()


def reemplazar_parte(datos: bytes, parte: str, contenido: bytes) -> bytes:
    """Copia el zip cambiando una parte interna (para inyectar XML hostil)."""
    with zipfile.ZipFile(BytesIO(datos)) as origen:
        partes = {n: origen.read(n) for n in origen.namelist()}
    partes[parte] = contenido
    return zip_con(partes)


def mensaje(e: pytest.ExceptionInfo[Exception]) -> str:
    return f"{e.value} {getattr(e.value, 'detalle', '')}"


# --- Fixtures reales anonimizadas ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("archivo", "tipo", "filas"),
    [
        ("llegada.xlsx", TipoArchivo.LLEGADA, 219),
        ("entregas_dia.xlsx", TipoArchivo.ENTREGAS, 13),
        ("entregas_mes.xlsx", TipoArchivo.ENTREGAS, 503),
    ],
)
def test_lee_fixtures(archivo: str, tipo: TipoArchivo, filas: int) -> None:
    datos = (FIXTURES / archivo).read_bytes()
    leido_tipo, leidas = lectura.leer(datos)
    assert leido_tipo is tipo
    assert len(leidas) == filas
    assert leidas[0].numero == 2
    guia = LL_GUIA if tipo is TipoArchivo.LLEGADA else EN_GUIA
    assert all(f.valores.get(guia) for f in leidas)
    assert lectura.tipo_de(datos) is tipo


@pytest.mark.parametrize("archivo", ["llegada.xlsx", "entregas_dia.xlsx", "entregas_mes.xlsx"])
def test_paridad_con_script_en_fixtures(archivo: str) -> None:
    wb = load_workbook(FIXTURES / archivo, read_only=True, data_only=True)
    try:
        cabecera = [str(v) for v in next(wb.worksheets[0].iter_rows(values_only=True)) if v is not None]
    finally:
        wb.close()
    assert PARIDAD[lectura.detectar(cabecera)] == tipo_de_archivo(set(cabecera))


@pytest.mark.parametrize(
    "cabecera",
    [
        LLEGADA,
        ENTREGAS,
        sorted(CABECERA_LLEGADA | CABECERA_ENTREGAS),
        ["Waybill Number"],
        ["Waybill No."],
        ["Delivered time", "Scan Type"],
        [],
        ["otra", "cosa"],
    ],
)
def test_paridad_con_script_sintetica(cabecera: list[str]) -> None:
    assert PARIDAD[lectura.detectar(cabecera)] == tipo_de_archivo(set(cabecera))


# --- Detección y lectura por cabecera ----------------------------------------------------------


def test_detectar_ignora_espacios_en_los_extremos() -> None:
    assert lectura.detectar([" Waybill Number ", "Scan Type  "]) is TipoArchivo.LLEGADA
    assert lectura.detectar(["\tWaybill No.", " Delivered time"]) is TipoArchivo.ENTREGAS
    assert lectura.detectar(["Waybill"]) is None


def test_lee_por_nombre_de_cabecera_sin_espacios() -> None:
    datos = libro([[" Waybill Number ", "Scan Type", " Destination City"], ["G1", "Llegar", "Apartadó"]])
    tipo, filas = lectura.leer(datos)
    assert tipo is TipoArchivo.LLEGADA
    assert filas == [
        lectura.FilaLeida(2, {"Waybill Number": "G1", "Scan Type": "Llegar", "Destination City": "Apartadó"})
    ]


def test_columnas_en_otro_orden_se_leen_igual() -> None:
    datos = libro([["DA", "Delivered time", "Waybill No."], ["Ana", "2026-01-01 10:00", "G9"]])
    _, filas = lectura.leer(datos)
    assert filas[0].valores["Waybill No."] == "G9"
    assert filas[0].valores["DA"] == "Ana"


def test_fila_corta_completa_con_none_y_omite_columnas_sin_nombre() -> None:
    datos = libro([["Waybill No.", "Delivered time", None, "DA"], ["G1"]])
    _, filas = lectura.leer(datos)
    assert filas[0].valores == {"Waybill No.": "G1", "Delivered time": None, "DA": None}


def test_salta_filas_vacias_y_conserva_numero_de_excel() -> None:
    datos = libro(
        [
            LLEGADA,
            ["t", "G1", "Llegar", "Turbo"],
            [None, None, None, None],
            ["", "  ", None, ""],
            ["t", "G2", "Llegar", "Necoclí"],
            [None, None],
        ]
    )
    _, filas = lectura.leer(datos)
    assert [f.numero for f in filas] == [2, 5]
    assert [f.valores["Waybill Number"] for f in filas] == ["G1", "G2"]


def test_usa_la_primera_hoja_reconocible() -> None:
    datos = libro([["resumen", "x"], ["a", "b"]], [ENTREGAS, ["G1", "hoy", "Ana"], ["G2", "hoy", "Luis"]])
    tipo, filas = lectura.leer(datos)
    assert tipo is TipoArchivo.ENTREGAS
    assert [f.valores["Waybill No."] for f in filas] == ["G1", "G2"]
    assert lectura.tipo_de(datos) is TipoArchivo.ENTREGAS


def test_cabecera_desconocida_no_reconocido() -> None:
    datos = libro([["Guia", "Fecha"], ["G1", "hoy"]])
    with pytest.raises(ArchivoNoReconocido) as e:
        lectura.leer(datos)
    assert e.value.status == 422
    with pytest.raises(ArchivoNoReconocido):
        lectura.tipo_de(datos)


def test_libro_sin_filas_no_reconocido() -> None:
    with pytest.raises(ArchivoNoReconocido):
        lectura.leer(libro([]))


def test_solo_cabecera_devuelve_cero_filas() -> None:
    assert lectura.leer(libro([LLEGADA])) == (TipoArchivo.LLEGADA, [])


def test_mas_de_max_filas_es_invalido(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lectura, "MAX_FILAS", 3)
    filas = [LLEGADA] + [["t", f"G{i}", "Llegar", CENTINELA] for i in range(4)]
    with pytest.raises(ArchivoInvalido) as e:
        lectura.leer(libro(filas))
    assert CENTINELA not in mensaje(e)
    exactas = [LLEGADA] + [["t", f"G{i}", "Llegar", "x"] for i in range(3)]
    assert len(lectura.leer(libro(exactas))[1]) == 3


# --- Seguridad --------------------------------------------------------------------------------


def test_seguridad_defusedxml_activa() -> None:
    assert openpyxl.xml.DEFUSEDXML is True


def test_seguridad_falla_cerrado_sin_defusedxml(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(openpyxl.xml, "DEFUSEDXML", False)
    try:
        with pytest.raises(RuntimeError):
            importlib.reload(lectura)
    finally:
        monkeypatch.undo()
        importlib.reload(lectura)


def test_seguridad_archivo_demasiado_grande() -> None:
    datos = b"PK\x03\x04" + b"\0" * MAX_BYTES
    with pytest.raises(ArchivoDemasiadoGrande) as e:
        lectura.leer(datos)
    assert e.value.status == 413
    assert "10 MB" in e.value.detalle
    with pytest.raises(ArchivoDemasiadoGrande):
        lectura.tipo_de(datos)


@pytest.mark.parametrize(
    "datos",
    [
        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 100,  # .xls viejo (OLE)
        b"Waybill No.,Delivered time\nG1,hoy\n",  # CSV
        b"",
        b"PK\x03\x04 esto no es un zip",
    ],
)
def test_seguridad_firma_o_zip_invalido(datos: bytes) -> None:
    with pytest.raises(ArchivoInvalido) as e:
        lectura.leer(datos)
    assert e.value.status == 422


def test_seguridad_bomba_zip_no_se_descomprime(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lectura, "MAX_DESCOMPRIMIDO", 1024 * 1024)
    datos = zip_con({"[Content_Types].xml": b"<x/>", "xl/bomba.xml": b"\0" * (1024 * 1024 + 1)})
    assert len(datos) < 10_000

    def no_abrir(*_: Any, **__: Any) -> None:
        raise AssertionError("no debe abrir el libro")

    monkeypatch.setattr(lectura, "load_workbook", no_abrir)
    with pytest.raises(ArchivoInvalido):
        lectura.leer(datos)


def test_seguridad_demasiadas_entradas_zip() -> None:
    entradas = {"[Content_Types].xml": b"<x/>"} | {f"xl/p{i}.xml": b"<p/>" for i in range(200)}
    with pytest.raises(ArchivoInvalido):
        lectura.validar_contenedor(zip_con(entradas))


def test_seguridad_zip_que_no_es_xlsx() -> None:
    with pytest.raises(ArchivoInvalido):
        lectura.leer(zip_con({"documento.txt": b"hola"}))


def test_seguridad_xlsx_roto_es_invalido() -> None:
    with pytest.raises(ArchivoInvalido) as e:
        lectura.leer(zip_con({"[Content_Types].xml": b"<Types/>"}))
    assert e.value.detalle == "el archivo no es un Excel .xlsx válido"


BILLION_LAUGHS = (
    b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
    b'<!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">'
    b'<!ENTITY lol3 "&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;">]>'
)


def test_seguridad_entidades_xml_en_el_libro() -> None:
    hostil = BILLION_LAUGHS + (
        b'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        b"<sheets>&lol3;</sheets></workbook>"
    )
    datos = reemplazar_parte(libro([LLEGADA]), "xl/workbook.xml", hostil)
    with pytest.raises(ArchivoInvalido):
        lectura.leer(datos)


def test_seguridad_entidades_xml_en_la_hoja() -> None:
    hostil = BILLION_LAUGHS + (
        b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        b'<row r="1"><c r="A1" t="inlineStr"><is><t>&lol3;</t></is></c></row></sheetData></worksheet>'
    )
    datos = reemplazar_parte(libro([LLEGADA]), "xl/worksheets/sheet1.xml", hostil)
    with pytest.raises(ArchivoInvalido):
        lectura.leer(datos)
    with pytest.raises(ArchivoInvalido):
        lectura.tipo_de(datos)


def test_seguridad_mensajes_sin_valores_de_celdas() -> None:
    desconocido = libro([[CENTINELA, "Fecha"], [CENTINELA, "hoy"]])
    with pytest.raises(ArchivoNoReconocido) as e:
        lectura.leer(desconocido)
    assert CENTINELA not in mensaje(e)
    with pytest.raises(ArchivoNoReconocido) as e2:
        lectura.tipo_de(desconocido)
    assert CENTINELA not in mensaje(e2)


# --- Contrato de errores del conector -----------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "codigo", "status"),
    [
        (ArchivoNoReconocido(), "ARCHIVO_NO_RECONOCIDO", 422),
        (ArchivoInvalido("x"), "ARCHIVO_INVALIDO", 422),
        (ArchivoDemasiadoGrande(MAX_BYTES), "ARCHIVO_DEMASIADO_GRANDE", 413),
        (CuentaSinContrato(), "CUENTA_SIN_CONTRATO", 409),
        (ImportacionNoEncontrada(), "IMPORTACION_NO_ENCONTRADA", 404),
        (StorageNoConfigurado(), "STORAGE_NO_CONFIGURADO", 503),
        (StorageNoDisponible(), "STORAGE_NO_DISPONIBLE", 503),
        (OriginalNoEncontrado(), "ORIGINAL_NO_ENCONTRADO", 404),
    ],
)
def test_errores_del_conector(error: ErrorDominio, codigo: str, status: int) -> None:
    assert (error.codigo, error.status) == (codigo, status)


def test_error_fila_guarda_el_motivo() -> None:
    e = ErrorFila("hora con formato inválido en Delivered time")
    assert e.motivo == str(e) == "hora con formato inválido en Delivered time"
