"""Predicado único de «cuenta con conector» (fase 2.3, D-03): lo usan el listado y las relaciones."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.cuentas.errores import CuentaSinConector
from app.modules.cuentas.servicio import exigir_conector, usa_conector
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


# --- guarda de tres estados (fase 3.5.1; D-06, D-14) -------------------------------------------------------


@pytest.mark.parametrize(("prefijo", "importa"), [("IMILE Colombia", False), ("Otro aliado", True)])
def test_exigir_conector_deja_pasar_la_cuenta_que_lo_usa(
    sesion_lucg: Session, prefijo: str, importa: bool
) -> None:
    cuenta = crear_cuenta(sesion_lucg, _nombre(prefijo))
    if importa:
        _importar(sesion_lucg, cuenta)
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    exigir_conector(sesion_lucg, cuenta, "IMILE")


@pytest.mark.parametrize(
    ("prefijo", "tipo", "importa"),
    [
        ("Otro aliado", "ALIADO", False),
        ("IMILE directo", "DIRECTO", False),
        ("Directo con archivos", "DIRECTO", True),
    ],
)
def test_exigir_conector_rechaza_la_cuenta_que_no_lo_usa(
    sesion_lucg: Session, prefijo: str, tipo: str, importa: bool
) -> None:
    cuenta = crear_cuenta(sesion_lucg, _nombre(prefijo), tipo=tipo)
    if importa:
        _importar(sesion_lucg, cuenta)
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    with pytest.raises(CuentaSinConector) as e:
        exigir_conector(sesion_lucg, cuenta, "IMILE")
    assert (e.value.codigo, e.value.status) == ("CUENTA_SIN_CONECTOR", 409)


def test_exigir_conector_no_lanza_con_cuenta_inexistente(sesion_lucg: Session) -> None:
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    exigir_conector(sesion_lucg, uuid.uuid4(), "IMILE")


def test_exigir_conector_no_lanza_con_cuenta_oculta_por_rls(sesion_lucg: Session) -> None:
    """Oculta se comporta como inexistente: el 409 no revela que la cuenta existe (T-3.5.1-04)."""
    ajena = crear_cuenta(sesion_lucg, _nombre("Otro aliado"))
    propia = crear_cuenta(sesion_lucg, _nombre("Otro aliado"))
    fijar_contexto(sesion_lucg, "cuenta", propia, ["consulta"])
    exigir_conector(sesion_lucg, ajena, "IMILE")
    with pytest.raises(CuentaSinConector):  # la propia sí es visible: el contexto no vacía la lectura
        exigir_conector(sesion_lucg, propia, "IMILE")
