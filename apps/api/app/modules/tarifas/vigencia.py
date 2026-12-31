"""Alta y edición de tarifas: la cadena de vigencias (fase 5.1, D-08; ADR-040 §3 y §8). Como la de los
contratos (`cuentas/contratos.py`), pero la cuenta se toma con `precios.excluir` y no con `for update`.

Primero el candado exclusivo y después, en sentencias posteriores, todo lo que se lee para decidir. Los días
son de Bogotá y los entrega quien llama. `cuenta_id` nulo es la tarifa general, con su propia cadena (D-05).
"""

import uuid
from collections.abc import Sequence
from dataclasses import asdict
from datetime import date, timedelta
from typing import Literal

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.core.restricciones import savepoint
from app.modules.tarifas import lotes, precios
from app.modules.tarifas.calculo import Destino, Valores
from app.modules.tarifas.errores import (
    TarifaCambio,
    TarifaCuentaNoEncontrada,
    TarifaDestinoInvalido,
    TarifaNoEditable,
    TarifaRetroactiva,
    TarifaTraslapada,
)
from app.modules.tarifas.esquemas import ExcepcionTarifaIn, FechaMinimaOut, TarifaCuentaIn, ValoresTarifaIn

OBJETO_TARIFA = "tarifa_cuenta"
_SIN_TRASLAPE = "tarifas_cuenta_sin_traslape"
_UN_DIA = timedelta(days=1)
_DESTINOS_INVALIDOS = text(
    "select count(*) from unnest(cast(:m as text[]), cast(:z as uuid[])) as e(municipio, zona)"
    " where not exists (select 1 from app.municipios m where m.codigo = e.municipio and m.activo)"
    " or (e.zona is not null and not exists (select 1 from app.zonas z"
    "     where z.id = e.zona and z.municipio_codigo = e.municipio and z.activo))"
)
_UNA = text(
    "select cuenta_id, vigente_desde, vigente_hasta, revision_actual from app.tarifas_cuenta where id = :t"
)
_ANTERIOR = text(
    "select id, cuenta_id, vigente_desde, vigente_hasta from app.tarifas_cuenta"
    " where cuenta_id is not distinct from cast(:c as uuid)"
    " and (vigente_hasta is null or vigente_hasta >= :hoy)"
    " and (cast(:t as uuid) is null"
    "   or vigente_desde < (select x.vigente_desde from app.tarifas_cuenta x where x.id = :t))"
    " order by vigente_desde desc limit 1"
)
_INSERTAR = text(
    "insert into app.tarifas_cuenta (cuenta_id, vigente_desde, creado_por) values (:c, :d, :u) returning id"
)
_CERRAR = text("update app.tarifas_cuenta set vigente_hasta = :h where id = :t")
_MOVER = text("update app.tarifas_cuenta set vigente_desde = :d, revision_actual = :n where id = :t")
_INSERTAR_REVISION = text(
    "insert into app.tarifa_revisiones (tarifa_id, cuenta_id, numero, tipo, motivo, envios_cambiados,"
    " creado_por) values (:t, :c, :n, :tipo, :motivo, :envios, :u) returning id"
)
_INSERTAR_VALORES = text(
    "insert into app.tarifa_valores (id, revision_id, cuenta_id, municipio_codigo, zona_id, base,"
    " kilos_incluidos, kilo_adicional, bulto_adicional, devolucion) values (:id, :revision, :cuenta,"
    " :municipio_codigo, :zona_id, :base, :kilos_incluidos, :kilo_adicional, :bulto_adicional, :devolucion)"
)


def validar_destinos(s: Session, excepciones: Sequence[ExcepcionTarifaIn]) -> None:
    if not excepciones:
        return
    parametros = {
        "m": [e.municipio_codigo for e in excepciones],
        "z": [e.zona_id for e in excepciones],
    }
    if s.execute(_DESTINOS_INVALIDOS, parametros).scalar_one():
        raise TarifaDestinoInvalido()


def _anterior(
    s: Session, cuenta_id: uuid.UUID | None, *, hoy: date, excluir_tarifa: uuid.UUID | None = None
) -> RowMapping | None:
    """La que rige o está programada justo antes: la última de la cadena o, al editar `excluir_tarifa`, la que
    va delante de ella. Una que terminó antes de hoy ya no cuenta."""
    parametros = {"c": cuenta_id, "hoy": hoy, "t": excluir_tarifa}
    return s.execute(_ANTERIOR, parametros).mappings().one_or_none()


