"""Predicado único de «cuenta con conector» (fase 2.3, D-03): lo usan el listado y las relaciones."""

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.cuentas.servicio import usa_conector
from tests.fabricas import crear_cuenta, fijar_contexto


def _nombre(prefijo: str) -> str:
    return f"{prefijo} {uuid.uuid4().hex[:8]}"


def _importar(s: Session, cuenta: uuid.UUID) -> None:
    s.execute(
        text(
            "insert into app.importaciones (cuenta_id, tipo, sha256, ruta_storage, origen)"
            " values (:c, 'LLEGADA', repeat('b', 64), 'x/y.xlsx', 'CLI')"
        ),
        {"c": cuenta},
    )


def test_aliado_con_nombre_del_conector(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg, _nombre("IMILE Colombia"))
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    assert usa_conector(sesion_lucg, cuenta, "IMILE") is True


def test_aliado_con_importaciones_del_conector(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg, _nombre("Otro aliado"))
    _importar(sesion_lucg, cuenta)
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    assert usa_conector(sesion_lucg, cuenta, "IMILE") is True


def test_directo_con_nombre_del_conector_no_usa_conector(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg, _nombre("IMILE algo"), tipo="DIRECTO")
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    assert usa_conector(sesion_lucg, cuenta, "IMILE") is False


def test_aliado_sin_importaciones_no_usa_conector(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg, _nombre("Otro aliado"))
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    assert usa_conector(sesion_lucg, cuenta, "IMILE") is False


def test_cuenta_inexistente_no_usa_conector(sesion_lucg: Session) -> None:
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    assert usa_conector(sesion_lucg, uuid.uuid4(), "IMILE") is False
