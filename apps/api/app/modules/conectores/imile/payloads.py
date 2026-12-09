"""Payload mínimo de cada fila IMILE y datos para crear el envío (D-12 de 1.2; R20, R21, R22).

`armar` convierte una fila leída en la entrada exacta de `registrar_evento`: el `EventoNuevo` (id
determinista, D-11) y el `DatosEnvioNuevo` para crear el envío si no existe. Capa pura, sin base de datos.

El payload lleva una lista cerrada de claves; nunca documento, observaciones, teléfonos ni direcciones
(`app.eventos` es inmutable: lo que entra no se puede borrar). El original completo queda solo en Storage.

Contrato de claves (lo leen fases siguientes; cambiarlo es cambiar ese contrato):

IMILE_LLEGADA
- `guia` (normalizada), `hora_local` (Scan Time en America/Bogota, ISO 8601 con offset)
- `lote` (UUID de IMILE), `cliente_codigo`, `cliente_nombre`, `codigo_postal`, `operador`
- `municipio_texto` (crudo), `municipio_codigo` (DANE o null), `fuera_cobertura` (texto sin código) — 1.3

IMILE_ENTREGA
- `guia`, `hora_local` (Delivered time en Bogotá), `pedido` (Order No.; solo payload, no es referencia)
- `da` (crudo), `da_normalizado` (regla 5 de la skill) — 1.4 (equivalencias de repartidor)
- `municipio_texto`, `municipio_codigo`, `fuera_cobertura` — 1.3 (MUNICIPIO_DISTINTO, cobertura)
- `consignatario`, `firmante`, `relacion_firmante` (crudo), `tipo_receptor` (código o null) — 1.3
- `coordenadas_reportadas` (Feedback coordinates), `coordenadas_foto` (POD Shoot Coordinate):
  [lat, lng] o null — 1.3 (SIN_COORDENADAS, MISMO_PUNTO)
- `origen_datos` (Data source: REDeliveryApp | Web), `dispositivo` (Operate Device) — 1.3
- `entrega_sin_conexion` (Offline Delivered time en UTC ISO; vacía o ilegible → null) — 1.3 (OFFLINE_TARDIO)
- `pod_origen` (POD Source)

Ambos llevan `_origen = {"importacion_id": str, "fila": int, "sha256": str}` (`CLAVE_ORIGEN`), que no
participa en la idempotencia; lo lee 1.5 (trazabilidad al archivo y la fila).

IMILE_LLEGADA lleva además la bodega principal en `ubicacion_id` (custodia BODEGA, D-15 de 2.2).

Las coordenadas y el dispositivo van solo en el payload: las columnas `coordenadas` y `dispositivo_id` del
evento tienen otro sentido (este último participa en la idempotencia).
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.core.errors import ErrorDominio
from app.modules.conectores.imile import columnas as c
from app.modules.conectores.imile import normalizacion as n
from app.modules.conectores.imile.columnas import TipoArchivo
from app.modules.conectores.imile.errores import ErrorFila
from app.modules.conectores.imile.lectura import FilaLeida
from app.modules.envios.esquemas import CLAVE_ORIGEN, DatosEnvioNuevo, EventoNuevo
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.plazos import BOGOTA

TIPO_REFERENCIA = "guia_aliado"
_TIPO_EVENTO = {TipoArchivo.LLEGADA: TipoEvento.IMILE_LLEGADA, TipoArchivo.ENTREGAS: TipoEvento.IMILE_ENTREGA}
_COLUMNAS = {
    TipoArchivo.LLEGADA: (c.LL_GUIA, c.LL_HORA, c.LL_MUNICIPIO),
    TipoArchivo.ENTREGAS: (c.EN_GUIA, c.EN_HORA, c.EN_MUNICIPIO),
}


@dataclass(frozen=True)
class Origen:
    """Importación de la que sale la fila: su id y el sha256 del archivo original."""

    importacion_id: uuid.UUID
    sha256: str


@dataclass(frozen=True)
class FilaArmada:
    """Entrada de `registrar_evento` para una fila: guía normalizada, evento y datos del envío."""

    guia: str
    evento: EventoNuevo
    envio: DatosEnvioNuevo


def _da(valor: object) -> tuple[str | None, str | None]:
    """DA crudo (tal cual, para ver variantes) y normalizado; vacío → (None, None)."""
    if valor is None:
        return None, None
    crudo = str(valor)
    normalizado = n.normalizar_texto(crudo)
    return (crudo, normalizado) if normalizado else (None, None)


def _llegada(v: Mapping[str, Any]) -> dict[str, Any]:
    if n.texto_opcional(v.get(c.LL_TIPO_ESCANEO)) != c.ESCANEO_LLEGADA:
        raise ErrorFila("tipo de escaneo no soportado")
    return {
        "lote": n.texto_opcional(v.get(c.LL_LOTE)),
        "cliente_codigo": n.texto_opcional(v.get(c.LL_CLIENTE_CODIGO)),
        "cliente_nombre": n.texto_opcional(v.get(c.LL_CLIENTE_NOMBRE)),
        "codigo_postal": n.texto_opcional(v.get(c.LL_CODIGO_POSTAL)),
        "operador": n.texto_opcional(v.get(c.LL_OPERADOR)),
    }


def _entrega(v: Mapping[str, Any], cat: n.Catalogos) -> dict[str, Any]:
    da, da_normalizado = _da(v.get(c.EN_DA))
    relacion = n.texto_opcional(v.get(c.EN_RELACION))
    sin_conexion = n.hora_opcional(v.get(c.EN_SIN_CONEXION))
    return {
        "pedido": n.texto_opcional(v.get(c.EN_PEDIDO)),
        "da": da,
        "da_normalizado": da_normalizado,
        "consignatario": n.texto_opcional(v.get(c.EN_CONSIGNATARIO)),
        "firmante": n.texto_opcional(v.get(c.EN_FIRMANTE)),
        "relacion_firmante": relacion,
        "tipo_receptor": n.tipo_receptor(relacion, cat),
        "coordenadas_reportadas": n.coordenadas(v.get(c.EN_COORD_REPORTADAS)),
        "coordenadas_foto": n.coordenadas(v.get(c.EN_COORD_FOTO)),
        "origen_datos": n.texto_opcional(v.get(c.EN_ORIGEN_DATOS)),
        "dispositivo": n.texto_opcional(v.get(c.EN_DISPOSITIVO)),
        "entrega_sin_conexion": None if sin_conexion is None else n.utc_iso(sin_conexion),
        "pod_origen": n.texto_opcional(v.get(c.EN_POD_ORIGEN)),
    }


def armar(
    tipo: TipoArchivo,
    fila: FilaLeida,
    *,
    cuenta_id: uuid.UUID,
    origen: Origen,
    catalogos: n.Catalogos,
    bodega: uuid.UUID,
) -> FilaArmada:
    """Fila leída → (guía, EventoNuevo, DatosEnvioNuevo). Lanza `ErrorFila` con un motivo sin valores.

    D-15 de 2.2: la llegada deja la custodia en `bodega` (la principal, `ubicacion_id` del evento); la entrega
    deja custodia DESTINATARIO y no lleva ubicación.
    """
    v = fila.valores
    col_guia, col_hora, col_municipio = _COLUMNAS[tipo]
    tipo_evento = _TIPO_EVENTO[tipo]
    especifico = _llegada(v) if tipo is TipoArchivo.LLEGADA else _entrega(v, catalogos)
    g = n.guia(v.get(col_guia))
    hora = n.hora_bogota_a_utc(v.get(col_hora))
    municipio_texto = n.texto_opcional(v.get(col_municipio))
    municipio_codigo = n.municipio(municipio_texto, catalogos)
    payload: dict[str, Any] = {
        "guia": g,
        "hora_local": hora.astimezone(BOGOTA).isoformat(),
        "municipio_texto": municipio_texto,
        "municipio_codigo": municipio_codigo,
        "fuera_cobertura": municipio_texto is not None and municipio_codigo is None,
        **especifico,
        CLAVE_ORIGEN: {
            "importacion_id": str(origen.importacion_id),
            "fila": fila.numero,
            "sha256": origen.sha256,
        },
    }
    try:
        evento = EventoNuevo.model_validate(
            {
                "id": n.id_evento(cuenta_id, tipo_evento, g, hora),
                "tipo": tipo_evento,
                "actor_tipo": ActorTipo.CONECTOR,
                "hora_dispositivo": hora,
                "ubicacion_id": bodega if tipo is TipoArchivo.LLEGADA else None,
                "payload": payload,
            }
        )
        envio = DatosEnvioNuevo.model_validate(
            {
                "cuenta_id": cuenta_id,
                "referencias": [(TIPO_REFERENCIA, g)],
                "bultos": [g],
                "municipio_codigo": municipio_codigo,
            }
        )
    except (ValidationError, ErrorDominio):
        # Nunca str(e): Pydantic copia los valores recibidos en el mensaje.
        raise ErrorFila("datos del evento inválidos") from None
    return FilaArmada(guia=g, evento=evento, envio=envio)
