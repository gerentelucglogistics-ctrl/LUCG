"""Bandeja de conflictos de la consola (fase 3.5; D-02, D-04, D-06, D-07, D-09; ADR-034 §6, §7). Solo lectura.

- `listar`: los conflictos en un estado (ABIERTO por defecto), filtrables por hoja y envío, los más recientes
  primero por `hora_servidor` (nunca por `hora_dispositivo`: guardia `test_hora_dispositivo_cruda.py`).
- `resumen`: cuántos abiertos (contador del menú y «N conflictos» de la hoja y del envío).
- `detalle`: lo anterior más lo que reportó el teléfono, el documento **solo enmascarado** (D-07), las fotos
  declaradas contra el conflicto con URL firmada solo para las subidas (D-09, regla 6) y los avisos por bulto.
- `avisos_y_acciones`: función pura (regla 5, Pitfall 6) que también usa la resolución (plan 09). WR-05
  (opción 1): avisos informativos SIN_RELACION (`SIN_RELACION`, por bulto) y TELEFONO_REVOCADO (motivo
  TELEFONO_DESACTIVADO); no bloquean Aplicar ni Descartar.

`fijar_contexto` primero: la RLS interna de `app.conflictos_sync` decide qué se ve (D-04). Sentencias `text()`
constantes; los filtros van como parámetros.
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import RowMapping, TextClause, text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.modules.conflictos.errores import ConflictoNoEncontrado
from app.modules.conflictos.esquemas import (
    Accion,
    AvisoBultoOut,
    BultoConflictoOut,
    CodigoAviso,
    ConflictoDetalleOut,
    ConflictoOut,
    EstadoConflicto,
    ResumenConflictosOut,
)
from app.modules.entregas.consulta import _evidencias, _ubicacion, enmascarar_documento
from app.modules.envios.estados import EstadoOperativo
from app.modules.etiquetas.codigo import codigo_mostrado
from app.modules.sync.errores import TELEFONO_DESACTIVADO

_E = EstadoOperativo
#: Pitfall 6 (ADR-034 §7): aviso por estado actual del bulto.
_AVISO_POR_ESTADO: dict[str, CodigoAviso] = {
    _E.ENTREGADO.value: "YA_ENTREGADO",
    _E.ANULADO.value: "TERMINAL",
    _E.SINIESTRADO.value: "TERMINAL",
    _E.DEVUELTO_REMITENTE.value: "TERMINAL",
    _E.ENTREGADO_TRANSPORTADOR_TERCERO.value: "TERMINAL",
    _E.DEVUELTO_BODEGA.value: "EN_BODEGA",
    _E.DISPONIBLE_ASIGNACION.value: "EN_BODEGA",
    _E.EN_DEVOLUCION.value: "EN_DEVOLUCION",
}
#: Estados en que el bulto está en una hoja: si es otra que la del conflicto, aviso OTRA_HOJA.
_EN_HOJA = frozenset({_E.ASIGNADO.value, _E.EN_PODER_REPARTIDOR.value, _E.EN_RUTA.value})
#: WR-05: el bulto nunca fue del repartidor del conflicto: ningún ASIGNADO a su ficha, ni recibido
#: (CUSTODIA_REPARTIDOR) ni transferido a él (TRANSFERENCIA, el actor es quien recibe; ADR-029 §3). `{u}` es
#: una expresión constante (columna o parámetro) con el `usuarios.id` del repartidor; `b` es el bulto.
SIN_RELACION = (
    "not exists (select 1 from app.eventos ev"
    " left join app.repartidores ra on ra.id::text = ev.payload ->> 'repartidor_id'"
    " where ev.envio_id = b.envio_id and ev.bulto_id = b.id"
    " and ((ev.tipo = 'ASIGNADO' and ra.usuario_id = {u})"
    " or (ev.tipo in ('CUSTODIA_REPARTIDOR', 'TRANSFERENCIA') and ev.actor_id = {u})))"
)
#: Tope de filas de la lista: los resueltos se acumulan; la consola filtra por hoja o envío.
LIMITE = 500

# Filtros comunes: estado (lista) o ABIERTO (resumen), hoja y envío opcionales.
_FILTROS = (
    " (cast(:hoja as uuid) is null or c.hoja_ruta_id = cast(:hoja as uuid))"
    " and (cast(:envio as uuid) is null or c.envio_id = cast(:envio as uuid))"
)


def _consulta(where: str, columnas: str, joins: str) -> TextClause:
    """Un renglón por bulto de cada conflicto (en el orden del ítem), los más recientes primero.

    El código mostrado sigue a `novedades.consulta` (`de_captura` y la posición por (codigo, id) si no hay
    relación). `where`, `columnas` y `joins` son constantes del módulo, nunca datos de la petición.
    """
    return text(
        "with k as ("  # noqa: S608 (constantes del módulo)
        f" select c.* from app.conflictos_sync c where {where}"
        " order by c.hora_servidor desc, c.id limit :limite)"
        " select k.id, k.tipo, k.motivo, k.envio_id, e.guia_lucg as guia, k.hoja_ruta_id,"
        " k.hora_dispositivo, k.hora_servidor, k.ultimo_en, k.veces, k.estado, k.resuelto_en,"
        " r.nombre as repartidor_nombre,"
        " b.id as bulto_id, b.codigo, b.estado::text as bulto_estado, b.hoja_ruta_id as bulto_hoja,"
        " coalesce(rel.origen = 'CAPTURA' or not rb.anunciado, false) as de_captura,"
        " coalesce(rb.posicion, (select count(*) from app.bultos x where x.envio_id = b.envio_id"
        "   and (x.codigo, x.id) <= (b.codigo, b.id))) as posicion,"
        f" {SIN_RELACION.format(u='k.repartidor_usuario_id')} as sin_relacion"
        f" {columnas}"
        " from k join app.envios e on e.id = k.envio_id"
        " left join app.repartidores r on r.usuario_id = k.repartidor_usuario_id"
        " cross join lateral unnest(k.bultos) with ordinality as p(bulto_id, n)"
        " join app.bultos b on b.id = p.bulto_id"
        " left join app.relacion_bultos rb on rb.bulto_id = b.id"
        " left join app.relaciones rel on rel.id = rb.relacion_id"
        f" {joins}"
        " order by k.hora_servidor desc, k.id, p.n"
    )


_LISTA = _consulta(f"c.estado = :estado and{_FILTROS}", "", "")
# El detalle: el payload (sin documento, D-07), el documento aparte para enmascararlo, quién resolvió, el
# nombre de la causa y las evidencias declaradas contra el conflicto (D-09).
_DETALLE = _consulta(
    "c.id = :id",
    ", k.cuenta_id, k.dispositivo_id, k.payload, k.receptor_documento_tipo, k.receptor_documento,"
    " k.motivo_resolucion, u.nombre as resuelto_por_nombre, cn.nombre as causa_nombre,"
    " coalesce((select json_agg(json_build_object("
    "   'id', d.id, 'clase', d.clase, 'sha256', d.sha256, 'subida', d.subida_en is not null)"
    "   order by d.clase desc, d.declarada_en, d.id)"
    "  from app.evidencias_entrega d where d.conflicto_id = k.id), '[]'::json) as evidencias",
    "left join app.usuarios u on u.id = k.resuelto_por"
    " left join app.causas_novedad cn on cn.codigo = k.payload ->> 'causa'",
)
_RESUMEN = text(
    f"select count(*) from app.conflictos_sync c where c.estado = 'ABIERTO' and{_FILTROS}"  # noqa: S608 (constantes)
)


@dataclass(frozen=True)
class EstadoBulto:
    """Estado de hoy de un bulto del conflicto, su hoja vigente y si nunca fue del repartidor (WR-05)."""

    bulto_id: uuid.UUID
    estado: str
    hoja_ruta_id: uuid.UUID | None
    sin_relacion: bool = False


def _aviso(b: EstadoBulto, codigo: CodigoAviso) -> AvisoBultoOut:
    return AvisoBultoOut(bulto_id=b.bulto_id, codigo=codigo, estado=_E(b.estado))


def avisos_y_acciones(
    tipo: str, estado: str, bultos: Iterable[EstadoBulto], *, hoja_ruta_id: uuid.UUID | None, motivo: str
) -> tuple[list[AvisoBultoOut], list[Accion]]:
    """Avisos por bulto (Pitfall 6, WR-05) y acciones que acepta la resolución hoy (D-06).

    Resuelto → sin avisos ni acciones. Abierto: APLICAR solo para una ENTREGA con algún bulto sin entregar;
    DESCARTAR siempre. `hoja_ruta_id` es la del conflicto (OTRA_HOJA si el bulto está en otra). WR-05,
    informativos: TELEFONO_REVOCADO una vez, en el primer bulto, si `motivo` es TELEFONO_DESACTIVADO, y
    SIN_RELACION por cada bulto que nunca fue del repartidor; ninguno cambia las acciones.
    """
    if estado != "ABIERTO":
        return [], []
    lista = list(bultos)
    avisos: list[AvisoBultoOut] = []
    if motivo == TELEFONO_DESACTIVADO and lista:
        avisos.append(_aviso(lista[0], "TELEFONO_REVOCADO"))
    pendiente = False
    for b in lista:
        codigo = _AVISO_POR_ESTADO.get(b.estado)
        if codigo is None and b.estado in _EN_HOJA and b.hoja_ruta_id != hoja_ruta_id:
            codigo = "OTRA_HOJA"
        if codigo is not None:
            avisos.append(_aviso(b, codigo))
        if b.sin_relacion:
            avisos.append(_aviso(b, "SIN_RELACION"))
        pendiente = pendiente or b.estado != _E.ENTREGADO.value
    acciones: list[Accion] = ["APLICAR", "DESCARTAR"] if tipo == "ENTREGA" and pendiente else ["DESCARTAR"]
    return avisos, acciones


def _bulto(f: RowMapping) -> BultoConflictoOut:
    return BultoConflictoOut(
        bulto_id=f["bulto_id"],
        codigo_mostrado=codigo_mostrado(
            f["codigo"], de_captura=bool(f["de_captura"]), guia=f["guia"], posicion=int(f["posicion"])
        ),
        estado=_E(f["bulto_estado"]),
    )


def _agrupar(filas: Iterable[RowMapping]) -> list[list[RowMapping]]:
    """Renglones por conflicto, en el orden de la consulta."""
    grupos: dict[uuid.UUID, list[RowMapping]] = {}
    for f in filas:
        grupos.setdefault(f["id"], []).append(f)
    return list(grupos.values())


def _fila(filas: Sequence[RowMapping]) -> tuple[dict[str, Any], list[AvisoBultoOut]]:
    """Campos de `ConflictoOut` del conflicto y sus avisos."""
    f = filas[0]
    avisos, acciones = avisos_y_acciones(
        f["tipo"],
        f["estado"],
        (
            EstadoBulto(x["bulto_id"], x["bulto_estado"], x["bulto_hoja"], bool(x["sin_relacion"]))
            for x in filas
        ),
        hoja_ruta_id=f["hoja_ruta_id"],
        motivo=f["motivo"],
    )
    campos = {
        "id": f["id"],
        "tipo": f["tipo"],
        "motivo": f["motivo"],
        "envio_id": f["envio_id"],
        "guia": f["guia"],
        "bultos": [_bulto(x) for x in filas],
        "repartidor_nombre": f["repartidor_nombre"],
        "hoja_ruta_id": f["hoja_ruta_id"],
        "hora_dispositivo": f["hora_dispositivo"],
        "hora_servidor": f["hora_servidor"],
        "ultimo_en": f["ultimo_en"],
        "veces": f["veces"],
        "estado": f["estado"],
        "resuelto_en": f["resuelto_en"],
        "acciones_permitidas": acciones,
    }
    return campos, avisos


def listar(
    s: Session,
    p: Principal,
    *,
    estado: EstadoConflicto = "ABIERTO",
    hoja_ruta_id: uuid.UUID | None = None,
    envio_id: uuid.UUID | None = None,
) -> list[ConflictoOut]:
    """Conflictos en `estado` (de la hoja o del envío si se piden), los más recientes primero."""
    fijar_contexto(s, p)
    params = {"estado": estado, "hoja": hoja_ruta_id, "envio": envio_id, "limite": LIMITE}
    filas = s.execute(_LISTA, params).mappings()
    return [ConflictoOut(**_fila(g)[0]) for g in _agrupar(filas)]


def resumen(
    s: Session, p: Principal, *, hoja_ruta_id: uuid.UUID | None = None, envio_id: uuid.UUID | None = None
) -> ResumenConflictosOut:
    """Cuántos conflictos abiertos hay (de la hoja o del envío si se piden)."""
    fijar_contexto(s, p)
    n = s.execute(_RESUMEN, {"hoja": hoja_ruta_id, "envio": envio_id}).scalar_one()
    return ResumenConflictosOut(abiertos=n)


def _texto(valor: Any) -> str | None:
    return valor if isinstance(valor, str) and valor else None


def _fecha(valor: Any) -> date | None:
    try:
        return date.fromisoformat(valor) if isinstance(valor, str) else None
    except ValueError:
        return None


def _decimal(valor: Any) -> Decimal | None:
    if isinstance(valor, bool) or not isinstance(valor, str | int | float):
        return None
    try:
        d = Decimal(str(valor))
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def _numero(valor: Any) -> float | None:
    return float(valor) if isinstance(valor, int | float) and not isinstance(valor, bool) else None


def _reportado(payload: dict[str, Any]) -> dict[str, Any]:
    """Lo que reportó el teléfono, leído con cuidado: el payload de un ítem rechazado puede no validar."""
    receptor = payload.get("receptor")
    receptor = receptor if isinstance(receptor, dict) else {}
    campos: dict[str, Any] = {
        "receptor_tipo": _texto(receptor.get("tipo")),
        "receptor_nombre": _texto(receptor.get("nombre")),
        "causa": _texto(payload.get("causa")),
        "nota": _texto(payload.get("nota")),
        "fecha_acordada": _fecha(payload.get("fecha_acordada")),
        "recaudo": _decimal(payload.get("recaudo")),
        "observaciones": _texto(payload.get("observaciones")),
    }
    ubicacion = payload.get("ubicacion")
    if isinstance(ubicacion, dict):
        precision = _numero(ubicacion.get("precision_m"))
        mapa, marca = _ubicacion(_numero(ubicacion.get("lat")), _numero(ubicacion.get("lon")), precision)
        campos.update(mapa=mapa, precision_m=precision, marca_ubicacion=marca)
    elif "ubicacion_falta" in payload:
        campos["marca_ubicacion"] = "SIN_COORDENADAS"
    return campos


def detalle(s: Session, p: Principal, conflicto_id: uuid.UUID) -> ConflictoDetalleOut:
    """El conflicto visible en el contexto de `p`; si no, ConflictoNoEncontrado."""
    fijar_contexto(s, p)
    filas = s.execute(_DETALLE, {"id": conflicto_id, "limite": 1}).mappings().all()
    if not filas:
        raise ConflictoNoEncontrado()
    f = filas[0]
    campos, avisos = _fila(filas)
    evidencias = _evidencias(f["cuenta_id"], f["envio_id"], f["evidencias"])
    tipo_doc, documento = f["receptor_documento_tipo"], f["receptor_documento"]
    return ConflictoDetalleOut(
        **campos,
        **_reportado(f["payload"]),
        dispositivo_id=f["dispositivo_id"],
        documento=enmascarar_documento(tipo_doc, documento) if tipo_doc and documento else None,
        causa_nombre=f["causa_nombre"],
        evidencias=evidencias,
        evidencias_pendientes=sum(1 for e in evidencias if not e.subida),
        avisos=avisos,
        resuelto_por_nombre=f["resuelto_por_nombre"],
        motivo_resolucion=f["motivo_resolucion"],
    )
