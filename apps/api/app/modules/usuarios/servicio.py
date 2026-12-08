"""Usuarios: invitar, cambiar roles, desactivar y reactivar (fase 2.1; D-02, D-03, D-06, D-13 a D-17).

Los servicios no hacen commit: el router abre la transacción y, DESPUÉS de ella, ejecuta las acciones de Auth
que el servicio dejó en `posteriores` (desbanear, mandar `/recover`, banear). Una repetición con la misma
`Idempotency-Key` devuelve lo guardado y no repite ninguna acción de Auth.

Nada de lo que se guarda o devuelve lleva el correo: ni la respuesta, ni la auditoría, ni
`app.idempotencia.respuesta` (T-2.1-46). El correo solo viaja a Auth y se busca con `app.id_auth_por_correo`.
Nunca se borra un usuario (D-15): la baja es el estado INACTIVO y el baneo en Auth.

Un usuario nunca queda sin roles (el esquema exige al menos uno): un interno sin roles recibiría 403 en
toda la API (plan 03).

Invitar a alguien nuevo en Auth va en dos transacciones (WR-08): la primera valida todo y, justo antes de
crear el usuario de Auth, sale con `InvitacionAuthPendiente` (se revierte: no escribe ni deja bloqueos); el
router llama a Auth sin transacción ni conexión retenida y la segunda transacción repite las validaciones con
el id ya creado y escribe la fila. Si la segunda falla, `deshacer_alta_huerfana` borra ese usuario de Auth
siempre que no tenga fila. Las dos transacciones y la compensación toman el mismo candado por correo
(`hashtext`; el correo no se guarda ni se registra): dos invitaciones simultáneas del mismo correo
no se pisan.
"""

import uuid
from collections.abc import Callable, Mapping
from typing import Any, Literal

import sentry_sdk
from fastapi import HTTPException, status
from sqlalchemy import RowMapping, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import auth_admin
from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.idempotency import ejecutar_idempotente
from app.core.permisos import permisos_de
from app.modules.cuentas.errores import CuentaNoEncontrada
from app.modules.usuarios.errores import (
    FichaRepartidorNoEncontrada,
    FichaRepartidorOcupada,
    FichaRepartidorRequerida,
    FichaSinRolRepartidor,
    RolFueraDeAmbito,
    RolNoPermitido,
    UltimoSuperadministrador,
    UsuarioNoEncontrado,
    UsuarioNoInvitable,
    UsuarioYaActivo,
    UsuarioYaInactivo,
)
from app.modules.usuarios.esquemas import (
    EstadoUsuario,
    InvitacionCuentaIn,
    InvitacionInternaIn,
    MotivoUsuarioIn,
    RolesUsuarioIn,
    UsuarioOut,
)

OBJETO_USUARIO = "usuario"
SUPERIORES = frozenset({"superadministrador", "coordinador"})
SUPERADMINISTRADOR = "superadministrador"
REPARTIDOR = "repartidor"
#: Roles que el administrador de una cuenta externa puede dar y administrar (D-14; la RLS de 0011 lo repite).
ROLES_DE_CUENTA_GESTIONABLES = frozenset({"operador", "consulta"})

OrgTipo = Literal["lucg", "cuenta"]
#: Acciones de Auth que corren tras el commit; el router las ejecuta en orden.
Posteriores = list[Callable[[], None]]

