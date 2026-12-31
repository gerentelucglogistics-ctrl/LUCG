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
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Any, Final, Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.cuentas.errores import CuentaNoEncontrada
from app.modules.envios.estados import TERMINALES, EstadoOperativo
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
#: Estados terminales que cuentan como aceptación si no hubo llegada (D-21). En ANULADO no se aceptó nada.
FINALES_ACEPTADOS: Final = TERMINALES - {EstadoOperativo.ANULADO}
#: `envios.estados.devuelto_completo` en SQL, sobre `app.envios e`. El estado agregado no sirve: con otro
#: bulto siniestrado es SINIESTRADO.
_DEVUELTO_COMPLETO: Final = (
    "(select bool_or(b.estado = 'DEVUELTO_REMITENTE') and not bool_or(b.estado = 'ENTREGADO')"  # noqa: S608
    f" and bool_and(b.estado in ({', '.join(f"'{e.value}'" for e in sorted(TERMINALES))}))"
    " from app.bultos b where b.envio_id = e.id)"
)
#: Condición SQL sobre un renglón de lista `l` y su envío `app.envios e`: congela el precio (ADR-040 §7). La
#: base protege la fila `cobrado`; la del devuelto sin valor, solo esta condición.
RENGLON_CONGELA: Final = f"(l.cobrado or (l.clase = 'DEVUELTO' and {_DEVUELTO_COMPLETO}))"
#: Condición SQL sobre `app.envios e`: el precio ya salió en una lista confirmada y no cambia.
CONGELADO: Final = (
    "exists (select 1 from app.lista_facturable_envios l"  # noqa: S608 (constantes)
    f" where l.envio_id = e.id and {RENGLON_CONGELA})"
)
#: Condición SQL sobre `app.precios_envio p`: el precio espera una fecha. Son los casos que admite `aceptar`.
ABIERTO: Final = "(p.situacion_precio = 'PRECIO_AL_LLEGAR' or p.fecha_provisional)"
ESPERA_MAXIMA_S = 3.0
_PAUSA_S = 0.1


def compartir(s: Session) -> None:
    """Candado compartido hasta el fin de la transacción: nadie cambia tarifas mientras se decide."""
    s.execute(_COMPARTIR)


def _pausar(segundos: float) -> None:
    """La espera entre intentos; las pruebas la reemplazan."""
    time.sleep(segundos)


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
        _pausar(_PAUSA_S)


# --- precio del envío -------------------------------------------------------------------------------


@dataclass(frozen=True)
class TarifaLeida:
    """Una tarifa con los destinos de su revisión actual."""

    id: uuid.UUID
    revision_id: uuid.UUID
    destinos: Sequence[Destino]


@dataclass(frozen=True)
class PrecioGuardado:
    """El envío con lo que decide si su precio cambia."""

    # Lo que el precio toma del envío.
    municipio: str | None
    zona: uuid.UUID | None
    peso: Decimal | None
    bultos: int
    creado_el: date
    # Lo que tiene guardado.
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
    peso_del_precio: Decimal | None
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
_CREADO_EL: Final = "(e.creado_en at time zone 'America/Bogota')::date"
_GUARDADO: Final = (
    "select e.municipio_codigo as municipio, e.zona_id as zona, e.peso_kg as peso,"  # noqa: S608 (constantes)
    " (select count(*) from app.bultos b where b.envio_id = e.id) as bultos,"
    f" {_CREADO_EL} as creado_el,"
    f" p.envio_id, p.cuenta_id, c.tipo = 'ALIADO' as de_aliado, {CONGELADO} as congelado,"
    " p.situacion_precio, p.fecha_aceptacion, p.fecha_provisional, p.tarifa_id, p.valores_id,"
    " p.devolucion, p.total, p.peso_kg as peso_del_precio, p.asignada_a_mano"
)
_DEL_ENVIO: Final = (
    " from app.envios e join app.precios_envio p on p.envio_id = e.id"
    " join app.cuentas c on c.id = e.cuenta_id where e.id = :e"
)
_LEER = text(_GUARDADO + _DEL_ENVIO)
#: Una fila por destino de la tarifa `t` con sus valores actuales, para `tarifa_de`: el `select` y sus `join`.
SELECT_DESTINOS: Final = (
    "select t.id as tarifa_id, r.id as revision_id, v.id, v.municipio_codigo, v.zona_id, v.base,"
    " v.kilos_incluidos, v.kilo_adicional, v.bulto_adicional, v.devolucion"
)
#: Los ids de `SELECT_DESTINOS`, que en JSON llegan como texto.
_IDS: Final = ("tarifa_id", "revision_id", "id", "zona_id")
DE_SU_REVISION: Final = (
    " join app.tarifa_revisiones r on r.tarifa_id = t.id and r.numero = t.revision_actual"
    " join app.tarifa_valores v on v.revision_id = r.id"
)
_TARIFA = text(f"{SELECT_DESTINOS} from app.tarifas_cuenta t{DE_SU_REVISION} where t.id = :t")
#: Condición SQL sobre `app.tarifas_cuenta t` y `app.cuentas c`: es de la cuenta o, si no es un aliado,
#: la general (D-05). No mira fechas.
LE_SIRVE: Final = (
    f"(t.servicio = '{ULTIMA_MILLA}'"
    " and (t.cuenta_id = c.id or (t.cuenta_id is null and c.tipo <> 'ALIADO')))"
)


