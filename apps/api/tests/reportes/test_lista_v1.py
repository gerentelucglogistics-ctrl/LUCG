"""Una lista confirmada antes de la fase 5.1 (versión 1, sin valores) se sigue leyendo. Pruebas sin base.

`lista_facturables_v1.json` NO SE REGENERA NUNCA: se generó una vez, con datos ficticios, con el modelo de la
4.2 y representa lo que ya está congelado en la base. Si una prueba de aquí falla, el cambio rompe listas
confirmadas: se corrige el código, no la muestra ni la huella.
"""

import json
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from app.modules.recepcion.contenido import huella
from app.modules.reportes.confirmacion import ListaLeida
from app.modules.reportes.contenido_facturables import CodigoRevision, ContenidoFacturables
from app.modules.reportes.exportacion_facturables import exportar_facturables

MUESTRA: dict[str, Any] = json.loads(
    Path(__file__).with_name("lista_facturables_v1.json").read_text(encoding="utf-8")
)
# Repetida aquí: cambiar la muestra y su huella a la vez también falla.
HUELLA = "43e100c1ce6b4bf06427b663f4ad709d852e4fc57d01e6e99ec1ee14fcae2806"


def _hojas() -> dict[str, list[tuple[Any, ...]]]:
    lista = ListaLeida(
        estado="CONFIRMADA",
        contenido=ContenidoFacturables.model_validate(MUESTRA["contenido"]),
        huella=MUESTRA["huella"],
        confirmada_en=datetime(2040, 12, 2, 14, tzinfo=UTC),
        confirmada_por_nombre="Coordinadora Ficticia",
        items=(),
        puede_confirmar=False,
        corregidos_despues=(),
    )
    libro = load_workbook(BytesIO(exportar_facturables(lista, generado_en=datetime(2040, 12, 3, tzinfo=UTC))))
    return {h.title: list(h.iter_rows(values_only=True)) for h in libro.worksheets}


def test_la_huella_guardada_es_la_del_contenido() -> None:
    assert MUESTRA["huella"] == HUELLA
    assert huella(MUESTRA["contenido"]) == HUELLA


def test_el_modelo_actual_la_lee_sin_agregar_ni_quitar_nada() -> None:
    contenido = ContenidoFacturables.model_validate(MUESTRA["contenido"])

    assert contenido.version == 1
    assert contenido.model_dump(mode="json") == MUESTRA["contenido"]
    assert contenido.totales.model_dump() == {
        "envios": 4,
        "bultos_totales": 7,
        "bultos_entregados": 6,
        "de_periodo_anterior": 1,
        "por_revisar": 4,
        "devueltos": 2,
    }
    assert (len(contenido.facturables), len(contenido.devueltos)) == (4, 2)
    assert sorted(f.motivo for f in contenido.por_revisar) == sorted(
        [
            CodigoRevision.HECHO_CORREGIDO,
            CodigoRevision.CORREGIDO_TRAS_CONFIRMAR,
            CodigoRevision.HISTORIA_NO_LEGIBLE,
            CodigoRevision.FECHA_NO_CREIBLE,
        ]
    )


def test_su_excel_conserva_hojas_columnas_y_sin_valores() -> None:
    hojas = _hojas()

    assert {nombre: filas[0] for nombre, filas in hojas.items() if nombre != "Resumen"} == {
        "Facturables": (
            "Guía LUCG",
            "Referencia",
            "Fecha del hecho (hora de Bogotá)",
            "Marca",
            "Municipio",
            "Bultos totales",
            "Bultos entregados",
            "Intentos",
        ),
        "Por municipio y fecha": ("Municipio", "Fecha", "Envíos", "Bultos entregados"),
        "Por revisar": (
            "Guía LUCG",
            "Referencia",
            "Fecha del hecho (hora de Bogotá)",
            "Corregido el (hora de Bogotá)",
            "Motivo",
        ),
        "Devueltos": (
            "Guía LUCG",
            "Referencia",
            "Devuelto el (hora de Bogotá)",
            "Marca",
            "Motivo de la devolución",
            "Intentos",
            "Bultos",
            "Municipio",
        ),
    }
    assert list(hojas) == ["Resumen", "Facturables", "Por municipio y fecha", "Por revisar", "Devueltos"]
    assert [len(hojas[n]) - 1 for n in ("Facturables", "Por revisar", "Devueltos")] == [4, 4, 2]
    assert [etiqueta for etiqueta, _ in hojas["Resumen"]] == [
        "Cuenta",
        "Mes",
        "Estado",
        "Hecho que se factura",
        "Envíos facturables",
        "Bultos entregados",
        "De periodo anterior",
        "Por revisar",
        "Devueltos",
        "Confirmada el (hora de Bogotá)",
        "Confirmada por",
        "Huella",
        "Generado (hora de Bogotá)",
        "Sin valores. Los envíos por revisar y los devueltos no suman.",
    ]
    assert dict(hojas["Resumen"])["Huella"] == HUELLA
