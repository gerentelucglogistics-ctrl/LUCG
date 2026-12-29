"""Plantilla de relación de llegada (plan 02.3-05, D-01 y D-05): lectura de .xlsx/.csv y validación por fila.

Capa pura: sin base ni red. Las fixtures son sintéticas (`tests/fixtures/relaciones/generar.py`). Los errores
de fila llevan un código fijo y nunca el valor recibido (docs/legal/datos-personales.md).
"""

from __future__ import annotations

import zipfile
from decimal import Decimal
from io import BytesIO
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook

from app.core.errors import ErrorDominio
from app.modules.conectores.imile.errores import ArchivoInvalido, ErrorFila
from app.modules.envios.esquemas import MAX_REFERENCIA
from app.modules.recepcion import errores
from app.modules.recepcion.plantilla import (
    COLUMNAS,
    MAX_FILAS,
    OBLIGATORIAS,
    FilaRelacion,
    Vistos,
    codigos_de_bultos,
    leer_filas,
    plantilla_xlsx,
    validar_datos,
    validar_fila,
    validar_referencia_opcional,
    validar_remitente,
)
from tests.recepcion.conftest import fixture_bytes

BASE: dict[str, Any] = {
    "referencia": "REF-1",
    "bultos": 1,
    "codigos_bulto": None,
    "destinatario": "Destinatario Prueba 1",
    "telefono": "3000000001",
    "direccion": "Calle 1 # 1-1",
    "municipio": "Apartadó",
    "valor_declarado": None,
    "recaudo": None,
    "observaciones": None,
    "peso_kg": None,
}


def libro(filas: list[list[Any]], cabecera: list[str] | tuple[str, ...] = COLUMNAS) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(list(cabecera))
    for fila in filas:
        ws.append(fila)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def csv_bytes(lineas: list[str], bom: bool = True) -> bytes:
    return (("﻿" if bom else "") + "\r\n".join(lineas) + "\r\n").encode("utf-8")


def validar(**cambios: Any) -> FilaRelacion:
    from app.modules.conectores.imile.lectura import FilaLeida

    return validar_fila(FilaLeida(2, {**BASE, **cambios}), Vistos())


def motivo(**cambios: Any) -> str:
    with pytest.raises(ErrorFila) as e:
        validar(**cambios)
    return e.value.motivo


def validar_todas(datos: bytes, formato: str) -> list[FilaRelacion | str]:
    """Cada fila validada o el motivo de su error, con las mismas referencias y códigos vistos."""
    vistos = Vistos()
    salida: list[FilaRelacion | str] = []
    for fila in leer_filas(datos, formato):  # type: ignore[arg-type]
        try:
            salida.append(validar_fila(fila, vistos))
        except ErrorFila as e:
            salida.append(e.motivo)
    return salida


# --- columnas y plantilla ---------------------------------------------------------------------------


def test_columnas_de_la_plantilla() -> None:
    assert COLUMNAS == (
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
        "peso_kg",
    )
    assert set(OBLIGATORIAS) <= set(COLUMNAS)
    assert "peso_kg" not in OBLIGATORIAS
    assert MAX_FILAS == 5000


def test_plantilla_xlsx_trae_la_cabecera_y_una_fila_valida() -> None:
    datos = plantilla_xlsx()
    wb = load_workbook(BytesIO(datos), read_only=True)
    primera = next(wb.worksheets[0].iter_rows(values_only=True))
    assert tuple(primera) == COLUMNAS
    filas = validar_todas(datos, "XLSX")
    assert len(filas) == 1
    assert isinstance(filas[0], FilaRelacion)
    assert filas[0].peso_kg == Decimal("4.5")
    ayuda = [f[0] for f in wb["instrucciones"].iter_rows(min_row=2, values_only=True)]
    assert tuple(ayuda) == COLUMNAS


# --- lectura de fixtures ------------------------------------------------------------------------------


