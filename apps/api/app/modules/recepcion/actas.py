"""Acta de recepción congelada con huella (D-10, D-11, D-12; R31; criterio de ADR-018).

- `cerrar` toma el candado de la relación y arma el snapshot desde la base (nunca desde el navegador):
  RECIBIDO = bultos recibidos que no están en un renglón RECIBIDO/DANADO de un acta anterior; DANADO = bultos
  con DIFERENCIA_RECEPCION aún sin renglón DANADO; FALTANTE = bultos de la relación aún por recibir (en cada
  acta, D-10: siguen GUIA_CREADA con custodia ALIADO, nunca un evento FALTANTE); SOBRANTE = novedades sin
  acta. RECIBIDO, FALTANTE y esperados solo cuentan bultos anunciados: los de un sobrante convertido en envío
  (D-02 de 2.4) siguen siendo el SOBRANTE, que gana la guía LUCG y el envío. Inserta el acta (contenido
  `ContenidoActa` y su huella), sus renglones, marca las novedades, crea la notificación y audita
  ACTA_EMITIDA, sin commit propio. Los totales son los de la relación al cerrar.
- `leer_acta` recalcula la huella del contenido congelado; si no coincide → INTEGRIDAD_ACTA y aviso a Sentry
  solo con el id del acta.
- `cerrar_relacion`: el coordinador da por cerrada la relación cuando todo lo recibido ya está en un acta.
- `procesar_acta` (job reanudable): RECEPCION_CERRADA por envío del acta y PDF en Storage, una sola vez.
- D-12: `aceptar_vencidas(ahora)` marca ACEPTADA_TACITA lo que venció; `objetar` y `resolver` las registra el
  coordinador. El reloj siempre se inyecta; ninguna transición crea estados operativos ni eventos.

Este módulo nunca escribe en app.eventos, app.envios ni app.bultos: los eventos van por `registrar_evento`
(regla 3).
"""

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import sentry_sdk
from sqlalchemy import RowMapping, TextClause, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core import storage
from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.db import fijar_contexto
from app.modules.envios.errores import EventoSinPermiso, TransicionInvalida
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import EVENTOS_SIN_CAMBIO, ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.etiquetas.codigo import codigo_mostrado
from app.modules.recepcion import notificaciones, relaciones
from app.modules.recepcion.contenido import ContenidoActa, Renglon, huella
from app.modules.recepcion.errores import (
    ActaNoEncontrada,
    ActaPendiente,
    CapturaConPendientes,
    IntegridadActa,
    NadaQueCerrar,
    ObjecionFutura,
    ObjecionTardia,
    PdfActaNoListo,
    RelacionCerrada,
    RelacionNoAbierta,
    RelacionNoEncontrada,
    TransicionActaInvalida,
)
from app.modules.recepcion.esquemas import (
    ActaDetalleOut,
    ActaOut,
    EstadoActa,
    NotificacionActaOut,
    PaginaActasOut,
    RelacionOut,
    RenglonActaOut,
)
from app.modules.recepcion.lecturas import POR_RECIBIR
from app.modules.recepcion.pdf import renderizar_acta

#: Espacio de nombres de los ids de RECEPCION_CERRADA (uuid5 por acta y envío): reprocesar no duplica.
NAMESPACE_ACTAS = uuid.UUID("0c7a3f52-9d4e-4b8a-a1f6-2e5d8c7b9a14")
OBJETO_ACTA = notificaciones.OBJETO_ACTA
OBJETO_RELACION = "relacion"

# --- SQL ------------------------------------------------------------------------------------------------

