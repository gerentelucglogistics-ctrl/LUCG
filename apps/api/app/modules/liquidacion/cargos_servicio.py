"""Generación idempotente de cargos de pago por entrega (fase 1.4; D-01..D-04, D-09, D-10, D-13, D-17).

ADR-006: este módulo no lee las tablas de envíos con SQL propio: las entregas salen de `envios.consulta` y los
eventos se escriben solo por `envios.cargos` (regla 3). Nunca registra reversos: el job no puede
registrar una CORRECCION (es de un usuario); lo inconsistente se cuenta y se avisa, no se corrige (Pitfall 1).

Un mismo servicio sirve al job, al CLI y a la reconciliación. Genera solo lo que falta: el id del cargo es
determinista (`calculo.id_cargo`), así que repetirlo no duplica. Nunca confirma una equivalencia (D-13).
"""

import uuid
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Protocol

import sentry_sdk
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import fijar_contexto
from app.modules.envios.cargos import registrar_cargo_generado
from app.modules.envios.consulta import EntregaParaCargo, cuentas_con_entregas_imile, entregas_para_cargos
from app.modules.liquidacion import calculo
from app.modules.liquidacion.calculo import Candidato, Tarifa

CONCEPTO_PAGO = "PAGO_ENTREGA"
ENTREGADO = "ENTREGADO"

# REEMPLAZADA: entrega de un envío con otra entrega sin conflicto posterior; se paga una vez por envío y
# la que cuenta es la última (ADR-016 § Enmienda).
Clase = Literal[
    "CON_CARGO", "REEMPLAZADA", "NO_ENTREGADO", "PENDIENTE", "NO_LIQUIDABLE", "SIN_TARIFA", "POR_GENERAR"
]

_BLOQUEO_PERIODOS = text("select pg_advisory_xact_lock_shared(hashtextextended(:k, 0))").bindparams(
    k=calculo.CLAVE_BLOQUEO_PERIODOS
)
_BLOQUEO_TARIFAS = text("select pg_advisory_xact_lock_shared(hashtextextended(:k, 0))").bindparams(
    k=calculo.CLAVE_BLOQUEO_TARIFAS
)
_BLOQUEO_TARIFAS_EXCLUSIVO = text("select pg_advisory_xact_lock(hashtextextended(:k, 0))").bindparams(
    k=calculo.CLAVE_BLOQUEO_TARIFAS
)
_BLOQUEO_CARGOS = text("select pg_advisory_xact_lock(hashtextextended(:k, 0))")
_CERRADOS = text("select periodo from app.periodos_liquidacion where estado = 'CERRADO'")
_ASEGURAR_PERIODO = text(
    "insert into app.periodos_liquidacion (periodo) values (:p) on conflict (periodo) do nothing"
)
_EQUIVALENCIAS = text(
    "select id, nombre_externo_normalizado as da, repartidor_id, confirmado,"
    " sugerido_repartidor_id as sugerido, distancia from app.equivalencias_repartidor where cuenta_id = :c"
)
_INSERTAR_EQUIVALENCIA = text(
    "insert into app.equivalencias_repartidor (cuenta_id, nombre_externo_normalizado, sugerido_repartidor_id,"
    " distancia) values (:c, :da, :sugerido, :distancia) on conflict (cuenta_id, nombre_externo_normalizado)"
    " do nothing"
)
_REFRESCAR_SUGERENCIA = text(
    "update app.equivalencias_repartidor set sugerido_repartidor_id = :sugerido, distancia = :distancia"
    " where id = :id and not confirmado"
)
_REPARTIDORES_ACTIVOS = text(
    "select id, nombre_normalizado from app.repartidores where activo and nombre_normalizado is not null"
)
_TARIFAS = text(
    "select id, repartidor_id, valor, vigente_desde, vigente_hasta, municipio_codigo"
    " from app.tarifas_repartidor where repartidor_id = any(cast(:ids as uuid[]))"
)
# Cargo activo: cantidad 1 y sin reverso que lo revierta; los filtros opcionales son null-safe.
_ACTIVOS = text(
    "select c.id, c.cuenta_id, c.envio_id, c.evento_entrega_id, c.concepto, c.repartidor_id, c.tarifa_id,"
    " c.valor_unitario, c.hora_entrega, c.fecha_entrega, c.semana_iso, c.municipio_codigo, c.periodo_entrega,"
    " c.periodo, c.version from app.cargos c where (cast(:c as uuid) is null or c.cuenta_id = :c)"
    " and c.cantidad = 1"
    " and not exists (select 1 from app.cargos r where r.revierte_cargo_id = c.id)"
    " and (cast(:ids as uuid[]) is null or c.evento_entrega_id = any(cast(:ids as uuid[])))"
    " and (cast(:rep as uuid) is null or c.repartidor_id = :rep)"
    " and (cast(:tar as uuid) is null or c.tarifa_id = :tar)"
)
_VERSION = text(
    "select 1 + count(*) from app.cargos r join app.cargos c on c.id = r.revierte_cargo_id"
    " where c.evento_entrega_id = :e and c.concepto = :k and r.cantidad = -1"
)
_INSERTAR_CARGO = text(
    "insert into app.cargos (id, cuenta_id, envio_id, evento_entrega_id, concepto, repartidor_id, tarifa_id,"
    " cantidad, valor_unitario, valor, hora_entrega, fecha_entrega, semana_iso, municipio_codigo,"
    " periodo_entrega, periodo, version, revierte_cargo_id, motivo)"
    " values (:id, :cuenta, :envio, :evento, :concepto, :rep, :tar, :cantidad, :unitario, :valor, :hora,"
    " :fecha, :semana, :municipio, :periodo_entrega, :periodo, :version, :revierte, :motivo)"
)


