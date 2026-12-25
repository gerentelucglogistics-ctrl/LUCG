"""De los pasos de un envío a los movimientos del reporte diario (D-01, D-03, D-09 de 4.2, ADR-036 §3).

Puro: sin base ni reloj. Entra lo que no es conflicto, ocurrió hasta el cierre del día cubierto, se registró
desde el inicio del tramo activo y no está informado. Una CORRECCION que deshace un movimiento informado sale
como «Corrección»; si no se había informado, no sale ninguno de los dos. Los pasos internos no salen.
"""

import uuid
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime
from types import MappingProxyType

from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.pasos import Paso
from app.modules.envios.plazos import BOGOTA
from app.modules.reportes.contenido import NOMBRE_MOVIMIENTO, CodigoMovimiento, FilaMovimiento

_M = CodigoMovimiento
#: Eventos que dejan movimiento (la entrega se nombra después como completa o parcial). IMILE_ENTREGA solo si
#: mueve el estado; la CORRECCION a ENTREGADO, aparte.
CLASE_DE_EVENTO: Mapping[TipoEvento, CodigoMovimiento] = MappingProxyType(
    {
        TipoEvento.RECEPCION_ESCANEO: _M.RECIBIDO,
        TipoEvento.IMILE_LLEGADA: _M.RECIBIDO,
        TipoEvento.INTENTO_EXITOSO: _M.ENTREGADO,
        TipoEvento.INTENTO_PARCIAL: _M.ENTREGADO,
        TipoEvento.IMILE_ENTREGA: _M.ENTREGADO,
        TipoEvento.INTENTO_FALLIDO: _M.NOVEDAD,
        TipoEvento.REPROGRAMADO: _M.REPROGRAMADO,
        TipoEvento.FALTANTE: _M.FALTANTE,
        TipoEvento.LOTE_DEVOLUCION: _M.EN_DEVOLUCION,
        TipoEvento.DEVUELTO: _M.DEVUELTO,
        TipoEvento.ENTREGA_TRANSPORTADOR_TERCERO: _M.ENTREGADO_TERCERO,
        TipoEvento.SINIESTRO: _M.SINIESTRADO,
        TipoEvento.ANULADO: _M.ANULADO,
    }
)
#: Marcar o quitar el daño no mueve el bulto: sigue recibido y su «Recibido» se puede deshacer después.
_RECIBIDO = frozenset({EstadoOperativo.RECIBIDO_BODEGA, EstadoOperativo.CON_DIFERENCIA_RECEPCION})


@dataclass(frozen=True)
class Movimiento:
    """Una fila de la hoja «Movimientos» de un envío. `eventos`: los que quedan informados con ella.

    `causa_codigo` solo en NOVEDAD (el del catálogo, nunca texto libre); `corregido` solo en CORRECCION.
    """

    codigo: CodigoMovimiento
    hecho_en: datetime
    registrado_en: datetime
    registrada_despues: bool
    bultos: int
    eventos: tuple[uuid.UUID, ...]
    causa_codigo: str | None = None
    intento: int | None = None
    corregido: CodigoMovimiento | None = None


@dataclass(frozen=True)
class TotalesMovimientos:
    recibidos: int
    entregados: int
    con_novedad: int
    devueltos: int


def texto_correccion(corregido: CodigoMovimiento) -> str:
    return f"Se corrigió: {NOMBRE_MOVIMIENTO[corregido]}"


def _dia(hora: datetime) -> date:
    return hora.astimezone(BOGOTA).date()


def _clave(clase: CodigoMovimiento, p: Paso) -> tuple[CodigoMovimiento, datetime | date]:
    """Una acción deja un evento por bulto con la misma hora. Del recibo de un DEVUELTO solo hay fecha."""
    return clase, _dia(p.hecho_en) if clase is _M.DEVUELTO else p.hecho_en


def _es_correccion_a_entregado(p: Paso) -> bool:
    return p.evento.payload.get("estado_destino") == EstadoOperativo.ENTREGADO.value