def _vigente(dia: str) -> str:
    """El filtro SQL que deja, de las que le sirven a la cuenta, la vigente ese día: primero la propia."""
    return (
        f" where {LE_SIRVE} and t.vigente_desde <= {dia}"
        f" and (t.vigente_hasta is null or t.vigente_hasta >= {dia})"
        " order by t.cuenta_id is null limit 1"
    )


_TARIFA_DEL_DIA = text(
    f"{SELECT_DESTINOS} from (select t.id, t.revision_actual from app.tarifas_cuenta t"  # noqa: S608 (constantes)
    f"   join app.cuentas c on c.id = :c{_vigente(':d')}) t{DE_SU_REVISION}"
)
# `_LEER` con los destinos de la tarifa vigente el día que decide, el mismo de `_decidir`: una ida menos por
# envío. Nunca lleva el candado dentro (ADR-040 §8, regla a).
_LEER_CON_TARIFA = text(
    f"{_GUARDADO}, (select json_agg(d) from ({SELECT_DESTINOS} from"  # noqa: S608 (constantes)
    "   (select t.id, t.revision_actual from app.tarifas_cuenta t cross join (select"
    f"     case when c.tipo = 'ALIADO' then cast(:aceptado as date) else {_CREADO_EL} end as dia) x"
    f"   {_vigente('x.dia')}) t{DE_SU_REVISION}) d) as destinos{_DEL_ENVIO}"
)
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
    return tarifa_de(s.execute(_TARIFA_DEL_DIA, {"c": cuenta_id, "d": dia}).mappings().all())


def tarifa_de(filas: Sequence[Mapping[Any, Any]]) -> TarifaLeida | None:
    """La tarifa de las filas de `SELECT_DESTINOS`; None si no hay ninguna."""
    if not filas:
        return None
    destinos = [
        Destino(
            f["id"],
            f["municipio_codigo"],
            f["zona_id"],
            Valores(
                base=f["base"],
                kilos_incluidos=f["kilos_incluidos"],
                kilo_adicional=f["kilo_adicional"],
                bulto_adicional=f["bulto_adicional"],
                devolucion=f["devolucion"],
            ),
        )
        for f in filas
    ]
    return TarifaLeida(filas[0]["tarifa_id"], filas[0]["revision_id"], destinos)


