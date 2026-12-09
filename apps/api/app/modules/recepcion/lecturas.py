"""Recepción por escaneo contra una relación de llegada (D-05, D-07, D-09, D-14; R31; ADR-024).

Cada lectura recibe al instante un bulto con su RECEPCION_ESCANEO (actor USUARIO = el operador, custodia
BODEGA en la bodega principal activa, `hora_dispositivo` conservada). Todo evento pasa por `registrar_evento`
(regla 3): este módulo nunca escribe en app.eventos, app.envios ni app.bultos; solo cambia el estado de las
relaciones.

Orden de una lectura (RESEARCH, Patrón 2; Pitfalls 3 y 4), en la transacción de la sesión:
1. La relación de la sesión debe estar lista para recibir (no IMPORTANDO ni FALLIDA).
2. `resolver_referencia` con la cuenta de la relación: lo de otra cuenta es NO_ENCONTRADO, sin detalles
   (T-2.3-45).
3. Candados en orden fijo: las relaciones implicadas (`FOR UPDATE`, por id) y después el envío (`FOR UPDATE`;
   `registrar_evento` vuelve a tomarlo sin problema). El bulto se elige con el envío bloqueado: dos lecturas
   concurrentes de la misma referencia reciben bultos distintos.
4. Nivel bulto: ese bulto. Referencia o guía LUCG: el primer bulto por recibir de la relación por
   (codigo, id).
5. Un bulto de otra relación de la cuenta se recibe en esa (RECIBIDO_OTRA_RELACION); una relación CERRADA que
   recibe vuelve a EN_RECEPCION (acta complementaria, ADR-024).
6. Con `danado`, DIFERENCIA_RECEPCION en la misma transacción (D-09); sobre un bulto ya recibido identificado
   por su código, solo la diferencia.

La `Idempotency-Key` de cada escritura se resuelve con `ejecutar_idempotente` dentro de un savepoint: si otra
petición con la misma clave guardó primero, lo hecho aquí se deshace y se devuelve la respuesta guardada.
"""

import re
import uuid
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.db import fijar_contexto
from app.core.idempotency import ejecutar_idempotente
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.resolver import LONGITUD_MAXIMA, resolver_referencia
from app.modules.envios.servicio import registrar_evento
from app.modules.recepcion.errores import (
    CausaInvalida,
    FotoNoEncontrada,
    FotoObligatoria,
    OrigenInvalido,
    RelacionNoAbierta,
    RelacionNoEncontrada,
)
from app.modules.recepcion.esquemas import (
    CandidatoOut,
    DanoIn,
    LecturaOut,
    ResultadoLectura,
)
from app.modules.recepcion.relaciones import avance

#: Orígenes de una novedad (docs/dominio/catalogos.md; B-05: aliado y tercero se registran como EXTERNO).
ORIGENES = frozenset({"DESTINATARIO", "REMITENTE", "EXTERNO", "LUCG", "OTRO"})
#: Estados de bulto que todavía no llegaron a LUCG (los mismos del avance).
POR_RECIBIR = ("GUIA_CREADA", "PENDIENTE_RECOGIDA", "EN_TRANSITO_A_LUCG")
#: Estados de una relación que admiten recepción (una CERRADA vuelve a EN_RECEPCION, ADR-024).
_RECIBEN = frozenset({"ABIERTA", "EN_RECEPCION", "CERRADA"})
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_AMBITO_LECTURAS = "recepcion.lecturas"


# --- utilidades ----------------------------------------------------------------------------------


