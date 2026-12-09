"""Acta de recepción congelada con huella (D-10, D-11, D-12; R31; criterio de ADR-018).

- `cerrar` toma el candado de la relación y arma el snapshot desde la base (nunca desde el navegador):
  RECIBIDO = bultos recibidos que no están en un renglón RECIBIDO/DANADO de un acta anterior; DANADO = bultos
  con DIFERENCIA_RECEPCION aún sin renglón DANADO; FALTANTE = bultos de la relación aún por recibir (en cada
  acta, D-10: siguen GUIA_CREADA con custodia ALIADO, nunca un evento FALTANTE); SOBRANTE = novedades sin
  acta. Inserta el acta (contenido `ContenidoActa` y su huella), sus renglones, marca las novedades, crea la
  notificación y audita ACTA_EMITIDA, sin commit propio. Los totales son los de la relación al cerrar.
- `leer_acta` recalcula la huella del contenido congelado; si no coincide → INTEGRIDAD_ACTA y aviso a Sentry
  solo con el id del acta.
- `cerrar_relacion`: el coordinador da por cerrada la relación cuando todo lo recibido ya está en un acta.

Este módulo nunca escribe en app.eventos, app.envios ni app.bultos (regla 3).
"""

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import sentry_sdk
from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.modules.recepcion import notificaciones, relaciones
from app.modules.recepcion.contenido import ContenidoActa, Renglon, huella
from app.modules.recepcion.errores import (
    ActaNoEncontrada,
    ActaPendiente,
    IntegridadActa,
    NadaQueCerrar,
    RelacionCerrada,
    RelacionNoAbierta,
    RelacionNoEncontrada,
)
from app.modules.recepcion.esquemas import (
    ActaDetalleOut,
    ActaOut,
    EstadoActa,
    NotificacionActaOut,
    PaginaActasOut,
    RelacionOut,
)
from app.modules.recepcion.lecturas import POR_RECIBIR

#: Espacio de nombres de los ids de RECEPCION_CERRADA (uuid5 por acta y envío): reprocesar no duplica.
NAMESPACE_ACTAS = uuid.UUID("0c7a3f52-9d4e-4b8a-a1f6-2e5d8c7b9a14")
OBJETO_ACTA = notificaciones.OBJETO_ACTA
OBJETO_RELACION = "relacion"

# --- SQL ------------------------------------------------------------------------------------------------

_BLOQUEAR_RELACION = text(
    "select r.id, r.cuenta_id, r.estado, r.nombre_archivo, r.fecha_anunciada, c.nombre as cuenta_nombre"
    " from app.relaciones r join app.cuentas c on c.id = r.cuenta_id where r.id = :r for update of r"
)
# Cada bulto de la relación con su referencia, si ya salió en un acta y su última DIFERENCIA_RECEPCION.
_BULTOS = text(
    "select rb.bulto_id, rb.envio_id, b.codigo, b.estado::text as estado, x.valor as referencia,"
    " exists (select 1 from app.acta_renglones ar where ar.bulto_id = rb.bulto_id"
    "   and ar.tipo in ('RECIBIDO', 'DANADO')) as en_acta,"
    " exists (select 1 from app.acta_renglones ar where ar.bulto_id = rb.bulto_id"
    "   and ar.tipo = 'DANADO') as danado_en_acta,"
    " d.payload as dano"
    " from app.relacion_bultos rb join app.bultos b on b.id = rb.bulto_id"
    " left join app.referencias_externas x on x.envio_id = rb.envio_id and x.tipo = :tipo_ref"
    " left join lateral (select e.payload from app.eventos e where e.bulto_id = rb.bulto_id"
    "   and e.tipo = 'DIFERENCIA_RECEPCION' order by e.hora_servidor desc, e.id desc limit 1) d on true"
    " where rb.relacion_id = :r"
)
_SOBRANTES = text(
    "select id, codigo_leido, observacion, foto_sha256, acta_id from app.recepcion_novedades"
    " where relacion_id = :r and tipo = 'SOBRANTE' order by registrado_en, id for update"
)
_CAUSAS = text("select codigo, nombre from app.causas_novedad where codigo = any(:c)")
_SIGUIENTE_NUMERO = text(
    "select coalesce(max(numero), 0) + 1 from app.actas_recepcion where relacion_id = :r"
)
_INSERTAR_ACTA = text(
    "insert into app.actas_recepcion"
    " (cuenta_id, relacion_id, numero, tipo, contenido, huella, cerrada_por, cerrada_en)"
    " values (:c, :r, :n, :t, cast(:contenido as jsonb), :h, :actor, :ahora) returning id"
)
_INSERTAR_RENGLON = text(
    "insert into app.acta_renglones (acta_id, cuenta_id, orden, tipo, referencia, codigo_bulto, envio_id,"
    " bulto_id, causa, origen, observacion, foto_sha256, novedad_id)"
    " values (:a, :c, :orden, :tipo, :referencia, :codigo_bulto, :envio_id, :bulto_id, :causa, :origen,"
    " :observacion, :foto_sha256, :novedad_id)"
)
_INCLUIR_SOBRANTES = text("update app.recepcion_novedades set acta_id = :a where id = any(:ids)")
_EN_RECEPCION = text("update app.relaciones set estado = 'EN_RECEPCION' where id = :r")
_CERRAR_RELACION = text(
    "update app.relaciones set estado = 'CERRADA', cerrada_por = :actor, cerrada_en = :ahora,"
    " motivo_cierre = :m where id = :r"
)