def test_valida_xlsx_tres_filas_con_numero_de_excel() -> None:
    filas = validar_todas(fixture_bytes("valida.xlsx"), "XLSX")
    assert all(isinstance(f, FilaRelacion) for f in filas)
    validas = [f for f in filas if isinstance(f, FilaRelacion)]
    assert [f.numero for f in validas] == [2, 3, 4]
    assert [(f.referencia, f.bultos, f.codigos_bulto) for f in validas] == [
        ("REL-0001", 1, ()),
        ("REL-0002", 3, ()),
        ("REL-0003", 2, ("PROPIO-A", "PROPIO-B")),
    ]
    assert validas[0].destinatario == "Destinatario Prueba 1"
    assert validas[0].telefono == "3000000001"
    assert validas[0].municipio_texto == "Apartadó"
    assert validas[1].valor_declarado == Decimal("120000")
    assert validas[1].recaudo == Decimal("35000")
    assert validas[2].observaciones == "Entregar en portería"


def test_con_codigos_xlsx_conserva_los_codigos_de_la_cuenta() -> None:
    filas = validar_todas(fixture_bytes("con_codigos.xlsx"), "XLSX")
    assert [f.codigos_bulto for f in filas if isinstance(f, FilaRelacion)] == [
        ("CAJA-001",),
        ("CAJA-002", "CAJA-003"),
        ("CAJA-004", "CAJA-005", "CAJA-006"),
    ]


def test_csv_de_excel_es_co() -> None:
    filas = leer_filas(fixture_bytes("excel_es_co.csv"), "CSV")
    assert [f.numero for f in filas] == [2, 3]  # la línea vacía final se salta
    validas = validar_todas(fixture_bytes("excel_es_co.csv"), "CSV")
    primera, segunda = validas
    assert isinstance(primera, FilaRelacion) and isinstance(segunda, FilaRelacion)
    assert primera.valor_declarado == Decimal("1234.50")
    assert primera.recaudo == Decimal("25000")
    assert primera.telefono == "3000000001"
    assert primera.municipio_texto == "Apartadó"
    assert segunda.codigos_bulto == ("CSV-B1", "CSV-B2")
    assert segunda.valor_declarado == Decimal("1234.50")


def test_csv_con_coma_y_sin_bom() -> None:
    datos = csv_bytes(
        [",".join(COLUMNAS), 'R-1,2,,Destinatario Prueba 1,3000000001,Calle 1,Turbo,"1.234,5",10,'],
        bom=False,
    )
    (fila,) = validar_todas(datos, "CSV")
    assert isinstance(fila, FilaRelacion)
    assert fila.bultos == 2
    assert fila.valor_declarado == Decimal("1234.5")
    assert fila.recaudo == Decimal("10")


def test_con_peso_xlsx_la_fila_ambigua_no_detiene_a_las_demas() -> None:
    filas = validar_todas(fixture_bytes("con_peso.xlsx"), "XLSX")
    assert [f.peso_kg if isinstance(f, FilaRelacion) else f for f in filas] == [
        Decimal("4.5"),
        Decimal("7.25"),
        None,
        "PESO_INVALIDO",
    ]


@pytest.mark.parametrize("nombre", ["valida.xlsx", "con_codigos.xlsx", "con_errores.xlsx", "excel_es_co.csv"])
def test_plantilla_anterior_sin_la_columna_del_peso(nombre: str) -> None:
    datos = fixture_bytes(nombre)
    formato = nombre.rsplit(".", 1)[1].upper()
    assert all(f.valores["peso_kg"] is None for f in leer_filas(datos, formato))  # type: ignore[arg-type]
    filas = validar_todas(datos, formato)
    assert "PESO_INVALIDO" not in filas
    assert all(f.peso_kg is None for f in filas if isinstance(f, FilaRelacion))


def test_con_errores_xlsx_un_codigo_por_fila_sin_valores() -> None:
    datos = fixture_bytes("con_errores.xlsx")
    resultado = validar_todas(datos, "XLSX")
    assert isinstance(resultado[0], FilaRelacion)
    assert resultado[1:] == [
        "REFERENCIA_REPETIDA",
        "BULTOS_FUERA_DE_RANGO",
        "BULTOS_FUERA_DE_RANGO",
        "CODIGOS_NO_COINCIDEN",
        "TELEFONO_INVALIDO",
        "MUNICIPIO_OBLIGATORIO",
        "RECAUDO_INVALIDO",
    ]
    for fila, motivo_fila in zip(leer_filas(datos, "XLSX")[1:], resultado[1:], strict=True):
        assert isinstance(motivo_fila, str)
        for valor in fila.valores.values():
            if valor is not None and len(str(valor)) > 1:
                assert str(valor) not in motivo_fila


