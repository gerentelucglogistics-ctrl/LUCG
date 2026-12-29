"""Verificación previa, confirmación y lectura de la lista de facturables (D-14, D-15 de 4.2, ADR-036).

`verificar` es la única evaluación: la usan la pantalla (`obtener_lista`) y el 409 de `confirmar_lista`.
Ninguna lectura escribe. Un mes confirmado se lee de lo congelado, con su huella comprobada, y no se
recalcula; solo `corregidos_despues` se calcula al leer.
"""

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import sentry_sdk
from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.modules.cuentas.servicio import usa_conector
from app.modules.liquidacion.periodos import mes_terminado
from app.modules.recepcion.contenido import huella
from app.modules.reportes.contenido_facturables import (
    ContenidoConValores,
    ContenidoFacturables,
    FilaPorRevisar,
    leer_contenido,
)
from app.modules.reportes.errores import (
    IntegridadReporte,
    ListaBloqueada,
    ListaCambio,
    ListaSinFacturables,
)
from app.modules.reportes.facturables import Panorama, lista_de, panorama

_CONECTOR = "IMILE"
_LISTA = text(
    "select l.id, l.contenido, l.huella, l.confirmada_en, u.nombre as confirmada_por_nombre"
    " from app.listas_facturables l left join app.usuarios u on u.id = l.confirmada_por"
    " where l.cuenta_id = :cuenta and l.periodo = :periodo"
)
_IMPORTACIONES = text(
    "select count(*) from app.importaciones where cuenta_id = :cuenta"
    " and estado in ('PENDIENTE', 'PROCESANDO')"
)
_CONFLICTOS = text(
    "select count(*) from app.conflictos_sync where cuenta_id = :cuenta and estado = 'ABIERTO'"
)

# Un candado por cuenta, no por mes: confirmar un mes cambia el destino de lo pendiente de los demás.
_BLOQUEAR = text("select pg_advisory_xact_lock(hashtextextended(:k, 0))")
_INSERTAR_LISTA = text(
    "insert into app.listas_facturables (cuenta_id, periodo, evento_facturable, contenido, huella,"
    " confirmada_por, confirmada_en) values (:cuenta, :periodo, :evento, cast(:contenido as jsonb), :huella,"
    " :actor, :ahora) returning id"
)
_INSERTAR_ENVIO = text(
    "insert into app.lista_facturable_envios (lista_id, cuenta_id, envio_id, clase, hecho_en)"
    " values (:lista, :cuenta, :envio, :clase, :hecho)"
)

CodigoVerificacion = Literal[
    "MES_NO_TERMINADO",
    "MES_ANTERIOR_SIN_CONFIRMAR",
    "IMPORTACIONES_SIN_TERMINAR",
    "CONFLICTOS_ABIERTOS",
    "ENVIOS_POR_REVISAR",
]


@dataclass(frozen=True)
class ItemVerificacion:
    """Un ítem de la verificación previa. `bloquea`: si no se cumple, no se puede confirmar. `periodo`: el mes
    más antiguo por confirmar, solo en MES_ANTERIOR_SIN_CONFIRMAR."""

    codigo: CodigoVerificacion
    cumplido: bool
    bloquea: bool
    conteo: int
    periodo: str | None = None


@dataclass(frozen=True)
class ListaLeida:
    estado: Literal["BORRADOR", "CONFIRMADA"]
    #: Versión 1, sin valores, solo en lo confirmado antes de la fase 5.1.
    contenido: ContenidoFacturables | ContenidoConValores
    huella: str
    confirmada_en: datetime | None
    confirmada_por_nombre: str | None
    items: tuple[ItemVerificacion, ...]
    puede_confirmar: bool
    corregidos_despues: tuple[FilaPorRevisar, ...]


def _item(
    codigo: CodigoVerificacion, conteo: int, *, bloquea: bool, periodo: str | None = None
) -> ItemVerificacion:
    return ItemVerificacion(codigo, conteo == 0, bloquea, conteo, periodo)


def verificar(s: Session, panorama: Panorama, periodo: str, ahora: datetime) -> tuple[ItemVerificacion, ...]:
    """Los ítems de un mes sin confirmar, en orden fijo. IMPORTACIONES_SIN_TERMINAR solo sale si la cuenta usa
    conector; un mes anterior sin facturables no bloquea (no se confirma)."""
    cuenta = panorama.cuenta.id
    parametros = {"cuenta": cuenta}
    anteriores = sorted(m for m in panorama.facturables if m < periodo)
    items = [
        _item("MES_NO_TERMINADO", int(not mes_terminado(periodo, ahora)), bloquea=True),
        _item(
            "MES_ANTERIOR_SIN_CONFIRMAR",
            len(anteriores),
            bloquea=True,
            periodo=next(iter(anteriores), None),
        ),
    ]
    if usa_conector(s, cuenta, _CONECTOR):
        conteo = s.execute(_IMPORTACIONES, parametros).scalar_one()
        items.append(_item("IMPORTACIONES_SIN_TERMINAR", conteo, bloquea=True))
    por_revisar = {f.envio_id for f in panorama.por_revisar.get(periodo, [])}
    items += [
        _item("CONFLICTOS_ABIERTOS", s.execute(_CONFLICTOS, parametros).scalar_one(), bloquea=False),
        _item("ENVIOS_POR_REVISAR", len(por_revisar), bloquea=False),
    ]
    return tuple(items)


