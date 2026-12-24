"""Decisión de devolver un envío: proponer, decidir y cancelar (fase 4.1, D-01..D-04, D-06; ADR-035 §1-§3).

La decisión es un documento (`app.devoluciones`), no un evento ni un estado: aquí no se llama a
`registrar_evento`. Es del envío y alcanza todos sus bultos que admitan LOTE_DEVOLUCION; no se eligen bultos
sueltos. El motivo queda fijado al decidir: la causa del último INTENTO_FALLIDO o, sin él, uno del catálogo.

Decidir y cancelar bloquean el envío, porque la puerta de ASIGNADO lee la decisión con ese candado. Cancelar
toma antes el lote abierto de la cuenta (orden de candados: el lote, después los envíos; ADR-035 §4) y vale
también para una decisión que ya no rige porque ningún bulto se puede devolver.
"""

import uuid
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente
from app.core.restricciones import savepoint
from app.modules.bodega.comun import bloquear_envio
from app.modules.devoluciones.errores import (
    MotivoInvalido,
    MotivoRequerido,
    NoDevolvible,
    NoPorDevolver,
    ObservacionRequerida,
    YaPorDevolver,
)
from app.modules.devoluciones.esquemas import (
    BultoDevolucionOut,
    DevolucionOut,
    DevolverIn,
    LoteDevolucionAbiertoOut,
    MotivoDerivadoOut,
    MotivoDevolucionOut,
    PropuestaDevolucionOut,
)
from app.modules.devoluciones.motivos import MotivoDescrito, describir_motivo
from app.modules.envios.devolucion import ADMITE_DEVOLVER, por_devolver
from app.modules.envios.errores import EnvioNoEncontrado
from app.modules.envios.esquemas import CLAVE_SERVIDOR
from app.modules.envios.estados import EstadoOperativo
from app.modules.etiquetas.codigo import codigo_mostrado
from app.modules.novedades.consulta import FALLIDO_VALIDO

_ENVIO = text(
    "select e.cuenta_id, e.guia_lucg as guia, c.nombre as cuenta"
    " from app.envios e join app.cuentas c on c.id = e.cuenta_id where e.id = :e"
)
# Posición y `de_captura`, como en novedades/consulta.py.
_BULTOS = text(
    "select b.id as bulto_id, b.codigo, b.estado::text as estado,"
    " coalesce(rel.origen = 'CAPTURA' or not rb.anunciado, false) as de_captura,"
    " coalesce(rb.posicion, row_number() over (order by b.codigo, b.id)) as posicion"
    " from app.bultos b left join app.relacion_bultos rb on rb.bulto_id = b.id"
    " left join app.relaciones rel on rel.id = rb.relacion_id"
    " where b.envio_id = :e order by posicion, b.id"
)
_ULTIMA_CAUSA = text(
    "select cn.codigo, cn.nombre, cn.alias from app.envios e"  # noqa: S608 (constantes)
    f" join app.eventos v on{FALLIDO_VALIDO}"
    " join app.causas_novedad cn on cn.codigo = v.payload ->> 'causa'"
    " where e.id = :e order by app.hora_efectiva(v) desc, v.hora_servidor desc limit 1"
)
_MOTIVO = text("select nombre, exige_observacion from app.motivos_devolucion where codigo = :c and activo")
# «Otro» (el que exige observación) al final.
_MOTIVOS = text(
    "select codigo, nombre, exige_observacion from app.motivos_devolucion where activo"
    " order by exige_observacion, nombre"
)
_LOTE_DEL_ENVIO = text(
    "select l.id, l.numero from app.lote_devolucion_bultos x join app.lotes_devolucion l on l.id = x.lote_id"
    " where x.envio_id = :e and l.estado = 'ABIERTO' limit 1"
)
_BLOQUEAR_LOTE_ABIERTO = text(
    "select id from app.lotes_devolucion where cuenta_id = :c and estado = 'ABIERTO' for update"
)
_INSERTAR = text(
    "insert into app.devoluciones (cuenta_id, envio_id, motivo_origen, causa_codigo, motivo_codigo,"
    " observacion, decidido_por) values (:c, :e, :o, :causa, :motivo, :obs, :u) returning id, decidido_en"
)
_VIGENTE = text(
    "select d.id, d.motivo_origen, d.decidido_en, coalesce(cn.codigo, m.codigo) as codigo,"
    " coalesce(cn.nombre, m.nombre) as nombre, coalesce(cn.alias, '{}') as alias"
    " from app.devoluciones d left join app.causas_novedad cn on cn.codigo = d.causa_codigo"
    " left join app.motivos_devolucion m on m.codigo = d.motivo_codigo"
    " where d.envio_id = :e and d.estado = 'POR_DEVOLVER'"
)
# Solo de lotes abiertos: los bultos de un lote que ya no lo está no cambian (0029).
_QUITAR_DEL_LOTE = text(
    "delete from app.lote_devolucion_bultos x using app.lotes_devolucion l"
    " where l.id = x.lote_id and l.estado = 'ABIERTO' and x.devolucion_id = :d returning x.id"
)
_CANCELAR = text(
    "update app.devoluciones set estado = 'CANCELADA', cancelado_por = :u, cancelado_en = now(),"
    " motivo_cancelacion = :m where id = :d returning cancelado_en"
)