# --- decimales es-CO ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("1.234,50", Decimal("1234.50")),
        ("1234,5", Decimal("1234.5")),
        ("1234.50", Decimal("1234.50")),
        ("1.234.567,8", Decimal("1234567.8")),
        ("1.234", Decimal("1234")),  # ambiguo: se lee como miles (documentado en la plantilla)
        ("25000", Decimal("25000")),
        (" 0 ", Decimal("0")),
        ("", None),
        (None, None),
        (1500, Decimal("1500")),  # celdas numéricas nativas de xlsx: tal cual
        (1234.5, Decimal("1234.5")),
        (Decimal("7.25"), Decimal("7.25")),
    ],
)
def test_decimales(texto: Any, esperado: Decimal | None) -> None:
    fila = validar(valor_declarado=texto, recaudo=texto)
    assert fila.valor_declarado == esperado
    assert fila.recaudo == esperado


@pytest.mark.parametrize(
    "texto", ["12,34,5", "abc", "-5", "1,2.3", "1.23.4", "--1", "1e5", True, -1, float("nan")]
)
def test_decimales_invalidos_sin_el_valor(texto: Any) -> None:
    assert motivo(valor_declarado=texto) == "VALOR_INVALIDO"
    assert motivo(recaudo=texto) == "RECAUDO_INVALIDO"


# --- validación por fila ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("cambios", "codigo"),
    [
        ({"referencia": None}, "REFERENCIA_OBLIGATORIA"),
        ({"referencia": "   "}, "REFERENCIA_OBLIGATORIA"),
        ({"referencia": "R" * (MAX_REFERENCIA + 1)}, "REFERENCIA_INVALIDA"),
        ({"bultos": None}, "BULTOS_OBLIGATORIO"),
        ({"bultos": "dos"}, "BULTOS_INVALIDO"),
        ({"bultos": 1.5}, "BULTOS_INVALIDO"),
        ({"bultos": True}, "BULTOS_INVALIDO"),
        ({"bultos": float("nan")}, "BULTOS_INVALIDO"),
        ({"bultos": float("inf")}, "BULTOS_INVALIDO"),
        ({"bultos": Decimal("NaN")}, "BULTOS_INVALIDO"),
        ({"bultos": Decimal("2.5")}, "BULTOS_INVALIDO"),
        ({"bultos": "   "}, "BULTOS_OBLIGATORIO"),
        ({"bultos": 0}, "BULTOS_FUERA_DE_RANGO"),
        ({"bultos": "100"}, "BULTOS_FUERA_DE_RANGO"),
        ({"bultos": 2, "codigos_bulto": "A;B;C"}, "CODIGOS_NO_COINCIDEN"),
        ({"bultos": 2, "codigos_bulto": "A"}, "CODIGOS_NO_COINCIDEN"),
        ({"bultos": 2, "codigos_bulto": "A;A"}, "CODIGOS_REPETIDOS"),
        ({"bultos": 1, "codigos_bulto": "C" * (MAX_REFERENCIA + 1)}, "CODIGO_BULTO_INVALIDO"),
        ({"destinatario": ""}, "DESTINATARIO_OBLIGATORIO"),
        ({"destinatario": "D" * 201}, "DESTINATARIO_INVALIDO"),
        ({"telefono": None}, "TELEFONO_INVALIDO"),
        ({"telefono": "30012"}, "TELEFONO_INVALIDO"),
        ({"telefono": "1" * 21}, "TELEFONO_INVALIDO"),
        ({"telefono": "300abc0001"}, "TELEFONO_INVALIDO"),
        ({"direccion": None}, "DIRECCION_OBLIGATORIA"),
        ({"direccion": "x" * 301}, "DIRECCION_INVALIDA"),
        ({"municipio": " "}, "MUNICIPIO_OBLIGATORIO"),
        ({"observaciones": "o" * 501}, "OBSERVACIONES_INVALIDAS"),
    ],
)
def test_codigos_de_error_por_campo(cambios: dict[str, Any], codigo: str) -> None:
    obtenido = motivo(**cambios)
    assert obtenido == codigo
    for valor in cambios.values():
        if isinstance(valor, str) and len(valor.strip()) > 1:
            assert valor not in obtenido