_COLUMNAS_ACTA = (
    "a.id, a.cuenta_id, a.relacion_id, a.numero, a.tipo, a.estado, a.huella, a.cerrada_por, a.cerrada_en,"
    " a.vence_en, a.aceptada_en, a.pdf_sha256 is not null as pdf_listo, a.contenido -> 'totales' as totales"
)
_ACTA = text(
    f"select {_COLUMNAS_ACTA}, a.contenido, a.objecion_recibida_en, a.objecion_motivo,"  # noqa: S608 (constantes)
    " a.resuelta_en, a.resolucion from app.actas_recepcion a where a.id = :a"
)
_ULTIMA_NOTIFICACION = text(
    "select estado, enviada_en from app.notificaciones where acta_id = :a"
    " order by creado_en desc, id desc limit 1"
)
_FILTRADAS = (
    " where (cast(:c as uuid) is null or a.cuenta_id = :c)"
    " and (cast(:r as uuid) is null or a.relacion_id = :r)"
    " and (cast(:e as text) is null or a.estado = :e)"
)
_TOTAL_ACTAS = text("select count(*) from app.actas_recepcion a" + _FILTRADAS)  # noqa: S608 (constantes)
_PAGINA_ACTAS = text(
    f"select {_COLUMNAS_ACTA} from app.actas_recepcion a"  # noqa: S608 (constantes)
    + _FILTRADAS
    + " order by a.cerrada_en desc, a.numero desc, a.id offset :pos limit :lim"
)


# --- snapshot -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Linea:
    """Un renglón del acta: lo que se congela (`renglon`) y lo que solo va en app.acta_renglones."""

    renglon: Renglon
    envio_id: uuid.UUID | None = None
    bulto_id: uuid.UUID | None = None
    causa: str | None = None
    foto_sha256: str | None = None
    novedad_id: uuid.UUID | None = None


@dataclass(frozen=True)
class _Snapshot:
    nuevas: list[_Linea]  # RECIBIDO, DANADO y SOBRANTE aún fuera de un acta
    faltantes: list[_Linea]
    totales: dict[str, int]
    sobrantes_ids: list[uuid.UUID]


def _texto(valor: Any) -> str | None:
    return valor if isinstance(valor, str) and valor else None


def _snapshot(s: Session, relacion_id: uuid.UUID) -> _Snapshot:
    """Lo que el acta incluiría ahora (con la relación ya bloqueada)."""
    bultos = s.execute(_BULTOS, {"r": relacion_id, "tipo_ref": relaciones.TIPO_REFERENCIA}).mappings().all()
    sobrantes = s.execute(_SOBRANTES, {"r": relacion_id}).mappings().all()
    causas = {
        c: n
        for c, n in s.execute(
            _CAUSAS, {"c": sorted({str(b["dano"]["causa"]) for b in bultos if b["dano"]})}
        ).all()
    }
    nuevas: list[_Linea] = []
    faltantes: list[_Linea] = []
    recibidos = danados = 0
    for b in bultos:
        base = {"referencia": b["referencia"], "codigo_bulto": b["codigo"]}
        ids = {"envio_id": b["envio_id"], "bulto_id": b["bulto_id"]}
        if b["estado"] in POR_RECIBIR:
            faltantes.append(_Linea(Renglon(tipo="FALTANTE", **base), **ids))
            continue
        recibidos += 1
        dano = b["dano"]
        if dano:
            danados += 1
        if dano and not b["danado_en_acta"]:
            causa = _texto(dano.get("causa"))
            foto = _texto(dano.get("foto_sha256"))
            renglon = Renglon(
                tipo="DANADO",
                causa=causas.get(causa, causa) if causa else None,  # descripción del catálogo al emitir
                origen=_texto(dano.get("origen")),
                observacion=_texto(dano.get("observacion")),
                foto=foto is not None,
                **base,
            )
            nuevas.append(_Linea(renglon, causa=causa, foto_sha256=foto, **ids))
        elif not b["en_acta"]:
            nuevas.append(_Linea(Renglon(tipo="RECIBIDO", **base), **ids))
    pendientes = [f for f in sobrantes if f["acta_id"] is None]
    for f in pendientes:
        renglon = Renglon(
            tipo="SOBRANTE",
            codigo_bulto=f["codigo_leido"],
            observacion=f["observacion"],
            foto=f["foto_sha256"] is not None,
        )
        nuevas.append(_Linea(renglon, foto_sha256=f["foto_sha256"], novedad_id=f["id"]))
    totales = {
        "esperados": len(bultos),
        "recibidos": recibidos,
        "faltantes": len(faltantes),
        "sobrantes": len(sobrantes),
        "danados": danados,
    }
    return _Snapshot(nuevas, faltantes, totales, [uuid.UUID(str(f["id"])) for f in pendientes])