@dataclass(frozen=True)
class ResultadoGeneracion:
    cuenta_id: uuid.UUID
    generados: int
    sin_tarifa: int
    no_liquidables: int
    pendientes: int
    inconsistentes: int
    das_nuevos: int


@dataclass(frozen=True)
class EntregaClasificada:
    entrega: EntregaParaCargo
    clase: Clase
    repartidor_id: uuid.UUID | None
    periodo_entrega: str


@dataclass(frozen=True)
class Clasificacion:
    """Una clase por entrega de la cuenta más los cargos activos que ya no concuerdan."""

    items: list[EntregaClasificada]
    inconsistentes: int


@dataclass(frozen=True)
class CargoActivo:
    id: uuid.UUID
    cuenta_id: uuid.UUID
    envio_id: uuid.UUID
    evento_entrega_id: uuid.UUID
    concepto: str
    repartidor_id: uuid.UUID | None
    tarifa_id: uuid.UUID | None
    valor_unitario: Decimal
    hora_entrega: datetime
    fecha_entrega: date
    semana_iso: str
    municipio_codigo: str | None
    periodo_entrega: str
    periodo: str
    version: int


@dataclass(frozen=True)
class _Equivalencia:
    id: uuid.UUID
    confirmado: bool
    repartidor_id: uuid.UUID | None
    sugerido: uuid.UUID | None
    distancia: int | None


class Equivalencia(Protocol):
    @property
    def confirmado(self) -> bool: ...
    @property
    def repartidor_id(self) -> uuid.UUID | None: ...


def repartidor_de(eq: Equivalencia | None) -> uuid.UUID | Literal["PENDIENTE", "NO_LIQUIDABLE"]:
    """A quién se paga una entrega según la equivalencia de su DA: sin DA, sin equivalencia o sin confirmar es
    PENDIENTE (Pitfall 4 de 1.5); confirmada sin repartidor, NO_LIQUIDABLE; si no, el repartidor (D-13).

    La misma regla clasifica la liquidación y el reporte de cierre IMILE."""
    if eq is None or not eq.confirmado:
        return "PENDIENTE"
    return "NO_LIQUIDABLE" if eq.repartidor_id is None else eq.repartidor_id


# --- bloqueos y periodos -------------------------------------------------------------------------------