_COLUMNAS = "u.id, u.nombre, u.org_tipo, u.cuenta_id, u.roles, u.estado, r.id as repartidor_id"
_DESDE = "from app.usuarios u left join app.repartidores r on r.usuario_id = u.id"
_POR_ID = text(f"select {_COLUMNAS} {_DESDE} where u.id = :id")
_BLOQUEAR = text(f"select {_COLUMNAS} {_DESDE} where u.id = :id for update of u")
_LISTAR = text(
    f"select {_COLUMNAS} {_DESDE}"  # noqa: S608
    " where u.org_tipo = :org and u.cuenta_id is not distinct from :cuenta"
    " and (cast(:estado as text) is null or u.estado = :estado)"
    " and (cast(:rol as text) is null or cast(:rol as text) = any(u.roles))"
    " order by u.nombre, u.id"
)
_ID_POR_CORREO = text("select app.id_auth_por_correo(:correo)")
_ROLES_DEL_AMBITO = text(
    "select count(*) from app.roles where codigo = any(:roles) and activo and ambito = :ambito"
)
_EXISTE_CUENTA = text("select 1 from app.cuentas where id = :id")
_FICHA = text("select id, usuario_id from app.repartidores where id = :id for update")
_LIGAR_FICHA = text("update app.repartidores set usuario_id = :u where id = :id")
_TIENE_FICHA = text("select 1 from app.repartidores where usuario_id = :u")
_DESLIGAR_FICHA = text("update app.repartidores set usuario_id = null where usuario_id = :u returning id")
_SUPERADMINISTRADORES = text(
    "select id from app.usuarios where org_tipo = 'lucg' and estado = 'ACTIVO'"
    " and :rol = any(roles) for update"
)
_INSERTAR = text(
    "insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles, estado)"
    " values (:id, :org, :cuenta, :nombre, :roles, 'ACTIVO')"
)
_ACTUALIZAR_ROLES = text("update app.usuarios set roles = :roles, estado = :estado where id = :id")
_CAMBIAR_ESTADO = text("update app.usuarios set estado = :estado where id = :id")
_CANDADO_CORREO = text("select pg_advisory_xact_lock(hashtext('usuarios.invitar:' || lower(:correo)))")
_TIENE_FILA = text("select 1 from app.usuario_sesion(:id)")


class InvitacionAuthPendiente(Exception):
    """Señal interna (WR-08): todo validado; falta crear el usuario en Auth fuera de la transacción."""


def _sin_fallar(accion: Callable[[], None], verbo: str) -> Callable[[], None]:
    """La baja o el alta ya valen por D-01: si Auth no responde se avisa a Sentry sin datos y se sigue."""

    def _ejecutar() -> None:
        try:
            accion()
        except Exception as e:
            sentry_sdk.capture_message(f"usuarios: no se pudo {verbo} ({type(e).__name__})", level="warning")

    return _ejecutar


def _salida(f: RowMapping) -> UsuarioOut:
    return UsuarioOut(
        id=f["id"],
        nombre=f["nombre"],
        org_tipo=f["org_tipo"],
        cuenta_id=f["cuenta_id"],
        roles=list(f["roles"]),
        estado=f["estado"],
        repartidor_id=f["repartidor_id"],
    )


def _leer(s: Session, usuario_id: uuid.UUID) -> UsuarioOut:
    return _salida(s.execute(_POR_ID, {"id": usuario_id}).mappings().one())


def _sin_repetidos(roles: list[str]) -> list[str]:
    return list(dict.fromkeys(roles))


def _exigir_superior(p: Principal, roles: set[str] | frozenset[str]) -> None:
    """Solo `usuarios.invitar_superior` toca los roles superadministrador y coordinador (D-16, T-2.1-49)."""
    if roles & SUPERIORES and "usuarios.invitar_superior" not in permisos_de(p.roles):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sin permiso")


def _validar_ambito(s: Session, roles: list[str], org_tipo: OrgTipo) -> None:
    """Todos los roles existen, están activos y son del ámbito del usuario (D-02)."""
    ambito = "lucg" if org_tipo == "lucg" else "cuenta"
    if s.execute(_ROLES_DEL_AMBITO, {"roles": roles, "ambito": ambito}).scalar_one() != len(roles):
        raise RolFueraDeAmbito()


def _exigir_cuenta(s: Session, org_tipo: OrgTipo, cuenta_id: uuid.UUID | None) -> None:
    if org_tipo == "cuenta" and s.execute(_EXISTE_CUENTA, {"id": cuenta_id}).first() is None:
        raise CuentaNoEncontrada()


def _exigir_otro_superadministrador(s: Session, usuario_id: uuid.UUID) -> None:
    """Bloquea a los superadministradores activos y exige que quede alguno distinto de `usuario_id`."""
    activos = set(s.execute(_SUPERADMINISTRADORES, {"rol": SUPERADMINISTRADOR}).scalars())
    if not activos - {usuario_id}:
        raise UltimoSuperadministrador()


def _es_superadministrador_activo(f: RowMapping) -> bool:
    return f["org_tipo"] == "lucg" and f["estado"] == "ACTIVO" and SUPERADMINISTRADOR in f["roles"]


