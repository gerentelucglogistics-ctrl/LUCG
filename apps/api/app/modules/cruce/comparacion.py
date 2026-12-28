"""Comparación de las tres fuentes de un día del cruce (ADR-038 §2, §3 y §8). Sin sesión ni reloj.

Aquí se decide qué es una diferencia. No decide el resultado del día (lo hace `avance.resultado_del_dia`,
cuando ya se sumó el reconteo): entrega las diferencias, los totales, la cobertura y si hubo operación.
"""

import uuid
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Any

from app.modules.cruce.tipos import (
    Concepto,
    Diferencia,
    FilaIlegible,
    SituacionCruce,
    TipoArchivoCruce,
    Valores,
    dia_de_ilegibles,
)
from app.modules.envios.estados import EstadoOperativo
from app.modules.envios.plazos import BOGOTA


@dataclass(frozen=True)
class ArchivoCargado:
    """Un original que se pudo leer. `primer_dia` y `ultimo_dia` son None si ninguna hora se leyó."""

    tipo: TipoArchivoCruce
    sha256: str
    cargado_en: datetime
    primer_dia: date | None
    ultimo_dia: date | None
    ilegibles: tuple[FilaIlegible, ...] = ()


@dataclass(frozen=True)
class ArchivosDelDia:
    """Lo que dicen los archivos de la cuenta. `llegadas` y `entregas` llevan la hora más temprana de cada
    guía entre todos los archivos; `hechos`, cuántos hechos son del día que se compara."""

    llegadas: Mapping[str, datetime]
    entregas: Mapping[str, datetime]
    archivos: tuple[ArchivoCargado, ...]
    hechos: int

    def pendiente(self, guia: str, dia: date) -> bool:
        """Al cierre de `dia`: llegó según los archivos y ninguno la da por entregada."""
        llegada, entrega = _dia(self.llegadas.get(guia)), _dia(self.entregas.get(guia))
        return llegada is not None and llegada <= dia and (entrega is None or entrega > dia)


@dataclass(frozen=True)
class EnvioPlataforma:
    """Un envío según la plataforma, visto desde el día que se compara.

    `llegada` es la de IMILE y `entrega`, la vigente; `estado`, el actual. `excluido`: al cierre estaba
    devuelto, siniestrado o anulado. Con `error` (historia ilegible) solo valen las horas de sus eventos:
    `llegada` y, en `entrega`, la de un evento de entrega de ese día.

    `entrega` es la menor entre la app y IMILE (ADR-032); `entrega_propia`, la hora de la app sin adelantar.
    """

    envio_id: uuid.UUID
    estado: EstadoOperativo | None
    llegada: datetime | None
    entrega: datetime | None
    con_hoja: bool
    pendiente: bool
    pendiente_anterior: bool
    excluido: bool
    error: str | None
    entrega_propia: datetime | None = None


@dataclass(frozen=True)
class EstadoPlataforma:
    """Por guía. `registros`: los eventos de operación de la cuenta ese día."""

    envios: Mapping[str, EnvioPlataforma]
    registros: int


@dataclass(frozen=True)
class Visto:
    envio_id: uuid.UUID | None
    hora: datetime


@dataclass(frozen=True)
class RegistrosPropios:
    """Lo que registraron bodega y repartidores ese día, por guía. `entregas`: las hechas en la app.
    `registros`: sus eventos de operación y las lecturas de conteo."""

    vistos: Mapping[str, Visto]
    entregas: Mapping[str, Visto]
    registros: int


class EstadoCobertura(StrEnum):
    CUBIERTO = "CUBIERTO"
    EN_ESPERA = "EN_ESPERA"


@dataclass(frozen=True)
class Cobertura:
    estado: EstadoCobertura
    faltan: tuple[TipoArchivoCruce, ...]


@dataclass(frozen=True)
class Total:
    """Una fila de «Comparación del día»; `propios` None = no aplica."""

    archivo: int
    plataforma: int
    propios: int | None
    diferencias: int


