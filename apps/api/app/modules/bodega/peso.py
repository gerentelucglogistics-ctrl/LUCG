"""Corregir el peso de un envío (fase 5.1, D-07, D-10, D-16; ADR-040 §7, §8 y §12).

El peso es del envío completo. No es un evento: los eventos los ven bodega y las cuentas. El rastro (quién,
cuándo y el anterior) queda en `app.pesos_envio`, que es de solo agregar, y en auditoría (T-5.1-24).

El orden es el de ADR-040 §8: envío `for update`, candado compartido de las tarifas y fila de precio. El
precio se recalcula con la tarifa que el envío ya tenía; el de uno en una lista confirmada no cambia (S-9).
"""

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente
from app.core.permisos import permisos_de
from app.modules.bodega.errores import PesoNoCorregible
from app.modules.bodega.esquemas import PesoCorregidoOut, PesoIn, PrecioDelPesoOut
from app.modules.envios.errores import EnvioNoEncontrado
from app.modules.envios.pesos import PesoInvalido, admite_corregir_peso, leer_peso
from app.modules.tarifas import precios

_AMBITO = "bodega.pesos"
_ENVIO = text(
    "select guia_lucg, cuenta_id, peso_kg, estado_operativo::text as estado from app.envios where id = :e"
    " for update"
)
_PESAR = text("update app.envios set peso_kg = :p where id = :e")
_RASTRO = text(
    "insert into app.pesos_envio (envio_id, cuenta_id, anterior, nuevo, origen, actor_id)"
    " values (:e, :c, :a, :p, 'CORREGIDO', :u)"
)


def corregir_peso(s: Session, principal: Principal, *, datos: PesoIn, clave: str) -> PesoCorregidoOut:
    """Cambia el peso del envío en la transacción de `s`; el mismo peso no agrega nada.

    Reenviar con la misma clave y peso devuelve la misma respuesta sin otro cambio. La respuesta guardada
    lleva el precio, y se quita al responder según los permisos de quien pide: bodega no lo recibe ni con la
    clave de otro (T-5.1-23).
    """
    peso = leer_peso(datos.peso)
    if peso is None:
        raise PesoInvalido()
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)

    def ejecutar() -> dict[str, Any]:
        return _corregir(s, actor, datos.envio_id, peso).model_dump(mode="json")

    cuerpo = {"envio_id": str(datos.envio_id), "peso": str(peso)}
    respuesta = idempotente(s, ambito=_AMBITO, clave=clave, cuerpo=cuerpo, ejecutar=ejecutar)
    salida = PesoCorregidoOut.model_validate(respuesta)
    if "tarifas.ver" not in permisos_de(principal.roles):
        salida.precio = None
    return salida


def _corregir(s: Session, actor: uuid.UUID, envio_id: uuid.UUID, peso: Decimal) -> PesoCorregidoOut:
    envio = s.execute(_ENVIO, {"e": envio_id}).one_or_none()
    if envio is None:
        raise EnvioNoEncontrado(envio_id)
    if not admite_corregir_peso(envio.estado):
        raise PesoNoCorregible()
    if envio.peso_kg == peso:
        f = precios.leer(s, envio_id)
        recalculo = None if f is None else precios.Recalculo(f.total, f.total, f.congelado)
    else:
        s.execute(_PESAR, {"e": envio_id, "p": peso})
        s.execute(_RASTRO, {"e": envio_id, "c": envio.cuenta_id, "a": envio.peso_kg, "p": peso, "u": actor})
        auditar(
            s,
            actor_id=actor,
            accion="PESO_CORREGIDO",
            objeto="envio",
            objeto_id=envio_id,
            antes={"peso_kg": envio.peso_kg},
            despues={"peso_kg": peso},
            motivo=None,
        )
        recalculo = precios.recalcular(s, envio_id, causa="PESO", actor_id=actor)
    precio = None
    if recalculo is not None:
        precio = PrecioDelPesoOut(
            anterior=recalculo.antes, nuevo=recalculo.despues, en_lista_confirmada=recalculo.congelado
        )
    return PesoCorregidoOut(envio_id=envio_id, guia_lucg=envio.guia_lucg, peso_kg=peso, precio=precio)
