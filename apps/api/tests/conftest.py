import os
import subprocess
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Annotated, Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.orm import Session

from tests.fabricas import (
    CONTEXTO_COORDINADOR,
    crear_cuenta,
    crear_cuenta_imile,
    crear_usuario,
    fijar_contexto,
)

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://lucg_api:lucg_api@127.0.0.1:55322/postgres")
os.environ.setdefault("DATABASE_URL_ADMIN", "postgresql+psycopg://postgres:postgres@127.0.0.1:55322/postgres")
os.environ.setdefault("SUPABASE_URL", "http://127.0.0.1:55321")
os.environ.setdefault("SUPABASE_JWKS_URL", "http://127.0.0.1:55321/auth/v1/.well-known/jwks.json")

RAIZ = Path(__file__).resolve().parents[3]


@pytest.fixture
def client() -> Iterator[TestClient]:
    from app.main import app

    with TestClient(app) as c:  # with: corre el lifespan (pool de procrastinate)
        yield c


@pytest.fixture
def clave_ec() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


@pytest.fixture
def emitir_token(clave_ec: ec.EllipticCurvePrivateKey) -> Callable[..., str]:
    """Fábrica de JWT. Overrides de claims por kwargs; `algoritmo` y `clave` cambian la firma."""
    from app.core.config import get_settings

    iss = f"{str(get_settings().supabase_url).rstrip('/')}/auth/v1"

    def _emitir(*, algoritmo: str = "ES256", clave: Any = None, **overrides: Any) -> str:
        claims: dict[str, Any] = {
            "sub": str(uuid.uuid4()),
            "aud": "authenticated",
            "iss": iss,
            "exp": int(time.time()) + 3600,
            "app_metadata": {"org_tipo": "lucg", "roles": ["superadministrador"]},
        }
        claims.update(overrides)
        return jwt.encode(claims, clave if clave is not None else clave_ec, algorithm=algoritmo)

    return _emitir


@pytest.fixture
def jwks_falso(monkeypatch: pytest.MonkeyPatch, clave_ec: ec.EllipticCurvePrivateKey) -> Callable[..., None]:
    """Sustituye app.core.auth._jwks por un cliente falso (ninguna prueba depende de GoTrue)."""

    def _instalar(clave_publica: Any = None) -> None:
        clave = clave_publica if clave_publica is not None else clave_ec.public_key()
        falso = SimpleNamespace(get_signing_key_from_jwt=lambda _t: SimpleNamespace(key=clave))
        monkeypatch.setattr("app.core.auth._jwks", lambda: falso)

    return _instalar


# Fixtures compartidas por tests/envios y tests/conectores ---------------------------------------


@pytest.fixture(scope="session")
def engine_lucg() -> Iterator[Engine]:
    engine = create_engine(os.environ["DATABASE_URL"])  # rol lucg_api, sin BYPASSRLS
    yield engine
    engine.dispose()


@contextmanager
def _transaccion_externa(engine: Engine) -> Iterator[Connection]:
    """Conexión `lucg_api` con una transacción que siempre se revierte y el contexto de coordinador.

    El contexto va en la transacción externa: un s.rollback() dentro de la prueba no lo deshace.
    """
    with engine.connect() as con:
        trans = con.begin()
        con.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
        try:
            yield con
        finally:
            trans.rollback()


@pytest.fixture
def sesion_lucg(engine_lucg: Engine) -> Iterator[Session]:
    """Sesión `lucg_api` en una transacción externa con savepoint; nada queda en la base."""
    with _transaccion_externa(engine_lucg) as con:
        s = Session(bind=con, join_transaction_mode="create_savepoint")
        try:
            yield s
        finally:
            s.close()


# Datos compartidos por módulo (plan 01.3-09): importar las fixtures IMILE una vez por módulo y no por prueba.
# Un módulo que los usa redefine `sesion_lucg` como `sesion_compartida`: cada prueba corre en un SAVEPOINT de
# la transacción del módulo y lo revierte al terminar (datos, contexto RLS y reglas cambiadas). Un commit de
# la sesión solo libera su propio savepoint; nada queda en la base. No sirve para pruebas que confirman de
# verdad ni para las que abren otra conexión (worker, CLI): no verían los datos.


@pytest.fixture(scope="module")
def conexion_compartida(engine_lucg: Engine) -> Iterator[Connection]:
    """Transacción `lucg_api` abierta todo el módulo; se revierte al final."""
    with _transaccion_externa(engine_lucg) as con:
        yield con


