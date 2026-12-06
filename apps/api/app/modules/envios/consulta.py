"""Lectura de un envío con su historia (D-16, D-03; R11).

Solo lectura y siempre en la sesión con el contexto del usuario: la RLS decide qué ve cada cuenta. Un envío
que no existe o que la RLS oculta es el mismo `EnvioNoEncontrado` (404 uniforme, no 403; T-01.1-29).

Todo sale de UNA sentencia: en READ COMMITTED cada sentencia toma su propia instantánea, y con varias la
proyección del envío y la lista de eventos podían venir de momentos distintos (code-review ola 6). La RLS
aplica igual dentro de las subconsultas.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.errores import EnvioNoEncontrado
from app.modules.envios.esquemas import CLAVE_SERVIDOR, CLAVES_METADATOS
from app.modules.envios.plazos import BOGOTA

# Lista explícita de columnas. Sin `coordenadas`: el `point` crudo no se expone (T-01.1-31).
# Eventos en el orden de la derivación (hora_servidor, id) (D-03).
_DETALLE = text(
    "select e.id, e.guia_lucg, e.cuenta_id, e.estado_operativo, e.custodia_tipo, e.custodia_id,"
    " e.estado_recaudo, e.estado_facturacion, e.marcas, e.fecha_limite, e.municipio_codigo, e.creado_en,"
    " coalesce((select json_agg(json_build_object("
    "   'id', b.id, 'codigo', b.codigo, 'estado', b.estado, 'custodia_tipo', b.custodia_tipo,"
    "   'custodia_id', b.custodia_id) order by b.codigo)"
    "  from app.bultos b where b.envio_id = e.id), '[]'::json) as bultos,"
    " coalesce((select json_agg(json_build_object('tipo', r.tipo, 'valor', r.valor) order by r.tipo, r.valor)"
    "  from app.referencias_externas r where r.envio_id = e.id), '[]'::json) as referencias,"
    " coalesce((select json_agg(json_build_object("
    "   'id', v.id, 'tipo', v.tipo, 'actor_tipo', v.actor_tipo, 'actor_id', v.actor_id,"
    "   'bulto_id', v.bulto_id, 'hora_servidor', v.hora_servidor, 'hora_dispositivo', v.hora_dispositivo,"
    "   'ubicacion_id', v.ubicacion_id, 'dispositivo_id', v.dispositivo_id, 'payload', v.payload,"
    "   'corrige_evento_id', v.corrige_evento_id) order by v.hora_servidor, v.id)"
    "  from app.eventos v where v.envio_id = e.id), '[]'::json) as eventos"
    " from app.envios e where e.id = :id"
)

# Vista para usuarios de cuenta (aliados, clientes): sin identificadores internos de LUCG (quién operó,
# con qué dispositivo, en qué ubicación, qué repartidor custodia) ni lo que agrega el servidor al payload.
_EVENTO_INTERNO = ("actor_id", "ubicacion_id", "dispositivo_id")
_PAYLOAD_INTERNO = (*CLAVES_METADATOS, "custodia_id")


def _vista_cuenta(detalle: dict[str, Any]) -> dict[str, Any]:
    """Mismo esquema que la vista interna con los campos internos en null (el OpenAPI no se bifurca)."""
    return {
        **detalle,
        "custodia_id": None,
        "bultos": [{**b, "custodia_id": None} for b in detalle["bultos"]],
        "eventos": [
            {
                **ev,
                **dict.fromkeys(_EVENTO_INTERNO),
                "payload": {k: v for k, v in ev["payload"].items() if k not in _PAYLOAD_INTERNO},
            }
            for ev in detalle["eventos"]
        ],
    }


def obtener_envio(s: Session, envio_id: uuid.UUID, *, interno: bool = True) -> dict[str, Any]:
    """Envío visible en el contexto de `s`, con bultos, referencias y eventos. Si no, EnvioNoEncontrado.

    `interno=False` (usuario de cuenta) devuelve la vista reducida (`_vista_cuenta`).
    """
    fila = s.execute(_DETALLE, {"id": envio_id}).mappings().one_or_none()
    if fila is None:
        raise EnvioNoEncontrado(envio_id)
    detalle = dict(fila)
    return detalle if interno else _vista_cuenta(detalle)


# --- Lecturas tipadas de entregas IMILE para otros módulos (ADR-006) -------------------------------------
#
# Los módulos no comparten tablas: el conector IMILE (controles de calidad, 1.3) pide aquí los datos de
# envíos y eventos en vez de leerlos con SQL propio. Solo lectura (regla 3: solo `registrar_evento` escribe
# eventos) y siempre con el contexto RLS de `s`. Se excluyen los eventos con `payload._servidor`
# (CLAVE_SERVIDOR): son los repetidos con otra hora (conflicto, Pitfall 4 de 1.2) y contarlos duplicaría
# entregas. Los días son de America/Bogota; los límites se convierten a UTC en Python para usar el índice
# (cuenta_id, tipo, hora_dispositivo) de 0007.

_ENTREGAS_DEL_DIA = text(
    "select v.id as evento_id, v.envio_id, v.hora_dispositivo as hora, v.payload,"
    " (select l.payload ->> 'municipio_codigo' from app.eventos l"
    "  where l.envio_id = v.envio_id and l.tipo = 'IMILE_LLEGADA'"
    "  and (l.payload -> cast(:clave as text)) is null"
    "  order by l.hora_servidor, l.id limit 1) as municipio_llegada"
    " from app.eventos v"
    " where v.cuenta_id = :c and v.tipo = 'IMILE_ENTREGA' and (v.payload -> cast(:clave as text)) is null"
    " and v.hora_dispositivo >= :inicio and v.hora_dispositivo < :fin"
    " order by v.hora_dispositivo, v.id"
)

_DIAS_DE_ENTREGA = text(
    "select distinct (v.hora_dispositivo at time zone 'America/Bogota')::date as dia from app.eventos v"
    " where v.envio_id = any(:ids) and v.tipo = 'IMILE_ENTREGA'"
    " and (v.payload -> cast(:clave as text)) is null order by dia"
)

_ENTREGAS_POR_DIA = text(
    "select (v.hora_dispositivo at time zone 'America/Bogota')::date as dia, count(*) as n from app.eventos v"
    " where v.cuenta_id = :c and v.tipo = 'IMILE_ENTREGA' and (v.payload -> cast(:clave as text)) is null"
    " and (cast(:inicio as timestamptz) is null or v.hora_dispositivo >= :inicio)"
    " and (cast(:fin as timestamptz) is null or v.hora_dispositivo < :fin)"
    " group by dia order by dia"
)

# Por cuenta (lateral sobre app.cuentas): cada subconsulta usa el índice (cuenta_id, tipo, hora_dispositivo)
# en vez de recorrer todos los eventos.
_ENTREGAS_POR_CUENTA_Y_DIA = text(
    "select c.id as cuenta_id, d.dia, d.n from app.cuentas c cross join lateral ("
    " select (v.hora_dispositivo at time zone 'America/Bogota')::date as dia, count(*) as n"
    " from app.eventos v where v.cuenta_id = c.id and v.tipo = 'IMILE_ENTREGA'"
    " and (v.payload -> cast(:clave as text)) is null"
    " group by dia) d order by c.id, d.dia"
)

# Con varias `guia_aliado` gana la menor por valor, la misma regla de `seguimiento._HECHOS`.
_GUIAS_ALIADO = text(
    "select r.envio_id, min(r.valor) from app.referencias_externas r"
    " where r.envio_id = any(:ids) and r.tipo = 'guia_aliado' group by r.envio_id"
)


@dataclass(frozen=True)
class EntregaImile:
    """Un IMILE_ENTREGA sin conflicto: `hora` = hora_dispositivo (aware) y municipio de su primera llegada."""

    evento_id: uuid.UUID
    envio_id: uuid.UUID
    hora: datetime
    payload: dict[str, Any]
    municipio_llegada: str | None


def _inicio_utc(dia: date) -> datetime:
    """Inicio del día de Bogotá en UTC."""
    return datetime.combine(dia, time(0), BOGOTA).astimezone(UTC)


def entregas_imile_del_dia(s: Session, cuenta_id: uuid.UUID, dia: date) -> list[EntregaImile]:
    """IMILE_ENTREGA sin conflicto de la cuenta cuya hora_dispositivo cae en `dia` de Bogotá."""
    filas = s.execute(
        _ENTREGAS_DEL_DIA,
        {
            "c": cuenta_id,
            "clave": CLAVE_SERVIDOR,
            "inicio": _inicio_utc(dia),
            "fin": _inicio_utc(dia + timedelta(days=1)),
        },
    ).mappings()
    return [EntregaImile(**f) for f in filas]


def dias_de_entrega(s: Session, envio_ids: Sequence[uuid.UUID]) -> list[date]:
    """Días de Bogotá (distintos, ordenados) de los IMILE_ENTREGA sin conflicto de esos envíos."""
    if not envio_ids:
        return []
    filas = s.execute(_DIAS_DE_ENTREGA, {"ids": list(envio_ids), "clave": CLAVE_SERVIDOR}).scalars()
    return list(filas)


def entregas_por_dia(
    s: Session, cuenta_id: uuid.UUID, *, desde: date | None = None, hasta: date | None = None
) -> dict[date, int]:
    """Número de IMILE_ENTREGA sin conflicto por día de Bogotá, con `desde` y `hasta` incluidos."""
    filas = s.execute(
        _ENTREGAS_POR_DIA,
        {
            "c": cuenta_id,
            "clave": CLAVE_SERVIDOR,
            "inicio": None if desde is None else _inicio_utc(desde),
            "fin": None if hasta is None else _inicio_utc(hasta + timedelta(days=1)),
        },
    )
    return {dia: int(n) for dia, n in filas}


def entregas_imile_por_cuenta(s: Session) -> dict[uuid.UUID, dict[date, int]]:
    """`entregas_por_dia` de todas las cuentas visibles en el contexto de `s`, en una sola consulta.

    Solo aparecen las cuentas con al menos un IMILE_ENTREGA sin conflicto; días ordenados.
    """
    salida: dict[uuid.UUID, dict[date, int]] = {}
    for cuenta, dia, n in s.execute(_ENTREGAS_POR_CUENTA_Y_DIA, {"clave": CLAVE_SERVIDOR}):
        salida.setdefault(cuenta, {})[dia] = int(n)
    return salida


def guias_aliado(s: Session, envio_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Referencia `guia_aliado` de cada envío, la menor si hay varias (los que no la tienen no aparecen)."""
    if not envio_ids:
        return {}
    filas = s.execute(_GUIAS_ALIADO, {"ids": list(envio_ids)})
    return {envio_id: valor for envio_id, valor in filas}
