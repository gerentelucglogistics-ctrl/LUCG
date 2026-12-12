"""Piezas comunes de bodega (fase 2.5): ids deterministas, estados admitidos, propuesta de zona y catálogos.

Los estados que admiten clasificar o bloquear salen de `MATRIZ` (orígenes con fila CLASIFICADO / BLOQUEADO de
actor USUARIO), nunca de una lista escrita a mano. Todas las consultas son constantes `text(...)`.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.bodega.esquemas import MotivoOut, ZonaOut
from app.modules.envios.estados import MATRIZ, ActorTipo, TipoEvento

#: Espacio de nombres de los ids de eventos de bodega: `uuid5(NAMESPACE_BODEGA, "<ámbito>:<clave>:<bulto>")`.
#: Un reenvío con la misma clave da el mismo id aunque la fila de idempotencia haya expirado (ADR-028 §4).
NAMESPACE_BODEGA = uuid.uuid5(uuid.NAMESPACE_URL, "lucg/bodega")
#: Motivo que solo se usa desde el reporte de un conteo cerrado (D-10): no se ofrece en el bloqueo general.
MOTIVO_NO_UBICADO = "NO_UBICADO"


def origenes(tipo: TipoEvento) -> frozenset[str]:
    """Estados desde los que un usuario puede registrar `tipo`, según la matriz (también la usa
    `hojas_ruta.comun` para ADMITE_ASIGNAR)."""
    return frozenset(
        desde.value
        for desde, evento, actor in MATRIZ
        if evento is tipo and actor is ActorTipo.USUARIO and desde is not None
    )


ADMITE_CLASIFICAR: frozenset[str] = origenes(TipoEvento.CLASIFICADO)
ADMITE_BLOQUEAR: frozenset[str] = origenes(TipoEvento.BLOQUEADO)

_COLUMNAS_ZONA = "z.id, z.codigo, z.nombre, z.municipio_codigo"
_ZONA_DEL_ENVIO = text(
    f"select {_COLUMNAS_ZONA} from app.envios e join app.zonas z on z.id = e.zona_id"  # noqa: S608
    " where e.id = :e"
)
# Pitfall 6: con varias zonas activas en el municipio no hay propuesta; se piden dos para saberlo.
_ZONAS_DEL_MUNICIPIO = text(
    f"select {_COLUMNAS_ZONA} from app.envios e"  # noqa: S608
    " join app.zonas z on z.municipio_codigo = e.municipio_codigo and z.activo"
    " where e.id = :e order by z.codigo limit 2"
)
_ZONAS_ACTIVAS = text(
    f"select {_COLUMNAS_ZONA} from app.zonas z where z.activo order by z.codigo"  # noqa: S608
)
_MOTIVOS_ACTIVOS = text("select codigo, nombre from app.motivos_bloqueo where activo order by nombre, codigo")
_BLOQUEAR_ENVIO = text("select id from app.envios where id = :e for update")


@dataclass(frozen=True)
class ZonaPropuesta:
    """La zona actual del envío (si tiene) y la propuesta: la actual o, sin ella, la única zona activa de su
    municipio (D-01; Pitfall 6). Sin municipio reconocido o con varias zonas, `propuesta` es None."""

    actual: ZonaOut | None
    propuesta: ZonaOut | None


def zona_del_envio(s: Session, envio_id: uuid.UUID) -> ZonaOut | None:
    fila = s.execute(_ZONA_DEL_ENVIO, {"e": envio_id}).mappings().one_or_none()
    return None if fila is None else ZonaOut.model_validate(fila)


def proponer_zona(s: Session, envio_id: uuid.UUID) -> ZonaPropuesta:
    actual = zona_del_envio(s, envio_id)
    if actual is not None:
        return ZonaPropuesta(actual, actual)
    zonas = s.execute(_ZONAS_DEL_MUNICIPIO, {"e": envio_id}).mappings().all()
    return ZonaPropuesta(None, ZonaOut.model_validate(zonas[0]) if len(zonas) == 1 else None)


def listar_zonas(s: Session) -> list[ZonaOut]:
    """Zonas activas para el selector de la consola (Pitfall 5: bodega no tiene catalogos.ver)."""
    return [ZonaOut.model_validate(f) for f in s.execute(_ZONAS_ACTIVAS).mappings()]


def listar_motivos(s: Session) -> list[MotivoOut]:
    """Motivos de bloqueo activos; NO_UBICADO sale con `seleccionable = False` (D-10)."""
    return [
        MotivoOut(codigo=f.codigo, nombre=f.nombre, seleccionable=f.codigo != MOTIVO_NO_UBICADO)
        for f in s.execute(_MOTIVOS_ACTIVOS)
    ]


def bloquear_envio(s: Session, envio_id: uuid.UUID) -> None:
    """Candado del envío (`FOR UPDATE`) antes de elegir o escribir sobre sus bultos; `registrar_evento` lo
    vuelve a tomar sin problema."""
    s.execute(_BLOQUEAR_ENVIO, {"e": envio_id})
