"""Idempotencia para escrituras desde la PWA y conectores (regla 4).

Implementado en la fase 0.3 (prueba de campo); 1.2 y 3.5 lo reutilizan.
Contrato: se lee `Idempotency-Key`, se busca en app.idempotencia con la clave `{ambito}:{clave}`;
si existe y el hash del cuerpo coincide devuelve la respuesta guardada; si el cuerpo difiere responde 422
IDEMPOTENCY_KEY_REUTILIZADA; si no existe (o expiró) ejecuta y guarda
{clave, hash, respuesta, expira_en = +7 días}.
Todo ocurre dentro de la transacción de la sesión recibida: no hace commit propio.
"""

import hashlib
import json
import uuid
from collections.abc import Callable, Mapping
from typing import Annotated, Any, Protocol

from fastapi import Depends, Header
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio

_MAX_CLAVE = 200


def requerir_clave(clave: str | None) -> str:
    """Valida la cabecera Idempotency-Key: obligatoria, no vacía y de máximo 200 caracteres."""
    if not clave or len(clave) > _MAX_CLAVE:
        raise ErrorDominio(
            "IDEMPOTENCY_KEY_REQUERIDA",
            f"Falta la cabecera Idempotency-Key (1 a {_MAX_CLAVE} caracteres).",
            status=400,
        )
    return clave


def _clave_de_cabecera(idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None) -> str:
    return requerir_clave(idempotency_key)


# Dependencia FastAPI: la cabecera Idempotency-Key ya validada (400 IDEMPOTENCY_KEY_REQUERIDA si falta).
ClaveIdempotencia = Annotated[str, Depends(_clave_de_cabecera)]


def _hash(cuerpo: Mapping[str, Any]) -> str:
    canonico = json.dumps(cuerpo, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonico.encode()).hexdigest()


def _leer(s: Session, clave: str) -> Any:
    return s.execute(
        text(
            "select hash_cuerpo, respuesta, expira_en > now() as vigente"
            " from app.idempotencia where clave = :c for update"
        ),
        {"c": clave},
    ).one_or_none()


def _comparar(fila: Any, hash_cuerpo: str) -> dict[str, Any]:
    if fila.hash_cuerpo != hash_cuerpo:
        raise ErrorDominio(
            "IDEMPOTENCY_KEY_REUTILIZADA",
            "La Idempotency-Key ya se usó con un cuerpo distinto.",
            status=422,
        )
    respuesta: dict[str, Any] = fila.respuesta
    return respuesta


def ya_guardada(s: Session, *, ambito: str, clave: str) -> bool:
    """Hay una respuesta vigente para (ámbito, clave): un reenvío no vuelve a escribir."""
    consulta = text("select 1 from app.idempotencia where clave = :c and expira_en > now()")
    return s.execute(consulta, {"c": f"{ambito}:{clave}"}).first() is not None


