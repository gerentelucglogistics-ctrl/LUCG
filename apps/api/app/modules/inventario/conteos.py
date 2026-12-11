"""Cabecera del conteo de inventario (fase 2.5; D-07, D-12; ADR-028 §5).

- `abrir_conteo`: conteo ABIERTO de una bodega activa, total o filtrado por cuenta o por zona activa; uno
  solo ABIERTO por bodega y filtros (`conteos_uno_abierto` → 409 CONTEO_YA_ABIERTO). Idempotente (ámbito
  `inventario.conteos`) y auditado (CONTEO_ABIERTO).
- `anular_conteo`: solo un conteo ABIERTO (FOR UPDATE; si no, 409 CONTEO_CERRADO), con motivo obligatorio.
  Idempotente (ámbito `inventario.cierres`) y auditado (CONTEO_ANULADO). El permiso (`inventario.cerrar`) lo
  exige la ruta.
- `cerrar_conteo` (D-08, D-09, D-13): solo un conteo ABIERTO (FOR UPDATE, que espera a las lecturas en curso
  con FOR SHARE); calcula el reporte al cierre (`reporte.calcular_reporte`), lo congela con su huella
  (ADR-018) y audita CONTEO_CERRADO. Idempotente (ámbito `inventario.cierres`, compartido con la anulación).
- `listar_conteos`, `detalle_conteo`, `listar_bodegas`: lecturas; el detalle de un CERRADO verifica la huella
  (500 INTEGRIDAD_CONTEO y aviso a Sentry sin valores si no coincide) y trae la situación actual de sus no
  encontrados (`no_encontrados_actuales`, la misma regla con la que bodega acepta un NO_UBICADO; ME-02).
- `url_pdf_conteo`: genera el PDF del conteo cerrado una sola vez (perezoso), lo guarda en el bucket privado
  de actas y devuelve una URL firmada de 300 s.

Este módulo nunca llama registrar_evento ni escribe en eventos, envíos o bultos (D-08).
"""

import hashlib
import json
import uuid
from typing import Any

import sentry_sdk
from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente
from app.core.restricciones import savepoint
from app.modules.bodega.comun import ADMITE_BLOQUEAR
from app.modules.envios.estados import EstadoOperativo
from app.modules.inventario.contenido import ContenidoConteo
from app.modules.inventario.errores import (
    BodegaInvalida,
    ConteoCerrado,
    ConteoNoCerrado,
    ConteoNoEncontrado,
    ConteoYaAbierto,
    FiltroInvalido,
    IntegridadConteo,
)
from app.modules.inventario.esquemas import (
    AbrirConteoIn,
    BodegaOut,
    ConteoDetalleOut,
    ConteoResumenOut,
    EstadoConteo,
    LecturaRegistradaOut,
    NoEncontradoActualOut,
    PaginaConteos,
    UrlPdfConteoOut,
)
from app.modules.inventario.pdf import renderizar_conteo
from app.modules.inventario.reporte import calcular_reporte
from app.modules.recepcion.contenido import huella

OBJETO_CONTEO = "conteo_inventario"
_AMBITO_ABRIR = "inventario.conteos"
_AMBITO_ANULAR = "inventario.cierres"
_AMBITO_CERRAR = "inventario.cierres"
#: Vigencia de la URL firmada del PDF del conteo (T-2.5-44).
SEGUNDOS_URL_PDF = 300
#: Lecturas que muestra el detalle (la más reciente primero).
ULTIMAS_LECTURAS = 20

# --- SQL ------------------------------------------------------------------------------------------------