def _envio(s: Session, envio_id: uuid.UUID) -> RowMapping:
    fila = s.execute(_ENVIO, {"e": envio_id}).mappings().one_or_none()
    if fila is None:
        raise EnvioNoEncontrado(envio_id)
    return fila


def _motivo_del_intento(s: Session, envio_id: uuid.UUID) -> MotivoDescrito | None:
    f = s.execute(_ULTIMA_CAUSA, {"e": envio_id, "clave": CLAVE_SERVIDOR}).one_or_none()
    return None if f is None else describir_motivo("INTENTO", f.codigo, f.nombre, f.alias)


def _salida(
    envio_id: uuid.UUID, fila: Any, motivo: MotivoDescrito, *, cancelado_en: Any = None
) -> DevolucionOut:
    return DevolucionOut(
        id=fila.id,
        envio_id=envio_id,
        estado="POR_DEVOLVER" if cancelado_en is None else "CANCELADA",
        motivo=motivo.nombre,
        motivo_crc=motivo.crc,
        decidido_en=fila.decidido_en,
        cancelado_en=cancelado_en,
    )


def proponer(s: Session, envio_id: uuid.UUID) -> PropuestaDevolucionOut:
    """Qué bultos entrarían, el motivo derivado si hay intento fallido y el catálogo (D-03, D-04). Solo
    lectura; exige el contexto ya fijado."""
    envio = _envio(s, envio_id)
    filas = s.execute(_BULTOS, {"e": envio_id}).all()
    bultos = [
        BultoDevolucionOut(
            bulto_id=f.bulto_id,
            codigo_mostrado=codigo_mostrado(
                f.codigo, de_captura=f.de_captura, guia=envio["guia"], posicion=f.posicion
            ),
            posicion=f"{f.posicion} de {len(filas)}",
            estado=EstadoOperativo(f.estado),
        )
        for f in filas
    ]
    motivo = _motivo_del_intento(s, envio_id)
    lote = s.execute(_LOTE_DEL_ENVIO, {"e": envio_id}).one_or_none()
    return PropuestaDevolucionOut(
        envio_id=envio_id,
        guia=envio["guia"],
        cuenta=envio["cuenta"],
        total_bultos=len(bultos),
        bultos_que_entran=[b for b in bultos if b.estado in ADMITE_DEVOLVER],
        bultos_que_no=[b for b in bultos if b.estado not in ADMITE_DEVOLVER],
        motivo_derivado=None
        if motivo is None
        else MotivoDerivadoOut(motivo=motivo.nombre, motivo_crc=motivo.crc, texto=motivo.texto),
        motivos=[MotivoDevolucionOut.model_validate(f) for f in s.execute(_MOTIVOS).mappings()],
        lote=None if lote is None else LoteDevolucionAbiertoOut(id=lote.id, numero=lote.numero),
    )


def decidir(
    s: Session, principal: Principal, *, envio_id: uuid.UUID, datos: DevolverIn, clave: str
) -> DevolucionOut:
    """El envío queda por devolver, sin evento ni cambio de estado (D-01). Reenviar con la misma clave y
    cuerpo devuelve la misma respuesta."""
    fijar_contexto(s, principal)
    respuesta = idempotente(
        s,
        ambito="devoluciones.decision",
        clave=clave,
        cuerpo={"envio_id": str(envio_id), **datos.model_dump(mode="json", exclude_none=True)},
        ejecutar=lambda: _decidir(s, uuid.UUID(principal.user_id), envio_id, datos).model_dump(mode="json"),
    )
    return DevolucionOut.model_validate(respuesta)


