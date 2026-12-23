"""El reenvío de un ítem con conflicto contra la resolución del mismo conflicto (WR-03 de la revisión de 3.5).

Molde de `tests/hojas_ruta/test_concurrencia.py`: esta prueba hace COMMIT, porque solo así dos transacciones
compiten por el mismo candado. Lo sembrado queda en la base local (se limpia con `supabase db reset`); para no
dejar ruido en la bandeja, al final el conflicto queda DESCARTADO. La ficha del repartidor queda inactiva.

La resolución bloquea el conflicto (`FOR UPDATE`) y después el envío; el lote bloquea el envío de cada ítem
aceptado y, en el reenvío de otro ítem del mismo envío, tocaba el conflicto con `FOR UPDATE`: orden invertido,
deadlock. `previo` ya no espera el candado del conflicto: lo lee sin bloquear y cuenta el reenvío solo si
nadie lo está resolviendo (`skip locked`).
"""

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app.modules.conflictos.registro import PrevioConflicto, previo, registrar
from app.modules.envios.estados import EstadoOperativo
from app.modules.sync.comun import ContextoLote, evento_id_sync
from tests.fabricas import crear_actor, fijar_contexto
from tests.fabricas_bodega import crear_envio_bultos
from tests.recepcion.conftest import crear_cuenta_relacion
from tests.sync.conftest import item

ESPERA = "300ms"
_VECES = text("select veces from app.conflictos_sync where id = :id")
_BLOQUEAR = text("select id from app.conflictos_sync where id = :id for update")
_DESCARTAR = text(
    "update app.conflictos_sync set estado = 'DESCARTADO', resuelto_por = :u, resuelto_en = now(),"
    " motivo_resolucion = 'Prueba de concurrencia' where id = :id"
)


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


def _veces(engine: Engine, conflicto_id: uuid.UUID) -> int:
    with _sesion(engine) as s:
        n: int = s.execute(_VECES, {"id": conflicto_id}).scalar_one()
        return n


def test_reenvio_no_espera_el_conflicto_que_se_esta_resolviendo(engine: Engine) -> None:
    with _sesion(engine) as s:
        actores = {rol: crear_actor(s, rol) for rol in ("bodega", "coordinador", "superadministrador")}
        actores["repartidor"] = crear_actor(s, "repartidor", ficha_activa=False)
        cuenta = crear_cuenta_relacion(s, "DIRECTO")
        e = crear_envio_bultos(s, cuenta, n=1, estado=EstadoOperativo.DISPONIBLE_ASIGNACION, actores=actores)
        ctx = ContextoLote(
            actor=actores["repartidor"],
            hoja=None,
            dispositivo_id="tel-prueba-conflicto",
            revocado_en=None,
            ahora=datetime.now(UTC),
            lote_id=uuid.uuid4(),
        )
        i = item(e.bultos[0], id=uuid.uuid4())
        assert registrar(s, ctx, i, "NO_EN_TU_HOJA") is True
        s.commit()
    conflicto_id = evento_id_sync(ctx.actor, i.id)

    resolucion = _sesion(engine)  # el coordinador está resolviendo: tiene el conflicto bloqueado
    try:
        resolucion.execute(_BLOQUEAR, {"id": conflicto_id})
        with _sesion(engine, espera=True) as lote:  # antes: lock timeout (y deadlock con el envío)
            assert previo(lote, ctx, i) == PrevioConflicto("NO_EN_TU_HOJA", reutilizado=False)
            lote.commit()
        resolucion.execute(_DESCARTAR, {"u": actores["coordinador"], "id": conflicto_id})
        resolucion.commit()
    finally:
        resolucion.close()
    assert _veces(engine, conflicto_id) == 1  # el reenvío durante la resolución no se cuenta

    with _sesion(engine, espera=True) as lote:  # sin nadie resolviendo, el reenvío se cuenta
        assert previo(lote, ctx, i) == PrevioConflicto("NO_EN_TU_HOJA", reutilizado=False)
        lote.commit()
    assert _veces(engine, conflicto_id) == 2
