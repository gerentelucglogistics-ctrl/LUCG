"""Armado del lote por escaneo: leer y quitar bultos (fase 4.1, D-07, D-08; ADR-035 §4).

Ni leer ni quitar registran eventos ni cambian estados: hasta el cierre, el lote es una lista. El lote se toma
`for update` antes que nada: las lecturas de un mismo lote van en fila (las de lotes distintos, no); el
envío se bloquea después y con él se releen el bulto y la decisión.

`identificar_bulto` nunca adivina y aquí no elige un bulto por la guía (`elegir_por_guia=False`): se certifica
caja por caja. Los rechazos van en orden: otra cuenta, no devolvible, no por devolver. La base no comprueba la
cuenta del bulto, así que lo hace esto (T-4.1-20).
"""

import uuid
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente
from app.core.restricciones import restriccion
from app.modules.bodega.comun import bloquear_envio
from app.modules.devoluciones import consulta, lotes
from app.modules.devoluciones.errores import BultoNoEstaEnLote, LoteLleno
from app.modules.devoluciones.esquemas import AvanceLoteOut, LecturaLoteDevolucionOut, ResultadoLecturaLote
from app.modules.envios.devolucion import ADMITE_DEVOLVER
from app.modules.envios.estados import NOMBRE_ESTADO, EstadoOperativo
from app.modules.envios.resolver import BultoIdentificado, ResultadoTerminal, Terminal, identificar_bulto

#: Cualquier estado se identifica: el rechazo por estado lo da esta lectura.
_ADMITE = frozenset(e.value for e in EstadoOperativo)
_UNICO_BULTO = "lote_devolucion_bultos_unico"
#: `AGOTADO` no llega con `elegir_por_guia=False`; si llegara, sus bultos ya se leyeron.
_TERMINALES: dict[ResultadoTerminal, ResultadoLecturaLote] = {
    "NO_ENCONTRADO": "NO_ENCONTRADO",
    "AMBIGUO": "AMBIGUO",
    "LEER_CODIGO_BULTO": "LEER_CODIGO_BULTO",
    "AGOTADO": "YA_EN_LOTE",
}

_LEIDOS = text("select bulto_id from app.lote_devolucion_bultos where lote_id = :l")
_CONTAR = text("select count(*) from app.lote_devolucion_bultos where lote_id = :l")
_DECISION = text("select id from app.devoluciones where envio_id = :e and estado = 'POR_DEVOLVER'")
_BULTO = text(
    "select b.estado::text as estado, c.nombre as cuenta,"  # noqa: S608 (constantes)
    + consulta.COLUMNAS_CODIGO
    + " from app.bultos b join app.envios e on e.id = b.envio_id join app.cuentas c on c.id = e.cuenta_id"
    + consulta.UNIONES_CODIGO
    + " where b.id = :b"
)
# `leido_en` con clock_timestamp(): varias lecturas en una transacción conservan su orden.
_INSERTAR = text(
    "insert into app.lote_devolucion_bultos (cuenta_id, lote_id, devolucion_id, envio_id, bulto_id,"
    " leido_por, hora_dispositivo, leido_en)"
    " values (:c, :l, :d, :e, :b, :u, :hora, clock_timestamp())"
)
_QUITAR = text("delete from app.lote_devolucion_bultos where lote_id = :l and bulto_id = :b returning id")


def leer_en_lote(
    s: Session,
    principal: Principal,
    *,
    lote_id: uuid.UUID,
    codigo: str,
    hora_dispositivo: datetime,
    clave: str,
) -> LecturaLoteDevolucionOut:
    """Agrega al lote el bulto leído, o dice por qué no (404 si el lote no existe; 409 LOTE_NO_ABIERTO, o
    LOTE_LLENO si el bulto podía entrar y el lote ya tiene `lotes.MAX_BULTOS_LOTE`).

    Reenviar con la misma clave y código devuelve la misma respuesta; `hora_dispositivo` no entra en la
    comparación: vale la de la primera vez.
    """
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    respuesta = idempotente(
        s,
        ambito="devoluciones.lote.lectura",
        clave=clave,
        cuerpo={"lote_id": str(lote_id), "codigo": codigo},
        ejecutar=lambda: _leer(s, actor, lote_id, codigo, hora_dispositivo).model_dump(mode="json"),
    )
    return LecturaLoteDevolucionOut.model_validate(respuesta)


