"""Cierre de mes IMILE: cierra el periodo de liquidación y congela el reporte IMILE de cada cuenta en la misma
transacción (fase 1.5; D-06..D-10, ADR-018).

- `cerrar_mes` es la única vía de cierre (CLI de 1.4, HTTP de 1.4 y HTTP de 1.5): toma el bloqueo exclusivo
  `liquidacion:periodos` (el mismo de `periodos.cerrar_periodo`, reentrante en la transacción), valida el
  actor contra `app.usuarios` (R14), evalúa la verificación previa de D-09 para TODAS las cuentas del cierre
  bajo el candado (Pitfall 3; 409 CIERRE_BLOQUEADO), calcula los reportes, cierra el periodo con
  `totales.reportes_imile = {cuenta_id: huella}` en el mismo UPDATE, inserta un reporte por cuenta y audita
  `MES_IMILE_CERRADO`. Si el insert falla, el rollback deja el periodo ABIERTO (T-01.5-09).
- `verificar` es la misma función que decide el 409 y la que sirve la verificación previa por HTTP: bloquean
  las importaciones en curso y los DA con entregas del periodo sin confirmar (`das > 0`, Pitfall 4), además
  del mes sin terminar y del periodo anterior abierto de 1.4; solo avisan las entregas sin tarifa, los
  repartidores sin documento, la multa por confirmar y las entregas sin DA.
- Cerrar de nuevo devuelve lo congelado sin recalcular: un periodo cerrado no se reabre y su reporte no se
  sobrescribe (P-01.5-03, T-01.5-08). `obtener_reporte` lee un periodo CERRADO de lo congelado y verifica su
  huella contra la fila y contra `totales.reportes_imile`; si no cuadra, Sentry sin valores (T-01.5-12) y
  `INTEGRIDAD_REPORTE`.
- Cuentas del cierre: las que tienen algún IMILE_LLEGADA o IMILE_ENTREGA sin conflicto hasta el corte, aunque
  solo tengan pendientes viejos (resolución 4 de la investigación).
- El corte es el último instante del mes en Bogotá (D-08). Pendientes, vencidos y tarde se miden al corte con
  `seguimiento.al_corte` (llegada y entrega contra el corte, contrato vigente en la fecha del corte), así que
  da lo mismo calcular el día 2 o el día 5 del mes siguiente.
- La huella es sha256 del JSON canónico del reporte sin lo que depende del momento del cálculo:
  `aviso.congelado_en` y `aviso.ultima_importacion_entregas` (una importación del mes siguiente la mueve sin
  cambiar el mes). Así el borrador y lo congelado coinciden.
- Solo lee `app.eventos` (reglas 2 y 3: nunca escribe eventos, P-01.5-04). No hace commit: el llamador (router
  o CLI) ya fijó el contexto y confirma. La hora actual siempre llega como parámetro (`ahora`).
"""

import hashlib
import json
import uuid
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import sentry_sdk
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.conectores.imile.errores import CierreBloqueado, IntegridadReporte, ReporteNoExiste
from app.modules.conectores.imile.esquemas_cierre import (
    AvisoCierreImile,
    CierreMesOut,
    ClaseRepartidorImile,
    CodigoVerificacion,
    EntregasMesImile,
    EntregasMunicipioImile,
    EntregasRepartidorImile,
    FilaCorteImile,
    HuellaReporteImile,
    ImportacionEnCursoOut,
    ItemVerificacionOut,
    ReporteCierreImileOut,
    ReporteImile,
    VerificacionCierreOut,
)
from app.modules.envios.consulta import EntregaParaCargo, entregas_para_cargos
from app.modules.envios.errores import ReglasContratoInvalidas
from app.modules.envios.esquemas import CLAVE_SERVIDOR
from app.modules.envios.esquemas_seguimiento import MultaOut
from app.modules.envios.estados import TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.seguimiento import CorteImile, FilaCorte, al_corte, aviso_datos
from app.modules.envios.servicio import reglas_vigentes
from app.modules.envios.vencimientos import (
    LEYENDA_POR_CONFIRMAR,
    EstimacionMulta,
    leer_config_multa,
    sumar_montos,
)
from app.modules.liquidacion import calculo, periodos
from app.modules.liquidacion.actor import actor_interno
from app.modules.liquidacion.auditoria import auditar
from app.modules.liquidacion.errores import PeriodoAnteriorAbierto, PeriodoInvalido, PeriodoNoTerminado
from app.modules.liquidacion.esquemas import PeriodoOut

