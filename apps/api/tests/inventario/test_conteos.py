"""Cabecera del conteo de inventario: abrir, anular, listar y detalle (fase 2.5; D-07, D-12; T-2.5-36, 41).

Servicio directo con los usuarios reales de bodega y coordinador. El permiso de anular lo exige la ruta
(`test_api_inventario.py`).
"""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.inventario.conteos import (
    abrir_conteo,
    anular_conteo,
    detalle_conteo,
    listar_bodegas,
    listar_conteos,
)
from app.modules.inventario.esquemas import AbrirConteoIn, EstadoConteo
from app.modules.inventario.lecturas import leer_en_conteo
from tests.envios.conftest import Actores
from tests.fabricas_bodega import crear_conteo, crear_zona
from tests.inventario.conftest import BODEGA_PRINCIPAL, error_dominio

HORA = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)


def _abrir(
    s: Session,
    p: Principal,
    *,
    clave: str | None = None,
    bodega_id: uuid.UUID = BODEGA_PRINCIPAL,
    **filtros: uuid.UUID,
) -> uuid.UUID:
    datos = AbrirConteoIn(bodega_id=bodega_id, **filtros)
    return abrir_conteo(s, p, datos=datos, clave=clave or str(uuid.uuid4())).id


def _auditoria(s: Session, conteo_id: uuid.UUID) -> list[tuple[str, str | None]]:
    filas = s.execute(
        text(
            "select accion, motivo from app.auditoria"
            " where objeto = 'conteo_inventario' and objeto_id = :c order by id"
        ),
        {"c": conteo_id},
    ).all()
    return [(f.accion, f.motivo) for f in filas]


def _bodega_inactiva(s: Session) -> uuid.UUID:
    """Bodega inactiva sembrada como `postgres` (lucg_api no escribe el catálogo de bodegas)."""
    s.execute(text("reset role"))
    try:
        b: uuid.UUID = s.execute(
            text(
                "insert into app.bodegas (codigo, nombre, activo)"
                " values (:c, 'Bodega cerrada', false) returning id"
            ),
            {"c": f"INACT_{uuid.uuid4().hex[:6].upper()}"},
        ).scalar_one()
    finally:
        s.execute(text("set local role lucg_api"))
    return b


# --- abrir ----------------------------------------------------------------------------------------------


def test_abrir_total_audita_y_uno_solo_abierto(sesion_lucg: Session, bodega: Principal) -> None:
    conteo = abrir_conteo(sesion_lucg, bodega, datos=AbrirConteoIn(bodega_id=BODEGA_PRINCIPAL), clave="k1")
    assert conteo.estado == "ABIERTO" and conteo.numero > 0 and conteo.bodega_id == BODEGA_PRINCIPAL
    assert (conteo.filtro_cuenta_id, conteo.filtro_zona_id, conteo.cerrado_en) == (None, None, None)
    assert _auditoria(sesion_lucg, conteo.id) == [("CONTEO_ABIERTO", None)]
    with error_dominio("CONTEO_YA_ABIERTO", 409):
        _abrir(sesion_lucg, bodega)


def test_abrir_misma_clave_mismo_conteo(
    sesion_lucg: Session, bodega: Principal, bodega_propia: uuid.UUID
) -> None:
    datos = AbrirConteoIn(bodega_id=bodega_propia)
    a = abrir_conteo(sesion_lucg, bodega, datos=datos, clave="misma")
    b = abrir_conteo(sesion_lucg, bodega, datos=datos, clave="misma")
    assert a == b
    n = sesion_lucg.execute(
        text("select count(*) from app.conteos_inventario where bodega_id = :b"), {"b": bodega_propia}
    ).scalar_one()
    assert n == 1


def test_abrir_filtrado_por_cuenta_y_por_zona_convive_con_el_total(
    sesion_lucg: Session, bodega: Principal, cuenta_directo: uuid.UUID, zona_activa: uuid.UUID
) -> None:
    total = _abrir(sesion_lucg, bodega)
    por_cuenta = _abrir(sesion_lucg, bodega, filtro_cuenta_id=cuenta_directo)
    por_zona = _abrir(sesion_lucg, bodega, filtro_zona_id=zona_activa)
    assert len({total, por_cuenta, por_zona}) == 3
    d = detalle_conteo(sesion_lucg, por_cuenta)
    assert d.filtro_cuenta_id == cuenta_directo and d.cuenta is not None
    with error_dominio("CONTEO_YA_ABIERTO", 409):
        _abrir(sesion_lucg, bodega, filtro_cuenta_id=cuenta_directo)


def test_abrir_bodega_inexistente_o_inactiva_422(sesion_lucg: Session, bodega: Principal) -> None:
    with error_dominio("BODEGA_INVALIDA", 422):
        _abrir(sesion_lucg, bodega, bodega_id=uuid.uuid4())
    with error_dominio("BODEGA_INVALIDA", 422):
        _abrir(sesion_lucg, bodega, bodega_id=_bodega_inactiva(sesion_lucg))


def test_abrir_zona_inactiva_o_cuenta_inexistente_422(sesion_lucg: Session, bodega: Principal) -> None:
    zona = crear_zona(sesion_lucg)
    sesion_lucg.execute(text("update app.zonas set activo = false where id = :z"), {"z": zona})
    with error_dominio("FILTRO_INVALIDO", 422):
        _abrir(sesion_lucg, bodega, filtro_zona_id=zona)
    with error_dominio("FILTRO_INVALIDO", 422):
        _abrir(sesion_lucg, bodega, filtro_cuenta_id=uuid.uuid4())


def test_listar_bodegas_activas(sesion_lucg: Session) -> None:
    inactiva = _bodega_inactiva(sesion_lucg)
    bodegas = listar_bodegas(sesion_lucg)
    assert bodegas[0].id == BODEGA_PRINCIPAL and bodegas[0].principal
    assert inactiva not in {b.id for b in bodegas}


