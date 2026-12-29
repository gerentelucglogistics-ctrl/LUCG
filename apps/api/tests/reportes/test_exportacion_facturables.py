"""Excel de la lista de facturables desde la lista leída (D-12 a D-14 de 4.2; D-15 de 5.1). Pruebas sin base.

Las primeras usan contenido de la versión 1, que no cambia; las de la versión 2 están al final.
"""

import uuid
from datetime import UTC, datetime
from io import BytesIO
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook

from app.modules.reportes.confirmacion import ListaLeida
from app.modules.reportes.contenido_facturables import ContenidoConValores, ContenidoFacturables
from app.modules.reportes.exportacion_facturables import exportar_facturables, nombre_facturables
from app.modules.reportes.libro import PESOS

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


def _lista(
    contenido: ContenidoFacturables | ContenidoConValores | None = None, *, confirmada: bool = False
) -> ListaLeida:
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
def test_la_version_1_sin_columnas_de_valor_ni_ids_internos(confirmada: bool) -> None:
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


# --- versión 2: con valores -------------------------------------------------------------------------------

VALORES = (
    "Peso (kg)",
    "Kilos adicionales",
    "Bultos adicionales",
    "Precio base",
    "Valor por kilos",
    "Valor por bultos",
    "Valor",
    "Aviso",
)


def _con_valor(
    n: int,
    hecho: datetime,
    municipio: str,
    sumandos: tuple[int, int, int] | None,
    *,
    peso_kg: str | None = None,
    sin_peso: bool = False,
    **otros: Any,
) -> dict[str, Any]:
    """Un facturable con (base, valor por kilos, valor por bultos), o sin tarifa."""
    base, kilos, bultos = sumandos or (None, None, None)
    return {
        **_facturable(n, hecho, municipio, 3, **otros),
        "peso_kg": peso_kg,
        "base": base,
        "kilos_adicionales": 3 if kilos else 0 if sumandos else None,
        "bultos_adicionales": 2 if sumandos else None,
        "valor_kilos": kilos,
        "valor_bultos": bultos,
        "valor": sum(sumandos) if sumandos else None,
        "sin_peso": sin_peso,
        "sin_tarifa": sumandos is None,
    }


def _devuelto_con_valor(n: int, valor: int | None, **otros: Any) -> dict[str, Any]:
    return {
        **_envio(n),
        "hecho_en": _utc(11, n, 15),
        "de_periodo_anterior": False,
        "motivo": "Dirección errada",
        "intentos": 3,
        "bultos": 2,
        "municipio": "Turbo",
        "peso_kg": None,
        "valor": valor,
        "sin_tarifa": False,
        **otros,
    }


def _contenido_v2(**cambios: Any) -> ContenidoConValores:
    base: dict[str, Any] = {
        "cuenta": {"id": CUENTA_ID, "nombre": "Cuenta Ñandú S.A.S."},
        "periodo": "2040-11",
        "evento_facturable": "ENTREGADO",
        "totales": {
            "envios": 4,
            "bultos_totales": 12,
            "bultos_entregados": 12,
            "de_periodo_anterior": 0,
            "por_revisar": 1,
            "devueltos": 3,
            "total": 38600,
            "total_entregas": 34600,
            "total_devoluciones": 4000,
            "devueltos_cobrados": 1,
            "sin_tarifa": 2,
            "sin_peso": 1,
        },
        "por_municipio": [],
        "facturables": [
            _con_valor(1, _utc(11, 1, 15), "Turbo", (8000, 2100, 3000), peso_kg="7.2"),
            _con_valor(2, _utc(11, 1, 16), "Turbo", (8000, 0, 2500), sin_peso=True),
            _con_valor(3, _utc(11, 2, 15), "Apartadó", None),
            _con_valor(4, _utc(11, 3, 15), "", (11000, 0, 0), peso_kg="10"),
        ],
        "por_revisar": [
            {
                **_envio(5),
                "hecho_en": _utc(11, 4, 15),
                "motivo": "YA_COBRADO_EN_OTRA_LISTA",
                "periodo_listado": "2040-10",
                "evento_id": EVENTO_ID,
            }
        ],
        "devueltos": [
            _devuelto_con_valor(6, 4000),
            _devuelto_con_valor(7, None),
            _devuelto_con_valor(8, None, sin_tarifa=True),
        ],
    }
    return ContenidoConValores.model_validate({**base, **cambios})


def _columna(filas: list[tuple[Any, ...]], titulo: str) -> list[Any]:
    i = filas[0].index(titulo)
    return [f[i] for f in filas[1:]]


def _suma(filas: list[tuple[Any, ...]], titulo: str) -> int:
    return sum(v for v in _columna(filas, titulo) if v is not None)


def test_los_valores_del_libro_suman_los_totales_del_resumen() -> None:
    hojas = _hojas(_lista(_contenido_v2()))
    resumen = dict(hojas["Resumen"])
    entregas = _suma(hojas["Facturables"], "Valor")
    devoluciones = _suma(hojas["Devueltos"], "Valor de la devolución")

    assert entregas == resumen["Total de entregas"] == 34600
    assert devoluciones == resumen["Total de devoluciones"] == 4000
    assert entregas + devoluciones == resumen["Total antes de impuestos"] == 38600
    assert _suma(hojas["Por municipio y fecha"], "Valor de entregas") == entregas
    partes = ("Precio base", "Valor por kilos", "Valor por bultos")
    assert sum(_suma(hojas["Facturables"], p) for p in partes) == entregas


