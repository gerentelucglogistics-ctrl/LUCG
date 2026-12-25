"""Emitir y congelar el reporte diario de una cuenta (D-05, D-06, D-08, D-09, D-17, D-19 de 4.2, ADR-036).

`emitir` escribe en una sola transacción el reporte, sus eventos informados, el reconteo y, si tiene
contenido, la notificación de su correo. No confirma ni fija el aislamiento: quien emite abre
`sesion_de_foto`, para que cálculo y reconteo lean la misma foto. La garantía de un reporte por cuenta y día
es `unique (cuenta_id, dia)`; la de un movimiento en un solo reporte, el `evento_id` único de los informados.

Si otra transacción emite a la vez, la perdedora falla y no deja nada: con el mismo día, error de
serialización (pasajero, `conexion_caida`); con otro día de la cuenta y algún evento en común, la unicidad de
los informados. Repetirla es seguro.
"""

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

import sentry_sdk
from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal, fijar_contexto
from app.modules.envios.plazos import BOGOTA
from app.modules.recepcion import notificaciones
from app.modules.recepcion.contenido import huella
from app.modules.reportes.activacion import cuentas_activas, inicio_del_tramo, ultimos_dias
from app.modules.reportes.calculo_diario import CalculoDiario, calcular_diario
from app.modules.reportes.contenido import ContenidoDiario
from app.modules.reportes.errores import DiaNoTerminado
from app.modules.reportes.reconteo import comparar, recontar

#: Hora de Bogotá desde la que sale el reporte del día anterior (D-06).
HORA_REPORTE = 7
#: Hasta cuántos días atrás se emite el último día de un tramo cerrado.
DIAS_RECUPERACION = 7
#: Hasta cuántos días atrás se avisa de uno que ya no se va a emitir.
DIAS_AVISO = 30
_ESPERA_RECONTEO = timedelta(minutes=10)

_HORA_BASE = text("select clock_timestamp()")
_EXISTENTE = text(
    "select id, con_contenido from app.reportes_diarios where cuenta_id = :cuenta and dia = :dia"
)
_INSERTAR = text(
    "insert into app.reportes_diarios (cuenta_id, dia, contenido, huella, totales, con_contenido,"
    " datos_hasta, datos_incompletos, emitido_en) values (:cuenta, :dia, cast(:contenido as jsonb), :huella,"
    " cast(:totales as jsonb), :con_contenido, :datos_hasta, :incompletos, :emitido_en)"
    " on conflict (cuenta_id, dia) do nothing returning id"
)
_INFORMAR = text(
    "insert into app.reporte_diario_eventos (evento_id, reporte_id, cuenta_id)"
    " values (:evento, :reporte, :cuenta)"
)
_EMITIDOS = text("select cuenta_id, dia from app.reportes_diarios where dia >= :desde")
_POR_RECONTAR = text("select contenido from app.reportes_diarios where id = :id and reconteo is null")
_GUARDAR_RECONTEO = text(
    "update app.reportes_diarios set reconteo = cast(:reconteo as jsonb), reconteo_en = clock_timestamp()"
    " where id = :id and reconteo is null"
)
_SIN_RECONTEO = text(
    "select id from app.reportes_diarios where reconteo is null and emitido_en < :antes order by emitido_en"
)


@dataclass(frozen=True)
class Emision:
    """`nuevo` falso: el día ya tenía reporte y no se cambió nada."""

    reporte_id: uuid.UUID
    nuevo: bool
    con_contenido: bool


@contextmanager
def sesion_de_foto() -> Iterator[Session]:
    """Transacción `REPEATABLE READ` con el contexto de sistema; confirma al salir sin error.

    El nivel se fija antes que cualquier consulta, también antes del contexto: la foto se toma con la primera.
    """
    with SessionLocal() as s, s.begin():
        s.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        fijar_contexto(s, None)
        yield s


def hora_de_la_base(s: Session) -> datetime:
    hora: datetime = s.execute(_HORA_BASE).scalar_one()
    return hora


def cierre_del_dia(dia: date) -> datetime:
    """El último instante del día de Bogotá `dia`."""
    return datetime.combine(dia + timedelta(days=1), time.min, BOGOTA) - timedelta(microseconds=1)


