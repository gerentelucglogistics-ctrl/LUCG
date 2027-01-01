"""Verificación previa, lectura y confirmación de la lista de facturables (D-14, D-15 de 4.2, ADR-036).

Todo corre en `sesion_lucg`, que se revierte: una lista confirmada de verdad no se puede borrar. Los hechos se
registran en 2040 con los ayudantes de `test_facturables` y `ahora` va siempre inyectada.
"""

import json
import uuid
from collections.abc import Callable, Iterator, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

import pytest
import sentry_sdk
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import EstadoOperativo
from app.modules.envios.pasos import Historia
from app.modules.recepcion.contenido import huella
from app.modules.reportes import confirmacion, facturables
from app.modules.reportes.confirmacion import (
    ItemVerificacion,
    ListaLeida,
    confirmar_lista,
    obtener_lista,
    verificar,
)
from app.modules.reportes.contenido_facturables import CodigoRevision
from app.modules.reportes.errores import (
    IntegridadReporte,
    ListaBloqueada,
    ListaCambio,
    ListaSinFacturables,
)
from app.modules.reportes.facturables import calcular_lista, lista_de, panorama
from app.modules.tarifas import precios
from tests.envios.conftest import Actores
from tests.fabricas import _sembrar_conflicto, crear_cuenta
from tests.fabricas_devoluciones import sembrar_lote
from tests.reportes.conftest import tarifa_hoy
from tests.reportes.test_facturables import (
    DIC,
    ENE,
    NOV,
    _confirmar,
    _corregir,
    _devuelto,
    _en,
    _entrega_imile,
    _entregado,
    _evento_crudo,
    _llegada,
    _recibir_devolucion,
)

E = EstadoOperativo
ORDEN = [
    "MES_NO_TERMINADO",
    "MES_ANTERIOR_SIN_CONFIRMAR",
    "IMPORTACIONES_SIN_TERMINAR",
    "CONFLICTOS_ABIERTOS",
    "ENVIOS_POR_REVISAR",
    "ENVIOS_SIN_TARIFA",
    "ENVIOS_SIN_PESO",
]


@pytest.fixture
def cuenta(sesion_lucg: Session) -> uuid.UUID:
    return crear_cuenta(sesion_lucg)


@pytest.fixture
def cuenta_conector(sesion_lucg: Session) -> uuid.UUID:
    return crear_cuenta(sesion_lucg, f"IMILE facturables {uuid.uuid4().hex[:8]}")


def _items(s: Session, cuenta: uuid.UUID, periodo: str, ahora: datetime) -> dict[str, ItemVerificacion]:
    return {i.codigo: i for i in _verificar(s, cuenta, periodo, ahora)}


def _verificar(s: Session, cuenta: uuid.UUID, periodo: str, ahora: datetime) -> tuple[ItemVerificacion, ...]:
    p = panorama(s, cuenta)
    return verificar(s, p, lista_de(p, periodo), ahora)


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
    items = _verificar(s, cuenta_conector, NOV, _en(12, 2))

    assert [i.codigo for i in items] == ORDEN
    assert [i.bloquea for i in items] == [True] * 3 + [False] * 4
    assert [(i.cumplido, i.conteo, i.periodo) for i in items] == [(True, 0, None)] * 7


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


