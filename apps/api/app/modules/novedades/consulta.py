"""Lista «Novedades» de la consola (fase 3.4, D-15; ADR-033 §7). Solo lectura.

Qué entra (por bultos, Pitfall 4: el estado del envío no basta, un ENTREGADO_PARCIAL puede tener un bulto
CON_NOVEDAD). Un envío no terminal con al menos un INTENTO_FALLIDO de USUARIO sin conflicto aparece si:

- algún bulto está CON_NOVEDAD o REPROGRAMADO (sigue en la calle, con el repartidor);
- algún bulto está DEVUELTO_BODEGA: «devuelto a bodega por novedad» = DEVUELTO_BODEGA con INTENTO_FALLIDO
  previo (el agotado espera ahí al coordinador, D-16);
- algún bulto está DISPONIBLE_ASIGNACION (el retorno ya lo reintentó, o lo decidió el coordinador) y el envío
  tiene los intentos agotados (la ventana venció sola) o una fecha acordada vigente. Un disponible sin nada
  de eso ya no pide decisión: no aparece.

Un envío entregado (o en otro estado terminal) tras una novedad no aparece (D-03).

La causa, el repartidor y la hoja son los del último INTENTO_FALLIDO por hora efectiva (`app.hora_efectiva`,
nunca `hora_dispositivo` crudo): la hoja sale de `payload.hoja_ruta_id` del intento, no de
`bultos.hoja_ruta_id` (el retorno la limpia). La política (usados / máximo, ventana, agotado, fecha acordada)
se calcula con una sola llamada a `envios.intentos.politicas_de` para todo el lote; con ella y los estados de
los bultos, `decisiones_permitidas` dice qué acepta hoy el POST (WR-08 de la revisión de 3.4).
`reprogramar_hasta` (D-15, ADR-034 §11) sale de `reprogramar_hasta_de` para el mismo lote, sin simular un
fallido. La marca «por devolver»
y sus acciones (D-05 de 4.1) salen de `envios.devolucion`, también con una lectura para todo el lote; por
devolver no hay decisión que ofrecer (D-01 de 4.1, ADR-035 §3). Sin nota, fotos
ni punto GPS (Hallazgo 5, T-3.4-41). Una sola consulta constante; la RLS del contexto decide qué cuentas se
ven.

Filtros del tablero y semáforo (D-08, D-14 de 4.3): el tablero cuenta con esta misma función. «Sin decidir»
(`decision="pendiente"`) es al menos una decisión permitida y ninguna fecha acordada vigente; por devolver no
tiene decisiones. El nivel usa el umbral del contrato de cada cuenta (`envios.semaforo`), leído una vez.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any, Literal

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.modules.envios.devolucion import acciones_devolucion, por_devolver_de
from app.modules.envios.esquemas import CLAVE_SERVIDOR
from app.modules.envios.estados import TERMINALES, EstadoOperativo
from app.modules.envios.intentos import politicas_de, reprogramar_hasta_de
from app.modules.envios.semaforo import horas_amarillo_por_cuenta, nivel_de
from app.modules.etiquetas.codigo import codigo_mostrado
from app.modules.novedades.decisiones import decisiones_permitidas
from app.modules.novedades.esquemas import BultoNovedadOut, EstadoNovedad, NovedadOut

_E = EstadoOperativo
#: Estados de bulto que siempre ponen el envío en la lista (con INTENTO_FALLIDO previo).
SIEMPRE_EN_LISTA = frozenset({_E.CON_NOVEDAD.value, _E.REPROGRAMADO.value, _E.DEVUELTO_BODEGA.value})
_DISPONIBLE = _E.DISPONIBLE_ASIGNACION.value
_CANDIDATOS = sorted(SIEMPRE_EN_LISTA | {_DISPONIBLE})
_TERMINALES = sorted(e.value for e in TERMINALES)

# INTENTO_FALLIDO que cuenta: de USUARIO, con hora efectiva y sin conflicto (como `envios.intentos`).
FALLIDO_VALIDO = (
    " v.envio_id = e.id and v.tipo = 'INTENTO_FALLIDO' and v.actor_tipo = 'USUARIO'"
    " and app.hora_efectiva(v) is not null"
    " and (v.payload -> cast(:clave as text) -> 'conflicto') is null"
)
# Un renglón por bulto de cada envío candidato. Sin relación (IMILE) la posición es el orden por (codigo, id)
# dentro del envío; `de_captura`, como en hojas_ruta/hojas.py.
_FILAS = text(
    "with candidatos as ("  # noqa: S608 (constantes)
    " select distinct x.envio_id as id from app.bultos x join app.envios e on e.id = x.envio_id"
    " where x.estado::text = any(:candidatos) and e.estado_operativo::text <> all(:terminales)"
    " and e.cuenta_id = coalesce(cast(:cuenta as uuid), e.cuenta_id)"
    f" and exists (select 1 from app.eventos v where{FALLIDO_VALIDO})"
    ")"
    " select e.id as envio_id, e.guia_lucg as guia, e.cuenta_id, c.nombre as cuenta_nombre, e.fecha_limite,"
    " e.estado_operativo::text as estado_envio, b.id as bulto_id, b.codigo, b.estado::text as estado,"
    " coalesce(rel.origen = 'CAPTURA' or not rb.anunciado, false) as de_captura,"
    " coalesce(rb.posicion, (select count(*) from app.bultos x where x.envio_id = b.envio_id"
    "   and (x.codigo, x.id) <= (b.codigo, b.id))) as posicion,"
    " (select count(*) from app.bultos x where x.envio_id = b.envio_id) as total,"
    " u.causa, cn.nombre as causa_nombre, u.hoja_ruta_id, u.hora as ultimo_intento_en,"
    " r.nombre as repartidor_nombre"
    " from candidatos k join app.envios e on e.id = k.id join app.cuentas c on c.id = e.cuenta_id"
    " join app.bultos b on b.envio_id = e.id"
    " left join app.relacion_bultos rb on rb.bulto_id = b.id"
    " left join app.relaciones rel on rel.id = rb.relacion_id"
    " left join lateral ("
    "   select v.payload ->> 'causa' as causa, cast(v.payload ->> 'hoja_ruta_id' as uuid) as hoja_ruta_id,"
    "   app.hora_efectiva(v) as hora from app.eventos v"
    f"   where{FALLIDO_VALIDO}"
    "   order by app.hora_efectiva(v) desc, v.hora_servidor desc limit 1"
    " ) u on true"
    " left join app.causas_novedad cn on cn.codigo = u.causa"
    " left join app.hojas_ruta h on h.id = u.hoja_ruta_id"
    " left join app.repartidores r on r.id = h.repartidor_id"
    " order by e.guia_lucg, posicion, b.id"
)


def _bulto(f: RowMapping) -> BultoNovedadOut:
    posicion = int(f["posicion"])
    return BultoNovedadOut(
        bulto_id=f["bulto_id"],
        codigo_mostrado=codigo_mostrado(
            f["codigo"], de_captura=bool(f["de_captura"]), guia=f["guia"], posicion=posicion
        ),
        posicion=f"{posicion} de {f['total']}",
        estado=EstadoOperativo(f["estado"]),
    )


def sin_decidir(permitidas: Sequence[str], fecha_acordada: date | None) -> bool:
    """«Sin decidir»: hay al menos una decisión que tomar y ninguna fecha acordada vigente. La usan el filtro
    `decision="pendiente"` y la cifra del tablero."""
    return bool(permitidas) and fecha_acordada is None


def listar_novedades(
    s: Session,
    principal: Principal,
    *,
    agotados: bool | None = None,
    estado: EstadoNovedad | None = None,
    cuenta_id: uuid.UUID | None = None,
    decision: Literal["pendiente"] | None = None,
    ahora: datetime | None = None,
) -> list[NovedadOut]:
    """Envíos con novedad (ver el docstring del módulo), los de intento más antiguo primero. `agotados`
    deja solo los agotados (True) o los que no (False); `estado`, los que tienen algún bulto en ese estado;
    `cuenta_id`, los de esa cuenta; `decision`, los que están sin decidir. `ahora` (por defecto la hora del
    servidor) decide la ventana de intentos y el nivel, y sale en `calculado_en`."""
    fijar_contexto(s, principal)
    momento = ahora or datetime.now(UTC)
    params = {
        "candidatos": _CANDIDATOS,
        "terminales": _TERMINALES,
        "clave": CLAVE_SERVIDOR,
        "cuenta": cuenta_id,
    }
    por_envio: dict[uuid.UUID, list[RowMapping]] = defaultdict(list)
    for f in s.execute(_FILAS, params).mappings():
        por_envio[f["envio_id"]].append(f)
    politicas = politicas_de(s, list(por_envio), momento)
    # D-15: sin simular un fallido (el coordinador no lo registra).
    hasta = reprogramar_hasta_de(s, list(por_envio), momento, simular_fallido=False)
    marcados = por_devolver_de(s, list(por_envio))
    horas = horas_amarillo_por_cuenta(s, list({f[0]["cuenta_id"] for f in por_envio.values()}))

    salida: list[NovedadOut] = []
    for envio_id, filas in por_envio.items():
        p = politicas[envio_id]
        estados = {f["estado"] for f in filas}
        if not estados & SIEMPRE_EN_LISTA and not (p.agotado or p.fecha_acordada is not None):
            continue
        if estado is not None and estado not in estados:
            continue
        if agotados is not None and p.agotado != agotados:
            continue
        f0: Any = filas[0]
        estados_bultos = [f["estado"] for f in filas]
        marcado = envio_id in marcados
        permitidas = [] if marcado else decisiones_permitidas(estados_bultos, p)
        if decision == "pendiente" and not sin_decidir(permitidas, p.fecha_acordada):
            continue
        salida.append(
            NovedadOut(
                envio_id=envio_id,
                guia=f0["guia"],
                cuenta_id=f0["cuenta_id"],
                cuenta_nombre=f0["cuenta_nombre"],
                estado_envio=EstadoOperativo(f0["estado_envio"]),
                bultos=[_bulto(f) for f in filas],
                causa=f0["causa"],
                causa_nombre=f0["causa_nombre"],
                intentos_usados=p.usados,
                intentos_maximo=p.maximo,
                ventana_vence=p.ventana_vence,
                agotado=p.agotado,
                fecha_acordada=p.fecha_acordada,
                reprogramar_hasta=hasta[envio_id],
                repartidor_nombre=f0["repartidor_nombre"],
                hoja_ruta_id=f0["hoja_ruta_id"],
                ultimo_intento_en=f0["ultimo_intento_en"],
                fecha_limite=f0["fecha_limite"],
                nivel=nivel_de(f0["fecha_limite"], horas[f0["cuenta_id"]], momento),
                calculado_en=momento,
                decisiones_permitidas=permitidas,
                por_devolver=marcado,
                acciones_devolucion=acciones_devolucion(estados_bultos, marcado),
            )
        )
    salida.sort(key=lambda n: (n.ultimo_intento_en or momento, n.guia))
    return salida
