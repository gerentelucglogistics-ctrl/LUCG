"""Lectura física en un conteo de inventario (fase 2.5; D-07, D-08, D-11; Pitfall 9; T-2.5-37..39).

Servicio directo con el usuario real de bodega. La lectura escribe solo en `app.conteo_lecturas`: nunca un
evento, un estado ni una custodia.
"""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.envios.estados import EstadoOperativo
from app.modules.etiquetas.codigo import codigo_etiqueta
from app.modules.inventario import lecturas
from app.modules.inventario.conteos import abrir_conteo, anular_conteo, detalle_conteo
from app.modules.inventario.esquemas import AbrirConteoIn, LecturaConteoOut
from app.modules.inventario.lecturas import leer_en_conteo
from tests.envios.conftest import Actores
from tests.fabricas import CONTEXTO_COORDINADOR
from tests.fabricas_bodega import crear_conteo, crear_envio_bultos, crear_rotulo_repetido
from tests.inventario.conftest import BODEGA_PRINCIPAL, error_dominio, foto_operativa

E = EstadoOperativo
HORA = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)


@pytest.fixture
def conteo(sesion_lucg: Session, bodega: Principal) -> uuid.UUID:
    """Conteo total ABIERTO de la bodega principal; la sesión vuelve al contexto de coordinador para que las
    fábricas registren sus eventos (el servicio fija el del principal)."""
    datos = AbrirConteoIn(bodega_id=BODEGA_PRINCIPAL)
    conteo_id = abrir_conteo(sesion_lucg, bodega, datos=datos, clave=str(uuid.uuid4())).id
    sesion_lucg.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    return conteo_id


def _leer(
    s: Session, p: Principal, conteo_id: uuid.UUID, codigo: str, clave: str | None = None
) -> LecturaConteoOut:
    return leer_en_conteo(
        s, p, conteo_id=conteo_id, codigo=codigo, hora_dispositivo=HORA, clave=clave or str(uuid.uuid4())
    )


def _renglones(s: Session, conteo_id: uuid.UUID) -> list[dict[str, object]]:
    filas = s.execute(
        text(
            "select resultado, cuenta_id, envio_id, bulto_id, codigo_leido, hora_dispositivo, leido_por"
            " from app.conteo_lecturas where conteo_id = :c order by leido_en"
        ),
        {"c": conteo_id},
    ).mappings()
    return [dict(f) for f in filas]


def _guia(s: Session, envio_id: uuid.UUID) -> str:
    guia: str = s.execute(
        text("select guia_lucg from app.envios where id = :e"), {"e": envio_id}
    ).scalar_one()
    return guia


# --- identificado ---------------------------------------------------------------------------------------