def test_referencia_sintetica_demasiado_larga_para_los_bultos() -> None:
    """Con varios bultos sin código, `{referencia}#{i}` también debe caber en MAX_REFERENCIA."""
    assert motivo(referencia="R" * MAX_REFERENCIA, bultos=2) == "REFERENCIA_INVALIDA"
    assert validar(referencia="R" * MAX_REFERENCIA, bultos=1).referencia == "R" * MAX_REFERENCIA
    assert validar(referencia="R" * (MAX_REFERENCIA - 3), bultos=12).bultos == 12


def test_limpieza_de_textos_y_numeros_nativos() -> None:
    fila = validar(
        referencia=" REF-9 ",
        bultos="3",
        codigos_bulto=" A ; B ;C; ",
        telefono="+57 (300) 000-0001",
        destinatario="  Destinatario Prueba 9 ",
        observaciones="   ",
    )
    assert fila.referencia == "REF-9"
    assert fila.codigos_bulto == ("A", "B", "C")
    assert fila.telefono == "573000000001"
    assert fila.destinatario == "Destinatario Prueba 9"
    assert fila.observaciones is None
    nativa = validar(referencia=12345, bultos=2.0, telefono=3000000001)
    assert (nativa.referencia, nativa.bultos, nativa.telefono) == ("12345", 2, "3000000001")


def test_referencia_repetida_en_el_archivo() -> None:
    from app.modules.conectores.imile.lectura import FilaLeida

    vistos = Vistos()
    validar_fila(FilaLeida(2, BASE), vistos)
    assert vistos.referencias == {"REF-1"}
    with pytest.raises(ErrorFila) as e:
        validar_fila(FilaLeida(3, {**BASE, "referencia": " REF-1 "}), vistos)
    assert e.value.motivo == "REFERENCIA_REPETIDA"


# --- códigos de bulto en otra fila (D-02, ADR-026) ----------------------------------------------------


def validar_filas(*cambios: dict[str, Any]) -> list[FilaRelacion | str]:
    """Valida filas consecutivas (2, 3, …) de un mismo archivo: cada una validada o su motivo."""
    from app.modules.conectores.imile.lectura import FilaLeida

    vistos = Vistos()
    salida: list[FilaRelacion | str] = []
    for i, c in enumerate(cambios, start=2):
        try:
            salida.append(validar_fila(FilaLeida(i, {**BASE, **c}), vistos))
        except ErrorFila as e:
            salida.append(e.motivo)
    return salida


def test_codigo_repetido_en_otra_fila() -> None:
    primera, segunda = validar_filas(
        {"referencia": "A", "codigos_bulto": "CAJA-1"}, {"referencia": "B", "codigos_bulto": "CAJA-1"}
    )
    assert isinstance(primera, FilaRelacion)
    assert segunda == "CODIGO_EN_OTRA_FILA"
    assert "CAJA-1" not in segunda


def test_referencia_igual_a_un_codigo_de_otra_fila() -> None:
    primera, segunda = validar_filas({"referencia": "A", "codigos_bulto": "B"}, {"referencia": "B"})
    assert isinstance(primera, FilaRelacion)
    assert segunda == "CODIGO_EN_OTRA_FILA"


def test_codigo_igual_a_la_referencia_de_otra_fila() -> None:
    primera, segunda = validar_filas({"referencia": "B"}, {"referencia": "A", "codigos_bulto": "B"})
    assert isinstance(primera, FilaRelacion)
    assert segunda == "CODIGO_EN_OTRA_FILA"


def test_codigo_igual_a_un_sintetico_de_otra_fila() -> None:
    primera, segunda = validar_filas(
        {"referencia": "R", "bultos": 3}, {"referencia": "S", "codigos_bulto": "R#2"}
    )
    assert isinstance(primera, FilaRelacion)
    assert segunda == "CODIGO_EN_OTRA_FILA"