def _minima(anterior: RowMapping | None, hoy: date) -> FechaMinimaOut:
    if anterior is None:
        return FechaMinimaOut(fecha=hoy, razon="PRIMERA")
    if anterior["vigente_desde"] > hoy:
        return FechaMinimaOut(fecha=anterior["vigente_desde"] + _UN_DIA, razon="CON_PROGRAMADA")
    return FechaMinimaOut(fecha=hoy + _UN_DIA, razon="SIGUIENTE")


def fecha_minima(
    s: Session, cuenta_id: uuid.UUID | None, *, hoy: date, excluir_tarifa: uuid.UUID | None = None
) -> FechaMinimaOut:
    """Desde cuándo puede empezar una tarifa nueva de la cuenta o, con `excluir_tarifa`, esa programada: ni
    ella ni las que van después cuentan. Es la misma regla con que se validan el alta y la edición."""
    return _minima(_anterior(s, cuenta_id, hoy=hoy, excluir_tarifa=excluir_tarifa), hoy)


def _exigir_fecha(desde: date, anterior: RowMapping | None, hoy: date) -> None:
    minima = _minima(anterior, hoy)
    if desde < minima.fecha:
        raise TarifaRetroactiva(minima.fecha, minima.razon)


def _cerrar(s: Session, tarifa: RowMapping, hasta: date, *, actor_id: uuid.UUID) -> None:
    s.execute(_CERRAR, {"h": hasta, "t": tarifa["id"]})
    auditar(
        s,
        actor_id=actor_id,
        accion="TARIFA_CERRADA",
        objeto=OBJETO_TARIFA,
        objeto_id=tarifa["id"],
        antes={"vigente_hasta": tarifa["vigente_hasta"]},
        despues={"vigente_hasta": hasta, "cuenta_id": tarifa["cuenta_id"]},
        motivo=None,
    )


def _destino(datos: ValoresTarifaIn) -> Destino:
    municipio, zona = (
        (datos.municipio_codigo, datos.zona_id) if isinstance(datos, ExcepcionTarifaIn) else (None, None)
    )
    valores = Valores(
        base=datos.base,
        kilos_incluidos=datos.kilos_incluidos,
        kilo_adicional=datos.kilo_adicional,
        bulto_adicional=datos.bulto_adicional,
        devolucion=datos.devolucion,
    )
    return Destino(uuid.uuid4(), municipio, zona, valores)


def destinos_de(valores: ValoresTarifaIn, excepciones: Sequence[ExcepcionTarifaIn]) -> list[Destino]:
    """Los destinos con el id que tendrá cada fila de `app.tarifa_valores`; primero, el de todos."""
    return [_destino(d) for d in (valores, *excepciones)]


def insertar_revision(
    s: Session,
    tarifa_id: uuid.UUID,
    cuenta_id: uuid.UUID | None,
    destinos: Sequence[Destino],
    *,
    numero: int,
    tipo: Literal["CREADA", "EDITADA", "CORREGIDA"],
    motivo: str | None = None,
    envios_cambiados: int = 0,
    actor_id: uuid.UUID,
) -> uuid.UUID:
    """La revisión con sus valores. No avanza `revision_actual` de la tarifa ni toca precios."""
    revision_id: uuid.UUID = s.execute(
        _INSERTAR_REVISION,
        {
            "t": tarifa_id,
            "c": cuenta_id,
            "n": numero,
            "tipo": tipo,
            "motivo": motivo,
            "envios": envios_cambiados,
            "u": actor_id,
        },
    ).scalar_one()
    s.execute(
        _INSERTAR_VALORES,
        [
            asdict(d.valores)
            | {
                "id": d.id,
                "revision": revision_id,
                "cuenta": cuenta_id,
                "municipio_codigo": d.municipio_codigo,
                "zona_id": d.zona_id,
            }
            for d in destinos
        ],
    )
    return revision_id


def _guardar_revision(
    s: Session,
    tarifa_id: uuid.UUID,
    cuenta_id: uuid.UUID | None,
    datos: TarifaCuentaIn,
    *,
    numero: int,
    tipo: Literal["CREADA", "EDITADA"],
    hoy: date,
    actor_id: uuid.UUID,
) -> None:
    """La revisión de un alta o una edición. Si la tarifa rige desde hoy, da precio a lo aceptado desde hoy.

    Una programada no lo necesita al llegar su día: desde entonces cada envío la encuentra al registrarse."""
    destinos = destinos_de(datos.valores, datos.excepciones)
    revision_id = insertar_revision(
        s, tarifa_id, cuenta_id, destinos, numero=numero, tipo=tipo, actor_id=actor_id
    )
    if datos.vigente_desde == hoy:
        lotes.dar_precio(
            s, tarifa_id, cuenta_id, revision_id=revision_id, destinos=destinos, actor_id=actor_id
        )