_BODEGAS = text(
    "select id, codigo, nombre, principal from app.bodegas where activo order by not principal, codigo"
)
_BODEGA_ACTIVA = text("select activo from app.bodegas where id = :b")
_CUENTA_EXISTE = text("select exists (select 1 from app.cuentas where id = :c)")
_ZONA_ACTIVA = text("select exists (select 1 from app.zonas where id = :z and activo)")
# `abierto_en` con clock_timestamp() (como `hora_servidor` de los eventos): la ventana del cierre (D-09)
# compara con la hora real, no con la del inicio de la transacción.
_INSERTAR = text(
    "insert into app.conteos_inventario"
    " (bodega_id, filtro_cuenta_id, filtro_zona_id, abierto_por, abierto_en)"
    " values (:b, :c, :z, :actor, clock_timestamp()) returning id, numero"
)
_BLOQUEAR = text("select estado from app.conteos_inventario where id = :c for update")
_ANULAR = text(
    "update app.conteos_inventario set estado = 'ANULADO', anulado_por = :actor, anulado_en = now(),"
    " motivo_anulacion = :m where id = :c"
)

_COLUMNAS = (
    "k.id, k.numero, k.bodega_id, b.nombre as bodega, k.filtro_cuenta_id, cu.nombre as cuenta,"
    " k.filtro_zona_id, z.nombre as zona, k.estado, k.abierto_por, ab.nombre as abierto_por_nombre,"
    " k.abierto_en, k.cerrado_en, k.anulado_en, k.contenido -> 'totales' as totales"
)
_DESDE = (
    " from app.conteos_inventario k join app.bodegas b on b.id = k.bodega_id"
    " left join app.cuentas cu on cu.id = k.filtro_cuenta_id left join app.zonas z on z.id = k.filtro_zona_id"
    " left join app.usuarios ab on ab.id = k.abierto_por"
)
_CONTEO = text(
    f"select {_COLUMNAS}, k.motivo_anulacion, k.contenido, k.huella, k.pdf_ruta,"  # noqa: S608 (constantes)
    " (select count(*) from app.conteo_lecturas l where l.conteo_id = k.id and l.bulto_id is not null)"
    "   as leidos" + _DESDE + " where k.id = :c"
)
_FILTRADOS = " where (cast(:e as text) is null or k.estado = :e)"
_TOTAL = text("select count(*) from app.conteos_inventario k" + _FILTRADOS)  # noqa: S608 (constantes)
_PAGINA = text(
    f"select {_COLUMNAS}"
    + _DESDE
    + _FILTRADOS
    + " order by k.abierto_en desc, k.numero desc offset :pos limit :lim"
)
_ULTIMAS = text(
    "select l.id, l.codigo_leido, l.resultado, l.envio_id, l.bulto_id, e.guia_lucg, l.leido_en,"
    " l.hora_dispositivo from app.conteo_lecturas l left join app.envios e on e.id = l.envio_id"
    " where l.conteo_id = :c order by l.leido_en desc, l.id desc limit :lim"
)

# ME-02: los bultos NO_ENCONTRADO del contenido congelado de un conteo CERRADO con su estado de hoy y si algo
# posterior al cierre dice que el bulto está: un evento del bulto o del envío que no es BLOQUEADO ni una
# CORRECCION solo de zona (D-06: no cambia la pertenencia), o una lectura IDENTIFICADO en cualquier conteo.
_NO_ENCONTRADOS = text(
    "select b.id as bulto_id, b.estado::text as estado,"
    " (exists (select 1 from app.eventos x where x.envio_id = b.envio_id"
    "    and (x.bulto_id = b.id or x.bulto_id is null) and x.hora_servidor > k.cerrado_en"
    "    and x.tipo <> 'BLOQUEADO' and (x.tipo <> 'CORRECCION'"
    "      or x.payload->>'estado_destino' is not null or x.payload->'custodia' is not null))"
    "  or exists (select 1 from app.conteo_lecturas l where l.bulto_id = b.id"
    "    and l.resultado = 'IDENTIFICADO' and l.leido_en > k.cerrado_en)) as movimiento_posterior"
    " from app.conteos_inventario k"
    " cross join lateral jsonb_array_elements(k.contenido->'renglones') r"
    " join app.bultos b on b.id = cast(r->>'bulto_id' as uuid)"
    " where k.id = :c and k.estado = 'CERRADO' and r->>'grupo' = 'NO_ENCONTRADO'"
    " and (cast(:b as uuid) is null or b.id = :b)"
    " order by b.id"
)