def test_codigo_igual_a_su_propia_referencia_no_es_otra_fila() -> None:
    sintetico, propio, siguiente = validar_filas(
        {"referencia": "U"}, {"referencia": "R", "codigos_bulto": "R"}, {"referencia": "S"}
    )
    assert isinstance(sintetico, FilaRelacion) and sintetico.codigos_bulto == ()
    assert isinstance(propio, FilaRelacion) and propio.codigos_bulto == ("R",)
    assert isinstance(siguiente, FilaRelacion)


def test_codigos_de_una_fila_con_error_posterior_quedan_vistos_en_otra_fila() -> None:
    """Los códigos quedan vistos al pasar su validación, igual que la referencia: el resultado no depende de
    qué filas ya se hicieron, así que reanudar da los mismos motivos."""
    primera, segunda = validar_filas(
        {"referencia": "A", "codigos_bulto": "X", "telefono": "1"}, {"referencia": "B", "codigos_bulto": "X"}
    )
    assert primera == "TELEFONO_INVALIDO"
    assert segunda == "CODIGO_EN_OTRA_FILA"


def test_referencia_repetida_gana_sobre_otra_fila() -> None:
    assert validar_filas({"referencia": "A"}, {"referencia": "A", "codigos_bulto": "Z"})[1] == (
        "REFERENCIA_REPETIDA"
    )


# --- códigos de bulto (D-05: nunca se reetiqueta) -----------------------------------------------------


def test_codigos_de_bultos() -> None:
    assert codigos_de_bultos("R1", 1, ()) == [("R1", False)]
    assert codigos_de_bultos("R2", 3, ()) == [("R2#1", False), ("R2#2", False), ("R2#3", False)]
    assert codigos_de_bultos("R3", 2, ("A", "B")) == [("A", True), ("B", True)]


# --- archivos inválidos y seguridad -------------------------------------------------------------------


def test_sin_cabecera_reconocible_xlsx_y_csv() -> None:
    for datos, formato in (
        (libro([["x"]], cabecera=["guia", "nombre"]), "XLSX"),
        (csv_bytes(["guia;nombre", "x;y"]), "CSV"),
        (csv_bytes([]), "CSV"),
        (libro([], cabecera=["referencia", "bultos"]), "XLSX"),  # faltan obligatorias
    ):
        with pytest.raises(ArchivoInvalido) as e:
            leer_filas(datos, formato)  # type: ignore[arg-type]
        assert e.value.codigo == "ARCHIVO_INVALIDO"
        assert "guia" not in e.value.detalle


def test_cabecera_normalizada_y_columnas_opcionales_ausentes() -> None:
    cabecera = [" REFERENCIA", "Bultos", "Destinatario", "Teléfono", "Dirección", "Municipio", "otra"]
    datos = libro(
        [["R-1", 1, "Destinatario Prueba 1", "3000000001", "Calle 1", "Turbo", "ignorada"]], cabecera
    )
    (fila,) = leer_filas(datos, "XLSX")
    assert fila.numero == 2
    assert "otra" not in fila.valores
    validada = validar_fila(fila, Vistos())
    assert validada.codigos_bulto == ()
    assert validada.valor_declarado is None


def test_xlsx_corrupto_o_bomba_zip_es_invalido() -> None:
    corrupto = b"PK\x03\x04" + b"\0" * 64
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", b"<x/>")
        z.writestr("xl/bomba.xml", b"\0" * (100 * 1024 * 1024 + 1))
    for datos in (corrupto, buf.getvalue(), b"no es zip", fixture_bytes("excel_es_co.csv")):
        with pytest.raises(ArchivoInvalido):
            leer_filas(datos, "XLSX")


@pytest.mark.parametrize(
    "datos",
    [
        b"\xff\xfe\x00\x00basura\x00",  # no es UTF-8
        csv_bytes([";".join(COLUMNAS), "R-1\x00;1"]),  # NUL
        csv_bytes([";".join(COLUMNAS), "R-1;1;;" + "x" * 200_000]),  # campo más grande que el tope de csv
    ],
)
def test_csv_que_no_es_texto_es_invalido(datos: bytes) -> None:
    with pytest.raises(ArchivoInvalido) as e:
        leer_filas(datos, "CSV")
    assert "x" * 10 not in e.value.detalle and "R-1" not in e.value.detalle