def test_una_entrega_con_un_anio_errado_no_impide_confirmar(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    ahora = _en(12, 2)
    errada = _entregado(s, cuenta, _en(11, 5, anio=2002), _en(11, 6))
    buena = _entregado(s, cuenta, _en(11, 5))

    leida = _leer(s, cuenta, NOV, ahora)

    items = {i.codigo: i for i in leida.items}
    assert items["MES_ANTERIOR_SIN_CONFIRMAR"].cumplido and leida.puede_confirmar
    assert (items["ENVIOS_POR_REVISAR"].conteo, items["ENVIOS_POR_REVISAR"].bloquea) == (1, False)
    actor = actores["coordinador"]
    confirmar_lista(s, cuenta, NOV, huella_vista=leida.huella, actor_id=actor, ahora=ahora)
    contenido = _leer(s, cuenta, NOV, ahora).contenido
    assert [f.envio_id for f in contenido.facturables] == [buena]
    assert [f.envio_id for f in contenido.por_revisar] == [errada]


def test_importaciones_y_conflictos_de_otra_cuenta_no_cuentan(
    sesion_lucg: Session, actores: Actores, cuenta_conector: uuid.UUID
) -> None:
    s = sesion_lucg
    otra = crear_cuenta(s, f"IMILE otra {uuid.uuid4().hex[:8]}")
    _entregado(s, otra, _en(11, 5))
    _importacion(s, otra, "PENDIENTE")
    _sembrar_conflicto(s, otra, actores["coordinador"])

    assert all(i.cumplido for i in _verificar(s, cuenta_conector, NOV, _en(12, 2)))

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
    assert leida.items == _verificar(s, cuenta, NOV, _en(12, 2))
    por_revisar = {i.codigo: i for i in leida.items}["ENVIOS_POR_REVISAR"]
    assert (por_revisar.cumplido, por_revisar.conteo) == (False, 1)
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


# --- confirmar --------------------------------------------------------------------------------------------


def _confirmar_lista(
    s: Session,
    actores: Actores,
    cuenta: uuid.UUID,
    periodo: str,
    ahora: datetime,
    huella_vista: str | None = None,
) -> uuid.UUID:
    """Confirma lo que se ve en ese momento, salvo que se pida otra huella."""
    return confirmar_lista(
        s,
        cuenta,
        periodo,
        huella_vista=huella_vista or _leer(s, cuenta, periodo, ahora).huella,
        actor_id=actores["coordinador"],
        ahora=ahora,
    )


def _filas(s: Session, cuenta: uuid.UUID) -> tuple[int, int]:
    """(listas, renglones) de la cuenta."""
    listas, renglones = s.execute(
        text(
            "select (select count(*) from app.listas_facturables where cuenta_id = :c),"
            " (select count(*) from app.lista_facturable_envios where cuenta_id = :c)"
        ),
        {"c": cuenta},
    ).one()
    return listas, renglones


def test_confirmar_congela_la_lista_con_sus_renglones_y_la_audita(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    uno = _entregado(s, cuenta, _en(11, 5))
    dos = _entregado(s, cuenta, _en(11, 6))
    devuelto = _devuelto(s, actores, cuenta, _en(11, 9))
    vista = _leer(s, cuenta, NOV, _en(12, 2))

    lista_id = _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2), vista.huella)

    assert _filas(s, cuenta) == (1, 3)
    renglones = s.execute(
        text("select envio_id, clase, hecho_en from app.lista_facturable_envios where lista_id = :l"),
        {"l": lista_id},
    ).all()
    recibo = vista.contenido.devueltos[0].hecho_en
    assert {tuple(r) for r in renglones} == {
        (uno, "FACTURABLE", _en(11, 5)),
        (dos, "FACTURABLE", _en(11, 6)),
        (devuelto, "DEVUELTO", recibo),
    }
    fila = s.execute(
        text(
            "select evento_facturable, huella, confirmada_por, confirmada_en from app.listas_facturables"
            " where id = :l"
        ),
        {"l": lista_id},
    ).one()
    assert tuple(fila) == ("ENTREGADO", vista.huella, actores["coordinador"], _en(12, 2))
    leida = _leer(s, cuenta, NOV, _en(12, 3))
    assert (leida.estado, leida.contenido, leida.huella) == ("CONFIRMADA", vista.contenido, vista.huella)

    auditoria = s.execute(
        text(
            "select actor_id, objeto, objeto_id, valor_nuevo from app.auditoria"
            " where accion = 'LISTA_FACTURABLES_CONFIRMADA' and objeto_id = :l"
        ),
        {"l": lista_id},
    ).one()
    assert tuple(auditoria) == (
        actores["coordinador"],
        "listas_facturables",
        lista_id,
        {
            "cuenta_id": str(cuenta),
            "periodo": NOV,
            "huella": vista.huella,
            **vista.contenido.totales.model_dump(),
        },
    )


def test_si_el_borrador_cambio_no_se_confirma_nada(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    _entregado(s, cuenta, _en(11, 5))
    vista = _leer(s, cuenta, NOV, _en(12, 2)).huella
    _entregado(s, cuenta, _en(11, 6))

    with pytest.raises(ListaCambio):
        _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2), vista)

    assert _filas(s, cuenta) == (0, 0)