@dataclass(frozen=True)
class Comparacion:
    """`totales` trae LLEGADAS, ENTREGAS y PENDIENTES. `entregas_sin_hoja` nunca suma a diferencias (D-14)."""

    diferencias: tuple[Diferencia, ...]
    totales: dict[Concepto, Total]
    cobertura: Cobertura
    entregas_sin_hoja: int
    hubo_operacion: bool


def cobertura(
    dia: date, cierre: datetime, archivos: ArchivosDelDia, movido: Collection[TipoArchivoCruce]
) -> Cobertura:
    """¿Se puede comparar `dia`? Se responde por tipo de archivo (ADR-038 §3). `movido`: los tipos de los que
    bodega, la app o la plataforma vieron ese día algo que no está en ningún archivo."""
    faltan = []
    for tipo in TipoArchivoCruce:
        # Solo sirve el que se cargó después del cierre y tiene alguna hora legible.
        rangos = [
            (a.primer_dia, a.ultimo_dia)
            for a in archivos.archivos
            if a.tipo is tipo and a.cargado_en >= cierre and a.primer_dia and a.ultimo_dia
        ]
        if any(primero <= dia <= ultimo for primero, ultimo in rangos):
            continue
        if tipo not in movido and any(ultimo >= dia for _, ultimo in rangos):
            continue  # cubierto en cero
        faltan.append(tipo)
    estado = EstadoCobertura.EN_ESPERA if faltan else EstadoCobertura.CUBIERTO
    return Cobertura(estado, tuple(faltan))


def comparar(
    dia: date, archivos: ArchivosDelDia, plataforma: EstadoPlataforma, propios: RegistrosPropios
) -> Comparacion:
    """Las diferencias del día, ordenadas por guía, concepto y situación. Con cobertura incompleta no sale
    ninguna. Dos filas ilegibles de la misma guía son dos diferencias: las junta quien las guarda."""
    envios = plataforma.envios
    llegadas_archivo = {g for g, h in archivos.llegadas.items() if _dia(h) == dia}
    entregas_archivo = {g for g, h in archivos.entregas.items() if _dia(h) == dia}
    llegadas_plataforma = {g for g, e in envios.items() if _dia(e.llegada) == dia}
    entregas_plataforma = {g for g, e in envios.items() if _dia(e.entrega) == dia and e.error is None}
    # Una entrega de la app que una corrección deshizo ya no es entrega.
    en_la_app = {
        g
        for g in propios.entregas
        if (e := envios.get(g)) is None or e.entrega is not None or e.error is not None
    }

    movido = set()
    if (llegadas_plataforma | propios.vistos.keys()) - archivos.llegadas.keys():
        movido.add(TipoArchivoCruce.LLEGADA)
    if (entregas_plataforma | en_la_app) - archivos.entregas.keys():
        movido.add(TipoArchivoCruce.ENTREGAS)
    cierre = _cierre(dia)
    cubierto = cobertura(dia, cierre, archivos, movido)

    guias = sorted(
        llegadas_archivo | entregas_archivo | envios.keys() | propios.vistos.keys() | propios.entregas.keys()
    )
    diferencias: list[Diferencia] = []
    if cubierto.estado is EstadoCobertura.CUBIERTO:
        diferencias += _ilegibles(dia, archivos, envios)
        con_fila_ilegible = {d.guia for d in diferencias}
        for guia in guias:
            suyas = _de_la_guia(dia, guia, archivos, envios.get(guia), propios, guia in en_la_app)
            # El pendiente distinto sale solo si la guía no tiene ya otra diferencia.
            if guia in con_fila_ilegible:
                suyas = [d for d in suyas if d.concepto is not Concepto.PENDIENTES]
            diferencias += suyas
    diferencias.sort(key=_orden)

    def total(concepto: Concepto, archivo: int, en_plataforma: int, propio: int | None) -> Total:
        return Total(archivo, en_plataforma, propio, sum(d.concepto is concepto for d in diferencias))

    pendientes_archivo = sum(archivos.pendiente(g, dia) for g in archivos.llegadas)
    pendientes_plataforma = sum(e.pendiente for e in envios.values())
    totales = {
        Concepto.LLEGADAS: total(
            Concepto.LLEGADAS, len(llegadas_archivo), len(llegadas_plataforma), len(propios.vistos)
        ),
        Concepto.ENTREGAS: total(
            Concepto.ENTREGAS, len(entregas_archivo), len(entregas_plataforma), len(en_la_app)
        ),
        Concepto.PENDIENTES: total(Concepto.PENDIENTES, pendientes_archivo, pendientes_plataforma, None),
    }
    sin_hoja = sum(g in entregas_archivo and not envios[g].con_hoja for g in entregas_plataforma)
    operacion = archivos.hechos > 0 or plataforma.registros > 0 or propios.registros > 0
    return Comparacion(tuple(diferencias), totales, cubierto, sin_hoja, operacion)


