"""Aptitud del vehículo y del conductor en la fecha de la hoja (D-15, D-16; ADR-029 §4).

Requisito legal (PS-06, PR-13, PR-14), no evaluación de desempeño (PR-11): los motivos son solo documentales.

Función pura: sin reloj ni base. Quien llama inyecta la fecha de la hoja (Bogotá), los días de aviso
(`documentos_aviso_dias`), los conductores autorizados y el mapa `incluye` de `app.categorias_licencia`.
Se evalúa contra la fecha de la hoja, no contra hoy; el día del vencimiento todavía sirve (mismo criterio que
`estado_documento` de 2.1).
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

EstadoVencimiento = Literal["VIGENTE", "POR_VENCER", "VENCIDO", "SIN_FECHA"]

MotivoAptitud = Literal[
    # bloquean
    "SOAT_SIN_FECHA",
    "SOAT_VENCIDO",
    "RTM_SIN_FECHA",
    "RTM_VENCIDO",
    "VEHICULO_INACTIVO",
    "CONDUCTOR_NO_AUTORIZADO",
    "LICENCIA_AUSENTE",
    "LICENCIA_VENCIDA",
    "LICENCIA_CATEGORIA",
    # avisan
    "SOAT_POR_VENCER",
    "RTM_POR_VENCER",
    "LICENCIA_POR_VENCER",
]

TIPO_LICENCIA = "LICENCIA"

_MOTIVOS_SOAT: dict[EstadoVencimiento, MotivoAptitud] = {
    "SIN_FECHA": "SOAT_SIN_FECHA",
    "VENCIDO": "SOAT_VENCIDO",
    "POR_VENCER": "SOAT_POR_VENCER",
}
_MOTIVOS_RTM: dict[EstadoVencimiento, MotivoAptitud] = {
    "SIN_FECHA": "RTM_SIN_FECHA",
    "VENCIDO": "RTM_VENCIDO",
    "POR_VENCER": "RTM_POR_VENCER",
}


@dataclass(frozen=True)
class VehiculoDocs:
    soat_vence: date | None
    rtm_vence: date | None
    activo: bool
    categoria_requerida: str


@dataclass(frozen=True)
class Licencia:
    vence: date | None
    categoria: str | None


@dataclass(frozen=True)
class Aptitud:
    apta: bool
    bloqueos: tuple[MotivoAptitud, ...]
    avisos: tuple[MotivoAptitud, ...]


def estado_vencimiento(vence: date | None, fecha: date, aviso_dias: int) -> EstadoVencimiento:
    """VENCIDO solo si `vence < fecha`: el día del vencimiento todavía sirve."""
    if vence is None:
        return "SIN_FECHA"
    if vence < fecha:
        return "VENCIDO"
    if vence <= fecha + timedelta(days=aviso_dias):
        return "POR_VENCER"
    return "VIGENTE"


def _fecha(valor: Any) -> date:
    if isinstance(valor, date):
        return valor
    if isinstance(valor, str):
        return date.fromisoformat(valor)
    raise ValueError(valor)


def _licencia(d: Any) -> Licencia | None:
    """La licencia de un documento de la ficha; None si no es LICENCIA o está mal formado."""
    if not isinstance(d, Mapping) or d.get("tipo") != TIPO_LICENCIA:
        return None
    vence, categoria = d.get("vence"), d.get("categoria")
    if categoria is not None and not isinstance(categoria, str):
        return None
    try:
        fecha = None if vence is None else _fecha(vence)
    except ValueError:
        return None
    return Licencia(vence=fecha, categoria=None if categoria is None else categoria.strip().upper() or None)


def licencia_de(documentos: Sequence[Mapping[str, Any]]) -> Licencia | None:
    """La licencia de la ficha (`repartidores.documentos`); si hay varias, la de vencimiento más tardío."""
    licencias = [lic for d in documentos if (lic := _licencia(d)) is not None]
    if not licencias:
        return None
    return max(licencias, key=lambda lic: lic.vence or date.min)


def aptitud(
    v: VehiculoDocs,
    licencia: Licencia | None,
    autorizados: frozenset[uuid.UUID],
    repartidor_id: uuid.UUID,
    fecha: date,
    aviso_dias: int,
    incluye: Mapping[str, frozenset[str]],
) -> Aptitud:
    """Bloqueos y avisos en orden estable: SOAT, RTM, vehículo, conductor, licencia."""
    bloqueos: list[MotivoAptitud] = []
    avisos: list[MotivoAptitud] = []

    for vence, motivos in ((v.soat_vence, _MOTIVOS_SOAT), (v.rtm_vence, _MOTIVOS_RTM)):
        estado = estado_vencimiento(vence, fecha, aviso_dias)
        if estado == "POR_VENCER":
            avisos.append(motivos[estado])
        elif estado != "VIGENTE":
            bloqueos.append(motivos[estado])

    if not v.activo:
        bloqueos.append("VEHICULO_INACTIVO")
    if repartidor_id not in autorizados:
        bloqueos.append("CONDUCTOR_NO_AUTORIZADO")

    if licencia is None:
        bloqueos.append("LICENCIA_AUSENTE")
    else:
        estado = estado_vencimiento(licencia.vence, fecha, aviso_dias)
        if estado == "POR_VENCER":
            avisos.append("LICENCIA_POR_VENCER")
        elif estado != "VIGENTE":
            bloqueos.append("LICENCIA_VENCIDA")
        if licencia.categoria is None or v.categoria_requerida not in incluye.get(
            licencia.categoria, frozenset()
        ):
            bloqueos.append("LICENCIA_CATEGORIA")

    return Aptitud(apta=not bloqueos, bloqueos=tuple(bloqueos), avisos=tuple(avisos))
