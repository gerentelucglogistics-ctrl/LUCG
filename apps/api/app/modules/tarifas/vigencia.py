"""Alta de tarifas (fase 5.1, ADR-040 §3 y §8). La cadena de vigencias la completa el plan 05.1-06.

Primero el candado exclusivo y después, en sentencias posteriores, todo lo que se lee para decidir.
"""

import uuid
from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.core.restricciones import savepoint
from app.modules.tarifas import consulta, precios
from app.modules.tarifas.errores import TarifaDestinoInvalido, TarifaRetroactiva, TarifaTraslapada
from app.modules.tarifas.esquemas import ExcepcionTarifaIn, TarifaCuentaIn, TarifaCuentaOut

OBJETO_TARIFA = "tarifa_cuenta"
_SIN_TRASLAPE = "tarifas_cuenta_sin_traslape"
_DESTINOS_INVALIDOS = text(
    "select count(*) from unnest(cast(:m as text[]), cast(:z as uuid[])) as e(municipio, zona)"
    " where not exists (select 1 from app.municipios m where m.codigo = e.municipio and m.activo)"
    " or (e.zona is not null and not exists (select 1 from app.zonas z"
    "     where z.id = e.zona and z.municipio_codigo = e.municipio and z.activo))"
)
_INSERTAR = text(
    "insert into app.tarifas_cuenta (cuenta_id, vigente_desde, creado_por) values (:c, :d, :u) returning id"
)
_INSERTAR_REVISION = text(
    "insert into app.tarifa_revisiones (tarifa_id, cuenta_id, numero, tipo, creado_por)"
    " values (:t, :c, 1, 'CREADA', :u) returning id"
)
_INSERTAR_VALORES = text(
    "insert into app.tarifa_valores (revision_id, cuenta_id, municipio_codigo, zona_id, base,"
    " kilos_incluidos, kilo_adicional, bulto_adicional, devolucion) values (:revision, :cuenta,"
    " :municipio_codigo, :zona_id, :base, :kilos_incluidos, :kilo_adicional, :bulto_adicional, :devolucion)"
)


def _validar_destinos(s: Session, excepciones: list[ExcepcionTarifaIn]) -> None:
    if not excepciones:
        return
    parametros = {
        "m": [e.municipio_codigo for e in excepciones],
        "z": [e.zona_id for e in excepciones],
    }
    if s.execute(_DESTINOS_INVALIDOS, parametros).scalar_one():
        raise TarifaDestinoInvalido()


def crear(
    s: Session, cuenta_id: uuid.UUID | None, datos: TarifaCuentaIn, *, hoy: date, actor_id: uuid.UUID
) -> TarifaCuentaOut:
    """Tarifa con su revisión 1 y sus valores; `cuenta_id` nulo es la general. Hoy solo entra la primera:
    cualquier otra vigencia de la cuenta se cruza con ella (`TarifaTraslapada`)."""
    precios.excluir(s, cuenta_id)
    if datos.vigente_desde < hoy:
        raise TarifaRetroactiva(hoy)
    _validar_destinos(s, datos.excepciones)

    with savepoint(s, _SIN_TRASLAPE, TarifaTraslapada):
        tarifa_id: uuid.UUID = s.execute(
            _INSERTAR, {"c": cuenta_id, "d": datos.vigente_desde, "u": actor_id}
        ).scalar_one()
    revision = s.execute(_INSERTAR_REVISION, {"t": tarifa_id, "c": cuenta_id, "u": actor_id}).scalar_one()
    general = datos.valores.model_dump() | {"municipio_codigo": None, "zona_id": None}
    s.execute(
        _INSERTAR_VALORES,
        [
            fila | {"revision": revision, "cuenta": cuenta_id}
            for fila in (general, *(e.model_dump() for e in datos.excepciones))
        ],
    )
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
    return consulta.obtener(s, tarifa_id, hoy=hoy)
