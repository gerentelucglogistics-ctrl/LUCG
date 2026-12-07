"""Periodos de liquidación: resumen, detalle, exportable y cierre con huella (fase 1.4; D-11, D-16..D-18).

- Un periodo ABIERTO es un borrador calculado al momento desde `app.cargos`; uno CERRADO sale de lo congelado
  y su huella se recalcula en cada lectura (T-01.4-27).
- El cierre (`conectores.imile.cierre_mes.cerrar_mes`, la única vía, ADR-018) toma el bloqueo exclusivo
  `liquidacion:periodos` (`BLOQUEO_CIERRE`): espera a los generadores y ellos a él. Aquí queda su paso de
  liquidación (`cerrar_con`) y lo que comparte con la verificación previa (`parciales`, `anterior_abierto`).
- Sin reglas de subordinación ni descuentos automáticos (PR-11, PR-16): los descuentos se muestran en 0 y lo
  inconsistente es información. La hora actual siempre llega como parámetro (`ahora`).
- Los servicios no hacen commit; el llamador (router o CLI) ya fijó el contexto del coordinador.
"""

import json
import uuid
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import sentry_sdk
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.consulta import cuentas_con_entregas_imile, periodos_con_entregas_imile
from app.modules.liquidacion import calculo
from app.modules.liquidacion.auditoria import auditar
from app.modules.liquidacion.cargos_servicio import (
    CONCEPTO_PAGO,
    EntregaClasificada,
    asegurar_periodo,
    clasificar_entregas,
    periodos_cerrados,
)
from app.modules.liquidacion.errores import IntegridadPeriodo, PeriodoInvalido
from app.modules.liquidacion.esquemas import (
    CargoOut,
    ConteoEntregasOut,
    DescuentosOut,
    PaginaCargosOut,
    PeriodoOut,
    RepartidorLiquidacionOut,
    ResumenLiquidacionOut,
)

BLOQUEO_CIERRE = text("select pg_advisory_xact_lock(hashtextextended(:k, 0))").bindparams(
    k=calculo.CLAVE_BLOQUEO_PERIODOS
)
PERIODO = text(
    "select periodo, estado, cerrado_por, cerrado_en, totales, huella from app.periodos_liquidacion"
    " where periodo = :p"
)
_PERIODOS = text("select periodo, estado, cerrado_por, cerrado_en, huella from app.periodos_liquidacion")
_ANTERIOR_ABIERTO = text(
    "select 1 from app.periodos_liquidacion where estado = 'ABIERTO' and periodo < :p limit 1"
)
_CUENTAS_CON_CARGOS = text("select distinct cuenta_id from app.cargos where periodo = :p")
_FILAS_HUELLA = text("select id, repartidor_id, cantidad, valor from app.cargos where periodo = :p")
_AGREGADO = text(
    "select c.cuenta_id, c.repartidor_id, coalesce(sum(c.cantidad), 0) as neto,"
    " coalesce(sum(c.valor), 0) as bruto, count(*) filter (where c.cantidad = -1) as reversos,"
    " coalesce(sum(c.cantidad) filter (where c.periodo_entrega < c.periodo), 0) as anterior"
    " from app.cargos c where c.periodo = :p and c.concepto = :k and c.repartidor_id is not null"
    " and c.cuenta_id = any(cast(:cuentas as uuid[])) group by c.cuenta_id, c.repartidor_id"
)
_REPARTIDORES = text(
    "select id, nombre, documento is null as sin_documento from app.repartidores"
    " where id = any(cast(:ids as uuid[]))"
)
_SIN_DOCUMENTO = text(
    "select count(*) from app.repartidores where id = any(cast(:ids as uuid[])) and documento is null"
)
_CERRAR = text(
    "update app.periodos_liquidacion set estado = 'CERRADO', cerrado_por = :actor, cerrado_en = :ahora,"
    " totales = cast(:totales as jsonb), huella = :huella where periodo = :p"
)
_CARGOS_BASE = (
    "select c.id, c.cuenta_id, c.envio_id, c.evento_entrega_id, c.concepto, c.repartidor_id, c.tarifa_id,"
    " c.cantidad, c.valor_unitario, c.valor, c.fecha_entrega, c.semana_iso, c.municipio_codigo,"
    " c.periodo_entrega, c.periodo, c.version, c.revierte_cargo_id,"
    " c.periodo_entrega < c.periodo as de_periodo_anterior from app.cargos c where c.periodo = :p"
    " and (cast(:rep as uuid) is null or c.repartidor_id = :rep)"
    " and (cast(:c as uuid) is null or c.cuenta_id = :c)"
)
_DETALLE = text(_CARGOS_BASE + " order by c.fecha_entrega, c.id offset :pos limit :lim")
_TOTAL_DETALLE = text(
    "select count(*) from app.cargos c where c.periodo = :p"
    " and (cast(:rep as uuid) is null or c.repartidor_id = :rep)"
    " and (cast(:c as uuid) is null or c.cuenta_id = :c)"
)
_EXPORTABLE = text(
    "select r.tipo_documento, r.documento, coalesce(r.nombre, '') as repartidor, c.periodo, c.fecha_entrega,"
    " c.semana_iso, m.nombre as municipio, c.cantidad, c.valor_unitario, c.valor as valor_bruto"
    " from app.cargos c left join app.repartidores r on r.id = c.repartidor_id"
    " left join app.municipios m on m.codigo = c.municipio_codigo"
    " where c.periodo = :p and c.concepto = :k order by coalesce(r.nombre, ''), c.repartidor_id,"
    " c.fecha_entrega, c.id"
)


