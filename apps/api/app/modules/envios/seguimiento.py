"""Seguimiento de pendientes y vencimientos con multa estimada (R24; D-01..D-10, D-17, D-18 de 1.3).

Solo lectura (regla 3: no escribe eventos ni proyección) y siempre en la sesión con el contexto del
usuario: la RLS aplica también dentro de las subconsultas, y además se filtra `cuenta_id` explícitamente.
Nada se persiste (D-18): todo se calcula al momento desde la proyección (`app.envios`) y los eventos.

- Los hechos por envío salen de UNA sentencia (una sola instantánea, patrón de `consulta.py`).
- `ahora` siempre llega como parámetro y el SQL nunca lee la hora del servidor para decidir el vencimiento
  (D-01). La única lectura de la hora es la de `servicio.contrato_vigente`, que elige el contrato del día.
- Pendiente = estado operativo no terminal (D-02), con los estados tomados de `estados.NO_TERMINALES`.
- Toda hora de un hecho es la hora efectiva (`app.hora_efectiva(v)`, D-17 de 3.3): la del teléfono salvo que
  el servidor la haya descartado. Solo cuentan los eventos sin `payload._servidor.conflicto`: un evento en
  conflicto no cambia la hora que aplicó (D-03). ADR-030 §4: _servidor no implica conflicto (un evento con
  solo anotaciones del servidor sí cuenta).
- La llegada es la del primer `IMILE_LLEGADA`. La entrega (`entregado_en`) tiene dos fuentes y vale la más
  temprana (`least`): el primer `IMILE_ENTREGA` y la entrega hecha en la app, que es la hora en que el
  último bulto tuvo su primer `INTENTO_EXITOSO` (todos los bultos; con uno sin entregar el envío sigue
  ENTREGADO_PARCIAL y la app no aporta hora, A1/A2). Así un envío de una cuenta DIRECTO entregado en la app
  no queda pendiente al corte, y uno de IMILE entregado en la app y confirmado después por `IMILE_ENTREGA`
  (que no marca conflicto, D-21) cuenta una sola vez, con la entrega de la app. El aviso de datos
  (`ultima_entrega_importada`) sigue solo con `IMILE_ENTREGA`: mide la importación del archivo.
- Un vencido EN_DEVOLUCION va en su propio grupo (`VENCIDO_EN_DEVOLUCION`) y su multa sigue corriendo hasta el
  recibo; la multa total suma los tres grupos (D-16 de 4.1, ADR-035 §10).
- Sin `fecha_limite` el envío es «sin plazo»: no vence, no es tarde y no suma multa (D-04).
- La decisión (rango, vencido, retraso, multa) es de la capa pura `vencimientos.py`.
- La multa se estima con el contrato vigente hoy, no con el del día de la entrega (supuesto A3): mientras no
  haya histórico (D-18), cambiar el contrato cambia también las estimaciones viejas.
- `origen_novedad` (D-10) forma parte del contrato de salida, pero en H1 ningún evento trae la causa de la
  novedad (`INTENTO_FALLIDO` con causa llega en H3): siempre es null y no se lee ninguna clave de payload.
- Paginación por `posicion`/`limite` en Python, después de filtrar y ordenar; `total` y la multa total son
  del conjunto filtrado completo, no de la página. Los límites (1..500) los valida el router.
- `al_corte` (fase 1.5, D-08) mide el mes contra el corte de fin de mes con `llegada`, `entregado_en` (con
  sus dos fuentes, D-21 de 3.3) y la entrada y la salida de la devolución (4.1, ADR-035 §10), nunca con el
  estado actual (Pitfall 1), y con el contrato vigente en la fecha del corte (Pitfall 2).
"""

