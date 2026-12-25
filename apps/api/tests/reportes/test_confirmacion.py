"""Verificación previa, lectura y confirmación de la lista de facturables (D-14, D-15 de 4.2, ADR-036).

Todo corre en `sesion_lucg`, que se revierte: una lista confirmada de verdad no se puede borrar. Los hechos se
registran en 2040 con los ayudantes de `test_facturables` y `ahora` va siempre inyectada.
"""

import uuid
from datetime import datetime
from typing import Any

import pytest
import sentry_sdk
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import EstadoOperativo
from app.modules.recepcion.contenido import huella
from app.modules.reportes.confirmacion import ItemVerificacion, ListaLeida, obtener_lista, verificar
from app.modules.reportes.errores import IntegridadReporte
from app.modules.reportes.facturables import panorama
from tests.envios.conftest import Actores
from tests.fabricas import _sembrar_conflicto, crear_cuenta
from tests.reportes.test_facturables import (
    DIC,
    ENE,
    NOV,
    _confirmar,
    _corregir,
    _en,
    _entregado,
)

E = EstadoOperativo
ORDEN = [
    "MES_NO_TERMINADO",
    "MES_ANTERIOR_SIN_CONFIRMAR",
    "IMPORTACIONES_SIN_TERMINAR",
    "CONFLICTOS_ABIERTOS",
    "ENVIOS_POR_REVISAR",
]


@pytest.fixture
def cuenta(sesion_lucg: Session) -> uuid.UUID:
    return crear_cuenta(sesion_lucg)


@pytest.fixture
def cuenta_conector(sesion_lucg: Session) -> uuid.UUID:
    return crear_cuenta(sesion_lucg, f"IMILE facturables {uuid.uuid4().hex[:8]}")


def _items(s: Session, cuenta: uuid.UUID, periodo: str, ahora: datetime) -> dict[str, ItemVerificacion]:
    return {i.codigo: i for i in verificar(s, panorama(s, cuenta), periodo, ahora)}


def _leer(s: Session, cuenta: uuid.UUID, periodo: str, ahora: datetime) -> ListaLeida:
    return obtener_lista(s, cuenta, periodo, ahora=ahora)


def _importacion(s: Session, cuenta: uuid.UUID, estado: str) -> None:
    s.execute(
        text(
            "insert into app.importaciones (cuenta_id, tipo, sha256, ruta_storage, origen, estado)"
            " values (:c, 'ENTREGAS', :h, 'prueba', 'CLI', :e)"
        ),
        {"c": cuenta, "e": estado, "h": uuid.uuid4().hex * 2},
    )


# --- verificación previa ----------------------------------------------------------------------------------


def test_los_items_salen_en_orden_fijo_y_solo_bloquean_los_tres_primeros(
    sesion_lucg: Session, cuenta_conector: uuid.UUID
) -> None:
    s = sesion_lucg
    items = verificar(s, panorama(s, cuenta_conector), NOV, _en(12, 2))

    assert [i.codigo for i in items] == ORDEN
    assert [i.bloquea for i in items] == [True, True, True, False, False]
    assert [(i.cumplido, i.conteo, i.periodo) for i in items] == [(True, 0, None)] * 5


def test_sin_conector_no_hay_item_de_importaciones(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s, tipo="DIRECTO")
    _importacion(s, cuenta, "PENDIENTE")

    assert list(_items(s, cuenta, NOV, _en(12, 2))) == [c for c in ORDEN if c != "IMPORTACIONES_SIN_TERMINAR"]


@pytest.mark.parametrize(("ahora", "terminado"), [(_en(11, 30, 23, 59), False), (_en(12, 1, 0, 0), True)])
def test_el_mes_termina_a_las_cero_de_bogota(
    sesion_lucg: Session, cuenta: uuid.UUID, ahora: datetime, terminado: bool
) -> None:
    item = _items(sesion_lucg, cuenta, NOV, ahora)["MES_NO_TERMINADO"]

    assert (item.cumplido, item.conteo) == (terminado, int(not terminado))