def test_csv_con_campo_de_varias_lineas_numera_por_linea_de_inicio() -> None:
    datos = csv_bytes(
        [
            ";".join(COLUMNAS),
            'R-1;1;;Destinatario Prueba 1;3000000001;Calle 1;Turbo;;;"linea 1',
            'linea 2"',
            "R-2;1;;Destinatario Prueba 2;3000000002;Calle 2;Turbo;;;",
        ]
    )
    assert [f.numero for f in leer_filas(datos, "CSV")] == [2, 4]


def test_xlsx_usa_la_primera_hoja_con_la_cabecera() -> None:
    wb = Workbook()
    otra = wb.active
    assert otra is not None
    otra.append(["instrucciones"])
    hoja = wb.create_sheet("relacion")
    hoja.append(list(COLUMNAS))
    hoja.append(["R-1", 1, None, "Destinatario Prueba 1", "3000000001", "Calle 1", "Turbo"])
    buf = BytesIO()
    wb.save(buf)
    (fila,) = validar_todas(buf.getvalue(), "XLSX")
    assert isinstance(fila, FilaRelacion)


def test_mas_de_max_filas_es_invalido() -> None:
    fila = "R-{i};1;;Destinatario Prueba;3000000001;Calle 1;Turbo;;;"
    lineas = [";".join(COLUMNAS)] + [fila.format(i=i) for i in range(MAX_FILAS + 1)]
    with pytest.raises(ArchivoInvalido):
        leer_filas(csv_bytes(lineas), "CSV")
    assert len(leer_filas(csv_bytes(lineas[:-1]), "CSV")) == MAX_FILAS


def test_formulas_se_leen_como_texto_literal() -> None:
    csv_formula = csv_bytes([";".join(COLUMNAS), "R-1;1;;=HYPERLINK(1);+3000000001;@SUM(1);-x;;;=cmd"])
    (fila,) = validar_todas(csv_formula, "CSV")
    assert isinstance(fila, FilaRelacion)
    assert fila.destinatario == "=HYPERLINK(1)"
    assert fila.direccion == "@SUM(1)"
    assert fila.municipio_texto == "-x"
    assert fila.observaciones == "=cmd"
    # En xlsx, una fórmula nunca se evalúa (data_only): sin valor calculado guardado, la celda queda vacía.
    formula = libro([["R-1", 1, None, "=1+1", "3000000001", "Calle 1", "Turbo"]])
    assert validar_todas(formula, "XLSX") == ["DESTINATARIO_OBLIGATORIO"]
    # Un texto que empieza con «=» guardado como texto se lee tal cual.
    wb = load_workbook(BytesIO(libro([["R-1", 1, None, "x", "3000000001", "Calle 1", "Turbo"]])))
    celda = wb.active["D2"]  # type: ignore[index]
    celda.value = "=texto"
    celda.data_type = "s"
    buf = BytesIO()
    wb.save(buf)
    (literal,) = validar_todas(buf.getvalue(), "XLSX")
    assert isinstance(literal, FilaRelacion)
    assert literal.destinatario == "=texto"


# --- validación compartida con la captura (D-04, ADR-027) ---------------------------------------------

