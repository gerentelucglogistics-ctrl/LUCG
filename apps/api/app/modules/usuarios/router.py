"""API de usuarios para la consola (fase 2.1; D-13, D-15, D-16, D-17).

`/usuarios` gestiona a los internos de LUCG y `/cuentas/{cuenta_id}/usuarios` a los de una cuenta: el
personal de LUCG en cualquier cuenta y el administrador de una cuenta externa solo en la suya, y solo
operador y consulta (D-14; el servicio decide el ámbito y la RLS de 0011 es la segunda barrera).
Las escrituras llevan `Idempotency-Key`. No hay ruta DELETE: un usuario se desactiva (nunca se borra).

El baneo, el desbaneo y el correo de recuperación de Auth se hacen DESPUÉS del commit: la baja ya vale por
D-01 (la API rechaza al usuario inactivo en su siguiente petición) y un fallo de Auth no deshace lo guardado.
Por eso las escrituras usan una sesión sin transacción propia (como `liquidacion/router.py`). Crear a alguien
nuevo en Auth (la invitación) también va fuera de toda transacción, entre dos transacciones cortas, con
compensación si la segunda falla (WR-08; ver `servicio`).
"""

import uuid
from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep, SessionLocal, fijar_contexto
from app.core.idempotency import ClaveIdempotencia
from app.modules.usuarios import servicio
from app.modules.usuarios.esquemas import (
    EstadoUsuario,
    InvitacionCuentaIn,
    InvitacionInternaIn,
    MotivoUsuarioIn,
    RolesUsuarioIn,
    UsuarioOut,
)
from app.modules.usuarios.servicio import OrgTipo, Posteriores

# Una sola instancia por permiso: FastAPI la resuelve una vez por petición.
_puede_ver = requiere_permiso("usuarios.ver")
_puede_invitar = requiere_permiso("usuarios.invitar")
_puede_desactivar = requiere_permiso("usuarios.desactivar")
PrincipalInvitarDep = Annotated[Principal, Depends(_puede_invitar)]
PrincipalDesactivarDep = Annotated[Principal, Depends(_puede_desactivar)]
PrincipalVerDep = Annotated[Principal, Depends(_puede_ver)]
# Rutas de cuenta: además del personal de LUCG las abre el administrador de la cuenta (D-14).
_cuenta_ver = requiere_permiso("usuarios.ver", "cuenta_usuarios.gestionar")
_cuenta_invitar = requiere_permiso("usuarios.invitar", "cuenta_usuarios.gestionar")
_cuenta_desactivar = requiere_permiso("usuarios.desactivar", "cuenta_usuarios.gestionar")
PrincipalCuentaVerDep = Annotated[Principal, Depends(_cuenta_ver)]
PrincipalCuentaInvitarDep = Annotated[Principal, Depends(_cuenta_invitar)]
PrincipalCuentaDesactivarDep = Annotated[Principal, Depends(_cuenta_desactivar)]


def sesion_sin_transaccion() -> Iterator[Session]:
    """Sesión SIN transacción abierta: la ruta hace su commit y luego habla con Auth."""
    with SessionLocal() as s:
        yield s


SesionSinTransaccion = Annotated[Session, Depends(sesion_sin_transaccion)]

router = APIRouter(prefix="/usuarios", tags=["usuarios"])
router_cuenta = APIRouter(prefix="/cuentas/{cuenta_id}/usuarios", tags=["usuarios"])


def _en_transaccion(
    s: Session, p: Principal, accion: Callable[[Session, Posteriores], UsuarioOut]
) -> UsuarioOut:
    """Una transacción con el contexto del actor y, ya hecho el commit, las acciones de Auth del servicio."""
    posteriores: Posteriores = []
    with s.begin():
        fijar_contexto(s, p)
        salida = accion(s, posteriores)
    for hacer in posteriores:
        hacer()
    return salida


Invitacion = Callable[[Session, Posteriores, uuid.UUID | None], UsuarioOut]


def _invitar_con_auth_fuera(
    s: Session, p: Principal, correo: str, nombre: str, invitar: Invitacion
) -> UsuarioOut:
    """Invitación en dos transacciones con la llamada a Auth en medio, sin bloqueos ni conexión retenida.

    La primera hace todo (reenvíos, reinvitaciones) salvo crear un usuario nuevo de Auth; en ese caso se
    revierte con `InvitacionAuthPendiente`. La segunda repite todo con el id ya creado; si falla, se borra
    de Auth ese usuario si quedó sin fila (WR-08) y el error sale tal cual.
    """
    try:
        return _en_transaccion(s, p, lambda t, post: invitar(t, post, None))
    except servicio.InvitacionAuthPendiente:
        pass
    auth_id = servicio.crear_en_auth(correo, nombre)
    try:
        return _en_transaccion(s, p, lambda t, post: invitar(t, post, auth_id))
    except Exception:
        with s.begin():
            servicio.deshacer_alta_huerfana(s, auth_id, correo)
        raise


# --- usuarios internos ----------------------------------------------------------------------------------


@router.get("", response_model=list[UsuarioOut])
def listar_internos(
    s: SesionDep, p: PrincipalVerDep, estado: EstadoUsuario | None = None, rol: str | None = None
) -> list[UsuarioOut]:
    """Usuarios internos de LUCG, con filtros por estado y rol."""
    return servicio.listar(s, p, "lucg", None, estado=estado, rol=rol)


