"""Impresión de etiquetas LUCG (D-07, D-08, D-09; R30).

- Selección (D-08): por defecto, los bultos sin código propio (`codigo_propio = false`) del envío o de la
  relación; a pedido, bultos elegidos con código propio. Nunca para cuentas con conector (IMILE): 409 antes de
  leer bultos.
- Auditoría (D-07): una fila inmutable por envío en `app.impresiones_etiqueta` (PRIMERA, REIMPRESION o
  A_PEDIDO); nada se guarda en `app.bultos` y resolver una etiqueta no depende de esta tabla.
- Idempotencia (regla 4): la clave guarda solo el `lote`; un reenvío regenera los mismos bytes desde las filas
  del lote (con su `impreso_en` como fecha de creación) sin escribir otra fila.
- PDF sin Storage (regla 6): los bytes van en la respuesta; el renderizador enmascara el teléfono.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente_sin_datos
from app.modules.conectores.imile.errores import CuentaSinContrato
from app.modules.cuentas.errores import OperadorResponsableRequerido
from app.modules.cuentas.servicio import usa_conector
from app.modules.envios.errores import BultoNoEncontrado, EnvioNoEncontrado
from app.modules.envios.servicio import contrato_vigente
from app.modules.etiquetas.codigo import codigo_etiqueta
from app.modules.etiquetas.errores import (
    BultoConCodigoPropio,
    DemasiadasEtiquetas,
    SinBultosPorEtiquetar,
)
from app.modules.etiquetas.esquemas import MAX_ETIQUETAS_POR_PDF, EtiquetasIn
from app.modules.etiquetas.pdf import DatosEtiqueta, renderizar_etiquetas
from app.modules.recepcion.errores import CuentaConConector, RelacionNoEncontrada

__all__ = ["MAX_ETIQUETAS_POR_PDF", "imprimir_etiquetas"]

_AMBITO = "etiquetas.impresiones"
_BOGOTA = ZoneInfo("America/Bogota")

_CUENTA_DE_ENVIO = text("select cuenta_id from app.envios where id = :id")
_CUENTA_DE_RELACION = text("select cuenta_id from app.relaciones where id = :id")

# Bultos de relación de la cuenta en el ámbito pedido (relación, envío o ids), en orden de guía y posición.
# Filtros de cuenta explícitos además de RLS (T-2.4-27).
_BULTOS = text(
    "select rb.envio_id, rb.bulto_id, rb.posicion, rb.codigo_propio, e.guia_lucg, e.cuenta_id,"
    " c.nombre as cuenta, coalesce(e.destinatario->>'nombre', '') as destinatario,"
    " coalesce(e.destinatario->>'telefono', '') as telefono, coalesce(e.direccion, '') as direccion,"
    " coalesce(m.nombre, '') as municipio,"
    " (select count(*) from app.relacion_bultos t where t.envio_id = rb.envio_id) as total"
    " from app.relacion_bultos rb"
    " join app.envios e on e.id = rb.envio_id"
    " join app.cuentas c on c.id = e.cuenta_id"
    " left join app.municipios m on m.codigo = e.municipio_codigo"
    " where rb.cuenta_id = :cuenta and e.cuenta_id = :cuenta"
    "  and (cast(:relacion as uuid) is null or rb.relacion_id = :relacion)"
    "  and (cast(:envio as uuid) is null or rb.envio_id = :envio)"
    "  and (cast(:ids as uuid[]) is null or rb.bulto_id = any(:ids))"
    " order by e.guia_lucg, rb.posicion"
)

# Una fila por envío; el motivo se decide antes de insertar (D-07). Inmutable: nunca update ni delete.
_AUDITAR = text(
    "insert into app.impresiones_etiqueta"
    " (cuenta_id, envio_id, bulto_ids, motivo, lote, impreso_por, impreso_en)"
    " select cast(:cuenta as uuid), cast(:envio as uuid), cast(:ids as uuid[]),"
    "  case when cast(:a_pedido as boolean) then 'A_PEDIDO'"
    "   when exists (select 1 from app.impresiones_etiqueta i"
    "    where i.envio_id = cast(:envio as uuid) and i.bulto_ids && cast(:ids as uuid[])) then 'REIMPRESION'"
    "   else 'PRIMERA' end,"
    "  cast(:lote as uuid), cast(:por as uuid), cast(:en as timestamptz)"
)

_LOTE = text(
    "select cuenta_id, bulto_ids, impreso_en from app.impresiones_etiqueta"
    " where lote = :lote order by envio_id"
)


@dataclass(frozen=True)
class _Lote:
    """Recurso de `idempotente_sin_datos`: solo el id (lote) se guarda en `app.idempotencia`."""

    id: uuid.UUID
    pdf: bytes


def imprimir_etiquetas(s: Session, *, principal: Principal, datos: EtiquetasIn, clave: str) -> bytes:
    """Bytes del PDF de etiquetas; la misma clave devuelve los mismos bytes sin otra fila de auditoría."""
    fijar_contexto(s, principal)
    lote, _ = idempotente_sin_datos(
        s,
        ambito=_AMBITO,
        clave=clave,
        cuerpo=datos.model_dump(mode="json"),
        ejecutar=lambda: _imprimir(s, principal, datos),
        releer=lambda i: _releer_lote(s, i),
    )
    return lote.pdf


def _cuenta(s: Session, datos: EtiquetasIn) -> uuid.UUID:
    if datos.envio_id is not None:
        cuenta = s.execute(_CUENTA_DE_ENVIO, {"id": datos.envio_id}).scalar_one_or_none()
        if cuenta is None:
            raise EnvioNoEncontrado(datos.envio_id)
    else:
        cuenta = s.execute(_CUENTA_DE_RELACION, {"id": datos.relacion_id}).scalar_one_or_none()
        if cuenta is None:
            raise RelacionNoEncontrada()
    return uuid.UUID(str(cuenta))


def _bultos(
    s: Session,
    cuenta: uuid.UUID,
    *,
    relacion: uuid.UUID | None = None,
    envio: uuid.UUID | None = None,
    ids: Sequence[uuid.UUID] | None = None,
) -> list[RowMapping]:
    params = {"cuenta": cuenta, "relacion": relacion, "envio": envio, "ids": list(ids) if ids else None}
    return list(s.execute(_BULTOS, params).mappings().all())


def _seleccionar(filas: list[RowMapping], datos: EtiquetasIn) -> list[RowMapping]:
    """D-08: los elegidos (con código propio solo a pedido) o, sin elegir, los que no traen código propio."""
    if datos.bulto_ids:
        por_id = {f["bulto_id"]: f for f in filas}
        if any(b not in por_id for b in datos.bulto_ids):
            raise BultoNoEncontrado()
        elegidos = set(datos.bulto_ids)
        seleccion = [f for f in filas if f["bulto_id"] in elegidos]
        if not datos.a_pedido and any(f["codigo_propio"] for f in seleccion):
            raise BultoConCodigoPropio()
    else:
        seleccion = [f for f in filas if not f["codigo_propio"]]
    if not seleccion:
        raise SinBultosPorEtiquetar()
    if len(seleccion) > MAX_ETIQUETAS_POR_PDF:
        raise DemasiadasEtiquetas()
    return seleccion


def _renderizar(s: Session, cuenta: uuid.UUID, filas: Sequence[RowMapping], impreso_en: datetime) -> bytes:
    """PDF de `filas` con el contrato vigente en la fecha de Bogotá de `impreso_en` (operador y modalidad)."""
    contrato = contrato_vigente(s, cuenta, en=impreso_en.astimezone(_BOGOTA).date())
    if contrato is None:
        raise CuentaSinContrato()
    operador: dict[str, Any] = contrato["operador_responsable"] or {}
    if contrato["modalidad_legal"] != "SERVICIO_PROPIO" and not operador.get("razon_social"):
        raise OperadorResponsableRequerido()
    etiquetas = [
        DatosEtiqueta(
            codigo=codigo_etiqueta(f["guia_lucg"], f["posicion"]),
            posicion=f["posicion"],
            total=f["total"],
            guia_lucg=f["guia_lucg"],
            cuenta=f["cuenta"],
            destinatario=f["destinatario"],
            telefono=f["telefono"],
            direccion=f["direccion"],
            municipio=f["municipio"],
            operador_razon_social=str(operador.get("razon_social", "")),
            operador_nit=operador.get("nit"),
        )
        for f in filas
    ]
    return renderizar_etiquetas(etiquetas, modalidad_legal=contrato["modalidad_legal"], creado_en=impreso_en)


def _imprimir(s: Session, principal: Principal, datos: EtiquetasIn) -> _Lote:
    cuenta = _cuenta(s, datos)
    if usa_conector(s, cuenta, "IMILE"):  # antes de leer bultos (T-2.4-27, T-2.4-28)
        raise CuentaConConector()
    filas = _bultos(s, cuenta, relacion=datos.relacion_id, envio=datos.envio_id)
    if not filas:
        raise SinBultosPorEtiquetar()
    seleccion = _seleccionar(filas, datos)

    impreso_en: datetime = s.execute(text("select now()")).scalar_one()
    pdf = _renderizar(s, cuenta, seleccion, impreso_en)  # antes de escribir: un 409 no deja filas

    lote = uuid.uuid4()
    por_envio: dict[uuid.UUID, list[RowMapping]] = {}
    for f in seleccion:
        por_envio.setdefault(f["envio_id"], []).append(f)
    s.execute(
        _AUDITAR,
        [
            {
                "cuenta": cuenta,
                "envio": envio,
                "ids": [f["bulto_id"] for f in bultos],
                "a_pedido": any(f["codigo_propio"] for f in bultos),
                "lote": lote,
                "por": principal.user_id,
                "en": impreso_en,
            }
            for envio, bultos in por_envio.items()
        ],
    )
    return _Lote(id=lote, pdf=pdf)


def _releer_lote(s: Session, lote: uuid.UUID) -> _Lote:
    """Regenera el PDF del lote desde sus filas de auditoría, sin escribir nada (reenvío, regla 4)."""
    filas = s.execute(_LOTE, {"lote": lote}).mappings().all()
    if not filas:
        raise SinBultosPorEtiquetar()
    cuenta = uuid.UUID(str(filas[0]["cuenta_id"]))
    ids = [b for f in filas for b in f["bulto_ids"]]
    return _Lote(id=lote, pdf=_renderizar(s, cuenta, _bultos(s, cuenta, ids=ids), filas[0]["impreso_en"]))