# (columna, valor, motivo): la misma tabla corre contra la fila del archivo y contra `validar_datos`.
CAMPOS_INVALIDOS: list[tuple[str, Any, str]] = [
    ("bultos", None, "BULTOS_OBLIGATORIO"),
    ("bultos", "dos", "BULTOS_INVALIDO"),
    ("bultos", 0, "BULTOS_FUERA_DE_RANGO"),
    ("bultos", 100, "BULTOS_FUERA_DE_RANGO"),
    ("codigos_bulto", "A;B", "CODIGOS_NO_COINCIDEN"),
    ("codigos_bulto", "C" * (MAX_REFERENCIA + 1), "CODIGO_BULTO_INVALIDO"),
    ("codigos_bulto", "LUCG000000777-01", "CODIGO_RESERVADO"),
    ("codigos_bulto", "lucg000000777'01", "CODIGO_RESERVADO"),
    ("destinatario", " ", "DESTINATARIO_OBLIGATORIO"),
    ("destinatario", "D" * 201, "DESTINATARIO_INVALIDO"),
    ("telefono", "30012", "TELEFONO_INVALIDO"),
    ("telefono", None, "TELEFONO_INVALIDO"),
    ("direccion", None, "DIRECCION_OBLIGATORIA"),
    ("direccion", "x" * 301, "DIRECCION_INVALIDA"),
    ("municipio", None, "MUNICIPIO_OBLIGATORIO"),
    ("valor_declarado", "abc", "VALOR_INVALIDO"),
    ("recaudo", "-5", "RECAUDO_INVALIDO"),
    ("observaciones", "o" * 501, "OBSERVACIONES_INVALIDAS"),
    ("peso_kg", "4.500", "PESO_INVALIDO"),
    ("peso_kg", 0, "PESO_INVALIDO"),
]


def _motivo_datos(cambios: dict[str, Any]) -> str:
    datos = {k: v for k, v in {**BASE, **cambios}.items() if k != "referencia"}
    with pytest.raises(ErrorFila) as e:
        validar_datos(datos, referencia="REF-1")
    return e.value.motivo


@pytest.mark.parametrize(("columna", "valor", "codigo"), CAMPOS_INVALIDOS)
def test_validar_fila_y_validar_datos_dan_el_mismo_motivo(columna: str, valor: Any, codigo: str) -> None:
    assert motivo(**{columna: valor}) == codigo
    assert _motivo_datos({columna: valor}) == codigo


def test_validar_datos_valido() -> None:
    fila = validar_datos(
        {
            "bultos": 2,
            "destinatario": "Ana",
            "telefono": "300 123 4567",
            "direccion": "Cra 1",
            "municipio": "Apartadó",
        },
        referencia="R-1",
    )
    assert (fila.numero, fila.referencia, fila.bultos) == (0, "R-1", 2)
    assert fila.telefono == "3001234567"
    assert fila.codigos_bulto == ()
    assert fila.valor_declarado is None and fila.observaciones is None
    assert validar_datos({**BASE, "bultos": 1}, referencia="R-2", numero=7).numero == 7


def test_validar_datos_sintetico_largo_igual_que_la_fila() -> None:
    with pytest.raises(ErrorFila) as e:
        validar_datos({**BASE, "bultos": 2}, referencia="R" * MAX_REFERENCIA)
    assert e.value.motivo == "REFERENCIA_INVALIDA"


def test_validar_datos_no_usa_vistos() -> None:
    """Sin contexto de archivo: los mismos datos dos veces son válidos las dos."""
    datos = {**BASE, "codigos_bulto": "CAJA-1"}
    assert validar_datos(datos, referencia="A").codigos_bulto == ("CAJA-1",)
    assert validar_datos(datos, referencia="A").codigos_bulto == ("CAJA-1",)


@pytest.mark.parametrize("valor", [None, "", "  "])
def test_validar_referencia_opcional_vacia(valor: Any) -> None:
    assert validar_referencia_opcional(valor) is None


def test_validar_referencia_opcional_limpia_y_numeros() -> None:
    assert validar_referencia_opcional(" REF-1 ") == "REF-1"
    assert validar_referencia_opcional(12345.0) == "12345"
    assert validar_referencia_opcional("R" * MAX_REFERENCIA) == "R" * MAX_REFERENCIA


@pytest.mark.parametrize(
    ("valor", "codigo"),
    [
        ("R" * (MAX_REFERENCIA + 1), "REFERENCIA_INVALIDA"),
        ("LUCG000000123-02", "CODIGO_RESERVADO"),
        (" lucg000000123-02 ", "CODIGO_RESERVADO"),
        ("LUCG000000123'02", "CODIGO_RESERVADO"),
    ],
)
def test_validar_referencia_opcional_invalida(valor: str, codigo: str) -> None:
    with pytest.raises(ErrorFila) as e:
        validar_referencia_opcional(valor)
    assert e.value.motivo == codigo
    assert valor.strip() not in e.value.motivo