def _precio(tarifa: TarifaLeida | None, f: PrecioGuardado, *, aceptado: date, provisional: bool) -> Precio:
    """El precio del envío con esa tarifa."""
    precio = Precio("SIN_TARIFA", aceptado, provisional, f.bultos, f.peso)
    if tarifa is None:
        return precio
    precio = replace(precio, tarifa_id=tarifa.id, revision_id=tarifa.revision_id)
    con_precio = f.total is not None and f.tarifa_id == tarifa.id
    destino = elegir_destino(tarifa.destinos, f.municipio, f.zona, con_precio=con_precio)
    if destino is None:  # D-22: queda anotada la tarifa que asignará el coordinador
        return replace(precio, motivo="SIN_DESTINO")
    desglose = calcular(destino.valores, f.peso, f.bultos)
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
    `causa` no deja entrada: solo para un cambio de zona o de peso que no mueve lo que se cobra.

    La fila ya existe (nace con el envío); si falta, falla en vez de perder el precio en silencio."""
    s.execute(
        _GUARDAR,
        asdict(precio) | {"e": envio_id, "causa": causa, "motivo_cambio": motivo, "actor": actor_id},
    ).scalar_one()


def leer(s: Session, envio_id: uuid.UUID) -> PrecioGuardado | None:
    """El precio guardado, con el envío bloqueado y el candado tomado; None si el envío no tiene fila."""
    f = s.execute(_LEER, {"e": envio_id}).mappings().one_or_none()
    return None if f is None else PrecioGuardado(**f)


def _leer_con_tarifa(
    s: Session, envio_id: uuid.UUID, aceptado: date | None
) -> tuple[PrecioGuardado, TarifaLeida | None] | None:
    """`leer` y la tarifa del día que decide, en una sola sentencia posterior a la del candado."""
    fila = s.execute(_LEER_CON_TARIFA, {"e": envio_id, "aceptado": aceptado}).mappings().one_or_none()
    if fila is None:
        return None
    f = dict(fila)
    destinos = f.pop("destinos") or []
    return PrecioGuardado(**f), tarifa_de([d | {k: d[k] and uuid.UUID(d[k]) for k in _IDS} for d in destinos])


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
    decision = _decidir(f, aceptado=aceptado, provisional=provisional)
    if decision is None:
        return False
    _dar(s, f, decision, tarifa_del_dia(s, f.cuenta_id, decision.dia), actor_id=actor_id)
    return True


@dataclass(frozen=True)
class _Decision:
    """El día con que se busca la tarifa y por qué se da el precio."""

    causa: Causa
    dia: date
    provisional: bool


def _decidir(f: PrecioGuardado, *, aceptado: date | None, provisional: bool) -> _Decision | None:
    """Si toca dar precio y con qué día; `_LEER_CON_TARIFA` elige el mismo día en SQL."""
    if not f.de_aliado:
        aceptado, provisional = f.creado_el, False
    if aceptado is None or f.congelado:
        return None
    if f.situacion_precio == "PRECIO_AL_LLEGAR":
        return _Decision("INICIAL", aceptado, provisional)
    if f.fecha_provisional and not provisional and not f.asignada_a_mano:
        return _Decision("LLEGADA", aceptado, provisional)
    return None


def _dar(
    s: Session, f: PrecioGuardado, d: _Decision, tarifa: TarifaLeida | None, *, actor_id: uuid.UUID | None
) -> None:
    precio = _precio(tarifa, f, aceptado=d.dia, provisional=d.provisional)
    guardar(s, f.envio_id, precio, causa=d.causa, actor_id=actor_id)


def _recalcular(s: Session, f: PrecioGuardado, *, causa: Causa, actor_id: uuid.UUID | None) -> int | None:
    """El precio con la tarifa guardada y su revisión actual, nunca con «la vigente ese día» (D-07); responde
    el total que queda. Deja historial solo si cambia lo que se cobraría: el total o la devolución (D-20). El
    peso con que se calculó se guarda aunque el total sea el mismo: de él sale la marca «sin peso» (D-11)."""
    if f.fecha_aceptacion is None or f.congelado:
        return f.total
    tarifa = None
    if f.tarifa_id is not None:
        tarifa = tarifa_de(s.execute(_TARIFA, {"t": f.tarifa_id}).mappings().all())
    precio = _precio(tarifa, f, aceptado=f.fecha_aceptacion, provisional=f.fecha_provisional)
    if (precio.valores_id, precio.total, precio.peso_kg) == (f.valores_id, f.total, f.peso_del_precio):
        return f.total
    precio = replace(precio, asignada_a_mano=f.asignada_a_mano)
    cambia_el_cobro = (precio.total, precio.devolucion) != (f.total, f.devolucion)
    guardar(s, f.envio_id, precio, causa=causa if cambia_el_cobro else None, actor_id=actor_id)
    return precio.total


@dataclass(frozen=True)
class Recalculo:
    """El total antes y después (nulo: sin precio). `congelado`: ya salió en una lista confirmada."""

    antes: int | None
    despues: int | None
    congelado: bool


def recalcular(
    s: Session, envio_id: uuid.UUID, *, causa: Causa, actor_id: uuid.UUID | None
) -> Recalculo | None:
    """Recalcula con la tarifa guardada tras un cambio del envío, que quien llama ya bloqueó y escribió. None
    si no tiene fila de precio: la completa el worker, con lo que el envío tenga entonces."""
    compartir(s)
    f = leer(s, envio_id)
    if f is None:
        return None
    return Recalculo(f.total, _recalcular(s, f, causa=causa, actor_id=actor_id), f.congelado)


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
    deja_devuelto: bool,
    actor_id: uuid.UUID | None,
) -> None:
    """Lo que un evento hace con el precio, con el envío bloqueado y su proyección ya escrita.

    - Al crear nace la fila. Una cuenta que no es aliado toma precio con el día de creación (D-06); un aliado,
      si el evento trae `aceptado`, y si no queda en PRECIO_AL_LLEGAR.
    - `aceptado` es el día de la llegada o, con `provisional`, el del hecho terminal sin llegada (D-21).
      `abierto`: al bloquear el envío, su precio esperaba una fecha (PRECIO_AL_LLEGAR o provisional). Es un
      prefiltro leído antes del candado; lo que decide se vuelve a leer después.
    - Con `zona_cambio`, el mismo precio con el destino de la zona nueva.
    - Con `deja_devuelto` (una corrección deshizo la devolución completa) pudo dejar de estar congelado:
      se pone al día con el peso y la revisión de su tarifa que no se le aplicaron mientras lo estuvo.

    Cualquier otro evento no consulta ni bloquea nada. Un envío sin fila lo completa el worker.
    """
    if creado:
        if nacer(s, envio_id, cuenta_id) and aceptado is None:
            return
    elif not zona_cambio and not deja_devuelto and not (abierto and aceptado is not None):
        return
    compartir(s)
    leido = _leer_con_tarifa(s, envio_id, aceptado)
    if leido is None:
        return
    f, tarifa = leido
    decision = _decidir(f, aceptado=aceptado, provisional=provisional)
    if decision is not None:
        _dar(s, f, decision, tarifa, actor_id=actor_id)
    elif zona_cambio:
        _recalcular(s, f, causa="DESTINO", actor_id=actor_id)
    elif deja_devuelto:
        causa: Causa = "CORRECCION" if f.peso == f.peso_del_precio else "PESO"
        _recalcular(s, f, causa=causa, actor_id=actor_id)
