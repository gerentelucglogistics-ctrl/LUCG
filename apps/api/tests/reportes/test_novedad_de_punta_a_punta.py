"""R54 de punta a punta (D-16 de 4.3): la novedad registrada en el teléfono llega al Excel de la cuenta.

Entra por `POST /api/v1/sync/eventos` y se comprueba sobre los bytes guardados en Storage. El día es el de hoy
(la ruta de la prueba es la de hoy) y la cuenta, propia de la prueba, con un contrato que solo cubre hoy.
"""

import uuid
from collections.abc import Callable, Mapping
from datetime import date
from io import BytesIO
from typing import Any
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import fijar_contexto
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.reportes.archivo import procesar_reporte
from app.modules.reportes.diario import emitir
from tests import entregas
from tests.conftest import StorageFalso
from tests.novedades.conftest import (  # noqa: F401 (fixtures de pytest)
    FabricaEntrega,
    actores,
    api,
    cabeceras_telefono,
    contexto,
    en_poder,
    entrega_lista,
    hoja_a,
    item_novedad,
    operacion,
    principal_de,
    registrar_salida,
    sesion_lucg,
    sesiones_por_rol,
    telefono_registrado,
)
from tests.reportes.conftest import ahora_de, contratos_en_tramos
from tests.reportes.test_diario import fila
from tests.sync.conftest import enviar, lote, resultados

#: Teléfono de coordinación y celular del repartidor, ficticios.
TELEFONO = "+57 604 000 0000"
CELULAR = "3000000123"
NOTA = f"Portón cerrado, el repartidor deja su celular {CELULAR}"

_NOMBRES_DEL_REPARTIDOR = text(
    "select u.nombre, r.nombre from app.usuarios u join app.repartidores r on r.usuario_id = u.id"
    " where u.id = :u"
)


@pytest.fixture
def hoy(monkeypatch: pytest.MonkeyPatch) -> date:
    """El día de la prueba, fijado una vez; la cuenta de `entrega_lista` nace con el reporte encendido y un
    contrato que solo lo cubre a él."""
    dia = hoy_bogota()

    def _contrato(s: Session, cuenta_id: uuid.UUID, reglas: Mapping[str, Any]) -> None:
        contratos_en_tramos(s, cuenta_id, ((dia, dia, True),), reglas=[reglas])

    monkeypatch.setattr(entregas.conftest, "crear_contrato", _contrato)
    return dia


@pytest.mark.parametrize("telefono", [TELEFONO, ""], ids=["con_telefono", "sin_telefono"])
def test_la_novedad_del_telefono_llega_al_excel_de_la_cuenta(
    sesion_lucg: Session,  # noqa: F811
    api: TestClient,  # noqa: F811
    telefono_registrado: Callable[[str], dict[str, str]],  # noqa: F811
    hoy: date,
    entrega_lista: FabricaEntrega,  # noqa: F811
    storage_falso: StorageFalso,
    monkeypatch: pytest.MonkeyPatch,
    telefono: str,
) -> None:
    s = sesion_lucg
    monkeypatch.setattr(get_settings(), "telefono_coordinacion", telefono)
    lista = entrega_lista()
    h = telefono_registrado("repartidor_a")
    novedad, _ = item_novedad(lista, causa="AUSENTE", nota=NOTA)
    cuerpo = novedad.model_dump(mode="json")

    assert resultados(enviar(api, h, lote([cuerpo]))) == [("aceptado", None)]
    # El mismo ítem en otro lote: no registra otro intento.
    assert resultados(enviar(api, h, lote([cuerpo]))) == [("duplicado", None)]

    fijar_contexto(s, None)  # el contexto del worker
    emision = emitir(s, lista.cuenta_id, hoy, ahora=ahora_de(hoy))
    assert emision is not None
    procesar_reporte(s, emision.reporte_id)

    datos = storage_falso["reportes", fila(s, emision.reporte_id)["xlsx_ruta"]]
    libro = load_workbook(BytesIO(datos))
    encabezado, *filas = libro["Movimientos"].iter_rows(values_only=True)
    guia = s.execute(
        text("select guia_lucg from app.envios where id = :e"), {"e": lista.envio_id}
    ).scalar_one()
    causa = s.execute(text("select nombre from app.causas_novedad where codigo = 'AUSENTE'")).scalar_one()
    (renglon,) = [
        r
        for r in (dict(zip(encabezado, f, strict=True)) for f in filas)
        if r["Guía LUCG"] == guia and r["Movimiento"] == "Novedad"
    ]
    assert (renglon["Causa"], renglon["Intento"], renglon["Bultos"]) == (causa, 1, 2)

    reporte = dict(libro["Reporte"].iter_rows(values_only=True))
    # Todo el XML del libro, no solo las celdas: también propiedades, comentarios y hojas ocultas.
    with ZipFile(BytesIO(datos)) as z:
        todo = " ".join(z.read(n).decode() for n in z.namelist())
    if telefono:
        assert reporte["Teléfono de LUCG"] == renglon["Teléfono de LUCG"] == TELEFONO
    else:
        assert "Teléfono" not in todo

    assert causa in todo  # la búsqueda de abajo mira donde están los textos
    nombres = s.execute(_NOMBRES_DEL_REPARTIDOR, {"u": lista.actor}).one()
    for dato in (*nombres, CELULAR, NOTA, "Portón cerrado"):
        assert dato not in todo, dato
