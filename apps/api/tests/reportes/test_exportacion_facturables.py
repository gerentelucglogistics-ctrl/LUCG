"""Excel de la lista de facturables desde la lista leída (fase 4.2, D-12 a D-14 y D-16). Pruebas sin base."""

import uuid
from datetime import UTC, datetime
from io import BytesIO
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook

from app.modules.reportes.confirmacion import ListaLeida
from app.modules.reportes.contenido_facturables import ContenidoFacturables
from app.modules.reportes.exportacion_facturables import exportar_facturables, nombre_facturables

HUELLA = "a" * 64
GENERADO = datetime(2040, 12, 3, 15, tzinfo=UTC)
CUENTA_ID = uuid.UUID(int=0xC0C0)
EVENTO_ID = uuid.UUID(int=0xE0E0)
FACTURABLES = (
    "Guía LUCG",
    "Referencia",
    "Fecha del hecho (hora de Bogotá)",
    "Marca",
    "Municipio",
    "Bultos totales",
    "Bultos entregados",
    "Intentos",
)
MUNICIPIO_Y_FECHA = ("Municipio", "Fecha", "Envíos", "Bultos entregados")
POR_REVISAR = (
    "Guía LUCG",
    "Referencia",
    "Fecha del hecho (hora de Bogotá)",
    "Corregido el (hora de Bogotá)",
    "Motivo",
)
DEVUELTOS = (
    "Guía LUCG",
    "Referencia",
    "Devuelto el (hora de Bogotá)",
    "Marca",
    "Motivo de la devolución",
    "Intentos",
    "Bultos",
    "Municipio",
)


def _utc(mes: int, dia: int, hora: int) -> datetime:
    return datetime(2040, mes, dia, hora, tzinfo=UTC)


def _envio(n: int) -> dict[str, Any]:
    return {"envio_id": uuid.UUID(int=n), "guia_lucg": f"LUCG-{n:04d}", "referencia": f"REF-{n}"}


def _facturable(n: int, hecho: datetime, municipio: str, entregados: int, **otros: Any) -> dict[str, Any]:
    return {
        **_envio(n),
        "hecho_en": hecho,
        "de_periodo_anterior": False,
        "municipio": municipio,
        "bultos_totales": 3,
        "bultos_entregados": entregados,
        "intentos": 1,
        **otros,
    }


def _contenido(**cambios: Any) -> ContenidoFacturables:
    base: dict[str, Any] = {
        "cuenta": {"id": CUENTA_ID, "nombre": "Cuenta Ñandú S.A.S."},
        "periodo": "2040-11",
        "evento_facturable": "ENTREGADO",
        "totales": {
            "envios": 4,
            "bultos_totales": 12,
            "bultos_entregados": 9,
            "de_periodo_anterior": 1,
            "por_revisar": 3,
            "devueltos": 1,
        },
        "por_municipio": [],
        "facturables": [
            # 2040-11-02 03:00 UTC es el 1 de noviembre en Bogotá.
            _facturable(1, _utc(11, 2, 3), "Turbo", 3),
            _facturable(2, _utc(11, 1, 15), "Turbo", 2),
            _facturable(3, _utc(11, 5, 15), "Apartadó", 3),
            _facturable(4, _utc(10, 30, 15), "", 1, de_periodo_anterior=True, referencia=None),
        ],
        "por_revisar": [
            {
                **_envio(5),
                "hecho_en": _utc(11, 3, 15),
                "corregido_en": _utc(11, 4, 15),
                "motivo": "HECHO_CORREGIDO",
                "estado_corregido": "ENTREGADO",
                "evento_id": EVENTO_ID,
            },
            {
                **_envio(6),
                "hecho_en": _utc(10, 3, 15),
                "corregido_en": _utc(11, 4, 15),
                "motivo": "CORREGIDO_TRAS_CONFIRMAR",
                "periodo_listado": "2040-10",
                "evento_id": EVENTO_ID,
            },
            {**_envio(7), "motivo": "HISTORIA_NO_LEGIBLE", "evento_id": EVENTO_ID},
            {
                **_envio(9),
                "hecho_en": datetime(2002, 11, 5, 15, tzinfo=UTC),
                "motivo": "FECHA_NO_CREIBLE",
                "evento_id": EVENTO_ID,
            },
        ],
        "devueltos": [
            {
                **_envio(8),
                "hecho_en": _utc(10, 20, 15),
                "de_periodo_anterior": True,
                "motivo": "Dirección errada",
                "intentos": 3,
                "bultos": 2,
                "municipio": "Turbo",
            }
        ],
    }
    return ContenidoFacturables.model_validate({**base, **cambios})


