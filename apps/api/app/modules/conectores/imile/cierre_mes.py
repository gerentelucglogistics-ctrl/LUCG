"""Cierre de mes IMILE: cierra el periodo de liquidación y congela el reporte IMILE de cada cuenta en la misma
transacción (fase 1.5; D-06..D-10, ADR-018).

- `cerrar_mes` es la única vía de cierre (CLI de 1.4, HTTP de 1.4 y HTTP de 1.5): toma el bloqueo exclusivo
  `liquidacion:periodos` (`periodos.BLOQUEO_CIERRE`), valida el actor contra `app.usuarios` (R14), el mes
  terminado y el periodo anterior cerrado (una vez), clasifica las entregas UNA vez sobre la unión de las
  cuentas del reporte y de la liquidación, evalúa con eso la verificación previa de D-09 para TODAS las
  cuentas bajo el candado (Pitfall 3; 409 CIERRE_BLOQUEADO), calcula los reportes, congela la liquidación con
  `periodos.cerrar_con` y `totales.reportes_imile = {cuenta_id: huella}` en el mismo UPDATE, inserta un
  reporte por cuenta y audita `MES_IMILE_CERRADO`. Si el insert falla, el rollback deja el periodo ABIERTO
  (T-01.5-09).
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
- La huella es sha256 del JSON canónico del reporte entero: el aviso se mide dentro del periodo hasta el
  corte (nada del mes siguiente lo mueve) y la hora del congelado vive en la fila (`cerrado_en`), no en el
  JSON. Así el borrador y lo congelado coinciden.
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
from app.modules.envios.consulta import entregas_para_cargos
from app.modules.envios.errores import ReglasContratoInvalidas
from app.modules.envios.esquemas import CLAVE_SERVIDOR
from app.modules.envios.estados import TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.seguimiento import FilaCorte, al_corte, aviso_datos, total_multa
from app.modules.envios.servicio import contratos_vigentes, reglas_del_contrato
from app.modules.envios.vencimientos import leer_config_multa
from app.modules.liquidacion import calculo, periodos
from app.modules.liquidacion.actor import actor_interno
from app.modules.liquidacion.auditoria import auditar
from app.modules.liquidacion.cargos_servicio import repartidor_de
from app.modules.liquidacion.errores import PeriodoAnteriorAbierto, PeriodoNoTerminado
from app.modules.liquidacion.esquemas import PeriodoOut

# ADR-030 §4: _servidor no implica conflicto; se excluyen solo los eventos con `_servidor.conflicto`. El corte
# se mide con la hora efectiva (D-17 de 3.3), no con la columna `hora_dispositivo` sola.
CUENTAS_DEL_CIERRE = text(
    "select c.id from app.cuentas c where exists (select 1 from app.eventos v"
    " where v.cuenta_id = c.id and v.tipo = any(cast(:tipos as app.tipo_evento[]))"
    " and (v.payload -> cast(:clave as text) -> 'conflicto') is null and app.hora_efectiva(v) <= :corte)"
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


def corte_del_periodo(periodo: str) -> datetime:
    """Último instante del mes en Bogotá, en UTC (D-08, regla 7)."""
    periodos.validar(periodo)
    return inicio_del_periodo(calculo.periodo_siguiente(periodo)) - timedelta(microseconds=1)


def inicio_del_periodo(periodo: str) -> datetime:
    """Primer instante del mes en Bogotá, en UTC."""
    periodos.validar(periodo)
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


def _entregas_del_mes(s: Session, cuenta_id: uuid.UUID, periodo: str) -> EntregasMesImile:
    """Una por envío: la última IMILE_ENTREGA sin conflicto entre el inicio del periodo y el corte. Una
    entrega posterior al corte del mismo envío no saca la del mes: cerrar más tarde da el mismo reporte."""
    entregas = [
        e
        for e in entregas_para_cargos(
            s, cuenta_id, desde=inicio_del_periodo(periodo), hasta=corte_del_periodo(periodo)
        )
        if e.ultima
    ]
    equivalencias = _equivalencias(s, cuenta_id)
    municipios = Counter(e.municipio_codigo for e in entregas)
    conteo: Counter[tuple[ClaseRepartidorImile, uuid.UUID | None]] = Counter()
    das: dict[tuple[ClaseRepartidorImile, uuid.UUID | None], set[str]] = {}
    nombres: dict[uuid.UUID | None, str | None] = {None: None}
    for e in entregas:
        eq = equivalencias.get(e.da_normalizado) if e.da_normalizado else None
        destino = repartidor_de(eq)  # la misma regla de la liquidación (Pitfall 4)
        clave: tuple[ClaseRepartidorImile, uuid.UUID | None]
        if isinstance(destino, str):
            clave = (destino, None)
        else:
            clave = ("LIQUIDABLE", destino)
            nombres[destino] = None if eq is None else eq.nombre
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


def calcular_reporte(s: Session, cuenta_id: uuid.UUID, periodo: str, *, ahora: datetime) -> ReporteImile:
    """Reporte IMILE de la cuenta en el periodo, medido al corte (o a `ahora` si el mes no ha terminado).

    El aviso (última entrega y última importación de entregas) se mide dentro del periodo hasta la misma
    referencia: lo del mes siguiente no lo mueve, así que entra entero en la huella.
    """
    corte = corte_del_periodo(periodo)
    referencia = min(corte, ahora)
    inicio = inicio_del_periodo(periodo)
    c = al_corte(s, cuenta_id, corte=referencia, periodo_desde=inicio)
    return ReporteImile(
        periodo=periodo,
        corte=corte,
        entregas=_entregas_del_mes(s, cuenta_id, periodo),
        pendientes_al_corte=c.pendientes,
        vencidos=[_fila(f) for f in c.vencidos],
        tarde=[_fila(f) for f in c.tarde],
        multa=total_multa(c.config, [*c.vencidos, *c.en_devolucion, *c.tarde]),
        aviso=aviso_datos(s, cuenta_id, ahora=referencia, desde=inicio, hasta=referencia),
        vencidos_en_devolucion=[_fila(f) for f in c.en_devolucion],
    )


def _huella(datos: Mapping[str, Any]) -> str:
    """sha256 del JSON canónico del reporte entero (sort_keys, sin espacios; montos y horas ya como texto)."""
    canonico = json.dumps(datos, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonico.encode()).hexdigest()


def huella_reporte(reporte: ReporteImile) -> str:
    return _huella(reporte.model_dump(mode="json"))


# --- verificación previa (D-09) -------------------------------------------------------------------------

_BLOQUEANTES: frozenset[CodigoVerificacion] = frozenset(
    {"IMPORTACIONES_EN_CURSO", "DAS_PENDIENTES", "MES_NO_TERMINADO", "PERIODO_ANTERIOR_ABIERTO"}
)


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


def _multas_por_confirmar(s: Session, cuentas: Sequence[uuid.UUID], periodo: str) -> dict[uuid.UUID, int]:
    """1 por cuenta cuyo contrato vigente en la fecha de Bogotá del corte no tiene la multa cargada (D-06 de
    1.3); los contratos de todas las cuentas salen de una sola lectura."""
    contratos = contratos_vigentes(s, cuentas, en=corte_del_periodo(periodo).astimezone(BOGOTA).date())
    try:
        return {
            c: int(leer_config_multa(reglas_del_contrato(contratos.get(c))).por_confirmar) for c in cuentas
        }
    except ValueError:
        raise ReglasContratoInvalidas("la multa o el flete del contrato están mal formados") from None


@dataclass(frozen=True)
class _Cuentas:
    """Cuentas del reporte IMILE, de la liquidación y la clasificación de entregas (una por cuenta de la
    unión), calculadas una sola vez para la verificación previa y para el cierre."""

    del_reporte: list[uuid.UUID]
    de_liquidacion: list[uuid.UUID]
    partes: dict[uuid.UUID, periodos.Parcial]


def _cuentas(s: Session, periodo: str) -> _Cuentas:
    del_reporte = _cuentas_del_cierre(s, corte_del_periodo(periodo))
    de_liquidacion = periodos.cuentas_del_periodo(s, periodo)
    union = sorted(set(del_reporte) | set(de_liquidacion), key=lambda c: c.int)
    return _Cuentas(del_reporte, de_liquidacion, periodos.parciales(s, periodo, union))


def _items(
    s: Session, periodo: str, cuentas: _Cuentas, *, mes_terminado: bool, anterior_abierto: bool
) -> list[ItemVerificacionOut]:
    """Los ítems de la verificación previa para todas las cuentas del cierre (Pitfall 3), en orden fijo:
    primero los que bloquean, luego los avisos."""
    en_curso: dict[uuid.UUID, list[ImportacionEnCursoOut]] = {}
    for f in s.execute(IMPORTACIONES_EN_CURSO).mappings():
        en_curso.setdefault(f["cuenta_id"], []).append(ImportacionEnCursoOut.model_validate(dict(f)))
    partes = cuentas.partes
    pendientes = {c: p.clases.get("PENDIENTE", []) for c, p in partes.items()}
    importaciones = [
        _item("IMPORTACIONES_EN_CURSO", len(v), c, v)
        for c, v in sorted(en_curso.items(), key=lambda x: x[0].int)
    ] or [_item("IMPORTACIONES_EN_CURSO", 0)]
    return [
        *importaciones,
        *_por_cuenta("DAS_PENDIENTES", {c: periodos.conteo(v).das for c, v in pendientes.items()}),
        _item("MES_NO_TERMINADO", int(not mes_terminado)),
        _item("PERIODO_ANTERIOR_ABIERTO", int(anterior_abierto)),
        *_por_cuenta("ENTREGAS_SIN_TARIFA", {c: sum(p.sin_tarifa.values()) for c, p in partes.items()}),
        _item(
            "REPARTIDORES_SIN_DOCUMENTO",
            periodos.repartidores_sin_documento(s, periodos.suma(partes.values())),
        ),
        *_por_cuenta("MULTA_POR_CONFIRMAR", _multas_por_confirmar(s, cuentas.del_reporte, periodo)),
        *_por_cuenta(
            "ENTREGAS_SIN_DA",
            {c: sum(1 for e in v if not e.entrega.da_normalizado) for c, v in pendientes.items()},
        ),
    ]


def verificar(s: Session, periodo: str, *, ahora: datetime) -> VerificacionCierreOut:
    """Verificación previa del cierre: la misma evaluación con la que `cerrar_mes` decide el 409.

    Sin candado (lectura); el cierre la repite bajo el candado. Un periodo CERRADO no tiene ítems.
    """
    periodos.validar(periodo)
    fila = s.execute(periodos.PERIODO, {"p": periodo}).mappings().first()
    if fila is not None and fila["estado"] == "CERRADO":
        return VerificacionCierreOut(periodo=periodo, estado="CERRADO", puede_cerrar=False, items=[])
    items = _items(
        s,
        periodo,
        _cuentas(s, periodo),
        mes_terminado=periodos.mes_terminado(periodo, ahora),
        anterior_abierto=periodos.anterior_abierto(s, periodo),
    )
    return VerificacionCierreOut(
        periodo=periodo,
        estado="ABIERTO",
        puede_cerrar=all(i.cumplido for i in items if i.bloquea),
        items=items,
    )


# --- cierre ---------------------------------------------------------------------------------------------


def _salida(periodo: PeriodoOut, huellas: Sequence[tuple[uuid.UUID, str]]) -> CierreMesOut:
    return CierreMesOut(
        **periodo.model_dump(),
        reportes=[HuellaReporteImile(cuenta_id=c, huella=h) for c, h in huellas],
    )


def _congelado(s: Session, fila: Any) -> CierreMesOut:
    huellas = s.execute(HUELLAS_CONGELADAS, {"p": fila["periodo"]}).all()
    return _salida(periodos.periodo_out(fila), [(c, h) for c, h in huellas])


def cerrar_mes(s: Session, periodo: str, *, actor_id: uuid.UUID, ahora: datetime) -> CierreMesOut:
    """Cierra el periodo de liquidación y congela el reporte IMILE de cada cuenta, en una transacción.

    Orden: bloqueo → (si ya está CERRADO, lo congelado) → actor interno activo (403) → mes terminado y
    periodo anterior cerrado (errores de 1.4) → clasificación de entregas, una vez → verificación previa de
    D-09 bajo el candado (409 CIERRE_BLOQUEADO) → reportes al corte → `periodos.cerrar_con` con sus huellas
    → INSERT de los reportes → auditoría `MES_IMILE_CERRADO`. No hace commit.
    """
    periodos.validar(periodo)
    s.execute(periodos.BLOQUEO_CIERRE)
    fila = s.execute(periodos.PERIODO, {"p": periodo}).mappings().first()
    if fila is not None and fila["estado"] == "CERRADO":
        return _congelado(s, fila)
    actor_interno(s, actor_id)
    if not periodos.mes_terminado(periodo, ahora):
        raise PeriodoNoTerminado()  # antes de calcular nada sobre todas las cuentas
    if periodos.anterior_abierto(s, periodo):
        raise PeriodoAnteriorAbierto()
    cuentas = _cuentas(s, periodo)
    bloqueos = [
        (i.codigo, i.cuenta_id, i.conteo)
        for i in _items(s, periodo, cuentas, mes_terminado=True, anterior_abierto=False)
        if i.bloquea and not i.cumplido
    ]
    if bloqueos:
        raise CierreBloqueado(bloqueos)
    # Cada reporte se serializa una vez: el mismo dict da la huella y el JSON congelado.
    datos = [
        (c, calcular_reporte(s, c, periodo, ahora=ahora).model_dump(mode="json")) for c in cuentas.del_reporte
    ]
    huellas = [(c, _huella(d)) for c, d in datos]
    cerrado = periodos.cerrar_con(
        s,
        periodo,
        {c: cuentas.partes[c] for c in cuentas.de_liquidacion},
        actor_id=actor_id,
        ahora=ahora,
        reportes_imile={str(c): h for c, h in huellas},
    )
    if datos:
        corte = corte_del_periodo(periodo)
        s.execute(
            INSERTAR_REPORTE,
            [
                {
                    "c": c,
                    "p": periodo,
                    "corte": corte,
                    "reporte": json.dumps(d),
                    "huella": h,
                    "actor": actor_id,
                    "ahora": ahora,
                }
                for (c, d), (_, h) in zip(datos, huellas, strict=True)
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
    mes_terminado = periodos.mes_terminado(periodo, ahora)
    periodo_fila = s.execute(periodos.PERIODO, {"p": periodo}).mappings().first()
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
