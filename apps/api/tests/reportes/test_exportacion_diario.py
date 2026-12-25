"""Excel del reporte diario desde el contenido congelado (fase 4.2, D-02 a D-04). Pruebas sin base."""

import uuid
from datetime import UTC, date, datetime
from io import BytesIO
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook
from pydantic import ValidationError

from app.modules.reportes.contenido import ContenidoDiario
from app.modules.reportes.exportacion_diario import exportar_diario, nombre_diario, texto_aviso_datos

TELEFONO = "+57 604 000 0000"
CUENTA_ID = uuid.UUID(int=0xC0C0)
NO_DERIVABLE_ID = uuid.UUID(int=0xDEAD)
MOVIMIENTOS = (
    "Guía LUCG",
    "Referencia",
    "Movimiento",
    "Fecha del hecho (hora de Bogotá)",
    "Marca",
    "Registrado el (hora de Bogotá)",
    "Bultos",
    "Causa",
    "Intento",
    "Fecha acordada",
    "Municipio",
)
PENDIENTES = (
    "Guía LUCG",
    "Referencia",
    "Estado",
    "Recibido (hora de Bogotá)",
    "Fecha límite (hora de Bogotá)",
    "Vencido",
    "Días de retraso",
    "Última causa",
    "Intentos",
    "Fecha acordada",
    "Bultos",
    "Municipio",
)


def _utc(dia: int, hora: int) -> datetime:
    return datetime(2040, 3, dia, hora, tzinfo=UTC)


def _envio(n: int) -> dict[str, Any]:
    return {"envio_id": uuid.UUID(int=n), "guia_lucg": f"LUCG-{n:04d}", "referencia": f"REF-{n}"}


def _contenido(**cambios: Any) -> dict[str, Any]:
    """El dict tal como se guarda: `model_dump(mode="json")`."""
    base: dict[str, Any] = {
        "cuenta": {"id": CUENTA_ID, "nombre": "Cuenta Ñandú S.A.S."},
        "dia": date(2040, 3, 12),
        "emitido_en": _utc(13, 12),
        "datos_hasta": _utc(13, 11),
        "aviso_datos": None,
        "telefono": TELEFONO,
        "totales": {
            "recibidos": 11,
            "entregados": 7,
            "con_novedad": 5,
            "devueltos": 0,
            "pendientes": 3,
            "vencidos": 1,
        },
        "registrados_despues": 2,
        "correcciones": 4,
        "movimientos": [
            {
                **_envio(1),
                "movimiento": "NOVEDAD",
                "hecho_en": _utc(12, 15),
                "registrado_en": _utc(12, 16),
                "registrada_despues": False,
                "bultos": 2,
                "causa": "Cliente ausente",
                "intento": 1,
                "fecha_acordada": date(2040, 3, 14),
                "municipio": "Apartadó",
            },
            {
                **_envio(2),
                "referencia": None,
                "movimiento": "ENTREGADO",
                "hecho_en": _utc(11, 20),
                "registrado_en": _utc(12, 14),
                "registrada_despues": True,
                "bultos": 1,
            },
        ],
        "pendientes": [
            {
                **_envio(3),
                "estado": "CON_NOVEDAD",
                "recibido_en": _utc(8, 13),
                "fecha_limite": _utc(10, 23),
                "vencido": True,
                "dias_retraso": 2,
                "ultima_causa": "Cliente ausente",
                "intentos": 1,
                "fecha_acordada": date(2040, 3, 14),
                "bultos": 2,
                "municipio": "Turbo",
                "con_novedad": True,
            },
            {
                **_envio(4),
                "estado": "RECIBIDO_BODEGA",
                "recibido_en": _utc(12, 13),
                "vencido": False,
                "intentos": 0,
                "bultos": 1,
                "con_novedad": False,
            },
        ],
        "no_derivables": [{"envio_id": NO_DERIVABLE_ID, "guia_lucg": "LUCG-ROTA"}],
    }
    return ContenidoDiario.model_validate({**base, **cambios}).model_dump(mode="json")


def _abrir(contenido: dict[str, Any]) -> Workbook:
    return load_workbook(BytesIO(exportar_diario(contenido)))


def _hojas(contenido: dict[str, Any]) -> dict[str, list[tuple[Any, ...]]]:
    return {h.title: list(h.iter_rows(values_only=True)) for h in _abrir(contenido).worksheets}


def test_tres_hojas_con_las_columnas_en_orden() -> None:
    hojas = _hojas(_contenido())

    assert list(hojas) == ["Movimientos", "Pendientes", "Reporte"]
    assert hojas["Movimientos"][0] == (*MOVIMIENTOS, "Teléfono de LUCG")
    assert hojas["Pendientes"][0] == (*PENDIENTES, "Teléfono de LUCG")


def test_movimientos_con_marca_hora_real_y_telefono_solo_en_novedades() -> None:
    filas = _hojas(_contenido())["Movimientos"][1:]

    assert filas == [
        (
            "LUCG-0002",
            None,
            "Entregado",
            datetime(2040, 3, 11, 15),
            "Registrada después",
            datetime(2040, 3, 12, 9),
            1,
            None,
            None,
            None,
            None,
            None,
        ),
        (
            "LUCG-0001",
            "REF-1",
            "Novedad",
            datetime(2040, 3, 12, 10),
            None,
            None,
            2,
            "Cliente ausente",
            1,
            datetime(2040, 3, 14),
            "Apartadó",
            TELEFONO,
        ),
    ]


