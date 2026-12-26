"""Cierre de ruta en la consola (fase 3.4, R44; D-09, D-10, D-11, D-16; ADR-033 §9).

- `resumen_cierre`: qué pasó con cada bulto de la hoja. Entregados, sin resolver (con el repartidor o en la
  calle: EN_PODER_REPARTIDOR, EN_RUTA, CON_NOVEDAD, REPROGRAMADO, ENTREGADO_PARCIAL), retornados, faltantes,
  siniestrados y asignados que nunca se recogieron, más el teléfono activo del repartidor (última
  sincronización e ítems que reportó sin subir, `X-Cola-Restante`). Los retornados se cuentan por los
  RETORNO_BODEGA con `payload.hoja_ruta_id` = esta hoja, porque el retorno limpia la hoja vigente (Pitfall 1,
  ADR-033 §2). El recaudo solo con `recaudo.ver` (T-3.4-33). Sin datos del destinatario.
- `retornar`: bodega escanea lo que vuelve (D-09; quien recibe escanea). RETORNO_BODEGA a la bodega principal
  con `payload.hoja_ruta_id` y, en el mismo savepoint (D-16), si el envío no tiene intentos agotados y la
  última novedad no fue por daño, NOVEDAD_DECISION `{decision: REINTENTAR, automatica: true}` con quien
  escanea como actor: el bulto queda DISPONIBLE_ASIGNACION para otra hoja. Agotado o DANO quedan
  DEVUELTO_BODEGA esperando al coordinador, y también el de un envío por devolver (D-03 de 4.1, ADR-035 §3),
  que va a su lote, y el de un envío con otro bulto ya en devolución o devuelto. El aviso de ítems sin subir
  no bloquea.
- `confirmar_faltante`: el coordinador confirma el FALTANTE de un bulto con esta hoja vigente, con observación
  (D-11); nada pasa a FALTANTE solo. `registrar_evento` guarda el responsable (último custodio) en
  `_servidor.responsables` y exige también la observación.
- `legalizar` (D-13, D-14): quien recibe el efectivo en caja confirma, por envío, lo que el repartidor cobró
  en esta hoja: RECAUDO_LEGALIZADO del envío (sin bulto) con `{hoja_ruta_id, valor, medio: EFECTIVO}` y la
  sesión como actor. Acepta la hoja EN_CURSO o CERRADA (el efectivo entregado después del regreso también se
  legaliza). Lo que ya no está en poder es YA_LEGALIZADO y lo que no se cobró en esta hoja,
  NO_ES_DE_ESTA_HOJA; lo no confirmado sigue en poder.
- `registrar_regreso` (D-12, R34): espejo de la salida. Hoja FOR UPDATE (espera a todo lote de sync o escaneo
  que la tenga FOR SHARE y los bloquea mientras tanto: Pitfall 3), EN_CURSO, ningún bulto sin resolver
  (`CIERRE_CON_PENDIENTES`) y km >= el de la salida; DESASIGNADO de lo ASIGNADO que nunca se recogió (Q4) y
  la hoja CERRADA con quién recibió, la hora del servidor y la del dispositivo. No es evento del envío; queda
  en la auditoría (HOJA_REGRESO). La legalización pendiente no lo impide (D-14).

Todo evento pasa por `registrar_evento` (regla 3): este módulo no escribe estados. Escrituras idempotentes
(regla 4) con ids `uuid5(NAMESPACE_RUTAS, "<ámbito>:<clave>:<bulto>[:<paso>]")`. Candados hoja (FOR SHARE) →
envío (FOR UPDATE), y el bulto se relee con el envío bloqueado (Pitfall 8 de 3.1). Consultas constantes.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente
from app.core.permisos import permisos_de
from app.modules.bodega.comun import bloquear_envio, origenes
from app.modules.bodega.errores import BultoNoEncontrado
from app.modules.entregas.recaudo import Cobro, cobrados_de_hoja, cobros_de_hoja
from app.modules.envios.devolucion import devuelto_en_parte, por_devolver
from app.modules.envios.errores import HojaCerrada, ZonaRequerida
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.intentos import politica_del_envio
from app.modules.envios.resolver import Terminal, identificar_bulto
from app.modules.envios.servicio import registrar_evento
from app.modules.etiquetas.codigo import codigo_mostrado
from app.modules.hojas_ruta.comun import (
    NAMESPACE_RUTAS,
    Hoja,
    hoja_compartida,
    hoja_para_actualizar,
    hoja_sin_candado,
)
from app.modules.hojas_ruta.errores import (
    CierreConPendientes,
    HojaNoEnCurso,
    KmRegresoInvalido,
    NoEsDeEstaHoja,
)
from app.modules.hojas_ruta.esquemas import HojaOut
from app.modules.hojas_ruta.esquemas_cierre import (
    AvisoTelefono,
    BultoCierreOut,
    CierreOut,
    FaltanteIn,
    FaltanteOut,
    HojaCierreOut,
    LegalizacionIn,
    LegalizacionOut,
    MotivoSinDecision,
    RecaudoCierreOut,
    RegresoIn,
    ResultadoLegalizacion,
    ResultadoLegalizacionOut,
    ResultadoRetorno,
    RetornoIn,
    RetornoOut,
    TelefonoCierreOut,
)
from app.modules.hojas_ruta.hojas import OBJETO, detalle_interno, escribir_hoja
from app.modules.recepcion.lecturas import bodega_principal

E = EstadoOperativo
#: Estados desde los que un usuario registra RETORNO_BODEGA (de la matriz, nunca a mano).
ADMITE_RETORNO: frozenset[str] = origenes(TipoEvento.RETORNO_BODEGA)
#: Bultos con esta hoja vigente que siguen con el repartidor o en la calle: impiden cerrar (D-10, D-11).
SIN_RESOLVER: tuple[str, ...] = tuple(
    e.value for e in (E.EN_PODER_REPARTIDOR, E.EN_RUTA, E.CON_NOVEDAD, E.REPROGRAMADO, E.ENTREGADO_PARCIAL)
)
_CERRADA = "CERRADA"
_EN_CURSO = "EN_CURSO"
_DANO = "DANO"
_EFECTIVO = "EFECTIVO"

# Lo que el cierre muestra de un bulto, sin datos del destinatario. Posición y código mostrado como en
# `hojas._BULTOS`; `causa`, la del último INTENTO_FALLIDO del bulto en ESTA hoja (`:hs`) por hora efectiva,
# sin conflictos: la de una novedad de otra salida no decide el D-16 de hoy ni se muestra (WR-05 de la
# revisión de 3.4). Un bulto que hoy volvió sin novedad no tiene causa.
_SELECT_BULTO = (
    "select b.id as bulto_id, b.envio_id, e.guia_lucg as guia, b.codigo, b.estado::text as estado,"
    " b.hoja_ruta_id,"
    " coalesce(rel.origen = 'CAPTURA' or not rb.anunciado, false) as de_captura,"
    " coalesce(rb.posicion, (select count(*) from app.bultos x where x.envio_id = b.envio_id"
    "   and (x.codigo, x.id) <= (b.codigo, b.id))) as posicion,"
    " (select count(*) from app.bultos x where x.envio_id = b.envio_id) as total,"
    " (select ev.payload ->> 'causa' from app.eventos ev where ev.envio_id = b.envio_id"
    "   and (ev.bulto_id = b.id or ev.bulto_id is null) and ev.payload ->> 'hoja_ruta_id' = :hs"
    "   and ev.tipo = 'INTENTO_FALLIDO' and ev.actor_tipo = 'USUARIO'"
    "   and (ev.payload -> '_servidor' -> 'conflicto') is null"
    "   order by app.hora_efectiva(ev) desc nulls last, ev.id desc limit 1) as causa"
    " from app.bultos b join app.envios e on e.id = b.envio_id"
    " left join app.relacion_bultos rb on rb.bulto_id = b.id"
    " left join app.relaciones rel on rel.id = rb.relacion_id"
)
_ORDEN = " order by e.guia_lucg, posicion, b.id"
_BULTO = text(f"{_SELECT_BULTO} where b.id = :b")
_BULTOS_EN_HOJA = text(
    f"{_SELECT_BULTO} where b.hoja_ruta_id = :h and b.estado::text = any(:estados){_ORDEN}"
)
# Retornados por eventos (Pitfall 1): el RETORNO_BODEGA limpia la hoja vigente, así que se buscan los
# RETORNO_BODEGA sin conflicto cuyo payload trae esta hoja.
_RETORNO_DE_HOJA = (
    "select 1 from app.eventos ev where ev.envio_id = b.envio_id"
    " and (ev.bulto_id = b.id or ev.bulto_id is null) and ev.tipo = 'RETORNO_BODEGA'"
    " and ev.payload ->> 'hoja_ruta_id' = :hs and (ev.payload -> '_servidor' -> 'conflicto') is null"
)
_RETORNADOS = text(
    f"{_SELECT_BULTO} where"  # noqa: S608 (solo constantes del módulo)
    " b.envio_id in (select ev.envio_id from app.eventos ev"
    "   where ev.tipo = 'RETORNO_BODEGA' and ev.payload ->> 'hoja_ruta_id' = :hs)"
    f" and exists ({_RETORNO_DE_HOJA}){_ORDEN}"
)
_YA_RETORNADO = text(
    f"select exists ({_RETORNO_DE_HOJA}) from app.bultos b where b.id = :b"  # noqa: S608
)
_RESPONSABLE = text(
    "select r ->> 'custodia_id' from app.eventos ev,"
    " jsonb_array_elements(ev.payload -> '_servidor' -> 'responsables') r"
    " where ev.id = :id and r ->> 'bulto_id' = :b"
)
_SIN_RESOLVER = text(
    "select count(*) from app.bultos where hoja_ruta_id = :h and estado::text = any(:estados)"
)
_SALIDA_KM = text("select salida_km from app.hojas_ruta where id = :h")
_REGRESO = text(
    "update app.hojas_ruta set estado = 'CERRADA', regreso_recibido_por = :a, regreso_en = now(),"
    " regreso_hora_dispositivo = :hd, regreso_km = :km where id = :h"
)
_TELEFONO = text(
    "select ultima_sincronizacion_en, pendientes_reportados from app.dispositivos_repartidor"
    " where usuario_id = :u and estado = 'ACTIVO'"
)


# --- lectura del bulto y del teléfono -----------------------------------------------------------------------


@dataclass(frozen=True)
class _Bulto:
    id: uuid.UUID
    envio_id: uuid.UUID
    estado: str
    hoja_ruta_id: uuid.UUID | None
    codigo_mostrado: str
    causa: str | None


def _a_bulto(f: Any) -> _Bulto:
    return _Bulto(
        id=uuid.UUID(str(f["bulto_id"])),
        envio_id=uuid.UUID(str(f["envio_id"])),
        estado=f["estado"],
        hoja_ruta_id=None if f["hoja_ruta_id"] is None else uuid.UUID(str(f["hoja_ruta_id"])),
        codigo_mostrado=codigo_mostrado(
            f["codigo"], de_captura=bool(f["de_captura"]), guia=f["guia"], posicion=int(f["posicion"])
        ),
        causa=f["causa"],
    )


def _leer_bulto(s: Session, bulto_id: uuid.UUID, hoja_id: uuid.UUID) -> _Bulto:
    """El bulto con la causa de su último intento en `hoja_id` (WR-05)."""
    fila = s.execute(_BULTO, {"b": bulto_id, "hs": str(hoja_id)}).mappings().one_or_none()
    if fila is None:
        raise BultoNoEncontrado()
    return _a_bulto(fila)


def _bulto_bloqueado(s: Session, bulto_id: uuid.UUID, hoja_id: uuid.UUID) -> _Bulto:
    """El bulto releído con su envío FOR UPDATE; después del candado de la hoja (orden hoja → envío)."""
    bloquear_envio(s, _leer_bulto(s, bulto_id, hoja_id).envio_id)
    return _leer_bulto(s, bulto_id, hoja_id)


def _bulto_cierre(f: Any) -> BultoCierreOut:
    b = _a_bulto(f)
    return BultoCierreOut(
        bulto_id=b.id,
        envio_id=b.envio_id,
        guia=f["guia"],
        codigo_mostrado=b.codigo_mostrado,
        posicion=f"{int(f['posicion'])} de {int(f['total'])}",
        estado=E(b.estado),
        causa=b.causa,
    )


def _telefono(s: Session, hoja: Hoja) -> TelefonoCierreOut | None:
    """Teléfono activo del repartidor de la hoja; ITEMS_SIN_SUBIR si reportó pendientes (D-11, A7)."""
    if hoja.repartidor_usuario_id is None:
        return None
    f = s.execute(_TELEFONO, {"u": hoja.repartidor_usuario_id}).mappings().one_or_none()
    if f is None:
        return None
    pendientes = f["pendientes_reportados"]
    aviso: AvisoTelefono | None = "ITEMS_SIN_SUBIR" if pendientes else None
    return TelefonoCierreOut(
        ultima_sincronizacion_en=f["ultima_sincronizacion_en"], pendientes_reportados=pendientes, aviso=aviso
    )


# --- resumen ----------------------------------------------------------------------------------------------


def _lista(s: Session, hoja_id: uuid.UUID, *estados: str) -> list[BultoCierreOut]:
    filas = s.execute(
        _BULTOS_EN_HOJA, {"h": hoja_id, "hs": str(hoja_id), "estados": list(estados)}
    ).mappings()
    return [_bulto_cierre(f) for f in filas]


def resumen_cierre(s: Session, principal: Principal, hoja_id: uuid.UUID) -> CierreOut:
    """Resumen del cierre de la hoja (D-11). No escribe nada; 404 si la hoja no existe."""
    fijar_contexto(s, principal)
    h = hoja_sin_candado(s, hoja_id)
    sin_resolver = _lista(s, hoja_id, *SIN_RESOLVER)
    retornados = [_bulto_cierre(f) for f in s.execute(_RETORNADOS, {"hs": str(hoja_id)}).mappings()]
    # Lo COBRADO de la hoja por legalizar (D-13); sin `recaudo.ver`, null (T-3.4-33).
    recaudo: list[RecaudoCierreOut] | None = None
    if "recaudo.ver" in permisos_de(principal.roles):
        recaudo = [
            RecaudoCierreOut(envio_id=c.envio_id, guia=c.guia, valor=c.valor)
            for c in cobrados_de_hoja(s, hoja_id)
        ]
    return CierreOut(
        hoja=HojaCierreOut(
            id=h.id,
            numero=h.numero,
            fecha=h.fecha,
            estado=h.estado,
            repartidor_id=h.repartidor_id,
            repartidor_nombre=h.repartidor_nombre,
            vehiculo_id=h.vehiculo_id,
            vehiculo_placa=h.vehiculo_placa,
        ),
        entregados=_lista(s, hoja_id, E.ENTREGADO.value),
        sin_resolver=sin_resolver,
        retornados=retornados,
        faltantes=_lista(s, hoja_id, E.FALTANTE.value),
        siniestrados=_lista(s, hoja_id, E.SINIESTRADO.value),
        asignados_sin_recoger=_lista(s, hoja_id, E.ASIGNADO.value),
        recaudo=recaudo,
        recaudo_total=None if recaudo is None else sum((r.valor for r in recaudo), Decimal(0)),
        telefono=_telefono(s, h),
        puede_cerrar=h.estado == _EN_CURSO and not sin_resolver,
    )


# --- retorno por escaneo ----------------------------------------------------------------------------------


def _evento(
    s: Session,
    *,
    id_: uuid.UUID,
    tipo: TipoEvento,
    actor: uuid.UUID,
    bulto: _Bulto,
    payload: dict[str, Any],
    hora_dispositivo: datetime | None,
    ubicacion_id: uuid.UUID | None,
) -> None:
    registrar_evento(
        s,
        EventoNuevo(
            id=id_,
            envio_id=bulto.envio_id,
            bulto_id=bulto.id,
            tipo=tipo,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=actor,
            hora_dispositivo=hora_dispositivo,
            ubicacion_id=ubicacion_id,
            payload=payload,
        ),
    )


def retornar(
    s: Session, principal: Principal, hoja_id: uuid.UUID, datos: RetornoIn, clave: str
) -> RetornoOut:
    """Escaneo de retorno (D-09, D-10, D-16). Reenviar con la misma clave y código devuelve la misma
    respuesta sin eventos nuevos; la hora del dispositivo no entra en la comparación."""
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    respuesta = idempotente(
        s,
        ambito="hojas_ruta.retorno",
        clave=clave,
        cuerpo={"hoja_ruta_id": str(hoja_id), "codigo": datos.codigo},
        ejecutar=lambda: _retornar(s, actor, hoja_id, datos, clave).model_dump(mode="json"),
    )
    return RetornoOut.model_validate(respuesta)


def _retornar(s: Session, actor: uuid.UUID, hoja_id: uuid.UUID, datos: RetornoIn, clave: str) -> RetornoOut:
    h = hoja_compartida(s, hoja_id)
    aviso = t.aviso if (t := _telefono(s, h)) is not None else None
    identificado = identificar_bulto(s, datos.codigo, admite=ADMITE_RETORNO)
    if isinstance(identificado, Terminal):
        # AGOTADO: la guía no señala ningún bulto que pueda volver (todos entregados o ya en bodega).
        resultado: ResultadoRetorno = (
            "NO_RETORNABLE" if identificado.resultado == "AGOTADO" else identificado.resultado
        )
        return RetornoOut(resultado=resultado, aviso_telefono=aviso)
    b = _bulto_bloqueado(s, identificado.bulto_id, h.id)
    comun: dict[str, Any] = {"bulto_id": b.id, "codigo_mostrado": b.codigo_mostrado, "aviso_telefono": aviso}

    rechazo = _rechazo(s, h, b)
    if rechazo is not None:
        return RetornoOut(resultado=rechazo, estado_bulto=E(b.estado), **comun)

    payload = {"hoja_ruta_id": str(h.id)}
    _evento(
        s,
        id_=uuid.uuid5(NAMESPACE_RUTAS, f"retornos:{clave}:{b.id}"),
        tipo=TipoEvento.RETORNO_BODEGA,
        actor=actor,
        bulto=b,
        payload=payload,
        hora_dispositivo=datos.hora_dispositivo,
        ubicacion_id=bodega_principal(s),
    )
    motivo = _decidir(s, actor, b, payload, datos.hora_dispositivo, clave)
    return RetornoOut(
        resultado="RETORNADO",
        estado_bulto=E(_leer_bulto(s, b.id, h.id).estado),
        decision_automatica=motivo is None,
        motivo_sin_decision=motivo,
        **comun,
    )


def _rechazo(s: Session, h: Hoja, b: _Bulto) -> ResultadoRetorno | None:
    """Por qué lo leído no se retorna en esta hoja, o None si se retorna. Con la hoja CERRADA solo vuelve un
    FALTANTE de esta hoja (el bulto aparece, D-11)."""
    if b.estado == E.ENTREGADO.value:
        return "ENTREGADO"
    if b.hoja_ruta_id != h.id:
        if b.hoja_ruta_id is not None:
            return "DE_OTRA_HOJA"
        ya = s.execute(_YA_RETORNADO, {"b": b.id, "hs": str(h.id)}).scalar_one()
        return "YA_RETORNADO" if ya else "NO_RETORNABLE"
    if b.estado not in ADMITE_RETORNO:
        return "NO_RETORNABLE"
    if h.estado == _CERRADA and b.estado != E.FALTANTE.value:
        return "NO_RETORNABLE"
    return None


def _decidir(
    s: Session,
    actor: uuid.UUID,
    b: _Bulto,
    payload: dict[str, Any],
    hora_dispositivo: datetime,
    clave: str,
) -> MotivoSinDecision | None:
    """D-16 en el mismo savepoint del retorno: si el envío no está por devolver ni devuelto en parte (ADR-035
    §3; se mira primero, con el envío bloqueado), quedan intentos y la última novedad del bulto en esta hoja
    no fue por daño (WR-05: una DANO de otra salida no cuenta), el envío queda disponible para otra hoja
    (NOVEDAD_DECISION REINTENTAR automática). Devuelve el motivo por el que no se decidió, o None si se
    decidió."""
    if por_devolver(s, b.envio_id):
        return "POR_DEVOLVER"
    if devuelto_en_parte(s, b.envio_id):
        return "DEVUELTO_EN_PARTE"
    if politica_del_envio(s, b.envio_id, datetime.now(UTC)).agotado:
        return "AGOTADO"
    if b.causa == _DANO:
        return "DANO"
    try:
        _evento(
            s,
            id_=uuid.uuid5(NAMESPACE_RUTAS, f"retornos:{clave}:{b.id}:decision"),
            tipo=TipoEvento.NOVEDAD_DECISION,
            actor=actor,
            bulto=b,
            payload={"decision": "REINTENTAR", "automatica": True, **payload},
            hora_dispositivo=hora_dispositivo,
            ubicacion_id=None,
        )
    except ZonaRequerida:
        # El savepoint de `registrar_evento` ya deshizo la decisión; el retorno queda (ADR-028 §1).
        return "SIN_ZONA"
    return None


# --- FALTANTE confirmado por el coordinador ---------------------------------------------------------------


def confirmar_faltante(
    s: Session, principal: Principal, hoja_id: uuid.UUID, datos: FaltanteIn, clave: str
) -> FaltanteOut:
    """FALTANTE de un bulto de esta hoja con observación (D-11). Reenviar con la misma clave y cuerpo
    devuelve la misma respuesta sin otro evento."""
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    respuesta = idempotente(
        s,
        ambito="hojas_ruta.faltante",
        clave=clave,
        cuerpo={"hoja_ruta_id": str(hoja_id), **datos.model_dump(mode="json")},
        ejecutar=lambda: _confirmar_faltante(s, actor, hoja_id, datos, clave).model_dump(mode="json"),
    )
    return FaltanteOut.model_validate(respuesta)


def _confirmar_faltante(
    s: Session, actor: uuid.UUID, hoja_id: uuid.UUID, datos: FaltanteIn, clave: str
) -> FaltanteOut:
    h = hoja_compartida(s, hoja_id)
    b = _bulto_bloqueado(s, datos.bulto_id, h.id)
    if b.hoja_ruta_id != h.id:
        raise NoEsDeEstaHoja()
    # La matriz decide desde qué estados (EN_PODER_REPARTIDOR, EN_RUTA, ENTREGADO_PARCIAL, CON_NOVEDAD,
    # REPROGRAMADO): lo demás es TRANSICION_INVALIDA. Sin ubicación: la custodia queda NINGUNA.
    id_ = uuid.uuid5(NAMESPACE_RUTAS, f"faltantes:{clave}:{b.id}")
    _evento(
        s,
        id_=id_,
        tipo=TipoEvento.FALTANTE,
        actor=actor,
        bulto=b,
        payload={"hoja_ruta_id": str(h.id), "observacion": datos.observacion},
        hora_dispositivo=None,  # la consola no la manda: vale la hora del servidor
        ubicacion_id=None,
    )
    responsable = s.execute(_RESPONSABLE, {"id": id_, "b": str(b.id)}).scalar_one_or_none()
    return FaltanteOut(
        bulto_id=b.id,
        estado_bulto=E(_leer_bulto(s, b.id, h.id).estado),
        responsable_id=None if responsable is None else uuid.UUID(responsable),
    )


# --- legalización del recaudo (D-13, D-14) ----------------------------------------------------------------


def legalizar(
    s: Session, principal: Principal, hoja_id: uuid.UUID, datos: LegalizacionIn, clave: str
) -> LegalizacionOut:
    """RECAUDO_LEGALIZADO de cada envío pedido cuyo cobro de esta hoja sigue en poder. Reenviar con la misma
    clave y los mismos envíos (en cualquier orden) devuelve la misma respuesta sin eventos nuevos."""
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    respuesta = idempotente(
        s,
        ambito="hojas_ruta.legalizacion",
        clave=clave,
        cuerpo={"hoja_ruta_id": str(hoja_id), "envios": sorted(str(e) for e in datos.envios)},
        ejecutar=lambda: _legalizar(s, actor, hoja_id, datos, clave).model_dump(mode="json"),
    )
    return LegalizacionOut.model_validate(respuesta)


def _legalizar(
    s: Session, actor: uuid.UUID, hoja_id: uuid.UUID, datos: LegalizacionIn, clave: str
) -> LegalizacionOut:
    h = hoja_compartida(s, hoja_id)
    if h.estado not in (_EN_CURSO, _CERRADA):
        raise HojaNoEnCurso()
    pedidos = set(datos.envios)
    # Candados hoja → envío, solo de los envíos cobrados en esta hoja (en orden), y relectura ya bloqueados.
    for envio in sorted(c.envio_id for c in cobros_de_hoja(s, hoja_id) if c.envio_id in pedidos):
        bloquear_envio(s, envio)
    cobros: dict[uuid.UUID, Cobro] = {c.envio_id: c for c in cobros_de_hoja(s, hoja_id)}

    total = Decimal(0)
    resultados: list[ResultadoLegalizacionOut] = []
    for envio in datos.envios:
        cobro = cobros.get(envio)
        resultado: ResultadoLegalizacion
        if cobro is None:
            resultado = "NO_ES_DE_ESTA_HOJA"
        elif not cobro.en_poder:
            resultado = "YA_LEGALIZADO"
        else:
            registrar_evento(
                s,
                EventoNuevo(
                    id=uuid.uuid5(NAMESPACE_RUTAS, f"legalizaciones:{clave}:{envio}"),
                    envio_id=envio,
                    tipo=TipoEvento.RECAUDO_LEGALIZADO,
                    actor_tipo=ActorTipo.USUARIO,
                    actor_id=actor,
                    payload={"hoja_ruta_id": str(hoja_id), "valor": str(cobro.valor), "medio": _EFECTIVO},
                ),
            )
            total += cobro.valor
            resultado = "LEGALIZADO"
        resultados.append(ResultadoLegalizacionOut(envio_id=envio, resultado=resultado))
    restante = sum((c.valor for c in cobrados_de_hoja(s, hoja_id)), Decimal(0))
    return LegalizacionOut(resultados=resultados, total_legalizado=total, en_poder_restante=restante)


# --- regreso del vehículo (D-12, R34) ---------------------------------------------------------------------


def registrar_regreso(
    s: Session, principal: Principal, hoja_id: uuid.UUID, datos: RegresoIn, clave: str
) -> HojaOut:
    """Registra el regreso (D-12): la hoja pasa a CERRADA. El cuerpo canónico no lleva la hora del dispositivo
    (vale la de la primera vez); reenviar con la misma clave relee la hoja sin otro cambio."""
    return escribir_hoja(
        s,
        principal,
        ambito="hojas_ruta.regreso",
        clave=clave,
        cuerpo={"hoja_ruta_id": str(hoja_id), "km": datos.km},
        ejecutar=lambda actor, ver: _regreso(s, actor, hoja_id, datos, clave, ver),
    )


def _regreso(
    s: Session, actor: uuid.UUID, hoja_id: uuid.UUID, datos: RegresoIn, clave: str, ver_recaudo: bool
) -> HojaOut:
    h = hoja_para_actualizar(s, hoja_id)
    if h.estado == _CERRADA:
        raise HojaCerrada()
    if h.estado != _EN_CURSO:
        raise HojaNoEnCurso()
    pendientes = int(s.execute(_SIN_RESOLVER, {"h": hoja_id, "estados": list(SIN_RESOLVER)}).scalar_one())
    if pendientes:
        raise CierreConPendientes(pendientes)
    salida_km = s.execute(_SALIDA_KM, {"h": hoja_id}).scalar_one()
    if datos.km is not None and salida_km is not None and datos.km < salida_km:
        raise KmRegresoInvalido()

    # Q4: lo asignado que el repartidor nunca recogió sigue en bodega; vuelve a quedar disponible. Con la hoja
    # FOR UPDATE ningún lote ni asignación lo cambia; el envío se bloquea igual (orden hoja → envío).
    sin_recoger = sorted(_lista(s, hoja_id, E.ASIGNADO.value), key=lambda b: (b.envio_id, b.bulto_id))
    for b in sin_recoger:
        bloqueado = _bulto_bloqueado(s, b.bulto_id, h.id)
        _evento(
            s,
            id_=uuid.uuid5(NAMESPACE_RUTAS, f"regreso:{clave}:{b.bulto_id}"),
            tipo=TipoEvento.DESASIGNADO,
            actor=actor,
            bulto=bloqueado,
            payload={"hoja_ruta_id": str(h.id)},
            hora_dispositivo=datos.hora_dispositivo,
            ubicacion_id=None,
        )

    s.execute(_REGRESO, {"a": actor, "hd": datos.hora_dispositivo, "km": datos.km, "h": hoja_id})
    auditar(
        s,
        actor_id=actor,
        accion="HOJA_REGRESO",
        objeto=OBJETO,
        objeto_id=hoja_id,
        antes={"estado": _EN_CURSO},
        despues={"estado": _CERRADA, "km": datos.km, "desasignados": len(sin_recoger)},
        motivo=None,
    )
    return detalle_interno(s, hoja_id, ver_recaudo=ver_recaudo)