@pytest.fixture
def sesion_compartida(conexion_compartida: Connection) -> Iterator[Session]:
    """`sesion_lucg` sobre los datos del módulo, dentro de un SAVEPOINT que se revierte al terminar."""
    savepoint = conexion_compartida.begin_nested()
    s = Session(bind=conexion_compartida, join_transaction_mode="create_savepoint")
    try:
        yield s
    finally:
        s.close()
        if savepoint.is_active:
            savepoint.rollback()


@pytest.fixture(scope="module")
def storage_compartido() -> Iterator["StorageFalso"]:
    """`storage_falso` para todo el módulo (los datos compartidos se importan antes de cada prueba)."""
    with pytest.MonkeyPatch.context() as mp, _storage_en_memoria(mp) as objetos:
        yield objetos


@pytest.fixture(scope="session")
def engine_admin() -> Iterator[Engine]:
    engine = create_engine(os.environ["DATABASE_URL_ADMIN"])
    yield engine
    engine.dispose()


@pytest.fixture
def conexion(engine_admin: Engine) -> Iterator[Connection]:
    """Conexión `postgres` en una transacción que siempre termina en rollback (pruebas de migraciones).

    `postgres` no es superusuario en Supabase: necesita pertenecer a `lucg_api` para hacer SET ROLE. Los
    módulos que definen su propia `conexion` la sobrescriben.
    """
    with engine_admin.connect() as con:
        trans = con.begin()
        try:
            con.execute(text("grant lucg_api to postgres"))
            yield con
        finally:
            trans.rollback()


@pytest.fixture
def cuenta_imile(sesion_lucg: Session) -> uuid.UUID:
    """Cuenta ALIADO nueva con contrato vigente (plazo de 2 días con corte a fin de día)."""
    return crear_cuenta_imile(sesion_lucg)


@pytest.fixture
def cuenta_confirmada(engine_admin: Engine) -> uuid.UUID:
    """Cuenta ALIADO con contrato vigente, confirmada de verdad (el worker y el CLI abren otra conexión)."""
    with Session(engine_admin) as s:
        cuenta = crear_cuenta_imile(s, "IMILE confirmada")
        s.commit()
    return cuenta


PREFIJO_OBJETO = "/storage/v1/object/"
PREFIJO_FIRMA = "/storage/v1/object/sign/"
PREFIJO_INFO = "/storage/v1/object/info/"
BUCKET_POR_OMISION = "importaciones"


class StorageFalso(dict[tuple[str, str], bytes]):
    """Objetos del Storage en memoria por (bucket, ruta).

    Una clave de solo ruta (texto) es del bucket `importaciones`: así la siguen usando las pruebas de IMILE
    (`storage_falso[ruta]`). Las demás usan `storage_falso[bucket, ruta]`.
    """

    @staticmethod
    def _clave(k: str | tuple[str, str]) -> tuple[str, str]:
        return (BUCKET_POR_OMISION, k) if isinstance(k, str) else k

    def __getitem__(self, k: str | tuple[str, str]) -> bytes:  # type: ignore[override]
        return super().__getitem__(self._clave(k))

    def __setitem__(self, k: str | tuple[str, str], v: bytes) -> None:  # type: ignore[override]
        super().__setitem__(self._clave(k), v)

    def __contains__(self, k: object) -> bool:
        return super().__contains__(self._clave(k) if isinstance(k, str | tuple) else k)

    def get(self, k: str | tuple[str, str], default: bytes | None = None) -> bytes | None:  # type: ignore[override]
        return super().get(self._clave(k), default)