def _bloquear_relacion(s: Session, relacion_id: uuid.UUID) -> RowMapping:
    """FOR UPDATE de la relación (404 si no se ve); IMPORTANDO/FALLIDA → 409, CERRADA → 409."""
    rel = s.execute(_BLOQUEAR_RELACION, {"r": relacion_id}).mappings().one_or_none()
    if rel is None:
        raise RelacionNoEncontrada()
    if rel["estado"] == "CERRADA":
        raise RelacionCerrada()
    if rel["estado"] not in ("ABIERTA", "EN_RECEPCION"):
        raise RelacionNoAbierta()
    return rel


# --- cierre ---------------------------------------------------------------------------------------------


def cerrar(s: Session, *, principal: Principal, relacion_id: uuid.UUID, ahora: datetime) -> ActaOut:
    """Emite el acta siguiente de la relación en la transacción de `s` (sin commit; el router confirma y
    encola `procesar_acta`).

    La primera acta siempre se emite; las siguientes solo con algo nuevo (409 NADA_QUE_CERRAR). La relación
    queda CERRADA si no quedan faltantes; si no, EN_RECEPCION.
    """
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    rel = _bloquear_relacion(s, relacion_id)
    numero = int(s.execute(_SIGUIENTE_NUMERO, {"r": relacion_id}).scalar_one())
    snap = _snapshot(s, relacion_id)
    if numero > 1 and not snap.nuevas:
        raise NadaQueCerrar()

    lineas = sorted([*snap.nuevas, *snap.faltantes], key=lambda x: x.renglon.orden)
    tipo = "PRINCIPAL" if numero == 1 else "COMPLEMENTARIA"
    cuenta_id = uuid.UUID(str(rel["cuenta_id"]))
    # Un solo dict da la huella y el JSON guardado (como cierre_mes).
    contenido = ContenidoActa.model_validate(
        {
            "cuenta": {"id": cuenta_id, "nombre": rel["cuenta_nombre"]},
            "relacion": {
                "id": relacion_id,
                "fecha_anunciada": rel["fecha_anunciada"],
                "nombre_archivo": rel["nombre_archivo"] or "",
            },
            "acta": {"numero": numero, "tipo": tipo, "cerrada_en": ahora},
            "totales": snap.totales,
            "renglones": [x.renglon for x in lineas],
        }
    ).model_dump(mode="json")
    sello = huella(contenido)
    acta_id = uuid.UUID(
        str(
            s.execute(
                _INSERTAR_ACTA,
                {
                    "c": cuenta_id,
                    "r": relacion_id,
                    "n": numero,
                    "t": tipo,
                    "contenido": json.dumps(contenido),
                    "h": sello,
                    "actor": actor,
                    "ahora": ahora,
                },
            ).scalar_one()
        )
    )
    s.execute(
        _INSERTAR_RENGLON,
        [
            {
                "a": acta_id,
                "c": cuenta_id,
                "orden": i,
                "tipo": x.renglon.tipo,
                "referencia": x.renglon.referencia,
                "codigo_bulto": x.renglon.codigo_bulto,
                "envio_id": x.envio_id,
                "bulto_id": x.bulto_id,
                "causa": x.causa,
                "origen": x.renglon.origen,
                "observacion": x.renglon.observacion,
                "foto_sha256": x.foto_sha256,
                "novedad_id": x.novedad_id,
            }
            for i, x in enumerate(lineas, start=1)
        ],
    )
    if snap.sobrantes_ids:
        s.execute(_INCLUIR_SOBRANTES, {"a": acta_id, "ids": snap.sobrantes_ids})
    notificaciones.crear_notificacion(s, acta_id=acta_id, cuenta_id=cuenta_id)
    if snap.faltantes:
        s.execute(_EN_RECEPCION, {"r": relacion_id})
    else:
        s.execute(_CERRAR_RELACION, {"r": relacion_id, "actor": actor, "ahora": ahora, "m": None})
    auditar(
        s,
        actor_id=actor,
        accion="ACTA_EMITIDA",
        objeto=OBJETO_ACTA,
        objeto_id=acta_id,
        antes=None,
        despues={
            "relacion_id": str(relacion_id),
            "numero": numero,
            "tipo": tipo,
            "huella": sello,
            "totales": snap.totales,
        },
        motivo=None,
    )
    return _leer_out(s, acta_id)


