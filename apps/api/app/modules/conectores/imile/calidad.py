"""Controles de calidad sobre las entregas `IMILE_ENTREGA` (R25; D-11, D-12, D-13 de 1.3).

Capa pura, sin base de datos: recibe las entregas ya leídas (sin conflicto) y los umbrales efectivos del
contrato, y devuelve hallazgos. No escribe eventos ni toca `envios.marcas` (D-11, regla 3): el plan 05
persiste el resultado en `app.hallazgos_calidad`, recalculable por (cuenta, día de Bogotá).

Códigos estables (`ControlCalidad`, paridad con `app.controles_calidad`) y definición fina de cada uno, sobre
las claves del payload de `payloads.py` (la misma que documenta `reglas-imile.md`):

- WEB_SIN_APP: `normalizar_texto(origen_datos) == "web"` (la entrega se registró por web, no por la app).
- SIN_COORDENADAS: `coordenadas_foto` y `coordenadas_reportadas` nulas (el normalizador ya convierte
  `0.00000,0.00000` y lo mal formado en null).
- MISMO_PUNTO (D-13): por grupo (da_normalizado, día de Bogotá), punto = `coordenadas_foto` o, si es null,
  `coordenadas_reportadas`; se marca la entrega si el número de entregas del grupo a `<= radio_m` de ella
  (incluida ella) es `> max_por_dia`. Contar vecinos por punto (no componentes conexos) es determinista e
  independiente del orden. Sin DA o sin punto no participa.
- RAFAGA: por el mismo grupo, ordenadas por (hora, evento_id), dos consecutivas a `< min_segundos` se
  marcan las dos; el detalle guarda la menor distancia y el vecino de esa distancia.
- RECEPTOR_OTROS_SIN_NOMBRE: (`tipo_receptor == "OTRO"` o `normalizar_texto(relacion_firmante) == "otros"`,
  respaldo para eventos anteriores al alias) y firmante vacío.
- FUERA_HORARIO: hora de Bogotá de `hora_dispositivo`, al segundo, `< desde` o `> hasta` (las 21:00:00
  justas no se marcan; las 21:00:01 sí).
- OFFLINE_TARDIO (supuesto A5): `|hora_dispositivo - entrega_sin_conexion| > max_horas`, con datetimes aware
  (nunca texto); el detalle conserva el signo. Sin `entrega_sin_conexion` o ilegible, no se evalúa.
- MUNICIPIO_DISTINTO: `municipio_codigo` de la entrega distinto del de la primera llegada sin conflicto del
  envío; sin llegada o con alguno null, no se evalúa.

Umbrales (D-12): `contratos.reglas.controles_calidad` se fusiona clave a clave sobre los valores por defecto;
un control o clave desconocidos, un tipo o un rango inválido lanzan `ValueError` (nunca se aplica un umbral
malformado). `huella_umbrales` identifica los umbrales con que se calculó un día.

El `detalle` de un hallazgo lleva solo valores medidos y umbrales: nunca coordenadas (son el domicilio del
destinatario), nombres, firmante ni consignatario.
"""

import hashlib
import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, Field, Strict, StrictBool, ValidationError, model_validator

from app.modules.conectores.imile.normalizacion import normalizar_texto
from app.modules.envios.plazos import BOGOTA


class ControlCalidad(StrEnum):
    WEB_SIN_APP = "WEB_SIN_APP"
    SIN_COORDENADAS = "SIN_COORDENADAS"
    MISMO_PUNTO = "MISMO_PUNTO"
    RAFAGA = "RAFAGA"
    RECEPTOR_OTROS_SIN_NOMBRE = "RECEPTOR_OTROS_SIN_NOMBRE"
    FUERA_HORARIO = "FUERA_HORARIO"
    OFFLINE_TARDIO = "OFFLINE_TARDIO"
    MUNICIPIO_DISTINTO = "MUNICIPIO_DISTINTO"


C = ControlCalidad
_HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"
_Entero = Annotated[int, Strict()]
_Real = Annotated[float, Strict(), Field(allow_inf_nan=False)]