def no_encontrados_actuales(
    s: Session, conteo_id: uuid.UUID, bulto_id: uuid.UUID | None = None
) -> list[NoEncontradoActualOut]:
    """Situación actual de los NO_ENCONTRADO de un conteo CERRADO (o solo `bulto_id`); vacío si el conteo no
    existe, no está CERRADO o no tiene ese bulto en el grupo. Retenible como NO_UBICADO (D-10): el estado
    lo admite y nada posterior al cierre dice que el bulto apareció."""
    filas = s.execute(_NO_ENCONTRADOS, {"c": conteo_id, "b": bulto_id}).mappings().all()
    return [
        NoEncontradoActualOut(
            bulto_id=f["bulto_id"],
            estado=EstadoOperativo(f["estado"]),
            movimiento_posterior=f["movimiento_posterior"],
            retenible=f["estado"] in ADMITE_BLOQUEAR and not f["movimiento_posterior"],
        )
        for f in filas
    ]


# --- abrir ----------------------------------------------------------------------------------------------


def listar_bodegas(s: Session) -> list[BodegaOut]:
    """Bodegas activas, la principal primero."""
    return [BodegaOut.model_validate(dict(f)) for f in s.execute(_BODEGAS).mappings()]


def abrir_conteo(
    s: Session, principal: Principal, *, datos: AbrirConteoIn, clave: str | None
) -> ConteoResumenOut:
    """Abre un conteo en la transacción de `s` (sin commit). Reenviar con la misma clave y cuerpo devuelve el
    mismo conteo; con otro cuerpo, 422 IDEMPOTENCY_KEY_REUTILIZADA."""
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)

    def ejecutar() -> dict[str, Any]:
        return _abrir(s, actor, datos).model_dump(mode="json")

    respuesta = idempotente(
        s, ambito=_AMBITO_ABRIR, clave=clave, cuerpo=datos.model_dump(mode="json"), ejecutar=ejecutar
    )
    return ConteoResumenOut.model_validate(respuesta)


def _abrir(s: Session, actor: uuid.UUID, datos: AbrirConteoIn) -> ConteoResumenOut:
    if not s.execute(_BODEGA_ACTIVA, {"b": datos.bodega_id}).scalar_one_or_none():
        raise BodegaInvalida()
    if (
        datos.filtro_cuenta_id is not None
        and not s.execute(_CUENTA_EXISTE, {"c": datos.filtro_cuenta_id}).scalar_one()
    ):
        raise FiltroInvalido()
    if (
        datos.filtro_zona_id is not None
        and not s.execute(_ZONA_ACTIVA, {"z": datos.filtro_zona_id}).scalar_one()
    ):
        raise FiltroInvalido()
    with savepoint(s, "conteos_uno_abierto", ConteoYaAbierto):
        fila = s.execute(
            _INSERTAR,
            {"b": datos.bodega_id, "c": datos.filtro_cuenta_id, "z": datos.filtro_zona_id, "actor": actor},
        ).one()
    conteo_id = uuid.UUID(str(fila.id))
    auditar(
        s,
        actor_id=actor,
        accion="CONTEO_ABIERTO",
        objeto=OBJETO_CONTEO,
        objeto_id=conteo_id,
        antes=None,
        despues={"numero": fila.numero, **datos.model_dump(mode="json")},
        motivo=None,
    )
    return ConteoResumenOut.model_validate(dict(_fila(s, conteo_id)))


# --- anular ---------------------------------------------------------------------------------------------