def tomar_bloqueos(s: Session, cuenta_id: uuid.UUID) -> None:
    """Periodos y tarifas compartidos y luego la cuenta exclusiva, siempre en ese orden y antes de leer las
    tarifas: un cambio de tarifa no puede colarse entre la lectura y los cargos que salen de ella."""
    s.execute(_BLOQUEO_PERIODOS)
    s.execute(_BLOQUEO_TARIFAS)
    s.execute(_BLOQUEO_CARGOS, {"k": f"cargos:{cuenta_id}"})


def bloquear_tarifas(s: Session) -> None:
    """Para cambiar tarifas: periodos compartido y tarifas exclusivo, antes de cualquier fila. Espera a los
    generadores y reversos en curso de TODAS las cuentas (una tarifa es del repartidor, no de una cuenta)."""
    s.execute(_BLOQUEO_PERIODOS)
    s.execute(_BLOQUEO_TARIFAS_EXCLUSIVO)


def periodos_cerrados(s: Session) -> frozenset[str]:
    return frozenset(s.execute(_CERRADOS).scalars())


def asegurar_periodo(s: Session, periodo: str) -> None:
    s.execute(_ASEGURAR_PERIODO, {"p": periodo})


# --- cargos --------------------------------------------------------------------------------------------


def _cargo_activo(f: Any) -> CargoActivo:
    return CargoActivo(**dict(f))


def _activos(
    s: Session,
    cuenta_id: uuid.UUID | None,
    evento_ids: Collection[uuid.UUID] | None,
    repartidor_id: uuid.UUID | None,
    tarifa_id: uuid.UUID | None,
) -> list[CargoActivo]:
    ids = None if evento_ids is None else list(evento_ids)
    filas = s.execute(
        _ACTIVOS, {"c": cuenta_id, "ids": ids, "rep": repartidor_id, "tar": tarifa_id}
    ).mappings()
    return [_cargo_activo(f) for f in filas]


def cargos_activos(
    s: Session,
    cuenta_id: uuid.UUID,
    *,
    evento_ids: Collection[uuid.UUID] | None = None,
    repartidor_id: uuid.UUID | None = None,
    tarifa_id: uuid.UUID | None = None,
) -> list[CargoActivo]:
    """Cargos de la cuenta con cantidad 1 que ningún reverso revierte, con filtros opcionales."""
    return _activos(s, cuenta_id, evento_ids, repartidor_id, tarifa_id)


def cargos_activos_del_repartidor_en_todas_las_cuentas(
    s: Session, repartidor_id: uuid.UUID
) -> list[CargoActivo]:
    """Cargos activos del repartidor en TODAS las cuentas: una tarifa es del repartidor, no de una cuenta."""
    return _activos(s, None, None, repartidor_id, None)


def version_siguiente(s: Session, evento_entrega_id: uuid.UUID) -> int:
    """1 + reversos previos de los cargos de esa entrega y concepto."""
    return int(s.execute(_VERSION, {"e": evento_entrega_id, "k": CONCEPTO_PAGO}).scalar_one())


def insertar_fila_cargo(
    s: Session,
    *,
    id: uuid.UUID,
    entrega: EntregaParaCargo,
    repartidor_id: uuid.UUID | None,
    tarifa_id: uuid.UUID | None,
    cantidad: int,
    valor_unitario: Decimal,
    periodo: str,
    version: int,
    revierte_cargo_id: uuid.UUID | None = None,
    motivo: str | None = None,
) -> None:
    """Fila de app.cargos de un evento ya registrado por envios.cargos (misma transacción)."""
    fecha = calculo.fecha_bogota(entrega.hora)
    s.execute(
        _INSERTAR_CARGO,
        {
            "id": id,
            "cuenta": entrega.cuenta_id,
            "envio": entrega.envio_id,
            "evento": entrega.evento_id,
            "concepto": CONCEPTO_PAGO,
            "rep": repartidor_id,
            "tar": tarifa_id,
            "cantidad": cantidad,
            "unitario": valor_unitario,
            "valor": cantidad * valor_unitario,
            "hora": entrega.hora,
            "fecha": fecha,
            "semana": calculo.semana_iso(fecha),
            "municipio": entrega.municipio_codigo,
            "periodo_entrega": calculo.periodo_de(fecha),
            "periodo": periodo,
            "version": version,
            "revierte": revierte_cargo_id,
            "motivo": motivo,
        },
    )