def test_con_bloqueos_no_se_confirma_y_los_dice(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    _entregado(s, cuenta, _en(10, 5))
    _entregado(s, cuenta, _en(11, 5))

    with pytest.raises(ListaBloqueada) as e:
        _confirmar_lista(s, actores, cuenta, NOV, _en(11, 20))

    assert e.value.extra == {
        "bloqueos": [
            {"codigo": "MES_NO_TERMINADO", "conteo": 1},
            {"codigo": "MES_ANTERIOR_SIN_CONFIRMAR", "conteo": 1},
        ]
    }
    assert _filas(s, cuenta) == (0, 0)


def test_un_mes_sin_facturables_no_se_confirma(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    _devuelto(s, actores, cuenta, _en(11, 9))

    with pytest.raises(ListaSinFacturables):
        _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2))

    assert _filas(s, cuenta) == (0, 0)


def test_confirmar_lo_ya_confirmado_devuelve_la_misma(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    _entregado(s, cuenta, _en(11, 5))
    primera = _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2))

    assert _confirmar_lista(s, actores, cuenta, NOV, _en(12, 3), "0" * 64) == primera
    assert _filas(s, cuenta) == (1, 1)


def test_un_confirmado_vuelto_a_entregar_en_otro_mes_no_entra_en_otra_lista(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    envio = _entregado(s, cuenta, _en(11, 5))
    _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2))
    _corregir(s, actores, envio, E.RECIBIDO_BODEGA, _en(12, 3))
    _corregir(s, actores, envio, E.ENTREGADO, _en(12, 4))
    otro = _entregado(s, cuenta, _en(12, 5))

    lista_id = _confirmar_lista(s, actores, cuenta, DIC, _en(1, 2, anio=2041))

    en_diciembre = s.execute(
        text("select envio_id from app.lista_facturable_envios where lista_id = :l"), {"l": lista_id}
    ).scalars()
    assert list(en_diciembre) == [otro]
    estados = s.execute(
        text("select distinct estado_facturacion::text from app.envios where cuenta_id = :c"),
        {"c": cuenta},
    ).scalars()
    assert list(estados) == ["FACTURABLE"]


def test_lo_no_derivable_congelado_en_por_revisar_no_se_repite_sin_un_evento_nuevo(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    _entregado(s, cuenta, _en(11, 4))
    envio = _entregado(s, cuenta, _en(11, 5))
    ultimo = _evento_crudo(s, envio, _en(11, 6))

    _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2))

    assert [f.evento_id for f in _leer(s, cuenta, NOV, _en(12, 3)).contenido.por_revisar] == [ultimo]
    assert calcular_lista(s, cuenta, DIC).por_revisar == []
    otro = _evento_crudo(s, envio, _en(12, 5))
    assert [f.evento_id for f in calcular_lista(s, cuenta, DIC).por_revisar] == [otro]


# --- valores y cobro único (D-13 y D-15 de 5.1, ADR-040 §8) -------------------------------------------------


def _renglones(s: Session, cuenta: uuid.UUID) -> dict[uuid.UUID, tuple[str, int | None, bool]]:
    filas = s.execute(
        text("select envio_id, clase, valor, cobrado from app.lista_facturable_envios where cuenta_id = :c"),
        {"c": cuenta},
    )
    return {f.envio_id: (f.clase, f.valor, f.cobrado) for f in filas}


def test_cada_renglon_guarda_el_valor_que_se_reviso(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    sin_tarifa = _entregado(s, cuenta, _en(11, 4))
    devuelto_sin_valor = _devuelto(s, actores, cuenta, _en(11, 8))
    tarifa_hoy(s, cuenta, base=8000, bulto_adicional=1500, devolucion=4000)
    entregado = _entregado(s, cuenta, _en(11, 5), bultos=2)
    devuelto = _devuelto(s, actores, cuenta, _en(11, 9))

    _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2))

    renglones = _renglones(s, cuenta)
    assert renglones == {
        sin_tarifa: ("FACTURABLE", None, True),
        entregado: ("FACTURABLE", 9500, True),
        devuelto_sin_valor: ("DEVUELTO", None, False),
        devuelto: ("DEVUELTO", 4000, True),
    }
    congelada = _leer(s, cuenta, NOV, _en(12, 3)).contenido
    assert {f.envio_id: f.valor for f in (*congelada.facturables, *congelada.devueltos)} == {
        envio: valor for envio, (_, valor, _) in renglones.items()
    }