BLOQUEO_CIERRE = text("select pg_advisory_xact_lock(hashtextextended(:k, 0))").bindparams(
    k=calculo.CLAVE_BLOQUEO_PERIODOS
)
PERIODO = text(
    "select periodo, estado, cerrado_por, cerrado_en, totales, huella from app.periodos_liquidacion"
    " where periodo = :p"
)
CUENTAS_DEL_CIERRE = text(
    "select c.id from app.cuentas c where exists (select 1 from app.eventos v"
    " where v.cuenta_id = c.id and v.tipo = any(cast(:tipos as app.tipo_evento[]))"
    " and (v.payload -> cast(:clave as text)) is null and v.hora_dispositivo <= :corte)"
    " order by c.id"
)
EQUIVALENCIAS = text(
    "select q.nombre_externo_normalizado as da, q.confirmado, q.repartidor_id, r.nombre"
    " from app.equivalencias_repartidor q left join app.repartidores r on r.id = q.repartidor_id"
    " where q.cuenta_id = :c"
)
INSERTAR_REPORTE = text(
    "insert into app.reportes_cierre_imile"
    " (cuenta_id, periodo, corte, reporte, huella, cerrado_por, cerrado_en)"
    " values (:c, :p, :corte, cast(:reporte as jsonb), :huella, :actor, :ahora)"
)
REPORTE_CONGELADO = text(
    "select reporte, huella, cerrado_por, cerrado_en from app.reportes_cierre_imile"
    " where cuenta_id = :c and periodo = :p"
)
HUELLAS_CONGELADAS = text(
    "select cuenta_id, huella from app.reportes_cierre_imile where periodo = :p order by cuenta_id"
)
# Todas las importaciones sin terminar, de cualquier cuenta: una atascada en una cuenta sin eventos todavía
# (primera carga) también puede traer entregas del mes (Pitfall 5).
IMPORTACIONES_EN_CURSO = text(
    "select id, cuenta_id, tipo, estado, creado_en from app.importaciones"
    " where estado in ('PENDIENTE', 'PROCESANDO') order by cuenta_id, creado_en, id"
)

_TIPOS_IMILE = [TipoEvento.IMILE_LLEGADA.value, TipoEvento.IMILE_ENTREGA.value]
_ORDEN_CLASE: dict[ClaseRepartidorImile, int] = {"LIQUIDABLE": 0, "NO_LIQUIDABLE": 1, "PENDIENTE": 2}
# Campos del aviso que dependen del momento del cálculo y no del mes: fuera de la huella.
_FUERA_DE_HUELLA = frozenset({"congelado_en", "ultima_importacion_entregas"})


def _validar(periodo: str) -> None:
    if not calculo.FORMATO_PERIODO.match(periodo):
        raise PeriodoInvalido()


def corte_del_periodo(periodo: str) -> datetime:
    """Último instante del mes en Bogotá, en UTC (D-08, regla 7)."""
    _validar(periodo)
    anio, mes = (int(x) for x in periodo.split("-"))
    siguiente = datetime(anio + (mes == 12), 1 if mes == 12 else mes + 1, 1, tzinfo=BOGOTA)
    return (siguiente - timedelta(microseconds=1)).astimezone(UTC)


def inicio_del_periodo(periodo: str) -> datetime:
    """Primer instante del mes en Bogotá, en UTC."""
    _validar(periodo)
    anio, mes = (int(x) for x in periodo.split("-"))
    return datetime(anio, mes, 1, tzinfo=BOGOTA).astimezone(UTC)


def _cuentas_del_cierre(s: Session, corte: datetime) -> list[uuid.UUID]:
    """Cuentas con algún IMILE_LLEGADA o IMILE_ENTREGA sin conflicto hasta el corte, en orden de id."""
    filas = s.execute(CUENTAS_DEL_CIERRE, {"tipos": _TIPOS_IMILE, "clave": CLAVE_SERVIDOR, "corte": corte})
    return list(filas.scalars())


