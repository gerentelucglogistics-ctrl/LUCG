"""Siniestro declarado desde la PQR (D-03, T-4.3-23 a 25; ADR-037)."""

import uuid
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.envios.estados import TipoEvento as T
from app.modules.envios.servicio import registrar_evento
from app.modules.pqr import consulta, movimientos, siniestro
from app.modules.pqr.esquemas import CorreccionIn, PqrOut, RespuestaIn, SiniestroPqrIn
from tests.envios.conftest import Actores, de_usuario
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos
from tests.inventario.conftest import error_dominio, principal
from tests.pqr.conftest import HOY, Registrar

MOTIVO = "No apareció al descargar en la bodega"

Reclamar = Callable[..., tuple[PqrOut, EnvioBultos]]
Declarar = Callable[..., PqrOut]


@pytest.fixture
def reclamar(
    registrar: Registrar, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> Reclamar:
    """Reclamo (por pérdida, salvo que `campos` diga otra cosa) sobre un envío nuevo de `n` bultos."""

    def _reclamar(n: int = 3, **campos: Any) -> tuple[PqrOut, EnvioBultos]:
        envio = crear_envio_bultos(sesion_lucg, cuenta_directo, n=n, actores=actores)
        cuerpo = {
            "clase": "RECLAMO",
            "motivo_reclamo": "PERDIDA",
            "valor_declarado": "555000",
            "envio_id": str(envio.envio_id),
            **campos,
        }
        return registrar(**cuerpo), envio

    return _reclamar


def cuerpo_siniestro(p: PqrOut, *bultos: tuple[uuid.UUID, str], **campos: Any) -> dict[str, Any]:
    return {
        "version": p.version,
        "motivo": MOTIVO,
        "bultos": [{"bulto_id": str(b), "valor_cobrado": v} for b, v in bultos],
        **campos,
    }


@pytest.fixture
def declarar(sesion_lucg: Session, coordinador: Principal) -> Declarar:
    def _declarar(
        p: PqrOut, *bultos: tuple[uuid.UUID, str], clave: str | None = None, **campos: Any
    ) -> PqrOut:
        datos = SiniestroPqrIn.model_validate(cuerpo_siniestro(p, *bultos, **campos))
        return siniestro.declarar(sesion_lucg, coordinador, p.id, datos, clave or str(uuid.uuid4()))

    return _declarar


def _eventos(s: Session, envio: EnvioBultos) -> dict[uuid.UUID, dict[str, Any]]:
    filas = s.execute(
        text("select bulto_id, payload from app.eventos where envio_id = :e and tipo = 'SINIESTRO'"),
        {"e": envio.envio_id},
    ).all()
    return {f.bulto_id: f.payload for f in filas}


def _corregir_bulto(s: Session, actores: Actores, envio: EnvioBultos, bulto: uuid.UUID, estado: str) -> None:
    payload = {"estado_destino": estado, "motivo": "Se corrige para la prueba"}
    ev = de_usuario(actores, T.CORRECCION, envio_id=envio.envio_id, bulto_id=bulto, payload=payload)
    registrar_evento(s, ev)


def test_cada_bulto_marcado_queda_con_su_valor(
    reclamar: Reclamar, declarar: Declarar, sesion_lucg: Session
) -> None:
    p, envio = reclamar()
    assert p.envio is not None
    assert [(b.id, b.codigo) for b in p.envio.bultos_siniestrables] == list(
        zip(envio.bultos, envio.codigos, strict=True)
    )
    assert "SINIESTRO" in p.acciones_permitidas

    q = declarar(p, (envio.bultos[1], "0"), (envio.bultos[0], "80000.50"))

    eventos = _eventos(sesion_lucg, envio)
    assert {b: (e["valor_cobrado"], e["soporte"]) for b, e in eventos.items()} == {
        envio.bultos[0]: ("80000.50", MOTIVO),
        envio.bultos[1]: ("0", MOTIVO),
    }
    assert (q.estado, q.version, q.valor_declarado) == ("ABIERTA", p.version + 1, Decimal("555000"))
    assert q.envio is not None
    assert [b.id for b in q.envio.bultos_siniestrables] == [envio.bultos[2]]
    m = q.movimientos[-1]
    assert (m.tipo, m.motivo, m.texto, m.antes) == ("SINIESTRO", None, None, None)
    assert m.despues is not None
    assert m.despues.model_dump(exclude_none=True) == {"bultos": envio.codigos[:2]}


@pytest.mark.parametrize("caso", ["ENTREGADO", "SINIESTRADO", "de otro envío"])
def test_un_bulto_que_no_lo_admite_deja_todo_sin_escribir(
    reclamar: Reclamar,
    declarar: Declarar,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    caso: str,
) -> None:
    # Antes del reclamo: registrar fija el contexto del coordinador y la fábrica usa otros actores.
    otro = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    p, envio = reclamar()
    malo = envio.bultos[1]
    if caso == "de otro envío":
        malo = otro.bultos[0]
    elif caso == "ENTREGADO":
        _corregir_bulto(sesion_lucg, actores, envio, malo, "ENTREGADO")
    else:
        p = declarar(p, (malo, "1000"))
    antes = _eventos(sesion_lucg, envio)
    with error_dominio("SINIESTRO_NO_ADMITIDO", 409):
        declarar(p, (envio.bultos[0], "1000"), (malo, "1000"))
    assert _eventos(sesion_lucg, envio) == antes


@pytest.mark.parametrize("valor", ["1000", "2500"], ids=["mismo_valor", "otro_valor"])
def test_un_siniestro_deshecho_se_puede_volver_a_declarar(
    reclamar: Reclamar, declarar: Declarar, sesion_lucg: Session, actores: Actores, valor: str
) -> None:
    """La ficha lo vuelve a ofrecer: el id del evento lleva la versión, así que se escribe otro."""
    p, envio = reclamar()
    q = declarar(p, (envio.bultos[0], "1000"))
    _corregir_bulto(sesion_lucg, actores, envio, envio.bultos[0], "RECIBIDO_BODEGA")

    r = declarar(q, (envio.bultos[0], valor))

    assert r.version == q.version + 1
    assert r.envio is not None and envio.bultos[0] not in [b.id for b in r.envio.bultos_siniestrables]
    assert (
        sesion_lucg.execute(
            text("select count(*) from app.eventos where bulto_id = :b and tipo = 'SINIESTRO'"),
            {"b": envio.bultos[0]},
        ).scalar_one()
        == 2
    )


@pytest.mark.parametrize(
    "campos",
    [
        {"bultos": []},
        {"bultos": [{"bulto_id": str(uuid.UUID(int=1)), "valor_cobrado": "1"}] * 2},
        {"motivo": "  corto  "},
        {"motivo": "x" * 501},
        {"bultos": [{"bulto_id": str(uuid.UUID(int=1)), "valor_cobrado": "-1"}]},
        {"bultos": [{"bulto_id": str(uuid.UUID(int=1)), "valor_cobrado": "1.005"}]},
        {"bultos": [{"bulto_id": str(uuid.UUID(int=1))}]},
        {"bultos": [{"bulto_id": str(uuid.UUID(int=i)), "valor_cobrado": "1"} for i in range(201)]},
    ],
    ids=["vacia", "repetido", "motivo_corto", "motivo_largo", "negativo", "decimales", "sin_valor", "201"],
)
def test_entrada_invalida(campos: dict[str, Any]) -> None:
    cuerpo = {
        "version": 1,
        "motivo": MOTIVO,
        "bultos": [{"bulto_id": str(uuid.UUID(int=1)), "valor_cobrado": "1"}],
    }
    SiniestroPqrIn.model_validate(cuerpo)
    with pytest.raises(ValidationError):
        SiniestroPqrIn.model_validate(cuerpo | campos)


@pytest.mark.parametrize(
    "campos",
    [
        {"motivo_reclamo": "OTRO", "valor_declarado": None},
        {"clase": "PETICION", "motivo_reclamo": None, "valor_declarado": None},
    ],
    ids=["otro_reclamo", "peticion"],
)
def test_solo_un_reclamo_por_perdida_o_dano(
    reclamar: Reclamar, declarar: Declarar, sesion_lucg: Session, campos: dict[str, Any]
) -> None:
    p, envio = reclamar(**campos)
    assert "SINIESTRO" not in p.acciones_permitidas
    with error_dominio("SINIESTRO_NO_ADMITIDO", 409):
        declarar(p, (envio.bultos[0], "1000"))
    assert _eventos(sesion_lucg, envio) == {}


def test_cerrada_no_admite_siniestro(
    reclamar: Reclamar, declarar: Declarar, sesion_lucg: Session, coordinador: Principal
) -> None:
    p, envio = reclamar(motivo_reclamo="DANO")
    respuesta = RespuestaIn(version=p.version, texto="Respondido", fecha=HOY, canal="CORREO")
    q = movimientos.responder(sesion_lucg, coordinador, p.id, respuesta, str(uuid.uuid4()), hoy=HOY)
    assert "SINIESTRO" not in q.acciones_permitidas
    with error_dominio("PQR_CERRADA", 409):
        declarar(q, (envio.bultos[0], "1000"))
    assert _eventos(sesion_lucg, envio) == {}


def test_version_vieja(reclamar: Reclamar, declarar: Declarar) -> None:
    p, envio = reclamar()
    with error_dominio("PQR_CAMBIADA", 409):
        declarar(p, (envio.bultos[0], "1000"), version=p.version + 1)


def test_la_misma_clave_no_duplica(reclamar: Reclamar, declarar: Declarar, sesion_lucg: Session) -> None:
    p, envio = reclamar()
    clave = str(uuid.uuid4())
    primera = declarar(p, (envio.bultos[0], "1000"), clave=clave)
    segunda = declarar(p, (envio.bultos[0], "1000"), clave=clave)
    assert [m.id for m in segunda.movimientos] == [m.id for m in primera.movimientos]
    assert segunda.version == primera.version
    assert list(_eventos(sesion_lucg, envio)) == [envio.bultos[0]]


def test_sin_permiso_de_siniestro(
    reclamar: Reclamar,
    declarar: Declarar,
    sesion_lucg: Session,
    coordinador: Principal,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    p, envio = reclamar()
    monkeypatch.setattr(consulta, "permisos_de", lambda roles: frozenset({"pqr.gestionar"}))
    assert "SINIESTRO" not in consulta.detalle(sesion_lucg, coordinador, p.id, hoy=HOY).acciones_permitidas
    with error_dominio("EVENTO_SIN_PERMISO", 403):
        declarar(p, (envio.bultos[0], "1000"))
    assert _eventos(sesion_lucg, envio) == {}


def test_bodega_no_declara(reclamar: Reclamar, sesion_lucg: Session, actores: Actores) -> None:
    p, envio = reclamar()
    datos = SiniestroPqrIn.model_validate(cuerpo_siniestro(p, (envio.bultos[0], "1000")))
    with error_dominio("EVENTO_SIN_PERMISO", 403):
        siniestro.declarar(sesion_lucg, principal(actores, "bodega"), p.id, datos, str(uuid.uuid4()))


def test_ni_el_motivo_ni_el_valor_quedan_fuera_del_evento(
    reclamar: Reclamar, declarar: Declarar, sesion_lucg: Session
) -> None:
    p, envio = reclamar()
    q = declarar(p, (envio.bultos[0], "987654.32"))
    s = sesion_lucg
    s.execute(text("reset role"))
    guardado = [
        *s.execute(
            text("select to_jsonb(t)::text from app.pqr_movimientos t where pqr_id = :p"), {"p": q.id}
        ).scalars(),
        *s.execute(
            text("select to_jsonb(t)::text from app.auditoria t where objeto_id = :p"), {"p": str(q.id)}
        ).scalars(),
    ]
    s.execute(text("set local role lucg_api"))
    assert any("PQR_SINIESTRO" in f for f in guardado)
    assert not [f for f in guardado if MOTIVO in f or "987654" in f]


def _correccion(p: PqrOut, envio: uuid.UUID, **campos: Any) -> CorreccionIn:
    """La corrección que deja la PQR como está; `campos` la pisa."""
    return CorreccionIn.model_validate(
        {
            "version": p.version,
            "motivo": "Se digitó mal en el registro",
            "clase": p.clase,
            "motivo_reclamo": p.motivo_reclamo,
            "valor_declarado": p.valor_declarado,
            "envio_id": envio,
            "fecha": p.inicio_plazo,
            **campos,
        }
    )


@pytest.mark.parametrize("caso", ["otro_envio", "otro_motivo", "otra_clase"])
def test_con_siniestro_no_cambia_de_envio_ni_deja_de_ser_perdida_o_dano(
    reclamar: Reclamar,
    declarar: Declarar,
    sesion_lucg: Session,
    coordinador: Principal,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    caso: str,
) -> None:
    otro = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    p, envio = reclamar()
    q = declarar(p, (envio.bultos[0], "1000"))
    campos: dict[str, Any] = {
        "otro_envio": {"envio_id": otro.envio_id},
        "otro_motivo": {"motivo_reclamo": "OTRO", "valor_declarado": None},
        "otra_clase": {"clase": "PETICION", "motivo_reclamo": None, "valor_declarado": None},
    }[caso]
    datos = _correccion(q, envio.envio_id, **campos)
    with error_dominio("PQR_CON_SINIESTRO", 409):
        movimientos.corregir(sesion_lucg, coordinador, q.id, datos, str(uuid.uuid4()), hoy=HOY)


def test_con_siniestro_se_corrige_lo_demas(
    reclamar: Reclamar, declarar: Declarar, sesion_lucg: Session, coordinador: Principal
) -> None:
    p, envio = reclamar()
    q = declarar(p, (envio.bultos[0], "1000"))
    datos = _correccion(q, envio.envio_id, motivo_reclamo="DANO", valor_declarado="1", fecha="2026-12-09")
    r = movimientos.corregir(sesion_lucg, coordinador, q.id, datos, str(uuid.uuid4()), hoy=HOY)
    assert (r.motivo_reclamo, r.valor_declarado, str(r.recibida_en)) == ("DANO", Decimal("1"), "2026-12-09")