@router.post("", response_model=UsuarioOut, status_code=201)
def invitar_interno(
    datos: InvitacionInternaIn, p: PrincipalInvitarDep, s: SesionSinTransaccion, clave: ClaveIdempotencia
) -> UsuarioOut:
    """Invita a un usuario interno: Auth le manda el enlace para fijar su clave (el correo no se devuelve)."""
    return _invitar_con_auth_fuera(
        s,
        p,
        datos.correo,
        datos.nombre,
        lambda t, post, auth_id: servicio.invitar_interno(t, p, clave, datos, post, auth_id),
    )


@router.patch("/{usuario_id}", response_model=UsuarioOut)
def cambiar_roles(
    usuario_id: uuid.UUID,
    datos: RolesUsuarioIn,
    p: PrincipalInvitarDep,
    s: SesionSinTransaccion,
    clave: ClaveIdempotencia,
) -> UsuarioOut:
    """Cambia los roles de un usuario interno (sus permisos son la unión, D-03)."""
    return _en_transaccion(s, p, lambda t, _post: servicio.cambiar_roles(t, p, clave, usuario_id, datos))


def _cambiar_estado(
    usuario_id: uuid.UUID,
    cuenta_id: uuid.UUID | None,
    org_tipo: OrgTipo,
    nuevo: EstadoUsuario,
    datos: MotivoUsuarioIn,
    p: Principal,
    s: Session,
    clave: str,
) -> UsuarioOut:
    return _en_transaccion(
        s,
        p,
        lambda t, post: servicio.cambiar_estado(
            t, p, clave, usuario_id, org_tipo, cuenta_id, nuevo, datos, post
        ),
    )


@router.post("/{usuario_id}/desactivar", response_model=UsuarioOut)
def desactivar_interno(
    usuario_id: uuid.UUID,
    datos: MotivoUsuarioIn,
    p: PrincipalDesactivarDep,
    s: SesionSinTransaccion,
    clave: ClaveIdempotencia,
) -> UsuarioOut:
    """Desactiva al usuario con motivo (INACTIVO; Auth lo banea tras el commit). Nunca se borra."""
    return _cambiar_estado(usuario_id, None, "lucg", "INACTIVO", datos, p, s, clave)


@router.post("/{usuario_id}/reactivar", response_model=UsuarioOut)
def reactivar_interno(
    usuario_id: uuid.UUID,
    datos: MotivoUsuarioIn,
    p: PrincipalDesactivarDep,
    s: SesionSinTransaccion,
    clave: ClaveIdempotencia,
) -> UsuarioOut:
    """Reactiva al usuario con motivo (ACTIVO; Auth le quita el baneo tras el commit)."""
    return _cambiar_estado(usuario_id, None, "lucg", "ACTIVO", datos, p, s, clave)


# --- usuarios de una cuenta -----------------------------------------------------------------------------


@router_cuenta.get("", response_model=list[UsuarioOut])
def listar_de_cuenta(
    cuenta_id: uuid.UUID,
    s: SesionDep,
    p: PrincipalCuentaVerDep,
    estado: EstadoUsuario | None = None,
    rol: str | None = None,
) -> list[UsuarioOut]:
    """Usuarios de la cuenta, con filtros por estado y rol."""
    return servicio.listar(s, p, "cuenta", cuenta_id, estado=estado, rol=rol)


@router_cuenta.post("", response_model=UsuarioOut, status_code=201)
def invitar_de_cuenta(
    cuenta_id: uuid.UUID,
    datos: InvitacionCuentaIn,
    p: PrincipalCuentaInvitarDep,
    s: SesionSinTransaccion,
    clave: ClaveIdempotencia,
) -> UsuarioOut:
    """Invita a un usuario de la cuenta.

    El administrador de la cuenta solo invita operador y consulta en la suya; el primer administrador de
    cada cuenta lo crea LUCG (D-14).
    """
    return _invitar_con_auth_fuera(
        s,
        p,
        datos.correo,
        datos.nombre,
        lambda t, post, auth_id: servicio.invitar_de_cuenta(t, p, clave, cuenta_id, datos, post, auth_id),
    )


@router_cuenta.post("/{usuario_id}/desactivar", response_model=UsuarioOut)
def desactivar_de_cuenta(
    cuenta_id: uuid.UUID,
    usuario_id: uuid.UUID,
    datos: MotivoUsuarioIn,
    p: PrincipalCuentaDesactivarDep,
    s: SesionSinTransaccion,
    clave: ClaveIdempotencia,
) -> UsuarioOut:
    """Desactiva a un usuario de la cuenta con motivo."""
    return _cambiar_estado(usuario_id, cuenta_id, "cuenta", "INACTIVO", datos, p, s, clave)


@router_cuenta.post("/{usuario_id}/reactivar", response_model=UsuarioOut)
def reactivar_de_cuenta(
    cuenta_id: uuid.UUID,
    usuario_id: uuid.UUID,
    datos: MotivoUsuarioIn,
    p: PrincipalCuentaDesactivarDep,
    s: SesionSinTransaccion,
    clave: ClaveIdempotencia,
) -> UsuarioOut:
    """Reactiva a un usuario de la cuenta con motivo."""
    return _cambiar_estado(usuario_id, cuenta_id, "cuenta", "ACTIVO", datos, p, s, clave)
