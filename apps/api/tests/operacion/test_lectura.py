"""Candidatos, historias e identidades de los indicadores (R53; D-10, D-12 de 4.3).

Todo corre en la transacción externa de `sesion_lucg` (coordinador) y se revierte. La base local puede tener
envíos de otras pruebas en 2040: sin filtro de cuenta se comprueba pertenencia, no igualdad.
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.modules.operacion.lectura import Lectura, candidatos, leer
from tests.fabricas import crear_cuenta
from tests.operacion.conftest import (
    DIA,
    MUNICIPIO,
    Ev,
    T,
    en,
    imile_entrega,
    llegada,
    mas,
    recepcion,
    sembrar,
    transferencia,
)

REPARTIDOR = uuid.uuid4()
HOJA = uuid.uuid4()
FIN = mas(2)


def _ids(s: Session, cuenta_id: uuid.UUID | None) -> list[uuid.UUID]:
    return [f.envio_id for f in candidatos(s, DIA, FIN, cuenta_id)]


def test_entra_por_recepcion_entrega_o_limite_por_separado(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    antes, despues = mas(-20), mas(20)
    por_recepcion = sembrar(s, cuenta, llegada(antes) + recepcion(DIA, REPARTIDOR, HOJA))
    por_transferencia = sembrar(
        s, cuenta, llegada(antes) + recepcion(antes, REPARTIDOR, HOJA) + transferencia(DIA, REPARTIDOR, HOJA)
    )
    por_entrega = sembrar(s, cuenta, llegada(antes) + imile_entrega(mas(1)))
    por_limite = sembrar(s, cuenta, llegada(antes), fecha_limite=en(mas(1), 23, 59))
    fuera = sembrar(s, cuenta, llegada(antes) + imile_entrega(despues), fecha_limite=en(despues))
    sin_nada = sembrar(s, cuenta, llegada(DIA))

    ids = _ids(s, cuenta)

    assert sorted(ids) == sorted([por_recepcion, por_transferencia, por_entrega, por_limite])
    assert fuera not in ids
    assert sin_nada not in ids


def test_con_las_tres_cosas_entra_una_vez(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    envio = sembrar(
        s,
        cuenta,
        llegada() + recepcion(DIA, REPARTIDOR, HOJA) + imile_entrega(mas(1)),
        fecha_limite=en(mas(1), 23, 59),
    )

    (fila,) = candidatos(s, DIA, FIN, cuenta)

    assert (fila.envio_id, fila.cuenta_id, fila.municipio_codigo) == (envio, cuenta, MUNICIPIO)
    assert fila.fecha_limite == en(mas(1), 23, 59)


def test_bordes_del_dia_de_bogota(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    siguiente = mas(3)

    def _entrega(hora: datetime) -> uuid.UUID:
        return sembrar(s, cuenta, [Ev(T.IMILE_ENTREGA, hora)])

    primera = _entrega(en(DIA, 0, 0))
    ultima = _entrega(en(FIN, 23, 59))
    _entrega(en(siguiente, 0, 0))
    _entrega(en(mas(-1), 23, 59))
    limite_dentro = sembrar(s, cuenta, fecha_limite=en(FIN, 23, 59))
    sembrar(s, cuenta, fecha_limite=en(siguiente, 0, 0))

    assert sorted(_ids(s, cuenta)) == sorted([primera, ultima, limite_dentro])


def test_sin_hora_del_dispositivo_vale_la_del_servidor(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    dentro = sembrar(s, cuenta, [Ev(T.CUSTODIA_REPARTIDOR, en(DIA), sin_hora=True)])
    sembrar(s, cuenta, [Ev(T.CUSTODIA_REPARTIDOR, en(mas(5)), sin_hora=True)])

    assert _ids(s, cuenta) == [dentro]


def test_por_cuenta_o_todas(sesion_lucg: Session) -> None:
    s = sesion_lucg
    una, otra = crear_cuenta(s), crear_cuenta(s)
    de_una = sembrar(s, una, imile_entrega(DIA))
    de_otra = sembrar(s, otra, imile_entrega(DIA))

    assert _ids(s, una) == [de_una]
    assert _ids(s, otra) == [de_otra]
    assert {de_una, de_otra} <= set(_ids(s, None))


def test_leer_entrega_los_pasos_y_cuenta_los_no_derivables(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    bueno = sembrar(
        s, cuenta, llegada() + recepcion(DIA, REPARTIDOR, HOJA), fecha_limite=en(mas(1), 23, 59)
    )
    # Un intento exitoso como primer evento no está en la matriz.
    roto = sembrar(s, cuenta, [Ev(T.INTENTO_EXITOSO, en(DIA))])
    filas = candidatos(s, DIA, FIN, cuenta)
    assert sorted(f.envio_id for f in filas) == sorted([bueno, roto])

    lectura = leer(s, filas)
    leidos = list(lectura)

    assert isinstance(lectura, Lectura)
    assert lectura.no_derivables == 1
    (envio,) = leidos
    assert (envio.envio_id, envio.cuenta_id, envio.municipio_codigo) == (bueno, cuenta, MUNICIPIO)
    assert envio.fecha_limite == en(mas(1), 23, 59)
    assert [p.evento.tipo for p in envio.pasos] == [
        T.IMILE_LLEGADA,
        T.CLASIFICADO,
        T.ASIGNADO,
        T.CUSTODIA_REPARTIDOR,
    ]
    assert envio.pasos[-1].hecho_en - envio.pasos[0].hecho_en == timedelta(hours=2)
    # Volver a recorrer la lectura no acumula el conteo.
    assert len(list(lectura)) == 1
    assert lectura.no_derivables == 1


def test_leer_sin_filas(sesion_lucg: Session) -> None:
    lectura = leer(sesion_lucg, [])
    assert list(lectura) == []
    assert lectura.no_derivables == 0
