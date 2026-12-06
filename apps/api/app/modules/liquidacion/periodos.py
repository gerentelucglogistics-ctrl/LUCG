"""Periodos de liquidación: resumen, detalle, exportable y cierre con huella (fase 1.4; D-11, D-16..D-18).

- Un periodo ABIERTO es un borrador calculado al momento desde `app.cargos`; uno CERRADO sale de lo congelado
  y su huella se recalcula en cada lectura (T-01.4-27).
- El cierre toma el bloqueo exclusivo `liquidacion:periodos`: espera a los generadores y ellos a él.
- Sin reglas de subordinación ni descuentos automáticos (PR-11, PR-16): los descuentos se muestran en 0 y lo
  inconsistente es información. La hora actual siempre llega como parámetro (`ahora`).
- Los servicios no hacen commit; el llamador (router o CLI) ya fijó el contexto del coordinador.
"""

import json
import re
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import sentry_sdk
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.consulta import cuentas_con_entregas_imile, entregas_para_cargos
from app.modules.liquidacion import calculo
from app.modules.liquidacion.auditoria import auditar
from app.modules.liquidacion.cargos_servicio import (
    CONCEPTO_PAGO,
    EntregaClasificada,
    asegurar_periodo,
    clasificar_entregas,
    contar_inconsistentes,
)
from app.modules.liquidacion.errores import IntegridadPeriodo, PeriodoAnteriorAbierto, PeriodoNoTerminado
from app.modules.liquidacion.esquemas import (
    CargoOut,
    ConteoEntregasOut,
    DescuentosOut,
    PaginaCargosOut,
    PeriodoOut,
    RepartidorLiquidacionOut,
    ResumenLiquidacionOut,
)

_FORMATO_PERIODO = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")

