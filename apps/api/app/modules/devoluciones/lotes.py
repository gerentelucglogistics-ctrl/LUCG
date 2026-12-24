"""El lote de devolución como documento: abrir, anular y editar la referencia (fase 4.1, D-07, D-17; ADR-035
§4 y §5). Los bultos se leen en `lecturas.py`; nada de esto registra eventos (D-08).

Candados: el lote `for update` es el primer candado de negocio de toda escritura sobre uno existente
(`bloquear_lote`), y después van los envíos. Nunca `for share`: dos lectores que quisieran subirlo a exclusivo
se bloquearían entre sí.
"""

import uuid
from collections.abc import Callable, Mapping
from typing import Any

from sqlalchemy import Row, text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente
from app.core.restricciones import savepoint
from app.modules.cuentas.errores import CuentaNoEncontrada
from app.modules.devoluciones import consulta
from app.modules.devoluciones.errores import (
    CuentaSinDevoluciones,
    LoteNoAbierto,
    LoteNoEncontrado,
    LoteTerminado,
    LoteYaAbierto,
)
from app.modules.devoluciones.esquemas import AbrirLoteIn, LoteResumenOut
from app.modules.envios.devolucion import PARAMETROS_RIGE, RIGE

OBJETO_LOTE = "lote_devolucion"
_TERMINADOS = frozenset({"RECIBIDO", "SIN_RECIBO", "ANULADO"})

_CUENTA_EXISTE = text("select exists (select 1 from app.cuentas where id = :c)")
_HAY_POR_DEVOLVER = text(
    f"select exists (select 1 from app.devoluciones d where d.cuenta_id = :c and {RIGE})"  # noqa: S608 (constantes)
)
_ABIERTO = text("select id, numero from app.lotes_devolucion where cuenta_id = :c and estado = 'ABIERTO'")
_INSERTAR = text(
    "insert into app.lotes_devolucion (cuenta_id, referencia_aliado, abierto_por)"
    " values (:c, :ref, :u) returning id, numero"
)
_BLOQUEAR = text(
    "select estado, cuenta_id, referencia_aliado from app.lotes_devolucion where id = :l for update"
)
_VACIAR = text("delete from app.lote_devolucion_bultos where lote_id = :l returning id")
_ANULAR = text(
    "update app.lotes_devolucion set estado = 'ANULADO', anulado_por = :u, anulado_en = now(),"
    " motivo_anulacion = :m where id = :l"
)
_REFERENCIA = text("update app.lotes_devolucion set referencia_aliado = :ref where id = :l")


def bloquear_lote(s: Session, lote_id: uuid.UUID) -> Row[Any]:
    """Toma el lote `for update` y devuelve su estado guardado, cuenta y referencia (404 si no existe)."""
    fila = s.execute(_BLOQUEAR, {"l": lote_id}).one_or_none()
    if fila is None:
        raise LoteNoEncontrado()
    return fila


def bloquear_lote_abierto(s: Session, lote_id: uuid.UUID) -> Row[Any]:
    """`bloquear_lote` que exige el lote ABIERTO (409 LOTE_NO_ABIERTO)."""
    fila = bloquear_lote(s, lote_id)
    if fila.estado != "ABIERTO":
        raise LoteNoAbierto()
    return fila


def _una_vez(
    s: Session,
    principal: Principal,
    *,
    ambito: str,
    clave: str,
    cuerpo: Mapping[str, Any],
    ejecutar: Callable[[uuid.UUID], LoteResumenOut],
) -> LoteResumenOut:
    """Contexto, actor e idempotencia de una escritura sobre el lote."""
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    respuesta = idempotente(
        s, ambito=ambito, clave=clave, cuerpo=cuerpo, ejecutar=lambda: ejecutar(actor).model_dump(mode="json")
    )
    return LoteResumenOut.model_validate(respuesta)


def abrir_lote(s: Session, principal: Principal, *, datos: AbrirLoteIn, clave: str) -> LoteResumenOut:
    """Abre el lote de una cuenta con envíos por devolver (404 CUENTA_NO_ENCONTRADA; 409 LOTE_YA_ABIERTO o
    CUENTA_SIN_DEVOLUCIONES). Uno abierto por cuenta."""
    return _una_vez(
        s,
        principal,
        ambito="devoluciones.lote.abrir",
        clave=clave,
        cuerpo=datos.model_dump(mode="json"),
        ejecutar=lambda actor: _abrir(s, actor, datos),
    )


