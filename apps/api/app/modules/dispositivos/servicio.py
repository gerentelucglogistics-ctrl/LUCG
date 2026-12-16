"""Teléfonos del repartidor (fase 3.2; D-01, D-02, D-05; ADR-030).

- `registrar`: liga el teléfono (`X-Dispositivo-Id`) a la sesión de Auth (`session_id` firmado del JWT). Con
  el usuario bloqueado (`for update`): una sesión ya revocada no se reactiva (409 SESION_REVOCADA); la misma
  sesión devuelve su fila; otra sesión revoca el ACTIVO anterior (REEMPLAZADO, auditado) e inserta la nueva.
  Antes exige la autorización publicada (D-05). `app.idempotencia` guarda solo el id (WR-05).
- `mio`: estado de este teléfono con esta sesión y de la autorización (la PWA decide qué pantalla mostrar).
- `revocar`: el coordinador revoca el teléfono ACTIVO de un repartidor con motivo (D-02, auditado).
- `telefonos`: el teléfono ACTIVO de cada repartidor, para la consola.

La auditoría guarda solo `estado` y `motivo_revocacion`: nunca modelo, sistema ni navegador (T-3.2-27).
"""

import uuid
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import ejecutar_idempotente, idempotente_sin_datos
from app.core.restricciones import restriccion
from app.modules.dispositivos.errores import (
    MAX_DISPOSITIVO_ID,
    AutorizacionRequerida,
    DispositivoIdRequerido,
    RegistroSimultaneo,
    SesionRevocada,
    SesionSinId,
    SinTelefonoActivo,
)
from app.modules.dispositivos.esquemas import (
    AutorizacionEstadoOut,
    DispositivoIn,
    DispositivoOut,
    MiDispositivoOut,
    RevocarTelefonoIn,
    TelefonoRepartidorOut,
    TelefonoRevocadoOut,
)
from app.modules.liquidacion.errores import RepartidorNoEncontrado

ACTIVO = "ACTIVO"
REVOCADO = "REVOCADO"
NO_REGISTRADO = "NO_REGISTRADO"
REEMPLAZADO = "REEMPLAZADO"
COORDINADOR = "COORDINADOR"
TEXTO_AUTORIZACION = "AUTORIZACION_REPARTIDOR"
OBJETO = "dispositivos_repartidor"
EstadoAutorizacion = Literal["BORRADOR", "PENDIENTE", "ACEPTADA"]
_RESTRICCIONES_DE_CARRERA = frozenset({"dispositivos_un_activo", "dispositivos_sesion"})

_BLOQUEAR_USUARIO = text("select 1 from app.usuarios where id = :u for update")
_POR_SESION = text(
    "select id, usuario_id, dispositivo_id, estado, registrado_en"
    " from app.dispositivos_repartidor where sesion_id = :s"
)
_ACTIVO_DEL_USUARIO = text(
    "select id from app.dispositivos_repartidor where usuario_id = :u and estado = 'ACTIVO' for update"
)
_REVOCAR = text(
    "update app.dispositivos_repartidor set estado = 'REVOCADO', motivo_revocacion = :m,"
    # clock_timestamp(), no now(): el corte se compara con `hora_servidor` de los eventos, que también usa el
    # reloj real (registrar_evento), y no con el inicio de la transacción (WR-01 de la revisión de 3.2).
    " revocado_en = clock_timestamp(), revocado_por = :por where id = :i"
)
_INSERTAR = text(
    "insert into app.dispositivos_repartidor"
    " (usuario_id, dispositivo_id, sesion_id, modelo, sistema, navegador, instalada,"
    " almacenamiento_persistente)"
    " values (:u, :d, :s, :modelo, :sistema, :navegador, :instalada, :persistente)"
    " returning id, estado, registrado_en"
)
_LEER = text("select id, estado, registrado_en from app.dispositivos_repartidor where id = :i")
_VERSION_PUBLICADA = text(
    "select version from app.textos_legales where codigo = :c"
    " order by publicado_en desc, version desc limit 1"
)
_ACEPTADA = text(
    "select exists (select 1 from app.aceptaciones_legales"
    " where usuario_id = :u and texto_codigo = :c and version = :v)"
)
_MIO = text(
    "select estado, motivo_revocacion from app.dispositivos_repartidor"
    " where usuario_id = :u and sesion_id = :s and dispositivo_id = :d"
)


# --- validación de la sesión y la cabecera ------------------------------------------------------------------


def sesion_de(p: Principal) -> uuid.UUID | None:
    """`session_id` del JWT como uuid, o None si falta o no es un uuid."""
    if p.sesion_id is None:
        return None
    try:
        return uuid.UUID(p.sesion_id)
    except ValueError:
        return None


def _exigir_sesion(p: Principal) -> uuid.UUID:
    sesion = sesion_de(p)
    if sesion is None:
        raise SesionSinId()
    return sesion


