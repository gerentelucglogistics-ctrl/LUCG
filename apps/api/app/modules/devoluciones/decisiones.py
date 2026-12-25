"""Decisión de devolver: proponer, decidir, cancelar y marcar varios (fase 4.1, D-01..D-06; ADR-035 §1-§3).

La decisión es un documento (`app.devoluciones`), no un evento ni un estado: aquí no se llama a
`registrar_evento`. Es del envío y alcanza todos sus bultos que admitan LOTE_DEVOLUCION; no se eligen bultos
sueltos. El motivo queda fijado al decidir: la causa del último INTENTO_FALLIDO o, sin él, uno del catálogo.

Marcar varios (D-05) consulta primero sin escribir y después decide por envío: el que no se puede devolver no
impide los demás, y el motivo del catálogo solo vale para los que no tienen intento fallido (D-04).

Decidir, marcar y cancelar bloquean el envío (varios, en orden de id), porque la puerta de ASIGNADO lee la
decisión con ese candado. Cancelar
toma antes el lote abierto de la cuenta (orden de candados: el lote, después los envíos; ADR-035 §4) y vale
también para una decisión que ya no rige porque ningún bulto se puede devolver.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente
from app.core.restricciones import savepoint
from app.modules.bodega.comun import bloquear_envio
from app.modules.devoluciones.candados import tomar_candado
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
    CodigoConsultadoOut,
    ConsultaDevolucionOut,
    DevolucionOut,
    DevolverIn,
    LoteDevolucionAbiertoOut,
    MarcaOut,
    MarcarIn,
    MarcasOut,
    MotivoDerivadoOut,
    MotivoDevolucionOut,
    PropuestaDevolucionOut,
    ResultadoConsulta,
)
from app.modules.devoluciones.motivos import MotivoDescrito, describir_motivo
from app.modules.envios.devolucion import (
    ADMITE_DEVOLVER,
    LoteDelEnvio,
    hay_devolvible,
    lotes_de,
    por_devolver,
    por_devolver_de,
)
from app.modules.envios.errores import EnvioNoEncontrado
from app.modules.envios.esquemas import CLAVE_SERVIDOR
from app.modules.envios.estados import NOMBRE_ESTADO, EstadoOperativo
from app.modules.envios.resolver import LONGITUD_MAXIMA, Resultado, resolver_referencia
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
# El último intento fallido válido de cada envío.
_ULTIMAS_CAUSAS = text(
    "select distinct on (e.id) e.id as envio_id, cn.codigo, cn.nombre, cn.alias from app.envios e"  # noqa: S608 (constantes)
    f" join app.eventos v on{FALLIDO_VALIDO}"
    " join app.causas_novedad cn on cn.codigo = v.payload ->> 'causa'"
    " where e.id = any(:envios) order by e.id, app.hora_efectiva(v) desc, v.hora_servidor desc"
)
_ENVIOS = text(
    "select e.id, e.cuenta_id, e.guia_lucg as guia, c.nombre as cuenta,"
    " e.estado_operativo::text as estado_operativo,"
    " array(select b.estado::text from app.bultos b where b.envio_id = e.id) as estados"
    " from app.envios e join app.cuentas c on c.id = e.cuenta_id where e.id = any(:envios)"
)
# En orden de id: dos marcados con envíos en común no se cruzan.
_BLOQUEAR_ENVIOS = text("select id from app.envios where id = any(:envios) order by id for update")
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


def motivos_del_intento(s: Session, envios: Sequence[uuid.UUID]) -> dict[uuid.UUID, MotivoDescrito]:
    """El motivo que sale del último intento fallido de cada envío que tenga uno (D-04), en una consulta."""
    if not envios:
        return {}
    filas = s.execute(_ULTIMAS_CAUSAS, {"envios": list(envios), "clave": CLAVE_SERVIDOR})
    return {f.envio_id: describir_motivo("INTENTO", f.codigo, f.nombre, f.alias) for f in filas}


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


def motivos_del_catalogo(s: Session) -> list[MotivoDevolucionOut]:
    """Los motivos activos para un envío sin intento fallido; «Otro» al final."""
    return [MotivoDevolucionOut.model_validate(f) for f in s.execute(_MOTIVOS).mappings()]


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
    motivo = motivos_del_intento(s, [envio_id]).get(envio_id)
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
        motivos=motivos_del_catalogo(s),
        lote=None if lote is None else LoteDevolucionAbiertoOut(id=lote.id, numero=lote.numero),
    )


def decidir(
    s: Session, principal: Principal, *, envio_id: uuid.UUID, datos: DevolverIn, clave: str
) -> DevolucionOut:
    """El envío queda por devolver, sin evento ni cambio de estado (D-01). Reenviar con la misma clave y
    cuerpo devuelve la misma respuesta."""
    fijar_contexto(s, principal)
    # El envío antes que la clave: un reenvío simultáneo espera y recibe la misma respuesta.
    bloquear_envio(s, envio_id)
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
    derivado = motivos_del_intento(s, [envio_id]).get(envio_id)
    if derivado is not None:
        if datos.motivo_codigo is not None:
            raise MotivoInvalido()
        return derivado
    return _motivo_de_catalogo(s, datos.motivo_codigo, datos.observacion)


def _motivo_de_catalogo(s: Session, codigo: str | None, observacion: str | None) -> MotivoDescrito:
    """El motivo elegido para un envío sin intento fallido: activo y con observación si la exige."""
    if codigo is None:
        raise MotivoRequerido()
    elegido = s.execute(_MOTIVO, {"c": codigo}).one_or_none()
    if elegido is None:
        raise MotivoInvalido()
    if elegido.exige_observacion and observacion is None:
        raise ObservacionRequerida()
    return describir_motivo("CATALOGO", codigo, elegido.nombre)


def _decidir(s: Session, actor: uuid.UUID, envio_id: uuid.UUID, datos: DevolverIn) -> DevolucionOut:
    """Exige el envío bloqueado."""
    envio = _envio(s, envio_id)
    estados = [f.estado for f in s.execute(_BULTOS, {"e": envio_id})]  # releídos con el envío bloqueado
    if not hay_devolvible(estados):
        raise NoDevolvible()
    if por_devolver(s, envio_id):
        raise YaPorDevolver()
    motivo = _elegir_motivo(s, envio_id, datos)
    return _registrar(s, actor, envio_id, envio["cuenta_id"], motivo, datos.observacion)


def _registrar(
    s: Session,
    actor: uuid.UUID,
    envio_id: uuid.UUID,
    cuenta_id: uuid.UUID,
    motivo: MotivoDescrito,
    observacion: str | None,
) -> DevolucionOut:
    """Escribe la decisión y su auditoría. Exige el envío bloqueado y ya validado."""
    del_intento = motivo.origen == "INTENTO"
    with savepoint(s, "devoluciones_una_vigente", YaPorDevolver):
        fila = s.execute(
            _INSERTAR,
            {
                "c": cuenta_id,
                "e": envio_id,
                "o": motivo.origen,
                "causa": motivo.codigo if del_intento else None,
                "motivo": None if del_intento else motivo.codigo,
                "obs": observacion,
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


@dataclass(frozen=True)
class _Situacion:
    """Lo que hace falta saber de un envío para consultarlo o marcarlo."""

    cuenta_id: uuid.UUID
    cuenta: str
    guia: str
    estado_nombre: str
    bultos_que_entran: int
    resultado: ResultadoConsulta
    lote_numero: int | None


def _situacion(fila: Any, marcado: bool, lote: LoteDelEnvio | None) -> _Situacion:
    """La regla de `_decidir` (hay bultos devolvibles y no está ya por devolver), dicha como resultado."""
    resultado: ResultadoConsulta = "NO_DEVOLVIBLE"
    numero = None
    if marcado:
        resultado = "YA_POR_DEVOLVER"
    elif hay_devolvible(fila.estados):
        resultado = "SE_PUEDE"
    elif lote is not None and EstadoOperativo.EN_DEVOLUCION in fila.estados:
        resultado, numero = "EN_DEVOLUCION", lote.numero
    return _Situacion(
        cuenta_id=fila.cuenta_id,
        cuenta=fila.cuenta,
        guia=fila.guia,
        estado_nombre=NOMBRE_ESTADO[EstadoOperativo(fila.estado_operativo)],
        bultos_que_entran=sum(e in ADMITE_DEVOLVER for e in fila.estados),
        resultado=resultado,
        lote_numero=numero,
    )


def _situaciones(s: Session, envios: Sequence[uuid.UUID]) -> dict[uuid.UUID, _Situacion]:
    """La situación de cada envío que exista, en tres consultas para todos."""
    if not envios:
        return {}
    filas = s.execute(_ENVIOS, {"envios": list(envios)}).all()
    marcados = por_devolver_de(s, envios)
    lotes = lotes_de(s, envios)
    return {f.id: _situacion(f, f.id in marcados, lotes.get(f.id)) for f in filas}


def consultar(s: Session, codigos: Sequence[str]) -> ConsultaDevolucionOut:
    """Qué pasaría con cada código si se marcara (D-05), en el orden recibido. Solo lectura; exige el
    contexto ya fijado."""
    leidos: list[tuple[str, Resultado, uuid.UUID | None]] = []
    for codigo in codigos:
        # Ningún código guardado es más largo: no se busca, pero no tumba a los demás.
        r = None if len(codigo) > LONGITUD_MAXIMA else resolver_referencia(s, codigo)
        resultado: Resultado = "NO_ENCONTRADO" if r is None else r.resultado
        envio_id = r.candidatos[0].envio_id if r is not None and resultado == "ENCONTRADO" else None
        leidos.append((codigo, resultado, envio_id))
    envios = list({e for _, _, e in leidos if e is not None})
    situaciones = _situaciones(s, envios)
    motivos = motivos_del_intento(s, envios)
    salida = []
    for codigo, resuelto, envio_id in leidos:
        sit = None if envio_id is None else situaciones.get(envio_id)
        if envio_id is None or sit is None:
            sin_envio: ResultadoConsulta = "AMBIGUO" if resuelto == "AMBIGUO" else "NO_ENCONTRADO"
            salida.append(CodigoConsultadoOut(codigo=codigo, resultado=sin_envio))
            continue
        motivo = motivos.get(envio_id) if sit.resultado == "SE_PUEDE" else None
        salida.append(
            CodigoConsultadoOut(
                codigo=codigo,
                resultado=sit.resultado,
                envio_id=envio_id,
                guia=sit.guia,
                cuenta=sit.cuenta,
                bultos=sit.bultos_que_entran,
                motivo=None if motivo is None else motivo.nombre,
                estado_nombre=sit.estado_nombre,
                lote_numero=sit.lote_numero,
            )
        )
    return ConsultaDevolucionOut(resultados=salida)


def marcar(s: Session, principal: Principal, *, datos: MarcarIn, clave: str) -> MarcasOut:
    """Deja por devolver los envíos que se puedan, con resultado por envío (D-05). Reenviar con la misma clave
    y cuerpo devuelve la misma respuesta."""
    fijar_contexto(s, principal)
    respuesta = idempotente(
        s,
        ambito="devoluciones.marcas",
        clave=clave,
        cuerpo=datos.model_dump(mode="json", exclude_none=True),
        ejecutar=lambda: _marcar(s, uuid.UUID(principal.user_id), datos).model_dump(mode="json"),
    )
    return MarcasOut.model_validate(respuesta)


def _marcar(s: Session, actor: uuid.UUID, datos: MarcarIn) -> MarcasOut:
    envios = list(dict.fromkeys(datos.envios))  # sin repetidos, en el orden recibido
    s.execute(_BLOQUEAR_ENVIOS, {"envios": envios})
    situaciones = _situaciones(s, envios)  # releídas con los envíos bloqueados
    por_marcar = [e for e in envios if e in situaciones and situaciones[e].resultado == "SE_PUEDE"]
    motivos = motivos_del_intento(s, por_marcar)
    # El motivo se valida antes de escribir: o se marcan todos los que se pueden o ninguno.
    catalogo = None
    if datos.motivo_codigo is not None or len(motivos) < len(por_marcar):
        catalogo = _motivo_de_catalogo(s, datos.motivo_codigo, datos.observacion)
    salida = []
    for envio_id in envios:
        sit = situaciones.get(envio_id)
        if sit is None:
            salida.append(MarcaOut(envio_id=envio_id, resultado="NO_ENCONTRADO"))
            continue
        marca = MarcaOut(
            envio_id=envio_id,
            resultado="MARCADO" if sit.resultado == "SE_PUEDE" else sit.resultado,
            guia=sit.guia,
            estado_nombre=sit.estado_nombre,
            lote_numero=sit.lote_numero,
        )
        if marca.resultado == "MARCADO":
            derivado = motivos.get(envio_id)
            motivo = derivado or catalogo
            assert motivo is not None  # sin intento fallido, `catalogo` se validó arriba
            # La observación acompaña al motivo elegido, no al derivado del intento.
            observacion = None if derivado else datos.observacion
            _registrar(s, actor, envio_id, sit.cuenta_id, motivo, observacion)
        salida.append(marca)
    return MarcasOut(marcados=len(por_marcar), envios=salida)


def cancelar(
    s: Session, principal: Principal, *, envio_id: uuid.UUID, motivo: str, clave: str
) -> DevolucionOut:
    """Cancela la decisión mientras su lote no se cierre (D-06): el envío sale del lote abierto y vuelve a su
    situación anterior."""
    fijar_contexto(s, principal)
    # El lote antes que el envío, y los dos antes que la clave, como en `decidir`.
    tomar_candado(s, _BLOQUEAR_LOTE_ABIERTO, {"c": _envio(s, envio_id)["cuenta_id"]})
    bloquear_envio(s, envio_id)
    respuesta = idempotente(
        s,
        ambito="devoluciones.cancelacion",
        clave=clave,
        cuerpo={"envio_id": str(envio_id), "motivo": motivo},
        ejecutar=lambda: _cancelar(s, uuid.UUID(principal.user_id), envio_id, motivo).model_dump(mode="json"),
    )
    return DevolucionOut.model_validate(respuesta)


def _cancelar(s: Session, actor: uuid.UUID, envio_id: uuid.UUID, motivo_cancelacion: str) -> DevolucionOut:
    """Exige el lote abierto de la cuenta, si lo hay, y el envío bloqueados."""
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
