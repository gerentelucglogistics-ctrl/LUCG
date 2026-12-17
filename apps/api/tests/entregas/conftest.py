"""Fixtures del módulo `entregas` (fase 3.3; ADR-031).

Reexporta las de `/sync/eventos` (`tests/sync/conftest.py`: `actores` con repartidores A y B reales,
`sesion_lucg` que se revierte, `hoja_a`, `hoja_b`, `hoja_ayer_a`, `asignados`, `contexto`, `api`,
`cabeceras_telefono`, `telefono_registrado`, ...). `storage_falso` (Storage en memoria) viene de
`tests/conftest.py` y está disponible en todo `tests/`. Agrega:

- `en_poder(hoja_id, bultos, rol)`: el repartidor recibe por la cola (CUSTODIA_REPARTIDOR) los bultos
  ASIGNADO.
- `registrar_salida(hoja_id)`: bodega registra la salida (la hoja pasa a EN_CURSO) por `hojas_ruta`.
- `entrega_lista(bultos=2, reglas=..., monto_recaudo=...)`: envío de una cuenta con contrato configurable y
  `bultos` bultos EN_RUTA en la hoja EN_CURSO de hoy del repartidor A (ASIGNADO → CUSTODIA_REPARTIDOR →
  salida → RUTA_INICIADA, todo por `registrar_evento`, nunca INSERT).
"""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.comun import hoja_sin_candado
from app.modules.sync.comun import ContextoLote
from app.modules.sync.tipos import custodia_repartidor
from tests.dispositivos.conftest import (  # noqa: F401 (fixtures de pytest)
    actores,
    cabeceras_telefono,
    principal_de,
    telefono_registrado,
)
from tests.envios.conftest import Actores, de_usuario, registrar_salida_prueba
from tests.fabricas import crear_contrato, crear_cuenta
from tests.fabricas_bodega import crear_envio_bultos
from tests.sync.conftest import (  # noqa: F401 (fixtures de pytest)
    DISPOSITIVO,
    Contexto,
    asignados,
    contexto,
    contexto_coordinador,
    cuenta_directo,
    hoja_a,
    hoja_ayer_a,
    hoja_b,
    item,
    operacion,
)
from tests.vehiculos.conftest import (  # noqa: F401 (fixtures de pytest)
    Cabeceras,
    api,
    cabeceras,
    sesion_lucg,
    sesiones_por_rol,
    vehiculo_a,
    vehiculo_b,
)

__all__ = ["DISPOSITIVO", "Cabeceras"]

#: Reglas de entrega por defecto del contrato (las de `cuentas.reglas.ReglasContrato`).
REGLAS_ENTREGA: dict[str, Any] = {
    "evidencias_requeridas": ["foto"],
    "receptores_permitidos": ["DESTINATARIO"],
    "firma_delegada_permitida": False,
    "recaudo_permitido": False,
}


def asignar(
    s: Session, quienes: Actores, hoja_id: uuid.UUID, envio_id: uuid.UUID, bultos: list[uuid.UUID]
) -> None:
    """ASIGNADO de cada bulto en la hoja, por el coordinador de `quienes`."""
    contexto_coordinador(s)
    h = hoja_sin_candado(s, hoja_id)
    payload = {
        "hoja_ruta_id": str(h.id),
        "vehiculo_id": str(h.vehiculo_id),
        "repartidor_id": str(h.repartidor_id),
    }
    for b in bultos:
        registrar_evento(
            s, de_usuario(quienes, TipoEvento.ASIGNADO, envio_id=envio_id, bulto_id=b, payload=payload)
        )


EnPoder = Callable[..., ContextoLote]


@pytest.fixture
def en_poder(sesion_lucg: Session, contexto: Contexto) -> EnPoder:  # noqa: F811
    def _en_poder(hoja_id: uuid.UUID, bultos: list[uuid.UUID], rol: str = "repartidor_a") -> ContextoLote:
        """El repartidor `rol` recibe por la cola los bultos ASIGNADO en `hoja_id` (sea o no de hoy)."""
        s = sesion_lucg
        ctx = contexto(rol, hoja=hoja_sin_candado(s, hoja_id))
        for b in bultos:
            assert custodia_repartidor(s, ctx, item(b)).resultado == "aceptado"
        return ctx

    return _en_poder


Salida = Callable[[uuid.UUID], None]


@pytest.fixture
def registrar_salida(sesion_lucg: Session) -> Salida:  # noqa: F811
    def _registrar_salida(hoja_id: uuid.UUID) -> None:
        """Salida de la hoja (ABIERTA → EN_CURSO) con el contexto del coordinador."""
        contexto_coordinador(sesion_lucg)
        registrar_salida_prueba(sesion_lucg, hoja_id)

    return _registrar_salida


@dataclass(frozen=True)
class EntregaLista:
    """Envío con todos sus bultos EN_RUTA del repartidor A en `hoja_id` (EN_CURSO)."""

    cuenta_id: uuid.UUID
    envio_id: uuid.UUID
    bultos: list[uuid.UUID]
    hoja_id: uuid.UUID
    actor: uuid.UUID  # `usuarios.id` del repartidor A


FabricaEntrega = Callable[..., EntregaLista]


@pytest.fixture
def entrega_lista(
    sesion_lucg: Session,  # noqa: F811
    operacion: Actores,  # noqa: F811
    hoja_a: uuid.UUID,  # noqa: F811
    en_poder: EnPoder,
    registrar_salida: Salida,
    principal_de: Callable[..., Principal],  # noqa: F811
    contexto: Contexto,  # noqa: F811
) -> FabricaEntrega:
    def _entrega_lista(
        bultos: int = 2,
        reglas: Mapping[str, Any] | None = None,
        monto_recaudo: Decimal | None = None,
    ) -> EntregaLista:
        """Envío listo para entregar. `reglas` se mezclan sobre `REGLAS_ENTREGA`; deja el contexto RLS del
        repartidor A."""
        s = sesion_lucg
        contexto_coordinador(s)
        cuenta = crear_cuenta(s, tipo="DIRECTO")
        crear_contrato(s, cuenta, {**REGLAS_ENTREGA, **(reglas or {})})
        datos = {"monto_recaudo": monto_recaudo} if monto_recaudo is not None else None
        e = crear_envio_bultos(
            s, cuenta, n=bultos, estado=EstadoOperativo.DISPONIBLE_ASIGNACION, actores=operacion, datos=datos
        )
        asignar(s, operacion, hoja_a, e.envio_id, e.bultos)
        en_poder(hoja_a, e.bultos)
        registrar_salida(hoja_a)
        ctx = contexto("repartidor_a", hoja=None)
        h = hoja_sin_candado(s, hoja_a)
        for b in e.bultos:
            registrar_evento(
                s,
                EventoNuevo(
                    id=uuid.uuid4(),
                    envio_id=e.envio_id,
                    bulto_id=b,
                    tipo=TipoEvento.RUTA_INICIADA,
                    actor_tipo=ActorTipo.USUARIO,
                    actor_id=ctx.actor,
                    payload={"hoja_ruta_id": str(h.id), "vehiculo_id": str(h.vehiculo_id)},
                ),
            )
        return EntregaLista(cuenta, e.envio_id, list(e.bultos), hoja_a, ctx.actor)

    return _entrega_lista