def _monto(valor: Decimal) -> str:
    return f"{valor:.2f}"


def crear_cargo(
    s: Session,
    entrega: EntregaParaCargo,
    repartidor_id: uuid.UUID,
    tarifa: Tarifa,
    cerrados: Collection[str],
) -> uuid.UUID:
    """CARGO_GENERADO más su fila de app.cargos, en la transacción en curso."""
    fecha = calculo.fecha_bogota(entrega.hora)
    periodo_entrega = calculo.periodo_de(fecha)
    periodo = calculo.periodo_destino(periodo_entrega, cerrados)
    asegurar_periodo(s, periodo)
    version = version_siguiente(s, entrega.evento_id)
    cargo_id = calculo.id_cargo(entrega.evento_id, CONCEPTO_PAGO, version)
    payload = {
        "concepto": CONCEPTO_PAGO,
        "repartidor_id": str(repartidor_id),
        "tarifa_id": str(tarifa.id),
        "evento_entrega_id": str(entrega.evento_id),
        "valor_unitario": _monto(tarifa.valor),
        "cantidad": 1,
        "valor": _monto(tarifa.valor),
        "fecha_entrega": fecha.isoformat(),
        "semana_iso": calculo.semana_iso(fecha),
        "periodo": periodo,
        "periodo_entrega": periodo_entrega,
        "version": version,
    }
    registrar_cargo_generado(s, cargo_id=cargo_id, envio_id=entrega.envio_id, payload=payload)
    insertar_fila_cargo(
        s,
        id=cargo_id,
        entrega=entrega,
        repartidor_id=repartidor_id,
        tarifa_id=tarifa.id,
        cantidad=1,
        valor_unitario=tarifa.valor,
        periodo=periodo,
        version=version,
    )
    return cargo_id


# --- lectura del estado de la cuenta ------------------------------------------------------------------


def _equivalencias(s: Session, cuenta_id: uuid.UUID) -> dict[str, _Equivalencia]:
    filas = s.execute(_EQUIVALENCIAS, {"c": cuenta_id}).mappings()
    return {
        f["da"]: _Equivalencia(f["id"], f["confirmado"], f["repartidor_id"], f["sugerido"], f["distancia"])
        for f in filas
    }


def _tarifas(s: Session, repartidores: Iterable[uuid.UUID | None]) -> list[Tarifa]:
    ids = sorted({r for r in repartidores if r is not None}, key=lambda r: r.int)
    if not ids:
        return []
    filas = s.execute(_TARIFAS, {"ids": ids}).mappings()
    return [Tarifa(**dict(f)) for f in filas]


def _clasificar(
    entregas: Sequence[EntregaParaCargo],
    equivalencias: dict[str, _Equivalencia],
    activos: dict[uuid.UUID, CargoActivo],
    tarifas: Sequence[Tarifa],
) -> list[tuple[EntregaClasificada, Tarifa | None]]:
    salida: list[tuple[EntregaClasificada, Tarifa | None]] = []
    pagados = {c.envio_id for c in activos.values()}
    for e in entregas:
        fecha = calculo.fecha_bogota(e.hora)
        periodo = calculo.periodo_de(fecha)
        destino = repartidor_de(equivalencias.get(e.da_normalizado) if e.da_normalizado else None)
        repartidor = None if isinstance(destino, str) else destino
        tarifa: Tarifa | None = None
        clase: Clase
        if e.evento_id in activos or e.envio_id in pagados:
            clase = "CON_CARGO"
        elif not e.ultima:
            clase = "REEMPLAZADA"
        elif e.estado_operativo != ENTREGADO:
            clase = "NO_ENTREGADO"
        elif isinstance(destino, str):
            clase = destino
        else:
            tarifa = calculo.tarifa_vigente(tarifas, destino, fecha, e.municipio_codigo)
            clase = "POR_GENERAR" if tarifa is not None else "SIN_TARIFA"
        salida.append((EntregaClasificada(e, clase, repartidor, periodo), tarifa))
    return salida


