"""Nota, responsable y corrección de una PQR (D-03, D-05; ADR-037 §3 y elecciones a y b)."""

import re
import uuid
from collections.abc import Callable
from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.pqr import consulta, movimientos
from app.modules.pqr.esquemas import CorreccionIn, NotaIn, PqrOut, ResponsableIn
from tests.envios.conftest import Actores
from tests.fabricas import crear_actor, crear_contrato, crear_cuenta
from tests.fabricas_bodega import crear_envio_bultos
from tests.inventario.conftest import error_dominio
from tests.pqr.conftest import HOY, Registrar

UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
MOTIVO = "Se digitó mal en el registro"

Escribir = Callable[..., PqrOut]


@pytest.fixture
def anotar(sesion_lucg: Session, coordinador: Principal) -> Escribir:
    def _anotar(p: PqrOut, texto: str = "Se llamó al repartidor") -> PqrOut:
        datos = NotaIn(texto=texto)
        return movimientos.anotar(sesion_lucg, coordinador, p.id, datos, str(uuid.uuid4()), hoy=HOY)

    return _anotar


@pytest.fixture
def reasignar(sesion_lucg: Session, coordinador: Principal) -> Escribir:
    def _reasignar(p: PqrOut, responsable: uuid.UUID, version: int | None = None) -> PqrOut:
        datos = ResponsableIn(responsable_id=responsable, version=version or p.version)
        return movimientos.cambiar_responsable(
            sesion_lucg, coordinador, p.id, datos, str(uuid.uuid4()), hoy=HOY
        )

    return _reasignar


def cuerpo_correccion(p: PqrOut, **campos: Any) -> dict[str, Any]:
    """La corrección que deja la PQR como está; `campos` la pisa."""
    return {
        "version": p.version,
        "motivo": MOTIVO,
        "clase": p.clase,
        "motivo_reclamo": p.motivo_reclamo,
        "valor_declarado": p.valor_declarado,
        "envio_id": None if p.envio is None else p.envio.id,
        "cuenta_id": p.cuenta_id,
        "fecha": p.inicio_plazo,
        **campos,
    }


@pytest.fixture
def corregir(sesion_lucg: Session, coordinador: Principal) -> Escribir:
    def _corregir(p: PqrOut, **campos: Any) -> PqrOut:
        datos = CorreccionIn.model_validate(cuerpo_correccion(p, **campos))
        return movimientos.corregir(sesion_lucg, coordinador, p.id, datos, str(uuid.uuid4()), hoy=HOY)

    return _corregir


def _poner(s: Session, p: PqrOut, estado: str, inicio: date | None = None) -> None:
    """Deja la PQR en `estado` sin pasar por la respuesta ni la reapertura."""
    s.execute(
        text(
            "update app.pqr set estado = :e, inicio_plazo = coalesce(:i, inicio_plazo),"
            " cerrada_en = case when :e = 'CERRADA' then now() end where id = :p"
        ),
        {"e": estado, "i": inicio, "p": p.id},
    )


def _nombre(s: Session, usuario: uuid.UUID) -> str:
    nombre: str = s.execute(
        text("select nombre from app.usuarios where id = :u"), {"u": usuario}
    ).scalar_one()
    return nombre


def _cuenta_con_plazo(s: Session, dias: int) -> uuid.UUID:
    cuenta = crear_cuenta(s, tipo="DIRECTO")
    crear_contrato(s, cuenta, {"pqr_plazo_habiles": dias}, vigente_desde=date(2026, 1, 1))
    return cuenta


def test_la_nota_se_agrega_y_no_cambia_el_plazo(registrar: Registrar, anotar: Escribir) -> None:
    p = anotar(anotar(registrar(), "Primera nota"), "Segunda nota")
    assert (p.version, p.estado, p.plazo.vence_en) == (3, "ABIERTA", date(2026, 12, 30))
    assert [(m.tipo, m.texto, m.vence_en) for m in p.movimientos[1:]] == [
        ("NOTA", "Primera nota", date(2026, 12, 30)),
        ("NOTA", "Segunda nota", date(2026, 12, 30)),
    ]
    assert p.movimientos[1].actor_nombre is not None