def test_un_mes_anterior_con_facturables_bloquea_y_dice_el_mas_antiguo(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    ahora = _en(1, 2, anio=2041)
    # Octubre solo tiene un envío por revisar: sin facturables no bloquea.
    deshecho = _entregado(s, cuenta, _en(10, 5))
    _corregir(s, actores, deshecho, E.RECIBIDO_BODEGA, _en(10, 6))
    _entregado(s, cuenta, _en(12, 5))
    assert _items(s, cuenta, DIC, ahora)["MES_ANTERIOR_SIN_CONFIRMAR"].cumplido

    _entregado(s, cuenta, _en(11, 5))
    _entregado(s, cuenta, _en(11, 6))
    item = _items(s, cuenta, ENE, ahora)["MES_ANTERIOR_SIN_CONFIRMAR"]

    assert (item.cumplido, item.bloquea, item.conteo, item.periodo) == (False, True, 2, NOV)


def test_importaciones_y_conflictos_de_otra_cuenta_no_cuentan(
    sesion_lucg: Session, actores: Actores, cuenta_conector: uuid.UUID
) -> None:
    s = sesion_lucg
    otra = crear_cuenta(s, f"IMILE otra {uuid.uuid4().hex[:8]}")
    _entregado(s, otra, _en(11, 5))
    _importacion(s, otra, "PENDIENTE")
    _sembrar_conflicto(s, otra, actores["coordinador"])

    assert all(i.cumplido for i in verificar(s, panorama(s, cuenta_conector), NOV, _en(12, 2)))

    _entregado(s, cuenta_conector, _en(11, 5))
    _importacion(s, cuenta_conector, "PENDIENTE")
    _importacion(s, cuenta_conector, "PROCESANDO")
    _importacion(s, cuenta_conector, "COMPLETADA")
    _sembrar_conflicto(s, cuenta_conector, actores["coordinador"])
    items = _items(s, cuenta_conector, NOV, _en(12, 2))

    importaciones, conflictos = items["IMPORTACIONES_SIN_TERMINAR"], items["CONFLICTOS_ABIERTOS"]
    assert (importaciones.cumplido, importaciones.conteo) == (False, 2)
    assert (conflictos.cumplido, conflictos.conteo) == (False, 1)


# --- lectura ----------------------------------------------------------------------------------------------


def test_el_borrador_trae_la_verificacion_y_si_se_puede_confirmar(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    vacia = _leer(s, cuenta, NOV, _en(12, 2))
    assert (vacia.estado, vacia.puede_confirmar) == ("BORRADOR", False)

    _entregado(s, cuenta, _en(11, 5))
    deshecho = _entregado(s, cuenta, _en(11, 6))
    _corregir(s, actores, deshecho, E.RECIBIDO_BODEGA, _en(11, 7))
    leida = _leer(s, cuenta, NOV, _en(12, 2))

    assert (leida.estado, leida.puede_confirmar) == ("BORRADOR", True)
    assert (leida.confirmada_en, leida.confirmada_por_nombre, leida.corregidos_despues) == (None, None, ())
    assert leida.huella == huella(leida.contenido.model_dump(mode="json"))
    assert leida.items == verificar(s, panorama(s, cuenta), NOV, _en(12, 2))
    por_revisar = leida.items[-1]
    assert (por_revisar.codigo, por_revisar.cumplido, por_revisar.conteo) == ("ENVIOS_POR_REVISAR", False, 1)
    assert not _leer(s, cuenta, NOV, _en(11, 20)).puede_confirmar


def test_un_mes_confirmado_se_lee_de_lo_congelado(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    _entregado(s, cuenta, _en(11, 5))
    lista = _confirmar(s, actores, cuenta, NOV, _en(12, 2))
    antes = _leer(s, cuenta, NOV, _en(12, 3))

    _entregado(s, cuenta, _en(11, 28), _en(12, 4))
    despues = _leer(s, cuenta, NOV, _en(12, 5))

    assert antes == despues
    assert (antes.estado, antes.contenido, antes.items, antes.puede_confirmar) == (
        "CONFIRMADA",
        lista,
        (),
        False,
    )
    assert antes.huella == huella(lista.model_dump(mode="json"))
    assert (antes.confirmada_en, antes.confirmada_por_nombre) == (_en(12, 2), "Usuario de prueba")


def test_un_confirmado_que_se_deshace_sale_en_corregidos_despues(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    envio = _entregado(s, cuenta, _en(11, 5))
    lista = _confirmar(s, actores, cuenta, NOV, _en(12, 2))
    _corregir(s, actores, envio, E.RECIBIDO_BODEGA, _en(12, 3))

    leida = _leer(s, cuenta, NOV, _en(12, 4))

    assert leida.contenido == lista
    assert [(f.envio_id, f.periodo_listado) for f in leida.corregidos_despues] == [(envio, NOV)]


def test_un_contenido_que_no_cuadra_con_su_huella_no_se_entrega(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sesion_lucg
    s.execute(
        text(
            "insert into app.listas_facturables (cuenta_id, periodo, evento_facturable, contenido, huella,"
            " confirmada_por) values (:c, :p, 'ENTREGADO', '{}', :h, :u)"
        ),
        {"c": cuenta, "p": NOV, "h": "0" * 64, "u": actores["coordinador"]},
    )
    avisos: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(sentry_sdk, "capture_message", lambda m, **kw: avisos.append((m, kw)))

    with pytest.raises(IntegridadReporte):
        _leer(s, cuenta, NOV, _en(12, 3))

    assert avisos == [
        (
            "reportes: huella de lista de facturables no coincide",
            {"level": "error", "tags": {"periodo": NOV}},
        )
    ]
