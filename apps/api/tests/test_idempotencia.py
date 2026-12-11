"""Contrato de idempotencia (regla 4) contra la base local, con contexto `lucg` (política interno_todo)."""

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.errors import ErrorDominio
from app.core.idempotency import ejecutar_idempotente, idempotente, requerir_clave

AMBITO = "test_idem"


@pytest.fixture
def s() -> Iterator[Session]:
    with SessionLocal() as sesion, sesion.begin():
        sesion.execute(text("select app.set_contexto('lucg', null, :r)"), {"r": ["superadministrador"]})
        yield sesion
        sesion.rollback()  # nada de lo que prueba el contrato debe quedar en la base


def _contador() -> tuple[list[int], Any]:
    llamadas: list[int] = []

    def ejecutar() -> dict[str, Any]:
        llamadas.append(1)
        return {"ok": True, "n": len(llamadas)}

    return llamadas, ejecutar


def test_clave_nueva_ejecuta_y_guarda(s: Session) -> None:
    clave = str(uuid.uuid4())
    llamadas, ejecutar = _contador()
    r = ejecutar_idempotente(s, ambito=AMBITO, clave=clave, cuerpo={"a": 1}, ejecutar=ejecutar)
    assert r == {"ok": True, "n": 1}
    assert len(llamadas) == 1
    fila = s.execute(
        text(
            "select hash_cuerpo, respuesta, expira_en - now() as vida from app.idempotencia where clave = :c"
        ),
        {"c": f"{AMBITO}:{clave}"},
    ).one()
    assert len(fila.hash_cuerpo) == 64
    assert fila.respuesta == r
    assert 6.99 < fila.vida.total_seconds() / 86400 <= 7


def test_misma_clave_mismo_cuerpo_devuelve_guardada(s: Session) -> None:
    clave = str(uuid.uuid4())
    llamadas, ejecutar = _contador()
    primera = ejecutar_idempotente(s, ambito=AMBITO, clave=clave, cuerpo={"a": 1, "b": 2}, ejecutar=ejecutar)
    segunda = ejecutar_idempotente(s, ambito=AMBITO, clave=clave, cuerpo={"b": 2, "a": 1}, ejecutar=ejecutar)
    assert segunda == primera
    assert len(llamadas) == 1


def test_misma_clave_otro_cuerpo_422(s: Session) -> None:
    clave = str(uuid.uuid4())
    _, ejecutar = _contador()
    ejecutar_idempotente(s, ambito=AMBITO, clave=clave, cuerpo={"a": 1}, ejecutar=ejecutar)
    with pytest.raises(ErrorDominio) as e:
        ejecutar_idempotente(s, ambito=AMBITO, clave=clave, cuerpo={"a": 2}, ejecutar=ejecutar)
    assert e.value.codigo == "IDEMPOTENCY_KEY_REUTILIZADA"
    assert e.value.status == 422


def test_clave_expirada_se_reemplaza(s: Session) -> None:
    clave = str(uuid.uuid4())
    llamadas, ejecutar = _contador()
    ejecutar_idempotente(s, ambito=AMBITO, clave=clave, cuerpo={"a": 1}, ejecutar=ejecutar)
    s.execute(
        text("update app.idempotencia set expira_en = now() - interval '1 minute' where clave = :c"),
        {"c": f"{AMBITO}:{clave}"},
    )
    r = ejecutar_idempotente(s, ambito=AMBITO, clave=clave, cuerpo={"a": 99}, ejecutar=ejecutar)
    assert r["n"] == 2
    assert len(llamadas) == 2


def test_distinto_ambito_no_choca(s: Session) -> None:
    clave = str(uuid.uuid4())
    llamadas, ejecutar = _contador()
    ejecutar_idempotente(s, ambito=AMBITO, clave=clave, cuerpo={"a": 1}, ejecutar=ejecutar)
    ejecutar_idempotente(s, ambito=AMBITO + "_otro", clave=clave, cuerpo={"a": 2}, ejecutar=ejecutar)
    assert len(llamadas) == 2


