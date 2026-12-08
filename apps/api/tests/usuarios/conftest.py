"""Fixtures de la API de usuarios (fase 2.1, plan 09): GoTrue simulado, sesión sin transacción y Sentry."""

import json
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from tests.conftest import GoTrueFalso
from tests.fabricas import fijar_contexto

URL = "/api/v1/usuarios"
Llamar = Callable[..., Any]
TokenDe = Callable[[uuid.UUID], dict[str, str]]


@pytest.fixture
def sin_transaccion(sesion_lucg: Session) -> Iterator[None]:
    """Sesión sin transacción de las rutas de escritura, sobre un savepoint de la conexión de la prueba."""
    from app.main import app
    from app.modules.usuarios import router

    s = Session(bind=sesion_lucg.get_bind(), join_transaction_mode="create_savepoint")

    def _sesion() -> Iterator[Session]:
        try:
            yield s
        finally:
            fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    app.dependency_overrides[router.sesion_sin_transaccion] = _sesion
    try:
        yield
    finally:
        app.dependency_overrides.pop(router.sesion_sin_transaccion, None)
        s.close()


@pytest.fixture
def avisos_sentry(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Mensajes que la API manda a Sentry."""
    mensajes: list[str] = []
    monkeypatch.setattr(
        "app.modules.usuarios.servicio.sentry_sdk.capture_message",
        lambda mensaje, **_k: mensajes.append(mensaje),
    )
    return mensajes


@pytest.fixture
def llamar(
    api_lectura: TestClient,
    cabeceras_lectura: Callable[..., dict[str, str]],
    gotrue_falso: GoTrueFalso,
    sin_transaccion: None,
) -> Llamar:
    """Atajo: método, ruta y cuerpo; coordinador por defecto y `Idempotency-Key` nueva por escritura."""

    def _llamar(
        metodo: str,
        ruta: str = "",
        cuerpo: Any = None,
        *,
        roles: list[str] | None = None,
        cabeceras: dict[str, str] | None = None,
        clave: str | None = None,
        base: str = URL,
        **params: Any,
    ) -> Any:
        h = cabeceras if cabeceras is not None else cabeceras_lectura(roles=roles)
        if metodo != "GET":
            h = {**h, "Idempotency-Key": clave or uuid.uuid4().hex}
        return api_lectura.request(metodo, base + ruta, json=cuerpo, headers=h, params=params or None)

    return _llamar


@pytest.fixture
def token_de(emitir_token: Callable[..., str]) -> TokenDe:
    """Cabeceras con el token de un usuario que ya tiene fila en app.usuarios."""
    return lambda usuario: {"Authorization": f"Bearer {emitir_token(sub=str(usuario))}"}


@pytest.fixture
def usuario_auth(engine_admin: Engine) -> Iterator[Callable[[], tuple[uuid.UUID, str]]]:
    """Fábrica de usuarios de Auth confirmados de verdad (la API los busca por correo); los borra al final."""
    creados: list[uuid.UUID] = []

    def _crear() -> tuple[uuid.UUID, str]:
        usuario = uuid.uuid4()
        correo = f"existente.{usuario.hex[:10]}@example.test"
        with Session(engine_admin) as s:
            s.execute(
                text(
                    "insert into auth.users (id, instance_id, aud, role, email, raw_app_meta_data,"
                    " raw_user_meta_data, created_at, updated_at) values (:id,"
                    " '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated', :e,"
                    " cast(:a as jsonb), '{}'::jsonb, now(), now())"
                ),
                {"id": usuario, "e": correo, "a": json.dumps({})},
            )
            s.commit()
        creados.append(usuario)
        return usuario, correo

    yield _crear
    with Session(engine_admin) as s:
        for u in creados:
            s.execute(text("delete from auth.users where id = :i"), {"i": u})
        s.commit()


def correo_nuevo() -> str:
    return f"nuevo.{uuid.uuid4().hex[:10]}@example.test"


def crear_ficha(s: Session) -> uuid.UUID:
    """Ficha de repartidor sin usuario."""
    return uuid.UUID(
        str(
            s.execute(
                text("insert into app.repartidores (nombre) values (:n) returning id"),
                {"n": f"Repartidor de prueba {uuid.uuid4().hex[:8]}"},
            ).scalar_one()
        )
    )


def ser_unico_superadministrador(s: Session, usuario: uuid.UUID) -> None:
    """Deja a `usuario` como único superadministrador activo (dentro de la transacción de la prueba)."""
    s.execute(
        text(
            "update app.usuarios set estado = 'INACTIVO' where id <> :u and org_tipo = 'lucg'"
            " and estado = 'ACTIVO' and 'superadministrador' = any(roles)"
        ),
        {"u": usuario},
    )
