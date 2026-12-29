"""Precio del envío y candados de las tarifas (ADR-040 §4 a §8).

Un solo candado de transacción, `tarifas_cuenta`: compartido para quien decide un precio y exclusivo para
quien escribe una tarifa. El candado va solo en su sentencia y toda tarifa o precio que decide algo se lee en
otra posterior: en READ COMMITTED la foto se toma al empezar la sentencia, antes de esperar.

`registrar_evento` llama a `al_registrar` con el envío ya bloqueado, dentro de su savepoint: el precio y el
evento quedan juntos o no queda ninguno (D-07). La fila de precio nace con el envío y todo cambio pasa por
`guardar`, que deja su entrada en el historial.

La tarifa se busca por fecha solo en el primer precio y al reemplazar una fecha provisional (`aceptar`); lo
demás parte de la tarifa guardada (`_recalcular`). Un envío `CONGELADO` no cambia.

No importa `envios.servicio`: `envios` llama a este módulo.
"""

import time
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Final, Literal

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.modules.cuentas.errores import CuentaNoEncontrada
from app.modules.envios.estados import TERMINALES, EstadoOperativo
from app.modules.tarifas.calculo import Destino, Valores, calcular, elegir_destino, general_de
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
#: Estados terminales que cuentan como aceptación si no hubo llegada (D-21). En ANULADO no se aceptó nada.
FINALES_ACEPTADOS: Final = TERMINALES - {EstadoOperativo.ANULADO}
#: Condición SQL sobre `app.envios e`: el precio ya salió en una lista confirmada y no cambia (ADR-040 §7). La
#: base protege la fila `cobrado`; la del devuelto sin valor, solo esta condición.
CONGELADO: Final = (
    "exists (select 1 from app.lista_facturable_envios l where l.envio_id = e.id and (l.cobrado"
    " or (l.clase = 'DEVUELTO' and e.estado_operativo = 'DEVUELTO_REMITENTE')))"
)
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
class PrecioGuardado(DatosPrecio):
    """El envío con lo que decide si su precio cambia."""

    envio_id: uuid.UUID
    cuenta_id: uuid.UUID
    de_aliado: bool
    congelado: bool
    situacion_precio: Literal["PRECIO_AL_LLEGAR", "CON_PRECIO", "SIN_TARIFA"]
    fecha_aceptacion: date | None
    fecha_provisional: bool
    tarifa_id: uuid.UUID | None
    valores_id: uuid.UUID | None
    devolucion: int | None
    total: int | None
    asignada_a_mano: bool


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
_LEER = text(
    "select e.municipio_codigo as municipio, e.zona_id as zona, e.peso_kg as peso,"  # noqa: S608 (constantes)
    " (select count(*) from app.bultos b where b.envio_id = e.id) as bultos,"
    " (e.creado_en at time zone 'America/Bogota')::date as creado_el,"
    f" p.envio_id, p.cuenta_id, c.tipo = 'ALIADO' as de_aliado, {CONGELADO} as congelado,"
    " p.situacion_precio, p.fecha_aceptacion, p.fecha_provisional, p.tarifa_id, p.valores_id,"
    " p.devolucion, p.total, p.asignada_a_mano"
    " from app.envios e join app.precios_envio p on p.envio_id = e.id"
    " join app.cuentas c on c.id = e.cuenta_id where e.id = :e"
)
_DESTINOS = (
    "select t.id as tarifa_id, r.id as revision_id, v.id, v.municipio_codigo, v.zona_id, v.base,"
    " v.kilos_incluidos, v.kilo_adicional, v.bulto_adicional, v.devolucion"
)
_DE_SU_REVISION = (
    " join app.tarifa_revisiones r on r.tarifa_id = t.id and r.numero = t.revision_actual"
    " join app.tarifa_valores v on v.revision_id = r.id"
)
_TARIFA = text(f"{_DESTINOS} from app.tarifas_cuenta t{_DE_SU_REVISION} where t.id = :t")
# D-05: la propia vigente ese día y, si no hay, la general; nunca la general para un aliado.
_TARIFA_DEL_DIA = text(
    f"{_DESTINOS} from (select x.id, x.revision_actual from app.tarifas_cuenta x"  # noqa: S608 (constantes)
    "   join app.cuentas c on c.id = :c"
    "   where (x.cuenta_id = c.id or (x.cuenta_id is null and c.tipo <> 'ALIADO')) and x.servicio = :s"
    "   and x.vigente_desde <= :d and (x.vigente_hasta is null or x.vigente_hasta >= :d)"
    f"   order by x.cuenta_id is null limit 1) t{_DE_SU_REVISION}"
).bindparams(s=ULTIMA_MILLA)
# El historial guarda la fila anterior y la nueva, sin los ids que ya son columnas. `antes` es nulo si el
# envío estaba en PRECIO_AL_LLEGAR: no había nada decidido. Sin causa no hay entrada.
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
    "   returning p.envio_id, p.cuenta_id, to_jsonb(p) - array['envio_id', 'cuenta_id'] as fila),"
    " entrada as (insert into app.precios_envio_historial"
    "   (envio_id, cuenta_id, causa, antes, despues, motivo, revision_id, actor_id)"
    " select c.envio_id, c.cuenta_id, cast(:causa as text),"
    "   case when p.fila ->> 'situacion_precio' <> 'PRECIO_AL_LLEGAR' then p.fila end, c.fila,"
    "   cast(:motivo_cambio as text), cast(:revision_id as uuid), cast(:actor as uuid)"
    " from cambio c cross join previo p where cast(:causa as text) is not null)"
    " select envio_id from cambio"
)