def ejecutar_idempotente(
    s: Session,
    *,
    ambito: str,
    clave: str,
    cuerpo: Mapping[str, Any],
    ejecutar: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    """Ejecuta `ejecutar` una sola vez por (ámbito, clave); reenviar devuelve la respuesta guardada."""
    clave_guardada = f"{ambito}:{clave}"
    hash_cuerpo = _hash(cuerpo)

    fila = _leer(s, clave_guardada)
    if fila is not None and fila.vigente:
        return _comparar(fila, hash_cuerpo)

    respuesta = ejecutar()
    # Una fila expirada se reemplaza en el mismo insert; una vigente (carrera) no se toca.
    guardada = s.execute(
        text(
            "insert into app.idempotencia (clave, hash_cuerpo, respuesta, expira_en)"
            " values (:c, :h, cast(:r as jsonb), now() + interval '7 days')"
            " on conflict (clave) do update set hash_cuerpo = excluded.hash_cuerpo,"
            "  respuesta = excluded.respuesta, expira_en = excluded.expira_en"
            " where app.idempotencia.expira_en <= now()"
            " returning clave"
        ),
        {"c": clave_guardada, "h": hash_cuerpo, "r": json.dumps(respuesta, default=str)},
    ).first()
    if guardada is None:  # carrera: otra transacción guardó primero
        fila = _leer(s, clave_guardada)
        if fila is not None:
            return _comparar(fila, hash_cuerpo)
    return respuesta


def idempotente(
    s: Session,
    *,
    ambito: str,
    clave: str | None,
    cuerpo: Mapping[str, Any],
    ejecutar: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    """`ejecutar_idempotente` en un savepoint (regla 4). Sin clave ejecuta sin más.

    Si otra petición con la misma clave guardó su respuesta primero (carrera), lo escrito aquí se deshace: una
    misma lectura reenviada nunca registra dos eventos.
    """
    if clave is None:
        return ejecutar()
    punto = s.begin_nested()
    hecho: list[dict[str, Any]] = []

    def _ejecutar() -> dict[str, Any]:
        hecho.append(ejecutar())
        return hecho[0]

    try:
        respuesta = ejecutar_idempotente(s, ambito=ambito, clave=clave, cuerpo=cuerpo, ejecutar=_ejecutar)
    except BaseException:
        punto.rollback()
        raise
    if hecho and respuesta is not hecho[0]:
        punto.rollback()
    else:
        punto.commit()
    return respuesta


class ConId(Protocol):
    """Recurso con id: lo único que `idempotente_sin_datos` guarda de él."""

    @property
    def id(self) -> uuid.UUID: ...


def idempotente_sin_datos[Recurso: ConId](
    s: Session,
    *,
    ambito: str,
    clave: str,
    cuerpo: Mapping[str, Any],
    ejecutar: Callable[[], Recurso],
    releer: Callable[[uuid.UUID], Recurso],
) -> tuple[Recurso, bool]:
    """`ejecutar_idempotente` que guarda solo `{"id"}` (WR-05: sin datos personales en `app.idempotencia`).

    Devuelve `(recurso, nuevo)`. La primera vez devuelve lo que se acaba de escribir (`nuevo` = True); un
    reenvío relee el recurso por su id (`nuevo` = False). Corre en un savepoint: si otra petición con la misma
    clave guardó primero (carrera), lo escrito aquí se deshace y se relee el de ella; nunca se repite la
    escritura (regla 4).
    """
    hecho: list[Recurso] = []

    def _ejecutar() -> dict[str, Any]:
        hecho.append(ejecutar())
        return {"id": str(hecho[0].id)}

    punto = s.begin_nested()
    try:
        guardada = ejecutar_idempotente(s, ambito=ambito, clave=clave, cuerpo=cuerpo, ejecutar=_ejecutar)
    except BaseException:
        punto.rollback()
        raise
    nuevo = bool(hecho) and str(hecho[0].id) == guardada["id"]
    if hecho and not nuevo:
        punto.rollback()  # carrera: gana lo que la otra petición guardó
    else:
        punto.commit()
    if nuevo:
        return hecho[0], True
    return releer(uuid.UUID(guardada["id"])), False


def reemplazar_respuesta(s: Session, *, ambito: str, clave: str, respuesta: Mapping[str, Any]) -> None:
    """Apunta la clave a otra respuesta (mismo cuerpo, plazo renovado): el reenvío de algo que quedó FALLIDA
    crea un recurso nuevo y desde entonces la clave devuelve ese. Va en la transacción de
    `ejecutar_idempotente`, que ya bloqueó la fila (`for update`)."""
    s.execute(
        text(
            "update app.idempotencia set respuesta = cast(:r as jsonb), expira_en = now() + interval '7 days'"
            " where clave = :c"
        ),
        {"c": f"{ambito}:{clave}", "r": json.dumps(respuesta, default=str)},
    )