def _estado_de_cuenta(
    s: Session, cuenta_id: uuid.UUID
) -> tuple[dict[str, _Equivalencia], dict[uuid.UUID, CargoActivo], list[Tarifa]]:
    equivalencias = _equivalencias(s, cuenta_id)
    activos = {c.evento_entrega_id: c for c in cargos_activos(s, cuenta_id)}
    repartidores = [e.repartidor_id for e in equivalencias.values()] + [
        c.repartidor_id for c in activos.values()
    ]
    return equivalencias, activos, _tarifas(s, repartidores)


def clasificar_entregas(s: Session, cuenta_id: uuid.UUID) -> Clasificacion:
    """Una sola clase por entrega, en este orden: CON_CARGO (ella u otra entrega de su envío tiene cargo
    activo), REEMPLAZADA, NO_ENTREGADO, PENDIENTE, NO_LIQUIDABLE, SIN_TARIFA, POR_GENERAR; y los
    inconsistentes con el mismo cálculo del generador (solo informativo)."""
    equivalencias, activos, tarifas = _estado_de_cuenta(s, cuenta_id)
    entregas = entregas_para_cargos(s, cuenta_id)
    return Clasificacion(
        items=[c for c, _ in _clasificar(entregas, equivalencias, activos, tarifas)],
        inconsistentes=_inconsistentes(entregas, equivalencias, activos, tarifas),
    )


# --- equivalencias pendientes (D-13) ------------------------------------------------------------------


def _registrar_pendientes(s: Session, cuenta_id: uuid.UUID, entregas: Sequence[EntregaParaCargo]) -> int:
    """Crea las equivalencias PENDIENTE de los DA nuevos y refresca la sugerencia de las no confirmadas.

    Nunca confirma. Candidatos: repartidores activos y DA ya confirmados con repartidor.
    Devuelve cuántos DA eran nuevos.
    """
    equivalencias = _equivalencias(s, cuenta_id)
    das = sorted({e.da_normalizado for e in entregas if e.da_normalizado})
    candidatos = [
        Candidato(uuid.UUID(str(f["id"])), f["nombre_normalizado"])
        for f in s.execute(_REPARTIDORES_ACTIVOS).mappings()
    ]
    candidatos += [
        Candidato(eq.repartidor_id, da)
        for da, eq in equivalencias.items()
        if eq.confirmado and eq.repartidor_id is not None
    ]
    nuevos = [d for d in das if d not in equivalencias]
    if nuevos:
        filas = []
        for da in nuevos:
            sug = calculo.sugerir(da, candidatos)
            filas.append(
                {"c": cuenta_id, "da": da, "sugerido": sug.repartidor_id, "distancia": sug.distancia}
            )
        s.execute(_INSERTAR_EQUIVALENCIA, filas)
    cambios = []
    for da in das:
        eq = equivalencias.get(da)
        if eq is None or eq.confirmado:
            continue
        sug = calculo.sugerir(da, candidatos)
        if (sug.repartidor_id, sug.distancia) != (eq.sugerido, eq.distancia):
            cambios.append({"id": eq.id, "sugerido": sug.repartidor_id, "distancia": sug.distancia})
    if cambios:
        s.execute(_REFRESCAR_SUGERENCIA, cambios)
    return len(nuevos)


# --- generación ---------------------------------------------------------------------------------------


