"""Lectura de un envío con su historia (D-16, D-03; R11).

Solo lectura y siempre en la sesión con el contexto del usuario: la RLS decide qué ve cada cuenta. Un envío
que no existe o que la RLS oculta es el mismo `EnvioNoEncontrado` (404 uniforme, no 403; T-01.1-29).
"""

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.errores import EnvioNoEncontrado

_ENVIO = text(
    "select id, guia_lucg, cuenta_id, estado_operativo, custodia_tipo, custodia_id, estado_recaudo,"
    " estado_facturacion, marcas, fecha_limite, municipio_codigo, creado_en"
    " from app.envios where id = :id"
)
_BULTOS = text(
    "select id, codigo, estado, custodia_tipo, custodia_id from app.bultos"
    " where envio_id = :id order by codigo"
)
_REFERENCIAS = text(
    "select tipo, valor from app.referencias_externas where envio_id = :id order by tipo, valor"
)
# Sin `coordenadas`: el `point` crudo no se expone (T-01.1-31). Orden de la derivación (D-03).
_EVENTOS = text(
    "select id, tipo, actor_tipo, actor_id, bulto_id, hora_servidor, hora_dispositivo, ubicacion_id,"
    " dispositivo_id, payload, corrige_evento_id"
    " from app.eventos where envio_id = :id order by hora_servidor, id"
)


def obtener_envio(s: Session, envio_id: uuid.UUID) -> dict[str, Any]:
    """Envío visible en el contexto de `s`, con bultos, referencias y eventos. Si no, EnvioNoEncontrado."""
    params = {"id": envio_id}
    envio = s.execute(_ENVIO, params).mappings().one_or_none()
    if envio is None:
        raise EnvioNoEncontrado(envio_id)
    return {
        **envio,
        "bultos": [dict(f) for f in s.execute(_BULTOS, params).mappings()],
        "referencias": [dict(f) for f in s.execute(_REFERENCIAS, params).mappings()],
        "eventos": [dict(f) for f in s.execute(_EVENTOS, params).mappings()],
    }