def test_pendientes_dicen_fecha_limite_y_vencido() -> None:
    filas = _hojas(_contenido())["Pendientes"][1:]

    assert filas == [
        (
            "LUCG-0003",
            "REF-3",
            "Novedad reportada",
            datetime(2040, 3, 8, 8),
            datetime(2040, 3, 10, 18),
            "Sí",
            2,
            "Cliente ausente",
            1,
            datetime(2040, 3, 14),
            2,
            "Turbo",
            TELEFONO,
        ),
        (
            "LUCG-0004",
            "REF-4",
            "Recibido en bodega",
            datetime(2040, 3, 12, 8),
            "Sin plazo",
            "No",
            None,
            None,
            0,
            None,
            1,
            None,
            None,
        ),
    ]


def test_la_hoja_reporte_lleva_los_totales_congelados() -> None:
    assert _hojas(_contenido())["Reporte"] == [
        ("Cuenta", "Cuenta Ñandú S.A.S."),
        ("Día cubierto", datetime(2040, 3, 12)),
        ("Datos registrados hasta (hora de Bogotá)", datetime(2040, 3, 13, 6)),
        ("Recibidos en el día", 11),
        ("Entregados en el día", 7),
        ("Con novedad en el día", 5),
        ("Devueltos en el día", 0),
        ("Pendientes al cierre del día", 3),
        ("Vencidos", 1),
        ("Movimientos registrados después", 2),
        ("Correcciones", 4),
        ("Teléfono de LUCG", TELEFONO),
        ("Generado (hora de Bogotá)", datetime(2040, 3, 13, 7)),
        ("Los totales cuentan envíos, no bultos.", None),
    ]


def test_sin_telefono_no_existe_en_ninguna_hoja() -> None:
    hojas = _hojas(_contenido(telefono=None))

    assert hojas["Movimientos"][0] == MOVIMIENTOS
    assert hojas["Pendientes"][0] == PENDIENTES
    assert all("Teléfono" not in str(v) for filas in hojas.values() for f in filas for v in f)


@pytest.mark.parametrize(
    ("ultimo", "texto"),
    [
        (
            _utc(12, 22),
            "Atención: el último archivo de entregas de IMILE se cargó el 12/03/2040 17:00. "
            "Las entregas que falten saldrán en el siguiente reporte, con su fecha real.",
        ),
        (None, "Atención: aún no se ha cargado ningún archivo de entregas de IMILE."),
    ],
)
def test_el_aviso_de_datos_es_el_del_correo(ultimo: datetime | None, texto: str) -> None:
    contenido = _contenido(aviso_datos={"ultimo_archivo_en": ultimo})

    assert texto_aviso_datos(ContenidoDiario.model_validate(contenido)) == texto
    assert _hojas(contenido)["Reporte"][3] == ("Aviso de datos", texto)


def test_sin_aviso_de_datos_no_hay_texto() -> None:
    assert texto_aviso_datos(ContenidoDiario.model_validate(_contenido())) is None


def test_hojas_vacias() -> None:
    hojas = _hojas(_contenido(movimientos=[], pendientes=[]))

    assert [f[0] for f in hojas["Movimientos"][1:]] == ["Sin movimientos en este día."]
    assert [f[0] for f in hojas["Pendientes"][1:]] == ["Sin envíos pendientes."]


def test_sin_ids_internos_multa_no_derivables_ni_datos_personales() -> None:
    contenido = _contenido()
    texto = " ".join(str(v) for filas in _hojas(contenido).values() for f in filas for v in f)

    ids = [CUENTA_ID, NO_DERIVABLE_ID, *(uuid.UUID(int=n) for n in range(1, 5))]
    for dato in (*map(str, ids), "LUCG-ROTA", "multa", "Multa"):
        assert dato not in texto, dato
    # Las columnas son fijas: un campo de más en el contenido se rechaza, no llega al archivo.
    contenido["pendientes"][0]["destinatario"] = "Zuleima Destinataria"
    with pytest.raises(ValidationError):
        exportar_diario(contenido)


def test_referencia_y_cuenta_con_formula_quedan_como_texto() -> None:
    contenido = _contenido()
    contenido["cuenta"]["nombre"] = "=HIPERVINCULO()"
    contenido["movimientos"][1]["referencia"] = "=1+1\x00"
    contenido["pendientes"][0]["referencia"] = "@SUM(A1)"

    libro = _abrir(contenido)

    for celda, valor in (
        (libro["Movimientos"]["B3"], "=1+1"),
        (libro["Pendientes"]["B2"], "@SUM(A1)"),
        (libro["Reporte"]["B1"], "=HIPERVINCULO()"),
    ):
        assert (celda.data_type, celda.value) == ("s", valor)


def test_nombre_del_archivo() -> None:
    assert nombre_diario(date(2026, 12, 24)) == "reporte-diario-2026-12-24.xlsx"