def test_nota_en_blanco() -> None:
    with pytest.raises(ValidationError):
        NotaIn(texto="   ")


def test_cerrada_no_admite_nota_responsable_ni_correccion(
    registrar: Registrar,
    anotar: Escribir,
    reasignar: Escribir,
    corregir: Escribir,
    sesion_lucg: Session,
    actores: Actores,
) -> None:
    p = registrar()
    _poner(sesion_lucg, p, "CERRADA")
    with error_dominio("PQR_CERRADA", 409):
        anotar(p)
    with error_dominio("PQR_CERRADA", 409):
        reasignar(p, actores["coordinador"])
    with error_dominio("PQR_CERRADA", 409):
        corregir(p)


def test_pqr_que_no_existe(registrar: Registrar, anotar: Escribir) -> None:
    p = registrar().model_copy(update={"id": uuid.uuid4()})
    with error_dominio("PQR_NO_ENCONTRADA", 404):
        anotar(p)


def test_cambiar_responsable_guarda_antes_y_despues(
    registrar: Registrar, reasignar: Escribir, sesion_lucg: Session, actores: Actores
) -> None:
    nuevo = crear_actor(sesion_lucg, "coordinador")
    p = reasignar(registrar(), nuevo)
    assert p.responsable is not None and p.responsable.id == nuevo
    assert p.version == 2
    m = p.movimientos[-1]
    assert m.antes is not None and m.despues is not None
    assert (m.tipo, m.antes.responsable_nombre, m.despues.responsable_nombre) == (
        "RESPONSABLE",
        _nombre(sesion_lucg, actores["coordinador"]),
        _nombre(sesion_lucg, nuevo),
    )


@pytest.mark.parametrize("quien", ["bodega", "nadie"])
def test_responsable_invalido(
    registrar: Registrar, reasignar: Escribir, actores: Actores, quien: str
) -> None:
    with error_dominio("RESPONSABLE_INVALIDO", 422):
        reasignar(registrar(), actores.get(quien, uuid.uuid4()))


def test_un_responsable_inactivo_conserva_su_nombre(
    registrar: Registrar,
    reasignar: Escribir,
    sesion_lucg: Session,
    actores: Actores,
    coordinador: Principal,
) -> None:
    anterior = crear_actor(sesion_lucg, "coordinador")
    p = reasignar(registrar(responsable_id=str(anterior)), actores["coordinador"])
    nombre = _nombre(sesion_lucg, anterior)
    sesion_lucg.execute(text("update app.usuarios set estado = 'INACTIVO' where id = :u"), {"u": anterior})
    m = consulta.detalle(sesion_lucg, coordinador, p.id, hoy=HOY).movimientos[-1]
    assert m.antes is not None and m.antes.responsable_nombre == nombre


@pytest.mark.parametrize(
    ("campos", "vence"),
    [
        ({"fecha": "2026-12-09"}, date(2026, 12, 31)),
        ({"clase": "CONSULTA_DATOS"}, date(2026, 12, 22)),
    ],
    ids=["fecha", "clase"],
)
def test_corregir_la_clase_o_la_fecha_recalcula_el_plazo(
    registrar: Registrar, corregir: Escribir, campos: dict[str, Any], vence: date
) -> None:
    p = corregir(registrar(), **campos)
    assert (p.version, p.plazo.vence_en) == (2, vence)
    assert p.recibida_en == p.inicio_plazo
    m = p.movimientos[-1]
    assert m.antes is not None and m.despues is not None
    assert (m.tipo, m.motivo, m.vence_en) == ("CORRECCION", MOTIVO, vence)
    assert (m.antes.vence_en, m.despues.vence_en) == (date(2026, 12, 30), vence)
    assert (m.antes.clase, m.despues.clase) == ("PETICION", p.clase)
    assert (m.antes.recibida_en, m.despues.recibida_en) == (date(2026, 12, 7), p.recibida_en)