@dataclass(frozen=True)
class FilaExportable:
    tipo_documento: str | None
    numero_documento: str | None
    repartidor: str
    periodo: str
    fecha_entrega: date
    semana_iso: str
    municipio: str | None
    cantidad: int
    valor_unitario: Decimal
    valor_bruto: Decimal


def validar(periodo: str) -> None:
    if not calculo.FORMATO_PERIODO.match(periodo):
        raise PeriodoInvalido()


def periodo_out(f: Any) -> PeriodoOut:
    return PeriodoOut(
        periodo=f["periodo"],
        estado=f["estado"],
        cerrado_en=f["cerrado_en"],
        cerrado_por=f["cerrado_por"],
        huella=f["huella"],
    )


# --- integridad ----------------------------------------------------------------------------------------


def _huella_de(s: Session, periodo: str) -> str:
    filas = s.execute(_FILAS_HUELLA, {"p": periodo}).all()
    return calculo.huella_cargos((f[0], f[1], int(f[2]), Decimal(f[3])) for f in filas)


def _verificar_huella(s: Session, fila: Any) -> None:
    """La huella recalculada debe ser la congelada; si no, aviso a Sentry sin valores y error (T-01.4-27)."""
    if _huella_de(s, fila["periodo"]) != fila["huella"]:
        sentry_sdk.capture_message(
            "liquidacion: huella de periodo no coincide", level="error", tags={"periodo": fila["periodo"]}
        )
        raise IntegridadPeriodo()


# --- lista ----------------------------------------------------------------------------------------------


def listar_periodos(s: Session) -> list[PeriodoOut]:
    """Periodos con fila más los meses de Bogotá con entregas IMILE sin fila (ABIERTO), del más reciente."""
    por_periodo = {f["periodo"]: periodo_out(f) for f in s.execute(_PERIODOS).mappings()}
    for p in periodos_con_entregas_imile(s):
        por_periodo.setdefault(
            p, PeriodoOut(periodo=p, estado="ABIERTO", cerrado_en=None, cerrado_por=None, huella=None)
        )
    return sorted(por_periodo.values(), key=lambda x: x.periodo, reverse=True)


# --- resumen --------------------------------------------------------------------------------------------


def conteo(items: Sequence[EntregaClasificada]) -> ConteoEntregasOut:
    das = {c.entrega.da_normalizado for c in items if c.entrega.da_normalizado}
    return ConteoEntregasOut(das=len(das), entregas=len(items))


