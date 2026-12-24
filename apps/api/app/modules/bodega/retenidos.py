"""Vista de retenidos (fase 2.5, R32; D-18; RESEARCH Patrón 5).

Un renglón por bulto BLOQUEADO_BODEGA con su bloqueo vigente: el último BLOQUEADO del bulto (join lateral;
`bulto_id is null` tolera bloqueos por envío anteriores a 2.5). Quién retuvo sale de `app.usuarios.nombre`.
«Días retenido» son días calendario de America/Bogota entre `desde` y `ahora`, calculados aquí y no en el
navegador (regla 5); `ahora` es inyectable para las pruebas. La marca «por devolver» y sus acciones (D-05 de
4.1) salen de `envios.devolucion`, con los estados de todos los bultos del envío, no solo del retenido. Solo
lectura: no escribe nada.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.bodega.comun import proponer_zona
from app.modules.bodega.esquemas import PaginaRetenidos, RetenidoOut
from app.modules.envios.devolucion import acciones_devolucion, por_devolver_de
from app.modules.envios.plazos import BOGOTA

# El bloqueo vigente de cada bulto retenido: join lateral del último BLOQUEADO (índice eventos
# (envio_id, hora_servidor)).
_ORIGEN = (
    " from app.bultos b"
    " join app.envios e on e.id = b.envio_id"
    " join app.cuentas c on c.id = e.cuenta_id"
    " join lateral ("
    "   select x.payload, x.actor_id, x.hora_servidor from app.eventos x"
    "    where x.envio_id = b.envio_id and x.tipo = 'BLOQUEADO' and (x.bulto_id = b.id or x.bulto_id is null)"
    "    order by x.hora_servidor desc, x.id desc limit 1"
    " ) ev on true"
)
_FILTROS = (
    " where b.estado = 'BLOQUEADO_BODEGA'"
    " and (cast(:cuenta as uuid) is null or e.cuenta_id = :cuenta)"
    " and (cast(:motivo as text) is null or ev.payload->>'motivo' = :motivo)"
)
_TOTAL = text("select count(*)" + _ORIGEN + _FILTROS)
_PAGINA = text(
    "select b.id as bulto_id, b.codigo, e.id as envio_id, e.guia_lucg, e.cuenta_id, c.nombre as cuenta,"  # noqa: S608 (constantes)
    " ev.payload->>'motivo' as motivo, m.nombre as motivo_nombre, ev.payload->>'observacion' as observacion,"
    " u.nombre as retenido_por, ev.hora_servidor as desde,"
    " (select array_agg(x.estado::text) from app.bultos x where x.envio_id = e.id) as estados_envio"
    + _ORIGEN
    + " left join app.motivos_bloqueo m on m.codigo = ev.payload->>'motivo'"
    " left join app.usuarios u on u.id = ev.actor_id"
    + _FILTROS
    + " order by ev.hora_servidor, b.id offset :pos limit :lim"
)


def dias_retenido(desde: datetime, ahora: datetime) -> int:
    """Días calendario de America/Bogota entre `desde` y `ahora` (23:30 → 00:30 del día siguiente = 1)."""
    return (ahora.astimezone(BOGOTA).date() - desde.astimezone(BOGOTA).date()).days


def listar_retenidos(
    s: Session,
    *,
    cuenta_id: uuid.UUID | None,
    motivo: str | None,
    posicion: int,
    limite: int,
    ahora: datetime | None = None,
) -> PaginaRetenidos:
    """Bultos retenidos, el más antiguo primero; cada filtro aplica solo si viene."""
    ahora = ahora or datetime.now(UTC)
    filtros = {"cuenta": cuenta_id, "motivo": motivo}
    total = s.execute(_TOTAL, filtros).scalar_one()
    filas = s.execute(_PAGINA, {**filtros, "pos": posicion, "lim": limite}).mappings().all()
    envios = {f["envio_id"] for f in filas}
    zonas = {e: proponer_zona(s, e) for e in envios}  # una vez por envío
    marcados = por_devolver_de(s, list(envios))
    renglones = []
    for f in filas:
        datos = dict(f)
        marcado = f["envio_id"] in marcados
        acciones = acciones_devolucion(datos.pop("estados_envio"), marcado)
        renglones.append(
            RetenidoOut(
                **datos,
                dias_retenido=dias_retenido(f["desde"], ahora),
                zona_actual=zonas[f["envio_id"]].actual,
                zona_propuesta=zonas[f["envio_id"]].propuesta,
                por_devolver=marcado,
                acciones_devolucion=acciones,
            )
        )
    return PaginaRetenidos(total=total, renglones=renglones)