def _vacio() -> ContenidoFacturables:
    ceros = dict.fromkeys(
        ("envios", "bultos_totales", "bultos_entregados", "de_periodo_anterior", "por_revisar", "devueltos"),
        0,
    )
    return _contenido(totales=ceros, facturables=[], por_revisar=[], devueltos=[])


def _lista(contenido: ContenidoFacturables | None = None, *, confirmada: bool = False) -> ListaLeida:
    return ListaLeida(
        estado="CONFIRMADA" if confirmada else "BORRADOR",
        contenido=contenido or _contenido(),
        huella=HUELLA,
        confirmada_en=_utc(12, 2, 14) if confirmada else None,
        confirmada_por_nombre="Coordinadora Prueba" if confirmada else None,
        items=(),
        puede_confirmar=not confirmada,
        corregidos_despues=(),
    )


def _abrir(lista: ListaLeida) -> Workbook:
    return load_workbook(BytesIO(exportar_facturables(lista, generado_en=GENERADO)))


def _hojas(lista: ListaLeida) -> dict[str, list[tuple[Any, ...]]]:
    return {h.title: list(h.iter_rows(values_only=True)) for h in _abrir(lista).worksheets}


def _texto(hojas: dict[str, list[tuple[Any, ...]]]) -> str:
    return " ".join(str(v) for filas in hojas.values() for f in filas for v in f if v is not None)


def test_cinco_hojas_en_orden_con_sus_columnas() -> None:
    hojas = _hojas(_lista())

    assert list(hojas) == ["Resumen", "Facturables", "Por municipio y fecha", "Por revisar", "Devueltos"]
    assert hojas["Facturables"][0] == FACTURABLES
    assert hojas["Por municipio y fecha"][0] == MUNICIPIO_Y_FECHA
    assert hojas["Por revisar"][0] == POR_REVISAR
    assert hojas["Devueltos"][0] == DEVUELTOS


def test_una_fila_por_envio_con_la_fecha_real_en_bogota_y_la_marca() -> None:
    assert _hojas(_lista())["Facturables"][1:] == [
        ("LUCG-0004", None, datetime(2040, 10, 30, 10), "De periodo anterior", None, 3, 1, 1),
        ("LUCG-0002", "REF-2", datetime(2040, 11, 1, 10), None, "Turbo", 3, 2, 1),
        ("LUCG-0001", "REF-1", datetime(2040, 11, 1, 22), None, "Turbo", 3, 3, 1),
        ("LUCG-0003", "REF-3", datetime(2040, 11, 5, 10), None, "Apartadó", 3, 3, 1),
    ]


def test_por_municipio_y_fecha_suma_lo_mismo_que_facturables_y_resumen() -> None:
    hojas = _hojas(_lista())
    agregadas = hojas["Por municipio y fecha"][1:]

    assert agregadas == [
        ("Apartadó", datetime(2040, 11, 5), 1, 3),
        ("Turbo", datetime(2040, 11, 1), 2, 5),
        (None, datetime(2040, 10, 30), 1, 1),
    ]
    resumen = dict(hojas["Resumen"])
    detalle = hojas["Facturables"][1:]
    assert sum(f[2] for f in agregadas) == len(detalle) == resumen["Envíos facturables"] == 4
    assert sum(f[3] for f in agregadas) == sum(f[6] for f in detalle) == resumen["Bultos entregados"] == 9


def test_el_borrador_dice_que_puede_cambiar_y_no_lleva_confirmacion_ni_huella() -> None:
    hojas = _hojas(_lista())

    assert hojas["Resumen"] == [
        ("Cuenta", "Cuenta Ñandú S.A.S."),
        ("Mes", "noviembre de 2040"),
        ("Estado", "Borrador: puede cambiar hasta que se confirme"),
        ("Hecho que se factura", "Entregado"),
        ("Envíos facturables", 4),
        ("Bultos entregados", 9),
        ("De periodo anterior", 1),
        ("Por revisar", 3),
        ("Devueltos", 1),
        ("Generado (hora de Bogotá)", datetime(2040, 12, 3, 10)),
        ("Sin valores. Los envíos por revisar y los devueltos no suman.", None),
    ]
    assert HUELLA not in _texto(hojas)
    assert "Confirmada" not in _texto(hojas)