def tarifa_del_dia(s: Session, cuenta_id: uuid.UUID, dia: date) -> TarifaLeida | None:
    """La tarifa que le toca a la cuenta ese día de Bogotá (D-05). Quien decide un precio con ella llama antes
    a `compartir`, en su propia sentencia."""
    return _tarifa(s.execute(_TARIFA_DEL_DIA, {"c": cuenta_id, "d": dia}).mappings().all())


def _tarifa(filas: Sequence[RowMapping]) -> TarifaLeida | None:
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


def _precio(
    tarifa: TarifaLeida | None,
    d: DatosPrecio,
    *,
    aceptado: date,
    provisional: bool,
    previo: PrecioGuardado | None = None,
) -> Precio:
    """El precio con esa tarifa. Con `previo`, un precio que ya dio la misma tarifa a un envío sin municipio
    conserva el de todos los destinos aunque ahora haya excepciones (ADR-040 §6)."""
    precio = Precio("SIN_TARIFA", aceptado, provisional, d.bultos, d.peso)
    if tarifa is None:
        return precio
    precio = replace(precio, tarifa_id=tarifa.id, revision_id=tarifa.revision_id)
    destino = elegir_destino(tarifa.destinos, d.municipio, d.zona)
    if destino is None and previo and previo.total is not None and previo.tarifa_id == tarifa.id:
        destino = general_de(tarifa.destinos)
    if destino is None:  # D-22: queda anotada la tarifa que asignará el coordinador
        return replace(precio, motivo="SIN_DESTINO")
    desglose = calcular(destino.valores, d.peso, d.bultos)
    return replace(
        precio,
        situacion_precio="CON_PRECIO",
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
    causa: Causa | None,
    motivo: str | None = None,
    actor_id: uuid.UUID | None,
) -> None:
    """Escribe el precio y su entrada en el historial, con el candado de `compartir` o `excluir` tomado. Sin
    `causa` no deja entrada: solo para un cambio de zona que no mueve lo que se cobra.

    La fila ya existe (nace con el envío); si falta, falla en vez de perder el precio en silencio."""
    s.execute(
        _GUARDAR,
        asdict(precio) | {"e": envio_id, "causa": causa, "motivo_cambio": motivo, "actor": actor_id},
    ).scalar_one()


def leer(s: Session, envio_id: uuid.UUID) -> PrecioGuardado | None:
    """El precio guardado, con el envío bloqueado y el candado tomado; None si el envío no tiene fila."""
    f = s.execute(_LEER, {"e": envio_id}).mappings().one_or_none()
    return None if f is None else PrecioGuardado(**f)


def nacer(s: Session, envio_id: uuid.UUID, cuenta_id: uuid.UUID) -> bool:
    """La fila de precio, en PRECIO_AL_LLEGAR; responde si la cuenta es un aliado."""
    de_aliado: bool = s.execute(_INSERTAR_FILA, {"e": envio_id, "c": cuenta_id}).scalar_one()
    return de_aliado