_BLOQUEAR_RELACION = text(
    "select r.id, r.cuenta_id, r.estado, r.origen, r.nombre_archivo, r.fecha_anunciada,"
    " c.nombre as cuenta_nombre"
    " from app.relaciones r join app.cuentas c on c.id = r.cuenta_id where r.id = :r for update of r"
)
# Cada bulto de la relación con su referencia, si ya salió en un acta y su última DIFERENCIA_RECEPCION
# vigente: la que no tiene después una CORRECCION que devuelve el bulto a antes del daño (por recibir o
# RECIBIDO_BODEGA), como la de deshacer una lectura (HI-03). `hora_servidor` crece estrictamente por envío.
# `de_captura` (2.4): el bulto de una relación de captura o de un sobrante convertido en envío se muestra con
# su etiqueta LUCG; `anunciado = false` (D-02) no es esperado: no sale como RECIBIDO ni FALTANTE.
_BULTOS = text(
    "select rb.bulto_id, rb.envio_id, rb.anunciado, rb.posicion, en.guia_lucg, b.codigo,"
    " b.estado::text as estado, x.valor as referencia,"
    " (r.origen = 'CAPTURA' or not rb.anunciado) as de_captura,"
    " exists (select 1 from app.acta_renglones ar where ar.bulto_id = rb.bulto_id"
    "   and ar.tipo in ('RECIBIDO', 'DANADO')) as en_acta,"
    " exists (select 1 from app.acta_renglones ar where ar.bulto_id = rb.bulto_id"
    "   and ar.tipo = 'DANADO') as danado_en_acta,"
    " d.payload as dano"
    " from app.relacion_bultos rb join app.bultos b on b.id = rb.bulto_id"
    " join app.relaciones r on r.id = rb.relacion_id"
    " join app.envios en on en.id = rb.envio_id"
    " left join app.referencias_externas x on x.envio_id = rb.envio_id and x.tipo = :tipo_ref"
    " left join lateral (select e.payload from app.eventos e where e.bulto_id = rb.bulto_id"
    "   and e.tipo = 'DIFERENCIA_RECEPCION'"
    "   and not exists (select 1 from app.eventos c where c.bulto_id = rb.bulto_id and c.tipo = 'CORRECCION'"
    "     and c.hora_servidor > e.hora_servidor and c.payload->>'estado_destino' = any(:antes_del_dano))"
    "   order by e.hora_servidor desc, e.id desc limit 1) d on true"
    " where rb.relacion_id = :r"
)
#: Estados a los que una CORRECCION devuelve un bulto dañado deshaciendo el daño (HI-03).
_ANTES_DEL_DANO = [*POR_RECIBIR, "RECIBIDO_BODEGA"]
# El sobrante convertido en envío (D-02 de 2.4) trae su envío y su guía: sigue siendo un SOBRANTE en el acta.
_SOBRANTES = text(
    "select n.id, n.codigo_leido, n.observacion, n.foto_sha256, n.acta_id, n.envio_id, e.guia_lucg"
    " from app.recepcion_novedades n left join app.envios e on e.id = n.envio_id"
    " where n.relacion_id = :r and n.tipo = 'SOBRANTE' order by n.registrado_en, n.id for update of n"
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
    "select estado, enviada_en, codigo_error from app.notificaciones where acta_id = :a"
    " order by creado_en desc, id desc limit 1"
)
#: Foto de cada renglón, en el mismo orden canónico del contenido congelado (`orden` 1..n al emitir).
_FOTOS_RENGLONES = text("select foto_sha256 from app.acta_renglones where acta_id = :a order by orden")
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
    parametros = {"r": relacion_id, "tipo_ref": relaciones.TIPO_REFERENCIA, "antes_del_dano": _ANTES_DEL_DANO}
    bultos = s.execute(_BULTOS, parametros).mappings().all()
    sobrantes = s.execute(_SOBRANTES, {"r": relacion_id}).mappings().all()
    causas = {
        c: n
        for c, n in s.execute(
            _CAUSAS, {"c": sorted({str(b["dano"]["causa"]) for b in bultos if b["dano"]})}
        ).all()
    }
    nuevas: list[_Linea] = []
    faltantes: list[_Linea] = []
    esperados = recibidos = danados = 0
    for b in bultos:
        codigo = codigo_mostrado(
            b["codigo"], de_captura=b["de_captura"], guia=b["guia_lucg"], posicion=b["posicion"]
        )
        base = {"referencia": b["referencia"], "codigo_bulto": codigo}
        ids = {"envio_id": b["envio_id"], "bulto_id": b["bulto_id"]}
        anunciado = b["anunciado"]
        esperados += anunciado
        if b["estado"] in POR_RECIBIR:
            if anunciado:
                faltantes.append(_Linea(Renglon(tipo="FALTANTE", **base), **ids))
            continue
        recibidos += anunciado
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
        elif anunciado and not b["en_acta"]:
            nuevas.append(_Linea(Renglon(tipo="RECIBIDO", **base), **ids))
    pendientes = [f for f in sobrantes if f["acta_id"] is None]
    for f in pendientes:
        renglon = Renglon(
            tipo="SOBRANTE",
            codigo_bulto=f["codigo_leido"],
            observacion=f["observacion"],
            foto=f["foto_sha256"] is not None,
            guia_lucg=f["guia_lucg"],
        )
        # Con `envio_id`, `procesar_acta` registra RECEPCION_CERRADA también para el envío del sobrante.
        nuevas.append(
            _Linea(renglon, envio_id=f["envio_id"], foto_sha256=f["foto_sha256"], novedad_id=f["id"])
        )
    totales = {
        "esperados": esperados,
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
    # Renglones y contenido se escriben en la misma transacción y ninguno se modifica (triggers de 0015).
    fotos = s.execute(_FOTOS_RENGLONES, {"a": acta_id}).scalars().all()
    notificacion = s.execute(_ULTIMA_NOTIFICACION, {"a": acta_id}).mappings().one_or_none()
    return ActaDetalleOut.model_validate(
        {
            **fila,
            "renglones": [
                RenglonActaOut(**r.model_dump(), foto_id=f if r.foto else None)
                for r, f in zip(contenido.renglones, fotos, strict=True)
            ],
            "notificacion": None
            if notificacion is None
            else NotificacionActaOut.model_validate(notificacion),
        }
    )


_PDF_RUTA = text("select pdf_ruta from app.actas_recepcion where id = :a")
#: Vigencia de la URL firmada del PDF del acta (T-2.3-60).
SEGUNDOS_URL_PDF = 300


def url_pdf(s: Session, acta_id: uuid.UUID) -> str:
    """URL firmada (300 s) del PDF del acta en el bucket privado; 404 si no se ve, 409 PDF_ACTA_NO_LISTO si el
    job aún no lo generó."""
    fila = s.execute(_PDF_RUTA, {"a": acta_id}).one_or_none()
    if fila is None:
        raise ActaNoEncontrada()
    if fila.pdf_ruta is None:
        raise PdfActaNoListo()
    return storage.firmar_lectura(get_settings().storage_bucket_actas, fila.pdf_ruta, SEGUNDOS_URL_PDF)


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
    Una relación de captura con envíos por recibir no se cierra (409 CAPTURA_CON_PENDIENTES, ADR-027 §4): ya
    CERRADA no recibe, así sus pendientes quedarían sin puerta.
    """
    rel = _bloquear_relacion(s, relacion_id)
    snap = _snapshot(s, relacion_id)
    if snap.nuevas:
        raise ActaPendiente()
    if rel["origen"] == "CAPTURA" and snap.faltantes:
        raise CapturaConPendientes()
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


# --- job del acta: RECEPCION_CERRADA y PDF (D-11) -------------------------------------------------------

_ACTA_JOB = text(
    "select id, cuenta_id, relacion_id, numero, contenido, huella, cerrada_por, cerrada_en, pdf_sha256,"
    " cierre_eventos_en from app.actas_recepcion where id = :a"
)
_ENVIOS_DEL_ACTA = text(
    "select distinct envio_id from app.acta_renglones where acta_id = :a and envio_id is not null"
    " order by envio_id"
)
_ADMITE_CIERRE = text(
    "select exists (select 1 from app.bultos where envio_id = :e and estado::text = any(:admiten))"
)
# Las tres columnas se fijan una sola vez (de null a valor; el trigger de 0015 lo exige). `cierre_eventos_en`
# solo si todos los cierres quedaron hechos (ME-07): si alguno faltó por permiso, sigue null para reprocesar.
_PROCESADA = text(
    "update app.actas_recepcion set pdf_ruta = coalesce(pdf_ruta, :ruta),"
    " pdf_sha256 = coalesce(pdf_sha256, :sha),"
    " cierre_eventos_en = case when :cierres_completos then coalesce(cierre_eventos_en, now())"
    "   else cierre_eventos_en end"
    " where id = :a"
)
_NOTIFICACIONES_PENDIENTES = text(
    "select id from app.notificaciones where acta_id = :a and estado = 'PENDIENTE' order by creado_en, id"
)
#: Estados de bulto que admiten RECEPCION_CERRADA (la tabla «Eventos sin cambio»; GUIA_CREADA por D-10).
_ADMITEN_CIERRE = sorted(
    e.value for e in EVENTOS_SIN_CAMBIO[(TipoEvento.RECEPCION_CERRADA, ActorTipo.USUARIO)]
)


def id_cierre(acta_id: uuid.UUID, envio_id: uuid.UUID) -> uuid.UUID:
    """Id determinista de RECEPCION_CERRADA: reprocesar el acta da `duplicado`, nunca otro evento."""
    return uuid.uuid5(NAMESPACE_ACTAS, f"{acta_id}|{envio_id}")


def ruta_pdf(cuenta_id: uuid.UUID, acta_id: uuid.UUID) -> str:
    """`{cuenta}/{acta}.pdf` en el bucket de actas (la arma el servidor)."""
    return f"{cuenta_id}/{acta_id}.pdf"


def _cerrar_envio(s: Session, acta: RowMapping, envio_id: uuid.UUID) -> bool:
    """RECEPCION_CERRADA del envío en su propia transacción; se salta si ningún bulto lo admite ya.

    Devuelve False solo si quedó pendiente porque quien cerró ya no puede registrar (ME-07): un reproceso
    posterior lo intenta de nuevo. Lo demás (registrado, duplicado o ya no admitido) es definitivo.
    """
    fijar_contexto(s, None)
    if not s.execute(_ADMITE_CIERRE, {"e": envio_id, "admiten": _ADMITEN_CIERRE}).scalar_one():
        s.rollback()
        return True
    evento = EventoNuevo(
        id=id_cierre(acta["id"], envio_id),
        envio_id=envio_id,
        tipo=TipoEvento.RECEPCION_CERRADA,
        actor_tipo=ActorTipo.USUARIO,
        actor_id=acta["cerrada_por"],
        hora_dispositivo=acta["cerrada_en"],
        payload={
            "relacion_id": str(acta["relacion_id"]),
            "acta_id": str(acta["id"]),
            "numero": acta["numero"],
        },
    )
    try:
        registrar_evento(s, evento)
    except TransicionInvalida:
        # Carrera con otro evento entre la comprobación y el registro: el envío ya avanzó y el cierre no le
        # cabe; el acta sigue siendo la fuente.
        s.rollback()
        return True
    except EventoSinPermiso:
        # Quien cerró ya no puede registrar (inactivo o sin el rol): el acta queda y el cierre queda pendiente
        # (`cierre_eventos_en` null, `reconciliar_actas` lo reintenta); se avisa sin valores.
        s.rollback()
        sentry_sdk.capture_message(
            "recepcion: cierre de envío sin permiso del actor",
            level="warning",
            tags={"acta_id": str(acta["id"])},
        )
        return False
    s.commit()
    return True


#: Margen antes de reprocesar un acta sin PDF: su job normal (encolado al cerrar) puede seguir en curso.
ESPERA_REPROCESO = timedelta(minutes=10)
_SIN_PROCESAR = text(
    "select id from app.actas_recepcion where (pdf_sha256 is null or cierre_eventos_en is null)"
    " and cerrada_en <= :limite order by cerrada_en, id"
)


def actas_sin_procesar(s: Session, *, ahora: datetime) -> list[uuid.UUID]:
    """Actas cerradas hace más de ESPERA_REPROCESO que aún no tienen PDF (ni, por tanto, correo) o con cierres
    de envío pendientes: un encolado perdido tras el commit, un job que agotó sus reintentos (ME-04) o un
    actor que perdió el permiso (ME-07). No confirma."""
    fijar_contexto(s, None)
    filas = s.execute(_SIN_PROCESAR, {"limite": ahora - ESPERA_REPROCESO}).scalars()
    return [uuid.UUID(str(i)) for i in filas]


def procesar_acta(s: Session, acta_id: uuid.UUID) -> list[uuid.UUID]:
    """Registra RECEPCION_CERRADA por envío del acta (commit por envío) y sube su PDF; reanudable.

    Un acta inexistente es no-op. Si el job cae a mitad, los cierres ya confirmados quedan y el reintento los
    ve como duplicados; `pdf_ruta`, `pdf_sha256` y `cierre_eventos_en` se fijan juntos al final, una sola vez
    (reprocesar no crea eventos ni cambia el PDF). El acta se verifica por huella antes de nada. Devuelve los
    ids de las notificaciones PENDIENTE del acta, para encolar su envío.
    """
    fijar_contexto(s, None)
    acta = s.execute(_ACTA_JOB, {"a": acta_id}).mappings().one_or_none()
    if acta is None:
        s.rollback()
        return []
    _verificar(acta_id, acta)
    envios = [uuid.UUID(str(e)) for e in s.execute(_ENVIOS_DEL_ACTA, {"a": acta_id}).scalars()]
    s.commit()

    completos = True
    if acta["cierre_eventos_en"] is None:
        # Sin cortocircuito: cada envío se intenta aunque otro haya quedado pendiente.
        completos = all([_cerrar_envio(s, acta, envio_id) for envio_id in envios])
    ruta = sha = None
    if acta["pdf_sha256"] is None:
        # Determinista: el mismo contenido da los mismos bytes, así que reintentar la subida es inocuo.
        datos = renderizar_acta(acta["contenido"], acta["huella"])
        ruta = ruta_pdf(uuid.UUID(str(acta["cuenta_id"])), acta_id)
        storage.subir(get_settings().storage_bucket_actas, ruta, datos, "application/pdf")
        sha = hashlib.sha256(datos).hexdigest()
    fijar_contexto(s, None)
    s.execute(_PROCESADA, {"a": acta_id, "ruta": ruta, "sha": sha, "cierres_completos": completos})
    pendientes = [uuid.UUID(str(n)) for n in s.execute(_NOTIFICACIONES_PENDIENTES, {"a": acta_id}).scalars()]
    s.commit()
    return pendientes


# --- aceptación tácita, objeción y resolución (D-12) ----------------------------------------------------

_ACEPTAR_VENCIDAS = text(
    "update app.actas_recepcion set estado = 'ACEPTADA_TACITA', aceptada_en = :ahora"
    " where estado = 'EMITIDA' and vence_en is not null and vence_en <= :ahora returning id, vence_en"
)
_BLOQUEAR_ACTA = text("select id, estado, vence_en from app.actas_recepcion where id = :a for update")
_OBJETAR = text(
    "update app.actas_recepcion set estado = 'OBJETADA', objecion_recibida_en = :recibida,"
    " objecion_registrada_por = :actor, objecion_motivo = :motivo where id = :a"
)
_RESOLVER = text(
    "update app.actas_recepcion set estado = 'RESUELTA', resuelta_en = :ahora, resuelta_por = :actor,"
    " resolucion = :resolucion where id = :a"
)
#: SQLSTATE de `raise exception` en plpgsql (trigger de 0015).
_RECHAZO_TRIGGER = "P0001"


def aceptar_vencidas(s: Session, *, ahora: datetime) -> int:
    """Marca ACEPTADA_TACITA (aceptada_en = ahora) las actas EMITIDA cuyo plazo venció (`vence_en <= ahora`) y
    confirma; devuelve cuántas. Sin `vence_en` (notificación aún sin enviar) nunca se aceptan. Auditoría de
    sistema (sin actor) por acta."""
    fijar_contexto(s, None)
    vencidas = s.execute(_ACEPTAR_VENCIDAS, {"ahora": ahora}).all()
    for acta_id, vence_en in vencidas:
        auditar(
            s,
            actor_id=None,
            accion="ACTA_ACEPTADA_TACITA",
            objeto=OBJETO_ACTA,
            objeto_id=acta_id,
            antes={"estado": "EMITIDA"},
            despues={"estado": "ACEPTADA_TACITA", "aceptada_en": ahora, "vence_en": vence_en},
            motivo=None,
        )
    s.commit()
    return len(vencidas)


def _bloquear_acta(s: Session, acta_id: uuid.UUID) -> RowMapping:
    fila = s.execute(_BLOQUEAR_ACTA, {"a": acta_id}).mappings().one_or_none()
    if fila is None:
        raise ActaNoEncontrada()
    return fila


def _cambiar(s: Session, sql: TextClause, params: dict[str, Any]) -> None:
    """UPDATE del acta en un savepoint: si el trigger lo rechaza (la validación previa no debería dejarlo
    pasar) sale TRANSICION_ACTA_INVALIDA (409), nunca un 500, y la sesión sigue usable."""
    try:
        with s.begin_nested():
            s.execute(sql, params)
    except DBAPIError as e:
        if getattr(e.orig, "sqlstate", None) == _RECHAZO_TRIGGER:
            raise TransicionActaInvalida() from None
        raise


def objetar(
    s: Session,
    *,
    acta_id: uuid.UUID,
    actor_id: uuid.UUID,
    recibida_en: datetime,
    motivo: str,
    ahora: datetime,
) -> ActaOut:
    """El coordinador registra la objeción que la cuenta envió respondiendo el correo; sin commit.

    EMITIDA → OBJETADA; ACEPTADA_TACITA → OBJETADA solo si la respuesta llegó dentro del plazo (Pitfall 8).
    `recibida_en` posterior a `ahora` → 422 OBJECION_FUTURA; posterior a `vence_en` → 409 OBJECION_TARDIA;
    otro estado → 409 TRANSICION_ACTA_INVALIDA. Auditoría ACTA_OBJETADA con el texto en `motivo`.
    """
    acta = _bloquear_acta(s, acta_id)
    if recibida_en > ahora:
        raise ObjecionFutura()
    if acta["estado"] not in ("EMITIDA", "ACEPTADA_TACITA"):
        raise TransicionActaInvalida()
    if acta["vence_en"] is not None and recibida_en > acta["vence_en"]:
        raise ObjecionTardia()
    _cambiar(s, _OBJETAR, {"a": acta_id, "recibida": recibida_en, "actor": actor_id, "motivo": motivo})
    auditar(
        s,
        actor_id=actor_id,
        accion="ACTA_OBJETADA",
        objeto=OBJETO_ACTA,
        objeto_id=acta_id,
        antes={"estado": acta["estado"]},
        despues={"estado": "OBJETADA", "recibida_en": recibida_en, "registrada_en": ahora},
        motivo=motivo,
    )
    return _leer_out(s, acta_id)


def resolver(
    s: Session, *, acta_id: uuid.UUID, actor_id: uuid.UUID, resolucion: str, ahora: datetime
) -> ActaOut:
    """OBJETADA → RESUELTA con auditoría ACTA_RESUELTA (texto en `motivo`); sin commit. Las consecuencias
    sobre los envíos se registran aparte con los eventos existentes. Otro estado → TRANSICION_ACTA_INVALIDA.
    """
    acta = _bloquear_acta(s, acta_id)
    if acta["estado"] != "OBJETADA":
        raise TransicionActaInvalida()
    _cambiar(s, _RESOLVER, {"a": acta_id, "ahora": ahora, "actor": actor_id, "resolucion": resolucion})
    auditar(
        s,
        actor_id=actor_id,
        accion="ACTA_RESUELTA",
        objeto=OBJETO_ACTA,
        objeto_id=acta_id,
        antes={"estado": "OBJETADA"},
        despues={"estado": "RESUELTA", "resuelta_en": ahora},
        motivo=resolucion,
    )
    return _leer_out(s, acta_id)