_BLOQUEO_CIERRE = text("select pg_advisory_xact_lock(hashtextextended('liquidacion:periodos', 0))")
_PERIODO = text(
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
    "select c.repartidor_id, coalesce(sum(c.cantidad), 0) as neto, coalesce(sum(c.valor), 0) as bruto,"
    " count(*) filter (where c.cantidad = -1) as reversos,"
    " coalesce(sum(c.cantidad) filter (where c.periodo_entrega < c.periodo), 0) as anterior"
    " from app.cargos c where c.periodo = :p and c.concepto = :k and c.repartidor_id is not null"
    " and (cast(:c as uuid) is null or c.cuenta_id = :c) group by c.repartidor_id"
)
_REPARTIDORES = text(
    "select id, nombre, documento is null as sin_documento from app.repartidores"
    " where id = any(cast(:ids as uuid[]))"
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


def _validar(periodo: str) -> None:
    if not _FORMATO_PERIODO.match(periodo):
        raise ValueError("periodo con formato AAAA-MM")


def _periodo_out(f: Any) -> PeriodoOut:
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
    por_periodo = {f["periodo"]: _periodo_out(f) for f in s.execute(_PERIODOS).mappings()}
    for cuenta in cuentas_con_entregas_imile(s):
        for e in entregas_para_cargos(s, cuenta):
            p = calculo.periodo_de(calculo.fecha_bogota(e.hora))
            por_periodo.setdefault(
                p, PeriodoOut(periodo=p, estado="ABIERTO", cerrado_en=None, cerrado_por=None, huella=None)
            )
    return sorted(por_periodo.values(), key=lambda x: x.periodo, reverse=True)


# --- resumen --------------------------------------------------------------------------------------------


def _conteo(items: Sequence[EntregaClasificada]) -> ConteoEntregasOut:
    das = {c.entrega.da_normalizado for c in items if c.entrega.da_normalizado}
    return ConteoEntregasOut(das=len(das), entregas=len(items))


def _resumen_abierto(
    s: Session, periodo: str, cuenta_id: uuid.UUID | None, ahora: datetime
) -> ResumenLiquidacionOut:
    cuentas = [cuenta_id] if cuenta_id is not None else cuentas_con_entregas_imile(s)
    agregados = {
        f["repartidor_id"]: f
        for f in s.execute(_AGREGADO, {"p": periodo, "k": CONCEPTO_PAGO, "c": cuenta_id}).mappings()
    }
    clases: dict[str, list[EntregaClasificada]] = {}
    sin_tarifa: Counter[uuid.UUID] = Counter()
    por_generar: Counter[uuid.UUID] = Counter()
    inconsistentes = 0
    for cuenta in cuentas:
        for c in clasificar_entregas(s, cuenta):
            if c.periodo_entrega != periodo:
                continue
            clases.setdefault(c.clase, []).append(c)
            if c.repartidor_id is not None and c.clase == "SIN_TARIFA":
                sin_tarifa[c.repartidor_id] += 1
            elif c.repartidor_id is not None and c.clase == "POR_GENERAR":
                por_generar[c.repartidor_id] += 1
        inconsistentes += contar_inconsistentes(s, cuenta)
    ids = sorted(set(agregados) | set(sin_tarifa) | set(por_generar), key=lambda r: r.int)
    datos = {f["id"]: f for f in s.execute(_REPARTIDORES, {"ids": ids}).mappings()} if ids else {}
    filas = [
        RepartidorLiquidacionOut(
            repartidor_id=r,
            nombre=datos[r]["nombre"],
            entregas_liquidadas=int(agregados[r]["neto"]) if r in agregados else 0,
            valor_bruto=Decimal(agregados[r]["bruto"]) if r in agregados else Decimal("0.00"),
            entregas_sin_tarifa=sin_tarifa[r],
            entregas_por_generar=por_generar[r],
            de_periodo_anterior=int(agregados[r]["anterior"]) if r in agregados else 0,
            reversos=int(agregados[r]["reversos"]) if r in agregados else 0,
            sin_documento=bool(datos[r]["sin_documento"]),
        )
        for r in ids
    ]
    filas.sort(key=lambda f: (f.nombre, str(f.repartidor_id)))
    return ResumenLiquidacionOut(
        periodo=periodo,
        estado="ABIERTO",
        por_repartidor=filas,
        no_liquidables=_conteo(clases.get("NO_LIQUIDABLE", [])),
        pendientes=_conteo(clases.get("PENDIENTE", [])),
        no_entregados=_conteo(clases.get("NO_ENTREGADO", [])),
        repartidores_sin_documento=sum(1 for f in filas if f.sin_documento),
        descuentos=DescuentosOut(),
        inconsistentes=inconsistentes,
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
    _validar(periodo)
    fila = s.execute(_PERIODO, {"p": periodo}).mappings().first()
    if fila is not None and fila["estado"] == "CERRADO":
        _verificar_huella(s, fila)
        return _resumen_congelado(fila, cuenta_id)
    return _resumen_abierto(s, periodo, cuenta_id, ahora)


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
    _validar(periodo)
    filtros = {"p": periodo, "rep": repartidor_id, "c": cuenta_id}
    total = int(s.execute(_TOTAL_DETALLE, filtros).scalar_one())
    filas = s.execute(_DETALLE, {**filtros, "pos": posicion, "lim": limite}).mappings()
    return PaginaCargosOut(
        total=total, posicion=posicion, limite=limite, items=[CargoOut(**dict(f)) for f in filas]
    )


def filas_exportable(s: Session, periodo: str) -> list[FilaExportable]:
    """Una fila por cargo PAGO_ENTREGA del periodo (reversos con -1); huella verificada si cerrado."""
    _validar(periodo)
    fila = s.execute(_PERIODO, {"p": periodo}).mappings().first()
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


def _cuentas_del_cierre(s: Session, periodo: str) -> list[uuid.UUID]:
    cuentas = set(cuentas_con_entregas_imile(s))
    cuentas.update(s.execute(_CUENTAS_CON_CARGOS, {"p": periodo}).scalars())
    return sorted(cuentas, key=lambda c: c.int)


def _json_de(r: ResumenLiquidacionOut) -> Any:
    return r.model_dump(mode="json")


def cerrar_periodo(s: Session, periodo: str, *, actor_id: uuid.UUID, ahora: datetime) -> PeriodoOut:
    """Congela el periodo con totales (global y por cuenta) y huella; cerrar de nuevo devuelve lo congelado.

    Toma el bloqueo exclusivo de periodos: espera a los generadores en curso. No hace commit.
    """
    _validar(periodo)
    s.execute(_BLOQUEO_CIERRE)
    fila = s.execute(_PERIODO, {"p": periodo}).mappings().first()
    if fila is not None and fila["estado"] == "CERRADO":
        return _periodo_out(fila)
    if calculo.periodo_de(calculo.fecha_bogota(ahora)) <= periodo:
        raise PeriodoNoTerminado()
    if s.execute(_ANTERIOR_ABIERTO, {"p": periodo}).first() is not None:
        raise PeriodoAnteriorAbierto()
    asegurar_periodo(s, periodo)
    totales = {
        "global": _json_de(_resumen_abierto(s, periodo, None, ahora)),
        "por_cuenta": {
            str(c): _json_de(_resumen_abierto(s, periodo, c, ahora)) for c in _cuentas_del_cierre(s, periodo)
        },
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