@pytest.mark.parametrize(
    "referencia", ["LUCG000000123", "LUCG000000123-00", "LUCG00000123-02", "XLUCG000000123-02"]
)
def test_no_reservado_lo_que_no_es_etiqueta(referencia: str) -> None:
    assert validar_referencia_opcional(referencia) == referencia


def test_reservado_en_la_fila_por_referencia_y_por_codigo() -> None:
    assert motivo(referencia="lucg000000123-02") == "CODIGO_RESERVADO"
    assert motivo(bultos=2, codigos_bulto="CAJA-1;LUCG000000777-01") == "CODIGO_RESERVADO"
    assert motivo(referencia="LUCG000000123-02", telefono="1") == "CODIGO_RESERVADO"


def test_reservado_va_despues_de_la_longitud_y_antes_de_repetida() -> None:
    assert motivo(referencia="LUCG000000123-02" + "x" * MAX_REFERENCIA) == "REFERENCIA_INVALIDA"
    fila, reservada = validar_filas({"referencia": "LUCG000000123-02"}, {"referencia": "LUCG000000123-02"})
    assert fila == reservada == "CODIGO_RESERVADO"


def test_validar_remitente() -> None:
    assert validar_remitente("Tienda", "3001234567") == {"nombre": "Tienda", "telefono": "3001234567"}
    assert validar_remitente(" Tienda ", "+57 300 123 4567") == {
        "nombre": "Tienda",
        "telefono": "573001234567",
    }


@pytest.mark.parametrize(
    ("nombre", "telefono", "codigo"),
    [
        ("", "3001234567", "REMITENTE_OBLIGATORIO"),
        (None, "3001234567", "REMITENTE_OBLIGATORIO"),
        ("N" * 201, "3001234567", "REMITENTE_INVALIDO"),
        ("Tienda", "30012", "TELEFONO_REMITENTE_INVALIDO"),
        ("Tienda", None, "TELEFONO_REMITENTE_INVALIDO"),
        ("Tienda", "300abc0001", "TELEFONO_REMITENTE_INVALIDO"),
    ],
)
def test_validar_remitente_invalido(nombre: Any, telefono: Any, codigo: str) -> None:
    with pytest.raises(ErrorFila) as e:
        validar_remitente(nombre, telefono)
    assert e.value.motivo == codigo


# --- errores del módulo -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("clase", "codigo", "status"),
    [
        (errores.CuentaConConector, "CUENTA_CON_CONECTOR", 409),
        (errores.RelacionNoEncontrada, "RELACION_NO_ENCONTRADA", 404),
        (errores.RelacionNoAbierta, "RELACION_NO_ABIERTA", 409),
        (errores.NadaQueCerrar, "NADA_QUE_CERRAR", 409),
        (errores.ActaPendiente, "ACTA_PENDIENTE", 409),
        (errores.IntegridadActa, "INTEGRIDAD_ACTA", 500),
        (errores.ObjecionFutura, "OBJECION_FUTURA", 422),
        (errores.FotoObligatoria, "FOTO_OBLIGATORIA", 422),
        (errores.FotoNoEncontrada, "FOTO_NO_ENCONTRADA", 404),
        (errores.TransicionActaInvalida, "TRANSICION_ACTA_INVALIDA", 409),
        (errores.EnvioYaAnunciado, "ENVIO_YA_ANUNCIADO", 409),
        (errores.SinDestinatarios, "SIN_DESTINATARIOS", 409),
        (errores.LecturaEnActa, "LECTURA_EN_ACTA", 409),
        (errores.CausaInvalida, "CAUSA_INVALIDA", 422),
        (errores.OrigenInvalido, "ORIGEN_INVALIDO", 422),
        (errores.ObjecionTardia, "OBJECION_TARDIA", 409),
        (errores.NotificacionYaEnviada, "NOTIFICACION_YA_ENVIADA", 409),
        (errores.RelacionCerrada, "RELACION_CERRADA", 409),
    ],
)
def test_errores_del_modulo(clase: type[ErrorDominio], codigo: str, status: int) -> None:
    error = clase()
    assert isinstance(error, ErrorDominio)
    assert (error.codigo, error.status) == (codigo, status)
    assert error.detalle and error.extra is None