# --- entregas del mes -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Equivalencia:
    confirmado: bool
    repartidor_id: uuid.UUID | None
    nombre: str | None


def _equivalencias(s: Session, cuenta_id: uuid.UUID) -> dict[str, _Equivalencia]:
    filas = s.execute(EQUIVALENCIAS, {"c": cuenta_id}).mappings()
    return {f["da"]: _Equivalencia(f["confirmado"], f["repartidor_id"], f["nombre"]) for f in filas}


def _clase(
    e: EntregaParaCargo, equivalencias: Mapping[str, _Equivalencia]
) -> tuple[ClaseRepartidorImile, _Equivalencia | None]:
    """Igual que la liquidación: sin DA o sin equivalencia confirmada es PENDIENTE (Pitfall 4)."""
    eq = equivalencias.get(e.da_normalizado) if e.da_normalizado else None
    if eq is None or not eq.confirmado:
        return "PENDIENTE", None
    if eq.repartidor_id is None:
        return "NO_LIQUIDABLE", None
    return "LIQUIDABLE", eq


def _entregas_del_mes(s: Session, cuenta_id: uuid.UUID, periodo: str) -> EntregasMesImile:
    """Una por envío: la última IMILE_ENTREGA sin conflicto, si su fecha de Bogotá cae en el periodo."""
    entregas = [
        e
        for e in entregas_para_cargos(s, cuenta_id)
        if e.ultima and calculo.periodo_de(calculo.fecha_bogota(e.hora)) == periodo
    ]
    equivalencias = _equivalencias(s, cuenta_id)
    municipios = Counter(e.municipio_codigo for e in entregas)
    conteo: Counter[tuple[ClaseRepartidorImile, uuid.UUID | None]] = Counter()
    das: dict[tuple[ClaseRepartidorImile, uuid.UUID | None], set[str]] = {}
    nombres: dict[uuid.UUID | None, str | None] = {None: None}
    for e in entregas:
        clase, eq = _clase(e, equivalencias)
        clave = (clase, None if eq is None else eq.repartidor_id)
        if eq is not None:
            nombres[eq.repartidor_id] = eq.nombre
        conteo[clave] += 1
        das.setdefault(clave, set()).update([e.da_normalizado] if e.da_normalizado else [])
    por_repartidor = [
        EntregasRepartidorImile(
            repartidor_id=rep, nombre=nombres[rep], clase=clase, das=sorted(das[(clase, rep)]), entregas=n
        )
        for (clase, rep), n in conteo.items()
    ]
    por_repartidor.sort(key=lambda r: (_ORDEN_CLASE[r.clase], r.nombre or "", str(r.repartidor_id)))
    return EntregasMesImile(
        total=len(entregas),
        por_municipio=[
            EntregasMunicipioImile(municipio_codigo=m, entregas=n)
            for m, n in sorted(municipios.items(), key=lambda x: (x[0] is None, x[0] or ""))
        ],
        por_repartidor=por_repartidor,
    )


# --- reporte --------------------------------------------------------------------------------------------


def _fila(f: FilaCorte) -> FilaCorteImile:
    """Sin `envio_id`: el JSON congelado lleva guía y guía LUCG."""
    return FilaCorteImile.model_validate(f, from_attributes=True)


def _multa(c: CorteImile) -> MultaOut:
    filas = c.vencidos + c.tarde
    total = sumar_montos(c.config, (EstimacionMulta(f.multa_estado, f.multa_monto) for f in filas))
    return MultaOut(
        estado=total.estado,
        tipo=c.config.tipo,
        total=total.monto,
        leyenda=LEYENDA_POR_CONFIRMAR if total.estado == "POR_CONFIRMAR" else None,
    )