def _idempotente(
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


def _relacion(s: Session, relacion_id: uuid.UUID) -> RowMapping:
    """La relación (404 si no existe o no es visible) lista para recibir (409 RELACION_NO_ABIERTA si no)."""
    fila = (
        s.execute(
            text("select id, cuenta_id, estado from app.relaciones where id = :id"), {"id": relacion_id}
        )
        .mappings()
        .one_or_none()
    )
    if fila is None:
        raise RelacionNoEncontrada()
    if fila["estado"] not in _RECIBEN:
        raise RelacionNoAbierta()
    return fila


def _bloquear_relaciones(s: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    """FOR UPDATE de las relaciones, en orden de id (sin interbloqueos entre sesiones); id → estado."""
    filas = s.execute(
        text("select id, estado from app.relaciones where id = any(:ids) order by id for update"),
        {"ids": sorted(ids)},
    ).all()
    return {uuid.UUID(str(f.id)): f.estado for f in filas}


def _abrir_recepcion(s: Session, relacion_id: uuid.UUID) -> None:
    """La relación que recibe pasa a EN_RECEPCION (desde ABIERTA o, si llegó tarde, desde CERRADA)."""
    s.execute(
        text(
            "update app.relaciones set estado = 'EN_RECEPCION'"
            " where id = :id and estado in ('ABIERTA', 'CERRADA')"
        ),
        {"id": relacion_id},
    )


def _bodega_principal(s: Session) -> uuid.UUID | None:
    """Bodega principal activa (custodia BODEGA APARTADO); sin ella `registrar_evento` rechaza la custodia."""
    bodega = s.execute(text("select id from app.bodegas where principal and activo")).scalar_one_or_none()
    return None if bodega is None else uuid.UUID(str(bodega))


def ruta_foto(cuenta_id: uuid.UUID, sha256: str) -> str:
    """`recepcion/{cuenta}/{sha256}.jpg` en el bucket evidencias (la arma el servidor, nunca el cliente)."""
    return f"recepcion/{cuenta_id}/{sha256}.jpg"


def exigir_foto(cuenta_id: uuid.UUID, foto_id: str) -> None:
    """La foto existe en Storage para la cuenta; FOTO_NO_ENCONTRADA si el id no es un sha256 o no está."""
    if not _SHA256.fullmatch(foto_id):
        raise FotoNoEncontrada()
    try:
        storage.descargar(get_settings().storage_bucket_evidencias, ruta_foto(cuenta_id, foto_id))
    except storage.ObjetoNoEncontrado:
        raise FotoNoEncontrada() from None


def _validar_dano(s: Session, cuenta_id: uuid.UUID, danado: DanoIn) -> None:
    """D-09: causa activa del catálogo, origen permitido y foto obligatoria que exista en Storage."""
    activa = s.execute(
        text("select exists (select 1 from app.causas_novedad where codigo = :c and activo)"),
        {"c": danado.causa},
    ).scalar_one()
    if not activa:
        raise CausaInvalida()
    if danado.origen not in ORIGENES:
        raise OrigenInvalido()
    if danado.foto_id is None:
        raise FotoObligatoria()
    exigir_foto(cuenta_id, danado.foto_id)


# --- recibir -------------------------------------------------------------------------------------


_BULTO_POR_CODIGO = text(
    "select b.id, b.envio_id, rb.relacion_id from app.bultos b"
    " left join app.relacion_bultos rb on rb.bulto_id = b.id"
    " where b.cuenta_id = :c and b.codigo = :v"
)
_RELACION_DEL_ENVIO = text("select relacion_id from app.relacion_bultos where envio_id = :e limit 1")
_SIGUIENTE_POR_RECIBIR = text(
    "select b.id from app.bultos b join app.relacion_bultos rb on rb.bulto_id = b.id"
    " where b.envio_id = :e and rb.relacion_id = :r and b.estado::text = any(:por_recibir)"
    " order by b.codigo, b.id limit 1"
)
_BULTO = text(
    "select b.id, b.codigo, b.estado::text as estado, b.envio_id, e.guia_lucg, rb.posicion,"
    " (select count(*) from app.relacion_bultos x where x.relacion_id = rb.relacion_id"
    "   and x.envio_id = rb.envio_id) as total"
    " from app.bultos b join app.envios e on e.id = b.envio_id"
    " join app.relacion_bultos rb on rb.bulto_id = b.id where b.id = :b"
)


def recibir(
    s: Session,
    *,
    principal: Principal,
    relacion_id: uuid.UUID,
    codigo: str,
    danado: DanoIn | None,
    hora_dispositivo: datetime,
    clave: str | None = None,
) -> LecturaOut:
    """Recibe el bulto que corresponde a lo leído (o explica por qué no) en la transacción de `s`.

    Con `clave`, reenviar la misma lectura devuelve la misma respuesta sin otro evento; la misma clave con
    otra lectura es 422 IDEMPOTENCY_KEY_REUTILIZADA.
    """
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    cuerpo = {
        "relacion_id": str(relacion_id),
        "codigo": codigo,
        "danado": None if danado is None else danado.model_dump(mode="json"),
        "hora_dispositivo": hora_dispositivo.isoformat(),
    }

    def ejecutar() -> dict[str, Any]:
        return _recibir(s, actor, relacion_id, codigo, danado, hora_dispositivo).model_dump(mode="json")

    respuesta = _idempotente(s, ambito=_AMBITO_LECTURAS, clave=clave, cuerpo=cuerpo, ejecutar=ejecutar)
    return LecturaOut.model_validate(respuesta)


def _recibir(
    s: Session,
    actor: uuid.UUID,
    relacion_id: uuid.UUID,
    codigo: str,
    danado: DanoIn | None,
    hora: datetime,
) -> LecturaOut:
    rel = _relacion(s, relacion_id)
    cuenta_id = uuid.UUID(str(rel["cuenta_id"]))
    if danado is not None:
        _validar_dano(s, cuenta_id, danado)

    def salida(resultado: ResultadoLectura, **datos: Any) -> LecturaOut:
        return LecturaOut(resultado=resultado, avance=avance(s, relacion_id), **datos)

    if len(codigo) > LONGITUD_MAXIMA:  # ningún código ni referencia guardado es tan largo
        return salida("NO_ENCONTRADO")
    resolucion = resolver_referencia(s, codigo, cuenta_id)
    if resolucion.resultado == "NO_ENCONTRADO":
        return salida("NO_ENCONTRADO")
    if resolucion.resultado == "AMBIGUO":
        candidatos = [CandidatoOut(envio_id=c.envio_id, guia_lucg=c.guia_lucg) for c in resolucion.candidatos]
        return salida("AMBIGUO", candidatos=candidatos)

    envio_id = resolucion.candidatos[0].envio_id
    bulto_leido: uuid.UUID | None = None
    if resolucion.nivel == "bulto":
        fila = s.execute(_BULTO_POR_CODIGO, {"c": cuenta_id, "v": codigo.strip()}).one()
        bulto_leido, destino = uuid.UUID(str(fila.id)), fila.relacion_id
    else:
        destino = s.execute(_RELACION_DEL_ENVIO, {"e": envio_id}).scalar_one_or_none()
    if destino is None:  # un envío de la cuenta que no llegó por relación: no es de ninguna
        return salida("NO_ENCONTRADO")
    destino = uuid.UUID(str(destino))

    # Candados: relaciones (por id) y después el envío; el bulto se elige con el envío bloqueado (Pitfall 4).
    estados = _bloquear_relaciones(s, {relacion_id, destino})
    if estados.get(relacion_id) not in _RECIBEN:
        raise RelacionNoAbierta()
    if estados.get(destino) not in _RECIBEN:  # la otra relación aún se importa o falló
        return salida("NO_ENCONTRADO")
    s.execute(text("select id from app.envios where id = :e for update"), {"e": envio_id})

    bulto_id = bulto_leido
    if bulto_id is None:
        siguiente = s.execute(
            _SIGUIENTE_POR_RECIBIR, {"e": envio_id, "r": destino, "por_recibir": list(POR_RECIBIR)}
        ).scalar_one_or_none()
        if siguiente is None:  # D-05: N lecturas reciben N bultos; la N+1 no recibe nada
            return salida("YA_RECIBIDO", relacion_id=destino, envio_id=envio_id)
        bulto_id = uuid.UUID(str(siguiente))
    bulto = s.execute(_BULTO, {"b": bulto_id}).mappings().one()
    datos = {
        "relacion_id": destino,
        "envio_id": envio_id,
        "guia_lucg": bulto["guia_lucg"],
        "bulto_id": bulto_id,
        "codigo_bulto": bulto["codigo"],
        "posicion": f"{bulto['posicion']} de {bulto['total']}",
    }

    base = {
        "envio_id": envio_id,
        "bulto_id": bulto_id,
        "actor_tipo": ActorTipo.USUARIO,
        "actor_id": actor,
        "hora_dispositivo": hora,
        "ubicacion_id": _bodega_principal(s),
    }
    por_recibir = bulto["estado"] in POR_RECIBIR
    if not por_recibir and danado is None:
        return salida("YA_RECIBIDO", **datos)
    if por_recibir:
        registrar_evento(
            s,
            EventoNuevo(
                id=uuid.uuid4(),
                tipo=TipoEvento.RECEPCION_ESCANEO,
                payload={"relacion_id": str(destino)},
                **base,
            ),
        )
    if danado is not None:
        registrar_evento(
            s,
            EventoNuevo(
                id=uuid.uuid4(),
                tipo=TipoEvento.DIFERENCIA_RECEPCION,
                payload={
                    "causa": danado.causa,
                    "origen": danado.origen,
                    "foto_sha256": danado.foto_id,
                    "observacion": danado.observacion,
                },
                **base,
            ),
        )
    _abrir_recepcion(s, destino)
    if not por_recibir:
        return salida("DANO_REGISTRADO", **datos)
    return salida("RECIBIDO" if destino == relacion_id else "RECIBIDO_OTRA_RELACION", **datos)
