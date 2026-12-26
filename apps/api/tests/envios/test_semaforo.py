"""Horas de amarillo por cuenta (D-14 de 4.3): el umbral del contrato vigente o el de `ReglasContrato`."""

import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.modules.envios.errores import ReglasContratoInvalidas
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.semaforo import horas_amarillo_por_cuenta, nivel_de
from tests.fabricas import crear_contrato, crear_cuenta

LIMITE = datetime(2026, 12, 9, 23, 59, tzinfo=BOGOTA)


def _cuenta(s: Session, reglas: dict[str, Any] | None = None) -> uuid.UUID:
    cuenta = crear_cuenta(s)
    if reglas is not None:
        crear_contrato(s, cuenta, reglas)
    return cuenta


def test_cada_cuenta_sale_con_las_horas_de_su_contrato(sesion_lucg: Session) -> None:
    de_24 = _cuenta(sesion_lucg, {"semaforo_amarillo_horas": 24})
    de_6 = _cuenta(sesion_lucg, {"semaforo_amarillo_horas": 6})
    assert horas_amarillo_por_cuenta(sesion_lucg, [de_24, de_6]) == {de_24: 24, de_6: 6}


def test_sin_contrato_o_sin_la_clave_sale_el_defecto(sesion_lucg: Session) -> None:
    sin_contrato = _cuenta(sesion_lucg)
    sin_clave = _cuenta(sesion_lucg, {"plazo_dias": 2})
    horas = horas_amarillo_por_cuenta(sesion_lucg, [sin_contrato, sin_clave])
    assert horas == {sin_contrato: 24, sin_clave: 24}


def test_lista_vacia_no_consulta() -> None:
    sin_base = Session()  # sin conexión: una consulta fallaría
    assert horas_amarillo_por_cuenta(sin_base, []) == {}


@pytest.mark.parametrize("valor", ["6", True, 0, -1, 6.5])
def test_horas_mal_tipadas_en_el_contrato_son_error_de_dominio(sesion_lucg: Session, valor: object) -> None:
    cuenta = _cuenta(sesion_lucg, {"semaforo_amarillo_horas": valor})
    with pytest.raises(ReglasContratoInvalidas):
        horas_amarillo_por_cuenta(sesion_lucg, [cuenta])


def test_nivel_de_usa_las_horas_dadas() -> None:
    ahora = LIMITE - timedelta(hours=10)
    assert nivel_de(LIMITE, 24, ahora) == "alerta"
    assert nivel_de(LIMITE, 6, ahora) == "ok"
    assert nivel_de(None, 24, ahora) is None
