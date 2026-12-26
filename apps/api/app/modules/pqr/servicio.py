"""Registro de la PQR (D-01, D-02; ADR-037 §1 a §3).

La cuenta de una PQR con envío, el plazo y el número los decide el servidor. Nombre, contacto, descripción y
valor quedan solo en `app.pqr`: la idempotencia guarda el id y la auditoría, ids, códigos y fechas. Quien
llama confirma la transacción.
"""

import uuid
from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente_sin_datos
from app.core.permisos import permisos_de
from app.modules.envios.festivos import sumar_habiles
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.pqr import consulta, plazos
from app.modules.pqr.errores import (
    CuentaInvalida,
    EnvioInvalido,
    FechaAnterior,
    FechaFutura,
    ReclamoSinEnvio,
    ResponsableInvalido,
)
from app.modules.pqr.esquemas import CorreccionIn, PqrIn, PqrOut

#: Fecha de recepción más antigua que se admite (ADR-037, elección f).
FECHA_MINIMA = date(2020, 1, 1)
OBJETO = "pqr"

_CUENTA_DEL_ENVIO = text("select cuenta_id from app.envios where id = :e")
_CUENTA = text("select 1 from app.cuentas where id = :c")
_ROLES_ACTIVOS = text(
    "select roles from app.usuarios where id = :u and org_tipo = 'lucg' and estado = 'ACTIVO'"
)
_INSERTAR = text(
    "insert into app.pqr (cuenta_id, envio_id, clase, motivo_reclamo, descripcion, valor_declarado, nombre,"
    " relacion, telefono, correo, canal, recibida_en, inicio_plazo, plazo_habiles, vence_en, responsable_id,"
    " registrado_por) values (:cuenta_id, :envio_id, :clase, :motivo_reclamo, :descripcion, :valor_declarado,"
    " :nombre, :relacion, :telefono, :correo, :canal, :recibida_en, :recibida_en, :plazo_habiles, :vence_en,"
    " :responsable_id, :actor) returning id"
)
_REGISTRO = text(
    "insert into app.pqr_movimientos (pqr_id, cuenta_id, tipo, fecha, canal, vence_en, actor_id)"
    " values (:p, :cuenta_id, 'REGISTRO', :recibida_en, :canal, :vence_en, :actor)"
)


def registrar(
    s: Session, principal: Principal, datos: PqrIn, clave: str, *, hoy: date | None = None
) -> PqrOut:
    """Registra la PQR ABIERTA con su plazo y su movimiento REGISTRO, y devuelve la ficha. Misma clave: la
    misma PQR. 422 RECLAMO_SIN_ENVIO, ENVIO_INVALIDO, CUENTA_INVALIDA, RESPONSABLE_INVALIDO, FECHA_FUTURA o
    FECHA_ANTERIOR."""
    fijar_contexto(s, principal)
    dia = hoy or hoy_bogota()
    pqr, _ = idempotente_sin_datos(
        s,
        ambito="pqr.registrar",
        clave=clave,
        cuerpo=datos.model_dump(mode="json"),
        ejecutar=lambda: _registrar(s, principal, datos, dia),
        releer=lambda i: consulta.detalle(s, principal, i, hoy=dia),
    )
    return pqr


def cuenta_de(s: Session, datos: PqrIn | CorreccionIn) -> uuid.UUID | None:
    """La del envío si hay envío; si no, la elegida, que puede no haber (ADR-037 §2)."""
    if datos.envio_id is not None:
        cuenta: uuid.UUID | None = s.execute(_CUENTA_DEL_ENVIO, {"e": datos.envio_id}).scalar()
        if cuenta is None:
            raise EnvioInvalido()
        return cuenta
    if datos.clase == "RECLAMO":
        raise ReclamoSinEnvio()
    if datos.cuenta_id is not None and s.execute(_CUENTA, {"c": datos.cuenta_id}).scalar() is None:
        raise CuentaInvalida()
    return datos.cuenta_id


def validar_responsable(s: Session, usuario_id: uuid.UUID) -> None:
    roles = s.execute(_ROLES_ACTIVOS, {"u": usuario_id}).scalar()
    if roles is None or "pqr.gestionar" not in permisos_de(roles):
        raise ResponsableInvalido()


def _registrar(s: Session, principal: Principal, datos: PqrIn, hoy: date) -> PqrOut:
    if datos.recibida_en > hoy:
        raise FechaFutura("recibida_en")
    if datos.recibida_en < FECHA_MINIMA:
        raise FechaAnterior("recibida_en")
    cuenta_id = cuenta_de(s, datos)
    validar_responsable(s, datos.responsable_id)
    dias = plazos.dias_del_plazo(s, datos.clase, cuenta_id, datos.recibida_en)
    vence_en = sumar_habiles(datos.recibida_en, dias)
    actor = uuid.UUID(principal.user_id)
    valores = {
        **datos.model_dump(),
        "cuenta_id": cuenta_id,
        "plazo_habiles": dias,
        "vence_en": vence_en,
        "actor": actor,
    }
    pqr_id: uuid.UUID = s.execute(_INSERTAR, valores).scalar_one()
    s.execute(_REGISTRO, {**valores, "p": pqr_id})
    auditar(
        s,
        actor_id=actor,
        accion="PQR_REGISTRADA",
        objeto=OBJETO,
        objeto_id=pqr_id,
        antes=None,
        despues={
            "clase": datos.clase,
            "estado": "ABIERTA",
            "recibida_en": datos.recibida_en,
            "inicio_plazo": datos.recibida_en,
            "vence_en": vence_en,
            "cuenta_id": cuenta_id,
            "envio_id": datos.envio_id,
            "responsable_id": datos.responsable_id,
        },
        motivo=None,
    )
    return consulta.detalle(s, principal, pqr_id, hoy=hoy)
