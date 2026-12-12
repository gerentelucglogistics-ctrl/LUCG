"""Dos asignaciones simultáneas del mismo bulto a hojas distintas (fase 3.1, Pitfall 8, T-3.1-39).

Molde de `tests/envios/test_concurrencia.py`: estas pruebas hacen COMMIT, porque solo así dos transacciones
compiten por el mismo candado. Los eventos son inmutables y lo sembrado queda en la base local (se limpia con
`supabase db reset`); para no chocar con otras pruebas, cada ejecución crea su cuenta, su envío y sus
repartidores, y las fichas de los repartidores quedan **inactivas** (las pruebas de liquidación cuentan los
repartidores activos; la ficha inactiva no impide asignar a su hoja). Las placas sembradas empiezan por `Y` y
las de `placa_sintetica`, por `Z`: nunca chocan.

Orden de candados hoja (share) → envío (update): la segunda asignación espera el `FOR UPDATE` del envío
(`lock_timeout` la convierte en error observable); tras el commit de la primera, re-lee el bulto y responde
YA_ASIGNADO. Nunca quedan dos ASIGNADO seguidos del mismo bulto.
"""

import os
import random
import string
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.modules.envios.estados import EstadoOperativo
from app.modules.hojas_ruta.asignacion import asignar
from app.modules.hojas_ruta.esquemas import AsignacionIn
from tests.envios.conftest import Actores
from tests.fabricas import crear_actor, fijar_contexto
from tests.fabricas_bodega import crear_envio_bultos
from tests.fabricas_rutas import crear_hoja, crear_repartidor_con_usuario, vehiculo_apto
from tests.recepcion.conftest import crear_cuenta_relacion

ESPERA = "300ms"
AHORA = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)
_AL_AZAR = random.Random()  # noqa: S311 (datos de prueba, no criptografía)


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    e = create_engine(os.environ["DATABASE_URL"])  # rol lucg_api, sin BYPASSRLS
    yield e
    e.dispose()


def _sesion(engine: Engine, *, espera: bool = False) -> Session:
    """Sesión con transacción abierta y contexto interno coordinador; `espera` fija lock_timeout."""
    s = Session(engine)
    s.begin()
    fijar_contexto(s, "lucg", None, ["coordinador"])
    if espera:
        s.execute(text(f"set local lock_timeout = '{ESPERA}'"))
    return s


def _actores(s: Session) -> Actores:
    """Los roles de `ROLES_ACTOR` para las fábricas, con la ficha del repartidor inactiva."""
    actores = {rol: crear_actor(s, rol) for rol in ("bodega", "coordinador", "superadministrador")}
    return actores | {"repartidor": crear_actor(s, "repartidor", ficha_activa=False)}


def _placa() -> str:
    letras = "".join(_AL_AZAR.choices(string.ascii_uppercase, k=2))
    return f"Y{letras}{_AL_AZAR.randrange(1000):03d}"


def _hoja(s: Session) -> uuid.UUID:
    """Hoja de hoy de un repartidor nuevo con ficha inactiva (ver el docstring del módulo)."""
    r = crear_repartidor_con_usuario(s)
    vehiculo = vehiculo_apto(s, placa=_placa(), por_defecto=r.repartidor_id)
    hoja = crear_hoja(s, repartidor_id=r.repartidor_id, vehiculo_id=vehiculo)
    s.execute(text("update app.repartidores set activo = false where id = :r"), {"r": r.repartidor_id})
    return hoja


def _asignaciones(engine: Engine, bulto_id: uuid.UUID) -> list[str]:
    with _sesion(engine) as s:
        return list(
            s.execute(
                text(
                    "select tipo::text from app.eventos where bulto_id = :b"
                    " and tipo in ('ASIGNADO', 'DESASIGNADO') order by hora_servidor, id"
                ),
                {"b": bulto_id},
            ).scalars()
        )


def test_concurrencia_asignar_el_mismo_bulto_a_dos_hojas(engine: Engine) -> None:
    with _sesion(engine) as s:
        actores = _actores(s)
        cuenta = crear_cuenta_relacion(s, "DIRECTO")
        e = crear_envio_bultos(s, cuenta, n=1, estado=EstadoOperativo.DISPONIBLE_ASIGNACION, actores=actores)
        hoja_1, hoja_2 = _hoja(s), _hoja(s)
        s.commit()
    principal = Principal(user_id=str(actores["bodega"]), org_tipo="lucg", org_id=None, roles=["bodega"])
    datos = AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA)

    a = _sesion(engine)
    try:
        primero = asignar(a, principal, hoja_1, datos, str(uuid.uuid4()))
        # A tiene el envío bloqueado sin commit: B espera el FOR UPDATE hasta el lock_timeout.
        with _sesion(engine, espera=True) as b, pytest.raises(OperationalError, match="lock timeout"):
            asignar(b, principal, hoja_2, datos, str(uuid.uuid4()))
        a.commit()
    finally:
        a.close()
    assert primero.resultado == "ASIGNADO"

    with _sesion(engine, espera=True) as b, pytest.raises(ErrorDominio) as exc:
        asignar(b, principal, hoja_2, datos, str(uuid.uuid4()))
    assert (exc.value.codigo, exc.value.status) == ("YA_ASIGNADO", 409)
    assert exc.value.extra == {"hoja_ruta_id": str(hoja_1), "movible": True}
    assert _asignaciones(engine, e.bultos[0]) == ["ASIGNADO"]