class UmbralControl(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    activo: StrictBool = True


class UmbralMismoPunto(UmbralControl):
    max_por_dia: _Entero = Field(default=5, ge=0, le=1000)
    radio_m: _Real = Field(default=20.0, ge=0, le=10_000)


class UmbralRafaga(UmbralControl):
    min_segundos: _Entero = Field(default=60, ge=1, le=86_400)


class UmbralFueraHorario(UmbralControl):
    desde: str = Field(default="06:00", pattern=_HHMM)
    hasta: str = Field(default="21:00", pattern=_HHMM)

    @model_validator(mode="after")
    def _rango(self) -> Self:
        if self.desde >= self.hasta:
            raise ValueError("desde debe ser anterior a hasta")
        return self


class UmbralOfflineTardio(UmbralControl):
    max_horas: _Real = Field(default=6.0, gt=0, le=720)


class UmbralesCalidad(BaseModel):
    """Umbrales efectivos de los 8 controles; los nombres de campo son los códigos estables."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    WEB_SIN_APP: UmbralControl = UmbralControl()
    SIN_COORDENADAS: UmbralControl = UmbralControl()
    MISMO_PUNTO: UmbralMismoPunto = UmbralMismoPunto()
    RAFAGA: UmbralRafaga = UmbralRafaga()
    RECEPTOR_OTROS_SIN_NOMBRE: UmbralControl = UmbralControl()
    FUERA_HORARIO: UmbralFueraHorario = UmbralFueraHorario()
    OFFLINE_TARDIO: UmbralOfflineTardio = UmbralOfflineTardio()
    MUNICIPIO_DISTINTO: UmbralControl = UmbralControl()


def umbrales_efectivos(reglas: Mapping[str, Any]) -> UmbralesCalidad:
    """`reglas.controles_calidad` fusionado clave a clave sobre los valores por defecto (D-12).

    Ausente o null = todo por defecto. Control o clave desconocidos, tipo o rango inválido → ValueError.
    """
    controles = reglas.get("controles_calidad")
    if controles is None:
        return UmbralesCalidad()
    if not isinstance(controles, Mapping):
        raise ValueError("controles_calidad debe ser un objeto")
    desconocidos = sorted(str(k) for k in controles if k not in C.__members__)
    if desconocidos:
        raise ValueError(f"controles_calidad: controles desconocidos {desconocidos}")
    try:
        return UmbralesCalidad.model_validate(dict(controles))
    except ValidationError as e:
        errores = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors(include_input=False)
        )
        raise ValueError(f"controles_calidad inválido: {errores}") from None


def huella_umbrales(u: UmbralesCalidad) -> str:
    """sha256 del JSON canónico (claves ordenadas, sin espacios) de los umbrales efectivos (D-11)."""
    canonico = json.dumps(u.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonico.encode()).hexdigest()


@dataclass(frozen=True)
class EntregaEvaluada:
    """Un `IMILE_ENTREGA` sin conflicto: `hora` = hora_dispositivo (aware) y municipio de su llegada."""

    evento_id: uuid.UUID
    envio_id: uuid.UUID
    hora: datetime
    payload: Mapping[str, Any]
    municipio_llegada: str | None

    def __post_init__(self) -> None:
        if self.hora.tzinfo is None or self.hora.utcoffset() is None:
            raise ValueError("la hora de la entrega debe traer zona horaria")


@dataclass(frozen=True)
class Hallazgo:
    evento_id: uuid.UUID
    envio_id: uuid.UUID
    dia: date
    control: ControlCalidad
    da_normalizado: str | None
    detalle: dict[str, Any]


def dia_bogota(hora: datetime) -> date:
    """Fecha de America/Bogota de una hora aware (alcance del recalculo)."""
    if hora.tzinfo is None or hora.utcoffset() is None:
        raise ValueError("la hora debe traer zona horaria")
    return hora.astimezone(BOGOTA).date()


def _texto(valor: object) -> str | None:
    """Texto sin espacios en los extremos; vacío o no texto → None."""
    if not isinstance(valor, str):
        return None
    return valor.strip() or None


def _hora_aware(valor: object) -> datetime | None:
    """ISO 8601 aware (Python 3.12 acepta «Z»); vacío, ilegible o sin zona → None."""
    if not isinstance(valor, str):
        return None
    try:
        hora = datetime.fromisoformat(valor.strip())
    except ValueError:
        return None
    return hora if hora.utcoffset() is not None else None


def _hhmm(texto: str) -> time:
    horas, minutos = texto.split(":")
    return time(int(horas), int(minutos))


def _web_sin_app(e: EntregaEvaluada) -> dict[str, Any] | None:
    origen = _texto(e.payload.get("origen_datos"))
    return {"origen_datos": "Web"} if origen and normalizar_texto(origen) == "web" else None


def _sin_coordenadas(e: EntregaEvaluada) -> dict[str, Any] | None:
    p = e.payload
    return {} if p.get("coordenadas_foto") is None and p.get("coordenadas_reportadas") is None else None


def _receptor_otros(e: EntregaEvaluada) -> dict[str, Any] | None:
    p = e.payload
    relacion = _texto(p.get("relacion_firmante"))
    es_otros = p.get("tipo_receptor") == "OTRO" or (
        relacion is not None and normalizar_texto(relacion) == "otros"
    )
    return {} if es_otros and _texto(p.get("firmante")) is None else None


def _fuera_horario(e: EntregaEvaluada, u: UmbralFueraHorario) -> dict[str, Any] | None:
    local = e.hora.astimezone(BOGOTA).time().replace(microsecond=0, tzinfo=None)
    if _hhmm(u.desde) <= local <= _hhmm(u.hasta):
        return None
    return {"hora_local": local.strftime("%H:%M:%S"), "desde": u.desde, "hasta": u.hasta}


def _offline_tardio(e: EntregaEvaluada, u: UmbralOfflineTardio) -> dict[str, Any] | None:
    sin_conexion = _hora_aware(e.payload.get("entrega_sin_conexion"))
    if sin_conexion is None:
        return None
    horas = (e.hora - sin_conexion).total_seconds() / 3600
    return {"horas": round(horas, 2), "max_horas": u.max_horas} if abs(horas) > u.max_horas else None


def _municipio_distinto(e: EntregaEvaluada) -> dict[str, Any] | None:
    entrega = _texto(e.payload.get("municipio_codigo"))
    llegada = e.municipio_llegada
    if entrega is None or llegada is None or entrega == llegada:
        return None
    return {"llegada": llegada, "entrega": entrega}


def evaluar(entregas: Sequence[EntregaEvaluada], u: UmbralesCalidad) -> list[Hallazgo]:
    """Hallazgos de los controles activos, únicos por (evento_id, control), por (día, control, id)."""
    hallazgos: dict[tuple[uuid.UUID, ControlCalidad], Hallazgo] = {}

    def marcar(e: EntregaEvaluada, control: ControlCalidad, detalle: dict[str, Any]) -> None:
        hallazgos[(e.evento_id, control)] = Hallazgo(
            evento_id=e.evento_id,
            envio_id=e.envio_id,
            dia=dia_bogota(e.hora),
            control=control,
            da_normalizado=_texto(e.payload.get("da_normalizado")),
            detalle=detalle,
        )

    for e in entregas:
        resultados = (
            (C.WEB_SIN_APP, u.WEB_SIN_APP.activo and _web_sin_app(e)),
            (C.SIN_COORDENADAS, u.SIN_COORDENADAS.activo and _sin_coordenadas(e)),
            (C.RECEPTOR_OTROS_SIN_NOMBRE, u.RECEPTOR_OTROS_SIN_NOMBRE.activo and _receptor_otros(e)),
            (C.FUERA_HORARIO, u.FUERA_HORARIO.activo and _fuera_horario(e, u.FUERA_HORARIO)),
            (C.OFFLINE_TARDIO, u.OFFLINE_TARDIO.activo and _offline_tardio(e, u.OFFLINE_TARDIO)),
            (C.MUNICIPIO_DISTINTO, u.MUNICIPIO_DISTINTO.activo and _municipio_distinto(e)),
        )
        for control, detalle in resultados:
            if isinstance(detalle, dict):
                marcar(e, control, detalle)

    return sorted(hallazgos.values(), key=lambda h: (h.dia, h.control, h.evento_id))
