"""Precio de muchos envíos a la vez (ADR-040 §3, §6 y §8): un alta, una corrección o una asignación.

La fórmula y el destino son los de `calculo`; aquí solo se aplican por filas y se escriben por conjuntos.
Quien llama tiene el candado exclusivo (`precios.excluir`) desde antes de leer las filas.

De `app.envios` solo se lee, sin bloquear: escribir en ella, o insertar con una llave hacia ella, chocaría con
el evento que tenga el envío bloqueado.
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.tarifas.calculo import Desglose, Destino, calcular, elegir_destino
from app.modules.tarifas.precios import CONGELADO, Causa


@dataclass(frozen=True)
class Fila:
    """Un envío ya aceptado: lo que cuenta para su precio y lo que tiene guardado."""

    envio_id: uuid.UUID
    municipio: str | None
    zona: uuid.UUID | None
    peso: Decimal | None
    bultos: int
    total: int | None  # nulo: sin precio
    devolucion: int | None


@dataclass(frozen=True)
class Cambio:
    """El precio que le toca a una fila; sin destino ni desglose es SIN_DESTINO (D-22)."""

    fila: Fila
    destino: Destino | None
    desglose: Desglose | None

    @property
    def total(self) -> int | None:
        return self.desglose.total if self.desglose else None


#: El `select` de `Fila`, con `p` para `app.precios_envio` y `e` para `app.envios`. El peso y los bultos son
#: los del envío: las filas que creó la migración no los tienen.
SELECT_FILA = (
    "select p.envio_id, e.municipio_codigo as municipio, e.zona_id as zona, e.peso_kg as peso,"
    " (select count(*) from app.bultos b where b.envio_id = e.id) as bultos, p.total, p.devolucion"
)
# Los que cubre la tarifa `:t`: los de su cuenta o, si es la general, los de toda cuenta que no es aliado y no
# tenía tarifa propia vigente ese día (D-05). Un congelado no cambia: la base rechazaría el lote entero.
_SIN_PRECIO = (
    SELECT_FILA + " from app.tarifas_cuenta t"
    " join app.precios_envio p on p.situacion_precio = 'SIN_TARIFA' and p.fecha_aceptacion >= t.vigente_desde"
    "   and (t.vigente_hasta is null or p.fecha_aceptacion <= t.vigente_hasta)"
    " join app.envios e on e.id = p.envio_id"
    " join app.cuentas c on c.id = p.cuenta_id"
    f" where t.id = :t and not {CONGELADO}"
)
# Dos consultas y no un `or`: la de una cuenta entra por `cuenta_id` al índice, con el candado tomado.
_SIN_PRECIO_PROPIA = text(f"{_SIN_PRECIO} and p.cuenta_id = t.cuenta_id order by p.envio_id")
_SIN_PRECIO_GENERAL = text(
    f"{_SIN_PRECIO} and t.cuenta_id is null and c.tipo <> 'ALIADO'"  # noqa: S608 (constantes)
    "   and not exists (select 1 from app.tarifas_cuenta x where x.cuenta_id = p.cuenta_id"
    "     and x.servicio = t.servicio and x.vigente_desde <= p.fecha_aceptacion"
    "     and (x.vigente_hasta is null or x.vigente_hasta >= p.fecha_aceptacion))"
    " order by p.envio_id"
)
# Una sentencia para todas las filas; el historial tiene la forma del de `precios.guardar`.
_ESCRIBIR = text(
    "with n as (select * from unnest(cast(:envios as uuid[]), cast(:valores as uuid[]),"
    "   cast(:pesos as numeric[]), cast(:bultos as int[]), cast(:kilos_adicionales as int[]),"
    "   cast(:bultos_adicionales as int[]), cast(:totales as bigint[]), cast(:sin_peso as boolean[]))"
    "   as x(envio_id, valores_id, peso_kg, bultos, kilos_adicionales, bultos_adicionales, total, sin_peso)),"
    " previo as (select p.envio_id, to_jsonb(p) - array['envio_id', 'cuenta_id'] as fila"
    "   from app.precios_envio p join n on n.envio_id = p.envio_id),"
    " cambio as (update app.precios_envio p set"
    "   situacion_precio = case when n.valores_id is null then 'SIN_TARIFA' else 'CON_PRECIO' end,"
    "   motivo = case when n.valores_id is null then 'SIN_DESTINO' end,"
    "   tarifa_id = r.tarifa_id, valores_id = n.valores_id, base = v.base,"
    "   kilos_incluidos = v.kilos_incluidos, kilo_adicional = v.kilo_adicional,"
    "   bulto_adicional = v.bulto_adicional, devolucion = v.devolucion,"
    "   kilos_adicionales = n.kilos_adicionales, bultos = n.bultos,"
    "   bultos_adicionales = n.bultos_adicionales, peso_kg = n.peso_kg, total = n.total,"
    "   sin_peso = n.sin_peso, asignada_a_mano = p.asignada_a_mano or :causa = 'ASIGNACION',"
    "   calculado_en = clock_timestamp()"
    "   from n join app.tarifa_revisiones r on r.id = :revision_id"
    "   left join app.tarifa_valores v on v.id = n.valores_id where p.envio_id = n.envio_id"
    "   returning p.envio_id, p.cuenta_id, to_jsonb(p) - array['envio_id', 'cuenta_id'] as fila)"
    " insert into app.precios_envio_historial"
    "   (envio_id, cuenta_id, causa, antes, despues, motivo, revision_id, actor_id)"
    " select c.envio_id, c.cuenta_id, :causa,"
    "   case when p.fila ->> 'situacion_precio' <> 'PRECIO_AL_LLEGAR' then p.fila end, c.fila,"
    "   cast(:motivo as text), :revision_id, cast(:actor as uuid)"
    " from cambio c join previo p on p.envio_id = c.envio_id returning envio_id"
)


def _cambio(fila: Fila, destinos: Sequence[Destino], general_sin_municipio: bool) -> Cambio:
    con_precio = general_sin_municipio or fila.total is not None
    destino = elegir_destino(destinos, fila.municipio, fila.zona, con_precio=con_precio)
    if destino is None:
        return Cambio(fila, None, None)
    return Cambio(fila, destino, calcular(destino.valores, fila.peso, fila.bultos))


def calcular_filas(
    filas: Iterable[Fila], destinos: Sequence[Destino], *, general_sin_municipio: bool = False
) -> list[Cambio]:
    """El precio de cada fila con esos destinos, cambie o no. No escribe.

    `general_sin_municipio`: a un envío sin municipio le toca el precio de todos los destinos aunque haya
    excepciones; lo decide quien asigna la tarifa (D-22)."""
    return [_cambio(f, destinos, general_sin_municipio) for f in filas]


def escribir(
    s: Session,
    cambios: Sequence[Cambio],
    *,
    causa: Causa,
    motivo: str | None,
    revision_id: uuid.UUID,
    actor_id: uuid.UUID | None,
) -> None:
    """Guarda los precios con la tarifa de esa revisión y una entrada de historial por envío.

    La fecha de aceptación no cambia. Falla si algún envío no tiene fila de precio."""
    if not cambios:
        return
    desgloses = [c.desglose for c in cambios]
    escritas = s.execute(
        _ESCRIBIR,
        {
            "envios": [c.fila.envio_id for c in cambios],
            "valores": [c.destino.id if c.destino else None for c in cambios],
            "pesos": [c.fila.peso for c in cambios],
            "bultos": [c.fila.bultos for c in cambios],
            "kilos_adicionales": [d.kilos_adicionales if d else None for d in desgloses],
            "bultos_adicionales": [d.bultos_adicionales if d else None for d in desgloses],
            "totales": [c.total for c in cambios],
            "sin_peso": [d.sin_peso if d else False for d in desgloses],
            "causa": causa,
            "motivo": motivo,
            "revision_id": revision_id,
            "actor": actor_id,
        },
    ).all()
    if len(escritas) != len(cambios):
        raise RuntimeError("un envío no tiene fila de precio o la revisión no existe")


def dar_precio(
    s: Session,
    tarifa_id: uuid.UUID,
    cuenta_id: uuid.UUID | None,
    *,
    revision_id: uuid.UUID,
    destinos: Sequence[Destino],
    actor_id: uuid.UUID | None,
) -> None:
    """Precio para los envíos SIN_TARIFA aceptados desde que rige la tarifa y que ella cubre (D-12). Los que
    ya tienen precio lo conservan (D-07)."""
    consulta = _SIN_PRECIO_GENERAL if cuenta_id is None else _SIN_PRECIO_PROPIA
    filas = [Fila(**f) for f in s.execute(consulta, {"t": tarifa_id}).mappings()]
    cambios = calcular_filas(filas, destinos)
    escribir(s, cambios, causa="INICIAL", motivo=None, revision_id=revision_id, actor_id=actor_id)