def anular_conteo(
    s: Session, principal: Principal, *, conteo_id: uuid.UUID, motivo: str, clave: str | None
) -> ConteoResumenOut:
    """Anula un conteo ABIERTO (404 si no existe; 409 CONTEO_CERRADO si ya está CERRADO o ANULADO)."""
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)

    def ejecutar() -> dict[str, Any]:
        return _anular(s, actor, conteo_id, motivo).model_dump(mode="json")

    cuerpo = {"conteo_id": str(conteo_id), "motivo": motivo}
    respuesta = idempotente(s, ambito=_AMBITO_ANULAR, clave=clave, cuerpo=cuerpo, ejecutar=ejecutar)
    return ConteoResumenOut.model_validate(respuesta)


def _anular(s: Session, actor: uuid.UUID, conteo_id: uuid.UUID, motivo: str) -> ConteoResumenOut:
    estado = s.execute(_BLOQUEAR, {"c": conteo_id}).scalar_one_or_none()
    if estado is None:
        raise ConteoNoEncontrado()
    if estado != "ABIERTO":
        raise ConteoCerrado()
    s.execute(_ANULAR, {"c": conteo_id, "actor": actor, "m": motivo})
    auditar(
        s,
        actor_id=actor,
        accion="CONTEO_ANULADO",
        objeto=OBJETO_CONTEO,
        objeto_id=conteo_id,
        antes={"estado": "ABIERTO"},
        despues={"estado": "ANULADO"},
        motivo=motivo,
    )
    return ConteoResumenOut.model_validate(dict(_fila(s, conteo_id)))


# --- cerrar ---------------------------------------------------------------------------------------------

_AHORA = text("select clock_timestamp()")
_CERRAR = text(
    "update app.conteos_inventario set estado = 'CERRADO', contenido = cast(:contenido as jsonb),"
    " huella = :h, cerrado_por = :actor, cerrado_en = :en where id = :c"
)


def cerrar_conteo(
    s: Session, principal: Principal, *, conteo_id: uuid.UUID, clave: str | None
) -> ConteoDetalleOut:
    """Cierra un conteo ABIERTO con el reporte congelado (404 si no existe; 409 CONTEO_CERRADO si ya está
    CERRADO o ANULADO). No registra eventos (D-08). Misma clave: misma respuesta."""
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)

    def ejecutar() -> dict[str, Any]:
        return _cerrar(s, actor, conteo_id).model_dump(mode="json")

    cuerpo = {"conteo_id": str(conteo_id), "accion": "CERRAR"}
    respuesta = idempotente(s, ambito=_AMBITO_CERRAR, clave=clave, cuerpo=cuerpo, ejecutar=ejecutar)
    return ConteoDetalleOut.model_validate(respuesta)


def _cerrar(s: Session, actor: uuid.UUID, conteo_id: uuid.UUID) -> ConteoDetalleOut:
    estado = s.execute(_BLOQUEAR, {"c": conteo_id}).scalar_one_or_none()
    if estado is None:
        raise ConteoNoEncontrado()
    if estado != "ABIERTO":
        raise ConteoCerrado()
    # Hora real del cierre (no la del inicio de la transacción): cierra la ventana de «movido» (D-09).
    cerrado_en = s.execute(_AHORA).scalar_one()
    reporte = calcular_reporte(s, _fila(s, conteo_id), cerrado_en, cerrado_por=actor)
    contenido = reporte.model_dump(mode="json")
    sello = huella(contenido)
    s.execute(
        _CERRAR,
        {"c": conteo_id, "contenido": json.dumps(contenido), "h": sello, "actor": actor, "en": cerrado_en},
    )
    auditar(
        s,
        actor_id=actor,
        accion="CONTEO_CERRADO",
        objeto=OBJETO_CONTEO,
        objeto_id=conteo_id,
        antes={"estado": "ABIERTO"},
        despues={"huella": sello, "totales": contenido["totales"]},
        motivo=None,
    )
    return detalle_conteo(s, conteo_id)


