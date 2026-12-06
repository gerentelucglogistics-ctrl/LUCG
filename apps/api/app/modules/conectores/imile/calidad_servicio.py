"""Hallazgos de calidad persistidos por (cuenta, día de Bogotá) (R25; D-11, D-12, D-14 de 1.3).

Tabla derivada y recalculable: un hallazgo no es un evento ni una proyección (D-11, ADR-011) y recalcular
nunca escribe eventos ni marcas (regla 3: solo `registrar_evento` escribe eventos). Cada recalculo reemplaza
completos los hallazgos del día y deja constancia en el registro de cálculos (huella de los umbrales,
hallazgos y marca de agua de los eventos leídos: entregas, llegadas y mayor hora_servidor; ADR-015).

ADR-006: este módulo no lee las tablas de envíos con SQL propio. Las entregas salen de `envios.consulta` y
las reglas, de `envios.servicio.reglas_vigentes`. Solo escribe sus dos tablas: `app.hallazgos_calidad` y
`app.calculos_calidad`. En 1.3 solo se detecta y se lista (D-14): no hay revisión ni descarte.
"""

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import sentry_sdk
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import fijar_contexto
from app.modules.conectores.imile.calidad import (
    ControlCalidad,
    EntregaEvaluada,
    UmbralesCalidad,
    evaluar,
    huella_umbrales,
    umbrales_efectivos,
)
from app.modules.conectores.imile.errores import ImportacionNoEncontrada
from app.modules.conectores.imile.esquemas_calidad import HallazgoOut, PaginaHallazgosOut
from app.modules.conectores.imile.normalizacion import normalizar_texto
from app.modules.envios.consulta import (
    MarcaEventos,
    dias_de_entrega,
    dias_imile_desde,
    entregas_imile_del_dia,
    entregas_por_dia,
    guias_aliado,
    marca_de,
    marcas_por_dia,
)
from app.modules.envios.errores import ReglasContratoInvalidas
from app.modules.envios.servicio import contratos_vigentes, reglas_del_contrato, reglas_vigentes

_BLOQUEO = text("select pg_advisory_xact_lock(hashtextextended(:k, 0))")
_BORRAR_DIA = text("delete from app.hallazgos_calidad where cuenta_id = :c and dia = :d")
_INSERTAR = text(
    "insert into app.hallazgos_calidad"
    " (cuenta_id, envio_id, evento_id, dia, control, da_normalizado, detalle)"
    " values (:c, :envio_id, :evento_id, :dia, :control, :da, cast(:detalle as jsonb))"
)
_REGISTRAR_CALCULO = text(
    "insert into app.calculos_calidad"
    " (cuenta_id, dia, huella_umbrales, entregas, llegadas, marca_eventos, hallazgos)"
    " values (:c, :d, :huella, :entregas, :llegadas, :marca, :hallazgos)"
    " on conflict (cuenta_id, dia) do update set huella_umbrales = excluded.huella_umbrales,"
    " entregas = excluded.entregas, llegadas = excluded.llegadas, marca_eventos = excluded.marca_eventos,"
    " hallazgos = excluded.hallazgos, calculado_en = now()"
)

# Tablas propias del conector: la importación y sus filas (de ahí salen la cuenta y los envíos tocados).
_CUENTA_IMPORTACION = text("select cuenta_id from app.importaciones where id = :id")
_ENVIOS_IMPORTACION = text(
    "select distinct envio_id from app.importacion_filas where importacion_id = :id"
    " and resultado in ('creada', 'aplicada', 'conflicto') and envio_id is not null"
)
# Por cuenta: la marca de agua más reciente ya calculada (acota la búsqueda del periódico) y las huellas
# registradas (si alguna difiere de la actual, cambiaron los umbrales y se revisan todos los días).
_RESUMEN_POR_CUENTA = text(
    "select cuenta_id, max(marca_eventos), array_agg(distinct huella_umbrales)"
    " from app.calculos_calidad group by cuenta_id"
)
_CALCULOS_DE_DIAS = text(
    "select dia, huella_umbrales, entregas, llegadas, marca_eventos from app.calculos_calidad"
    " where cuenta_id = :c and dia = any(:dias)"
)

#: Holgura de la ventana del periódico respecto de la marca de agua más reciente de la cuenta. hora_servidor
#: es el inicio de la transacción que insertó el evento (now()), no su commit: una importación larga, o una
#: que termina mientras se calcula otro día, deja eventos «más viejos» que una marca ya registrada. La
#: holgura cubre esa transacción, la cadencia de 15 min y la cola del worker.
MARGEN_REVISION = timedelta(hours=6)

