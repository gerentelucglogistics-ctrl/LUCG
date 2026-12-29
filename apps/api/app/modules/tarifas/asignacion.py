"""Asignar una tarifa a un envío sin precio o a todos los de una cuenta (D-05, D-12, D-22; ADR-040 §5 a §8).

`ver_efecto` y `asignar` comparten `_calcular`: lo que se revisa es lo que se aplica. Los envíos salen del
filtro de `por_resolver`, en el servidor, y la huella cubre la tarifa con su revisión y el precio de cada uno;
si al aplicar es otra, no se escribe nada (T-5.1-32).

Un envío que ya tiene precio nunca cambia (D-07). De `app.envios` solo se lee, sin bloquear.
"""

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.modules.cuentas.errores import CuentaNoEncontrada
from app.modules.envios.errores import EnvioNoEncontrado
from app.modules.recepcion.contenido import huella
from app.modules.tarifas import lotes, precios
from app.modules.tarifas.calculo import Destino, Valores, calcular, general_de
from app.modules.tarifas.errores import EfectoCambio, EnvioConPrecio, EnvioNoAsignable, TarifaNoAsignable
from app.modules.tarifas.esquemas_asignacion import (
    AlcanceEnvioIn,
    AlcanceIn,
    AsignacionTarifaOut,
    EfectoAsignacionOut,
    OpcionTarifaOut,
)
from app.modules.tarifas.por_resolver import FILTRO, TARIFA_ASIGNABLE
from app.modules.tarifas.vigencia import OBJETO_TARIFA

_CUENTA = text("select 1 from app.cuentas where id = :c")
_CUENTA_DEL_ENVIO = text("select cuenta_id from app.envios where id = :e")
_SITUACION = text("select situacion_precio from app.precios_envio where envio_id = :e")
_DE_SU_REVISION = (
    " from app.tarifas_cuenta t join app.cuentas c on c.id = :c"
    " join app.tarifa_revisiones r on r.tarifa_id = t.id and r.numero = t.revision_actual"
    " join app.tarifa_valores v on v.revision_id = r.id"
    f" where {TARIFA_ASIGNABLE}"
)
_OPCIONES = text(
    "select t.id, t.cuenta_id is null as general, t.vigente_desde, t.vigente_hasta, v.base"
    f"{_DE_SU_REVISION} and v.municipio_codigo is null"
    " order by t.cuenta_id is null, t.vigente_desde desc"
)
_TARIFA = text(
    "select r.id as revision_id, v.id, v.municipio_codigo, v.zona_id, v.base, v.kilos_incluidos,"
    f" v.kilo_adicional, v.bulto_adicional, v.devolucion{_DE_SU_REVISION} and t.id = :t"
)
# En un lote, uno SIN_DESTINO solo entra con la tarifa que ya tiene anotada: la decidió su fecha (ADR-040 §2 y
# §6). Con otra, hay que asignársela a él.
_ENVIOS = text(
    f"{lotes.SELECT_FILA}{FILTRO} and case when cast(:envio as uuid) is null"
    " then coalesce(p.tarifa_id = :tarifa, true) else p.envio_id = :envio end"
    " order by p.envio_id"
).bindparams(aviso="SIN_TARIFA")


@dataclass(frozen=True)
class _Calculo:
    cuenta_id: uuid.UUID
    revision_id: uuid.UUID
    cambios: list[lotes.Cambio]
    efecto: EfectoAsignacionOut


def opciones(s: Session, cuenta_id: uuid.UUID, *, hoy: date) -> list[OpcionTarifaOut]:
    """Las tarifas que ya empezaron y le sirven a la cuenta (D-05): primero las suyas, la más reciente
    antes."""
    if s.execute(_CUENTA, {"c": cuenta_id}).first() is None:
        raise CuentaNoEncontrada()
    filas = s.execute(_OPCIONES, {"c": cuenta_id, "hoy": hoy}).mappings()
    return [OpcionTarifaOut.model_validate(dict(f)) for f in filas]


def _cuenta_de(s: Session, alcance: AlcanceIn) -> uuid.UUID:
    if not isinstance(alcance, AlcanceEnvioIn):
        return alcance.cuenta_id
    cuenta: uuid.UUID | None = s.execute(_CUENTA_DEL_ENVIO, {"e": alcance.envio_id}).scalar_one_or_none()
    if cuenta is None:  # no existe o la RLS no lo deja ver
        raise EnvioNoEncontrado(alcance.envio_id)
    return cuenta


def excluir_de(s: Session, alcance: AlcanceIn) -> None:
    """El candado exclusivo con la cuenta del alcance; la de un envío nunca cambia y por eso se lee antes."""
    precios.excluir(s, _cuenta_de(s, alcance))


