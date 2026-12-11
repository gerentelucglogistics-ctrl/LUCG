"""Cabecera del conteo de inventario (fase 2.5; D-07, D-12; ADR-028 §5).

- `abrir_conteo`: conteo ABIERTO de una bodega activa, total o filtrado por cuenta o por zona activa; uno
  solo ABIERTO por bodega y filtros (`conteos_uno_abierto` → 409 CONTEO_YA_ABIERTO). Idempotente (ámbito
  `inventario.conteos`) y auditado (CONTEO_ABIERTO).
- `anular_conteo`: solo un conteo ABIERTO (FOR UPDATE; si no, 409 CONTEO_CERRADO), con motivo obligatorio.
  Idempotente (ámbito `inventario.cierres`) y auditado (CONTEO_ANULADO). El permiso (`inventario.cerrar`) lo
  exige la ruta.
- `listar_conteos`, `detalle_conteo`, `listar_bodegas`: lecturas.

Este módulo nunca llama registrar_evento ni escribe en eventos, envíos o bultos (D-08).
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
from app.modules.inventario.errores import (
    BodegaInvalida,
    ConteoCerrado,
    ConteoNoEncontrado,
    ConteoYaAbierto,
    FiltroInvalido,
)
from app.modules.inventario.esquemas import (
    AbrirConteoIn,
    BodegaOut,
    ConteoDetalleOut,
    ConteoResumenOut,
    EstadoConteo,
    LecturaRegistradaOut,
    PaginaConteos,
)

OBJETO_CONTEO = "conteo_inventario"
_AMBITO_ABRIR = "inventario.conteos"
_AMBITO_ANULAR = "inventario.cierres"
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
    " k.filtro_zona_id, z.nombre as zona, k.estado, k.abierto_por, k.abierto_en, k.cerrado_en, k.anulado_en"
)
_DESDE = (
    " from app.conteos_inventario k join app.bodegas b on b.id = k.bodega_id"
    " left join app.cuentas cu on cu.id = k.filtro_cuenta_id left join app.zonas z on z.id = k.filtro_zona_id"
)
_CONTEO = text(
    f"select {_COLUMNAS}, k.motivo_anulacion,"  # noqa: S608 (constantes)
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


def detalle_conteo(s: Session, conteo_id: uuid.UUID) -> ConteoDetalleOut:
    """Cabecera, bultos leídos y las últimas lecturas (404 si no existe)."""
    fila = _fila(s, conteo_id)
    ultimas = s.execute(_ULTIMAS, {"c": conteo_id, "lim": ULTIMAS_LECTURAS}).mappings().all()
    return ConteoDetalleOut.model_validate(
        {**fila, "ultimas": [LecturaRegistradaOut.model_validate(dict(u)) for u in ultimas]}
    )