def crear(
    s: Session, cuenta_id: uuid.UUID | None, datos: TarifaCuentaIn, *, hoy: date, actor_id: uuid.UUID
) -> uuid.UUID:
    """Tarifa nueva al final de la cadena: la anterior, vigente o programada, se cierra el día antes."""
    precios.excluir(s, cuenta_id)
    anterior = _anterior(s, cuenta_id, hoy=hoy)
    _exigir_fecha(datos.vigente_desde, anterior, hoy)
    validar_destinos(s, datos.excepciones)

    with savepoint(s, _SIN_TRASLAPE, TarifaTraslapada):
        if anterior is not None:
            _cerrar(s, anterior, datos.vigente_desde - _UN_DIA, actor_id=actor_id)
        tarifa_id: uuid.UUID = s.execute(
            _INSERTAR, {"c": cuenta_id, "d": datos.vigente_desde, "u": actor_id}
        ).scalar_one()
    _guardar_revision(s, tarifa_id, cuenta_id, datos, numero=1, tipo="CREADA", hoy=hoy, actor_id=actor_id)
    auditar(
        s,
        actor_id=actor_id,
        accion="TARIFA_CREADA",
        objeto=OBJETO_TARIFA,
        objeto_id=tarifa_id,
        antes=None,
        despues={"cuenta_id": cuenta_id, **datos.model_dump(mode="json")},
        motivo=None,
    )
    return tarifa_id


def leer(s: Session, tarifa_id: uuid.UUID) -> RowMapping:
    """Cuenta, vigencia y revisión actual de la tarifa."""
    fila = s.execute(_UNA, {"t": tarifa_id}).mappings().one_or_none()
    if fila is None:  # no existe o la RLS no la deja ver
        raise TarifaCuentaNoEncontrada()
    return fila


def excluir_de(s: Session, tarifa_id: uuid.UUID) -> None:
    """El candado exclusivo con la cuenta de la tarifa, que nunca cambia y por eso se lee antes."""
    precios.excluir(s, leer(s, tarifa_id)["cuenta_id"])


def editar_programada(
    s: Session,
    tarifa_id: uuid.UUID,
    datos: TarifaCuentaIn,
    *,
    revision_vista: int,
    hoy: date,
    actor_id: uuid.UUID,
) -> uuid.UUID:
    """Reemplaza la fecha, los valores y las excepciones de una tarifa que aún no empieza (revisión EDITADA).
    Si ya no está en `revision_vista`, `TarifaCambio`: guardar borraría lo que cambió otra persona.

    Moverla vuelve a cerrar la anterior el día antes. Los dos UPDATE se ordenan para no traslapar nunca: más
    temprano, primero se acorta la anterior; más tarde, primero se mueve la programada.
    """
    excluir_de(s, tarifa_id)
    actual = leer(s, tarifa_id)
    if actual["vigente_desde"] <= hoy:
        raise TarifaNoEditable()
    if actual["revision_actual"] != revision_vista:
        raise TarifaCambio()
    desde, previa = datos.vigente_desde, actual["vigente_desde"]
    anterior = _anterior(s, actual["cuenta_id"], hoy=hoy, excluir_tarifa=tarifa_id)
    _exigir_fecha(desde, anterior, hoy)
    if actual["vigente_hasta"] is not None and desde > actual["vigente_hasta"]:
        raise TarifaTraslapada()  # pasaría por encima de su siguiente: primero se mueve esa
    validar_destinos(s, datos.excepciones)

    numero = actual["revision_actual"] + 1
    with savepoint(s, _SIN_TRASLAPE, TarifaTraslapada):
        if anterior is not None and desde < previa:
            _cerrar(s, anterior, desde - _UN_DIA, actor_id=actor_id)
        s.execute(_MOVER, {"t": tarifa_id, "d": desde, "n": numero})
        if anterior is not None and desde > previa:
            _cerrar(s, anterior, desde - _UN_DIA, actor_id=actor_id)
    _guardar_revision(
        s, tarifa_id, actual["cuenta_id"], datos, numero=numero, tipo="EDITADA", hoy=hoy, actor_id=actor_id
    )
    auditar(
        s,
        actor_id=actor_id,
        accion="TARIFA_EDITADA",
        objeto=OBJETO_TARIFA,
        objeto_id=tarifa_id,
        antes={"vigente_desde": previa, "revision": numero - 1},
        despues={
            "cuenta_id": actual["cuenta_id"],
            "revision": numero,
            **datos.model_dump(mode="json", exclude={"revision_vista"}),
        },
        motivo=None,
    )
    return tarifa_id
