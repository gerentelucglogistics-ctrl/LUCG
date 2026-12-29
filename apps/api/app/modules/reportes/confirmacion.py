"""Verificación previa, confirmación y lectura de la lista de facturables (D-14, D-15 de 4.2, ADR-036; D-13 y
D-15 de 5.1, ADR-040 §8 y §11).

`verificar` es la única evaluación: la usan la pantalla (`obtener_lista`) y el 409 de `confirmar_lista`.
Ninguna lectura escribe. Un mes confirmado se lee de lo congelado, con su huella comprobada, y no se
recalcula; solo `corregidos_despues` se calcula al leer.
"""

import json
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Literal

import sentry_sdk
from sqlalchemy import RowMapping, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.core.restricciones import savepoint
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
    ListaOcupada,
    ListaSinFacturables,
)
from app.modules.reportes.facturables import (
    Panorama,
    corregidos_de,
    lista_de,
    meses_por_cobrar,
    panorama,
)
from app.modules.tarifas import precios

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
    "insert into app.lista_facturable_envios (lista_id, cuenta_id, envio_id, clase, hecho_en, valor)"
    " values (:lista, :cuenta, :envio, :clase, :hecho, :valor)"
)
# Las filas que las llaves foráneas de la lista van a pedir. Se esperan antes de tener ningún envío.
_BLOQUEAR_CUENTA = text("select 1 from app.cuentas where id = :cuenta for key share")
_BLOQUEAR_ACTOR = text("select 1 from app.usuarios where id = :actor for key share")
# `nowait`: hay operaciones que bloquean varios envíos sin orden por id; esperar uno teniendo otros podría
# cerrar un ciclo con ellas (ADR-040 §8).
_BLOQUEAR_ENVIOS = text("select id from app.envios where id = any(:envios) order by id for key share nowait")
_LOCK_NOT_AVAILABLE = "55P03"
_INTENTOS: Final = 5
_PAUSA_S: Final = 0.2