def _tarifa(
    s: Session, cuenta_id: uuid.UUID, tarifa_id: uuid.UUID, hoy: date
) -> tuple[uuid.UUID, list[Destino]]:
    """La revisión actual y sus destinos, solo si es una de las `opciones` de la cuenta (T-5.1-31)."""
    filas = s.execute(_TARIFA, {"c": cuenta_id, "t": tarifa_id, "hoy": hoy}).mappings().all()
    if not filas:
        raise TarifaNoAsignable()
    destinos = [
        Destino(
            f["id"],
            f["municipio_codigo"],
            f["zona_id"],
            Valores(
                f["base"], f["kilos_incluidos"], f["kilo_adicional"], f["bulto_adicional"], f["devolucion"]
            ),
        )
        for f in filas
    ]
    return filas[0]["revision_id"], destinos


def _filas(s: Session, cuenta_id: uuid.UUID, alcance: AlcanceIn, tarifa_id: uuid.UUID) -> list[lotes.Fila]:
    envio_id = alcance.envio_id if isinstance(alcance, AlcanceEnvioIn) else None
    parametros = {"cuenta": cuenta_id, "envio": envio_id, "tarifa": tarifa_id}
    filas = [lotes.Fila(**f) for f in s.execute(_ENVIOS, parametros).mappings()]
    if envio_id is not None and not filas:
        if s.execute(_SITUACION, {"e": envio_id}).scalar_one_or_none() == "CON_PRECIO":
            raise EnvioConPrecio()
        raise EnvioNoAsignable()
    return filas


def _calcular_filas(filas: list[lotes.Fila], destinos: list[Destino]) -> list[lotes.Cambio]:
    """El precio de cada uno. A un envío sin municipio, el de todos los destinos: asignar la tarifa es
    justamente decidirlo (D-22)."""
    general = general_de(destinos)
    return [
        c
        if c.destino
        else lotes.Cambio(c.fila, general, calcular(general.valores, c.fila.peso, c.fila.bultos))
        for c in lotes.calcular_filas(filas, destinos)
    ]


def _calcular(s: Session, alcance: AlcanceIn, tarifa_id: uuid.UUID, hoy: date) -> _Calculo:
    cuenta_id = _cuenta_de(s, alcance)
    filas = _filas(s, cuenta_id, alcance, tarifa_id)
    revision_id, destinos = _tarifa(s, cuenta_id, tarifa_id, hoy)
    cambios = _calcular_filas(filas, destinos)
    vista = huella({"revision": revision_id, "envios": [[c.fila.envio_id, c.total] for c in cambios]})
    efecto = EfectoAsignacionOut(envios=len(cambios), total=sum(c.total or 0 for c in cambios), huella=vista)
    return _Calculo(cuenta_id, revision_id, cambios, efecto)


def ver_efecto(s: Session, alcance: AlcanceIn, tarifa_id: uuid.UUID, *, hoy: date) -> EfectoAsignacionOut:
    """Cuántos envíos tomarían precio y cuánto suman. No escribe ni toma candados."""
    return _calcular(s, alcance, tarifa_id, hoy).efecto


def asignar(
    s: Session,
    alcance: AlcanceIn,
    tarifa_id: uuid.UUID,
    *,
    motivo: str,
    huella_vista: str,
    hoy: date,
    actor_id: uuid.UUID,
) -> AsignacionTarifaOut:
    """Aplica el efecto revisado: precios con su historial y auditoría (T-5.1-33). No confirma.

    `EfectoCambio` si ya no es el que se vio o no queda ninguno por asignar."""
    excluir_de(s, alcance)
    c = _calcular(s, alcance, tarifa_id, hoy)
    if not c.cambios or c.efecto.huella != huella_vista:
        raise EfectoCambio()

    lotes.escribir(
        s, c.cambios, causa="ASIGNACION", motivo=motivo, revision_id=c.revision_id, actor_id=actor_id
    )
    salida = AsignacionTarifaOut(envios=c.efecto.envios, total=c.efecto.total)
    auditar(
        s,
        actor_id=actor_id,
        accion="TARIFA_ASIGNADA",
        objeto=OBJETO_TARIFA,
        objeto_id=tarifa_id,
        antes=None,
        # Cada envío del lote tiene su entrada en `app.precios_envio_historial`.
        despues={
            "cuenta_id": c.cuenta_id,
            "envio_id": alcance.envio_id if isinstance(alcance, AlcanceEnvioIn) else None,
            **salida.model_dump(),
        },
        motivo=motivo,
    )
    return salida
