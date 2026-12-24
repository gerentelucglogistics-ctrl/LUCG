"""La salida del lote de devolución y el correo a la cuenta (fase 4.1, D-09, D-13; ADR-035 §6 y §8).

La salida es un dato del lote, no un evento: la custodia sigue en bodega hasta el recibo. La cuenta recibe un
solo correo, cuando el lote sale con LUCG o queda listo para recoger; la notificación se crea en la misma
transacción y quien llama la encola después del commit.

Candados: el lote `for update`, como toda escritura sobre uno existente (`lotes.bloquear_lote`).
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente, idempotente_sin_datos
from app.modules.devoluciones import consulta, lotes
from app.modules.devoluciones.errores import HoraSalidaInvalida, LoteSinSalida, SalidaNoPermitida
from app.modules.devoluciones.esquemas import LoteResumenOut, ReenvioLoteOut, SalidaLoteIn
from app.modules.recepcion import notificaciones

#: Cuánto puede adelantarse la hora de salida a la del servidor (el reloj de quien la registra).
MARGEN_FUTURO = timedelta(minutes=5)

# La recogida no puede ser anterior a «listo para recoger»; sin ese paso, cuenta el cierre.
_HORAS = text(
    "select coalesce(listo_en, cerrado_en) as desde, clock_timestamp() as ahora"
    " from app.lotes_devolucion where id = :l"
)
_LISTO = text(
    "update app.lotes_devolucion set estado = 'LISTO_PARA_RECOGER', modalidad = 'CUENTA_RECOGE',"
    " listo_en = :en where id = :l"
)
_SALIDA = text(
    "update app.lotes_devolucion set estado = 'CON_SALIDA', modalidad = :modalidad,"
    " transportador = :transportador, placa = :placa, guia_transportador = :guia_transportador,"
    " salida_en = :salida_en, salida_registrada_por = :u where id = :l"
)


def registrar_salida(
    s: Session, principal: Principal, *, lote_id: uuid.UUID, datos: SalidaLoteIn, clave: str
) -> tuple[LoteResumenOut, uuid.UUID | None]:
    """Registra la salida o deja el lote listo para recoger (404; 409 SALIDA_NO_PERMITIDA; 422
    HORA_SALIDA_INVALIDA). No confirma.

    Devuelve el lote y la notificación que hay que encolar tras el commit: None si el lote ya estaba listo y
    en un reenvío de la misma clave (el periódico `reintentar_notificaciones` repara un encolado perdido).
    """
    # El lote antes que la clave, como en el cierre: un reenvío simultáneo espera y recibe la misma respuesta.
    fijar_contexto(s, principal)
    lotes.bloquear_lote(s, lote_id)
    actor = uuid.UUID(principal.user_id)
    nuevas: list[uuid.UUID] = []

    def _ejecutar() -> dict[str, Any]:
        lote, notificacion = _registrar(s, actor, lote_id, datos)
        if notificacion is not None:
            nuevas.append(notificacion)
        return lote.model_dump(mode="json")

    respuesta = idempotente(
        s,
        ambito="devoluciones.lote.salida",
        clave=clave,
        cuerpo={"lote_id": str(lote_id), **datos.model_dump(mode="json")},
        ejecutar=_ejecutar,
    )
    return LoteResumenOut.model_validate(respuesta), next(iter(nuevas), None)


def _hora_valida(hora: datetime, desde: datetime, ahora: datetime) -> bool:
    """Ni anterior a `desde`, comparando al minuto (la consola no pide segundos), ni en el futuro."""
    salida, minimo = (h.replace(second=0, microsecond=0) for h in (hora, desde))
    return minimo <= salida and hora <= ahora + MARGEN_FUTURO


def _registrar(
    s: Session, actor: uuid.UUID, lote_id: uuid.UUID, datos: SalidaLoteIn
) -> tuple[LoteResumenOut, uuid.UUID | None]:
    lote = consulta.resumen(s, lote_id)
    # El estado derivado: un lote sin nada pendiente ya no está CERRADO. Listo, la modalidad no cambia.
    listo = lote.estado == "LISTO_PARA_RECOGER"
    if not (lote.estado == "CERRADO" or listo) or (listo and datos.modalidad != "CUENTA_RECOGE"):
        raise SalidaNoPermitida()
    horas = s.execute(_HORAS, {"l": lote_id}).one()
    # Que la cuenta recoja tiene dos pasos: primero queda listo (sin hora) y después sale (con hora).
    dejar_listo = datos.modalidad == "CUENTA_RECOGE" and not listo
    hora = datos.salida_en
    if dejar_listo != (hora is None) or (
        hora is not None and not _hora_valida(hora, horas.desde, horas.ahora)
    ):
        raise HoraSalidaInvalida()

    if dejar_listo:
        s.execute(_LISTO, {"l": lote_id, "en": horas.ahora})
    else:
        s.execute(_SALIDA, {**datos.model_dump(), "l": lote_id, "u": actor})
    # Un solo correo por lote: el de «listo» ya avisó (D-13).
    notificacion = None
    if not listo:
        notificacion = notificaciones.crear_notificacion_lote(s, lote_id=lote_id, cuenta_id=lote.cuenta_id)
    auditar(
        s,
        actor_id=actor,
        accion="LOTE_DEVOLUCION_SALIDA",
        objeto=lotes.OBJETO_LOTE,
        objeto_id=lote_id,
        antes={"estado": lote.estado},
        # Sin transportador, placa ni guía: el transportador puede ser el nombre de una persona.
        despues={
            "estado": "LISTO_PARA_RECOGER" if dejar_listo else "CON_SALIDA",
            "modalidad": datos.modalidad,
            "hora": hora or horas.ahora,
        },
        motivo=None,
    )
    return consulta.resumen(s, lote_id), notificacion


def reenviar_correo(
    s: Session, principal: Principal, *, lote_id: uuid.UUID, clave: str
) -> tuple[ReenvioLoteOut, bool]:
    """Notificación nueva de un lote cuyos correos fallaron todos; no confirma. `(notificación, es nueva)`.

    404; 409 LOTE_SIN_SALIDA, NOTIFICACION_YA_ENVIADA o SIN_DESTINATARIOS. Con una PENDIENTE en curso la
    devuelve sin crear otra.
    """
    fijar_contexto(s, principal)
    if lotes.bloquear_lote(s, lote_id).estado not in ("LISTO_PARA_RECOGER", "CON_SALIDA"):
        raise LoteSinSalida()

    def _reenviar() -> ReenvioLoteOut:
        nid = notificaciones.reenviar_lote(
            s, lote_id, actor_id=uuid.UUID(principal.user_id), ahora=datetime.now(UTC)
        )
        return ReenvioLoteOut(id=nid, lote_id=lote_id)

    return idempotente_sin_datos(
        s,
        ambito="devoluciones.lote.reenvio",
        clave=clave,
        cuerpo={"lote_id": str(lote_id)},
        ejecutar=_reenviar,
        releer=lambda i: ReenvioLoteOut(id=i, lote_id=lote_id),
    )
