"""Registro y ficha de la PQR (D-01, D-02; ADR-037 §1 y §6)."""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.pqr import consulta
from app.modules.pqr.esquemas import PqrOut
from tests.envios.conftest import Actores
from tests.fabricas import crear_actor, crear_cuenta
from tests.fabricas_bodega import crear_envio_bultos
from tests.inventario.conftest import error_dominio
from tests.pqr.conftest import DESCRIPCION, HOY, NOMBRE, TELEFONO, Registrar

ACCIONES_ABIERTA = ["NOTA", "RESPONSABLE", "CORREGIR", "RESPONDER"]


def _contar(s: Session, tabla: str) -> int:
    total: int = s.execute(text(f"select count(*) from app.{tabla}")).scalar_one()  # noqa: S608
    return total


def test_registrar_deja_la_pqr_abierta_con_su_plazo_e_historial(
    registrar: Registrar, actores: Actores
) -> None:
    p = registrar()
    assert (p.estado, p.version, p.recibida_en, p.inicio_plazo) == (
        "ABIERTA",
        1,
        date(2026, 12, 7),
        date(2026, 12, 7),
    )
    # Digitada el 17 con fecha del 7: el plazo corre desde el 7 (D-01).
    assert (p.plazo.vence_en, p.plazo.nivel, p.plazo.habiles) == (date(2026, 12, 30), "ok", 9)
    assert (p.nombre, p.telefono, p.correo, p.descripcion) == (NOMBRE, TELEFONO, None, DESCRIPCION)
    assert p.responsable is not None and p.responsable.id == actores["coordinador"]
    assert p.registrado_por_nombre is not None
    assert p.acciones_permitidas == ACCIONES_ABIERTA
    [m] = p.movimientos
    assert (m.tipo, m.fecha, m.canal, m.vence_en) == (
        "REGISTRO",
        date(2026, 12, 7),
        "TELEFONO",
        date(2026, 12, 30),
    )
    assert (m.a_tiempo, m.antes, m.despues, m.tiene_adjunto) == (None, None, None, False)


def test_la_misma_clave_no_crea_otra(registrar: Registrar, sesion_lucg: Session) -> None:
    antes = _contar(sesion_lucg, "pqr")
    clave = str(uuid.uuid4())
    primera = registrar(clave)
    assert registrar(clave).id == primera.id
    assert _contar(sesion_lucg, "pqr") == antes + 1
    assert len(registrar(clave).movimientos) == 1


def test_la_misma_clave_con_otro_cuerpo(registrar: Registrar) -> None:
    clave = str(uuid.uuid4())
    registrar(clave)
    with error_dominio("IDEMPOTENCY_KEY_REUTILIZADA", 422):
        registrar(clave, canal="CORREO")


def test_el_numero_crece_y_no_se_elige(registrar: Registrar) -> None:
    assert registrar().numero < registrar().numero
    with pytest.raises(ValidationError):
        registrar(numero=1)


def test_la_cuenta_es_la_del_envio(
    registrar: Registrar, sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID
) -> None:
    envio = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    otra = crear_cuenta(sesion_lucg)
    p = registrar(envio_id=str(envio.envio_id), cuenta_id=str(otra))
    assert (p.cuenta_id, p.responde_aliado) == (cuenta_directo, False)
    assert p.envio is not None and p.envio.id == envio.envio_id
    assert (p.envio.estado_operativo, p.envio.estado_nombre, p.envio.grupo_panel) == (
        "RECIBIDO_BODEGA",
        "Recibido en bodega",
        "en-inventario",
    )
    assert p.envio.bultos_siniestrables == []


def test_de_un_aliado_responde_el_aliado(pqr_de_aliado: PqrOut, cuenta_imile: uuid.UUID) -> None:
    assert (pqr_de_aliado.cuenta_id, pqr_de_aliado.responde_aliado) == (cuenta_imile, True)
    assert pqr_de_aliado.cuenta_nombre is not None
    assert pqr_de_aliado.plazo.vence_en == date(2026, 12, 30)