@contextmanager
def _storage_en_memoria(monkeypatch: pytest.MonkeyPatch) -> Iterator[StorageFalso]:
    """Storage en memoria: POST guarda el archivo por (bucket, ruta), GET lo devuelve (o 400 not_found), GET a
    `object/info/...` devuelve sus metadatos y POST a `object/sign/...` responde una URL firmada
    falsa y determinista."""
    from app.core import storage
    from app.core.config import get_settings

    objetos = StorageFalso()

    def responder(r: httpx.Request) -> httpx.Response:
        if r.url.path.startswith(PREFIJO_FIRMA):
            objeto = r.url.path.removeprefix(PREFIJO_FIRMA)
            return httpx.Response(200, json={"signedURL": f"/object/sign/{objeto}?token=firma-falsa"})
        if r.url.path.startswith(PREFIJO_INFO):
            bucket, _, ruta = r.url.path.removeprefix(PREFIJO_INFO).partition("/")
            if (bucket, ruta) in objetos:
                return httpx.Response(200, json={"name": ruta, "size": len(objetos[bucket, ruta])})
            return httpx.Response(400, json={"statusCode": "404", "error": "not_found"})
        bucket, _, ruta = r.url.path.removeprefix(PREFIJO_OBJETO).partition("/")
        if r.method == "POST":
            # Cuerpo multipart: basta con extraer el contenido del único campo `file`.
            cuerpo = r.read()
            frontera = r.headers["content-type"].split("boundary=")[1].encode()
            parte = cuerpo.split(b"--" + frontera)[1]
            objetos[bucket, ruta] = parte.split(b"\r\n\r\n", 1)[1].removesuffix(b"\r\n")
            return httpx.Response(200, json={"Key": f"{bucket}/{ruta}"})
        if (bucket, ruta) in objetos:
            return httpx.Response(200, content=objetos[bucket, ruta])
        return httpx.Response(400, json={"statusCode": "404", "error": "not_found"})

    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "clave-falsa-de-prueba")
    get_settings.cache_clear()
    monkeypatch.setattr(storage, "_cliente", httpx.Client(transport=httpx.MockTransport(responder)))
    try:
        yield objetos
    finally:
        get_settings.cache_clear()


@pytest.fixture
def storage_falso(monkeypatch: pytest.MonkeyPatch) -> Iterator[StorageFalso]:
    """Storage en memoria para una prueba (ver `_storage_en_memoria`)."""
    with _storage_en_memoria(monkeypatch) as objetos:
        yield objetos


@pytest.fixture
def correo_memoria(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """`CORREO_PROVEEDOR=memoria` con un `TransporteMemoria` nuevo: `.enviados` lista (clave, mensaje)."""
    from app.core import correo
    from app.core.config import get_settings

    transporte = correo.TransporteMemoria()
    monkeypatch.setenv("CORREO_PROVEEDOR", "memoria")
    get_settings.cache_clear()
    monkeypatch.setattr(correo, "_memoria", transporte)
    try:
        yield transporte
    finally:
        get_settings.cache_clear()


URL_CLAVE_PRUEBA = "https://consola.lucg.test/clave"
PREFIJO_AUTH = "/auth/v1/"


class GoTrueFalso:
    """Simulador de la Admin API de GoTrue (invite, recover y admin/users): guarda cada petición.

    `forzar` hace fallar invite y recover con `email_address_not_authorized`, `email_exists` (solo invite),
    `red` (error de conexión) o `servidor` (500); `fallar_baneo` hace fallar `PUT admin/users/{id}`.
    `al_invitar` (si está) se llama en cada `invite`, antes de responder.
    """

    def __init__(self) -> None:
        self.peticiones: list[dict[str, Any]] = []
        self.forzar: str | None = None
        self.fallar_baneo = False
        self.ids: dict[str, uuid.UUID] = {}  # correo -> id de Auth
        self.al_invitar: Callable[[], None] | None = None

    def de(self, ruta: str) -> list[dict[str, Any]]:
        """Las peticiones guardadas a una ruta (por ejemplo `invite` o `recover`)."""
        return [p for p in self.peticiones if p["ruta"] == ruta]

    def baneos(self) -> list[tuple[str, str]]:
        """(id, ban_duration) de cada `PUT admin/users/{id}`."""
        return [
            (p["ruta"].rsplit("/", 1)[-1], p["cuerpo"]["ban_duration"])
            for p in self.peticiones
            if p["metodo"] == "PUT"
        ]

    def eliminados(self) -> list[str]:
        """Ids de cada `DELETE admin/users/{id}`."""
        return [p["ruta"].rsplit("/", 1)[-1] for p in self.peticiones if p["metodo"] == "DELETE"]

    def responder(self, r: httpx.Request) -> httpx.Response:
        import json as _json

        ruta = r.url.path.removeprefix(PREFIJO_AUTH)
        cuerpo = _json.loads(r.content) if r.content else {}
        self.peticiones.append(
            {
                "metodo": r.method,
                "ruta": ruta,
                "params": dict(r.url.params),
                "cuerpo": cuerpo,
                "cabeceras": dict(r.headers),
            }
        )
        if ruta == "invite" or ruta == "recover":
            if self.forzar == "red":
                raise httpx.ConnectError("sin conexion")
            if self.forzar == "servidor":
                return httpx.Response(500, json={"msg": "fallo " + cuerpo["email"]})
            if self.forzar == "email_address_not_authorized":
                return httpx.Response(
                    400, json={"error_code": "email_address_not_authorized", "msg": "no a " + cuerpo["email"]}
                )
            if self.forzar == "email_exists" and ruta == "invite":
                return httpx.Response(422, json={"error_code": "email_exists", "msg": "ya existe"})
            if ruta == "invite":
                if self.al_invitar is not None:
                    self.al_invitar()
                identidad = self.ids.setdefault(cuerpo["email"], uuid.uuid4())
                return httpx.Response(200, json={"id": str(identidad), "email": cuerpo["email"]})
            return httpx.Response(200, json={})
        if ruta.startswith("admin/users/") and r.method == "PUT":
            if self.fallar_baneo:
                return httpx.Response(500, json={"msg": "fallo"})
            return httpx.Response(200, json={"id": ruta.rsplit("/", 1)[-1]})
        if ruta.startswith("admin/users/") and r.method == "DELETE":
            return httpx.Response(200, json={})
        return httpx.Response(404, json={"msg": "ruta desconocida"})


@pytest.fixture
def gotrue_falso(monkeypatch: pytest.MonkeyPatch) -> Iterator[GoTrueFalso]:
    """GoTrue simulado con la clave de servicio y la URL de /clave falsas puestas en Settings."""
    from app.core import auth_admin
    from app.core.config import get_settings

    falso = GoTrueFalso()
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "clave-falsa-de-prueba")
    monkeypatch.setenv("URL_CLAVE", URL_CLAVE_PRUEBA)
    get_settings.cache_clear()
    monkeypatch.setattr(auth_admin, "_cliente", httpx.Client(transport=httpx.MockTransport(falso.responder)))
    try:
        yield falso
    finally:
        get_settings.cache_clear()