def _otra_entrega(s: Session, cuenta: uuid.UUID, _: uuid.UUID) -> None:
    _entregado(s, cuenta, _en(11, 6))


def _otro_precio(s: Session, _: uuid.UUID, envio: uuid.UUID) -> None:
    s.execute(
        text("update app.precios_envio set total = 8001, base = 8001 where envio_id = :e"), {"e": envio}
    )


@pytest.mark.parametrize("cambio", [_otro_precio, _otra_entrega], ids=["precio", "envio_nuevo"])
def test_lo_que_cambia_antes_de_tener_los_candados_no_se_confirma(
    sesion_lucg: Session,
    actores: Actores,
    cuenta: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
    cambio: Callable[[Session, uuid.UUID, uuid.UUID], None],
) -> None:
    """El cambio ocurre después del primer cálculo: solo lo ve el que se hace con los candados tomados."""
    s = sesion_lucg
    tarifa_hoy(s, cuenta, base=8000)
    envio = _entregado(s, cuenta, _en(11, 5))
    vista = _leer(s, cuenta, NOV, _en(12, 2)).huella
    compartir = precios.compartir

    def cambiar_y_compartir(sesion: Session) -> None:
        monkeypatch.setattr(precios, "compartir", compartir)
        cambio(s, cuenta, envio)
        compartir(sesion)

    monkeypatch.setattr(precios, "compartir", cambiar_y_compartir)

    with pytest.raises(ListaCambio):
        _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2), vista)

    assert precios.compartir is compartir  # el cambio sí ocurrió
    assert _filas(s, cuenta) == (0, 0)


@pytest.mark.parametrize(("clase", "valor"), [("FACTURABLE", 8000), ("DEVUELTO", 4000)])
def test_un_envio_cobrado_en_otra_lista_lo_rechaza_la_base(
    sesion_lucg: Session,
    actores: Actores,
    cuenta: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
    clase: str,
    valor: int,
) -> None:
    """La red de la base, por si falla el código: el otro cobro aparece cuando ya no se vuelve a calcular."""
    s = sesion_lucg
    tarifa_hoy(s, cuenta, base=8000)
    envio = _entregado(s, cuenta, _en(11, 5))
    vista = _leer(s, cuenta, NOV, _en(12, 2)).huella
    real = confirmacion.verificar

    def cobrar_en_octubre(*args: Any) -> tuple[ItemVerificacion, ...]:
        items = real(*args)
        lista = s.execute(
            text(
                "insert into app.listas_facturables (cuenta_id, periodo, evento_facturable, contenido,"
                " huella, confirmada_por) values (:c, '2040-10', 'ENTREGADO', cast(:j as jsonb), :h, :u)"
                " returning id"
            ),
            {"c": cuenta, "j": json.dumps({}), "h": "0" * 64, "u": actores["coordinador"]},
        ).scalar_one()
        s.execute(
            text(
                "insert into app.lista_facturable_envios (lista_id, cuenta_id, envio_id, clase, hecho_en,"
                " valor) values (:l, :c, :e, :k, now(), :v)"
            ),
            {"l": lista, "c": cuenta, "e": envio, "k": clase, "v": valor},
        )
        return items

    monkeypatch.setattr(confirmacion, "verificar", cobrar_en_octubre)

    with pytest.raises(ListaCambio):
        _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2), vista)

    assert _filas(s, cuenta) == (1, 1)  # solo la de octubre
    assert _renglones(s, cuenta) == {envio: (clase, valor, True)}


def test_tras_confirmar_un_cambio_de_peso_no_mueve_el_precio(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    tarifa_hoy(s, cuenta, base=8000, kilos_incluidos=5, kilo_adicional=700)
    envio = _entregado(s, cuenta, _en(11, 5), peso_kg=Decimal("7"))
    _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2))

    s.execute(text("update app.envios set peso_kg = 20 where id = :e"), {"e": envio})
    r = precios.recalcular(s, envio, causa="PESO", actor_id=actores["coordinador"])

    assert r == precios.Recalculo(antes=9400, despues=9400, congelado=True)
    total = s.execute(text("select total from app.precios_envio where envio_id = :e"), {"e": envio})
    assert total.scalar_one() == 9400
    assert _renglones(s, cuenta)[envio] == ("FACTURABLE", 9400, True)