def test_leer_bulto_en_bodega_leido_y_luego_ya_leido(
    sesion_lucg: Session, bodega: Principal, actores: Actores, cuenta_directo: uuid.UUID, conteo: uuid.UUID
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    r = _leer(sesion_lucg, bodega, conteo, e.codigos[0])
    assert r == LecturaConteoOut(
        resultado="LEIDO", guia_lucg=_guia(sesion_lucg, e.envio_id), codigo_mostrado=e.codigos[0], leidos=1
    )
    [fila] = _renglones(sesion_lucg, conteo)
    assert fila["resultado"] == "IDENTIFICADO" and fila["cuenta_id"] == cuenta_directo
    assert (fila["envio_id"], fila["bulto_id"], fila["hora_dispositivo"]) == (e.envio_id, e.bultos[0], HORA)
    assert fila["leido_por"] == actores["bodega"]

    otra = _leer(sesion_lucg, bodega, conteo, e.codigos[0])
    assert (otra.resultado, otra.leidos) == ("YA_LEIDO", 1)
    assert len(_renglones(sesion_lucg, conteo)) == 1


def test_misma_clave_misma_respuesta_sin_renglon_nuevo(
    sesion_lucg: Session, bodega: Principal, actores: Actores, cuenta_directo: uuid.UUID, conteo: uuid.UUID
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    a = _leer(sesion_lucg, bodega, conteo, e.codigos[0], clave="lectura-1")
    b = _leer(sesion_lucg, bodega, conteo, e.codigos[0], clave="lectura-1")
    assert a == b and a.resultado == "LEIDO"
    assert len(_renglones(sesion_lucg, conteo)) == 1
    nada = f"NADA{uuid.uuid4().hex[:8]}"
    _leer(sesion_lucg, bodega, conteo, nada, clave="lectura-2")
    _leer(sesion_lucg, bodega, conteo, nada, clave="lectura-2")
    assert len(_renglones(sesion_lucg, conteo)) == 2
    with error_dominio("IDEMPOTENCY_KEY_REUTILIZADA", 422):
        _leer(sesion_lucg, bodega, conteo, "OTRO", clave="lectura-1")


@pytest.mark.parametrize("estado", [E.ASIGNADO, E.ENTREGADO, E.DISPONIBLE_ASIGNACION])
def test_leer_bulto_fuera_de_bodega_tambien_es_leido(
    sesion_lucg: Session,
    bodega: Principal,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    conteo: uuid.UUID,
    estado: EstadoOperativo,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, estado=estado, actores=actores)
    assert _leer(sesion_lucg, bodega, conteo, e.codigos[0]).resultado == "LEIDO"


# --- terminales -----------------------------------------------------------------------------------------


def test_codigo_inexistente_no_identificado_sin_crear_nada(
    sesion_lucg: Session, bodega: Principal, conteo: uuid.UUID
) -> None:
    antes = foto_operativa(sesion_lucg)
    r = _leer(sesion_lucg, bodega, conteo, "NO-EXISTE-123")
    assert r == LecturaConteoOut(resultado="NO_IDENTIFICADO", leidos=0)
    [fila] = _renglones(sesion_lucg, conteo)
    assert fila["resultado"] == "NO_IDENTIFICADO" and fila["codigo_leido"] == "NO-EXISTE-123"
    assert (fila["cuenta_id"], fila["envio_id"], fila["bulto_id"]) == (None, None, None)
    assert foto_operativa(sesion_lucg) == antes


def test_rotulo_repetido_ambiguo(
    sesion_lucg: Session, bodega: Principal, actores: Actores, cuenta_directo: uuid.UUID, conteo: uuid.UUID
) -> None:
    codigo, _ = crear_rotulo_repetido(sesion_lucg, cuenta_directo, actores=actores)
    assert _leer(sesion_lucg, bodega, conteo, codigo).resultado == "AMBIGUO"
    [fila] = _renglones(sesion_lucg, conteo)
    assert (fila["resultado"], fila["cuenta_id"], fila["bulto_id"]) == ("AMBIGUO", None, None)


def test_guia_de_varios_bultos_con_codigo_propio_pide_el_codigo(
    sesion_lucg: Session, bodega: Principal, actores: Actores, cuenta_directo: uuid.UUID, conteo: uuid.UUID
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=3, actores=actores)
    r = _leer(sesion_lucg, bodega, conteo, _guia(sesion_lucg, e.envio_id))
    assert r == LecturaConteoOut(resultado="LEER_CODIGO_BULTO", leidos=0)
    assert _renglones(sesion_lucg, conteo) == []


def test_guia_sin_codigo_propio_no_elige_bulto_pide_la_etiqueta(
    sesion_lucg: Session, bodega: Principal, actores: Actores, cuenta_directo: uuid.UUID, conteo: uuid.UUID
) -> None:
    """HI-01: leer N veces la guía (o la referencia) de un envío de varios bultos sin código propio no cuenta
    N bultos: en un conteo nada dice qué caja se leyó. Se pide la etiqueta LUCG, que sí identifica una."""
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=3, codigo_propio=False, actores=actores)
    guia = _guia(sesion_lucg, e.envio_id)
    referencia = e.codigos[0].split("#")[0]
    for codigo in (guia, guia, referencia):
        assert _leer(sesion_lucg, bodega, conteo, codigo) == LecturaConteoOut(
            resultado="LEER_CODIGO_BULTO", leidos=0
        )
    assert _renglones(sesion_lucg, conteo) == []

    segunda = codigo_etiqueta(guia, 2)
    r = _leer(sesion_lucg, bodega, conteo, segunda)
    assert (r.resultado, r.leidos) == ("LEIDO", 1)
    [fila] = _renglones(sesion_lucg, conteo)
    assert fila["bulto_id"] == e.bultos[1]
    otra = _leer(sesion_lucg, bodega, conteo, segunda)
    assert (otra.resultado, otra.leidos) == ("YA_LEIDO", 1)


def test_guia_de_un_solo_bulto_sin_codigo_propio_lo_identifica(
    sesion_lucg: Session, bodega: Principal, actores: Actores, cuenta_directo: uuid.UUID, conteo: uuid.UUID
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, codigo_propio=False, actores=actores)
    r = _leer(sesion_lucg, bodega, conteo, _guia(sesion_lucg, e.envio_id))
    assert (r.resultado, r.leidos) == ("LEIDO", 1)
    assert [f["bulto_id"] for f in _renglones(sesion_lucg, conteo)] == [e.bultos[0]]


# --- conteo cerrado y D-08 ------------------------------------------------------------------------------


def test_leer_en_conteo_anulado_o_cerrado_409(
    sesion_lucg: Session, bodega: Principal, coordinador: Principal, actores: Actores, conteo: uuid.UUID
) -> None:
    anular_conteo(sesion_lucg, coordinador, conteo_id=conteo, motivo="Error", clave=str(uuid.uuid4()))
    with error_dominio("CONTEO_CERRADO", 409):
        _leer(sesion_lucg, bodega, conteo, "LO-QUE-SEA")
    cerrado = crear_conteo(sesion_lucg, actores["coordinador"], [])
    with error_dominio("CONTEO_CERRADO", 409):
        _leer(sesion_lucg, bodega, cerrado, "LO-QUE-SEA")
    with error_dominio("CONTEO_NO_ENCONTRADO", 404):
        _leer(sesion_lucg, bodega, uuid.uuid4(), "LO-QUE-SEA")


def test_abrir_leer_y_anular_sin_eventos(
    sesion_lucg: Session,
    bodega: Principal,
    coordinador: Principal,
    actores: Actores,
    cuenta_directo: uuid.UUID,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=3, actores=actores)
    otro = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, estado=E.ASIGNADO, actores=actores)
    antes = foto_operativa(sesion_lucg)

    datos = AbrirConteoIn(bodega_id=BODEGA_PRINCIPAL)
    conteo = abrir_conteo(sesion_lucg, bodega, datos=datos, clave=str(uuid.uuid4())).id
    for codigo in [*e.codigos, otro.codigos[0], "NO-EXISTE-999"]:
        _leer(sesion_lucg, bodega, conteo, codigo)
    assert detalle_conteo(sesion_lucg, conteo).leidos == 4
    anular_conteo(sesion_lucg, coordinador, conteo_id=conteo, motivo="Prueba", clave=str(uuid.uuid4()))

    assert foto_operativa(sesion_lucg) == antes


def test_carrera_del_mismo_bulto_es_ya_leido_por_la_unicidad(
    sesion_lucg: Session,
    bodega: Principal,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    conteo: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Si otra lectura del mismo bulto entró después de la consulta previa, la unicidad
    `conteo_lecturas_bulto` (en un savepoint) la vuelve YA_LEIDO sin abortar la transacción."""
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    assert _leer(sesion_lucg, bodega, conteo, e.codigos[0]).resultado == "LEIDO"
    monkeypatch.setattr(lecturas, "_LEIDOS", text("select null::uuid where false"))  # no ve lo ya leído
    r = _leer(sesion_lucg, bodega, conteo, e.codigos[0])
    assert (r.resultado, r.leidos) == ("YA_LEIDO", 1)
    assert len(_renglones(sesion_lucg, conteo)) == 1