def _ya_abierto(s: Session, cuenta_id: uuid.UUID) -> LoteYaAbierto:
    abierto = s.execute(_ABIERTO, {"c": cuenta_id}).one()
    return LoteYaAbierto(abierto.id, abierto.numero)


def _abrir(s: Session, actor: uuid.UUID, datos: AbrirLoteIn) -> LoteResumenOut:
    cuenta = datos.cuenta_id
    if not s.execute(_CUENTA_EXISTE, {"c": cuenta}).scalar_one():
        raise CuentaNoEncontrada()
    # Antes que las devoluciones: con un lote abierto, ese es el aviso útil aunque ya no quede nada por leer.
    if s.execute(_ABIERTO, {"c": cuenta}).one_or_none() is not None:
        raise _ya_abierto(s, cuenta)
    if not s.execute(_HAY_POR_DEVOLVER, {"c": cuenta, **PARAMETROS_RIGE}).scalar_one():
        raise CuentaSinDevoluciones()
    # La carrera entre dos aperturas la resuelve el índice; el abierto se consulta ya fuera del savepoint.
    with savepoint(s, "lotes_devolucion_uno_abierto", lambda: _ya_abierto(s, cuenta)):
        fila = s.execute(_INSERTAR, {"c": cuenta, "ref": datos.referencia_aliado, "u": actor}).one()
    auditar(
        s,
        actor_id=actor,
        accion="LOTE_DEVOLUCION_ABIERTO",
        objeto=OBJETO_LOTE,
        objeto_id=fila.id,
        antes=None,
        despues={"numero": fila.numero, **datos.model_dump(mode="json")},
        motivo=None,
    )
    return consulta.resumen(s, fila.id)


def anular_lote(
    s: Session, principal: Principal, *, lote_id: uuid.UUID, motivo: str, clave: str
) -> LoteResumenOut:
    """Anula un lote ABIERTO: saca sus bultos y los envíos siguen por devolver (404; 409 LOTE_NO_ABIERTO)."""
    return _una_vez(
        s,
        principal,
        ambito="devoluciones.lote.anular",
        clave=clave,
        cuerpo={"lote_id": str(lote_id), "motivo": motivo},
        ejecutar=lambda actor: _anular(s, actor, lote_id, motivo),
    )


def _anular(s: Session, actor: uuid.UUID, lote_id: uuid.UUID, motivo: str) -> LoteResumenOut:
    bloquear_lote_abierto(s, lote_id)
    quitados = len(s.execute(_VACIAR, {"l": lote_id}).all())  # antes del estado: el trigger exige ABIERTO
    s.execute(_ANULAR, {"l": lote_id, "u": actor, "m": motivo})
    # El motivo queda solo en el lote, como el de cancelar una decisión.
    auditar(
        s,
        actor_id=actor,
        accion="LOTE_DEVOLUCION_ANULADO",
        objeto=OBJETO_LOTE,
        objeto_id=lote_id,
        antes={"estado": "ABIERTO"},
        despues={"estado": "ANULADO", "bultos_quitados": quitados},
        motivo=None,
    )
    return consulta.resumen(s, lote_id)


def cambiar_referencia(
    s: Session, principal: Principal, *, lote_id: uuid.UUID, referencia: str | None, clave: str
) -> LoteResumenOut:
    """Cambia o borra la referencia de devolución del aliado (D-17), que no entra en la huella (404; 409
    LOTE_TERMINADO)."""
    return _una_vez(
        s,
        principal,
        ambito="devoluciones.lote.referencia",
        clave=clave,
        cuerpo={"lote_id": str(lote_id), "referencia_aliado": referencia},
        ejecutar=lambda actor: _cambiar_referencia(s, actor, lote_id, referencia),
    )


def _cambiar_referencia(
    s: Session, actor: uuid.UUID, lote_id: uuid.UUID, referencia: str | None
) -> LoteResumenOut:
    antes = bloquear_lote(s, lote_id).referencia_aliado
    if consulta.resumen(s, lote_id).estado in _TERMINADOS:
        raise LoteTerminado()
    s.execute(_REFERENCIA, {"l": lote_id, "ref": referencia})
    auditar(
        s,
        actor_id=actor,
        accion="LOTE_DEVOLUCION_REFERENCIA",
        objeto=OBJETO_LOTE,
        objeto_id=lote_id,
        antes={"referencia_aliado": antes},
        despues={"referencia_aliado": referencia},
        motivo=None,
    )
    return consulta.resumen(s, lote_id)