# --- a quién y qué día ---------------------------------------------------------------------------------


def _sin_reporte(
    s: Session, candidatos: list[tuple[uuid.UUID, date]], desde: date
) -> list[tuple[uuid.UUID, date]]:
    """Los (cuenta, día) sin fila en `reportes_diarios`; `desde`: el día más viejo de los candidatos."""
    emitidos = {(f.cuenta_id, f.dia) for f in s.execute(_EMITIDOS, {"desde": desde})}
    return [c for c in candidatos if c not in emitidos]


def por_emitir(s: Session, *, ahora: datetime) -> list[tuple[uuid.UUID, date]]:
    """Los (cuenta, día) que hay que emitir, del día más viejo al más nuevo; vacía antes de las 07:00.

    Ayer, de las cuentas activas ayer; y el último día de cada tramo cerrado de la última semana que nunca
    salió (D-09). Anteayer de una cuenta que sigue activa no se recupera: sus movimientos salen en el de ayer.
    """
    local = ahora.astimezone(BOGOTA)
    if local.hour < HORA_REPORTE:
        return []
    ayer = local.date() - timedelta(days=1)
    desde = local.date() - timedelta(days=DIAS_RECUPERACION)
    candidatos = [(cuenta, ayer) for cuenta in cuentas_activas(s, ayer)]
    candidatos += ultimos_dias(s, desde, ayer - timedelta(days=1))
    return sorted(_sin_reporte(s, candidatos, desde), key=lambda c: (c[1], c[0]))


def dias_perdidos(s: Session, *, ahora: datetime) -> int:
    """Cuántos últimos días de tramo de los últimos `DIAS_AVISO` ya no se van a emitir."""
    hoy = ahora.astimezone(BOGOTA).date()
    desde = hoy - timedelta(days=DIAS_AVISO)
    viejos = ultimos_dias(s, desde, hoy - timedelta(days=DIAS_RECUPERACION + 1))
    return len(_sin_reporte(s, viejos, desde))


# --- emisión -------------------------------------------------------------------------------------------


def emitir(s: Session, cuenta_id: uuid.UUID, dia: date, *, ahora: datetime) -> Emision | None:
    """Congela el reporte de `dia` con lo registrado hasta `ahora`.

    None si la cuenta no estaba activa ese día. Si el reporte ya existe, lo devuelve sin tocar nada.
    `DiaNoTerminado` si `ahora` no pasa del cierre del día. No confirma.
    """
    if ahora <= cierre_del_dia(dia):
        raise DiaNoTerminado()
    if cuenta_id not in cuentas_activas(s, dia):
        return None
    clave = {"cuenta": cuenta_id, "dia": dia}
    if existente := s.execute(_EXISTENTE, clave).mappings().first():
        return _ya_emitido(existente)

    calculo = calcular_diario(
        s, cuenta_id, dia, ahora=ahora, telefono=get_settings().telefono_de_coordinacion
    )
    reporte_id = _insertar(s, calculo)
    if reporte_id is None:  # otra transacción lo confirmó entre la lectura y el insert
        return _ya_emitido(s.execute(_EXISTENTE, clave).mappings().one())
    contenido = calculo.contenido
    if calculo.eventos_informados:
        s.execute(
            _INFORMAR,
            [
                {"evento": evento, "reporte": reporte_id, "cuenta": cuenta_id}
                for evento in calculo.eventos_informados
            ],
        )
    _recontar(s, reporte_id, contenido)
    _avisar(s, calculo, ahora)
    con_contenido = _con_contenido(contenido)
    if con_contenido:  # D-08: un día sin contenido no tiene correo
        notificaciones.crear_notificacion_reporte(s, reporte_id=reporte_id, cuenta_id=cuenta_id)
    return Emision(reporte_id, nuevo=True, con_contenido=con_contenido)


def _ya_emitido(fila: RowMapping) -> Emision:
    return Emision(fila["id"], nuevo=False, con_contenido=fila["con_contenido"])