def test_corregir_la_cuenta_cambia_el_contrato_que_rige(
    registrar: Registrar, corregir: Escribir, sesion_lucg: Session, coordinador: Principal
) -> None:
    corta = _cuenta_con_plazo(sesion_lucg, 10)
    p = corregir(registrar(), cuenta_id=corta)
    assert (p.cuenta_id, p.plazo.vence_en) == (corta, date(2026, 12, 22))
    m = p.movimientos[-1]
    assert m.antes is not None and m.despues is not None
    assert (m.antes.cuenta_nombre, m.despues.cuenta_nombre) == (None, p.cuenta_nombre)

    sin = corregir(p, cuenta_id=None)
    assert (sin.cuenta_id, sin.cuenta_nombre, sin.plazo.vence_en) == (None, None, date(2026, 12, 30))
    m = sin.movimientos[-1]
    assert m.antes is not None and m.despues is not None
    assert (m.antes.cuenta_nombre, m.despues.cuenta_nombre) == (p.cuenta_nombre, None)


def test_corregir_el_envio_toma_su_cuenta_y_nombra_las_guias(
    registrar: Registrar,
    corregir: Escribir,
    sesion_lucg: Session,
    actores: Actores,
) -> None:
    primera = _cuenta_con_plazo(sesion_lucg, 10)
    segunda = _cuenta_con_plazo(sesion_lucg, 12)
    a, b = (crear_envio_bultos(sesion_lucg, c, n=1, actores=actores) for c in (primera, segunda))
    p = registrar(envio_id=str(a.envio_id))
    q = corregir(p, envio_id=b.envio_id, cuenta_id=primera)
    assert (q.cuenta_id, q.plazo.vence_en) == (segunda, date(2026, 12, 24))
    assert q.envio is not None and p.envio is not None
    m = q.movimientos[-1]
    assert m.antes is not None and m.despues is not None
    assert (m.antes.guia_lucg, m.despues.guia_lucg) == (p.envio.guia_lucg, q.envio.guia_lucg)
    assert (m.antes.cuenta_nombre, m.despues.cuenta_nombre) == (p.cuenta_nombre, q.cuenta_nombre)


def test_ningun_id_sale_en_antes_ni_despues(
    registrar: Registrar,
    reasignar: Escribir,
    corregir: Escribir,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
) -> None:
    envio = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    p = reasignar(registrar(envio_id=str(envio.envio_id)), crear_actor(sesion_lucg, "coordinador"))
    p = corregir(p, envio_id=None, cuenta_id=None)
    cambios = [d for m in p.movimientos for d in (m.antes, m.despues) if d is not None]
    assert len(cambios) == 4
    for d in cambios:
        assert UUID.search(d.model_dump_json()) is None


def test_las_consultas_no_crecen_con_los_movimientos(
    registrar: Registrar,
    reasignar: Escribir,
    corregir: Escribir,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
) -> None:
    def _consultas(pqr_id: uuid.UUID) -> int:
        vistas: list[str] = []

        def _anotar_sql(*args: Any) -> None:
            vistas.append(args[2])

        conexion = sesion_lucg.connection()
        event.listen(conexion, "before_cursor_execute", _anotar_sql)
        try:
            consulta.detalle(sesion_lucg, coordinador, pqr_id, hoy=HOY)
        finally:
            event.remove(conexion, "before_cursor_execute", _anotar_sql)
        return len(vistas)

    p = corregir(reasignar(registrar(), actores["coordinador"]), cuenta_id=cuenta_directo)
    antes = _consultas(p.id)
    for _ in range(3):
        p = corregir(reasignar(p, crear_actor(sesion_lucg, "coordinador")), cuenta_id=None)
    assert _consultas(p.id) == antes


