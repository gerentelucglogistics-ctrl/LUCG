"""Completa los precios que falten (D-21; ADR-040 §10). Lo corre el worker cada 10 minutos.

Pendiente es un envío que:
- no tiene fila de precio (lo creó una API sin el gancho, durante un despliegue);
- está en PRECIO_AL_LLEGAR y ya tiene llegada, o terminó sin ella en un estado distinto de ANULADO;
- tiene una fecha provisional y ya tiene llegada.

Los que ya tienen fila no cuentan si están congelados o su tarifa se asignó a mano: no pueden cambiar y
volverían a salir en cada vuelta. Tampoco un anulado que nunca llegó: es su situación final. Elegir y
reconstruir usan la misma `_LLEGADA`, así toda fila elegida deja de estar pendiente.

No importa `envios.servicio`, como `precios`.
"""

import uuid
from datetime import date

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.envios.derivacion import EventoAplicable, aplicar_envio, inicial_envio
from app.modules.envios.esquemas import CLAVE_SERVIDOR
from app.modules.envios.estados import LLEGADA_CON_HORA_DEL_SERVIDOR, ActorTipo, TipoEvento
from app.modules.tarifas import precios

#: Envíos por vuelta: lo que una transacción mantiene bloqueado (T-5.1-14).
LOTE = 200

_SIN_CONFLICTO = f"not coalesce(ev.payload -> '{CLAVE_SERVIDOR}' ? 'conflicto', false)"
_LLEGADA = (
    "from app.eventos ev where ev.envio_id = e.id and ev.tipo in ('IMILE_LLEGADA', 'RECEPCION_ESCANEO')"
    f" and {_SIN_CONFLICTO}"
)
# El día de Bogotá del hecho, con las reglas de `registrar_evento`: la hora efectiva sin pasar del día de
# registro (T-5.1-12) y, en las de `LLEGADA_CON_HORA_DEL_SERVIDOR`, la del servidor.
_CON_HORA_DEL_SERVIDOR = ", ".join(f"'{t.value}'" for t in sorted(LLEGADA_CON_HORA_DEL_SERVIDOR))
_DIA = (
    f"(case when ev.tipo in ({_CON_HORA_DEL_SERVIDOR}) then ev.hora_servidor"
    " else least(coalesce(app.hora_efectiva(ev), ev.hora_servidor), ev.hora_servidor) end"
    " at time zone 'America/Bogota')::date"
)
# `CONGELADO` va de último: dentro del `or` se evalúa en el orden escrito y casi ningún envío llega ahí.
_PENDIENTE = (
    f" from app.envios e left join app.precios_envio p on p.envio_id = e.id"
    f" where (p.envio_id is null or (not p.asignada_a_mano and {precios.ABIERTO}"
    f"  and (exists (select 1 {_LLEGADA}) or (p.situacion_precio = 'PRECIO_AL_LLEGAR'"
    f"     and e.estado_operativo::text = any(:finales))) and not {precios.CONGELADO}))"
)
_FINALES = [e.value for e in precios.FINALES_ACEPTADOS]
# La condición se evalúa con la foto de antes de bloquear: `_LEER_LOTE` la repite después del candado.
_ELEGIR = text(f"select e.id{_PENDIENTE} order by e.id limit :n for update of e skip locked").bindparams(
    finales=_FINALES
)
_LEER_LOTE = text(
    "select e.id, e.cuenta_id, e.monto_recaudo, p.envio_id is null as sin_fila,"  # noqa: S608 (constantes)
    " (select c.tipo = 'ALIADO' from app.cuentas c where c.id = e.cuenta_id) as de_aliado,"
    f" e.estado_operativo::text = any(:finales) as terminal, {precios.CONGELADO} as congelado,"
    " (e.creado_en at time zone 'America/Bogota')::date as creado_el,"
    f" (select {_DIA} {_LLEGADA} order by ev.hora_servidor, ev.id limit 1) as llegada"
    f"{_PENDIENTE} and e.id = any(:ids) order by e.id"
).bindparams(finales=_FINALES)
_BULTOS = text("select id, codigo from app.bultos where envio_id = :e")
_EVENTOS = text(
    "select ev.id, ev.tipo::text as tipo, ev.actor_tipo::text as actor_tipo, ev.hora_servidor,"  # noqa: S608 (constantes)
    f" ev.actor_id, ev.ubicacion_id, ev.payload, ev.bulto_id, {_DIA} as dia from app.eventos ev"
    f" where ev.envio_id = :e and {_SIN_CONFLICTO} order by ev.hora_servidor, ev.id"
)
# Un envío cobrado sin fila: la base no deja cambiar su precio después, así que nace con su fecha y sin
# precio, como los que creó la migración 0034.
_INSERTAR_CONGELADO = text(
    "insert into app.precios_envio (envio_id, cuenta_id, situacion_precio, fecha_aceptacion,"
    " fecha_provisional) values (:e, :c, 'SIN_TARIFA', :d, :p)"
)


