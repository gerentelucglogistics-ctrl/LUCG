"""Precio del envío y candados de las tarifas (ADR-040 §4 a §8).

Un solo candado de transacción, `tarifas_cuenta`: compartido para quien decide un precio y exclusivo para
quien escribe una tarifa. El candado va solo en su sentencia y toda tarifa o precio que decide algo se lee en
otra posterior: en READ COMMITTED la foto se toma al empezar la sentencia, antes de esperar.

`registrar_evento` llama a `al_registrar` con el envío ya bloqueado, dentro de su savepoint: el precio y el
evento quedan juntos o no queda ninguno (D-07). La fila de precio nace con el envío y todo cambio pasa por
`guardar`, que deja su entrada en el historial.

No importa `envios.servicio`: `envios` llama a este módulo.
"""

import time
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from typing import Final, Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.cuentas.errores import CuentaNoEncontrada
from app.modules.tarifas.calculo import Destino, Valores, calcular, elegir_destino
from app.modules.tarifas.errores import TarifasOcupadas

#: El único servicio del catálogo (D-04).
ULTIMA_MILLA: Final = "ULTIMA_MILLA"
Causa = Literal["INICIAL", "PESO", "DESTINO", "CORRECCION", "ASIGNACION", "LLEGADA"]

_CLAVE = "tarifas_cuenta"
_COMPARTIR = text("select pg_advisory_xact_lock_shared(hashtextextended(:k, 0))").bindparams(k=_CLAVE)
_INTENTAR = text("select pg_try_advisory_xact_lock(hashtextextended(:k, 0))").bindparams(k=_CLAVE)
#: `for key share` y nunca `for update`: crear un envío toma KEY SHARE de su cuenta y luego espera el
#: compartido, así que un `for update` aquí cerraría un ciclo.
_CUENTA = text("select 1 from app.cuentas where id = :c for key share")
ESPERA_MAXIMA_S = 3.0
_PAUSA_S = 0.1


def compartir(s: Session) -> None:
    """Candado compartido hasta el fin de la transacción: nadie cambia tarifas mientras se decide."""
    s.execute(_COMPARTIR)


def excluir(s: Session, cuenta_id: uuid.UUID | None = None) -> None:
    """Candado exclusivo hasta el fin de la transacción, para escribir tarifas.

    Con `cuenta_id` bloquea antes su fila (`CuentaNoEncontrada` si no existe). El candado no hace cola: se
    intenta durante `ESPERA_MAXIMA_S` y, si no se obtiene, `TarifasOcupadas`.
    """
    if cuenta_id is not None and s.execute(_CUENTA, {"c": cuenta_id}).first() is None:
        raise CuentaNoEncontrada()
    limite = time.monotonic() + ESPERA_MAXIMA_S
    while not s.execute(_INTENTAR).scalar_one():
        if time.monotonic() >= limite:
            raise TarifasOcupadas()
        time.sleep(_PAUSA_S)


# --- precio del envío -------------------------------------------------------------------------------


@dataclass(frozen=True)
class TarifaLeida:
    """Una tarifa con los destinos de su revisión actual."""

    id: uuid.UUID
    revision_id: uuid.UUID
    destinos: Sequence[Destino]


@dataclass(frozen=True)
class DatosPrecio:
    """Lo que el precio toma del envío."""

    municipio: str | None
    zona: uuid.UUID | None
    peso: Decimal | None
    bultos: int
    creado_el: date


