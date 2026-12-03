"""Servicio DESECHABLE de la prueba de campo (fase 0.3, D-10). Escribe solo en app.prueba_campo_*."""

import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.core.idempotency import ejecutar_idempotente
from app.modules.prueba_campo import ruta_prueba
from app.modules.prueba_campo.esquemas import ItemIn, LoteIn

BOGOTA = ZoneInfo("America/Bogota")

# Estos tipos no pertenecen a un envío: llevan una referencia fija en lugar de un envío de la ruta.
REFERENCIAS_SIN_ENVIO = {"PASO_PRUEBA": "PRUEBA", "CIERRE_RUTA": "RUTA"}

MOTIVO_FUERA_DE_RUTA = "El envío no está en la ruta de prueba"


def hoy_bogota() -> datetime:
    return datetime.now(BOGOTA)


def asegurar_cuenta_prueba(s: Session) -> None:
    """La cuenta de la prueba se crea al vuelo, nunca por migración (así no existe en prod)."""
    s.execute(
        text(
            "insert into app.cuentas (id, tipo, nombre)"
            " values (:id, 'OCASIONAL', 'Prueba de campo 0.3') on conflict (id) do nothing"
        ),
        {"id": ruta_prueba.CUENTA_PRUEBA_ID},
    )


def _validar_lote(clave: str, lote: LoteIn) -> None:
    if clave != str(lote.lote_id):
        raise ErrorDominio(
            "IDEMPOTENCY_KEY_DISTINTA_DEL_LOTE", "La Idempotency-Key debe ser igual a lote_id.", status=422
        )
    horas = [i.hora_dispositivo for i in lote.items]
    if horas != sorted(horas):
        raise ErrorDominio(
            "LOTE_FUERA_DE_ORDEN",
            "Los eventos deben ir en orden cronológico por hora_dispositivo.",
            status=422,
        )


def _ref_valida(item: ItemIn) -> bool:
    fija = REFERENCIAS_SIN_ENVIO.get(item.tipo)
    if fija is not None:
        return item.envio_ref == fija
    return item.envio_ref in ruta_prueba.ENVIOS_RUTA


def _registrar_item(s: Session, p: Principal, lote: LoteIn, item: ItemIn) -> dict[str, Any]:
    if not _ref_valida(item):
        return {
            "id": str(item.id),
            "resultado": "rechazado",
            "motivo": MOTIVO_FUERA_DE_RUTA,
            "hora_servidor": None,
        }
    fila = s.execute(
        text(
            "insert into app.prueba_campo_eventos"
            " (id, cuenta_id, lote_id, tipo, envio_ref, bulto_ref, hora_dispositivo, usuario_id,"
            "  dispositivo_id, payload)"
            " values (:id, :cuenta, :lote, :tipo, :envio, :bulto, :hora, :usuario, :disp,"
            "  cast(:payload as jsonb))"
            " on conflict (id) do nothing returning hora_servidor"
        ),
        {
            "id": item.id,
            "cuenta": ruta_prueba.CUENTA_PRUEBA_ID,
            "lote": lote.lote_id,
            "tipo": item.tipo,
            "envio": item.envio_ref,
            "bulto": item.bulto_ref,
            "hora": item.hora_dispositivo,
            "usuario": p.user_id,
            "disp": lote.dispositivo_id,
            "payload": json.dumps(item.payload, ensure_ascii=False),
        },
    ).first()
    resultado = "aceptado"
    if fila is None:
        fila = s.execute(
            text("select hora_servidor from app.prueba_campo_eventos where id = :id"), {"id": item.id}
        ).one()
        resultado = "duplicado"
    return {"id": str(item.id), "resultado": resultado, "motivo": None, "hora_servidor": fila[0].isoformat()}


def registrar_lote(s: Session, p: Principal, clave: str, lote: LoteIn) -> dict[str, Any]:
    """Registra el lote por ítem: aceptado | duplicado | rechazado (sin tocar el registro real)."""
    _validar_lote(clave, lote)

    def ejecutar() -> dict[str, Any]:
        asegurar_cuenta_prueba(s)
        items = [_registrar_item(s, p, lote, i) for i in lote.items]
        return {"lote_id": str(lote.lote_id), "items": items}

    return ejecutar_idempotente(
        s, ambito="prueba_campo", clave=clave, cuerpo=lote.model_dump(mode="json"), ejecutar=ejecutar
    )
