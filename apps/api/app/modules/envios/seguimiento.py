"""Seguimiento de pendientes y vencimientos con multa estimada (R24; D-01..D-10, D-17, D-18 de 1.3).

Solo lectura (regla 3: no escribe eventos ni proyección) y siempre en la sesión con el contexto del
usuario: la RLS aplica también dentro de las subconsultas, y además se filtra `cuenta_id` explícitamente.
Nada se persiste (D-18): todo se calcula al momento desde la proyección (`app.envios`) y los eventos.

- Los hechos por envío salen de UNA sentencia (una sola instantánea, patrón de `consulta.py`).
- `ahora` siempre llega como parámetro y el SQL nunca lee la hora del servidor para decidir el vencimiento
  (D-01). La única lectura de la hora es la de `servicio.contrato_vigente`, que elige el contrato del día.
- Pendiente = estado operativo no terminal (D-02), con los estados tomados de `estados.NO_TERMINALES`.
- La llegada y la entrega son la `hora_dispositivo` del primer `IMILE_LLEGADA` / `IMILE_ENTREGA` sin
  `payload._servidor`: un evento en conflicto no cambia la hora que aplicó (D-03).
- Sin `fecha_limite` el envío es «sin plazo»: no vence, no es tarde y no suma multa (D-04).
- La decisión (rango, vencido, retraso, multa) es de la capa pura `vencimientos.py`.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.errores import ReglasContratoInvalidas
from app.modules.envios.esquemas import CLAVE_SERVIDOR
from app.modules.envios.esquemas_seguimiento import (
    AvisoDatosOut,
    MultaOut,
    ResumenOut,
)
from app.modules.envios.estados import NO_TERMINALES, EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import contrato_vigente
from app.modules.envios.vencimientos import (
    LEYENDA_POR_CONFIRMAR,
    RANGOS,
    ConfigMulta,
    EstimacionMulta,
    dias_antiguedad,
    dias_iniciados,
    es_vencido,
    estimar_multa,
    leer_config_multa,
    rango_de,
    retraso,
    riesgo_perdido_dias,
    sumar_montos,
)

_NO_TERMINALES = sorted(e.value for e in NO_TERMINALES)

# Candidatos: los pendientes (no terminales) y los entregados con plazo (posibles «tarde»). Sin filtro de
# fechas: el filtro por `fecha_limite` se aplica en Python solo a los vencimientos.
_HECHOS = text(
    "select e.id, e.guia_lucg, e.estado_operativo, e.fecha_limite, e.municipio_codigo, e.marcas,"
    " (select r.valor from app.referencias_externas r"
    "   where r.envio_id = e.id and r.tipo = 'guia_aliado' order by r.valor limit 1) as guia,"
    " (select min(v.hora_dispositivo) from app.eventos v"
    "   where v.envio_id = e.id and v.tipo = cast(:llegada as app.tipo_evento)"
    "   and (v.payload -> :clave_servidor) is null) as llegada,"
    " (select min(v.hora_dispositivo) from app.eventos v"
    "   where v.envio_id = e.id and v.tipo = cast(:entrega as app.tipo_evento)"
    "   and (v.payload -> :clave_servidor) is null) as entregado_en"
    " from app.envios e"
    " where e.cuenta_id = :cuenta"
    " and (e.estado_operativo = any(cast(:no_terminales as app.estado_operativo[]))"
    "  or (e.estado_operativo = cast(:entregado as app.estado_operativo) and e.fecha_limite is not null))"
)

# D-04: sin plazo en cualquier estado.
_SIN_PLAZO = text("select count(*) from app.envios where cuenta_id = :cuenta and fecha_limite is null")

# Aviso de D-01 (supuesto A4: también cuentan las importaciones COMPLETADA_CON_ERRORES).
_AVISO = text(
    "select"
    " (select max(v.hora_dispositivo) from app.eventos v"
    "   where v.cuenta_id = :cuenta and v.tipo = cast(:entrega as app.tipo_evento)"
    "   and (v.payload -> :clave_servidor) is null) as ultima_entrega_importada,"
    " (select max(i.terminado_en) from app.importaciones i"
    "   where i.cuenta_id = :cuenta and i.tipo = 'ENTREGAS'"
    "   and i.estado in ('COMPLETADA', 'COMPLETADA_CON_ERRORES')) as ultima_importacion_entregas"
)


@dataclass(frozen=True)
class _Hechos:
    envio_id: uuid.UUID
    guia_lucg: str
    guia: str | None
    estado: EstadoOperativo
    fecha_limite: datetime | None
    municipio_codigo: str | None
    marcas: list[str]
    llegada: datetime | None
    entregado_en: datetime | None

    @property
    def pendiente(self) -> bool:
        return self.estado in NO_TERMINALES

    @property
    def tarde(self) -> bool:
        return (
            self.estado == EstadoOperativo.ENTREGADO
            and self.fecha_limite is not None
            and self.entregado_en is not None
            and self.entregado_en > self.fecha_limite
        )


@dataclass(frozen=True)
class _Reglas:
    multa: ConfigMulta
    riesgo_perdido_dias: int | None


def _hechos(s: Session, cuenta_id: uuid.UUID) -> list[_Hechos]:
    filas = s.execute(
        _HECHOS,
        {
            "cuenta": cuenta_id,
            "llegada": TipoEvento.IMILE_LLEGADA.value,
            "entrega": TipoEvento.IMILE_ENTREGA.value,
            "clave_servidor": CLAVE_SERVIDOR,
            "no_terminales": _NO_TERMINALES,
            "entregado": EstadoOperativo.ENTREGADO.value,
        },
    ).mappings()
    return [
        _Hechos(
            envio_id=uuid.UUID(str(f["id"])),
            guia_lucg=f["guia_lucg"],
            guia=f["guia"],
            estado=EstadoOperativo(f["estado_operativo"]),
            fecha_limite=f["fecha_limite"],
            municipio_codigo=f["municipio_codigo"],
            marcas=list(f["marcas"] or []),
            llegada=f["llegada"],
            entregado_en=f["entregado_en"],
        )
        for f in filas
    ]


def _reglas(s: Session, cuenta_id: uuid.UUID) -> _Reglas:
    """Multa y riesgo de perdido del contrato vigente hoy (supuesto A3); sin contrato, defaults (null).

    Reglas mal tipadas → ReglasContratoInvalidas (409) con un mensaje sin valores (T-01.3-13).
    """
    contrato = contrato_vigente(s, cuenta_id)
    reglas: Any = None if contrato is None else contrato["reglas"]
    if reglas is None:
        reglas = {}
    if not isinstance(reglas, Mapping):
        raise ReglasContratoInvalidas("las reglas deben ser un objeto JSON")
    try:
        return _Reglas(leer_config_multa(reglas), riesgo_perdido_dias(reglas))
    except ValueError:
        raise ReglasContratoInvalidas(
            "la multa, el flete o riesgo_perdido_dias del contrato están mal formados"
        ) from None


def _multa_out(cfg: ConfigMulta, total: EstimacionMulta) -> MultaOut:
    por_confirmar = total.estado == "POR_CONFIRMAR"
    return MultaOut(
        estado=total.estado,
        tipo=cfg.tipo,
        total=total.monto,
        leyenda=LEYENDA_POR_CONFIRMAR if por_confirmar else None,
    )


def _en_fechas(fecha_limite: datetime, desde: date | None, hasta: date | None) -> bool:
    """Fecha de Bogotá de `fecha_limite` dentro de [desde, hasta] (inclusive); None = sin tope."""
    dia = fecha_limite.astimezone(BOGOTA).date()
    return (desde is None or dia >= desde) and (hasta is None or dia <= hasta)


@dataclass(frozen=True)
class _Vencimiento:
    """Un vencido o entregado tarde con su retraso y su multa estimada."""

    hechos: _Hechos
    fecha_limite: datetime
    vencido: bool  # True: VENCIDO (pendiente); False: TARDE
    multa: EstimacionMulta
    retraso_segundos: float
    dias_retraso: int


def _vencimientos(
    hechos: list[_Hechos],
    cfg: ConfigMulta,
    ahora: datetime,
    fecha_desde: date | None,
    fecha_hasta: date | None,
) -> list[_Vencimiento]:
    """Vencidos (multa que crece hasta `ahora`) y tarde (multa fija en la entrega) (D-06).

    Filtrados por la fecha de Bogotá de `fecha_limite` y ordenados por (fecha_limite, envio_id).
    """
    salida: list[_Vencimiento] = []
    for h in hechos:
        fl = h.fecha_limite
        if fl is None or not _en_fechas(fl, fecha_desde, fecha_hasta):
            continue
        if h.pendiente and es_vencido(fl, ahora):
            r, vencido = retraso(fl, ahora), True
        elif h.tarde and h.entregado_en is not None:
            r, vencido = retraso(fl, h.entregado_en), False
        else:
            continue
        salida.append(
            _Vencimiento(h, fl, vencido, estimar_multa(cfg, r), r.total_seconds(), dias_iniciados(r))
        )
    salida.sort(key=lambda v: (v.fecha_limite, v.hechos.envio_id))
    return salida


def aviso_datos(s: Session, cuenta_id: uuid.UUID, *, ahora: datetime) -> AvisoDatosOut:
    fila = (
        s.execute(
            _AVISO,
            {
                "cuenta": cuenta_id,
                "entrega": TipoEvento.IMILE_ENTREGA.value,
                "clave_servidor": CLAVE_SERVIDOR,
            },
        )
        .mappings()
        .one()
    )
    return AvisoDatosOut(
        calculado_en=ahora,
        ultima_entrega_importada=fila["ultima_entrega_importada"],
        ultima_importacion_entregas=fila["ultima_importacion_entregas"],
    )


def resumen(
    s: Session,
    cuenta_id: uuid.UUID,
    *,
    ahora: datetime,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
) -> ResumenOut:
    """Conteos de pendientes, vencidos, tarde y sin plazo, y la multa total estimada.

    `fecha_desde`/`fecha_hasta` filtran solo los vencimientos (vencidos, tarde y su multa); los pendientes,
    sus rangos, los sin plazo y el riesgo de perdido nunca cambian con el filtro.
    """
    reglas = _reglas(s, cuenta_id)
    hechos = _hechos(s, cuenta_id)
    sin_plazo = int(s.execute(_SIN_PLAZO, {"cuenta": cuenta_id}).scalar_one())

    por_rango: dict[str, int] = {etiqueta: 0 for etiqueta, _, _ in RANGOS}
    pendientes = sin_llegada = en_riesgo = 0
    for h in hechos:
        if not h.pendiente:
            continue
        pendientes += 1
        if h.llegada is None:
            sin_llegada += 1
            continue
        dias = dias_antiguedad(h.llegada, ahora)
        por_rango[rango_de(dias)] += 1
        if reglas.riesgo_perdido_dias is not None and dias >= reglas.riesgo_perdido_dias:
            en_riesgo += 1

    filas = _vencimientos(hechos, reglas.multa, ahora, fecha_desde, fecha_hasta)
    vencidos = sum(1 for v in filas if v.vencido)
    total = sumar_montos(reglas.multa, (v.multa for v in filas))
    return ResumenOut(
        **aviso_datos(s, cuenta_id, ahora=ahora).model_dump(),
        pendientes=pendientes,
        pendientes_por_rango=por_rango,
        pendientes_sin_llegada=sin_llegada,
        vencidos=vencidos,
        entregados_tarde=len(filas) - vencidos,
        sin_plazo=sin_plazo,
        multa=_multa_out(reglas.multa, total),
        riesgo_perdido=None if reglas.riesgo_perdido_dias is None else en_riesgo,
    )