# --- lectura --------------------------------------------------------------------------------------------


def _fila(s: Session, conteo_id: uuid.UUID) -> RowMapping:
    fila = s.execute(_CONTEO, {"c": conteo_id}).mappings().one_or_none()
    if fila is None:  # no existe o la RLS no lo deja ver
        raise ConteoNoEncontrado()
    return fila


def listar_conteos(s: Session, *, estado: EstadoConteo | None, posicion: int, limite: int) -> PaginaConteos:
    """Conteos, el más reciente primero; `estado` filtra solo si viene."""
    total = s.execute(_TOTAL, {"e": estado}).scalar_one()
    filas = s.execute(_PAGINA, {"e": estado, "pos": posicion, "lim": limite}).mappings().all()
    return PaginaConteos(
        total=total,
        posicion=posicion,
        limite=limite,
        items=[ConteoResumenOut.model_validate(dict(f)) for f in filas],
    )


def _verificar(conteo_id: uuid.UUID, fila: RowMapping) -> None:
    """La huella recalculada del contenido congelado debe ser la guardada; si no, aviso sin valores."""
    if huella(fila["contenido"]) != fila["huella"]:
        sentry_sdk.capture_message(
            "inventario: huella de conteo no coincide", level="error", tags={"conteo_id": str(conteo_id)}
        )
        raise IntegridadConteo()


def detalle_conteo(s: Session, conteo_id: uuid.UUID) -> ConteoDetalleOut:
    """Cabecera, bultos leídos y las últimas lecturas (404 si no existe); un CERRADO trae su contenido, con
    la huella verificada (500 INTEGRIDAD_CONTEO si no coincide)."""
    fila = _fila(s, conteo_id)
    if fila["estado"] == "CERRADO":
        _verificar(conteo_id, fila)
    ultimas = s.execute(_ULTIMAS, {"c": conteo_id, "lim": ULTIMAS_LECTURAS}).mappings().all()
    actuales = no_encontrados_actuales(s, conteo_id) if fila["estado"] == "CERRADO" else []
    return ConteoDetalleOut.model_validate(
        {
            **fila,
            "ultimas": [LecturaRegistradaOut.model_validate(dict(u)) for u in ultimas],
            "no_encontrados_actuales": actuales,
        }
    )


# --- PDF ------------------------------------------------------------------------------------------------

_FIJAR_PDF = text(
    "update app.conteos_inventario set pdf_ruta = :r, pdf_sha256 = :h where id = :c and pdf_ruta is null"
)


def url_pdf_conteo(s: Session, conteo_id: uuid.UUID) -> UrlPdfConteoOut:
    """URL firmada (300 s) del PDF del conteo CERRADO; lo genera y lo sube la primera vez (D-13). 404 si no se
    ve; 409 CONTEO_NO_CERRADO si está ABIERTO o ANULADO. El PDF es determinista: si dos llamadas lo generan a
    la vez, suben los mismos bytes a la misma ruta y solo la primera fija `pdf_ruta`."""
    fila = _fila(s, conteo_id)
    if fila["estado"] != "CERRADO":
        raise ConteoNoCerrado()
    _verificar(conteo_id, fila)
    bucket = get_settings().storage_bucket_actas
    ruta = fila["pdf_ruta"]
    if ruta is None:
        ruta = f"conteos/{conteo_id}.pdf"
        pdf = renderizar_conteo(ContenidoConteo.model_validate(fila["contenido"]), fila["huella"])
        storage.subir(bucket, ruta, pdf, "application/pdf")
        s.execute(_FIJAR_PDF, {"c": conteo_id, "r": ruta, "h": hashlib.sha256(pdf).hexdigest()})
    return UrlPdfConteoOut(
        url=storage.firmar_lectura(bucket, ruta, SEGUNDOS_URL_PDF), expira_en_segundos=SEGUNDOS_URL_PDF
    )