@dataclass(frozen=True)
class _Agregado:
    """Cargos PAGO_ENTREGA de un repartidor en el periodo: neto, bruto, reversos y de periodo anterior."""

    neto: int
    bruto: Decimal
    reversos: int
    anterior: int

    def __add__(self, otro: "_Agregado") -> "_Agregado":
        return _Agregado(
            self.neto + otro.neto,
            self.bruto + otro.bruto,
            self.reversos + otro.reversos,
            self.anterior + otro.anterior,
        )


@dataclass
class Parcial:
    """Lo que aporta una cuenta (o la suma de varias) al resumen abierto de un periodo."""

    agregados: dict[uuid.UUID, _Agregado] = field(default_factory=dict)
    clases: dict[str, list[EntregaClasificada]] = field(default_factory=dict)
    sin_tarifa: Counter[uuid.UUID] = field(default_factory=Counter)
    por_generar: Counter[uuid.UUID] = field(default_factory=Counter)
    inconsistentes: int = 0

    def sumar(self, otro: "Parcial") -> None:
        for r, a in otro.agregados.items():
            self.agregados[r] = self.agregados[r] + a if r in self.agregados else a
        for clase, items in otro.clases.items():
            self.clases.setdefault(clase, []).extend(items)
        self.sin_tarifa.update(otro.sin_tarifa)
        self.por_generar.update(otro.por_generar)
        self.inconsistentes += otro.inconsistentes


def parciales(s: Session, periodo: str, cuentas: Sequence[uuid.UUID]) -> dict[uuid.UUID, Parcial]:
    """Un parcial por cuenta: un solo agregado de cargos para todas y una clasificación por cuenta.

    Las entregas cuentan en el periodo donde se liquidarían (`periodo_destino`, D-17), igual que los cargos
    (`c.periodo`): lo que queda de un mes cerrado aparece en el primer periodo abierto.
    """
    partes = {c: Parcial() for c in cuentas}
    cerrados = periodos_cerrados(s)
    filas = s.execute(_AGREGADO, {"p": periodo, "k": CONCEPTO_PAGO, "cuentas": list(cuentas)}).mappings()
    for f in filas:
        partes[f["cuenta_id"]].agregados[f["repartidor_id"]] = _Agregado(
            int(f["neto"]), Decimal(f["bruto"]), int(f["reversos"]), int(f["anterior"])
        )
    for cuenta, parte in partes.items():
        clasificacion = clasificar_entregas(s, cuenta)
        for c in clasificacion.items:
            if calculo.periodo_destino(c.periodo_entrega, cerrados) != periodo:
                continue
            parte.clases.setdefault(c.clase, []).append(c)
            if c.repartidor_id is not None and c.clase == "SIN_TARIFA":
                parte.sin_tarifa[c.repartidor_id] += 1
            elif c.repartidor_id is not None and c.clase == "POR_GENERAR":
                parte.por_generar[c.repartidor_id] += 1
        parte.inconsistentes = clasificacion.inconsistentes
    return partes


def suma(partes: Iterable[Parcial]) -> Parcial:
    total = Parcial()
    for p in partes:
        total.sumar(p)
    return total


def _repartidores(parte: Parcial) -> list[uuid.UUID]:
    """Repartidores del resumen: con cargos, con entregas sin tarifa o por generar, en orden de id."""
    return sorted(set(parte.agregados) | set(parte.sin_tarifa) | set(parte.por_generar), key=lambda r: r.int)


def repartidores_sin_documento(s: Session, parte: Parcial) -> int:
    """Los mismos que `resumen_abierto(...).repartidores_sin_documento`, sin armar el resumen."""
    ids = _repartidores(parte)
    if not ids:
        return 0
    return int(s.execute(_SIN_DOCUMENTO, {"ids": ids}).scalar_one())