def completar(s: Session, limite: int = LOTE) -> int:
    """Una vuelta: hasta `limite` pendientes, por id, con commit; responde cuántos completó.

    Orden de ADR-040 §8: envíos bloqueados (salta los que otro tiene), candado compartido y, en otra
    sentencia, lo que decide."""
    ids = list(s.execute(_ELEGIR, {"n": limite}).scalars())
    if not ids:
        return 0
    precios.compartir(s)
    filas = s.execute(_LEER_LOTE, {"ids": ids}).mappings().all()
    for f in filas:
        _completar(s, f)
    s.commit()
    return len(filas)


def _completar(s: Session, f: RowMapping) -> None:
    provisional = f["de_aliado"] and f["llegada"] is None and f["terminal"]
    aceptado: date | None = f["llegada"] if f["de_aliado"] else f["creado_el"]
    if provisional:
        aceptado = _dia_terminal(s, f)
    if f["sin_fila"]:
        if f["congelado"] and aceptado is not None:
            datos = {"e": f["id"], "c": f["cuenta_id"], "d": aceptado, "p": provisional}
            s.execute(_INSERTAR_CONGELADO, datos)
            return
        precios.nacer(s, f["id"], f["cuenta_id"])
    guardado = precios.leer(s, f["id"])
    assert guardado is not None  # la fila existía o acaba de nacer, con el envío bloqueado
    precios.aceptar(s, guardado, aceptado=aceptado, provisional=provisional, actor_id=None)


def _dia_terminal(s: Session, f: RowMapping) -> date:
    """El día del hecho que llevó el envío a un estado terminal, repitiendo sus eventos con la misma
    derivación de `registrar_evento`: con varios bultos no es el primero que termina uno. Si los eventos
    no llegan a ese estado, el del último: el envío ya terminó y no puede quedarse sin fecha."""
    dia: date = f["creado_el"]
    bultos = [(b.id, b.codigo) for b in s.execute(_BULTOS, {"e": f["id"]})]
    p = inicial_envio(bultos, f["monto_recaudo"])
    for ev in s.execute(_EVENTOS, {"e": f["id"]}).mappings():
        dia = ev["dia"]
        try:
            nueva = aplicar_envio(p, _aplicable(ev)).proyeccion
        except ErrorDominio:  # un evento que hoy no se admitiría no cambia nada
            continue
        if nueva.estado is not None and precios.es_hecho_terminal(p.estado, nueva.estado):
            break
        p = nueva
    return dia


def _aplicable(ev: RowMapping) -> EventoAplicable:
    return EventoAplicable(
        id=uuid.UUID(str(ev["id"])),
        tipo=TipoEvento(ev["tipo"]),
        actor_tipo=ActorTipo(ev["actor_tipo"]),
        hora_servidor=ev["hora_servidor"],
        actor_id=ev["actor_id"],
        ubicacion_id=ev["ubicacion_id"],
        payload=ev["payload"],
        bulto_id=ev["bulto_id"],
    )