def test_la_confirmada_dice_quien_cuando_y_la_huella() -> None:
    resumen = _hojas(_lista(confirmada=True))["Resumen"]

    assert resumen[2] == ("Estado", "Confirmada")
    assert resumen[9:13] == [
        ("Confirmada el (hora de Bogotá)", datetime(2040, 12, 2, 9)),
        ("Confirmada por", "Coordinadora Prueba"),
        ("Huella", HUELLA),
        ("Generado (hora de Bogotá)", datetime(2040, 12, 3, 10)),
    ]
    assert resumen[-1] == ("Sin valores. Los envíos por revisar y los devueltos no suman.", None)


def test_por_revisar_con_las_frases_de_cada_motivo() -> None:
    assert _hojas(_lista())["Por revisar"][1:] == [
        (
            "LUCG-0009",
            "REF-9",
            datetime(2002, 11, 5, 10),
            None,
            "Su fecha no es correcta: muy antigua o posterior a su registro",
        ),
        (
            "LUCG-0006",
            "REF-6",
            datetime(2040, 10, 3, 10),
            datetime(2040, 11, 4, 10),
            "Ya incluido en la lista de octubre de 2040 y corregido después",
        ),
        (
            "LUCG-0005",
            "REF-5",
            datetime(2040, 11, 3, 10),
            datetime(2040, 11, 4, 10),
            "Se corrigió: Entregado",
        ),
        ("LUCG-0007", "REF-7", None, None, "No se pudo leer su historia"),
    ]


def test_los_devueltos_van_en_su_hoja() -> None:
    assert _hojas(_lista())["Devueltos"][1:] == [
        (
            "LUCG-0008",
            "REF-8",
            datetime(2040, 10, 20, 10),
            "De periodo anterior",
            "Dirección errada",
            3,
            2,
            "Turbo",
        )
    ]


def test_hojas_vacias() -> None:
    hojas = _hojas(_lista(_vacio()))

    for nombre, texto in (
        ("Facturables", "Sin envíos facturables en este mes."),
        ("Por municipio y fecha", "Sin envíos facturables en este mes."),
        ("Por revisar", "Sin envíos por revisar."),
        ("Devueltos", "Sin envíos devueltos en este mes."),
    ):
        assert [f[0] for f in hojas[nombre][1:]] == [texto], nombre


@pytest.mark.parametrize("confirmada", [False, True])
def test_sin_columnas_de_valor_ni_ids_internos(confirmada: bool) -> None:
    hojas = _hojas(_lista(confirmada=confirmada))
    encabezados = [str(v) for n, filas in hojas.items() if n != "Resumen" for v in filas[0]]
    encabezados += [str(f[0]) for f in hojas["Resumen"][:-1]]

    for titulo in encabezados:
        for prohibido in ("precio", "monto", "flete", "tarifa", "total a pagar", "valor"):
            assert prohibido not in titulo.lower(), titulo
    texto = _texto(hojas)
    for dato in (CUENTA_ID, EVENTO_ID, *(uuid.UUID(int=n) for n in range(1, 9))):
        assert str(dato) not in texto, dato


def test_un_texto_con_formula_queda_como_texto() -> None:
    contenido = _contenido(
        cuenta={"id": CUENTA_ID, "nombre": "=HIPERVINCULO()"},
        facturables=[_facturable(1, _utc(11, 1, 15), "@SUM(A1)", 3, referencia="=1+1\x00")],
    )

    libro = _abrir(_lista(contenido))

    for celda, valor in (
        (libro["Facturables"]["B2"], "=1+1"),
        (libro["Facturables"]["E2"], "@SUM(A1)"),
        (libro["Por municipio y fecha"]["A2"], "@SUM(A1)"),
        (libro["Resumen"]["B1"], "=HIPERVINCULO()"),
    ):
        assert (celda.data_type, celda.value) == ("s", valor)


def test_nombre_del_archivo() -> None:
    assert nombre_facturables("2026-11", False) == "facturables-2026-11-borrador.xlsx"
    assert nombre_facturables("2026-11", True) == "facturables-2026-11.xlsx"