def _bloqueos(items: tuple[ItemVerificacion, ...]) -> list[tuple[str, int]]:
    return [(i.codigo, i.conteo) for i in items if i.bloquea and not i.cumplido]


def _congelada(s: Session, cuenta_id: uuid.UUID, periodo: str, fila: RowMapping) -> ListaLeida:
    """Lo congelado, si su contenido cuadra con la huella; si no, aviso a Sentry solo con el periodo."""
    if huella(fila["contenido"]) != fila["huella"]:
        sentry_sdk.capture_message(
            "reportes: huella de lista de facturables no coincide",
            level="error",
            tags={"periodo": periodo},
        )
        raise IntegridadReporte()
    corregidos = panorama(s, cuenta_id).corregidos
    return ListaLeida(
        estado="CONFIRMADA",
        contenido=leer_contenido(fila["contenido"]),
        huella=fila["huella"],
        confirmada_en=fila["confirmada_en"],
        confirmada_por_nombre=fila["confirmada_por_nombre"],
        items=(),
        puede_confirmar=False,
        corregidos_despues=tuple(f for f in corregidos if f.periodo_listado == periodo),
    )


def obtener_lista(s: Session, cuenta_id: uuid.UUID, periodo: str, *, ahora: datetime) -> ListaLeida:
    """La lista confirmada o, si no la hay, el borrador con su verificación previa. La cuenta debe existir y
    ser visible."""
    fila = s.execute(_LISTA, {"cuenta": cuenta_id, "periodo": periodo}).mappings().first()
    if fila is not None:
        return _congelada(s, cuenta_id, periodo, fila)
    p = panorama(s, cuenta_id)
    contenido = lista_de(p, periodo)
    items = verificar(s, p, periodo, ahora)
    return ListaLeida(
        estado="BORRADOR",
        contenido=contenido,
        huella=huella(contenido.model_dump(mode="json")),
        confirmada_en=None,
        confirmada_por_nombre=None,
        items=items,
        puede_confirmar=not _bloqueos(items) and contenido.totales.envios > 0,
        corregidos_despues=(),
    )


def confirmar_lista(
    s: Session,
    cuenta_id: uuid.UUID,
    periodo: str,
    *,
    huella_vista: str,
    actor_id: uuid.UUID,
    ahora: datetime,
) -> uuid.UUID:
    """Congela el borrador de un mes y devuelve el id de la lista; si ya estaba confirmada, esa, sin mirar la
    huella.

    Orden: candado de la cuenta → ¿ya confirmada? → recalcular → huella vista (LISTA_CAMBIO) → verificación
    previa (LISTA_BLOQUEADA) → vacía (LISTA_SIN_FACTURABLES) → lista y renglones → auditoría. La transacción
    debe ir en READ COMMITTED, para ver lo que confirmó quien tenía el candado. No hace commit.

    `confirmada_en` es `ahora` y no `now()`: se compara con la hora de registro de las correcciones.
    """
    s.execute(_BLOQUEAR, {"k": f"facturables:{cuenta_id}"})
    existente = s.execute(_LISTA, {"cuenta": cuenta_id, "periodo": periodo}).mappings().first()
    if existente is not None:
        return uuid.UUID(str(existente["id"]))
    p = panorama(s, cuenta_id)
    lista = lista_de(p, periodo)
    # El mismo dict da la huella y el JSON congelado.
    contenido = lista.model_dump(mode="json")
    calculada = huella(contenido)
    if calculada != huella_vista:
        raise ListaCambio()
    if bloqueos := _bloqueos(verificar(s, p, periodo, ahora)):
        raise ListaBloqueada(bloqueos)
    if not lista.facturables:
        raise ListaSinFacturables()

    lista_id: uuid.UUID = s.execute(
        _INSERTAR_LISTA,
        {
            "cuenta": cuenta_id,
            "periodo": periodo,
            "evento": lista.evento_facturable.value,
            "contenido": json.dumps(contenido),
            "huella": calculada,
            "actor": actor_id,
            "ahora": ahora,
        },
    ).scalar_one()
    renglones = [("FACTURABLE", f.envio_id, f.hecho_en) for f in lista.facturables]
    renglones += [("DEVUELTO", f.envio_id, f.hecho_en) for f in lista.devueltos]
    s.execute(
        _INSERTAR_ENVIO,
        [
            {"lista": lista_id, "cuenta": cuenta_id, "envio": envio, "clase": clase, "hecho": hecho}
            for clase, envio, hecho in renglones
        ],
    )
    auditar(
        s,
        actor_id=actor_id,
        accion="LISTA_FACTURABLES_CONFIRMADA",
        objeto="listas_facturables",
        objeto_id=lista_id,
        antes=None,
        despues={
            "cuenta_id": cuenta_id,
            "periodo": periodo,
            "huella": calculada,
            **lista.totales.model_dump(),
        },
        motivo=None,
    )
    return lista_id