def resumen_abierto(s: Session, periodo: str, parte: Parcial, ahora: datetime) -> ResumenLiquidacionOut:
    agregados = parte.agregados
    ids = _repartidores(parte)
    datos = {f["id"]: f for f in s.execute(_REPARTIDORES, {"ids": ids}).mappings()} if ids else {}
    filas = [
        RepartidorLiquidacionOut(
            repartidor_id=r,
            nombre=datos[r]["nombre"],
            entregas_liquidadas=agregados[r].neto if r in agregados else 0,
            valor_bruto=agregados[r].bruto if r in agregados else Decimal("0.00"),
            entregas_sin_tarifa=parte.sin_tarifa[r],
            entregas_por_generar=parte.por_generar[r],
            de_periodo_anterior=agregados[r].anterior if r in agregados else 0,
            reversos=agregados[r].reversos if r in agregados else 0,
            sin_documento=bool(datos[r]["sin_documento"]),
        )
        for r in ids
    ]
    filas.sort(key=lambda f: (f.nombre, str(f.repartidor_id)))
    return ResumenLiquidacionOut(
        periodo=periodo,
        estado="ABIERTO",
        por_repartidor=filas,
        no_liquidables=conteo(parte.clases.get("NO_LIQUIDABLE", [])),
        pendientes=conteo(parte.clases.get("PENDIENTE", [])),
        no_entregados=conteo(parte.clases.get("NO_ENTREGADO", [])),
        repartidores_sin_documento=sum(1 for f in filas if f.sin_documento),
        descuentos=DescuentosOut(),
        inconsistentes=parte.inconsistentes,
        calculado_en=ahora,
        cerrado_en=None,
        cerrado_por=None,
        huella=None,
    )


def _resumen_congelado(fila: Any, cuenta_id: uuid.UUID | None) -> ResumenLiquidacionOut:
    totales = fila["totales"]
    base = totales["global"]
    if cuenta_id is None:
        datos = base
    else:
        datos = totales["por_cuenta"].get(str(cuenta_id)) or {
            **base,
            "por_repartidor": [],
            "no_liquidables": {"das": 0, "entregas": 0},
            "pendientes": {"das": 0, "entregas": 0},
            "no_entregados": {"das": 0, "entregas": 0},
            "repartidores_sin_documento": 0,
            "inconsistentes": 0,
        }
    resumen = ResumenLiquidacionOut.model_validate(datos)
    return resumen.model_copy(
        update={
            "estado": "CERRADO",
            "cerrado_en": fila["cerrado_en"],
            "cerrado_por": fila["cerrado_por"],
            "huella": fila["huella"],
        }
    )


def resumen(
    s: Session, periodo: str, *, cuenta_id: uuid.UUID | None = None, ahora: datetime
) -> ResumenLiquidacionOut:
    """Borrador calculado al momento si el periodo está abierto; lo congelado (huella verificada) si no."""
    validar(periodo)
    fila = s.execute(PERIODO, {"p": periodo}).mappings().first()
    if fila is not None and fila["estado"] == "CERRADO":
        _verificar_huella(s, fila)
        return _resumen_congelado(fila, cuenta_id)
    cuentas = [cuenta_id] if cuenta_id is not None else cuentas_del_periodo(s, periodo)
    return resumen_abierto(s, periodo, suma(parciales(s, periodo, cuentas).values()), ahora)


# --- detalle y exportable -------------------------------------------------------------------------------


def detalle(
    s: Session,
    periodo: str,
    *,
    repartidor_id: uuid.UUID | None = None,
    cuenta_id: uuid.UUID | None = None,
    posicion: int,
    limite: int,
) -> PaginaCargosOut:
    """Filas de cargo del periodo (orden fecha_entrega, id), con filtros opcionales."""
    validar(periodo)
    filtros = {"p": periodo, "rep": repartidor_id, "c": cuenta_id}
    total = int(s.execute(_TOTAL_DETALLE, filtros).scalar_one())
    filas = s.execute(_DETALLE, {**filtros, "pos": posicion, "lim": limite}).mappings()
    return PaginaCargosOut(
        total=total, posicion=posicion, limite=limite, items=[CargoOut(**dict(f)) for f in filas]
    )