def _ficha_para(
    s: Session, roles: list[str], repartidor_id: uuid.UUID | None, usuario_id: uuid.UUID | None
) -> bool:
    """Valida la ficha de repartidor de D-17; devuelve si hay que ligarla.

    Con rol repartidor y sin ficha ya ligada al usuario, la ficha es obligatoria, existente y libre (o ya
    suya). Sin el rol, no se acepta ficha.
    """
    if REPARTIDOR not in roles:
        if repartidor_id is not None:
            raise FichaSinRolRepartidor()
        return False
    if repartidor_id is None:
        if usuario_id is not None and s.execute(_TIENE_FICHA, {"u": usuario_id}).first() is not None:
            return False
        raise FichaRepartidorRequerida()
    ficha = s.execute(_FICHA, {"id": repartidor_id}).mappings().first()
    if ficha is None:
        raise FichaRepartidorNoEncontrada()
    if ficha["usuario_id"] is not None and ficha["usuario_id"] != usuario_id:
        raise FichaRepartidorOcupada()
    return True


def _desligar_si_deja_de_ser_repartidor(s: Session, roles: list[str], usuario_id: uuid.UUID) -> bool:
    """Sin el rol repartidor la ficha vuelve a quedar libre para ligarla a otro (D-17, WR-06).

    Devuelve si había una ficha ligada; la auditoría lo registra como `ficha_desligada`.
    """
    if REPARTIDOR in roles:
        return False
    return s.execute(_DESLIGAR_FICHA, {"u": usuario_id}).first() is not None


def _datos_auditoria(f: Mapping[Any, Any]) -> dict[str, Any]:
    """Estado del usuario para la auditoría: roles, estado y organización; nunca nombre ni correo."""
    cuenta = f["cuenta_id"]
    return {
        "org_tipo": f["org_tipo"],
        "cuenta_id": None if cuenta is None else str(cuenta),
        "roles": list(f["roles"]),
        "estado": f["estado"],
    }


def _bloquear(
    s: Session, usuario_id: uuid.UUID, org_tipo: OrgTipo, cuenta_id: uuid.UUID | None
) -> RowMapping:
    """Fila del usuario bloqueada, solo si es del ámbito pedido; si no, 404 (no se revela otro ámbito)."""
    f = s.execute(_BLOQUEAR, {"id": usuario_id}).mappings().first()
    if f is None or f["org_tipo"] != org_tipo or f["cuenta_id"] != cuenta_id:
        raise UsuarioNoEncontrado()
    return f


def _es_de_cuenta(p: Principal) -> bool:
    return p.org_tipo == "cuenta"