def test_sin_tarifa_y_sin_peso_avisan_y_no_impiden_confirmar(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    _entregado(s, cuenta, _en(11, 4))
    _devuelto(s, actores, cuenta, _en(11, 8))
    tarifa_hoy(s, cuenta, base=8000, kilo_adicional=700, kilos_incluidos=5)
    _entregado(s, cuenta, _en(11, 5))
    _entregado(s, cuenta, _en(12, 5))  # la de otro mes no cuenta
    leida = _leer(s, cuenta, NOV, _en(12, 2))
    avisos = {
        i.codigo: (i.cumplido, i.bloquea, i.conteo) for i in leida.items if i.codigo.startswith("ENVIOS_SIN")
    }

    assert avisos == {"ENVIOS_SIN_TARIFA": (False, False, 2), "ENVIOS_SIN_PESO": (False, False, 1)}
    assert leida.puede_confirmar
    with pytest.raises(ListaBloqueada) as e:
        _confirmar_lista(s, actores, cuenta, NOV, _en(11, 20))
    assert e.value.extra == {"bloqueos": [{"codigo": "MES_NO_TERMINADO", "conteo": 1}]}
    _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2), leida.huella)
    assert _filas(s, cuenta) == (1, 3)


def test_un_mes_con_solo_una_devolucion_cobrada_se_confirma_y_bloquea_al_siguiente(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    tarifa_hoy(s, cuenta, base=8000, devolucion=4000)
    devuelto = _devuelto(s, actores, cuenta, _en(11, 9))
    entregado = _entregado(s, cuenta, _en(12, 5))
    ahora = _en(1, 2, anio=2041)

    with pytest.raises(ListaBloqueada) as e:
        _confirmar_lista(s, actores, cuenta, DIC, ahora)
    assert e.value.extra == {"bloqueos": [{"codigo": "MES_ANTERIOR_SIN_CONFIRMAR", "conteo": 1}]}
    assert _items(s, cuenta, DIC, ahora)["MES_ANTERIOR_SIN_CONFIRMAR"].periodo == NOV

    leida = _leer(s, cuenta, NOV, ahora)
    assert (leida.puede_confirmar, leida.contenido.totales.envios) == (True, 0)
    _confirmar_lista(s, actores, cuenta, NOV, ahora, leida.huella)
    _confirmar_lista(s, actores, cuenta, DIC, ahora)

    assert _renglones(s, cuenta) == {
        devuelto: ("DEVUELTO", 4000, True),
        entregado: ("FACTURABLE", 8000, True),
    }


# --- lo confirmado que se corrige después -----------------------------------------------------------------


def test_una_devolucion_cobrada_que_se_deshace_se_avisa(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    tarifa_hoy(s, cuenta, base=8000, devolucion=4000)
    envio = _devuelto(s, actores, cuenta, _en(11, 9))
    otro = _devuelto(s, actores, cuenta, _en(11, 10))
    _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2))
    recibo = _leer(s, cuenta, NOV, _en(12, 3)).contenido.devueltos[0].hecho_en
    _corregir(s, actores, envio, E.RECIBIDO_BODEGA, _en(12, 3))

    (fila,) = _leer(s, cuenta, NOV, _en(12, 4)).corregidos_despues
    assert (fila.envio_id, fila.motivo, fila.periodo_listado) == (
        envio,
        CodigoRevision.CORREGIDO_TRAS_CONFIRMAR,
        NOV,
    )
    assert (fila.hecho_en, fila.corregido_en) == (recibo, _en(12, 3))
    assert calcular_lista(s, cuenta, DIC).por_revisar == [fila]

    # Entregado después, el aviso es el otro: ya se cobró como devolución.
    _corregir(s, actores, envio, E.ENTREGADO, _en(12, 5))
    assert _leer(s, cuenta, NOV, _en(12, 6)).corregidos_despues == ()
    assert [f.motivo for f in calcular_lista(s, cuenta, DIC).por_revisar] == [
        CodigoRevision.YA_COBRADO_EN_OTRA_LISTA
    ]
    assert _renglones(s, cuenta).keys() == {envio, otro}