@pytest.mark.parametrize(
    ("campos", "codigo"),
    [
        ({"clase": "RECLAMO", "motivo_reclamo": "OTRO"}, "RECLAMO_SIN_ENVIO"),
        ({"fecha": "2026-12-18"}, "FECHA_FUTURA"),
        ({"fecha": "2019-12-31"}, "FECHA_ANTERIOR"),
    ],
)
def test_correccion_rechazada(
    registrar: Registrar,
    corregir: Escribir,
    sesion_lucg: Session,
    coordinador: Principal,
    campos: dict[str, Any],
    codigo: str,
) -> None:
    p = registrar()
    with error_dominio(codigo, 422):
        corregir(p, **campos)
    assert consulta.detalle(sesion_lucg, coordinador, p.id, hoy=HOY).version == 1


@pytest.mark.parametrize(
    "campos",
    [
        {"motivo": "123456789"},
        {"motivo": "    corto    "},
        {"motivo_reclamo": "DANO"},
        {"valor_declarado": "10"},
    ],
)
def test_correccion_mal_escrita(registrar: Registrar, campos: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        CorreccionIn.model_validate(cuerpo_correccion(registrar(), **campos))


def test_en_reabierta_se_corrige_la_fecha_del_recurso(
    registrar: Registrar,
    corregir: Escribir,
    sesion_lucg: Session,
    coordinador: Principal,
) -> None:
    p = registrar()
    _poner(sesion_lucg, p, "REABIERTA", date(2026, 12, 14))
    p = consulta.detalle(sesion_lucg, coordinador, p.id, hoy=HOY)
    q = corregir(p, fecha="2026-12-15")
    assert (q.estado, q.recibida_en, q.inicio_plazo) == ("REABIERTA", date(2026, 12, 7), date(2026, 12, 15))
    assert q.plazo.vence_en == date(2027, 1, 7)


def test_con_una_version_vieja_no_se_escribe_nada(
    registrar: Registrar,
    anotar: Escribir,
    reasignar: Escribir,
    corregir: Escribir,
    sesion_lucg: Session,
    actores: Actores,
    coordinador: Principal,
) -> None:
    p = registrar()
    anotar(p)  # deja la versión 2
    with error_dominio("PQR_CAMBIADA", 409):
        reasignar(p, actores["coordinador"])
    with error_dominio("PQR_CAMBIADA", 409):
        corregir(p, fecha="2026-12-09")
    ficha = consulta.detalle(sesion_lucg, coordinador, p.id, hoy=HOY)
    assert (ficha.version, ficha.plazo.vence_en, len(ficha.movimientos)) == (2, date(2026, 12, 30), 2)


def test_la_auditoria_no_guarda_texto_motivo_ni_valor(
    registrar: Registrar,
    anotar: Escribir,
    corregir: Escribir,
    reasignar: Escribir,
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
) -> None:
    envio = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=actores)
    p = registrar(envio_id=str(envio.envio_id))
    p = anotar(p, "Nota irrepetible")
    p = reasignar(p, actores["coordinador"])
    corregir(p, clase="RECLAMO", motivo_reclamo="DANO", valor_declarado="987654")
    s = sesion_lucg
    s.execute(text("reset role"))
    filas: dict[str, str] = {
        f.accion: f.fila
        for f in s.execute(
            text("select accion, to_jsonb(a)::text as fila from app.auditoria a where objeto_id = :p"),
            {"p": p.id},
        )
    }
    s.execute(text("set local role lucg_api"))
    assert set(filas) == {"PQR_REGISTRADA", "PQR_NOTA", "PQR_RESPONSABLE", "PQR_CORREGIDA"}
    for fila in filas.values():
        assert "irrepetible" not in fila and MOTIVO not in fila and "987654" not in fila


def test_el_modulo_no_borra_ni_edita_movimientos() -> None:
    with open(movimientos.__file__, encoding="utf-8") as f:
        codigo = f.read()
    assert re.search(r"(update|delete from)\s+app\.pqr_movimientos", codigo) is None