def calcular_reporte(s: Session, cuenta_id: uuid.UUID, periodo: str, *, ahora: datetime) -> ReporteImile:
    """Reporte IMILE de la cuenta en el periodo, medido al corte (o a `ahora` si el mes no ha terminado).

    Borrador: `aviso.congelado_en` es None; el cierre lo fija al congelar.
    """
    corte = corte_del_periodo(periodo)
    referencia = min(corte, ahora)
    c = al_corte(s, cuenta_id, corte=referencia, periodo_desde=inicio_del_periodo(periodo))
    aviso = aviso_datos(s, cuenta_id, ahora=referencia, hasta=referencia)
    return ReporteImile(
        periodo=periodo,
        corte=corte,
        entregas=_entregas_del_mes(s, cuenta_id, periodo),
        pendientes_al_corte=c.pendientes,
        vencidos=[_fila(f) for f in c.vencidos],
        tarde=[_fila(f) for f in c.tarde],
        multa=_multa(c),
        aviso=AvisoCierreImile(**aviso.model_dump()),
    )


def _huella(datos: Mapping[str, Any]) -> str:
    """sha256 del JSON canónico (sort_keys, sin espacios; montos y horas ya como texto), sin los campos del
    aviso que dependen del momento del cálculo (`_FUERA_DE_HUELLA`)."""
    aviso = {k: v for k, v in datos["aviso"].items() if k not in _FUERA_DE_HUELLA}
    canonico = json.dumps({**datos, "aviso": aviso}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonico.encode()).hexdigest()


def huella_reporte(reporte: ReporteImile) -> str:
    return _huella(reporte.model_dump(mode="json"))


# --- verificación previa (D-09) -------------------------------------------------------------------------

_BLOQUEANTES: frozenset[CodigoVerificacion] = frozenset(
    {"IMPORTACIONES_EN_CURSO", "DAS_PENDIENTES", "MES_NO_TERMINADO", "PERIODO_ANTERIOR_ABIERTO"}
)


def _mes_terminado(periodo: str, ahora: datetime) -> bool:
    return calculo.periodo_de(calculo.fecha_bogota(ahora)) > periodo


def _item(
    codigo: CodigoVerificacion,
    conteo: int,
    cuenta_id: uuid.UUID | None = None,
    detalle: list[ImportacionEnCursoOut] | None = None,
) -> ItemVerificacionOut:
    return ItemVerificacionOut(
        codigo=codigo,
        cumplido=conteo == 0,
        bloquea=codigo in _BLOQUEANTES,
        conteo=conteo,
        cuenta_id=cuenta_id,
        detalle=detalle,
    )


def _por_cuenta(codigo: CodigoVerificacion, conteos: Mapping[uuid.UUID, int]) -> list[ItemVerificacionOut]:
    """Un ítem por cuenta con conteo > 0 (no cumplido); si ninguna, un solo ítem cumplido sin cuenta."""
    items = [_item(codigo, n, c) for c, n in sorted(conteos.items(), key=lambda x: x[0].int) if n > 0]
    return items or [_item(codigo, 0)]


def _multa_por_confirmar(s: Session, cuenta_id: uuid.UUID, periodo: str) -> bool:
    """El contrato vigente en la fecha de Bogotá del corte no tiene la multa cargada (D-06 de 1.3)."""
    try:
        cfg = leer_config_multa(
            reglas_vigentes(s, cuenta_id, en=corte_del_periodo(periodo).astimezone(BOGOTA).date())
        )
    except ValueError:
        raise ReglasContratoInvalidas("la multa o el flete del contrato están mal formados") from None
    return cfg.por_confirmar


