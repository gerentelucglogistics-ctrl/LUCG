"""Servicio DESECHABLE de la prueba de campo (fase 0.3, D-10). Escribe solo en app.prueba_campo_*."""

import json
import uuid
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.core.idempotency import ejecutar_idempotente
from app.modules.prueba_campo import ruta_prueba, storage
from app.modules.prueba_campo.esquemas import FotoIn, FotosIn, ItemIn, LoteIn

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


# --- fotos (D-12) ---


def _ruta_foto(fecha: str, evento_id: uuid.UUID, foto_id: uuid.UUID) -> str:
    """Ruta del objeto: la arma el servidor con UUID validados; el cliente no envía rutas (T-00.3-18)."""
    return f"{fecha}/{evento_id}/{foto_id}.jpg"


def _rechazada(foto: FotoIn, motivo: str) -> dict[str, Any]:
    return {"id": str(foto.id), "estado": "rechazada", "url": None, "motivo": motivo}


def _firmar_foto(s: Session, p: Principal, foto: FotoIn) -> dict[str, Any]:
    # Solo quien registró el evento sube sus fotos (el bucket es de la cuenta de prueba, no del usuario).
    evento = s.execute(
        text("select 1 from app.prueba_campo_eventos where id = :id and usuario_id = :usuario"),
        {"id": foto.evento_id, "usuario": p.user_id},
    ).first()
    if evento is None:
        return _rechazada(foto, "El evento no existe")
    ruta = _ruta_foto(hoy_bogota().date().isoformat(), foto.evento_id, foto.id)
    s.execute(
        text(
            "insert into app.prueba_campo_fotos (id, evento_id, cuenta_id, ruta, bytes)"
            " values (:id, :evento, :cuenta, :ruta, :bytes) on conflict (id) do nothing"
        ),
        {
            "id": foto.id,
            "evento": foto.evento_id,
            "cuenta": ruta_prueba.CUENTA_PRUEBA_ID,
            "ruta": ruta,
            "bytes": foto.bytes,
        },
    )
    fila = s.execute(
        text("select evento_id, ruta, estado from app.prueba_campo_fotos where id = :id"), {"id": foto.id}
    ).one()
    if fila.evento_id != foto.evento_id:
        return _rechazada(foto, "La foto ya pertenece a otro evento")
    if fila.estado == "SUBIDA":
        return {"id": str(foto.id), "estado": "SUBIDA", "url": None, "motivo": None}
    return {
        "id": str(foto.id),
        "estado": "PENDIENTE",
        "url": storage.firmar_subida(fila.ruta),
        "motivo": None,
    }


def firmar_fotos(s: Session, p: Principal, cuerpo: FotosIn) -> dict[str, Any]:
    """Firma en cada llamada: las filas ya se deduplican por id y una URL guardada caducaría (2 h)."""
    return {"fotos": [_firmar_foto(s, p, f) for f in cuerpo.fotos]}


def confirmar_foto(s: Session, foto_id: uuid.UUID) -> dict[str, Any]:
    """Idempotente por estado: confirmar una foto ya SUBIDA devuelve lo mismo sin tocar Storage."""
    fila = s.execute(
        text("select ruta, estado, bytes from app.prueba_campo_fotos where id = :id for update"),
        {"id": foto_id},
    ).one_or_none()
    if fila is None:
        raise ErrorDominio("FOTO_NO_ENCONTRADA", "La foto no existe.", status=404)
    if fila.estado == "SUBIDA":
        return {"id": str(foto_id), "estado": "SUBIDA", "bytes": int(fila.bytes or 0)}
    tamano = storage.info_objeto(fila.ruta)
    if tamano is None or tamano <= 0:
        raise ErrorDominio("FOTO_NO_SUBIDA", "La foto aún no se subió al almacenamiento.", status=409)
    s.execute(
        text(
            "update app.prueba_campo_fotos set estado = 'SUBIDA', bytes = :b, confirmada_en = now()"
            " where id = :id"
        ),
        {"b": tamano, "id": foto_id},
    )
    return {"id": str(foto_id), "estado": "SUBIDA", "bytes": tamano}