def _leer(
    s: Session, actor: uuid.UUID, lote_id: uuid.UUID, codigo: str, hora: datetime
) -> LecturaLoteDevolucionOut:
    cuenta_id = lotes.bloquear_lote_abierto(s, lote_id).cuenta_id
    leidos = frozenset(s.execute(_LEIDOS, {"l": lote_id}).scalars())
    identificado = identificar_bulto(s, codigo, admite=_ADMITE, excluir=leidos, elegir_por_guia=False)
    if isinstance(identificado, Terminal):
        return _salida(s, lote_id, cuenta_id, _TERMINALES[identificado.resultado])
    b = identificado
    resultado: ResultadoLecturaLote
    if b.bulto_id in leidos:
        resultado = "YA_EN_LOTE"
    elif b.cuenta_id != cuenta_id:
        resultado = "OTRA_CUENTA"
    else:
        resultado = _agregar(s, actor, lote_id, b, hora)
    return _salida(s, lote_id, cuenta_id, resultado, b)


def _salida(
    s: Session,
    lote_id: uuid.UUID,
    cuenta_id: uuid.UUID,
    resultado: ResultadoLecturaLote,
    b: BultoIdentificado | None = None,
) -> LecturaLoteDevolucionOut:
    datos = {**consulta.cifras(s, lote_id, cuenta_id), "resultado": resultado}
    if b is not None:
        # Leído después del candado del envío, si lo hubo: es el estado con que se decidió.
        fila = s.execute(_BULTO, {"b": b.bulto_id}).one()
        datos |= {
            "guia": b.guia_lucg,
            "codigo_mostrado": consulta.codigo_de(fila, b.guia_lucg),
            "cuenta": fila.cuenta,
            "estado_nombre": NOMBRE_ESTADO[EstadoOperativo(fila.estado)],
        }
    return LecturaLoteDevolucionOut.model_validate(datos)


def _agregar(
    s: Session, actor: uuid.UUID, lote_id: uuid.UUID, b: BultoIdentificado, hora: datetime
) -> ResultadoLecturaLote:
    """Con el envío bloqueado, relee bulto y decisión e inserta el bulto de la cuenta del lote."""
    bloquear_envio(s, b.envio_id)
    if s.execute(_BULTO, {"b": b.bulto_id}).one().estado not in ADMITE_DEVOLVER:
        return "NO_DEVOLVIBLE"
    decision = s.execute(_DECISION, {"e": b.envio_id}).scalar_one_or_none()
    if decision is None:
        return "NO_POR_DEVOLVER"
    # Con el lote ya bloqueado: el conteo incluye lo que confirmó la lectura anterior.
    if s.execute(_CONTAR, {"l": lote_id}).scalar_one() >= lotes.MAX_BULTOS_LOTE:
        raise LoteLleno(lotes.MAX_BULTOS_LOTE)
    fila = {
        "c": b.cuenta_id,
        "l": lote_id,
        "d": decision,
        "e": b.envio_id,
        "b": b.bulto_id,
        "u": actor,
        "hora": hora,
    }
    # El candado del lote ya pone en fila dos lecturas; el único es la segunda defensa.
    try:
        with s.begin_nested():
            s.execute(_INSERTAR, fila)
    except IntegrityError as e:
        if restriccion(e) != _UNICO_BULTO:
            raise
        return "YA_EN_LOTE"
    return "AGREGADO"


def quitar_del_lote(
    s: Session, principal: Principal, *, lote_id: uuid.UUID, bulto_id: uuid.UUID, clave: str
) -> AvanceLoteOut:
    """Saca un bulto del lote abierto; el envío sigue por devolver (404 LOTE_NO_ENCONTRADO o
    BULTO_NO_ESTA_EN_LOTE; 409 LOTE_NO_ABIERTO). Es libre: no se audita bulto por bulto (D-08)."""
    fijar_contexto(s, principal)
    lotes.bloquear_lote(s, lote_id)  # antes que la clave, como en el cierre
    respuesta = idempotente(
        s,
        ambito="devoluciones.lote.retiro",
        clave=clave,
        cuerpo={"lote_id": str(lote_id), "bulto_id": str(bulto_id)},
        ejecutar=lambda: _quitar(s, lote_id, bulto_id).model_dump(mode="json"),
    )
    return AvanceLoteOut.model_validate(respuesta)


def _quitar(s: Session, lote_id: uuid.UUID, bulto_id: uuid.UUID) -> AvanceLoteOut:
    cuenta_id = lotes.bloquear_lote_abierto(s, lote_id).cuenta_id
    if s.execute(_QUITAR, {"l": lote_id, "b": bulto_id}).one_or_none() is None:
        raise BultoNoEstaEnLote()
    return AvanceLoteOut.model_validate(dict(consulta.cifras(s, lote_id, cuenta_id)))