import uuid
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Protocol

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.consulta import ES_ENTREGA_DE_CONFLICTO_SQL
from app.modules.envios.devolucion import lotes_de, por_devolver_de
from app.modules.envios.errores import ExportacionDemasiadoGrande, ReglasContratoInvalidas
from app.modules.envios.esquemas import CLAVE_SERVIDOR
from app.modules.envios.esquemas_seguimiento import (
    AvisoDatosOut,
    MultaOut,
    PaginaPendientesOut,
    PaginaVencimientosOut,
    PendienteOut,
    ResumenOut,
    TipoVencimiento,
    VencimientoOut,
)
from app.modules.envios.estados import NO_TERMINALES, EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import reglas_vigentes
from app.modules.envios.vencimientos import (
    LEYENDA_POR_CONFIRMAR,
    RANGOS,
    ConfigMulta,
    EstimacionMulta,
    Rango,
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
# Terminales sin entrega que se pueden fechar: candidatos del corte, nunca de las vistas en vivo.
_TERMINALES_SIN_ENTREGA = [EstadoOperativo.DEVUELTO_REMITENTE.value, EstadoOperativo.SINIESTRADO.value]

# La consola no manda hora del dispositivo y ahí `app.hora_efectiva` es null: vale la del servidor.
_HORA = "coalesce(app.hora_efectiva(v), v.hora_servidor)"
# D-11 de 4.1: del recibo solo hay fecha. Cuenta al final de ese día en Bogotá, con tope en la hora del
# servidor.
_HORA_RECIBO = (
    "least((((v.payload ->> 'fecha_recibo')::date + 1)::timestamp at time zone 'America/Bogota')"
    " - interval '1 microsecond', v.hora_servidor)"
)

# Las dos fuentes de `entregado_en` (ver el docstring), sobre `app.envios e`, con `:entrega`, `:exito` y
# `:clave_servidor`. El tablero «Operación» (4.3) fecha con ellas los entregados del día.
ENTREGA_IMILE_SQL = (
    "(select min(app.hora_efectiva(v)) from app.eventos v"
    " where v.envio_id = e.id and v.tipo = cast(:entrega as app.tipo_evento)"
    " and (v.payload -> :clave_servidor -> 'conflicto') is null)"
)
ENTREGA_APP_SQL = (
    "  (select case when bool_and(x.hora is not null) then max(x.hora) end"  # noqa: S608 (constantes)
    "    from app.bultos b cross join lateral (select min(app.hora_efectiva(v)) as hora from app.eventos v"
    "     where v.envio_id = e.id and (v.bulto_id = b.id or v.bulto_id is null)"
    f"     and (v.tipo = cast(:exito as app.tipo_evento) or {ES_ENTREGA_DE_CONFLICTO_SQL})"
    "     and (v.payload -> :clave_servidor -> 'conflicto') is null) x"
    "    where b.envio_id = e.id)"
)

# Candidatos: los pendientes (no terminales) y los entregados con plazo (posibles «tarde»). Sin filtro de
# fechas: el filtro por `fecha_limite` se aplica en Python solo a los vencimientos. Con `:entregado_desde`
# (reporte al corte de 1.5) quedan fuera los entregados antes de esa hora: no son pendientes ni tarde del mes.
# `f.imile`: primer IMILE_ENTREGA sin conflicto. `f.app`: entrega hecha en la app, la hora en que el último
# bulto tuvo su primer INTENTO_EXITOSO sin conflicto o CORRECCION de conflicto (la entrega aplicada desde la
# bandeja, con la hora del teléfono del ítem; ADR-034 §8); uno sin `bulto_id` es del envío y cubre todos
# (D-03); null si algún bulto no tiene (A1/A2: sigue ENTREGADO_PARCIAL) o el envío no tiene bultos
# (`bool_and` de cero filas es null). `h.entregado_en` = least(imile, app) se calcula una vez y sirve también
# al filtro.
# `d` (solo con `:con_salidas`, que usa `al_corte`; si no, Postgres no la evalúa) mira por bulto el primer
# lote de devolución, recibo, siniestro y entrega sin conflicto; uno sin `bulto_id` cubre todos. `salida`: si
# todos los bultos tienen entrega, recibo o siniestro, la hora en que se resolvió el último.
# `entrada_devolucion`: si todos tienen lote o siniestro y alguno tiene lote, la hora del último; es la misma
# regla del tablero (estado agregado EN_DEVOLUCION), así que un envío entregado en parte no entra.
_HECHOS = text(
    "select e.id, e.guia_lucg, e.estado_operativo, e.fecha_limite, e.municipio_codigo, e.marcas,"  # noqa: S608
    " (select r.valor from app.referencias_externas r"
    "   where r.envio_id = e.id and r.tipo = 'guia_aliado' order by r.valor limit 1) as guia,"
    " f.llegada, h.entregado_en, d.salida, d.entrada_devolucion"
    " from app.envios e"
    " cross join lateral (select"
    "  (select min(app.hora_efectiva(v)) from app.eventos v"
    "    where v.envio_id = e.id and v.tipo = cast(:llegada as app.tipo_evento)"
    "    and (v.payload -> :clave_servidor -> 'conflicto') is null) as llegada,"
    f"  {ENTREGA_IMILE_SQL} as imile,"
    f"  {ENTREGA_APP_SQL} as app) f"
    " cross join lateral (select least(f.imile, f.app) as entregado_en) h"
    " left join lateral (select"
    "  case when bool_and(x.fin is not null) then max(x.fin) end as salida,"
    "  case when bool_and(x.entrada is not null) and bool_or(x.lote is not null)"
    "   then max(x.entrada) end as entrada_devolucion"
    "  from app.bultos b cross join lateral (select y.lote, least(y.lote, y.siniestro) as entrada,"
    "    least(y.entrega, y.devuelto, y.siniestro) as fin from (select"
    f"     min({_HORA}) filter (where v.tipo = cast(:lote as app.tipo_evento)) as lote,"
    f"     min({_HORA_RECIBO}) filter (where v.tipo = cast(:devuelto as app.tipo_evento)) as devuelto,"
    f"     min({_HORA}) filter (where v.tipo = cast(:siniestro as app.tipo_evento)) as siniestro,"
    f"     min({_HORA}) filter (where v.tipo = cast(:entrega as app.tipo_evento)"
    f"      or v.tipo = cast(:exito as app.tipo_evento) or {ES_ENTREGA_DE_CONFLICTO_SQL}) as entrega"
    "     from app.eventos v where v.envio_id = e.id and (v.bulto_id = b.id or v.bulto_id is null)"
    "     and (v.payload -> :clave_servidor -> 'conflicto') is null) y) x"
    "  where b.envio_id = e.id) d on cast(:con_salidas as boolean)"
    " where e.cuenta_id = :cuenta"
    " and (e.estado_operativo = any(cast(:no_terminales as app.estado_operativo[]))"
    "  or (e.estado_operativo = cast(:entregado as app.estado_operativo) and e.fecha_limite is not null)"
    "  or (cast(:con_salidas as boolean)"
    "   and e.estado_operativo = any(cast(:terminales_sin_entrega as app.estado_operativo[]))"
    "   and d.salida is not null"
    "   and (cast(:entregado_desde as timestamptz) is null or d.salida >= :entregado_desde)))"
    " and (cast(:entregado_desde as timestamptz) is null or h.entregado_en is null"
    "  or h.entregado_en >= :entregado_desde)"
)

# D-04: sin plazo en cualquier estado.
_SIN_PLAZO = text("select count(*) from app.envios where cuenta_id = :cuenta and fecha_limite is null")

# Aviso de D-01 (supuesto A4: también cuentan las importaciones COMPLETADA_CON_ERRORES). Con `:desde`/`:hasta`
# la última entrega y la última importación se miden dentro de esa ventana (reporte al corte de 1.5: lo del
# mes siguiente no lo cambia y ambas entran en la huella).
_AVISO = text(
    "select"
    " (select max(app.hora_efectiva(v)) from app.eventos v"
    "   where v.cuenta_id = :cuenta and v.tipo = cast(:entrega as app.tipo_evento)"
    "   and (v.payload -> :clave_servidor -> 'conflicto') is null"
    "   and (cast(:desde as timestamptz) is null or app.hora_efectiva(v) >= :desde)"
    "   and (cast(:hasta as timestamptz) is null or app.hora_efectiva(v) <= :hasta))"
    " as ultima_entrega_importada,"
    " (select max(i.terminado_en) from app.importaciones i"
    "   where i.cuenta_id = :cuenta and i.tipo = 'ENTREGAS'"
    # Mismos estados que `conectores.imile.servicio.COMPLETADAS` (envios no importa el conector).
    "   and i.estado in ('COMPLETADA', 'COMPLETADA_CON_ERRORES')"
    "   and (cast(:desde as timestamptz) is null or i.terminado_en >= :desde)"
    "   and (cast(:hasta as timestamptz) is null or i.terminado_en <= :hasta)) as ultima_importacion_entregas"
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
    # Solo con `con_salidas` (el corte); None en las vistas en vivo.
    salida: datetime | None
    entrada_devolucion: datetime | None

    @property
    def pendiente(self) -> bool:
        return self.estado in NO_TERMINALES

    @property
    def fin(self) -> datetime | None:
        """Cuándo dejó de estar pendiente: la entrega o, sin ella, la salida. La salida solo vale si el estado
        actual es terminal: si una CORRECCION lo devolvió a un estado abierto, sigue pendiente."""
        return self.entregado_en or (None if self.pendiente else self.salida)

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


def _hechos(
    s: Session, cuenta_id: uuid.UUID, *, entregado_desde: datetime | None = None, con_salidas: bool = False
) -> list[_Hechos]:
    """Hechos de los candidatos. Con `con_salidas` (solo `al_corte`) trae la entrada y la salida de la
    devolución y suma los devueltos y siniestrados que salieron desde `entregado_desde`."""
    filas = s.execute(
        _HECHOS,
        {
            "entregado_desde": entregado_desde,
            "cuenta": cuenta_id,
            "llegada": TipoEvento.IMILE_LLEGADA.value,
            "entrega": TipoEvento.IMILE_ENTREGA.value,
            "exito": TipoEvento.INTENTO_EXITOSO.value,
            "clave_servidor": CLAVE_SERVIDOR,
            "no_terminales": _NO_TERMINALES,
            "entregado": EstadoOperativo.ENTREGADO.value,
            "con_salidas": con_salidas,
            "terminales_sin_entrega": _TERMINALES_SIN_ENTREGA,
            "lote": TipoEvento.LOTE_DEVOLUCION.value,
            "devuelto": TipoEvento.DEVUELTO.value,
            "siniestro": TipoEvento.SINIESTRO.value,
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
            salida=f["salida"],
            entrada_devolucion=f["entrada_devolucion"],
        )
        for f in filas
    ]


def _reglas(s: Session, cuenta_id: uuid.UUID, *, en: date | None = None) -> _Reglas:
    """Multa y riesgo de perdido del contrato vigente en la fecha de Bogotá `en` (hoy si falta, supuesto A3);
    sin contrato, defaults (null).

    Reglas mal tipadas → ReglasContratoInvalidas (409) con un mensaje sin valores (T-01.3-13).
    """
    reglas = reglas_vigentes(s, cuenta_id, en=en)
    try:
        return _Reglas(leer_config_multa(reglas), riesgo_perdido_dias(reglas))
    except ValueError:
        raise ReglasContratoInvalidas(
            "la multa, el flete o riesgo_perdido_dias del contrato están mal formados"
        ) from None


def _en_fechas(fecha_limite: datetime, desde: date | None, hasta: date | None) -> bool:
    """Fecha de Bogotá de `fecha_limite` dentro de [desde, hasta] (inclusive); None = sin tope."""
    dia = fecha_limite.astimezone(BOGOTA).date()
    return (desde is None or dia >= desde) and (hasta is None or dia <= hasta)


def _pendientes(hechos: list[_Hechos], ahora: datetime) -> list[PendienteOut]:
    """Pendientes ordenados por (llegada, envio_id), con los sin llegada al final.

    Un pendiente sin llegada (imposible en H1, posible desde H2) no tiene antigüedad ni rango. Tampoco uno
    cuya llegada cae en un día de Bogotá posterior a `ahora` (reloj del escáner adelantado): se muestra la
    llegada tal cual, pero sin antigüedad ni rango, y cuenta en `pendientes_sin_llegada` como el anterior.
    """
    salida: list[PendienteOut] = []
    for h in sorted(
        (h for h in hechos if h.pendiente),
        key=lambda h: (h.llegada is None, h.llegada or ahora, h.envio_id),
    ):
        dias = None if h.llegada is None else dias_antiguedad(h.llegada, ahora)
        if dias is not None and dias < 0:
            dias = None
        salida.append(
            PendienteOut(
                envio_id=h.envio_id,
                guia_lucg=h.guia_lucg,
                guia=h.guia,
                estado_operativo=h.estado.value,
                llegada=h.llegada,
                fecha_limite=h.fecha_limite,
                dias_antiguedad=dias,
                rango=None if dias is None else rango_de(dias),
                vencido=es_vencido(h.fecha_limite, ahora),
                municipio_codigo=h.municipio_codigo,
                marcas=h.marcas,
            )
        )
    return salida


def _vencimientos(
    hechos: list[_Hechos],
    cfg: ConfigMulta,
    ahora: datetime,
    fecha_desde: date | None,
    fecha_hasta: date | None,
) -> Iterator[VencimientoOut]:
    """Vencidos, también los que están en devolución (multa que crece hasta `ahora`), y tarde (multa fija en
    la entrega) (D-06). Salen sin los datos de la devolución: los agrega `_con_devolucion`.

    Filtrados por la fecha de Bogotá de `fecha_limite` y ordenados por (fecha_limite, envio_id). Generador:
    el .xlsx corta en el tope de filas sin armar las demás.
    """
    for h in sorted(hechos, key=lambda h: (h.fecha_limite or ahora, h.envio_id)):
        fl = h.fecha_limite
        if fl is None or not _en_fechas(fl, fecha_desde, fecha_hasta):
            continue
        tipo: TipoVencimiento
        if h.pendiente and es_vencido(fl, ahora):
            r = retraso(fl, ahora)
            tipo = "VENCIDO_EN_DEVOLUCION" if h.estado == EstadoOperativo.EN_DEVOLUCION else "VENCIDO"
        elif h.tarde and h.entregado_en is not None:
            r, tipo = retraso(fl, h.entregado_en), "TARDE"
        else:
            continue
        multa = estimar_multa(cfg, r)
        yield VencimientoOut(
            envio_id=h.envio_id,
            guia_lucg=h.guia_lucg,
            guia=h.guia,
            estado_operativo=h.estado,
            tipo=tipo,
            llegada=h.llegada,
            fecha_limite=fl,
            entregado_en=h.entregado_en if tipo == "TARDE" else None,
            retraso_horas=round(r.total_seconds() / 3600, 2),
            dias_retraso=dias_iniciados(r),
            multa_estado=multa.estado,
            multa_monto=multa.monto,
            origen_novedad=None,
            municipio_codigo=h.municipio_codigo,
            marcas=h.marcas,
            por_devolver=False,
            lote_id=None,
            lote_numero=None,
        )


def _con_devolucion(s: Session, filas: list[VencimientoOut]) -> list[VencimientoOut]:
    """Las filas con la marca «por devolver» y su lote cerrado, leídos una vez para todas."""
    ids = [v.envio_id for v in filas]
    por_devolver, lotes = por_devolver_de(s, ids), lotes_de(s, ids)
    salida: list[VencimientoOut] = []
    for v in filas:
        lote = lotes.get(v.envio_id)
        salida.append(
            v.model_copy(
                update={
                    "por_devolver": v.envio_id in por_devolver,
                    "lote_id": None if lote is None else lote.id,
                    "lote_numero": None if lote is None else lote.numero,
                }
            )
        )
    return salida


class ConMulta(Protocol):
    """Una fila con su multa estimada (`VencimientoOut` o `FilaCorte`)."""

    @property
    def multa_estado(self) -> Literal["CALCULADA", "POR_CONFIRMAR"]: ...
    @property
    def multa_monto(self) -> Decimal | None: ...


def total_multa(cfg: ConfigMulta, filas: Iterable[ConMulta]) -> MultaOut:
    """Multa total de las filas, con la leyenda de D-06 de 1.3 si queda por confirmar."""
    total = sumar_montos(cfg, (EstimacionMulta(v.multa_estado, v.multa_monto) for v in filas))
    return MultaOut(
        estado=total.estado,
        tipo=cfg.tipo,
        total=total.monto,
        leyenda=LEYENDA_POR_CONFIRMAR if total.estado == "POR_CONFIRMAR" else None,
    )


def aviso_datos(
    s: Session,
    cuenta_id: uuid.UUID,
    *,
    ahora: datetime,
    desde: datetime | None = None,
    hasta: datetime | None = None,
) -> AvisoDatosOut:
    """Hasta dónde llegan los datos (D-01); con `desde`/`hasta`, la última entrega y la última importación de
    entregas se miden dentro de esa ventana (reporte de cierre del mes)."""
    fila = (
        s.execute(
            _AVISO,
            {
                "cuenta": cuenta_id,
                "entrega": TipoEvento.IMILE_ENTREGA.value,
                "clave_servidor": CLAVE_SERVIDOR,
                "desde": desde,
                "hasta": hasta,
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
    """Conteos de pendientes, vencidos, vencidos en devolución, tarde y sin plazo, y la multa total estimada.

    `fecha_desde`/`fecha_hasta` filtran solo los vencimientos (los tres grupos y su multa); los pendientes,
    sus rangos, los sin plazo y el riesgo de perdido nunca cambian con el filtro.
    """
    reglas = _reglas(s, cuenta_id)
    hechos = _hechos(s, cuenta_id)
    sin_plazo = int(s.execute(_SIN_PLAZO, {"cuenta": cuenta_id}).scalar_one())

    pendientes = _pendientes(hechos, ahora)
    por_rango: dict[str, int] = {etiqueta: 0 for etiqueta, _, _ in RANGOS}
    for p in pendientes:
        if p.rango is not None:
            por_rango[p.rango] += 1
    limite_riesgo = reglas.riesgo_perdido_dias
    riesgo = None
    if limite_riesgo is not None:
        riesgo = sum(
            1 for p in pendientes if p.dias_antiguedad is not None and p.dias_antiguedad >= limite_riesgo
        )

    filas = list(_vencimientos(hechos, reglas.multa, ahora, fecha_desde, fecha_hasta))
    por_tipo = Counter(v.tipo for v in filas)
    return ResumenOut(
        **aviso_datos(s, cuenta_id, ahora=ahora).model_dump(),
        pendientes=len(pendientes),
        pendientes_por_rango=por_rango,
        pendientes_sin_llegada=sum(1 for p in pendientes if p.rango is None),
        vencidos=por_tipo["VENCIDO"],
        vencidos_en_devolucion=por_tipo["VENCIDO_EN_DEVOLUCION"],
        entregados_tarde=por_tipo["TARDE"],
        sin_plazo=sin_plazo,
        multa=total_multa(reglas.multa, filas),
        riesgo_perdido=riesgo,
    )


def pendientes(
    s: Session,
    cuenta_id: uuid.UUID,
    *,
    ahora: datetime,
    rango: Rango | None = None,
    vencido: bool | None = None,
    posicion: int = 0,
    limite: int = 100,
) -> PaginaPendientesOut:
    """Página de pendientes ordenados por (llegada, envio_id), con filtros opcionales de rango y vencido."""
    filas = [
        p
        for p in _pendientes(_hechos(s, cuenta_id), ahora)
        if (rango is None or p.rango == rango) and (vencido is None or p.vencido == vencido)
    ]
    return PaginaPendientesOut(
        **aviso_datos(s, cuenta_id, ahora=ahora).model_dump(),
        total=len(filas),
        posicion=posicion,
        limite=limite,
        items=filas[posicion : posicion + limite],
    )


def _filtrados(
    s: Session,
    cuenta_id: uuid.UUID,
    *,
    ahora: datetime,
    tipo: TipoVencimiento | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    max_filas: int | None = None,
) -> tuple[list[VencimientoOut], MultaOut]:
    """Todos los vencimientos filtrados, sin los datos de la devolución, y su multa total."""
    reglas = _reglas(s, cuenta_id)
    filas: list[VencimientoOut] = []
    for v in _vencimientos(_hechos(s, cuenta_id), reglas.multa, ahora, fecha_desde, fecha_hasta):
        if tipo is not None and v.tipo != tipo:
            continue
        filas.append(v)
        if max_filas is not None and len(filas) > max_filas:
            raise ExportacionDemasiadoGrande
    return filas, total_multa(reglas.multa, filas)


def filas_vencimientos(
    s: Session,
    cuenta_id: uuid.UUID,
    *,
    ahora: datetime,
    tipo: TipoVencimiento | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    max_filas: int | None = None,
) -> tuple[list[VencimientoOut], MultaOut]:
    """Todos los vencimientos filtrados (sin paginar, para el .xlsx) y su multa total.

    Con `max_filas`, más filas que esas → ExportacionDemasiadoGrande en cuanto se pasa el tope.
    """
    filas, multa = _filtrados(
        s,
        cuenta_id,
        ahora=ahora,
        tipo=tipo,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        max_filas=max_filas,
    )
    return _con_devolucion(s, filas), multa


def vencimientos(
    s: Session,
    cuenta_id: uuid.UUID,
    *,
    ahora: datetime,
    tipo: TipoVencimiento | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    posicion: int = 0,
    limite: int = 100,
) -> PaginaVencimientosOut:
    """Página de vencimientos por (fecha_limite, envio_id); la multa es del conjunto filtrado."""
    filas, multa = _filtrados(
        s, cuenta_id, ahora=ahora, tipo=tipo, fecha_desde=fecha_desde, fecha_hasta=fecha_hasta
    )
    return PaginaVencimientosOut(
        **aviso_datos(s, cuenta_id, ahora=ahora).model_dump(),
        total=len(filas),
        posicion=posicion,
        limite=limite,
        multa=multa,
        items=_con_devolucion(s, filas[posicion : posicion + limite]),
    )


# --- reporte al corte de fin de mes (fase 1.5; D-07, D-08) -----------------------------------------------


@dataclass(frozen=True)
class FilaCorte:
    """Un vencido al corte (retraso hasta el corte, sin entrega) o un entregado tarde del mes."""

    envio_id: uuid.UUID
    guia: str | None
    guia_lucg: str
    municipio_codigo: str | None
    llegada: datetime | None
    fecha_limite: datetime
    entregado_en: datetime | None
    retraso_dias: int
    multa_estado: Literal["CALCULADA", "POR_CONFIRMAR"]
    multa_monto: Decimal | None


@dataclass(frozen=True)
class CorteImile:
    vencidos: list[FilaCorte]
    en_devolucion: list[FilaCorte]
    tarde: list[FilaCorte]
    pendientes: int
    config: ConfigMulta


def _fila_corte(
    h: _Hechos, fecha_limite: datetime, cfg: ConfigMulta, referencia: datetime, entregado_en: datetime | None
) -> FilaCorte:
    r = retraso(fecha_limite, referencia)
    multa = estimar_multa(cfg, r)
    return FilaCorte(
        envio_id=h.envio_id,
        guia=h.guia,
        guia_lucg=h.guia_lucg,
        municipio_codigo=h.municipio_codigo,
        llegada=h.llegada,
        fecha_limite=fecha_limite,
        entregado_en=entregado_en,
        retraso_dias=dias_iniciados(r),
        multa_estado=multa.estado,
        multa_monto=multa.monto,
    )


def al_corte(s: Session, cuenta_id: uuid.UUID, *, corte: datetime, periodo_desde: datetime) -> CorteImile:
    """Pendientes, vencidos, vencidos en devolución y tarde de un mes medidos AL CORTE, no con el estado
    actual (Pitfall 1).

    - Pendiente al corte: llegó hasta el corte y no había terminado (`_Hechos.fin`: la entrega o, sin ella, la
      salida) o terminó después. Lo de después del corte no entra: un vencido no lleva su entrega posterior.
    - Vencido al corte: pendiente al corte con `fecha_limite < corte`; retraso = corte - fecha_limite.
      Va en `en_devolucion` si al corte todos sus bultos ya estaban en un lote de devolución o siniestrados
      (`entrada_devolucion <= corte`); si no, en `vencidos` (D-16 de 4.1, ADR-035 §10).
    - Tarde del mes: entregado en [periodo_desde, corte] después de su fecha límite; retraso hasta la entrega.
    - Supuesto A1 (ADR-018, enmendado por ADR-035): los devueltos y siniestrados se fechan por la hora en que
      se resolvió el último bulto, así que uno que terminó después del corte sigue contando. Solo ANULADO se
      excluye por su estado actual.
    - La multa usa el contrato vigente en la fecha de Bogotá del corte (Pitfall 2).
    - Orden (fecha_limite, envio_id), como `_vencimientos`.
    """
    cfg = _reglas(s, cuenta_id, en=corte.astimezone(BOGOTA).date()).multa
    vencidos: list[FilaCorte] = []
    en_devolucion: list[FilaCorte] = []
    tarde: list[FilaCorte] = []
    pendientes = 0
    # Sin lo que terminó antes del mes (EF-4).
    hechos = _hechos(s, cuenta_id, entregado_desde=periodo_desde, con_salidas=True)
    for h in sorted(hechos, key=lambda h: (h.fecha_limite or corte, h.envio_id)):
        fl, entrega, fin, entrada = h.fecha_limite, h.entregado_en, h.fin, h.entrada_devolucion
        if h.llegada is not None and h.llegada <= corte and (fin is None or fin > corte):
            pendientes += 1
            if fl is not None and es_vencido(fl, corte):
                grupo = en_devolucion if entrada is not None and entrada <= corte else vencidos
                grupo.append(_fila_corte(h, fl, cfg, corte, None))
        elif fl is not None and entrega is not None and periodo_desde <= entrega <= corte and entrega > fl:
            tarde.append(_fila_corte(h, fl, cfg, entrega, entrega))
    return CorteImile(
        vencidos=vencidos, en_devolucion=en_devolucion, tarde=tarde, pendientes=pendientes, config=cfg
    )
