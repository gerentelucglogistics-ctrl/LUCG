"""Lectura de un envío con su historia (D-16, D-03; R11).

Solo lectura y siempre en la sesión con el contexto del usuario: la RLS decide qué ve cada cuenta. Un envío
que no existe o que la RLS oculta es el mismo `EnvioNoEncontrado` (404 uniforme, no 403; T-01.1-29).

Todo sale de UNA sentencia: en READ COMMITTED cada sentencia toma su propia instantánea, y con varias la
proyección del envío y la lista de eventos podían venir de momentos distintos (code-review ola 6). La RLS
aplica igual dentro de las subconsultas.
"""

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.errores import EnvioNoEncontrado
from app.modules.envios.esquemas import CLAVE_ORIGEN, CLAVE_SERVIDOR

# Lista explícita de columnas. Sin `coordenadas`: el `point` crudo no se expone (T-01.1-31).
# Eventos en el orden de la derivación (hora_servidor, id) (D-03).
_DETALLE = text(
    "select e.id, e.guia_lucg, e.cuenta_id, e.estado_operativo, e.custodia_tipo, e.custodia_id,"
    " e.estado_recaudo, e.estado_facturacion, e.marcas, e.fecha_limite, e.municipio_codigo, e.creado_en,"
    " coalesce((select json_agg(json_build_object("
    "   'id', b.id, 'codigo', b.codigo, 'estado', b.estado, 'custodia_tipo', b.custodia_tipo,"
    "   'custodia_id', b.custodia_id) order by b.codigo)"
    "  from app.bultos b where b.envio_id = e.id), '[]'::json) as bultos,"
    " coalesce((select json_agg(json_build_object('tipo', r.tipo, 'valor', r.valor) order by r.tipo, r.valor)"
    "  from app.referencias_externas r where r.envio_id = e.id), '[]'::json) as referencias,"
    " coalesce((select json_agg(json_build_object("
    "   'id', v.id, 'tipo', v.tipo, 'actor_tipo', v.actor_tipo, 'actor_id', v.actor_id,"
    "   'bulto_id', v.bulto_id, 'hora_servidor', v.hora_servidor, 'hora_dispositivo', v.hora_dispositivo,"
    "   'ubicacion_id', v.ubicacion_id, 'dispositivo_id', v.dispositivo_id, 'payload', v.payload,"
    "   'corrige_evento_id', v.corrige_evento_id) order by v.hora_servidor, v.id)"
    "  from app.eventos v where v.envio_id = e.id), '[]'::json) as eventos"
    " from app.envios e where e.id = :id"
)

# Vista para usuarios de cuenta (aliados, clientes): sin identificadores internos de LUCG (quién operó,
# con qué dispositivo, en qué ubicación, qué repartidor custodia) ni lo que agrega el servidor al payload.
_EVENTO_INTERNO = ("actor_id", "ubicacion_id", "dispositivo_id")
_PAYLOAD_INTERNO = (CLAVE_SERVIDOR, CLAVE_ORIGEN, "custodia_id")


def _vista_cuenta(detalle: dict[str, Any]) -> dict[str, Any]:
    """Mismo esquema que la vista interna con los campos internos en null (el OpenAPI no se bifurca)."""
    return {
        **detalle,
        "custodia_id": None,
        "bultos": [{**b, "custodia_id": None} for b in detalle["bultos"]],
        "eventos": [
            {
                **ev,
                **dict.fromkeys(_EVENTO_INTERNO),
                "payload": {k: v for k, v in ev["payload"].items() if k not in _PAYLOAD_INTERNO},
            }
            for ev in detalle["eventos"]
        ],
    }


def obtener_envio(s: Session, envio_id: uuid.UUID, *, interno: bool = True) -> dict[str, Any]:
    """Envío visible en el contexto de `s`, con bultos, referencias y eventos. Si no, EnvioNoEncontrado.

    `interno=False` (usuario de cuenta) devuelve la vista reducida (`_vista_cuenta`).
    """
    fila = s.execute(_DETALLE, {"id": envio_id}).mappings().one_or_none()
    if fila is None:
        raise EnvioNoEncontrado(envio_id)
    detalle = dict(fila)
    return detalle if interno else _vista_cuenta(detalle)