def _exigir_dispositivo(dispositivo_id: str | None) -> str:
    if not dispositivo_id or len(dispositivo_id) > MAX_DISPOSITIVO_ID:
        raise DispositivoIdRequerido()
    return dispositivo_id


# --- autorización (D-05) ------------------------------------------------------------------------------------


def estado_autorizacion(s: Session, usuario_id: uuid.UUID) -> AutorizacionEstadoOut:
    """BORRADOR sin versión publicada; ACEPTADA si el usuario aceptó la última; si no, PENDIENTE."""
    version = s.execute(_VERSION_PUBLICADA, {"c": TEXTO_AUTORIZACION}).scalar_one_or_none()
    estado: EstadoAutorizacion
    if version is None:
        estado = "BORRADOR"
    else:
        aceptada = s.execute(_ACEPTADA, {"u": usuario_id, "c": TEXTO_AUTORIZACION, "v": version}).scalar_one()
        estado = "ACEPTADA" if aceptada else "PENDIENTE"
    return AutorizacionEstadoOut(estado=estado, texto_codigo=TEXTO_AUTORIZACION, version=version)


def exigir_autorizacion(s: Session, usuario_id: uuid.UUID) -> None:
    """409 AUTORIZACION_REQUERIDA si hay versión publicada sin aceptar; sin versión no bloquea (D-05)."""
    autorizacion = estado_autorizacion(s, usuario_id)
    if autorizacion.estado == "PENDIENTE" and autorizacion.version is not None:
        raise AutorizacionRequerida(TEXTO_AUTORIZACION, autorizacion.version)


# --- registro (D-01) ----------------------------------------------------------------------------------------


def _leer(s: Session, dispositivo_id: uuid.UUID) -> DispositivoOut:
    return DispositivoOut.model_validate(dict(s.execute(_LEER, {"i": dispositivo_id}).mappings().one()))


def _insertar(
    s: Session, usuario_id: uuid.UUID, dispositivo_id: str, sesion: uuid.UUID, datos: DispositivoIn
) -> DispositivoOut:
    """Inserta el teléfono ACTIVO; una carrera sobre las unicidades es REGISTRO_SIMULTANEO (red de seguridad
    tras el candado del usuario)."""
    try:
        with s.begin_nested():
            fila = (
                s.execute(
                    _INSERTAR,
                    {
                        "u": usuario_id,
                        "d": dispositivo_id,
                        "s": sesion,
                        "modelo": datos.modelo,
                        "sistema": datos.sistema,
                        "navegador": datos.navegador,
                        "instalada": datos.instalada,
                        "persistente": datos.almacenamiento_persistente,
                    },
                )
                .mappings()
                .one()
            )
    except IntegrityError as e:
        if restriccion(e) in _RESTRICCIONES_DE_CARRERA:
            raise RegistroSimultaneo() from e
        raise
    return DispositivoOut.model_validate(dict(fila))


def _revocar(
    s: Session, fila_id: uuid.UUID, motivo: str, actor_id: uuid.UUID, motivo_texto: str | None
) -> None:
    """ACTIVO → REVOCADO con su motivo, auditado sin datos del teléfono."""
    s.execute(_REVOCAR, {"i": fila_id, "m": motivo, "por": actor_id})
    auditar(
        s,
        actor_id=actor_id,
        accion="DISPOSITIVO_REEMPLAZADO" if motivo == REEMPLAZADO else "DISPOSITIVO_REVOCADO",
        objeto=OBJETO,
        objeto_id=fila_id,
        antes={"estado": ACTIVO, "motivo_revocacion": None},
        despues={"estado": REVOCADO, "motivo_revocacion": motivo},
        motivo=motivo_texto,
    )


def _registrar(
    s: Session, usuario_id: uuid.UUID, dispositivo_id: str, sesion: uuid.UUID, datos: DispositivoIn
) -> DispositivoOut:
    existente = s.execute(_POR_SESION, {"s": sesion}).mappings().first()
    if existente is not None:
        # Una sesión vale para un solo teléfono y no revive (T-3.2-23): volver exige ingresar con la clave.
        if (
            existente["estado"] == REVOCADO
            or existente["usuario_id"] != usuario_id
            or existente["dispositivo_id"] != dispositivo_id
        ):
            raise SesionRevocada()
        return DispositivoOut.model_validate(dict(existente))
    anterior = s.execute(_ACTIVO_DEL_USUARIO, {"u": usuario_id}).scalar_one_or_none()
    if anterior is not None:
        _revocar(s, anterior, REEMPLAZADO, usuario_id, None)
    return _insertar(s, usuario_id, dispositivo_id, sesion, datos)


