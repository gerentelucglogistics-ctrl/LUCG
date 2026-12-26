"""Indicadores por repartidor, municipio y cuenta (R53; D-10 a D-13 de 4.3; ADR-037 §10).

Puro: recibe los envíos con sus pasos y los mapas de `lectura`. Cada fórmula cuenta en su día (recepción,
fecha límite o entrega) y las tres tablas salen de las mismas recepciones. Sin total, promedio, posición ni
color (D-13, PR-11): ningún otro módulo debe leer estos números.
"""

import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Final

from app.modules.conectores.imile.normalizacion import normalizar_texto
from app.modules.envios.estados import EstadoOperativo
from app.modules.envios.plazos import BOGOTA
from app.modules.operacion.lectura import EnvioIndicadores, Identidades
from app.modules.operacion.tramos import (
    ORIGEN_OTRO,
    Cierre,
    Entrega,
    Tramo,
    quien_lo_tenia,
    tramos_y_entregas,
)

#: Los orígenes del catálogo de causas, en el orden en que se muestran.
ORIGENES: Final = ("DESTINATARIO", "REMITENTE", "EXTERNO", "LUCG", ORIGEN_OTRO)
SIN_REPARTIDOR: Final = "Sin repartidor identificado"
SIN_MUNICIPIO: Final = "Sin municipio"


@dataclass(frozen=True)
class FilaIndicadores:
    """Cifras en bultos; cada porcentaje sale de su numerador y su divisor con `porcentaje`.

    `clave`: id del repartidor, código del municipio o id de la cuenta; None = sin identificar o sin
    municipio.
    """

    clave: uuid.UUID | str | None
    nombre: str
    recibidos: int
    envios_recibidos: int
    entregados_de_recibidos: int
    a_tiempo: int
    con_limite: int
    con_novedad: int
    origenes: Mapping[str, int]
    intentos: int
    pendientes_cierre: int
    entregados: int
    sin_hoja: int


@dataclass(frozen=True)
class ResultadoIndicadores:
    """Tres tablas en orden alfabético; solo sale quien tuvo algo en el rango."""

    por_repartidor: tuple[FilaIndicadores, ...]
    por_municipio: tuple[FilaIndicadores, ...]
    por_cuenta: tuple[FilaIndicadores, ...]


def porcentaje(numerador: int, divisor: int) -> Decimal | None:
    """Con un decimal; nunca 100 si falta algo ni 0 si hay algo. Divisor 0 → None."""
    if divisor == 0:
        return None
    if numerador in (0, divisor):
        return Decimal(100 if numerador else 0)
    exacto = (Decimal(100 * numerador) / divisor).quantize(Decimal("0.1"), ROUND_HALF_UP)
    return min(max(exacto, Decimal("0.1")), Decimal("99.9"))


@dataclass
class _Acumulado:
    cifras: Counter[str] = field(default_factory=Counter)
    origenes: Counter[str] = field(default_factory=Counter)
    envios: set[uuid.UUID] = field(default_factory=set)


type _Tabla = dict[uuid.UUID | str | None, _Acumulado]


@dataclass
class _Tablas:
    repartidor: _Tabla = field(default_factory=dict)
    municipio: _Tabla = field(default_factory=dict)
    cuenta: _Tabla = field(default_factory=dict)

    def filas_de(self, envio: EnvioIndicadores) -> tuple[_Acumulado, _Acumulado]:
        return (
            self.municipio.setdefault(envio.municipio_codigo, _Acumulado()),
            self.cuenta.setdefault(envio.cuenta_id, _Acumulado()),
        )

    def con_repartidor(self, envio: EnvioIndicadores, repartidor: uuid.UUID | None) -> tuple[_Acumulado, ...]:
        return (self.repartidor.setdefault(repartidor, _Acumulado()), *self.filas_de(envio))


def _recepciones(
    tablas: _Tablas,
    envio: EnvioIndicadores,
    tramos: Sequence[Tramo],
    desde: date,
    hasta: date,
    ahora: datetime,
) -> None:
    # La unidad es (bulto, repartidor, día): volver y salir el mismo día no es otra recepción (D-12).
    unidades: dict[tuple[uuid.UUID, uuid.UUID | None, date], list[Tramo]] = {}
    for t in tramos:
        if t.cierre is not Cierre.ANULADO and desde <= t.dia <= hasta:
            unidades.setdefault((t.bulto_id, t.repartidor_id, t.dia), []).append(t)

    for (_, repartidor, dia), de_unidad in unidades.items():
        fin_del_dia = datetime.combine(dia + timedelta(days=1), time.min, BOGOTA)
        cerrado = de_unidad[-1].cerrado_en
        origenes = frozenset().union(*(t.origenes for t in de_unidad))
        cifras = Counter(
            recibidos=1,
            entregados_de_recibidos=any(t.cierre is Cierre.ENTREGA for t in de_unidad),
            con_novedad=bool(origenes),
            intentos=sum(t.intentos for t in de_unidad),
            # Un día que no ha terminado no tiene cierre que contar.
            pendientes_cierre=fin_del_dia <= ahora and (cerrado is None or cerrado >= fin_del_dia),
        )
        # Un origen que no es del catálogo cuenta como OTRO: la novedad no desaparece.
        por_origen = {o if o in ORIGENES else ORIGEN_OTRO for o in origenes}
        for fila in tablas.con_repartidor(envio, repartidor):
            fila.cifras.update(cifras)
            fila.origenes.update(por_origen)
            fila.envios.add(envio.envio_id)