# --- anular ---------------------------------------------------------------------------------------------


def test_anular_con_motivo_audita(sesion_lucg: Session, bodega: Principal, coordinador: Principal) -> None:
    conteo = _abrir(sesion_lucg, bodega)
    anulado = anular_conteo(sesion_lucg, coordinador, conteo_id=conteo, motivo="Conteo repetido", clave="a1")
    assert anulado.estado == "ANULADO" and anulado.anulado_en is not None
    assert detalle_conteo(sesion_lucg, conteo).motivo_anulacion == "Conteo repetido"
    assert _auditoria(sesion_lucg, conteo) == [
        ("CONTEO_ABIERTO", None),
        ("CONTEO_ANULADO", "Conteo repetido"),
    ]
    # Reenviar con la misma clave: misma respuesta, sin otra auditoría.
    again = anular_conteo(sesion_lucg, coordinador, conteo_id=conteo, motivo="Conteo repetido", clave="a1")
    assert again == anulado and len(_auditoria(sesion_lucg, conteo)) == 2
    # Anulado: ya se puede abrir otro con los mismos filtros.
    assert _abrir(sesion_lucg, bodega) != conteo


def test_anular_sin_motivo_422() -> None:
    from pydantic import ValidationError

    from app.modules.inventario.esquemas import AnularConteoIn

    for motivo in ("", "   "):
        with pytest.raises(ValidationError):
            AnularConteoIn(motivo=motivo)
    with pytest.raises(ValidationError):
        AnularConteoIn.model_validate({})


def test_anular_cerrado_o_anulado_409_e_inexistente_404(
    sesion_lucg: Session, bodega: Principal, coordinador: Principal, actores: Actores
) -> None:
    cerrado = crear_conteo(sesion_lucg, actores["coordinador"], [])
    with error_dominio("CONTEO_CERRADO", 409):
        anular_conteo(sesion_lucg, coordinador, conteo_id=cerrado, motivo="x", clave=str(uuid.uuid4()))
    conteo = _abrir(sesion_lucg, bodega)
    anular_conteo(sesion_lucg, coordinador, conteo_id=conteo, motivo="x", clave=str(uuid.uuid4()))
    with error_dominio("CONTEO_CERRADO", 409):
        anular_conteo(sesion_lucg, coordinador, conteo_id=conteo, motivo="y", clave=str(uuid.uuid4()))
    with error_dominio("CONTEO_NO_ENCONTRADO", 404):
        anular_conteo(sesion_lucg, coordinador, conteo_id=uuid.uuid4(), motivo="x", clave=str(uuid.uuid4()))


# --- listar y detalle -----------------------------------------------------------------------------------


def test_listar_paginado_con_filtro_de_estado(
    sesion_lucg: Session,
    bodega: Principal,
    coordinador: Principal,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega_propia: uuid.UUID,
) -> None:
    """El listado es de todas las bodegas: se cuenta solo lo que esta prueba agrega (la base local puede traer
    conteos de otras corridas) y lo suyo, que es lo más reciente, va primero."""

    def total(estado: EstadoConteo | None) -> int:
        return listar_conteos(sesion_lucg, estado=estado, posicion=0, limite=1).total

    antes = {e: total(e) for e in (None, "ABIERTO", "ANULADO")}
    a = _abrir(sesion_lucg, bodega, bodega_id=bodega_propia)
    b = _abrir(sesion_lucg, bodega, bodega_id=bodega_propia, filtro_cuenta_id=cuenta_directo)
    c = _abrir(sesion_lucg, bodega, bodega_id=bodega_propia, filtro_zona_id=zona_activa)
    anular_conteo(sesion_lucg, coordinador, conteo_id=b, motivo="x", clave=str(uuid.uuid4()))

    todos = listar_conteos(sesion_lucg, estado=None, posicion=0, limite=3)
    # El más reciente primero.
    assert todos.total == antes[None] + 3 and [x.id for x in todos.items] == [c, b, a]
    abiertos = listar_conteos(sesion_lucg, estado="ABIERTO", posicion=0, limite=1)
    assert abiertos.total == antes["ABIERTO"] + 2 and [x.id for x in abiertos.items] == [c]
    assert [x.id for x in listar_conteos(sesion_lucg, estado="ABIERTO", posicion=1, limite=1).items] == [a]
    anulados = listar_conteos(sesion_lucg, estado="ANULADO", posicion=0, limite=1)
    assert anulados.total == antes["ANULADO"] + 1 and [x.id for x in anulados.items] == [b]


def test_detalle_total_y_ultimas_20_descendente(sesion_lucg: Session, bodega: Principal) -> None:
    conteo = _abrir(sesion_lucg, bodega)
    codigos = [f"NADA{uuid.uuid4().hex[:8].upper()}-{i}" for i in range(25)]
    for codigo in codigos:
        leer_en_conteo(
            sesion_lucg,
            bodega,
            conteo_id=conteo,
            codigo=codigo,
            hora_dispositivo=HORA,
            clave=str(uuid.uuid4()),
        )
    d = detalle_conteo(sesion_lucg, conteo)
    assert d.leidos == 0  # NO_IDENTIFICADO no es un bulto leído
    assert [u.codigo_leido for u in d.ultimas] == list(reversed(codigos))[:20]
    assert all(u.resultado == "NO_IDENTIFICADO" and u.bulto_id is None for u in d.ultimas)


def test_detalle_inexistente_404(sesion_lucg: Session) -> None:
    with error_dominio("CONTEO_NO_ENCONTRADO", 404):
        detalle_conteo(sesion_lucg, uuid.uuid4())
