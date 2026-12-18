"""Prueba de entrega y de la novedad de un envío para la consola (fase 3.3; D-03, D-04, D-10, D-20; ADR-031
§7, §8; HP-06. Fase 3.4: D-02, Hallazgo 5, ADR-033 §9).

Una `PruebaEntregaOut` por entrega (`payload.entrega_id` de los INTENTO_EXITOSO del envío, uno por bulto, y
de las CORRECCION de conflicto con que el coordinador aplica una entrega desde la bandeja; 3.5, ADR-034 §8).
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
- Novedad (3.4): una `PruebaNovedadOut` por `payload.novedad_id` de los INTENTO_FALLIDO del envío, con la
  misma ubicación y evidencias (las fotos se declaran con `entrega_id` = id del ítem NOVEDAD, plan 08). El
  repartidor sale de la hoja del payload y el nombre de la causa del catálogo.
"""

import uuid
from typing import Any
from urllib.parse import quote

from sqlalchemy import TextClause, text
from sqlalchemy.orm import Session

from app.modules.entregas import evidencias
from app.modules.entregas.esquemas import (
    PRECISION_BAJA_M,
    EvidenciaEntregaOut,
    MarcaUbicacion,
    PruebaEntregaOut,
    PruebaNovedadOut,
)
from app.modules.envios.consulta import ES_ENTREGA_DE_CONFLICTO_SQL
from app.modules.envios.errores import EnvioNoEncontrado
from app.modules.envios.esquemas import CLAVE_SERVIDOR
from app.modules.hojas_ruta.contacto import URL_MAPA


def _consulta_pruebas(tipos: str, clave_id: str, columnas: str, joins: str) -> TextClause:
    """Una fila por prueba (`p`): los eventos del envío que cumplen `tipos` (predicado SQL sobre el alias `v`)
    agrupados por `payload.<clave_id>`.

    Los eventos de una misma prueba (uno por bulto) comparten payload, hora del teléfono y coordenadas: se
    toma el del primer evento (orden de la derivación). La hora del teléfono se lee cruda solo para mostrarla
    (ADR-030 §4). El envío va en el FROM para distinguir «no existe o la RLS lo oculta» (cero filas) de «sin
    pruebas» (una fila con `prueba_id` nulo). `tipos`, `clave_id`, `columnas` y `joins` son constantes del
    módulo, nunca datos de la petición.
    """
    return text(
        "with p as ("  # noqa: S608 (constantes del módulo)
        f" select v.payload ->> '{clave_id}' as prueba_id,"
        "  min(app.hora_efectiva(v)) as hora,"
        "  (array_agg(v.hora_dispositivo order by v.hora_servidor, v.id))[1] as hora_dispositivo,"
        "  (array_agg(v.payload order by v.hora_servidor, v.id))[1] as payload,"
        "  (array_agg(v.coordenadas[0] order by v.hora_servidor, v.id))[1] as lat,"
        "  (array_agg(v.coordenadas[1] order by v.hora_servidor, v.id))[1] as lon,"
        "  array_agg(v.bulto_id order by v.bulto_id) as bultos"
        " from app.eventos v"
        f" where v.envio_id = :e and {tipos} and v.payload ->> '{clave_id}' is not null"
        "  and (v.payload -> cast(:clave as text) -> 'conflicto') is null"
        f" group by v.payload ->> '{clave_id}')"
        " select x.cuenta_id, p.prueba_id, p.hora, p.hora_dispositivo, p.payload, p.lat, p.lon, p.bultos,"
        f" {columnas},"
        "  coalesce((select json_agg(json_build_object("
        "    'id', d.id, 'clase', d.clase, 'sha256', d.sha256, 'subida', d.subida_en is not null)"
        "    order by d.clase desc, d.declarada_en, d.id)"
        "   from app.evidencias_entrega d"
        "   where d.envio_id = x.id and d.entrega_id = cast(p.prueba_id as uuid)), '[]'::json) as evidencias"
        " from app.envios x"
        " left join p on true"
        f" {joins}"
        " where x.id = :e"
        " order by p.hora, p.prueba_id"
    )


# Entregas: una por `payload.entrega_id` de los INTENTO_EXITOSO y de las CORRECCION de conflicto (la entrega
# aplicada desde la bandeja trae la misma prueba, ADR-034 §7-§8), con el nombre del tipo de receptor.
_PRUEBAS = _consulta_pruebas(
    f"(v.tipo = 'INTENTO_EXITOSO' or {ES_ENTREGA_DE_CONFLICTO_SQL})",
    "entrega_id",
    "t.nombre as receptor_tipo_nombre",
    "left join app.tipos_receptor t on t.codigo = p.payload ->> 'receptor_tipo'",
)
# Novedades: una por `payload.novedad_id` de los INTENTO_FALLIDO (sus fotos se declaran con `entrega_id` = id
# del ítem NOVEDAD, plan 08), con el nombre de la causa y el repartidor de la hoja del payload.
_PRUEBAS_NOVEDAD = _consulta_pruebas(
    "v.tipo = 'INTENTO_FALLIDO'",
    "novedad_id",
    "c.nombre as causa_nombre, r.nombre as repartidor_nombre",
    "left join app.causas_novedad c on c.codigo = p.payload ->> 'causa'"
    " left join app.hojas_ruta h on h.id = cast(p.payload ->> 'hoja_ruta_id' as uuid)"
    " left join app.repartidores r on r.id = h.repartidor_id",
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
        if f["prueba_id"] is None:  # el envío existe pero no tiene entregas
            continue
        p = f["payload"]
        gps = p.get("gps") or {}
        precision = gps.get("precision_m")
        mapa, marca = _ubicacion(f["lat"], f["lon"], precision)
        evs = _evidencias(f["cuenta_id"], envio_id, f["evidencias"])
        salida.append(
            PruebaEntregaOut(
                entrega_id=f["prueba_id"],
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


def prueba_de_novedad(s: Session, envio_id: uuid.UUID) -> list[PruebaNovedadOut]:
    """Pruebas de las novedades del envío visible en `s`, por hora efectiva; si no, EnvioNoEncontrado."""
    filas = s.execute(_PRUEBAS_NOVEDAD, {"e": envio_id, "clave": CLAVE_SERVIDOR}).mappings().all()
    if not filas:
        raise EnvioNoEncontrado(envio_id)
    salida = []
    for f in filas:
        if f["prueba_id"] is None:  # el envío existe pero no tiene novedades
            continue
        p = f["payload"]
        precision = (p.get("gps") or {}).get("precision_m")
        mapa, marca = _ubicacion(f["lat"], f["lon"], precision)
        evs = _evidencias(f["cuenta_id"], envio_id, f["evidencias"])
        salida.append(
            PruebaNovedadOut(
                novedad_id=f["prueba_id"],
                hora=f["hora"],
                hora_dispositivo=f["hora_dispositivo"],
                bultos=f["bultos"],
                causa=p["causa"],
                causa_nombre=f["causa_nombre"],
                nota=p.get("nota"),
                repartidor_nombre=f["repartidor_nombre"],
                mapa=mapa,
                precision_m=precision,
                marca_ubicacion=marca,
                evidencias=evs,
                evidencias_pendientes=sum(1 for e in evs if not e.subida),
            )
        )
    return salida
