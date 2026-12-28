"""Candados de las tarifas y del precio del envío (ADR-040 §8).

Un solo candado de transacción, `tarifas_cuenta`: compartido para quien decide un precio y exclusivo para
quien escribe una tarifa. El candado va solo en su sentencia y toda tarifa o precio que decide algo se lee en
otra posterior: en READ COMMITTED la foto se toma al empezar la sentencia, antes de esperar.

No importa `envios.servicio`: `envios` llama a este módulo.
"""

import time
import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.cuentas.errores import CuentaNoEncontrada
from app.modules.tarifas.errores import TarifasOcupadas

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
