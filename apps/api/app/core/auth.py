import uuid
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any

import jwt
from fastapi import Depends, Header, HTTPException, status
from jwt import PyJWKClient

from app.core.config import get_settings
from app.core.permisos import PERMISOS, ambito_requerido, permisos_de
from app.core.usuario_sesion import FilaUsuario


@dataclass(frozen=True)
class Principal:
    user_id: str
    org_tipo: str  # 'lucg' | 'cuenta'
    org_id: str | None
    roles: list[str]
    dispositivo_id: str | None = None


@lru_cache
def _jwks() -> PyJWKClient:
    return PyJWKClient(str(get_settings().supabase_jwks_url), cache_keys=True)


ALGORITMOS = ["ES256", "RS256"]  # solo asimétricos; los simétricos quedan fuera a propósito


def _decodificar(token: str) -> dict[str, Any]:
    s = get_settings()
    key = _jwks().get_signing_key_from_jwt(token).key
    return jwt.decode(
        token,
        key,
        algorithms=ALGORITMOS,
        audience=s.supabase_jwt_audience,
        issuer=f"{str(s.supabase_url).rstrip('/')}/auth/v1",
    )


def claims_token(authorization: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    """Valida el Bearer y devuelve los claims. El JWT solo identifica (`sub`); no autoriza."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Falta el token")
    try:
        return _decodificar(authorization.split(" ", 1)[1])
    except jwt.PyJWTError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token inválido") from e


def cargador_usuarios() -> Callable[[uuid.UUID], FilaUsuario | None]:
    """Dependencia que entrega el cargador de la fila de sesión (las pruebas la reemplazan)."""
    from app.core.usuario_sesion import cargar_usuario  # diferido: db.py importa este módulo

    return cargar_usuario


def principal_actual(
    claims: Annotated[dict[str, Any], Depends(claims_token)],
    cargar: Annotated[Callable[[uuid.UUID], FilaUsuario | None], Depends(cargador_usuarios)],
) -> Principal:
    """Principal desde `app.usuarios` (D-01, ADR-020): roles, organización y estado salen de la fila.

    Ignora los metadatos del JWT (T-2.1-09); la fila se lee en cada petición (T-2.1-10); la cuenta INACTIVA
    deja sin acceso a sus usuarios (T-2.1-11); un `sub` que no es uuid es un token inválido (T-2.1-12).
    """
    try:
        sub = uuid.UUID(str(claims.get("sub")))
    except ValueError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token inválido") from e
    fila = cargar(sub)
    if fila is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario sin acceso")
    if fila.estado != "ACTIVO" or (fila.org_tipo == "cuenta" and fila.estado_cuenta != "ACTIVA"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Usuario inactivo")
    return Principal(
        user_id=str(sub),
        org_tipo=fila.org_tipo,
        org_id=str(fila.cuenta_id) if fila.cuenta_id else None,
        roles=list(fila.roles),
        dispositivo_id=claims.get("dispositivo_id"),  # informativo: no autoriza
    )


def requiere_rol(*roles: str) -> Callable[..., Principal]:  # se borra en la tarea 2 de 2.1-03
    def dep(p: Annotated[Principal, Depends(principal_actual)]) -> Principal:
        if p.org_tipo == "lucg" and ("superadministrador" in p.roles or any(r in p.roles for r in roles)):
            return p
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sin permiso")

    return dep


class PermisoRequerido:
    """Dependencia de ruta: concede si algún permiso pedido está en la unión de los de los roles (D-03).

    `permisos` queda expuesto para que las pruebas genéricas de rutas lean qué declara cada una. Sin atajo
    de superadministrador: sus permisos están en la matriz. El ámbito sale de los roles del permiso (D-02).
    """

    def __init__(self, permisos: tuple[str, ...]) -> None:
        if not permisos:
            raise ValueError("requiere_permiso necesita al menos un permiso")
        for permiso in permisos:
            if permiso not in PERMISOS:
                raise KeyError(f"Permiso inexistente: {permiso}")
        self.permisos: frozenset[str] = frozenset(permisos)

    def __call__(self, p: Annotated[Principal, Depends(principal_actual)]) -> Principal:
        concedidos = permisos_de(p.roles)
        for permiso in self.permisos:
            ambito = ambito_requerido(permiso)
            if permiso in concedidos and ambito in (None, p.org_tipo):
                return p
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sin permiso")


def requiere_permiso(*permisos: str) -> PermisoRequerido:
    return PermisoRequerido(permisos)