@pytest.mark.parametrize("valor", [None, "", "x" * 201])
def test_requerir_clave_invalida(valor: str | None) -> None:
    with pytest.raises(ErrorDominio) as e:
        requerir_clave(valor)
    assert e.value.codigo == "IDEMPOTENCY_KEY_REQUERIDA"
    assert e.value.status == 400


def test_requerir_clave_valida() -> None:
    assert requerir_clave("abc-123") == "abc-123"


# --- idempotente: el envoltorio con savepoint (regla 4; antes privado de recepción, 2.5) -------------


def _filas(s: Session, clave_guardada: str) -> int:
    n: int = s.execute(
        text("select count(*) from app.idempotencia where clave = :c"), {"c": clave_guardada}
    ).scalar_one()
    return n


def test_idempotente_sin_clave_ejecuta_sin_guardar(s: Session) -> None:
    llamadas, ejecutar = _contador()
    antes = s.execute(text("select count(*) from app.idempotencia")).scalar_one()
    assert idempotente(s, ambito=AMBITO, clave=None, cuerpo={"a": 1}, ejecutar=ejecutar) == {
        "ok": True,
        "n": 1,
    }
    assert idempotente(s, ambito=AMBITO, clave=None, cuerpo={"a": 1}, ejecutar=ejecutar)["n"] == 2
    assert len(llamadas) == 2
    assert s.execute(text("select count(*) from app.idempotencia")).scalar_one() == antes


def test_idempotente_clave_nueva_ejecuta_y_guarda(s: Session) -> None:
    clave = str(uuid.uuid4())
    llamadas, ejecutar = _contador()
    r = idempotente(s, ambito=AMBITO, clave=clave, cuerpo={"a": 1}, ejecutar=ejecutar)
    assert r == {"ok": True, "n": 1}
    assert len(llamadas) == 1
    assert _filas(s, f"{AMBITO}:{clave}") == 1


def test_idempotente_misma_clave_mismo_cuerpo_no_reejecuta(s: Session) -> None:
    clave = str(uuid.uuid4())
    llamadas, ejecutar = _contador()
    primera = idempotente(s, ambito=AMBITO, clave=clave, cuerpo={"a": 1}, ejecutar=ejecutar)
    segunda = idempotente(s, ambito=AMBITO, clave=clave, cuerpo={"a": 1}, ejecutar=ejecutar)
    assert segunda == primera
    assert len(llamadas) == 1


def test_idempotente_misma_clave_otro_cuerpo_422(s: Session) -> None:
    clave = str(uuid.uuid4())
    _, ejecutar = _contador()
    idempotente(s, ambito=AMBITO, clave=clave, cuerpo={"a": 1}, ejecutar=ejecutar)
    with pytest.raises(ErrorDominio) as e:
        idempotente(s, ambito=AMBITO, clave=clave, cuerpo={"a": 2}, ejecutar=ejecutar)
    assert (e.value.codigo, e.value.status) == ("IDEMPOTENCY_KEY_REUTILIZADA", 422)


def test_idempotente_si_ejecutar_falla_revierte_el_savepoint(s: Session) -> None:
    """Lo escrito por `ejecutar` antes de fallar se deshace y no queda fila de idempotencia."""
    clave, testigo = str(uuid.uuid4()), str(uuid.uuid4())

    def ejecutar() -> dict[str, Any]:
        s.execute(
            text(
                "insert into app.idempotencia (clave, hash_cuerpo, respuesta, expira_en)"
                " values (:c, 'x', '{}'::jsonb, now() + interval '1 day')"
            ),
            {"c": testigo},
        )
        raise RuntimeError("falla")

    with pytest.raises(RuntimeError):
        idempotente(s, ambito=AMBITO, clave=clave, cuerpo={"a": 1}, ejecutar=ejecutar)
    assert _filas(s, f"{AMBITO}:{clave}") == 0
    assert _filas(s, testigo) == 0