def _de_la_guia(
    dia: date,
    guia: str,
    archivos: ArchivosDelDia,
    envio: EnvioPlataforma | None,
    propios: RegistrosPropios,
    en_la_app: bool,
) -> list[Diferencia]:
    llegada, entrega = archivos.llegadas.get(guia), archivos.entregas.get(guia)
    visto, de_la_app = propios.vistos.get(guia), propios.entregas.get(guia)
    referencia = envio or visto or de_la_app
    envio_id = None if referencia is None else referencia.envio_id

    def diferencia(
        concepto: Concepto,
        situacion: SituacionCruce,
        archivo: Valores = None,
        en_plataforma: Valores = None,
        propio: Valores = None,
    ) -> Diferencia:
        return Diferencia(guia, concepto, situacion, envio_id, archivo, en_plataforma, propio)

    if envio is not None and envio.error is not None:
        # El concepto es el primero que se estaba comparando: llegada, entrega o, si nada se movió,
        # pendientes. No se compara nada más de una historia que no se puede derivar.
        if dia in (_dia(llegada), _dia(envio.llegada)):
            concepto = Concepto.LLEGADAS
        elif dia in (_dia(entrega), _dia(envio.entrega)) or de_la_app is not None:
            concepto = Concepto.ENTREGAS
        else:
            concepto = Concepto.PENDIENTES
        hora = llegada if concepto is Concepto.LLEGADAS else entrega
        return [
            diferencia(
                concepto,
                SituacionCruce.HISTORIA_ILEGIBLE,
                _hora(hora) if _dia(hora) == dia else None,
                [{"error": envio.error}],
            )
        ]

    salida: list[Diferencia] = []
    # --- llegadas
    llegada_propia = None if visto is None else _hora(visto.hora)
    if llegada is None:
        if envio is not None and _dia(envio.llegada) == dia:
            salida.append(
                diferencia(
                    Concepto.LLEGADAS,
                    SituacionCruce.PLATAFORMA_SIN_ARCHIVO,
                    en_plataforma=_estado(envio, envio.llegada),
                    propio=llegada_propia,
                )
            )
        elif visto is not None:
            salida.append(
                diferencia(
                    Concepto.LLEGADAS,
                    SituacionCruce.VISTO_SIN_ARCHIVO,
                    en_plataforma=None if envio is None else _estado(envio, None),
                    propio=llegada_propia,
                )
            )
    elif _dia(llegada) == dia:
        if envio is None or envio.llegada is None:
            salida.append(
                diferencia(
                    Concepto.LLEGADAS,
                    SituacionCruce.ARCHIVO_SIN_PLATAFORMA,
                    _hora(llegada),
                    None if envio is None else _estado(envio, None),
                    llegada_propia,
                )
            )
        elif _dia(envio.llegada) != dia:
            salida.append(
                diferencia(
                    Concepto.LLEGADAS,
                    SituacionCruce.FECHA_DISTINTA,
                    _hora(llegada),
                    _estado(envio, envio.llegada),
                    llegada_propia,
                )
            )

    # --- entregas
    entrega_propia = None if de_la_app is None else _hora(de_la_app.hora)
    if entrega is None:
        if en_la_app:
            salida.append(
                diferencia(
                    Concepto.ENTREGAS,
                    SituacionCruce.APP_SIN_ARCHIVO,
                    en_plataforma=None if envio is None else _estado(envio, envio.entrega),
                    propio=entrega_propia,
                )
            )
        elif envio is not None and _dia(envio.entrega) == dia:
            salida.append(
                diferencia(
                    Concepto.ENTREGAS,
                    SituacionCruce.PLATAFORMA_SIN_ARCHIVO,
                    en_plataforma=_estado(envio, envio.entrega),
                )
            )
    elif _dia(entrega) == dia:
        if envio is None:
            situacion = SituacionCruce.ARCHIVO_SIN_PLATAFORMA
        elif envio.entrega is None:
            situacion = SituacionCruce.IMILE_ENTREGADA_PLATAFORMA_NO
        elif _dia(envio.entrega) != dia:
            situacion = SituacionCruce.FECHA_DISTINTA
        elif envio.entrega_propia is not None and envio.entrega_propia >= _cierre(dia):
            # La app la registró un día después y la plataforma ya la adelantó a la hora de IMILE. Una hora
            # anterior no es diferencia: un bulto se entregó en la app y otro lo cerró solo IMILE, ese día.
            situacion = SituacionCruce.FECHA_DISTINTA
            entrega_propia = _hora(envio.entrega_propia)
        else:
            situacion = None
        if situacion is not None:
            salida.append(
                diferencia(
                    Concepto.ENTREGAS,
                    situacion,
                    _hora(entrega),
                    None if envio is None else _estado(envio, envio.entrega),
                    entrega_propia,
                )
            )

    # --- pendientes: solo el primer día y solo si la guía no tiene ya otra diferencia
    if salida or envio is None or envio.excluido:
        return salida
    ayer = dia - timedelta(days=1)
    en_archivos = archivos.pendiente(guia, dia)
    fechas_distintas = (
        entrega is not None and envio.entrega is not None and _dia(entrega) != _dia(envio.entrega)
    )
    if (
        en_archivos != envio.pendiente
        and archivos.pendiente(guia, ayer) == envio.pendiente_anterior
        and not fechas_distintas
    ):
        salida.append(
            diferencia(
                Concepto.PENDIENTES,
                SituacionCruce.PENDIENTE_DISTINTO,
                [{"pendiente": en_archivos}],
                [{"pendiente": envio.pendiente, "estado": envio.estado}],
            )
        )
    return salida