@pytest.mark.parametrize(("horas", "nivel"), [(-1, "error"), (2, "alerta"), (240, "ok"), (None, None)])
def test_el_nivel_del_envio(
    registrar: Registrar,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    horas: int | None,
    nivel: str | None,
) -> None:
    ahora = datetime.now(UTC)
    envio = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    sesion_lucg.execute(
        text("update app.envios set fecha_limite = :f where id = :e"),
        {"f": None if horas is None else ahora + timedelta(hours=horas), "e": envio.envio_id},
    )
    p = registrar(envio_id=str(envio.envio_id))
    ficha = consulta.detalle(sesion_lucg, coordinador, p.id, hoy=HOY, ahora=ahora)
    assert ficha.envio is not None
    assert (ficha.envio.nivel, ficha.envio.calculado_en) == (nivel, ahora)


def test_reclamo_sin_envio(registrar: Registrar) -> None:
    with error_dominio("RECLAMO_SIN_ENVIO", 422):
        registrar(clase="RECLAMO", motivo_reclamo="OTRO")


@pytest.mark.parametrize(
    ("campo", "codigo"), [("envio_id", "ENVIO_INVALIDO"), ("cuenta_id", "CUENTA_INVALIDA")]
)
def test_referencia_que_no_existe(registrar: Registrar, campo: str, codigo: str) -> None:
    with error_dominio(codigo, 422):
        registrar(**{campo: str(uuid.uuid4())})


@pytest.mark.parametrize(
    ("recibida", "codigo"), [("2026-12-18", "FECHA_FUTURA"), ("2019-12-31", "FECHA_ANTERIOR")]
)
def test_fecha_de_recepcion_fuera_de_rango(
    registrar: Registrar, sesion_lucg: Session, recibida: str, codigo: str
) -> None:
    antes = _contar(sesion_lucg, "pqr")
    with error_dominio(codigo, 422):
        registrar(recibida_en=recibida)
    assert _contar(sesion_lucg, "pqr") == antes


@pytest.mark.parametrize("recibida", ["2020-01-01", "2026-12-17"])
def test_fecha_de_recepcion_en_los_bordes(registrar: Registrar, recibida: str) -> None:
    assert registrar(recibida_en=recibida).recibida_en.isoformat() == recibida


@pytest.mark.parametrize("quien", ["bodega", "repartidor", "inactivo", "externo", "nadie"])
def test_responsable_que_no_puede_gestionar(
    registrar: Registrar,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    quien: str,
) -> None:
    if quien == "inactivo":
        usuario = crear_actor(sesion_lucg, "coordinador", estado="INACTIVO")
    elif quien == "externo":
        usuario = crear_actor(sesion_lucg, "administrador", cuenta_id=cuenta_directo)
    else:
        usuario = actores.get(quien, uuid.uuid4())
    with error_dominio("RESPONSABLE_INVALIDO", 422):
        registrar(responsable_id=str(usuario))


def test_reenvio_con_el_responsable_ya_inactivo(registrar: Registrar, sesion_lucg: Session) -> None:
    """Un reintento no vuelve a validar: devuelve lo que ya se registró."""
    responsable = crear_actor(sesion_lucg, "coordinador")
    clave = str(uuid.uuid4())
    primera = registrar(clave, responsable_id=str(responsable))
    sesion_lucg.execute(text("update app.usuarios set estado = 'INACTIVO' where id = :u"), {"u": responsable})
    assert registrar(clave, responsable_id=str(responsable)).id == primera.id


def test_id_inexistente(sesion_lucg: Session, coordinador: Principal) -> None:
    with error_dominio("PQR_NO_ENCONTRADA", 404):
        consulta.detalle(sesion_lucg, coordinador, uuid.uuid4())


def test_auditoria_e_idempotencia_sin_datos_personales(registrar: Registrar, sesion_lucg: Session) -> None:
    clave = str(uuid.uuid4())
    p = registrar(clave, correo="zoraida@quintanamarca.example")
    s = sesion_lucg
    s.execute(text("reset role"))
    auditoria = (
        s.execute(text("select row_to_json(a)::text from app.auditoria a where objeto_id = :p"), {"p": p.id})
        .scalars()
        .all()
    )
    idempotencia = (
        s.execute(
            text("select row_to_json(i)::text from app.idempotencia i where clave = :c"),
            {"c": f"pqr.registrar:{clave}"},
        )
        .scalars()
        .all()
    )
    s.execute(text("set local role lucg_api"))
    assert len(auditoria) == 1 and len(idempotencia) == 1
    assert "PQR_REGISTRADA" in auditoria[0]
    for guardado in (*auditoria, *idempotencia):
        for dato in (NOMBRE, "Quintanamarca", "quintanamarca", TELEFONO, DESCRIPCION):
            assert dato not in guardado