@dataclass(frozen=True)
class Precio:
    """Lo que se guarda: las columnas de `app.precios_envio` y la revisión, que va al historial.

    `total` nulo es «sin precio»; 0 es un precio. Sin valores, el desglose va en nulo."""

    situacion_precio: Literal["CON_PRECIO", "SIN_TARIFA"]
    fecha_aceptacion: date
    fecha_provisional: bool
    bultos: int
    peso_kg: Decimal | None
    motivo: Literal["SIN_DESTINO"] | None = None
    tarifa_id: uuid.UUID | None = None
    revision_id: uuid.UUID | None = None
    valores_id: uuid.UUID | None = None
    base: int | None = None
    kilos_incluidos: int | None = None
    kilo_adicional: int | None = None
    bulto_adicional: int | None = None
    devolucion: int | None = None
    kilos_adicionales: int | None = None
    bultos_adicionales: int | None = None
    total: int | None = None
    sin_peso: bool = False
    asignada_a_mano: bool = False


#: Nace sin precio; responde si la cuenta es un aliado.
_INSERTAR_FILA = text(
    "insert into app.precios_envio (envio_id, cuenta_id, situacion_precio)"
    " values (:e, :c, 'PRECIO_AL_LLEGAR')"
    " returning (select c.tipo = 'ALIADO' from app.cuentas c where c.id = :c)"
)
_DATOS = text(
    "select e.municipio_codigo as municipio, e.zona_id as zona, e.peso_kg as peso,"
    " (select count(*) from app.bultos b where b.envio_id = e.id) as bultos,"
    " (e.creado_en at time zone 'America/Bogota')::date as creado_el"
    " from app.envios e where e.id = :e"
)
# D-05: la propia vigente ese día y, si no hay, la general; nunca la general para un aliado.
_TARIFA_DEL_DIA = text(
    "select t.id as tarifa_id, r.id as revision_id, v.id, v.municipio_codigo, v.zona_id, v.base,"
    " v.kilos_incluidos, v.kilo_adicional, v.bulto_adicional, v.devolucion"
    " from (select x.id, x.revision_actual from app.tarifas_cuenta x"
    "   join app.cuentas c on c.id = :c"
    "   where (x.cuenta_id = c.id or (x.cuenta_id is null and c.tipo <> 'ALIADO')) and x.servicio = :s"
    "   and x.vigente_desde <= :d and (x.vigente_hasta is null or x.vigente_hasta >= :d)"
    "   order by x.cuenta_id is null limit 1) t"
    " join app.tarifa_revisiones r on r.tarifa_id = t.id and r.numero = t.revision_actual"
    " join app.tarifa_valores v on v.revision_id = r.id"
).bindparams(s=ULTIMA_MILLA)
# El historial guarda la fila anterior y la nueva, sin los ids que ya son columnas. `antes` es nulo si el
# envío estaba en PRECIO_AL_LLEGAR: no había nada decidido.
_GUARDAR = text(
    "with previo as (select to_jsonb(p) - array['envio_id', 'cuenta_id'] as fila"
    "   from app.precios_envio p where p.envio_id = :e),"
    " cambio as (update app.precios_envio p set situacion_precio = :situacion_precio, motivo = :motivo,"
    "   fecha_aceptacion = :fecha_aceptacion, fecha_provisional = :fecha_provisional,"
    "   tarifa_id = :tarifa_id, valores_id = :valores_id, base = :base, kilos_incluidos = :kilos_incluidos,"
    "   kilo_adicional = :kilo_adicional, bulto_adicional = :bulto_adicional, devolucion = :devolucion,"
    "   kilos_adicionales = :kilos_adicionales, bultos = :bultos, bultos_adicionales = :bultos_adicionales,"
    "   peso_kg = :peso_kg, total = :total, sin_peso = :sin_peso, asignada_a_mano = :asignada_a_mano,"
    "   calculado_en = clock_timestamp() where p.envio_id = :e"
    "   returning p.envio_id, p.cuenta_id, to_jsonb(p) - array['envio_id', 'cuenta_id'] as fila)"
    " insert into app.precios_envio_historial"
    "   (envio_id, cuenta_id, causa, antes, despues, motivo, revision_id, actor_id)"
    " select c.envio_id, c.cuenta_id, cast(:causa as text),"
    "   case when p.fila ->> 'situacion_precio' <> 'PRECIO_AL_LLEGAR' then p.fila end, c.fila,"
    "   cast(:motivo_cambio as text), cast(:revision_id as uuid), cast(:actor as uuid)"
    " from cambio c cross join previo p returning id"
)