def _con_contenido(contenido: ContenidoDiario) -> bool:
    """D-08: sin movimientos ni pendientes no hay correo ni Excel."""
    return bool(contenido.movimientos or contenido.pendientes)


def _insertar(s: Session, calculo: CalculoDiario) -> uuid.UUID | None:
    contenido = calculo.contenido
    # El mismo dict da la huella y el JSON congelado.
    datos = contenido.model_dump(mode="json")
    reporte_id: uuid.UUID | None = s.execute(
        _INSERTAR,
        {
            "cuenta": contenido.cuenta.id,
            "dia": contenido.dia,
            "contenido": json.dumps(datos),
            "huella": huella(datos),
            "totales": json.dumps(datos["totales"]),
            "con_contenido": _con_contenido(contenido),
            "datos_hasta": contenido.datos_hasta,
            "incompletos": contenido.aviso_datos is not None,
            "emitido_en": contenido.emitido_en,
        },
    ).scalar_one_or_none()
    return reporte_id


def _avisar(s: Session, calculo: CalculoDiario, ahora: datetime) -> None:
    """Sentry, solo con tipos de error, conteos e ids internos (T-4.2-28)."""
    contenido = calculo.contenido
    cuenta, dia = contenido.cuenta.id, contenido.dia
    if calculo.errores:
        sentry_sdk.capture_message(
            "reportes: historias que no se pueden leer",
            level="warning",
            tags={
                "cuenta_id": str(cuenta),
                "tipos": ",".join(sorted(set(calculo.errores))),
                "envios": str(len(calculo.errores)),
            },
        )
    # Solo al emitir el de ayer: un día recuperado más tarde no dice nada del anterior.
    anterior = dia - timedelta(days=1)
    if (
        dia == ahora.astimezone(BOGOTA).date() - timedelta(days=1)
        and cuenta in cuentas_activas(s, anterior)
        and not s.execute(_EXISTENTE, {"cuenta": cuenta, "dia": anterior}).first()
    ):
        sentry_sdk.capture_message(
            "reportes: cuenta activa sin el reporte del día anterior",
            level="warning",
            tags={"cuenta_id": str(cuenta), "dia": anterior.isoformat()},
        )


# --- reconteo (D-17) -----------------------------------------------------------------------------------


def _recontar(s: Session, reporte_id: uuid.UUID, contenido: ContenidoDiario) -> None:
    """Cuenta otra vez y guarda el resultado en un savepoint: si falla, avisa y el reporte queda sin él."""
    try:
        with s.begin_nested():
            inicio = inicio_del_tramo(s, contenido.cuenta.id, contenido.dia)
            if inicio is None:
                raise ValueError("sin tramo activo")
            conteo = recontar(
                s,
                contenido.cuenta.id,
                inicio_tramo=inicio,
                cierre=cierre_del_dia(contenido.dia),
                datos_hasta=contenido.datos_hasta,
                dia=contenido.dia,
            )
            resultado = comparar(contenido, conteo).model_dump(mode="json")
            s.execute(_GUARDAR_RECONTEO, {"id": reporte_id, "reconteo": json.dumps(resultado)})
    except Exception as e:
        sentry_sdk.capture_message(
            f"reportes: reconteo fallido ({type(e).__name__})",
            level="warning",
            tags={"reporte_id": str(reporte_id)},
        )


def recontar_pendiente(s: Session, reporte_id: uuid.UUID) -> None:
    """Repite el reconteo de un reporte que quedó sin él, acotado a sus `datos_hasta`. No confirma.

    Si ya lo tiene, no hace nada. Es otra foto: un evento confirmado tarde puede dar una diferencia que no
    existía al emitir (ADR-036 §7).
    """
    guardado = s.execute(_POR_RECONTAR, {"id": reporte_id}).scalar_one_or_none()
    if guardado is not None:
        _recontar(s, reporte_id, ContenidoDiario.model_validate(guardado))


def sin_reconteo(s: Session, *, ahora: datetime) -> list[uuid.UUID]:
    """Reportes emitidos hace más de diez minutos que siguen sin reconteo, del más viejo al más nuevo."""
    return list(s.execute(_SIN_RECONTEO, {"antes": ahora - _ESPERA_RECONTEO}).scalars())