# Lista de hallazgos: filtros opcionales con binds (sin SQL armado). Los conteos usan los mismos filtros salvo
# el de control; la página, todos.
_CONTEOS = text(
    "select h.control, count(*) from app.hallazgos_calidad h where h.cuenta_id = :c"
    " and (cast(:dia as date) is null or h.dia = :dia)"
    " and (cast(:desde as date) is null or h.dia >= :desde)"
    " and (cast(:hasta as date) is null or h.dia <= :hasta)"
    " and (cast(:da as text) is null or h.da_normalizado = :da)"
    " group by h.control"
)
_PAGINA = text(
    "select h.id, h.envio_id, h.evento_id, h.dia, h.control, h.da_normalizado, h.detalle, h.calculado_en"
    " from app.hallazgos_calidad h where h.cuenta_id = :c"
    " and (cast(:control as text) is null or h.control = :control)"
    " and (cast(:dia as date) is null or h.dia = :dia)"
    " and (cast(:desde as date) is null or h.dia >= :desde)"
    " and (cast(:hasta as date) is null or h.dia <= :hasta)"
    " and (cast(:da as text) is null or h.da_normalizado = :da)"
    " order by h.dia, h.control, h.evento_id limit :limite offset :posicion"
)
_RESUMEN_CALCULOS = text(
    "select max(calculado_en) as calculado_hasta, count(*) as dias"
    " from app.calculos_calidad where cuenta_id = :c"
)


@dataclass(frozen=True)
class ResultadoRecalculo:
    cuenta_id: uuid.UUID
    dia: date
    entregas: int
    hallazgos: int


def _umbrales_de(reglas: Mapping[str, Any]) -> UmbralesCalidad:
    """Umbrales efectivos de las reglas de un contrato (sin `controles_calidad`, los de D-12).

    Inválidos → ReglasContratoInvalidas, con un mensaje que no repite los valores del contrato.
    """
    try:
        return umbrales_efectivos(reglas)
    except ValueError:
        raise ReglasContratoInvalidas("controles_calidad inválido") from None


def _umbrales(s: Session, cuenta_id: uuid.UUID) -> UmbralesCalidad:
    """Umbrales efectivos del contrato vigente (sin contrato, los de D-12)."""
    return _umbrales_de(reglas_vigentes(s, cuenta_id))


def recalcular_dia(s: Session, cuenta_id: uuid.UUID, dia: date) -> ResultadoRecalculo:
    """Reemplaza los hallazgos de (cuenta, día de Bogotá) y registra el cálculo; hace commit.

    Contexto de sistema y bloqueo por (cuenta, día) dentro de la transacción: dos recalculos del mismo día
    se serializan. Con reglas inválidas no borra nada: revierte y lanza `ReglasContratoInvalidas`.
    """
    fijar_contexto(s, None)
    s.execute(_BLOQUEO, {"k": f"calidad:{cuenta_id}:{dia.isoformat()}"})
    try:
        umbrales = _umbrales(s, cuenta_id)
    except ReglasContratoInvalidas:
        s.rollback()
        raise
    leidas = entregas_imile_del_dia(s, cuenta_id, dia)
    marca = marca_de(leidas)  # misma sentencia que las entregas evaluadas: misma instantánea
    entregas = [
        EntregaEvaluada(e.evento_id, e.envio_id, e.hora, e.payload, e.municipio_llegada) for e in leidas
    ]
    hallazgos = evaluar(entregas, umbrales)
    s.execute(_BORRAR_DIA, {"c": cuenta_id, "d": dia})
    if hallazgos:
        s.execute(
            _INSERTAR,
            [
                {
                    "c": cuenta_id,
                    "envio_id": h.envio_id,
                    "evento_id": h.evento_id,
                    "dia": h.dia,
                    "control": h.control.value,
                    "da": h.da_normalizado,
                    "detalle": json.dumps(h.detalle),
                }
                for h in hallazgos
            ],
        )
    s.execute(
        _REGISTRAR_CALCULO,
        {
            "c": cuenta_id,
            "d": dia,
            "huella": huella_umbrales(umbrales),
            "entregas": marca.entregas,
            "llegadas": marca.llegadas,
            "marca": marca.marca,
            "hallazgos": len(hallazgos),
        },
    )
    s.commit()
    return ResultadoRecalculo(cuenta_id, dia, len(entregas), len(hallazgos))


def dias_con_entregas(
    s: Session, cuenta_id: uuid.UUID, *, desde: date | None = None, hasta: date | None = None
) -> list[date]:
    """Días de Bogotá con entregas IMILE de la cuenta (contexto de sistema), ordenados; rango incluido."""
    fijar_contexto(s, None)
    return list(entregas_por_dia(s, cuenta_id, desde=desde, hasta=hasta))  # ya ordenados por día (SQL)


def cuenta_de_importacion(s: Session, importacion_id: uuid.UUID) -> uuid.UUID:
    """Cuenta de la importación, en contexto de sistema; inexistente → ImportacionNoEncontrada."""
    fijar_contexto(s, None)
    cuenta: uuid.UUID | None = s.execute(_CUENTA_IMPORTACION, {"id": importacion_id}).scalar_one_or_none()
    if cuenta is None:
        raise ImportacionNoEncontrada()
    return cuenta