def _exigir_cuenta_propia(p: Principal, cuenta_id: uuid.UUID | None) -> None:
    """El administrador de una cuenta externa solo actúa sobre la suya (D-14, T-2.1-57)."""
    if _es_de_cuenta(p) and (cuenta_id is None or str(cuenta_id) != p.org_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sin permiso")


def _exigir_roles_gestionables(roles: set[str] | frozenset[str]) -> None:
    """Roles de entrada del administrador externo: solo operador y consulta (T-2.1-56)."""
    if not roles <= ROLES_DE_CUENTA_GESTIONABLES:
        raise RolNoPermitido()


def _exigir_gestionable(s: Session, usuario_id: uuid.UUID, cuenta_id: uuid.UUID | None) -> None:
    """El usuario objetivo de un administrador externo: de su cuenta y solo operador o consulta.

    Otra cuenta o un usuario interno es invisible para la RLS: 404 sin revelar su existencia (T-2.1-58). Un
    administrador de la misma cuenta se ve, pero no se administra: 403.
    """
    f = s.execute(_POR_ID, {"id": usuario_id}).mappings().first()
    if f is None or f["org_tipo"] != "cuenta" or f["cuenta_id"] != cuenta_id:
        raise UsuarioNoEncontrado()
    if not set(f["roles"]) <= ROLES_DE_CUENTA_GESTIONABLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sin permiso")


def _ambito_idempotencia(p: Principal) -> str:
    return f"usuarios:{p.org_id or 'lucg'}"


# --- invitar --------------------------------------------------------------------------------------------


def _insertar_existente(
    s: Session,
    p: Principal,
    usuario_id: uuid.UUID,
    org_tipo: OrgTipo,
    cuenta_id: uuid.UUID | None,
    nombre: str,
    roles: list[str],
) -> None:
    """Fila para alguien que ya existe en Auth y no tenía fila visible.

    Con el administrador de una cuenta, la RLS le oculta las filas de otras organizaciones (y las de los
    administradores): si ya había una, el insert choca con la llave primaria y se responde el 409 genérico de
    D-06, sin revelar de quién es el correo.
    """
    datos = {"id": usuario_id, "org": org_tipo, "cuenta": cuenta_id, "nombre": nombre, "roles": roles}
    if not _es_de_cuenta(p):
        s.execute(_INSERTAR, datos)
        return
    try:
        with s.begin_nested():
            s.execute(_INSERTAR, datos)
    except IntegrityError:
        raise UsuarioNoInvitable() from None


def _invitar(
    s: Session,
    p: Principal,
    *,
    org_tipo: OrgTipo,
    cuenta_id: uuid.UUID | None,
    nombre: str,
    correo: str,
    roles: list[str],
    repartidor_id: uuid.UUID | None,
    posteriores: Posteriores,
    auth_nuevo: uuid.UUID | None,
) -> dict[str, Any]:
    _exigir_cuenta_propia(p, cuenta_id)
    if _es_de_cuenta(p):
        _exigir_roles_gestionables(set(roles))
    _validar_ambito(s, roles, org_tipo)
    _exigir_superior(p, set(roles))
    _exigir_cuenta(s, org_tipo, cuenta_id)

    s.execute(_CANDADO_CORREO, {"correo": correo})
    existente = s.execute(_ID_POR_CORREO, {"correo": correo}).scalar_one_or_none()
    # El usuario de Auth que esta misma petición creó entre las dos transacciones cuenta como nuevo.
    nuevo_en_auth = existente is None or existente == auth_nuevo
    fila = None if existente is None else s.execute(_BLOQUEAR, {"id": existente}).mappings().first()
    if fila is not None and (fila["org_tipo"] != org_tipo or fila["cuenta_id"] != cuenta_id):
        raise UsuarioNoInvitable()  # D-06: sin revelar a qué organización pertenece

    ligar = _ficha_para(s, roles, repartidor_id, existente)
    if fila is not None:
        # Reinvitar cambia los roles de alguien que ya existe: aplican las reglas de D-16 a lo que tenía.
        _exigir_superior(p, set(fila["roles"]))
        if _es_superadministrador_activo(fila) and SUPERADMINISTRADOR not in roles:
            _exigir_otro_superadministrador(s, fila["id"])
    desligada = False
    if nuevo_en_auth:
        if auth_nuevo is None:
            raise InvitacionAuthPendiente()
        usuario_id = auth_nuevo
        s.execute(
            _INSERTAR,
            {"id": usuario_id, "org": org_tipo, "cuenta": cuenta_id, "nombre": nombre, "roles": roles},
        )
    else:
        assert existente is not None
        usuario_id = existente
        if fila is None:  # existe en Auth sin fila: no tenía acceso (D-01)
            _insertar_existente(s, p, usuario_id, org_tipo, cuenta_id, nombre, roles)
        else:
            s.execute(_ACTUALIZAR_ROLES, {"id": usuario_id, "roles": roles, "estado": "ACTIVO"})
        desligada = _desligar_si_deja_de_ser_repartidor(s, roles, usuario_id)
        # Una persona dada de baja y reinvitada vuelve a entrar: primero se quita el baneo y luego se le
        # manda el enlace para fijar su clave.
        posteriores.append(_sin_fallar(lambda: auth_admin.desbanear(usuario_id), "desbanear"))
        posteriores.append(lambda: auth_admin.recuperar(correo))
    if ligar:
        s.execute(_LIGAR_FICHA, {"u": usuario_id, "id": repartidor_id})

    salida = _leer(s, usuario_id)
    auditar(
        s,
        actor_id=uuid.UUID(p.user_id),
        accion="USUARIO_INVITADO",
        objeto=OBJETO_USUARIO,
        objeto_id=usuario_id,
        antes=None if fila is None else _datos_auditoria(fila),
        despues={
            **_datos_auditoria(salida.model_dump()),
            "reinvitado": not nuevo_en_auth,
            **({"ficha_desligada": True} if desligada else {}),
        },
        motivo=None,
    )
    return salida.model_dump(mode="json")


def crear_en_auth(correo: str, nombre: str) -> uuid.UUID:
    """Crea el usuario de Auth y le manda la invitación; se llama sin transacción abierta (WR-08)."""
    try:
        return auth_admin.invitar(correo, nombre)
    except auth_admin.UsuarioYaConfirmado:
        raise UsuarioNoInvitable() from None


def deshacer_alta_huerfana(s: Session, usuario_id: uuid.UUID, correo: str) -> None:
    """Compensación de WR-08: borra de Auth el usuario recién creado si no quedó con fila en `app.usuarios`.

    Va en una transacción propia con el candado del correo: si otra invitación simultánea del mismo correo ya
    lo dejó con fila, no se toca. Un fallo de Auth solo se avisa a Sentry sin datos; la reinvitación sigue
    pudiendo recuperar a la persona (existe en Auth sin fila).
    """
    s.execute(_CANDADO_CORREO, {"correo": correo})
    if s.execute(_TIENE_FILA, {"id": usuario_id}).first() is None:
        _sin_fallar(lambda: auth_admin.eliminar(usuario_id), "deshacer el alta en Auth")()


def invitar_interno(
    s: Session,
    p: Principal,
    clave: str,
    datos: InvitacionInternaIn,
    posteriores: Posteriores,
    auth_nuevo: uuid.UUID | None = None,
) -> UsuarioOut:
    """Invita a un usuario interno de LUCG (D-13); con rol repartidor lo liga a su ficha (D-17)."""
    roles = _sin_repetidos(datos.roles)
    respuesta = ejecutar_idempotente(
        s,
        ambito=_ambito_idempotencia(p),
        clave=clave,
        cuerpo={"op": "invitar", "org": "lucg", **datos.model_dump(mode="json")},
        ejecutar=lambda: _invitar(
            s,
            p,
            org_tipo="lucg",
            cuenta_id=None,
            nombre=datos.nombre,
            correo=datos.correo,
            roles=roles,
            repartidor_id=datos.repartidor_id,
            posteriores=posteriores,
            auth_nuevo=auth_nuevo,
        ),
    )
    return UsuarioOut.model_validate(respuesta)


def invitar_de_cuenta(
    s: Session,
    p: Principal,
    clave: str,
    cuenta_id: uuid.UUID,
    datos: InvitacionCuentaIn,
    posteriores: Posteriores,
    auth_nuevo: uuid.UUID | None = None,
) -> UsuarioOut:
    """Invita a un usuario de una cuenta externa (el primer administrador lo crea LUCG, D-14)."""
    respuesta = ejecutar_idempotente(
        s,
        ambito=_ambito_idempotencia(p),
        clave=clave,
        cuerpo={
            "op": "invitar",
            "org": "cuenta",
            "cuenta_id": str(cuenta_id),
            **datos.model_dump(mode="json"),
        },
        ejecutar=lambda: _invitar(
            s,
            p,
            org_tipo="cuenta",
            cuenta_id=cuenta_id,
            nombre=datos.nombre,
            correo=datos.correo,
            roles=_sin_repetidos(datos.roles),
            repartidor_id=None,
            posteriores=posteriores,
            auth_nuevo=auth_nuevo,
        ),
    )
    return UsuarioOut.model_validate(respuesta)


# --- roles ----------------------------------------------------------------------------------------------


def _cambiar_roles(s: Session, p: Principal, usuario_id: uuid.UUID, datos: RolesUsuarioIn) -> dict[str, Any]:
    roles = _sin_repetidos(datos.roles)
    fila = _bloquear(s, usuario_id, "lucg", None)
    _exigir_superior(p, set(roles) | set(fila["roles"]))
    _validar_ambito(s, roles, "lucg")
    ligar = _ficha_para(s, roles, datos.repartidor_id, usuario_id)
    if _es_superadministrador_activo(fila) and SUPERADMINISTRADOR not in roles:
        _exigir_otro_superadministrador(s, usuario_id)
    s.execute(_ACTUALIZAR_ROLES, {"id": usuario_id, "roles": roles, "estado": fila["estado"]})
    if ligar:
        s.execute(_LIGAR_FICHA, {"u": usuario_id, "id": datos.repartidor_id})
    desligada = _desligar_si_deja_de_ser_repartidor(s, roles, usuario_id)
    salida = _leer(s, usuario_id)
    auditar(
        s,
        actor_id=uuid.UUID(p.user_id),
        accion="USUARIO_ROLES_CAMBIADOS",
        objeto=OBJETO_USUARIO,
        objeto_id=usuario_id,
        antes=_datos_auditoria(fila),
        despues={**_datos_auditoria(salida.model_dump()), **({"ficha_desligada": True} if desligada else {})},
        motivo=None,
    )
    return salida.model_dump(mode="json")


def cambiar_roles(
    s: Session, p: Principal, clave: str, usuario_id: uuid.UUID, datos: RolesUsuarioIn
) -> UsuarioOut:
    """Cambia los roles de un usuario interno; sus permisos son la unión de los de sus roles (D-03)."""
    respuesta = ejecutar_idempotente(
        s,
        ambito=_ambito_idempotencia(p),
        clave=clave,
        cuerpo={"op": "roles", "usuario_id": str(usuario_id), **datos.model_dump(mode="json")},
        ejecutar=lambda: _cambiar_roles(s, p, usuario_id, datos),
    )
    return UsuarioOut.model_validate(respuesta)


# --- baja y reactivación --------------------------------------------------------------------------------


def _cambiar_estado(
    s: Session,
    p: Principal,
    usuario_id: uuid.UUID,
    org_tipo: OrgTipo,
    cuenta_id: uuid.UUID | None,
    nuevo: EstadoUsuario,
    motivo: str,
    posteriores: Posteriores,
) -> dict[str, Any]:
    _exigir_cuenta_propia(p, cuenta_id)
    if _es_de_cuenta(p):
        _exigir_gestionable(s, usuario_id, cuenta_id)
    fila = _bloquear(s, usuario_id, org_tipo, cuenta_id)
    if fila["estado"] == nuevo:
        raise UsuarioYaActivo() if nuevo == "ACTIVO" else UsuarioYaInactivo()
    _exigir_superior(p, set(fila["roles"]))
    if nuevo == "INACTIVO":
        if _es_superadministrador_activo(fila):
            _exigir_otro_superadministrador(s, usuario_id)
        posteriores.append(_sin_fallar(lambda: auth_admin.banear(usuario_id), "banear"))
    else:
        posteriores.append(_sin_fallar(lambda: auth_admin.desbanear(usuario_id), "desbanear"))
    s.execute(_CAMBIAR_ESTADO, {"id": usuario_id, "estado": nuevo})
    salida = _leer(s, usuario_id)
    auditar(
        s,
        actor_id=uuid.UUID(p.user_id),
        accion="USUARIO_DESACTIVADO" if nuevo == "INACTIVO" else "USUARIO_REACTIVADO",
        objeto=OBJETO_USUARIO,
        objeto_id=usuario_id,
        antes=_datos_auditoria(fila),
        despues=_datos_auditoria(salida.model_dump()),
        motivo=motivo,
    )
    return salida.model_dump(mode="json")


def cambiar_estado(
    s: Session,
    p: Principal,
    clave: str,
    usuario_id: uuid.UUID,
    org_tipo: OrgTipo,
    cuenta_id: uuid.UUID | None,
    nuevo: EstadoUsuario,
    datos: MotivoUsuarioIn,
    posteriores: Posteriores,
) -> UsuarioOut:
    """Desactiva (baneo tras el commit) o reactiva (desbaneo) a un usuario; nunca lo borra."""
    respuesta = ejecutar_idempotente(
        s,
        ambito=_ambito_idempotencia(p),
        clave=clave,
        cuerpo={
            "op": nuevo,
            "usuario_id": str(usuario_id),
            "cuenta_id": None if cuenta_id is None else str(cuenta_id),
            **datos.model_dump(mode="json"),
        },
        ejecutar=lambda: _cambiar_estado(
            s, p, usuario_id, org_tipo, cuenta_id, nuevo, datos.motivo, posteriores
        ),
    )
    return UsuarioOut.model_validate(respuesta)


# --- lectura --------------------------------------------------------------------------------------------


def listar(
    s: Session,
    p: Principal,
    org_tipo: OrgTipo,
    cuenta_id: uuid.UUID | None,
    *,
    estado: EstadoUsuario | None,
    rol: str | None,
) -> list[UsuarioOut]:
    """Usuarios internos (`cuenta_id` nulo) o de una cuenta, con filtros por estado y rol."""
    _exigir_cuenta_propia(p, cuenta_id)
    _exigir_cuenta(s, org_tipo, cuenta_id)
    filas = s.execute(
        _LISTAR, {"org": org_tipo, "cuenta": cuenta_id, "estado": estado, "rol": rol}
    ).mappings()
    return [_salida(f) for f in filas]