def tarifa_del_dia(s: Session, cuenta_id: uuid.UUID, dia: date) -> TarifaLeida | None:
    """La tarifa que le toca a la cuenta ese día de Bogotá (D-05). Quien decide un precio con ella llama antes
    a `compartir`, en su propia sentencia."""
    filas = s.execute(_TARIFA_DEL_DIA, {"c": cuenta_id, "d": dia}).mappings().all()
    if not filas:
        return None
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
    return TarifaLeida(filas[0]["tarifa_id"], filas[0]["revision_id"], destinos)


def _precio(tarifa: TarifaLeida | None, d: DatosPrecio, *, aceptado: date, provisional: bool) -> Precio:
    if tarifa is None:
        return Precio("SIN_TARIFA", aceptado, provisional, d.bultos, d.peso)
    destino = elegir_destino(tarifa.destinos, d.municipio, d.zona)
    if destino is None:  # D-22: queda anotada la tarifa que asignará el coordinador
        return Precio(
            "SIN_TARIFA",
            aceptado,
            provisional,
            d.bultos,
            d.peso,
            motivo="SIN_DESTINO",
            tarifa_id=tarifa.id,
            revision_id=tarifa.revision_id,
        )
    desglose = calcular(destino.valores, d.peso, d.bultos)
    return Precio(
        "CON_PRECIO",
        aceptado,
        provisional,
        d.bultos,
        d.peso,
        tarifa_id=tarifa.id,
        revision_id=tarifa.revision_id,
        valores_id=destino.id,
        **asdict(destino.valores),
        kilos_adicionales=desglose.kilos_adicionales,
        bultos_adicionales=desglose.bultos_adicionales,
        total=desglose.total,
        sin_peso=desglose.sin_peso,
    )


def guardar(
    s: Session,
    envio_id: uuid.UUID,
    precio: Precio,
    *,
    causa: Causa,
    motivo: str | None = None,
    actor_id: uuid.UUID | None,
) -> None:
    """Escribe el precio y su entrada en el historial, con el candado de `compartir` o `excluir` tomado.

    La fila ya existe (nace con el envío); si falta, falla en vez de perder el precio en silencio."""
    s.execute(
        _GUARDAR,
        asdict(precio) | {"e": envio_id, "causa": causa, "motivo_cambio": motivo, "actor": actor_id},
    ).scalar_one()


def al_registrar(
    s: Session,
    *,
    envio_id: uuid.UUID,
    cuenta_id: uuid.UUID,
    creado: bool,
    aceptado: date | None,
    provisional: bool,
    zona_cambio: bool,
    actor_id: uuid.UUID | None,
) -> None:
    """Lo que un evento hace con el precio, con el envío bloqueado y su proyección ya escrita.

    Al crear: la fila de precio y, si la cuenta no es un aliado, el precio con la tarifa del día de creación
    (D-06). Un aliado queda en PRECIO_AL_LLEGAR. Cualquier otro evento no consulta ni bloquea nada.
    `aceptado` (el día de llegada, si el evento la trae), `provisional` y `zona_cambio` los usa el plan
    05.1-05.
    """
    if not creado:
        return
    if s.execute(_INSERTAR_FILA, {"e": envio_id, "c": cuenta_id}).scalar_one():
        return
    compartir(s)
    datos = DatosPrecio(**s.execute(_DATOS, {"e": envio_id}).mappings().one())
    tarifa = tarifa_del_dia(s, cuenta_id, datos.creado_el)
    precio = _precio(tarifa, datos, aceptado=datos.creado_el, provisional=False)
    guardar(s, envio_id, precio, causa="INICIAL", actor_id=actor_id)
