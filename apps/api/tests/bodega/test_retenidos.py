"""Vista de retenidos (fase 2.5, D-18; RESEARCH Patrón 5).

Un renglón por bulto BLOQUEADO_BODEGA con su bloqueo vigente (el último BLOQUEADO del bulto): motivo, quién,
desde y días retenido (días calendario de America/Bogota, con `ahora` inyectable). «desde» no se puede fijar
en el pasado (ADR-011: la hora del evento que cambia la proyección es >= now()), así que los días se prueban
moviendo `ahora` y, para el cambio de día en Bogotá, con `dias_retenido` directamente.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.bodega.bloqueos import desbloquear, retener
from app.modules.bodega.esquemas import DesbloqueoIn, RetencionIn, RetenidoOut
from app.modules.bodega.retenidos import dias_retenido, listar_retenidos
from tests.envios.conftest import Actores
from tests.fabricas_bodega import EnvioBultos, crear_conteo, crear_envio_bultos, renglon_conteo
from tests.fabricas_devoluciones import sembrar_por_devolver
from tests.recepcion.conftest import crear_cuenta_relacion

HORA = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)


@pytest.fixture
def bodega(actores: Actores) -> Principal:
    return Principal(user_id=str(actores["bodega"]), org_tipo="lucg", org_id=None, roles=["bodega"])


@pytest.fixture
def coordinador(actores: Actores) -> Principal:
    return Principal(user_id=str(actores["coordinador"]), org_tipo="lucg", org_id=None, roles=["coordinador"])


def _retener(
    s: Session, p: Principal, e: EnvioBultos, motivo: str = "RETENIDO_POR_CUENTA", **kw: object
) -> None:
    datos = RetencionIn.model_validate(
        {"envio_id": e.envio_id, "motivo": motivo, "hora_dispositivo": HORA, **kw}
    )
    retener(s, p, datos=datos, clave=str(uuid.uuid4()))


def _listar(s: Session, cuenta_id: uuid.UUID | None, **kw: object) -> list[RetenidoOut]:
    args: dict[str, object] = {"motivo": None, "posicion": 0, "limite": 100, **kw}
    return listar_retenidos(s, cuenta_id=cuenta_id, **args).renglones  # type: ignore[arg-type]


def _nombre(s: Session, usuario: uuid.UUID) -> str:
    nombre: str = s.execute(
        text("select nombre from app.usuarios where id = :u"), {"u": usuario}
    ).scalar_one()
    return nombre


def test_retenidos_con_motivo_quien_y_dias(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega: Principal,
) -> None:
    s = sesion_lucg
    viejo = crear_envio_bultos(s, cuenta_directo, n=1, actores=actores)
    _retener(s, bodega, viejo, observacion="La cuenta lo pidió")
    nuevo = crear_envio_bultos(s, cuenta_directo, n=1, actores=actores)
    conteo = crear_conteo(s, actores["coordinador"], [renglon_conteo(nuevo, 0)])
    datos = RetencionIn(
        bulto_id=nuevo.bultos[0], motivo="NO_UBICADO", conteo_id=conteo, hora_dispositivo=HORA
    )
    retener(s, bodega, datos=datos, clave=str(uuid.uuid4()))
    r = listar_retenidos(s, cuenta_id=cuenta_directo, motivo=None, posicion=0, limite=100)
    assert r.total == 2
    a, b = r.renglones
    assert (a.bulto_id, b.bulto_id) == (viejo.bultos[0], nuevo.bultos[0])  # por `desde`
    assert (a.envio_id, a.codigo, a.cuenta_id) == (viejo.envio_id, viejo.codigos[0], cuenta_directo)
    assert a.guia_lucg and a.cuenta
    assert (a.motivo, a.observacion, a.dias_retenido) == ("RETENIDO_POR_CUENTA", "La cuenta lo pidió", 0)
    assert a.motivo_nombre == "Retenido por solicitud de la cuenta"
    assert (b.motivo, b.observacion, b.dias_retenido) == ("NO_UBICADO", None, 0)
    assert b.motivo_nombre == "No ubicado en conteo"
    assert a.retenido_por == b.retenido_por == _nombre(s, actores["bodega"])
    assert a.desde < b.desde and a.desde.tzinfo is not None
    # Con `ahora` inyectado tres días después: tres días calendario de Bogotá.
    tres = _listar(s, cuenta_directo, ahora=b.desde + timedelta(days=3))
    assert [x.dias_retenido for x in tres] == [3, 3]
    # Sin zona en el envío: propone la única zona activa del municipio.
    assert a.zona_actual is None and a.zona_propuesta is not None and a.zona_propuesta.id == zona_activa


def test_retenidos_zona_actual(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega: Principal,
) -> None:
    from app.modules.envios.estados import EstadoOperativo

    e = crear_envio_bultos(
        sesion_lucg, cuenta_directo, n=1, estado=EstadoOperativo.DISPONIBLE_ASIGNACION, actores=actores
    )
    _retener(sesion_lucg, bodega, e)
    (r,) = _listar(sesion_lucg, cuenta_directo)
    assert r.zona_actual is not None and r.zona_actual.id == zona_activa
    assert r.zona_propuesta is not None and r.zona_propuesta.id == zona_activa


def test_retenidos_filtro_por_cuenta_y_motivo(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    otra_cuenta = crear_cuenta_relacion(s, "DIRECTO")
    mio = crear_envio_bultos(s, cuenta_directo, n=1, actores=actores)
    ajeno = crear_envio_bultos(s, otra_cuenta, n=2, actores=actores)
    _retener(s, bodega, mio)
    _retener(s, bodega, ajeno, motivo="OTRO", observacion="Caja abierta")
    assert [r.envio_id for r in _listar(s, cuenta_directo)] == [mio.envio_id]
    assert {r.bulto_id for r in _listar(s, otra_cuenta)} == set(ajeno.bultos)
    assert _listar(s, otra_cuenta, motivo="RETENIDO_POR_CUENTA") == []
    assert len(_listar(s, otra_cuenta, motivo="OTRO")) == 2
    todos = {r.bulto_id for r in _listar(s, None, limite=500)}
    assert set(mio.bultos) | set(ajeno.bultos) <= todos


def test_retenidos_filtro_motivo_no_ubicado(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    conteo = crear_conteo(s, actores["coordinador"], [renglon_conteo(e, 2)])
    datos = RetencionIn(bulto_id=e.bultos[2], motivo="NO_UBICADO", conteo_id=conteo, hora_dispositivo=HORA)
    retener(s, bodega, datos=datos, clave=str(uuid.uuid4()))
    otro = crear_envio_bultos(s, cuenta_directo, n=1, actores=actores)
    _retener(s, bodega, otro)
    (r,) = _listar(s, cuenta_directo, motivo="NO_UBICADO")
    assert r.bulto_id == e.bultos[2]


def test_retenidos_paginacion(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, actores=actores)
    _retener(s, bodega, e)
    todos = _listar(s, cuenta_directo)
    pagina = listar_retenidos(s, cuenta_id=cuenta_directo, motivo=None, posicion=1, limite=1)
    assert pagina.total == 3 and [r.bulto_id for r in pagina.renglones] == [todos[1].bulto_id]


def test_retenidos_desbloqueado_sale_y_ultimo_motivo(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega: Principal,
    coordinador: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, n=2, actores=actores)
    _retener(s, bodega, e)
    liberar = DesbloqueoIn(
        envio_id=e.envio_id, observacion="Autorizado", zona_id=zona_activa, hora_dispositivo=HORA
    )
    desbloquear(s, coordinador, datos=liberar, clave=str(uuid.uuid4()))
    assert _listar(s, cuenta_directo) == []
    _retener(s, bodega, e, motivo="OTRO", observacion="Dirección incompleta")
    renglones = _listar(s, cuenta_directo)
    assert [(r.motivo, r.observacion) for r in renglones] == [("OTRO", "Dirección incompleta")] * 2


def test_retenidos_acciones_de_devolucion(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    """D-05 de 4.1: los dos renglones de un envío traen la misma marca y las mismas acciones."""
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, n=2, actores=actores)
    otro = crear_envio_bultos(s, cuenta_directo, n=1, actores=actores)
    _retener(s, bodega, e)
    _retener(s, bodega, otro)

    def marcas() -> list[tuple[uuid.UUID, bool, list[str]]]:
        return [(r.envio_id, r.por_devolver, list(r.acciones_devolucion)) for r in _listar(s, cuenta_directo)]

    sin_decidir = (False, ["DEVOLVER"])
    assert marcas() == [(e.envio_id, *sin_decidir)] * 2 + [(otro.envio_id, *sin_decidir)]
    sembrar_por_devolver(s, e.envio_id, actores["coordinador"])
    assert marcas() == [(e.envio_id, True, ["CANCELAR"])] * 2 + [(otro.envio_id, *sin_decidir)]


@pytest.mark.parametrize(
    ("desde", "ahora", "dias"),
    [
        # 23:30 de Bogotá y 00:30 del día siguiente en Bogotá: un día calendario, aunque pasó una hora.
        (datetime(2026, 12, 11, 4, 30, tzinfo=UTC), datetime(2026, 12, 11, 5, 30, tzinfo=UTC), 1),
        # 00:30 y 23:30 del mismo día de Bogotá (el día UTC cambia en medio): cero.
        (datetime(2026, 12, 11, 5, 30, tzinfo=UTC), datetime(2026, 12, 12, 4, 30, tzinfo=UTC), 0),
        (datetime(2026, 12, 1, 15, 0, tzinfo=UTC), datetime(2026, 12, 11, 15, 0, tzinfo=UTC), 10),
    ],
)
def test_dias_retenido_en_dias_de_bogota(desde: datetime, ahora: datetime, dias: int) -> None:
    assert dias_retenido(desde, ahora) == dias


def test_dias_retenido_con_cambio_de_dia_en_la_lista(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, n=1, actores=actores)
    _retener(s, bodega, e)
    (r,) = _listar(s, cuenta_directo)
    assert _listar(s, cuenta_directo, ahora=r.desde)[0].dias_retenido == 0
    assert _listar(s, cuenta_directo, ahora=r.desde + timedelta(days=2))[0].dias_retenido == 2