def registrar(
    s: Session, p: Principal, dispositivo_id: str | None, datos: DispositivoIn, clave: str
) -> DispositivoOut:
    """Registra este teléfono para la sesión actual; reemplaza al ACTIVO anterior del usuario (D-01)."""
    sesion = _exigir_sesion(p)
    dispositivo = _exigir_dispositivo(dispositivo_id)
    usuario_id = uuid.UUID(p.user_id)
    fijar_contexto(s, p)
    s.execute(_BLOQUEAR_USUARIO, {"u": usuario_id})  # serializa los registros del mismo usuario (T-3.2-24)
    exigir_autorizacion(s, usuario_id)
    cuerpo: dict[str, Any] = {
        "dispositivo_id": dispositivo,
        "sesion_id": str(sesion),
        **datos.model_dump(mode="json", exclude={"modelo", "sistema", "navegador"}),
    }
    fila, _ = idempotente_sin_datos(
        s,
        # Por usuario (WR-04): registrar es un acto propio.
        ambito=f"dispositivos.registro:{p.user_id}",
        clave=clave,
        cuerpo=cuerpo,
        ejecutar=lambda: _registrar(s, usuario_id, dispositivo, sesion, datos),
        releer=lambda i: _leer(s, i),
    )
    return fila


def mio(s: Session, p: Principal, dispositivo_id: str | None) -> MiDispositivoOut:
    """Este teléfono (cabecera) con esta sesión (JWT): ACTIVO, REVOCADO con su motivo o NO_REGISTRADO."""
    usuario_id = uuid.UUID(p.user_id)
    fijar_contexto(s, p)
    sesion = sesion_de(p)
    fila = None
    if sesion is not None and dispositivo_id:
        fila = s.execute(_MIO, {"u": usuario_id, "s": sesion, "d": dispositivo_id}).mappings().first()
    autorizacion = estado_autorizacion(s, usuario_id)
    if fila is None:
        return MiDispositivoOut(estado=NO_REGISTRADO, motivo_revocacion=None, autorizacion=autorizacion)
    return MiDispositivoOut(
        estado=fila["estado"],
        motivo_revocacion=fila["motivo_revocacion"] if fila["estado"] == REVOCADO else None,
        autorizacion=autorizacion,
    )


# --- revocación por el coordinador (D-02) y consola -------------------------------------------------------

_USUARIO_DE_FICHA = text("select usuario_id from app.repartidores where id = :r")
_REVOCADO = text(
    "select id, estado, motivo_revocacion, revocado_en from app.dispositivos_repartidor where id = :i"
)
_TELEFONOS = text(
    "select d.id, r.id as repartidor_id, d.modelo, d.sistema, d.navegador, d.instalada,"
    " d.almacenamiento_persistente, d.registrado_en, d.ultima_sincronizacion_en"
    " from app.dispositivos_repartidor d join app.repartidores r on r.usuario_id = d.usuario_id"
    " where d.estado = 'ACTIVO' order by d.registrado_en, d.id"
)


def _revocar_por_coordinador(
    s: Session, p: Principal, repartidor_id: uuid.UUID, datos: RevocarTelefonoIn
) -> dict[str, Any]:
    ficha = s.execute(_USUARIO_DE_FICHA, {"r": repartidor_id}).one_or_none()
    if ficha is None:
        raise RepartidorNoEncontrado()
    if ficha.usuario_id is None:
        raise SinTelefonoActivo()
    # Mismo candado que `registrar`: una revocación y un registro del mismo usuario no se cruzan.
    s.execute(_BLOQUEAR_USUARIO, {"u": ficha.usuario_id})
    activo = s.execute(_ACTIVO_DEL_USUARIO, {"u": ficha.usuario_id}).scalar_one_or_none()
    if activo is None:
        raise SinTelefonoActivo()
    _revocar(s, activo, COORDINADOR, uuid.UUID(p.user_id), datos.motivo)
    fila = s.execute(_REVOCADO, {"i": activo}).mappings().one()
    salida = TelefonoRevocadoOut.model_validate({**fila, "repartidor_id": repartidor_id})
    return salida.model_dump(mode="json")


def revocar(
    s: Session, p: Principal, repartidor_id: uuid.UUID, datos: RevocarTelefonoIn, clave: str
) -> TelefonoRevocadoOut:
    """Revoca el teléfono ACTIVO del repartidor (motivo COORDINADOR, auditado con el motivo del cuerpo)."""
    fijar_contexto(s, p)
    respuesta = ejecutar_idempotente(
        s,
        ambito=f"dispositivos.revocar:{repartidor_id}",
        clave=clave,
        cuerpo=datos.model_dump(mode="json"),
        ejecutar=lambda: _revocar_por_coordinador(s, p, repartidor_id, datos),
    )
    return TelefonoRevocadoOut.model_validate(respuesta)


def telefonos(s: Session, p: Principal) -> list[TelefonoRepartidorOut]:
    """El teléfono ACTIVO de cada repartidor con ficha (los usuarios sin ficha no salen)."""
    fijar_contexto(s, p)
    return [TelefonoRepartidorOut.model_validate(dict(f)) for f in s.execute(_TELEFONOS).mappings()]