def _items(
    s: Session, periodo: str, cuentas: Sequence[uuid.UUID], *, ahora: datetime
) -> list[ItemVerificacionOut]:
    """Los ítems de la verificación previa para todas las cuentas del cierre (Pitfall 3), en orden fijo:
    primero los que bloquean, luego los avisos."""
    en_curso: dict[uuid.UUID, list[ImportacionEnCursoOut]] = {}
    for f in s.execute(IMPORTACIONES_EN_CURSO).mappings():
        en_curso.setdefault(f["cuenta_id"], []).append(ImportacionEnCursoOut.model_validate(dict(f)))
    partes = periodos._parciales(s, periodo, cuentas)
    pendientes = {c: p.clases.get("PENDIENTE", []) for c, p in partes.items()}
    resumen = periodos._resumen_abierto(s, periodo, periodos._suma(partes.values()), ahora)
    importaciones = [
        _item("IMPORTACIONES_EN_CURSO", len(v), c, v)
        for c, v in sorted(en_curso.items(), key=lambda x: x[0].int)
    ] or [_item("IMPORTACIONES_EN_CURSO", 0)]
    return [
        *importaciones,
        *_por_cuenta("DAS_PENDIENTES", {c: periodos._conteo(v).das for c, v in pendientes.items()}),
        _item("MES_NO_TERMINADO", int(not _mes_terminado(periodo, ahora))),
        _item("PERIODO_ANTERIOR_ABIERTO", int(periodos._anterior_abierto(s, periodo))),
        *_por_cuenta("ENTREGAS_SIN_TARIFA", {c: sum(p.sin_tarifa.values()) for c, p in partes.items()}),
        _item("REPARTIDORES_SIN_DOCUMENTO", resumen.repartidores_sin_documento),
        *_por_cuenta("MULTA_POR_CONFIRMAR", {c: int(_multa_por_confirmar(s, c, periodo)) for c in cuentas}),
        *_por_cuenta(
            "ENTREGAS_SIN_DA",
            {c: sum(1 for e in v if not e.entrega.da_normalizado) for c, v in pendientes.items()},
        ),
    ]


def verificar(s: Session, periodo: str, *, ahora: datetime) -> VerificacionCierreOut:
    """Verificación previa del cierre: la misma evaluación con la que `cerrar_mes` decide el 409.

    Sin candado (lectura); el cierre la repite bajo el candado. Un periodo CERRADO no tiene ítems.
    """
    _validar(periodo)
    fila = s.execute(PERIODO, {"p": periodo}).mappings().first()
    if fila is not None and fila["estado"] == "CERRADO":
        return VerificacionCierreOut(periodo=periodo, estado="CERRADO", puede_cerrar=False, items=[])
    items = _items(s, periodo, _cuentas_del_cierre(s, corte_del_periodo(periodo)), ahora=ahora)
    return VerificacionCierreOut(
        periodo=periodo,
        estado="ABIERTO",
        puede_cerrar=all(i.cumplido for i in items if i.bloquea),
        items=items,
    )


# --- cierre ---------------------------------------------------------------------------------------------


def _congelado(s: Session, fila: Any) -> CierreMesOut:
    huellas = s.execute(HUELLAS_CONGELADAS, {"p": fila["periodo"]}).mappings()
    return CierreMesOut(
        periodo=fila["periodo"],
        estado=fila["estado"],
        cerrado_en=fila["cerrado_en"],
        cerrado_por=fila["cerrado_por"],
        huella=fila["huella"],
        reportes=[HuellaReporteImile(cuenta_id=h["cuenta_id"], huella=h["huella"]) for h in huellas],
    )


def _salida(cerrado: PeriodoOut, huellas: Sequence[tuple[uuid.UUID, str]]) -> CierreMesOut:
    return CierreMesOut(
        **cerrado.model_dump(),
        reportes=[HuellaReporteImile(cuenta_id=c, huella=h) for c, h in huellas],
    )


