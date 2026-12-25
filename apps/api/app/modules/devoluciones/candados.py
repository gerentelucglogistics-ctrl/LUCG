"""El candado del lote con espera limitada (fase 4.1; ADR-035 §4).

Cerrar un lote grande lo retiene varios segundos y cada petición que espera ocupa una de las pocas conexiones
del proceso: sin límite, unos cuantos reintentos dejarían sin conexión a toda la API. Pasada la espera se
responde 409 LOTE_OCUPADO sin haber escrito nada; se puede repetir con la misma clave.
"""

from collections.abc import Mapping
from typing import Any, Final

from sqlalchemy import Row, TextClause, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.modules.devoluciones.errores import LoteOcupado

#: Alcanza para que un reenvío espere un cierre corto y reciba su respuesta.
ESPERA_LOTE: Final = "5s"
_LOCK_NOT_AVAILABLE = "55P03"
_ESPERA_VIGENTE = text("select current_setting('lock_timeout')")
_FIJAR_ESPERA = text("select set_config('lock_timeout', :espera, true)")


def tomar_candado(s: Session, sentencia: TextClause, parametros: Mapping[str, Any]) -> Row[Any] | None:
    """La fila de `sentencia`, que toma el candado, o None si no hay (409 LOTE_OCUPADO). El límite vale solo
    para ella: los candados que siguen (envíos, bultos) esperan como siempre."""
    vigente = s.execute(_ESPERA_VIGENTE).scalar_one()
    s.execute(_FIJAR_ESPERA, {"espera": ESPERA_LOTE})
    try:
        fila = s.execute(sentencia, parametros).one_or_none()
    except OperationalError as e:
        # La transacción queda abortada: quien llama la deshace entera al propagarse el error.
        if getattr(e.orig, "sqlstate", None) != _LOCK_NOT_AVAILABLE:
            raise
        raise LoteOcupado() from None
    s.execute(_FIJAR_ESPERA, {"espera": vigente})
    return fila