def _elegir_motivo(s: Session, envio_id: uuid.UUID, datos: DevolverIn) -> MotivoDescrito:
    """D-04: con intento fallido, su causa (no se puede elegir otra); sin él, uno activo del catálogo."""
    derivado = _motivo_del_intento(s, envio_id)
    if derivado is not None:
        if datos.motivo_codigo is not None:
            raise MotivoInvalido()
        return derivado
    if datos.motivo_codigo is None:
        raise MotivoRequerido()
    elegido = s.execute(_MOTIVO, {"c": datos.motivo_codigo}).one_or_none()
    if elegido is None:
        raise MotivoInvalido()
    if elegido.exige_observacion and datos.observacion is None:
        raise ObservacionRequerida()
    return describir_motivo("CATALOGO", datos.motivo_codigo, elegido.nombre)


def _decidir(s: Session, actor: uuid.UUID, envio_id: uuid.UUID, datos: DevolverIn) -> DevolucionOut:
    bloquear_envio(s, envio_id)
    envio = _envio(s, envio_id)
    estados = [f.estado for f in s.execute(_BULTOS, {"e": envio_id})]  # releídos con el envío bloqueado
    if not any(e in ADMITE_DEVOLVER for e in estados):
        raise NoDevolvible()
    if por_devolver(s, envio_id):
        raise YaPorDevolver()
    motivo = _elegir_motivo(s, envio_id, datos)
    del_intento = motivo.origen == "INTENTO"
    with savepoint(s, "devoluciones_una_vigente", YaPorDevolver):
        fila = s.execute(
            _INSERTAR,
            {
                "c": envio["cuenta_id"],
                "e": envio_id,
                "o": motivo.origen,
                "causa": motivo.codigo if del_intento else None,
                "motivo": None if del_intento else motivo.codigo,
                "obs": datos.observacion,
                "u": actor,
            },
        ).one()
    auditar(
        s,
        actor_id=actor,
        accion="DEVOLUCION_DECIDIDA",
        objeto="devolucion",
        objeto_id=fila.id,
        antes=None,
        despues={
            "envio_id": envio_id,
            "motivo_origen": motivo.origen,
            "causa_codigo" if del_intento else "motivo_codigo": motivo.codigo,
        },
        motivo=None,
    )
    return _salida(envio_id, fila, motivo)


def cancelar(
    s: Session, principal: Principal, *, envio_id: uuid.UUID, motivo: str, clave: str
) -> DevolucionOut:
    """Cancela la decisión mientras su lote no se cierre (D-06): el envío sale del lote abierto y vuelve a su
    situación anterior."""
    fijar_contexto(s, principal)
    respuesta = idempotente(
        s,
        ambito="devoluciones.cancelacion",
        clave=clave,
        cuerpo={"envio_id": str(envio_id), "motivo": motivo},
        ejecutar=lambda: _cancelar(s, uuid.UUID(principal.user_id), envio_id, motivo).model_dump(mode="json"),
    )
    return DevolucionOut.model_validate(respuesta)


def _cancelar(s: Session, actor: uuid.UUID, envio_id: uuid.UUID, motivo_cancelacion: str) -> DevolucionOut:
    cuenta = _envio(s, envio_id)["cuenta_id"]
    s.execute(_BLOQUEAR_LOTE_ABIERTO, {"c": cuenta})  # el lote antes que el envío
    bloquear_envio(s, envio_id)
    fila = s.execute(_VIGENTE, {"e": envio_id}).one_or_none()
    if fila is None:
        raise NoPorDevolver()
    quitados = len(s.execute(_QUITAR_DEL_LOTE, {"d": fila.id}).all())
    cancelado_en = s.execute(_CANCELAR, {"d": fila.id, "u": actor, "m": motivo_cancelacion}).scalar_one()
    auditar(
        s,
        actor_id=actor,
        accion="DEVOLUCION_CANCELADA",
        objeto="devolucion",
        objeto_id=fila.id,
        antes={"estado": "POR_DEVOLVER"},
        despues={"envio_id": envio_id, "estado": "CANCELADA", "bultos_quitados": quitados},
        motivo=None,
    )
    descrito = describir_motivo(fila.motivo_origen, fila.codigo, fila.nombre, fila.alias)
    return _salida(envio_id, fila, descrito, cancelado_en=cancelado_en)