def _cumplimiento(
    tablas: _Tablas,
    envio: EnvioIndicadores,
    tramos: Sequence[Tramo],
    entregas: Mapping[uuid.UUID, Entrega],
    limite: datetime,
) -> None:
    for bulto in envio.pasos[-1].despues.bultos:
        if bulto.estado is None or bulto.estado is EstadoOperativo.ANULADO:
            continue
        entrega = entregas.get(bulto.id)
        a_tiempo = entrega is not None and entrega.hecho_en <= limite
        # A tiempo, quien entregó; sin hoja, el DA aunque sea tarde; si no, quien lo tenía en el límite.
        if entrega is not None and (a_tiempo or not entrega.con_hoja):
            filas = tablas.con_repartidor(envio, entrega.repartidor_id)
        elif (tramo := quien_lo_tenia(tramos, bulto.id, limite)) is not None:
            filas = tablas.con_repartidor(envio, tramo.repartidor_id)
        else:  # venció en bodega: no es de ningún repartidor
            filas = tablas.filas_de(envio)
        for fila in filas:
            fila.cifras.update(con_limite=1, a_tiempo=a_tiempo)


def _fila(clave: uuid.UUID | str | None, nombre: str, a: _Acumulado) -> FilaIndicadores:
    c = a.cifras
    return FilaIndicadores(
        clave=clave,
        nombre=nombre,
        recibidos=c["recibidos"],
        envios_recibidos=len(a.envios),
        entregados_de_recibidos=c["entregados_de_recibidos"],
        a_tiempo=c["a_tiempo"],
        con_limite=c["con_limite"],
        con_novedad=c["con_novedad"],
        origenes={o: a.origenes[o] for o in ORIGENES},
        intentos=c["intentos"],
        pendientes_cierre=c["pendientes_cierre"],
        entregados=c["entregados"],
        sin_hoja=c["sin_hoja"],
    )


def _ordenadas(tabla: _Tabla, nombre: Callable[[uuid.UUID | str | None], str]) -> tuple[FilaIndicadores, ...]:
    """Orden alfabético sin tildes ni mayúsculas, con lo que no tiene clave al final."""
    filas = [_fila(clave, nombre(clave), a) for clave, a in tabla.items()]
    return tuple(sorted(filas, key=lambda f: (f.clave is None, normalizar_texto(f.nombre), str(f.clave))))


def calcular(
    envios: Iterable[EnvioIndicadores],
    identidades: Identidades,
    *,
    desde: date,
    hasta: date,
    ahora: datetime,
) -> ResultadoIndicadores:
    """Las tres tablas del rango (días de Bogotá, con los dos extremos). `envios` se recorre una sola vez."""
    tablas = _Tablas()
    for envio in envios:
        if not envio.pasos:
            continue
        tramos, entregas = tramos_y_entregas(envio, identidades)
        _recepciones(tablas, envio, tramos, desde, hasta, ahora)

        for e in entregas:
            if desde <= e.hecho_en.astimezone(BOGOTA).date() <= hasta:
                for fila in tablas.con_repartidor(envio, e.repartidor_id):
                    fila.cifras.update(entregados=1, sin_hoja=not e.con_hoja)

        limite = envio.fecha_limite
        if limite is not None and limite < ahora and desde <= limite.astimezone(BOGOTA).date() <= hasta:
            _cumplimiento(tablas, envio, tramos, {e.bulto_id: e for e in entregas}, limite)

    def de_id(nombres: Mapping[uuid.UUID, str], clave: uuid.UUID | str | None) -> str:
        return nombres.get(clave, SIN_REPARTIDOR) if isinstance(clave, uuid.UUID) else SIN_REPARTIDOR

    return ResultadoIndicadores(
        por_repartidor=_ordenadas(tablas.repartidor, lambda k: de_id(identidades.repartidores, k)),
        por_municipio=_ordenadas(
            tablas.municipio,
            lambda k: SIN_MUNICIPIO if k is None else identidades.municipios.get(str(k), str(k)),
        ),
        por_cuenta=_ordenadas(
            tablas.cuenta,
            lambda k: identidades.cuentas.get(k, str(k)) if isinstance(k, uuid.UUID) else str(k),
        ),
    )
