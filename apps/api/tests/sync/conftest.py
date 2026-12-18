"""Fixtures de `/sync/eventos` (fase 3.2, plan 08; D-02, D-12..D-15).

Reexporta las de teléfonos (`tests/dispositivos/conftest.py`: `api`, `cabeceras`, `cabeceras_telefono`,
`telefono_registrado`, `principal_de`, `actores` con repartidores A y B reales y `sesion_lucg` que se
revierte) y agrega:

- `operacion`: actores de las fábricas de envíos (el coordinador que asigna).
- `hoja_a` / `hoja_b`: hoja ABIERTA de hoy de A / B; `hoja_ayer_a`: hoja de ayer de A (WR-05).
- `asignados(hoja, n)`: envío de `n` bultos ASIGNADO en esa hoja (por `registrar_evento`, nunca INSERT).
- `contexto(rol, ...)`: fija el contexto del repartidor y arma el `ContextoLote` con su hoja de hoy bloqueada.
- `item(bulto_id, ...)`: un `ItemSyncIn` de CUSTODIA_REPARTIDOR.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.comun import Hoja, hoja_sin_candado
from app.modules.hojas_ruta.repartidor import hoja_de_hoy
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.sync.esquemas import ItemSyncIn
from app.modules.sync.tipos import ContextoLote
from tests.dispositivos.conftest import (  # noqa: F401 (fixtures de pytest)
    actores,
    cabeceras_telefono,
    principal_de,
    telefono_registrado,
)
from tests.envios.conftest import Actores, crear_actores, de_usuario
from tests.fabricas import CONTEXTO_COORDINADOR
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos
from tests.fabricas_rutas import ActoresRutas, crear_hoja
from tests.recepcion.conftest import crear_cuenta_relacion
from tests.vehiculos.conftest import (  # noqa: F401 (fixtures de pytest)
    Cabeceras,
    api,
    cabeceras,
    sesion_lucg,
    sesiones_por_rol,
    vehiculo_a,
    vehiculo_b,
)

__all__ = ["Cabeceras"]

DISPOSITIVO = "tel-prueba-sync"


def contexto_coordinador(s: Session) -> None:
    s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)


@pytest.fixture
def operacion(sesion_lucg: Session) -> Actores:  # noqa: F811 (la fixture importada)
    return crear_actores(sesion_lucg)


@pytest.fixture
def cuenta_directo(sesion_lucg: Session) -> uuid.UUID:  # noqa: F811
    return crear_cuenta_relacion(sesion_lucg, "DIRECTO")


@pytest.fixture
def hoja_a(sesion_lucg: Session, actores: ActoresRutas) -> uuid.UUID:  # noqa: F811
    return crear_hoja(
        sesion_lucg, repartidor_id=actores.repartidor_a.repartidor_id, vehiculo_id=actores.vehiculo_a
    )


@pytest.fixture
def hoja_b(sesion_lucg: Session, actores: ActoresRutas) -> uuid.UUID:  # noqa: F811
    return crear_hoja(
        sesion_lucg, repartidor_id=actores.repartidor_b.repartidor_id, vehiculo_id=actores.vehiculo_b
    )


@pytest.fixture
def hoja_ayer_a(sesion_lucg: Session, actores: ActoresRutas) -> uuid.UUID:  # noqa: F811
    return crear_hoja(
        sesion_lucg,
        repartidor_id=actores.repartidor_a.repartidor_id,
        vehiculo_id=actores.vehiculo_a,
        fecha=hoy_bogota() - timedelta(days=1),
    )


Asignados = Callable[..., EnvioBultos]


@pytest.fixture
def asignados(sesion_lucg: Session, operacion: Actores, cuenta_directo: uuid.UUID) -> Asignados:  # noqa: F811
    def _asignados(hoja_id: uuid.UUID | None, n: int = 3) -> EnvioBultos:
        """Envío de `n` bultos DISPONIBLE_ASIGNACION; con `hoja_id`, todos ASIGNADO en esa hoja."""
        s = sesion_lucg
        contexto_coordinador(s)
        e = crear_envio_bultos(
            s, cuenta_directo, n=n, estado=EstadoOperativo.DISPONIBLE_ASIGNACION, actores=operacion
        )
        if hoja_id is not None:
            h = hoja_sin_candado(s, hoja_id)
            payload = {
                "hoja_ruta_id": str(h.id),
                "vehiculo_id": str(h.vehiculo_id),
                "repartidor_id": str(h.repartidor_id),
            }
            for b in e.bultos:
                registrar_evento(
                    s,
                    de_usuario(
                        operacion, TipoEvento.ASIGNADO, envio_id=e.envio_id, bulto_id=b, payload=payload
                    ),
                )
        return e

    return _asignados


Contexto = Callable[..., ContextoLote]


@pytest.fixture
def contexto(sesion_lucg: Session, principal_de: Callable[..., Principal]) -> Contexto:  # noqa: F811
    def _contexto(
        rol: str = "repartidor_a",
        *,
        hoja: Hoja | str | None = "hoy",
        revocado_en: datetime | None = None,
        ahora: datetime | None = None,
    ) -> ContextoLote:
        """`ContextoLote` del repartidor con su contexto RLS; `hoja="hoy"` resuelve la de hoy bloqueada."""
        p = principal_de(rol)
        fijar_contexto(sesion_lucg, p)
        actor = uuid.UUID(p.user_id)
        resuelta = hoja_de_hoy(sesion_lucg, actor, bloquear=True) if hoja == "hoy" else hoja
        assert not isinstance(resuelta, str)
        return ContextoLote(
            actor=actor,
            hoja=resuelta,
            dispositivo_id=DISPOSITIVO,
            revocado_en=revocado_en,
            ahora=ahora or datetime.now(UTC),
            lote_id=uuid.uuid4(),
        )

    return _contexto


def item(
    bulto_id: uuid.UUID | None = None,
    *,
    id: uuid.UUID | None = None,
    hora: datetime | None = None,
    tipo: str = "CUSTODIA_REPARTIDOR",
    payload: dict[str, Any] | None = None,
) -> ItemSyncIn:
    return ItemSyncIn(
        id=id or uuid.uuid4(),
        tipo=tipo,
        hora_dispositivo=hora or datetime.now(UTC),
        payload=payload if payload is not None else {"bulto_id": str(bulto_id), "leido_por": "camara"},
    )


def eventos_del_bulto(s: Session, bulto_id: uuid.UUID) -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select id, tipo::text as tipo, actor_id, dispositivo_id, hora_dispositivo, payload"
            " from app.eventos where bulto_id = :b and tipo = 'CUSTODIA_REPARTIDOR'"
            " order by hora_servidor, id"
        ),
        {"b": bulto_id},
    )
    return [dict(f) for f in filas.mappings()]


URL = "/api/v1/sync/eventos"


def item_json(bulto_id: uuid.UUID | None = None, **kw: Any) -> dict[str, Any]:
    """`item(...)` como JSON del cuerpo."""
    return item(bulto_id, **kw).model_dump(mode="json")


def lote(items: list[dict[str, Any]], lote_id: str | None = None) -> dict[str, Any]:
    return {"lote_id": lote_id or str(uuid.uuid4()), "items": items}


def enviar(
    cliente: TestClient, h: dict[str, str], cuerpo: dict[str, Any], clave: str | None = None
) -> httpx.Response:
    """POST del lote con `Idempotency-Key` = `lote_id` (o la dada)."""
    return cliente.post(URL, json=cuerpo, headers={**h, "Idempotency-Key": clave or cuerpo["lote_id"]})


def resultados(r: httpx.Response) -> list[tuple[str, str | None]]:
    assert r.status_code == 200, r.text
    return [(i["resultado"], i["motivo"]) for i in r.json()["items"]]


def estado_bulto(s: Session, bulto_id: uuid.UUID) -> tuple[str, uuid.UUID | None]:
    f = s.execute(
        text("select estado::text, custodia_id from app.bultos where id = :b"), {"b": bulto_id}
    ).one()
    return f[0], f[1]