def dias_afectados(s: Session, importacion_id: uuid.UUID) -> tuple[uuid.UUID, list[date]]:
    """Cuenta de la importación y días de Bogotá a recalcular: los de las entregas de los envíos que tocó.

    Sirve para entregas y para llegadas (una llegada tardía cambia MUNICIPIO_DISTINTO). Cuentan las filas
    creada, aplicada o conflicto. Contexto de sistema; importación inexistente → ImportacionNoEncontrada.
    """
    cuenta = cuenta_de_importacion(s, importacion_id)
    envios = list(s.execute(_ENVIOS_IMPORTACION, {"id": importacion_id}).scalars())
    return cuenta, dias_de_entrega(s, envios)


def dias_por_revisar(s: Session) -> dict[uuid.UUID, list[date]]:
    """Días de Bogotá, por cuenta, con entregas IMILE cuyo cálculo falta o quedó desactualizado (ADR-015).

    Contexto de sistema. Desactualizado: la huella de los umbrales efectivos actuales o la marca de agua del
    día (entregas, llegadas de esos envíos y su mayor hora_servidor) no coinciden con lo registrado. Así
    también se repara una llegada tardía cuyo encolado se perdió (cambia MUNICIPIO_DISTINTO sin cambiar las
    entregas del día).

    Búsqueda acotada: de cada cuenta solo se miran los eventos con hora_servidor desde su marca de agua más
    reciente menos `MARGEN_REVISION`; una cuenta sin cálculos se mira completa, y una cuyos umbrales
    cambiaron, todos sus días. Una cuenta con reglas inválidas se omite y se avisa a Sentry solo con su id.
    """
    fijar_contexto(s, None)
    resumen = {c: (m, set(h)) for c, m, h in s.execute(_RESUMEN_POR_CUENTA)}
    desde: dict[uuid.UUID, datetime] = {c: m - MARGEN_REVISION for c, (m, _) in resumen.items() if m}
    candidatos = dias_imile_desde(s, desde)
    cuentas = sorted(set(candidatos) | set(resumen))
    contratos = contratos_vigentes(s, cuentas)
    pendientes: dict[uuid.UUID, list[date]] = {}
    for cuenta in cuentas:
        try:
            huella = huella_umbrales(_umbrales_de(reglas_del_contrato(contratos.get(cuenta))))
        except ReglasContratoInvalidas:
            sentry_sdk.capture_message(
                "calidad: reglas inválidas en una cuenta", level="warning", tags={"cuenta_id": str(cuenta)}
            )
            continue
        if cuenta in resumen and resumen[cuenta][1] != {huella}:
            dias = list(entregas_por_dia(s, cuenta))  # cambiaron los umbrales: todos los días
        else:
            dias = candidatos.get(cuenta, [])
        dias = _desactualizados(s, cuenta, huella, dias)
        if dias:
            pendientes[cuenta] = dias
    return pendientes


def _desactualizados(s: Session, cuenta: uuid.UUID, huella: str, dias: list[date]) -> list[date]:
    """Los `dias` sin cálculo o cuyo registro no coincide con la huella y la marca de agua actuales."""
    if not dias:
        return []
    actuales = marcas_por_dia(s, cuenta, dias)
    registrados = {
        dia: (h, MarcaEventos(e, n, m))
        for dia, h, e, n, m in s.execute(_CALCULOS_DE_DIAS, {"c": cuenta, "dias": dias})
    }
    vacia = MarcaEventos(0, 0, None)
    return [dia for dia in dias if registrados.get(dia) != (huella, actuales.get(dia, vacia))]


def listar_hallazgos(
    s: Session,
    cuenta_id: uuid.UUID,
    *,
    control: ControlCalidad | str | None = None,
    dia: date | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    da: str | None = None,
    posicion: int = 0,
    limite: int = 100,
) -> PaginaHallazgosOut:
    """Página de hallazgos de la cuenta con el contexto RLS de `s` (D-14..D-16; solo lectura).

    Filtros opcionales por control, día o rango de días (incluidos) y DA, normalizado como en la importación.
    Orden (día, control, evento). Sin revisión ni descarte en 1.3.
    """
    da_normalizado = (normalizar_texto(da) or None) if da is not None else None
    filtros = {"c": cuenta_id, "dia": dia, "desde": fecha_desde, "hasta": fecha_hasta, "da": da_normalizado}
    conteos = dict.fromkeys((c.value for c in ControlCalidad), 0)
    conteos.update({c: int(n) for c, n in s.execute(_CONTEOS, filtros)})
    codigo = None if control is None else str(control)
    total = sum(conteos.values()) if codigo is None else conteos.get(codigo, 0)
    filas = (
        s.execute(_PAGINA, {**filtros, "control": codigo, "limite": limite, "posicion": posicion})
        .mappings()
        .all()
    )
    guias = guias_aliado(s, list({f["envio_id"] for f in filas}))
    resumen = s.execute(_RESUMEN_CALCULOS, {"c": cuenta_id}).mappings().one()
    return PaginaHallazgosOut(
        total=total,
        posicion=posicion,
        limite=limite,
        items=[HallazgoOut(**f, guia=guias.get(f["envio_id"])) for f in filas],
        conteos_por_control=conteos,
        calculado_hasta=resumen["calculado_hasta"],
        dias_calculados=int(resumen["dias"]),
    )
