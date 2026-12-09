from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.auth import Principal, principal_actual
from app.core.config import get_settings

# hide_parameters: los errores de SQLAlchemy no llevan `[parameters: ...]` (datos personales) a Sentry.
_engine = create_engine(
    get_settings().database_url,
    pool_pre_ping=True,
    pool_size=3,
    max_overflow=2,
    future=True,
    hide_parameters=True,
)
SessionLocal = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False)


# Contexto del worker y del CLI: interno, sin cuenta ni usuario. Límite de confianza (WR-05 de 2.2): sin
# usuario de sesión, `registrar_evento` acepta el `actor_id` que le pasen siempre que ese usuario exista,
# esté ACTIVO y sus propios roles tengan el permiso del tipo (D-06; los externos, con cuenta ACTIVA y solo
# sobre su cuenta, D-08). Es decir, quien abre este contexto puede registrar a nombre de cualquier usuario
# con permiso: así lo usan `cargos.registrar_reverso_cargo` y el CLI `cerrar-periodo` (CORRECCION a nombre
# del coordinador). Ningún código con este contexto debe tomar `actor_id` de una entrada no confiable
# (archivo importado, cola, payload); si lo necesita, debe fijar el contexto del usuario autenticado
# (`fijar_contexto(s, principal)`, como `cli_custodia sembrar`), y entonces el actor debe ser ese usuario.
CONTEXTO_SISTEMA = ("lucg", None, ["sistema"])


def fijar_contexto(s: Session, principal: Principal | None) -> None:
    """Fija el contexto RLS de la transacción en curso: el del principal (con su usuario_id, D-01) o, sin
    principal, el de sistema (sin usuario)."""
    if principal is None:
        (tipo, org, roles), usuario = CONTEXTO_SISTEMA, None
    else:
        tipo, org, roles, usuario = principal.org_tipo, principal.org_id, principal.roles, principal.user_id
    s.execute(
        text("select app.set_contexto(:t, cast(:o as uuid), :r, cast(:u as uuid))"),
        {"t": tipo, "o": org, "r": list(roles), "u": usuario},
    )


def conexion_caida(e: BaseException) -> bool:
    """Fallo pasajero de la base: caída (OperationalError) o conexión invalidada."""
    if isinstance(e, OperationalError):
        return True
    return isinstance(e, DBAPIError) and e.connection_invalidated


def sesion_con_contexto(principal: Principal) -> Iterator[Session]:
    """Abre una transacción y fija el contexto de RLS (app.set_contexto) para el usuario autenticado."""
    with SessionLocal() as s, s.begin():
        fijar_contexto(s, principal)
        yield s


def sesion_dep(p: Annotated[Principal, Depends(principal_actual)]) -> Iterator[Session]:
    """Dependencia FastAPI: sesión con el contexto de RLS del usuario autenticado."""
    yield from sesion_con_contexto(p)


# scope="function": el commit (salida del `with s.begin()`) corre al volver la ruta, ANTES de enviar la
# respuesta. Con el scope por defecto ("request") FastAPI lo corre después de enviarla y un commit
# fallido llegaría como 200 (p. ej. `aceptado` en /prueba-campo/eventos y la PWA borraría la cola).
SesionDep = Annotated[Session, Depends(sesion_dep, scope="function")]


def ping() -> str | None:
    """Consulta real a la base: devuelve el rol de conexión, o None si no responde."""
    try:
        with _engine.connect() as c:
            return c.execute(text("select current_user")).scalar()
    except SQLAlchemyError:
        return None