def cerrar_mes(s: Session, periodo: str, *, actor_id: uuid.UUID, ahora: datetime) -> CierreMesOut:
    """Cierra el periodo de liquidación y congela el reporte IMILE de cada cuenta, en una transacción.

    Orden: bloqueo → (si ya está CERRADO, lo congelado) → actor interno activo (403) → mes terminado y
    periodo anterior cerrado (errores de 1.4) → verificación previa de D-09 bajo el candado (409
    CIERRE_BLOQUEADO) → reportes al corte → `cerrar_periodo` con sus huellas → INSERT de los reportes →
    auditoría `MES_IMILE_CERRADO`. No hace commit.
    """
    _validar(periodo)
    s.execute(BLOQUEO_CIERRE)
    fila = s.execute(PERIODO, {"p": periodo}).mappings().first()
    if fila is not None and fila["estado"] == "CERRADO":
        return _congelado(s, fila)
    actor_interno(s, actor_id)
    if not _mes_terminado(periodo, ahora):
        raise PeriodoNoTerminado()  # antes de calcular nada sobre todas las cuentas
    if periodos._anterior_abierto(s, periodo):
        raise PeriodoAnteriorAbierto()
    corte = corte_del_periodo(periodo)
    cuentas = _cuentas_del_cierre(s, corte)
    bloqueos = [
        (i.codigo, i.cuenta_id, i.conteo)
        for i in _items(s, periodo, cuentas, ahora=ahora)
        if i.bloquea and not i.cumplido
    ]
    if bloqueos:
        raise CierreBloqueado(bloqueos)
    reportes = [(c, calcular_reporte(s, c, periodo, ahora=ahora)) for c in cuentas]
    huellas = [(c, huella_reporte(r)) for c, r in reportes]
    cerrado = periodos.cerrar_periodo(
        s, periodo, actor_id=actor_id, ahora=ahora, reportes_imile={str(c): h for c, h in huellas}
    )
    if reportes:
        s.execute(
            INSERTAR_REPORTE,
            [
                {
                    "c": c,
                    "p": periodo,
                    "corte": corte,
                    "reporte": _congelar(r, ahora).model_dump_json(),
                    "huella": h,
                    "actor": actor_id,
                    "ahora": ahora,
                }
                for (c, r), (_, h) in zip(reportes, huellas, strict=True)
            ],
        )
    auditar(
        s,
        actor_id=actor_id,
        accion="MES_IMILE_CERRADO",
        objeto="reportes_cierre_imile",
        objeto_id=None,
        antes=None,
        despues={"periodo": periodo, "huellas": {str(c): h for c, h in huellas}},
        motivo=None,
    )
    return _salida(cerrado, huellas)


def _congelar(reporte: ReporteImile, ahora: datetime) -> ReporteImile:
    """El reporte con `aviso.congelado_en`; la huella no lo incluye."""
    aviso = reporte.aviso.model_copy(update={"congelado_en": ahora.astimezone(UTC)})
    return reporte.model_copy(update={"aviso": aviso})


# --- lectura --------------------------------------------------------------------------------------------


def _verificar_reporte(periodo: str, cuenta_id: uuid.UUID, fila: Any, totales: Any) -> None:
    """La huella recalculada del JSON congelado debe ser la de la fila y la encadenada en el periodo; si no,
    aviso a Sentry sin valores (solo el periodo) y error (T-01.5-08, T-01.5-12)."""
    encadenadas = (totales or {}).get("reportes_imile") or {}
    if not (_huella(fila["reporte"]) == fila["huella"] == encadenadas.get(str(cuenta_id))):
        sentry_sdk.capture_message(
            "imile: huella de reporte de cierre no coincide", level="error", tags={"periodo": periodo}
        )
        raise IntegridadReporte()


def obtener_reporte(
    s: Session, periodo: str, cuenta_id: uuid.UUID, *, ahora: datetime
) -> ReporteCierreImileOut:
    """BORRADOR calculado al corte si el periodo está abierto; CERRADO desde lo congelado (huella verificada).

    Un periodo CERRADO nunca se recalcula: importar entregas del mes después del cierre no cambia lo leído.
    """
    corte = corte_del_periodo(periodo)
    mes_terminado = _mes_terminado(periodo, ahora)
    periodo_fila = s.execute(PERIODO, {"p": periodo}).mappings().first()
    if periodo_fila is None or periodo_fila["estado"] != "CERRADO":
        return ReporteCierreImileOut(
            periodo=periodo,
            cuenta_id=cuenta_id,
            estado="BORRADOR",
            mes_terminado=mes_terminado,
            corte=corte,
            huella=None,
            congelado_en=None,
            cerrado_por=None,
            reporte=calcular_reporte(s, cuenta_id, periodo, ahora=ahora),
        )
    fila = s.execute(REPORTE_CONGELADO, {"c": cuenta_id, "p": periodo}).mappings().first()
    if fila is None:
        raise ReporteNoExiste()
    _verificar_reporte(periodo, cuenta_id, fila, periodo_fila["totales"])
    return ReporteCierreImileOut(
        periodo=periodo,
        cuenta_id=cuenta_id,
        estado="CERRADO",
        mes_terminado=mes_terminado,
        corte=corte,
        huella=fila["huella"],
        congelado_en=fila["cerrado_en"],
        cerrado_por=fila["cerrado_por"],
        reporte=ReporteImile.model_validate(fila["reporte"]),
    )