def _ilegibles(
    dia: date, archivos: ArchivosDelDia, envios: Mapping[str, EnvioPlataforma]
) -> Iterable[Diferencia]:
    for a in archivos.archivos:
        if not a.ilegibles or dia_de_ilegibles(a.ultimo_dia, a.cargado_en) != dia:
            continue
        sha = a.sha256[:8]
        for f in a.ilegibles:
            envio = envios.get(f.guia) if f.guia else None
            yield Diferencia(
                f.guia or f"archivo {sha} fila {f.fila}",
                Concepto.ARCHIVO,
                SituacionCruce.FILA_ILEGIBLE,
                None if envio is None else envio.envio_id,
                [{"archivo": sha, "fila": f.fila, "motivo": f.motivo}],
                None,
                None,
            )


def _orden(d: Diferencia) -> tuple[str, str, str, str, int]:
    fila: dict[str, Any] = d.valor_archivo[0] if d.valor_archivo else {}
    return (d.guia, d.concepto, d.situacion, str(fila.get("archivo", "")), fila.get("fila", 0))


def _dia(hora: datetime | None) -> date | None:
    return None if hora is None else hora.astimezone(BOGOTA).date()


def _cierre(dia: date) -> datetime:
    return datetime.combine(dia + timedelta(days=1), time.min, BOGOTA)


def _hora(hora: datetime | None) -> Valores:
    return None if hora is None else [{"hora": hora.astimezone(BOGOTA).isoformat()}]


def _estado(envio: EnvioPlataforma, hora: datetime | None) -> Valores:
    """Estado actual del envío y, si la hay, la hora de lo que se compara. Nada del destinatario."""
    valor: dict[str, Any] = {"estado": envio.estado}
    if hora is not None:
        valor["hora"] = hora.astimezone(BOGOTA).isoformat()
    return [valor]