def test_una_devolucion_cobrada_que_se_deshace_por_otro_bulto_se_avisa(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    """Un bulto devuelto y otro siniestrado se cobran como devolución; el siniestrado aparece."""
    s = sesion_lucg
    tarifa_hoy(s, cuenta, base=8000, devolucion=4000)
    envio, (devuelto, perdido) = _llegada(s, cuenta, bultos=2)
    _corregir(s, actores, envio, E.SINIESTRADO, _en(11, 7), bulto=perdido)
    sembrar_lote(s, cuenta, [devuelto], "CON_SALIDA", actor=actores["coordinador"])
    _recibir_devolucion(s, actores, envio, devuelto, _en(11, 9), _en(11, 9))
    _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2))
    assert _renglones(s, cuenta) == {envio: ("DEVUELTO", 4000, True)}
    _corregir(s, actores, envio, E.RECIBIDO_BODEGA, _en(12, 3), bulto=perdido)

    (fila,) = _leer(s, cuenta, NOV, _en(12, 4)).corregidos_despues
    assert (fila.envio_id, fila.motivo, fila.corregido_en) == (
        envio,
        CodigoRevision.CORREGIDO_TRAS_CONFIRMAR,
        _en(12, 3),
    )
    assert calcular_lista(s, cuenta, DIC).por_revisar == [fila]


def test_una_devolucion_cobrada_que_se_deshace_y_se_repite_no_se_avisa_ni_se_cobra_otra_vez(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    s = sesion_lucg
    tarifa_hoy(s, cuenta, base=8000, devolucion=4000)
    envio = _devuelto(s, actores, cuenta, _en(11, 9))
    _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2))
    _corregir(s, actores, envio, E.RECIBIDO_BODEGA, _en(12, 3))
    _corregir(s, actores, envio, E.DEVUELTO_REMITENTE, _en(12, 5))

    assert _leer(s, cuenta, NOV, _en(12, 6)).corregidos_despues == ()
    diciembre = calcular_lista(s, cuenta, DIC)
    assert (diciembre.por_revisar, diciembre.devueltos) == ([], [])


def test_una_entrega_deshecha_antes_de_cobrar_la_devolucion_no_se_avisa(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID
) -> None:
    """Tiene una CORRECCION, pero lo que se cobró sigue en pie."""
    s = sesion_lucg
    tarifa_hoy(s, cuenta, base=8000, devolucion=4000)
    envio, (bulto,) = _llegada(s, cuenta)
    _entrega_imile(s, envio, _en(11, 5))
    _corregir(s, actores, envio, E.RECIBIDO_BODEGA, _en(11, 6))
    sembrar_lote(s, cuenta, [bulto], "CON_SALIDA", actor=actores["coordinador"])
    _recibir_devolucion(s, actores, envio, bulto, _en(11, 9), _en(11, 9))
    _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2))

    assert _renglones(s, cuenta) == {envio: ("DEVUELTO", 4000, True)}
    assert _leer(s, cuenta, NOV, _en(12, 3)).corregidos_despues == ()
    assert calcular_lista(s, cuenta, DIC).por_revisar == []


def test_leer_un_mes_confirmado_no_repasa_lo_pendiente(
    sesion_lucg: Session, actores: Actores, cuenta: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sesion_lucg
    deshecho = _entregado(s, cuenta, _en(11, 5))
    _entregado(s, cuenta, _en(11, 6))
    _confirmar_lista(s, actores, cuenta, NOV, _en(12, 2))
    _corregir(s, actores, deshecho, E.RECIBIDO_BODEGA, _en(12, 3))
    de_diciembre = _entregado(s, cuenta, _en(12, 5))
    _confirmar_lista(s, actores, cuenta, DIC, _en(1, 2, anio=2041))
    _corregir(s, actores, de_diciembre, E.RECIBIDO_BODEGA, _en(1, 3, anio=2041))
    _entregado(s, cuenta, _en(1, 5, anio=2041))
    leidos: list[uuid.UUID] = []
    real = facturables.leer_historias

    def anotar(sesion: Session, ids: Sequence[uuid.UUID]) -> Iterator[Historia]:
        leidos.extend(ids)
        return real(sesion, ids)

    monkeypatch.setattr(facturables, "leer_historias", anotar)

    corregidos = _leer(s, cuenta, NOV, _en(1, 6, anio=2041)).corregidos_despues

    assert leidos == [deshecho]
    assert corregidos == tuple(f for f in panorama(s, cuenta).corregidos if f.periodo_listado == NOV)
    assert [f.envio_id for f in corregidos] == [deshecho]