def test_la_version_2_agrega_sus_columnas_al_final() -> None:
    hojas = _hojas(_lista(_contenido_v2()))

    assert list(hojas) == ["Resumen", "Facturables", "Por municipio y fecha", "Por revisar", "Devueltos"]
    assert hojas["Facturables"][0] == FACTURABLES + VALORES
    assert hojas["Por municipio y fecha"][0] == (*MUNICIPIO_Y_FECHA, "Valor de entregas")
    assert hojas["Por revisar"][0] == POR_REVISAR
    assert hojas["Devueltos"][0] == (*DEVUELTOS, "Valor de la devolución")
    assert [f[len(FACTURABLES) :] for f in hojas["Facturables"][1:]] == [
        (7.2, 3, 2, 8000, 2100, 3000, 13100, None),
        (None, 0, 2, 8000, 0, 2500, 10500, "Sin peso"),
        (None, None, None, None, None, None, None, "Sin tarifa"),
        (10, 0, 2, 11000, 0, 0, 11000, None),
    ]
    assert _columna(hojas["Por municipio y fecha"], "Valor de entregas") == [None, 23600, 11000]
    assert _columna(hojas["Devueltos"], "Valor de la devolución") == [4000, None, None]
    assert _columna(hojas["Por revisar"], "Motivo") == [
        "Ya se cobró su devolución en la lista de octubre de 2040"
    ]


def test_los_valores_son_numeros_con_formato_de_pesos() -> None:
    libro = _abrir(_lista(_contenido_v2()))

    def celdas(hoja: str, titulo: str) -> list[Any]:
        columna = next(c for c in libro[hoja][1] if c.value == titulo).column
        return [f[columna - 1] for f in libro[hoja].iter_rows(min_row=2)]

    con_valor = [
        *(
            c
            for t in ("Precio base", "Valor por kilos", "Valor por bultos", "Valor")
            for c in celdas("Facturables", t)
        ),
        *celdas("Por municipio y fecha", "Valor de entregas"),
        *celdas("Devueltos", "Valor de la devolución"),
        *(f[1] for f in libro["Resumen"].iter_rows() if str(f[0].value).startswith("Total")),
    ]
    numeros = [c for c in con_valor if c.value is not None]

    assert len(numeros) == 12 + 2 + 1 + 3
    assert {(c.data_type, c.number_format) for c in numeros} == {("n", PESOS)}


def test_el_resumen_con_valores() -> None:
    resumen = _hojas(_lista(_contenido_v2(), confirmada=True))["Resumen"]

    assert resumen[8:17] == [
        ("Devueltos", 3),
        ("Total antes de impuestos", 38600),
        ("Total de entregas", 34600),
        ("Total de devoluciones", 4000),
        ("Envíos sin tarifa", 2),
        ("Envíos sin peso", 1),
        ("Confirmada el (hora de Bogotá)", datetime(2040, 12, 2, 9)),
        ("Confirmada por", "Coordinadora Prueba"),
        ("Huella", HUELLA),
    ]
    assert resumen[-1] == (
        "Valores en pesos, antes de impuestos. No es una factura. Los envíos por revisar no suman.",
        None,
    )


def test_sin_ningun_valor_los_totales_van_vacios_y_no_en_cero() -> None:
    contenido = _contenido_v2()
    sin_valor = contenido.totales.model_copy(
        update={"total": None, "total_entregas": None, "total_devoluciones": None}
    )
    vacia = contenido.model_copy(update={"totales": sin_valor, "facturables": [], "devueltos": []})

    hojas = _hojas(_lista(vacia))

    resumen = dict(hojas["Resumen"])
    assert [resumen[f"Total {t}"] for t in ("antes de impuestos", "de entregas", "de devoluciones")] == [
        None
    ] * 3
    assert hojas["Facturables"][1][0] == "Sin envíos facturables en este mes."


def test_con_valores_un_nombre_con_formula_queda_como_texto() -> None:
    contenido = _contenido_v2(
        cuenta={"id": CUENTA_ID, "nombre": "=HIPERVINCULO()"},
        facturables=[_con_valor(1, _utc(11, 1, 15), "@SUM(A1)", (8000, 0, 0), referencia="=1+1")],
        devueltos=[_devuelto_con_valor(6, 4000, motivo="=2+2")],
    )

    libro = _abrir(_lista(contenido))

    for celda, valor in (
        (libro["Resumen"]["B1"], "=HIPERVINCULO()"),
        (libro["Facturables"]["B2"], "=1+1"),
        (libro["Facturables"]["E2"], "@SUM(A1)"),
        (libro["Por municipio y fecha"]["A2"], "@SUM(A1)"),
        (libro["Devueltos"]["E2"], "=2+2"),
    ):
        assert (celda.data_type, celda.value) == ("s", valor)


def test_nombre_del_archivo() -> None:
    assert nombre_facturables("2026-11", False) == "facturables-2026-11-borrador.xlsx"
    assert nombre_facturables("2026-11", True) == "facturables-2026-11.xlsx"