def movimientos_nuevos(
    pasos: tuple[Paso, ...],
    *,
    inicio_tramo: datetime,
    inicio_dia: datetime,
    cierre: datetime,
    informados: Collection[uuid.UUID],
) -> list[Movimiento]:
    """Los movimientos de un envío que este reporte debe informar, por hora del hecho.

    `pasos`: los registrados hasta la foto del reporte, en orden (hora_servidor, id). Una CORRECCION con hecho
    posterior al cierre no deshace nada en este reporte y queda sin informar para el siguiente.
    """
    grupos: dict[tuple[CodigoMovimiento, datetime | date], list[tuple[Paso, uuid.UUID]]] = {}
    # Los movimientos que dejaron el estado actual de cada bulto: lo que una CORRECCION deshace.
    origen: dict[uuid.UUID, tuple[CodigoMovimiento, list[Paso]]] = {}
    deshechos: set[tuple[uuid.UUID, uuid.UUID]] = set()  # (evento, bulto)
    sin_entrega: set[uuid.UUID] = set()  # bultos con la entrega deshecha y sin otra
    correcciones: dict[tuple[CodigoMovimiento, datetime], list[tuple[Paso, uuid.UUID]]] = {}

    for p in pasos:
        if p.conflicto:
            continue
        antes = {b.id: b.estado for b in p.antes.bultos}
        cambiados = {
            b.id
            for b in p.despues.bultos
            if b.estado != antes[b.id] and not {b.estado, antes[b.id]} <= _RECIBIDO
        }
        if p.hecho_en > cierre:
            for bulto in cambiados:
                origen.pop(bulto, None)
            continue

        clase = CLASE_DE_EVENTO.get(p.evento.tipo)
        if p.evento.tipo is TipoEvento.CORRECCION:
            if _es_correccion_a_entregado(p):
                clase = _M.ENTREGADO
            else:
                for bulto in p.afectados:
                    if bulto not in cambiados or (previo := origen.pop(bulto, None)) is None:
                        continue
                    deshecha, previos = previo
                    if deshecha is _M.ENTREGADO:
                        sin_entrega.add(bulto)
                        if previos[-1].despues.estado is not EstadoOperativo.ENTREGADO:
                            deshecha = _M.ENTREGADO_PARCIAL
                    deshechos.update((q.evento.id, bulto) for q in previos)
                    if any(q.evento.id in informados for q in previos):
                        correcciones.setdefault((deshecha, p.hecho_en), []).append((p, bulto))
                continue

        # Una entrega que no mueve el estado (IMILE que confirma la propia) no es un movimiento.
        bultos = [b for b in p.afectados if clase is not _M.ENTREGADO or b in cambiados]
        for bulto in bultos:
            if clase is None:
                if bulto in cambiados:
                    origen.pop(bulto, None)
                continue
            grupos.setdefault(_clave(clase, p), []).append((p, bulto))
            if clase is _M.ENTREGADO:
                sin_entrega.discard(bulto)
            if bulto in cambiados:
                origen[bulto] = (clase, [p])
            elif bulto in origen and origen[bulto][0] is clase:
                origen[bulto][1].append(p)

    def nuevos(filas: Iterable[tuple[Paso, uuid.UUID]]) -> list[tuple[Paso, uuid.UUID]]:
        return [
            (p, b)
            for p, b in filas
            if p.evento.hora_servidor >= inicio_tramo
            and p.evento.id not in informados
            and (p.evento.id, b) not in deshechos
        ]

    def movimiento(codigo: CodigoMovimiento, filas: list[tuple[Paso, uuid.UUID]]) -> Movimiento:
        hecho_en = max(p.hecho_en for p, _ in filas)
        return Movimiento(
            codigo=codigo,
            hecho_en=hecho_en,
            registrado_en=max(p.evento.hora_servidor for p, _ in filas),
            registrada_despues=hecho_en < inicio_dia,
            bultos=len({b for _, b in filas}),
            eventos=tuple(dict.fromkeys(p.evento.id for p, _ in filas)),
        )

    salida: list[Movimiento] = []
    for (clase, _), filas in grupos.items():
        if not (vigentes := nuevos(filas)):
            continue
        codigo = clase
        # El nombre sale del estado tras el último evento del grupo, también del ya informado.
        if clase is _M.ENTREGADO and (
            sin_entrega or filas[-1][0].despues.estado != EstadoOperativo.ENTREGADO
        ):
            codigo = _M.ENTREGADO_PARCIAL
        fila = movimiento(codigo, vigentes)
        if clase is _M.NOVEDAD:
            fila = replace(
                fila,
                causa_codigo=vigentes[-1][0].evento.payload.get("causa"),
                intento=_intento(pasos, _dia(fila.hecho_en)),
            )
        salida.append(fila)
    for (deshecha, _), filas in correcciones.items():
        if vigentes := nuevos(filas):
            salida.append(replace(movimiento(_M.CORRECCION, vigentes), corregido=deshecha))
    return sorted(salida, key=lambda m: (m.hecho_en, m.registrado_en, m.codigo))


def confirmaciones_sin_fila(
    pasos: tuple[Paso, ...],
    *,
    inicio_tramo: datetime,
    cierre: datetime,
    informados: Collection[uuid.UUID],
) -> list[uuid.UUID]:
    """Las entregas de IMILE que no cambiaron ningún bulto: confirman la propia (ADR-032) y no dejan fila.

    La emisión las anota como informadas para no volver a leer ese envío cada día. Una CORRECCION deshace la
    entrega propia, no su confirmación, así que anotarlas no crea ni quita movimientos. Lo deshecho antes de
    informarse no sale aquí: anotado, su CORRECCION daría una «Corrección» falsa.
    """
    return [
        p.evento.id
        for p in pasos
        if p.evento.tipo is TipoEvento.IMILE_ENTREGA
        and not p.conflicto
        and p.hecho_en <= cierre
        and p.evento.hora_servidor >= inicio_tramo
        and p.evento.id not in informados
        and [b.estado for b in p.antes.bultos] == [b.estado for b in p.despues.bultos]
    ]


def _intento(pasos: tuple[Paso, ...], dia: date) -> int:
    """Un intento por día de Bogotá, como `envios.intentos.politica` (D-05 de 3.4)."""
    return len(
        {
            _dia(p.hecho_en)
            for p in pasos
            if p.evento.tipo is TipoEvento.INTENTO_FALLIDO
            and p.evento.actor_tipo is ActorTipo.USUARIO
            and not p.conflicto
            and _dia(p.hecho_en) <= dia
        }
    )


def totales_de_movimientos(filas: Iterable[FilaMovimiento]) -> TotalesMovimientos:
    """Envíos distintos por clase (D-01). «Entregados» no incluye parciales ni lo dado a un tercero; una
    «Corrección» no suma ni resta."""
    envios: dict[CodigoMovimiento, set[uuid.UUID]] = {}
    for f in filas:
        envios.setdefault(f.movimiento, set()).add(f.envio_id)

    def contar(codigo: CodigoMovimiento) -> int:
        return len(envios.get(codigo, ()))

    return TotalesMovimientos(
        recibidos=contar(_M.RECIBIDO),
        entregados=contar(_M.ENTREGADO),
        con_novedad=contar(_M.NOVEDAD),
        devueltos=contar(_M.DEVUELTO),
    )