def filas_exportable(s: Session, periodo: str) -> list[FilaExportable]:
    """Una fila por cargo PAGO_ENTREGA del periodo (reversos con -1); huella verificada si cerrado."""
    validar(periodo)
    fila = s.execute(PERIODO, {"p": periodo}).mappings().first()
    if fila is not None and fila["estado"] == "CERRADO":
        _verificar_huella(s, fila)
    filas = s.execute(_EXPORTABLE, {"p": periodo, "k": CONCEPTO_PAGO}).mappings()
    return [
        FilaExportable(
            tipo_documento=f["tipo_documento"],
            numero_documento=f["documento"],
            repartidor=f["repartidor"],
            periodo=f["periodo"],
            fecha_entrega=f["fecha_entrega"],
            semana_iso=f["semana_iso"],
            municipio=f["municipio"],
            cantidad=int(f["cantidad"]),
            valor_unitario=Decimal(f["valor_unitario"]),
            valor_bruto=Decimal(f["valor_bruto"]),
        )
        for f in filas
    ]


# --- cierre ---------------------------------------------------------------------------------------------


def cuentas_del_periodo(s: Session, periodo: str) -> list[uuid.UUID]:
    """Cuentas con entregas IMILE o con cargos en el periodo, en orden de cuenta_id."""
    cuentas = set(cuentas_con_entregas_imile(s))
    cuentas.update(s.execute(_CUENTAS_CON_CARGOS, {"p": periodo}).scalars())
    return sorted(cuentas, key=lambda c: c.int)


def anterior_abierto(s: Session, periodo: str) -> bool:
    """Un mes anterior sigue abierto si tiene fila ABIERTO o si tiene entregas IMILE y ninguna fila: un mes
    con solo entregas pendientes o sin tarifa no tiene fila (nace con el primer cargo) y también se cierra
    en orden (ADR-016 § Enmienda)."""
    if s.execute(_ANTERIOR_ABIERTO, {"p": periodo}).first() is not None:
        return True
    cerrados = periodos_cerrados(s)
    return any(p < periodo and p not in cerrados for p in periodos_con_entregas_imile(s))


def _json_de(r: ResumenLiquidacionOut) -> Any:
    return r.model_dump(mode="json")


def mes_terminado(periodo: str, ahora: datetime) -> bool:
    """El mes de Bogotá de `ahora` ya es posterior al periodo."""
    return calculo.periodo_de(calculo.fecha_bogota(ahora)) > periodo


def cerrar_con(
    s: Session,
    periodo: str,
    partes: Mapping[uuid.UUID, Parcial],
    *,
    actor_id: uuid.UUID,
    ahora: datetime,
    reportes_imile: Mapping[str, str],
) -> PeriodoOut:
    """Paso de liquidación del cierre: congela el periodo con totales (global y por cuenta, de `partes`) y la
    huella de sus cargos. No hace commit.

    Solo lo llama `conectores.imile.cierre_mes.cerrar_mes` (la única vía de cierre, ADR-018), que ya tomó
    `BLOQUEO_CIERRE`, comprobó que el periodo sigue abierto, que el mes terminó y que el anterior está
    cerrado, y clasificó las entregas UNA vez. `reportes_imile` ({cuenta_id: huella del reporte IMILE}) queda
    en `totales.reportes_imile` dentro del mismo UPDATE: la fila inmutable del periodo encadena esas huellas.
    """
    asegurar_periodo(s, periodo)
    totales: dict[str, Any] = {
        "global": _json_de(resumen_abierto(s, periodo, suma(partes.values()), ahora)),
        "por_cuenta": {str(c): _json_de(resumen_abierto(s, periodo, p, ahora)) for c, p in partes.items()},
        "reportes_imile": dict(reportes_imile),
    }
    huella = _huella_de(s, periodo)
    s.execute(
        _CERRAR,
        {
            "p": periodo,
            "actor": actor_id,
            "ahora": ahora,
            "totales": json.dumps(totales),
            "huella": huella,
        },
    )
    auditar(
        s,
        actor_id=actor_id,
        accion="PERIODO_CERRADO",
        objeto="periodos_liquidacion",
        objeto_id=None,
        antes=None,
        despues={"periodo": periodo, "huella": huella},
        motivo=None,
    )
    return PeriodoOut(
        periodo=periodo, estado="CERRADO", cerrado_en=ahora, cerrado_por=actor_id, huella=huella
    )