def aceptar(
    s: Session,
    f: PrecioGuardado,
    *,
    aceptado: date | None,
    provisional: bool,
    actor_id: uuid.UUID | None,
) -> bool:
    """Da el primer precio, o reemplaza una fecha provisional por la de la llegada; True si lo hizo.

    Son los dos únicos casos en que la tarifa se busca por fecha (ADR-040 §6). Una cuenta que no es aliado usa
    siempre el día de creación de la guía. Una tarifa asignada a mano o un envío congelado no cambian.
    """
    if not f.de_aliado:
        aceptado, provisional = f.creado_el, False
    if aceptado is None or f.congelado:
        return False
    causa: Causa
    if f.situacion_precio == "PRECIO_AL_LLEGAR":
        causa = "INICIAL"
    elif f.fecha_provisional and not provisional and not f.asignada_a_mano:
        causa = "LLEGADA"
    else:
        return False
    tarifa = tarifa_del_dia(s, f.cuenta_id, aceptado)
    precio = _precio(tarifa, f, aceptado=aceptado, provisional=provisional, previo=f)
    guardar(s, f.envio_id, precio, causa=causa, actor_id=actor_id)
    return True


def _recalcular(s: Session, f: PrecioGuardado, *, causa: Causa, actor_id: uuid.UUID | None) -> None:
    """El precio con la tarifa guardada y su revisión actual, nunca con «la vigente ese día» (D-07). Deja
    historial solo si cambia lo que se cobraría: el total o la devolución (D-20)."""
    if f.tarifa_id is None or f.fecha_aceptacion is None or f.congelado:
        return
    tarifa = _tarifa(s.execute(_TARIFA, {"t": f.tarifa_id}).mappings().all())
    precio = _precio(tarifa, f, aceptado=f.fecha_aceptacion, provisional=f.fecha_provisional, previo=f)
    if (precio.valores_id, precio.total) == (f.valores_id, f.total):
        return
    precio = replace(precio, asignada_a_mano=f.asignada_a_mano)
    cambia_el_cobro = (precio.total, precio.devolucion) != (f.total, f.devolucion)
    guardar(s, f.envio_id, precio, causa=causa if cambia_el_cobro else None, actor_id=actor_id)


def es_hecho_terminal(antes: EstadoOperativo | None, despues: EstadoOperativo) -> bool:
    """El evento dejó el envío en un estado de `FINALES_ACEPTADOS`: sin llegada, su día es la aceptación
    provisional (D-21)."""
    return antes is not despues and despues in FINALES_ACEPTADOS


def al_registrar(
    s: Session,
    *,
    envio_id: uuid.UUID,
    cuenta_id: uuid.UUID,
    creado: bool,
    abierto: bool,
    aceptado: date | None,
    provisional: bool,
    zona_cambio: bool,
    actor_id: uuid.UUID | None,
) -> None:
    """Lo que un evento hace con el precio, con el envío bloqueado y su proyección ya escrita.

    - Al crear nace la fila. Una cuenta que no es aliado toma precio con el día de creación (D-06); un aliado,
      si el evento trae `aceptado`, y si no queda en PRECIO_AL_LLEGAR.
    - `aceptado` es el día de la llegada o, con `provisional`, el del hecho terminal sin llegada (D-21).
      `abierto`: al bloquear el envío, su precio esperaba una fecha (PRECIO_AL_LLEGAR o provisional). Es un
      prefiltro leído antes del candado; lo que decide se vuelve a leer después.
    - Con `zona_cambio`, el mismo precio con el destino de la zona nueva.

    Cualquier otro evento no consulta ni bloquea nada. Un envío sin fila lo completa el worker.
    """
    if creado:
        if nacer(s, envio_id, cuenta_id) and aceptado is None:
            return
    elif not zona_cambio and not (abierto and aceptado is not None):
        return
    compartir(s)
    f = leer(s, envio_id)
    if f is None:
        return
    if not aceptar(s, f, aceptado=aceptado, provisional=provisional, actor_id=actor_id) and zona_cambio:
        _recalcular(s, f, causa="DESTINO", actor_id=actor_id)