def _inconsistentes(
    entregas: Sequence[EntregaParaCargo],
    equivalencias: dict[str, _Equivalencia],
    activos: dict[uuid.UUID, CargoActivo],
    tarifas: Sequence[Tarifa],
) -> int:
    """Cargos activos que ya no concuerdan con su envío, su equivalencia o su tarifa vigente, más los que
    sobran cuando un envío tiene más de uno (se paga una vez por envío)."""
    por_evento = {e.evento_id: e for e in entregas}
    n = 0
    envios: set[uuid.UUID] = set()
    for evento_id, cargo in activos.items():
        if cargo.envio_id in envios:
            n += 1
            continue
        envios.add(cargo.envio_id)
        e = por_evento.get(evento_id)
        if e is None:
            continue
        destino = repartidor_de(equivalencias.get(e.da_normalizado) if e.da_normalizado else None)
        repartidor = None if isinstance(destino, str) else destino
        tarifa = (
            calculo.tarifa_vigente(tarifas, repartidor, cargo.fecha_entrega, e.municipio_codigo)
            if repartidor is not None
            else None
        )
        if (
            e.estado_operativo != ENTREGADO
            or repartidor != cargo.repartidor_id
            or tarifa is None
            or tarifa.valor != cargo.valor_unitario
        ):
            n += 1
    return n


def _preparar_lote(s: Session, cuenta_id: uuid.UUID) -> frozenset[str]:
    """Contexto de sistema, bloqueos y periodos cerrados leídos después de los bloqueos."""
    fijar_contexto(s, None)
    tomar_bloqueos(s, cuenta_id)
    return periodos_cerrados(s)


def generar_cargos_cuenta(s: Session, cuenta_id: uuid.UUID, *, lote: int = 200) -> ResultadoGeneracion:
    """Crea los cargos que faltan de la cuenta, en lotes con commit; el mismo servicio para job, CLI y
    reconciliación.

    Idempotente: lo que ya tiene cargo no se toca. Nunca confirma equivalencias ni registra reversos; lo
    inconsistente se cuenta y se avisa a Sentry con solo el conteo y la cuenta.
    """
    cerrados = _preparar_lote(s, cuenta_id)
    entregas = entregas_para_cargos(s, cuenta_id)
    das_nuevos = _registrar_pendientes(s, cuenta_id, entregas)
    s.commit()
    generados = 0
    while True:
        # Todo se relee en cada lote, bajo sus bloqueos: entre lotes se suelta la cuenta y otra petición pudo
        # corregir un envío, reasignar un DA o cambiar una tarifa.
        cerrados = _preparar_lote(s, cuenta_id)
        entregas = entregas_para_cargos(s, cuenta_id)
        equivalencias, activos, tarifas = _estado_de_cuenta(s, cuenta_id)
        por_generar = [
            (c, t)
            for c, t in _clasificar(entregas, equivalencias, activos, tarifas)
            if c.clase == "POR_GENERAR" and t is not None and c.repartidor_id is not None
        ]
        for c, t in por_generar[:lote]:
            assert t is not None and c.repartidor_id is not None
            crear_cargo(s, c.entrega, c.repartidor_id, t, cerrados)
            generados += 1
        s.commit()
        if len(por_generar) <= lote:
            break
    _preparar_lote(s, cuenta_id)
    entregas = entregas_para_cargos(s, cuenta_id)
    equivalencias, activos, tarifas = _estado_de_cuenta(s, cuenta_id)
    clases = [c.clase for c, _ in _clasificar(entregas, equivalencias, activos, tarifas)]
    inconsistentes = _inconsistentes(entregas, equivalencias, activos, tarifas)
    if inconsistentes:
        sentry_sdk.capture_message(
            "liquidacion: cargos inconsistentes",
            level="warning",
            tags={"cuenta_id": str(cuenta_id), "inconsistentes": str(inconsistentes)},
        )
    s.commit()
    return ResultadoGeneracion(
        cuenta_id=cuenta_id,
        generados=generados,
        sin_tarifa=clases.count("SIN_TARIFA"),
        no_liquidables=clases.count("NO_LIQUIDABLE"),
        pendientes=clases.count("PENDIENTE"),
        inconsistentes=inconsistentes,
        das_nuevos=das_nuevos,
    )


def cuentas_por_reconciliar(s: Session) -> list[uuid.UUID]:
    """Cuentas con entregas IMILE: la reconciliación genera los cargos que falten en cada una."""
    fijar_contexto(s, None)
    return cuentas_con_entregas_imile(s)
