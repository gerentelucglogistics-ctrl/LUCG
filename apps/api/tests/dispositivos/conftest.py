"""Fixtures de los teléfonos del repartidor (fase 3.2; D-01, D-02).

Reexporta las de 3.1 (`api`, `cabeceras`, `actores`, `sesion_lucg` sobre `postgres` con SET ROLE `lucg_api`;
todo se revierte) y agrega:

- `cabeceras_telefono(rol, *, sesion=None, dispositivo=None, clave="")`: token con `session_id` estable por
  rol y cabecera `X-Dispositivo-Id` (estable por rol). `clave=""` pone una Idempotency-Key nueva; `None`
  la omite.
- `telefono_registrado(rol)`: hace `POST /api/v1/dispositivos` con esas cabeceras y las devuelve sin
  Idempotency-Key. Para más escrituras con el mismo teléfono, `cabeceras_telefono(rol)` da las mismas sesión y
  cabecera con una clave nueva (planes 07 y 08).
- `principal_de(rol, sesion=None)`: el `Principal` del usuario de ese rol, para llamar al servicio.
- `publicar_autorizacion(version)`: publica una versión de AUTORIZACION_REPARTIDOR (como `postgres`; se
  revierte).
"""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from tests.fabricas_rutas import ActoresRutas, crear_actores_rutas
from tests.vehiculos.conftest import (  # noqa: F401 (fixtures de pytest)
    Cabeceras,
    api,
    cabeceras,
    sesion_lucg,
    vehiculo_a,
    vehiculo_b,
)

__all__ = ["Cabeceras"]

ROLES_INTERNOS = {
    "superadministrador": ["superadministrador"],
    "coordinador": ["coordinador"],
    "bodega": ["bodega"],
    "repartidor": ["repartidor"],
    "repartidor_a": ["repartidor"],
    "repartidor_b": ["repartidor"],
}


@pytest.fixture
def actores(sesion_lucg: Session) -> ActoresRutas:  # noqa: F811 (la fixture importada de vehículos)
    """Superadministrador, coordinador, bodega y repartidores A y B (usuario, ficha y licencia vigente)."""
    return crear_actores_rutas(sesion_lucg)


@pytest.fixture
def sesiones_por_rol() -> dict[str, str]:
    """`session_id` estable por rol durante la prueba (`repartidor` y `repartidor_a` son el mismo usuario)."""
    return {}


def _sesion_de(sesiones: dict[str, str], rol: str) -> str:
    clave = "repartidor_a" if rol == "repartidor" else rol
    return sesiones.setdefault(clave, str(uuid.uuid4()))


@pytest.fixture
def cabeceras_telefono(
    emitir_token: Callable[..., str], actores: ActoresRutas, sesiones_por_rol: dict[str, str]
) -> Cabeceras:
    def _cabeceras(
        rol: str = "repartidor",
        *,
        sesion: str | None = None,
        dispositivo: str | None = None,
        clave: str | None = "",
    ) -> dict[str, str]:
        token = emitir_token(sub=str(actores[rol]), session_id=sesion or _sesion_de(sesiones_por_rol, rol))
        h = {
            "Authorization": f"Bearer {token}",
            "X-Dispositivo-Id": dispositivo or f"tel-{'repartidor_a' if rol == 'repartidor' else rol}",
        }
        if clave is not None:
            h["Idempotency-Key"] = clave or str(uuid.uuid4())
        return h

    return _cabeceras


@pytest.fixture
def telefono_registrado(
    api: TestClient,  # noqa: F811 (la fixture importada)
    cabeceras_telefono: Cabeceras,
) -> Callable[[str], dict[str, str]]:
    def _registrar(rol: str = "repartidor") -> dict[str, str]:
        r = api.post("/api/v1/dispositivos", json={"instalada": True}, headers=cabeceras_telefono(rol))
        assert r.status_code == 201, r.text
        return cabeceras_telefono(rol, clave=None)

    return _registrar


@pytest.fixture
def principal_de(actores: ActoresRutas, sesiones_por_rol: dict[str, str]) -> Callable[..., Principal]:
    def _principal(rol: str = "repartidor", sesion: str | None = None, **cambios: Any) -> Principal:
        datos: dict[str, Any] = {
            "user_id": str(actores[rol]),
            "org_tipo": "lucg",
            "org_id": None,
            "roles": ROLES_INTERNOS[rol],
            "sesion_id": sesion or _sesion_de(sesiones_por_rol, rol),
        }
        datos.update(cambios)
        return Principal(**datos)

    return _principal


@pytest.fixture
def publicar_autorizacion(sesion_lucg: Session) -> Callable[..., None]:  # noqa: F811 (la importada)
    """Publica una versión de AUTORIZACION_REPARTIDOR como `postgres` (lucg_api solo lee el catálogo)."""

    def _publicar(version: str = "v1", *, segundos: int = 0) -> None:
        sesion_lucg.execute(text("reset role"))
        sesion_lucg.execute(
            text(
                "insert into app.textos_legales (codigo, version, hash_texto, publicado_en)"
                " values ('AUTORIZACION_REPARTIDOR', :v, repeat('a', 64), now() + make_interval(secs => :s))"
            ),
            {"v": version, "s": segundos},
        )
        sesion_lucg.execute(text("set local role lucg_api"))

    return _publicar