@pytest.fixture
def clave_servicio(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Clave de servicio del Supabase local (o de SUPABASE_SERVICE_KEY) puesta en el entorno de Settings."""
    from app.core.config import get_settings

    clave = os.environ.get("SUPABASE_SERVICE_KEY", "")
    if not clave:
        salida = subprocess.run(
            ["supabase", "status", "-o", "env"],  # noqa: S607
            cwd=RAIZ,
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        valores = {k: v.strip('"') for k, _, v in (ln.partition("=") for ln in salida.splitlines())}
        clave = valores.get("SERVICE_ROLE_KEY") or valores.get("SECRET_KEY") or ""
    if not clave:
        pytest.fail("No hay SUPABASE_SERVICE_KEY ni `supabase status` disponible: levanta Supabase local.")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", clave)
    get_settings.cache_clear()
    yield clave
    get_settings.cache_clear()


# Lectura por HTTP (plan 01.3-06: /seguimiento y /calidad) ----------------------------------------


@pytest.fixture
def api_lectura(
    client: TestClient, sesion_lucg: Session, jwks_falso: Callable[..., None]
) -> Iterator[TestClient]:
    """Cliente con JWKS falso cuyos endpoints usan `sesion_lucg` con el contexto de RLS del token.

    El cargador de usuarios lee `app.usuario_sesion` con la misma sesión (transacción revertida), así que
    los usuarios que crean las pruebas con `crear_usuario` en `sesion_lucg` existen para la API (D-01).
    """
    from fastapi import Depends

    from app.core.auth import Principal, cargador_usuarios, principal_actual
    from app.core.db import sesion_dep
    from app.core.usuario_sesion import FilaUsuario
    from app.main import app

    jwks_falso()

    def _cargar(sub: uuid.UUID) -> FilaUsuario | None:
        consulta = text("select * from app.usuario_sesion(:u)")
        fila = sesion_lucg.execute(consulta, {"u": sub}).mappings().first()
        return None if fila is None else FilaUsuario(**fila)

    def _sesion(p: Annotated[Principal, Depends(principal_actual)]) -> Iterator[Session]:
        fijar_contexto(
            sesion_lucg,
            p.org_tipo,
            uuid.UUID(p.org_id) if p.org_id else None,
            p.roles,
            uuid.UUID(p.user_id),
        )
        try:
            yield sesion_lucg
        finally:
            fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    app.dependency_overrides[sesion_dep] = _sesion
    app.dependency_overrides[cargador_usuarios] = lambda: _cargar
    try:
        yield client
    finally:
        app.dependency_overrides.pop(sesion_dep, None)
        app.dependency_overrides.pop(cargador_usuarios, None)


@pytest.fixture
def cabeceras_lectura(
    emitir_token: Callable[..., str], sesion_lucg: Session
) -> Callable[..., dict[str, str]]:
    """Fábrica de cabeceras con solo `Authorization` (roles por defecto: coordinador).

    Crea la fila de app.usuarios en `sesion_lucg` y emite el token con ese `sub`. Con `org_tipo='cuenta'` y
    sin `org_id` crea una cuenta nueva.
    """

    def _cabeceras(
        roles: list[str] | None = None, org_tipo: str = "lucg", org_id: uuid.UUID | None = None
    ) -> dict[str, str]:
        if org_tipo == "cuenta" and org_id is None:
            org_id = crear_cuenta(sesion_lucg)
        usuario = crear_usuario(sesion_lucg, roles or ["coordinador"], org_tipo=org_tipo, cuenta_id=org_id)
        return {"Authorization": f"Bearer {emitir_token(sub=str(usuario))}"}

    return _cabeceras


@pytest.fixture
def usuario_confirmado(engine_admin: Engine) -> Iterator[Callable[..., uuid.UUID]]:
    """Fábrica de usuarios confirmados de verdad (commit), para pruebas con `client` y el cargador real.

    `estado_cuenta` solo aplica a usuarios de cuenta. Al terminar borra lo que creó.
    """
    usuarios: list[uuid.UUID] = []
    cuentas: list[uuid.UUID] = []

    def _crear(
        roles: list[str] | None = None,
        *,
        org_tipo: str = "lucg",
        estado: str = "ACTIVO",
        estado_cuenta: str = "ACTIVA",
    ) -> uuid.UUID:
        with Session(engine_admin) as s:
            cuenta = None
            if org_tipo == "cuenta":
                cuenta = crear_cuenta(s)
                baja = text("update app.cuentas set estado = :e where id = :i")
                s.execute(baja, {"e": estado_cuenta, "i": cuenta})
                cuentas.append(cuenta)
            usuario = crear_usuario(
                s, roles or ["coordinador"], org_tipo=org_tipo, cuenta_id=cuenta, estado=estado
            )
            s.commit()
        usuarios.append(usuario)
        return usuario

    yield _crear
    with Session(engine_admin) as s:
        for u in usuarios:
            s.execute(text("delete from app.usuarios where id = :i"), {"i": u})
        for c in cuentas:
            s.execute(text("delete from app.cuentas where id = :i"), {"i": c})
        s.commit()


# --- cierre de mes sin bloqueos ------------------------------------------------------------------------

MOTIVO_SIN_BLOQUEOS = "Prueba: DA resuelto para cerrar el mes"


def _despejar_bloqueos_cierre(s: Session) -> None:
    """Quita los bloqueos de D-09 de TODAS las cuentas visibles, dentro de la transacción de la prueba.

    El cierre es global y la base local guarda cuentas confirmadas por otras pruebas (worker, CLI) con DA
    sin confirmar o importaciones a medias. Aquí, solo en el savepoint de la prueba (se revierte): cada DA con
    entregas sin equivalencia confirmada queda NO_LIQUIDABLE y cada importación en curso, FALLIDA. Las
    equivalencias ya confirmadas no cambian.
    """
    s.execute(
        text(
            "insert into app.equivalencias_repartidor (cuenta_id, nombre_externo_normalizado, repartidor_id,"
            " confirmado, motivo, confirmado_en)"
            " select distinct v.cuenta_id, v.payload ->> 'da_normalizado', null::uuid, true, :m, now()"
            " from app.eventos v where v.tipo = 'IMILE_ENTREGA'"
            " and coalesce(v.payload ->> 'da_normalizado', '') <> ''"
            " on conflict (cuenta_id, nombre_externo_normalizado) do update"
            " set confirmado = true, repartidor_id = null, motivo = excluded.motivo, confirmado_en = now()"
            " where not app.equivalencias_repartidor.confirmado"
        ),
        {"m": MOTIVO_SIN_BLOQUEOS},
    )
    s.execute(
        text(
            "update app.importaciones set estado = 'FALLIDA', error = 'prueba'"
            " where estado in ('PENDIENTE', 'PROCESANDO')"
        )
    )


@pytest.fixture
def cierre_sin_bloqueos() -> Callable[[Session], None]:
    """Función que quita los bloqueos de D-09 de todas las cuentas en la transacción de la prueba (se llama
    en el momento que la prueba necesite: antes del borrador, resolver los DA cambia su clase)."""
    return _despejar_bloqueos_cierre