CodigoVerificacion = Literal[
    "MES_NO_TERMINADO",
    "MES_ANTERIOR_SIN_CONFIRMAR",
    "IMPORTACIONES_SIN_TERMINAR",
    "CONFLICTOS_ABIERTOS",
    "ENVIOS_POR_REVISAR",
    "ENVIOS_SIN_TARIFA",
    "ENVIOS_SIN_PESO",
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


def verificar(
    s: Session, p: Panorama, lista: ContenidoConValores, ahora: datetime
) -> tuple[ItemVerificacion, ...]:
    """Los ítems de la lista de un mes sin confirmar, en orden fijo. IMPORTACIONES_SIN_TERMINAR solo sale si
    la cuenta usa conector; un mes anterior sin nada que cobrar no bloquea (no se confirma)."""
    cuenta, periodo = lista.cuenta.id, lista.periodo
    parametros = {"cuenta": cuenta}
    anteriores = [m for m in meses_por_cobrar(p) if m < periodo]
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
    por_revisar = {f.envio_id for f in lista.por_revisar}
    items += [
        _item("CONFLICTOS_ABIERTOS", s.execute(_CONFLICTOS, parametros).scalar_one(), bloquea=False),
        _item("ENVIOS_POR_REVISAR", len(por_revisar), bloquea=False),
        _item("ENVIOS_SIN_TARIFA", lista.totales.sin_tarifa, bloquea=False),
        _item("ENVIOS_SIN_PESO", lista.totales.sin_peso, bloquea=False),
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
    return ListaLeida(
        estado="CONFIRMADA",
        contenido=leer_contenido(fila["contenido"]),
        huella=fila["huella"],
        confirmada_en=fila["confirmada_en"],
        confirmada_por_nombre=fila["confirmada_por_nombre"],
        items=(),
        puede_confirmar=False,
        corregidos_despues=corregidos_de(s, cuenta_id, periodo),
    )


def obtener_lista(s: Session, cuenta_id: uuid.UUID, periodo: str, *, ahora: datetime) -> ListaLeida:
    """La lista confirmada o, si no la hay, el borrador con su verificación previa. La cuenta debe existir y
    ser visible."""
    fila = s.execute(_LISTA, {"cuenta": cuenta_id, "periodo": periodo}).mappings().first()
    if fila is not None:
        return _congelada(s, cuenta_id, periodo, fila)
    p = panorama(s, cuenta_id)
    contenido = lista_de(p, periodo)
    items = verificar(s, p, contenido, ahora)
    return ListaLeida(
        estado="BORRADOR",
        contenido=contenido,
        huella=huella(contenido.model_dump(mode="json")),
        confirmada_en=None,
        confirmada_por_nombre=None,
        items=items,
        puede_confirmar=not _bloqueos(items) and periodo in meses_por_cobrar(p),
        corregidos_despues=(),
    )


def _pausar(segundos: float) -> None:
    """La espera entre intentos; las pruebas la reemplazan."""
    time.sleep(segundos)


def _bloquear_envios(s: Session, envios: Sequence[uuid.UUID]) -> None:
    """Todos o ninguno, sin esperar a quien los tenga; tras unos intentos, `ListaOcupada`."""
    for intento in range(_INTENTOS):
        if intento:
            _pausar(_PAUSA_S)
        try:
            # Al fallar, el savepoint suelta los que alcanzó a tomar.
            with s.begin_nested():
                s.execute(_BLOQUEAR_ENVIOS, {"envios": envios})
            return
        except OperationalError as e:
            if getattr(e.orig, "sqlstate", None) != _LOCK_NOT_AVAILABLE:
                raise
    raise ListaOcupada()


def _lo_revisado(
    s: Session, cuenta_id: uuid.UUID, periodo: str, huella_vista: str
) -> tuple[Panorama, ContenidoConValores, dict[str, Any]]:
    """La lista calculada ahora y su JSON, si es la que se vio; si no, `ListaCambio`."""
    p = panorama(s, cuenta_id)
    lista = lista_de(p, periodo)
    # El mismo dict da la huella y el JSON congelado.
    contenido = lista.model_dump(mode="json")
    if huella(contenido) != huella_vista:
        raise ListaCambio()
    return p, lista, contenido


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

    Orden (ADR-040 §8): candado de la cuenta → ¿ya confirmada? → calcular → envíos de la lista (LISTA_OCUPADA)
    → candado compartido de las tarifas → volver a calcular → verificación previa (LISTA_BLOQUEADA) → nada
    que cobrar (LISTA_SIN_FACTURABLES) → lista y renglones → auditoría. Los dos cálculos tienen que dar la
    huella vista (LISTA_CAMBIO): por eso el segundo no puede traer un envío sin bloquear, y lo que se guarda
    es lo que se revisó. Con los envíos tomados solo se espera a quien escribe una tarifa, que nunca bloquea
    envíos.

    La transacción debe ir en READ COMMITTED, para ver lo que confirmó quien tenía el candado. No hace commit.

    `confirmada_en` es `ahora` y no `now()`: se compara con la hora de registro de las correcciones.
    """
    s.execute(_BLOQUEAR, {"k": f"facturables:{cuenta_id}"})
    existente = s.execute(_LISTA, {"cuenta": cuenta_id, "periodo": periodo}).mappings().first()
    if existente is not None:
        return uuid.UUID(str(existente["id"]))
    s.execute(_BLOQUEAR_CUENTA, {"cuenta": cuenta_id})
    s.execute(_BLOQUEAR_ACTOR, {"actor": actor_id})
    _, lista, _ = _lo_revisado(s, cuenta_id, periodo, huella_vista)
    _bloquear_envios(s, [f.envio_id for f in lista.facturables] + [f.envio_id for f in lista.devueltos])
    precios.compartir(s)
    p, lista, contenido = _lo_revisado(s, cuenta_id, periodo, huella_vista)
    if bloqueos := _bloqueos(verificar(s, p, lista, ahora)):
        raise ListaBloqueada(bloqueos)
    if periodo not in meses_por_cobrar(p):
        raise ListaSinFacturables()

    # Las dos restricciones dicen lo mismo: el envío ya salió en otra lista.
    with (
        savepoint(s, "lista_facturable_envios_una_vez", ListaCambio),
        savepoint(s, "lista_facturable_un_cobro", ListaCambio),
    ):
        lista_id: uuid.UUID = s.execute(
            _INSERTAR_LISTA,
            {
                "cuenta": cuenta_id,
                "periodo": periodo,
                "evento": lista.evento_facturable.value,
                "contenido": json.dumps(contenido),
                "huella": huella_vista,
                "actor": actor_id,
                "ahora": ahora,
            },
        ).scalar_one()
        renglones = [("FACTURABLE", f.envio_id, f.hecho_en, f.valor) for f in lista.facturables]
        renglones += [("DEVUELTO", f.envio_id, f.hecho_en, f.valor) for f in lista.devueltos]
        s.execute(
            _INSERTAR_ENVIO,
            [
                {
                    "lista": lista_id,
                    "cuenta": cuenta_id,
                    "envio": envio,
                    "clase": clase,
                    "hecho": hecho,
                    "valor": valor,
                }
                for clase, envio, hecho, valor in renglones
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
            "huella": huella_vista,
            **lista.totales.model_dump(),
        },
        motivo=None,
    )
    return lista_id
