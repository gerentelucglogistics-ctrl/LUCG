"""Piezas comunes de hojas de ruta (fase 3.1; ADR-029): ids deterministas, estados admitidos, candados de la
hoja y aptitud del vehículo y del conductor en la fecha de la hoja.

- `ADMITE_ASIGNAR` sale de `MATRIZ` (orígenes de ASIGNADO de actor USUARIO), nunca de una lista a mano.
- Candados: la asignación toma la hoja `FOR SHARE` y después el envío (`bodega.comun.bloquear_envio`); el
  cambio de vehículo y la salida toman la hoja `FOR UPDATE` y no tocan envíos. Orden siempre hoja → envío
  (Pitfall 8, T-3.1-36). Solo la fila de la hoja (`of h`), nunca la del repartidor o el vehículo.
- `evaluar_aptitud` lee los documentos y llama la función pura `vehiculos.aptitud.aptitud` con la fecha de la
  hoja (D-15, D-16).

Todas las consultas son constantes `text(...)`.
"""

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import TextClause, text
from sqlalchemy.orm import Session

from app.modules.bodega.comun import origenes
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.hojas_ruta.errores import HojaNoEncontrada
from app.modules.liquidacion.repartidores import aviso_dias
from app.modules.vehiculos.aptitud import Aptitud, VehiculoDocs, aptitud, licencia_de
from app.modules.vehiculos.errores import VehiculoNoEncontrado

#: Espacio de nombres de los ids de eventos de rutas: `uuid5(NAMESPACE_RUTAS, "<ámbito>:<clave>:<bulto>")`.
#: Un reenvío con la misma clave da el mismo id aunque la fila de idempotencia haya expirado.
NAMESPACE_RUTAS = uuid.uuid5(uuid.NAMESPACE_URL, "lucg/rutas")
#: Ids de los eventos que llegan por la cola del teléfono: `uuid5(<este>, "<usuario>:<ítem>")` (fase 3.2,
#: ADR-030 §3). Reenviar el mismo ítem en otro lote da el mismo id → duplicado; fijo en el código.
NAMESPACE_SYNC = uuid.uuid5(uuid.NAMESPACE_URL, "lucg/sync")
#: Estados desde los que un usuario puede asignar un bulto (DISPONIBLE_ASIGNACION y REPROGRAMADO).
ADMITE_ASIGNAR: frozenset[str] = origenes(TipoEvento.ASIGNADO)
#: Estados en los que un bulto con hoja vigente sigue en el trabajo de esa hoja: por recibir (ASIGNADO) o con
#: el repartidor (EN_PODER_REPARTIDOR, EN_RUTA). La hoja vigente se conserva también en CON_NOVEDAD,
#: REPROGRAMADO, FALTANTE y en los terminales: esos no están «ya en esta hoja» ni ocupan el vehículo (WR-01,
#: WR-02 de la revisión de 3.1). DEVUELTO_BODEGA ya no la conserva: RETORNO_BODEGA la limpia y el cierre
#: cuenta los retornados de la hoja por el payload del evento (D-10 de 3.4, ADR-033 §2).
ACTIVOS_EN_HOJA: frozenset[str] = frozenset(
    e.value for e in (EstadoOperativo.ASIGNADO, EstadoOperativo.EN_PODER_REPARTIDOR, EstadoOperativo.EN_RUTA)
)
#: Una hoja se crea para hoy o hasta hoy + 7 días en Bogotá (P6 de ADR-029).
MAX_DIAS_ADELANTE = 7

_COLUMNAS_HOJA = (
    "select h.id, h.numero, h.repartidor_id, r.usuario_id as repartidor_usuario_id,"
    " r.nombre as repartidor_nombre, h.fecha, h.vehiculo_id, v.placa as vehiculo_placa, v.capacidad, h.estado"
    " from app.hojas_ruta h join app.repartidores r on r.id = h.repartidor_id"
    " join app.vehiculos v on v.id = h.vehiculo_id where h.id = :h"
)
_HOJA = text(_COLUMNAS_HOJA)
_HOJA_COMPARTIDA = text(f"{_COLUMNAS_HOJA} for share of h")
_HOJA_PARA_ACTUALIZAR = text(f"{_COLUMNAS_HOJA} for update of h")

_VEHICULO_DOCS = text(
    "select soat_vence, rtm_vence, activo, categoria_licencia_requerida from app.vehiculos where id = :v"
)
_AUTORIZADOS = text("select repartidor_id from app.vehiculo_conductores where vehiculo_id = :v")
_DOCUMENTOS_REPARTIDOR = text("select documentos from app.repartidores where id = :r")
_CATEGORIAS = text("select codigo, incluye from app.categorias_licencia where activo")


@dataclass(frozen=True)
class Hoja:
    """Cabecera de una hoja con su repartidor (ficha y usuario, Pitfall 12) y su vehículo."""

    id: uuid.UUID
    numero: int
    repartidor_id: uuid.UUID
    repartidor_usuario_id: uuid.UUID | None
    repartidor_nombre: str
    fecha: date
    vehiculo_id: uuid.UUID
    vehiculo_placa: str
    capacidad: int
    estado: str


def _hoja(s: Session, consulta: TextClause, hoja_id: uuid.UUID) -> Hoja:
    fila = s.execute(consulta, {"h": hoja_id}).mappings().one_or_none()
    if fila is None:
        raise HojaNoEncontrada()
    return Hoja(**fila)


def hoja_sin_candado(s: Session, hoja_id: uuid.UUID) -> Hoja:
    """La hoja sin candado (lecturas que no escriben, como la lectura para asignar)."""
    return _hoja(s, _HOJA, hoja_id)


def hoja_compartida(s: Session, hoja_id: uuid.UUID) -> Hoja:
    """La hoja con candado compartido (asignación: varias a la vez, nunca con una salida en curso)."""
    return _hoja(s, _HOJA_COMPARTIDA, hoja_id)


def hoja_para_actualizar(s: Session, hoja_id: uuid.UUID) -> Hoja:
    """La hoja con candado exclusivo (cambio de vehículo y salida)."""
    return _hoja(s, _HOJA_PARA_ACTUALIZAR, hoja_id)


def evaluar_aptitud(s: Session, *, vehiculo_id: uuid.UUID, repartidor_id: uuid.UUID, fecha: date) -> Aptitud:
    """Aptitud del vehículo y del conductor (ficha `repartidor_id`) en `fecha` (D-15, D-16). 404 si el
    vehículo no existe."""
    v = s.execute(_VEHICULO_DOCS, {"v": vehiculo_id}).mappings().one_or_none()
    if v is None:
        raise VehiculoNoEncontrado()
    autorizados = frozenset(uuid.UUID(str(r)) for r in s.execute(_AUTORIZADOS, {"v": vehiculo_id}).scalars())
    documentos = s.execute(_DOCUMENTOS_REPARTIDOR, {"r": repartidor_id}).scalar_one_or_none() or []
    incluye = {f.codigo: frozenset(f.incluye) for f in s.execute(_CATEGORIAS)}
    return aptitud(
        VehiculoDocs(
            soat_vence=v["soat_vence"],
            rtm_vence=v["rtm_vence"],
            activo=v["activo"],
            categoria_requerida=v["categoria_licencia_requerida"],
        ),
        licencia_de(documentos),
        autorizados,
        repartidor_id,
        fecha,
        aviso_dias(s),
        incluye,
    )