# --- lectura --------------------------------------------------------------------------------------------


def _fila(s: Session, acta_id: uuid.UUID) -> RowMapping:
    fila = s.execute(_ACTA, {"a": acta_id}).mappings().one_or_none()
    if fila is None:  # no existe o la RLS no la deja ver
        raise ActaNoEncontrada()
    return fila


def _leer_out(s: Session, acta_id: uuid.UUID) -> ActaOut:
    return ActaOut.model_validate(dict(_fila(s, acta_id)))


def _verificar(acta_id: uuid.UUID, fila: RowMapping) -> None:
    """La huella recalculada del contenido congelado debe ser la guardada; si no, aviso sin valores."""
    if huella(fila["contenido"]) != fila["huella"]:
        sentry_sdk.capture_message(
            "recepcion: huella de acta no coincide", level="error", tags={"acta_id": str(acta_id)}
        )
        raise IntegridadActa()


def leer_acta(s: Session, acta_id: uuid.UUID) -> ActaDetalleOut:
    """El acta con sus renglones congelados y su notificación más reciente; la huella se verifica al leer
    (500 INTEGRIDAD_ACTA si no cuadra) y 404 si no existe o no se ve."""
    fila = _fila(s, acta_id)
    _verificar(acta_id, fila)
    contenido = ContenidoActa.model_validate(fila["contenido"])
    notificacion = s.execute(_ULTIMA_NOTIFICACION, {"a": acta_id}).mappings().one_or_none()
    return ActaDetalleOut.model_validate(
        {
            **fila,
            "renglones": contenido.renglones,
            "notificacion": None
            if notificacion is None
            else NotificacionActaOut.model_validate(notificacion),
        }
    )


def listar_actas(
    s: Session,
    *,
    cuenta_id: uuid.UUID | None,
    relacion_id: uuid.UUID | None,
    estado: EstadoActa | None,
    posicion: int,
    limite: int,
) -> PaginaActasOut:
    """Actas, la más reciente primero; cada filtro aplica solo si viene."""
    filtros = {"c": cuenta_id, "r": relacion_id, "e": estado}
    total = s.execute(_TOTAL_ACTAS, filtros).scalar_one()
    filas = s.execute(_PAGINA_ACTAS, {**filtros, "pos": posicion, "lim": limite}).mappings().all()
    return PaginaActasOut(
        total=total, posicion=posicion, limite=limite, items=[ActaOut.model_validate(dict(f)) for f in filas]
    )


# --- cierre de la relación por el coordinador -----------------------------------------------------------


def cerrar_relacion(
    s: Session, *, relacion_id: uuid.UUID, actor_id: uuid.UUID, motivo: str, ahora: datetime
) -> RelacionOut:
    """El coordinador da por cerrada la relación (D-11), con auditoría RELACION_CERRADA; sin commit.

    409 ACTA_PENDIENTE si hay recibidos, dañados o sobrantes fuera de un acta. Los faltantes siguen por
    recibir (GUIA_CREADA, custodia ALIADO): si llegan, la relación vuelve a EN_RECEPCION y sale otra acta.
    """
    rel = _bloquear_relacion(s, relacion_id)
    snap = _snapshot(s, relacion_id)
    if snap.nuevas:
        raise ActaPendiente()
    s.execute(_CERRAR_RELACION, {"r": relacion_id, "actor": actor_id, "ahora": ahora, "m": motivo})
    auditar(
        s,
        actor_id=actor_id,
        accion="RELACION_CERRADA",
        objeto=OBJETO_RELACION,
        objeto_id=relacion_id,
        antes={"estado": rel["estado"]},
        despues={"estado": "CERRADA", "faltantes": len(snap.faltantes)},
        motivo=motivo,
    )
    return relaciones.leer_relacion(s, relacion_id)
