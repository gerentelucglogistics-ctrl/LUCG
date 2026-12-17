"""Prueba de entrega de un envío para la consola (fase 3.3; D-03, D-04, D-10, D-20; ADR-031 §7, §8; HP-06).

Una `PruebaEntregaOut` por entrega (`payload.entrega_id` de los INTENTO_EXITOSO del envío, uno por bulto).
Regla 5: la máscara del documento, el enlace del mapa y las marcas de ubicación las calcula la API; la consola
solo muestra lo que llega.

- Todo sale de UNA sentencia (molde de `envios/consulta.py`): eventos, evidencias y catálogo en la misma
  instantánea. Se excluyen los eventos con `payload._servidor.conflicto` (ADR-030 §4).
- Hora: `app.hora_efectiva(v)` (D-17, ADR-030 §4); la del teléfono se muestra aparte (regla 7).
- Documento (D-10, T-3.3-38): solo enmascarado («CC ••••5678»); el número completo nunca sale de aquí.
- Ubicación (D-03, D-04): `coordenadas[0]` y `[1]` solo para armar el enlace de Google Maps; nunca la columna
  cruda. Sin coordenadas → SIN_COORDENADAS; precisión > 100 m → PRECISION_BAJA.
- Evidencias (D-20, regla 6): URL firmada de 300 s solo para las ya subidas, generada en cada petición;
  `evidencias_pendientes` = las declaradas que aún no llegan («faltan N»).
"""

import uuid
from typing import Any
from urllib.parse import quote

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.entregas import evidencias
from app.modules.entregas.esquemas import (
    PRECISION_BAJA_M,
    EvidenciaEntregaOut,
    MarcaUbicacion,
    PruebaEntregaOut,
)
from app.modules.envios.errores import EnvioNoEncontrado
from app.modules.envios.esquemas import CLAVE_SERVIDOR
from app.modules.hojas_ruta.contacto import URL_MAPA

# `ent`: una fila por entrega. Los INTENTO_EXITOSO de una entrega comparten payload del receptor, hora del
# teléfono y coordenadas: se toma el del primer evento (orden de la derivación). La hora del teléfono se lee
# cruda solo para mostrarla (ADR-030 §4).
# El envío va en el FROM para distinguir «no existe o la RLS lo oculta» (cero filas) de «sin entregas» (una
# fila con `entrega_id` nulo).
_PRUEBAS = text(
    "with ent as ("
    " select v.payload ->> 'entrega_id' as entrega_id,"
    "  min(app.hora_efectiva(v)) as hora,"
    "  (array_agg(v.hora_dispositivo order by v.hora_servidor, v.id))[1] as hora_dispositivo,"
    "  (array_agg(v.payload order by v.hora_servidor, v.id))[1] as payload,"
    "  (array_agg(v.coordenadas[0] order by v.hora_servidor, v.id))[1] as lat,"
    "  (array_agg(v.coordenadas[1] order by v.hora_servidor, v.id))[1] as lon,"
    "  array_agg(v.bulto_id order by v.bulto_id) as bultos"
    " from app.eventos v"
    " where v.envio_id = :e and v.tipo = 'INTENTO_EXITOSO' and v.payload ->> 'entrega_id' is not null"
    "  and (v.payload -> cast(:clave as text) -> 'conflicto') is null"
    " group by v.payload ->> 'entrega_id')"
    " select x.cuenta_id, ent.entrega_id, ent.hora, ent.hora_dispositivo, ent.payload, ent.lat, ent.lon,"
    "  ent.bultos, t.nombre as receptor_tipo_nombre,"
    "  coalesce((select json_agg(json_build_object("
    "    'id', d.id, 'clase', d.clase, 'sha256', d.sha256, 'subida', d.subida_en is not null)"
    "    order by d.clase desc, d.declarada_en, d.id)"
    "   from app.evidencias_entrega d"
    "   where d.envio_id = x.id and d.entrega_id = cast(ent.entrega_id as uuid)), '[]'::json) as evidencias"
    " from app.envios x"
    " left join ent on true"
    " left join app.tipos_receptor t on t.codigo = ent.payload ->> 'receptor_tipo'"
    " where x.id = :e"
    " order by ent.hora, ent.entrega_id"
)


def enmascarar_documento(tipo: str, numero: str) -> str:
    """«CC ••••5678»: solo los últimos 4 caracteres; con 4 o menos, ninguno (D-10)."""
    return f"{tipo} ••••{numero[-4:]}" if len(numero) > 4 else f"{tipo} ••••"


def _ubicacion(
    lat: float | None, lon: float | None, precision: float | None
) -> tuple[str | None, MarcaUbicacion | None]:
    """(enlace de Google Maps, marca) de la entrega; el punto solo sale dentro del enlace."""
    if lat is None or lon is None:
        return None, "SIN_COORDENADAS"
    mapa = URL_MAPA + quote(f"{lat},{lon}", safe="")
    return mapa, "PRECISION_BAJA" if precision is not None and precision > PRECISION_BAJA_M else None


def _evidencias(
    cuenta_id: uuid.UUID, envio_id: uuid.UUID, filas: list[dict[str, Any]]
) -> list[EvidenciaEntregaOut]:
    salida = []
    for d in filas:
        firmada = evidencias.url(cuenta_id, envio_id, d["sha256"]) if d["subida"] else None
        salida.append(
            EvidenciaEntregaOut(
                id=d["id"],
                clase=d["clase"],
                subida=d["subida"],
                url=firmada,
                expira_en_segundos=evidencias.SEGUNDOS_URL_EVIDENCIA if firmada else None,
            )
        )
    return salida


def prueba_de_entrega(s: Session, envio_id: uuid.UUID) -> list[PruebaEntregaOut]:
    """Pruebas de entrega del envío visible en `s`, por hora efectiva; si no, EnvioNoEncontrado."""
    filas = s.execute(_PRUEBAS, {"e": envio_id, "clave": CLAVE_SERVIDOR}).mappings().all()
    if not filas:
        raise EnvioNoEncontrado(envio_id)
    salida = []
    for f in filas:
        if f["entrega_id"] is None:  # el envío existe pero no tiene entregas
            continue
        p = f["payload"]
        gps = p.get("gps") or {}
        precision = gps.get("precision_m")
        mapa, marca = _ubicacion(f["lat"], f["lon"], precision)
        evs = _evidencias(f["cuenta_id"], envio_id, f["evidencias"])
        salida.append(
            PruebaEntregaOut(
                entrega_id=f["entrega_id"],
                hora=f["hora"],
                hora_dispositivo=f["hora_dispositivo"],
                bultos=f["bultos"],
                receptor_tipo=p["receptor_tipo"],
                receptor_tipo_nombre=f["receptor_tipo_nombre"],
                receptor_nombre=p["receptor_nombre"],
                documento=enmascarar_documento(p["receptor_documento_tipo"], p["receptor_documento"]),
                observaciones=p.get("observaciones"),
                mapa=mapa,
                precision_m=precision,
                marca_ubicacion=marca,
                evidencias=evs,
                evidencias_pendientes=sum(1 for e in evs if not e.subida),
            )
        )
    return salida
