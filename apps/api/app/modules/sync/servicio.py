"""Lote idempotente de `/sync/eventos` (D-02, D-13; ADR-030 §3; reglas 3 y 4).

- `Idempotency-Key` = `lote_id` (si no, 422 IDEMPOTENCY_KEY_DISTINTA_DEL_LOTE). Ámbito **por usuario**
  (`sync.eventos:<usuario>`): dos usuarios con el mismo `lote_id` no comparten respuesta. Reenviar el lote
  devuelve lo guardado; con otro cuerpo, 422 IDEMPOTENCY_KEY_REUTILIZADA. La respuesta guardada solo lleva
  ids, resultados, códigos, horas y el booleano `conflicto` (WR-05).
- No hay orden por `hora_dispositivo` (Pitfall 7): los ítems se procesan en el orden recibido.
- La hoja de hoy del usuario de la sesión se bloquea una vez (FOR SHARE) al empezar; cada manejador bloquea
  después el envío de su bulto (orden hoja → envío, Pitfall 8).
- Cada ítem va en su propio SAVEPOINT: un `ErrorDominio` rechaza solo ese ítem (su `codigo` es el `motivo`) y
  no deshace los aceptados; un error inesperado hace fallar la petición (500) y la app reintenta. El commit
  ocurre antes de responder (`SesionDep` con `scope="function"`).
- Conflictos (fase 3.5; D-01..D-03, ADR-034): después del rollback del ítem, un rechazo de negocio
  (`conflictos.clasificacion.es_de_negocio`) se guarda como conflicto en un SAVEPOINT propio (Pitfall 1) y
  el ítem responde `conflicto = true`; si el registro falla, no hay envío resoluble o sus evidencias no se
  pudieron declarar contra el conflicto (WR-02), sigue rechazado con `conflicto = false`. Un rechazo
  técnico va a Sentry solo con el código, el tipo y el id del ítem. El reenvío
  de un ítem que ya tiene conflicto no se reprocesa (`conflictos.registro.previo`, antes de todo): misma
  huella → el motivo original con `conflicto = true`; otro contenido → ITEM_REUTILIZADO.
- Teléfono revocado (D-02): los ítems con `hora_dispositivo <= revocado_en` se procesan anotados
  `dispositivo_revocado`; los posteriores → TELEFONO_DESACTIVADO, salvo que el ítem ya haya dejado su evento
  (id `evento_id_sync`): un reenvío de lo aceptado antes de revocar sigue siendo `duplicado` (WR-01). Cada
  manejador agrega su corte por hora del servidor (p. ej. custodia de un bulto asignado después de revocar).
  Al terminar se escribe `ultima_sincronizacion_en` en la fila del teléfono.
- `X-Cola-Restante` (D-11): se guarda en `pendientes_reportados` junto a `ultima_sincronizacion_en`, fuera de
  `idempotente`: un reenvío del mismo lote actualiza el conteo sin cambiar la respuesta guardada. Sin la
  cabecera se conserva el valor anterior.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

import sentry_sdk
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.errors import ErrorDominio
from app.core.idempotency import idempotente
from app.modules.conflictos import clasificacion, registro
from app.modules.dispositivos.dependencias import Telefono
from app.modules.dispositivos.servicio import REVOCADO
from app.modules.hojas_ruta.repartidor import hoja_de_hoy
from app.modules.sync.comun import ContextoLote, evento_id_sync
from app.modules.sync.errores import TELEFONO_DESACTIVADO, TIPO_NO_ADMITIDO, RechazoSync
from app.modules.sync.esquemas import ItemSyncIn, ItemSyncOut, LoteSyncIn
from app.modules.sync.tipos import MANEJADORES

_ULTIMA_SINCRONIZACION = text(
    "update app.dispositivos_repartidor set ultima_sincronizacion_en = now(),"
    " pendientes_reportados = coalesce(:n, pendientes_reportados) where id = :t"
)
_EXISTE_EVENTO = text("select exists (select 1 from app.eventos where id = :id)")


def _posterior_a_revocar(s: Session, ctx: ContextoLote, item: ItemSyncIn) -> bool:
    """El ítem se registró en el teléfono después de revocarlo y no es el reenvío de uno ya registrado."""
    if ctx.revocado_en is None or item.hora_dispositivo <= ctx.revocado_en:
        return False
    return not s.execute(_EXISTE_EVENTO, {"id": evento_id_sync(ctx.actor, item.id)}).scalar_one()


def _validar_lote(clave: str, lote: LoteSyncIn) -> None:
    if clave != str(lote.lote_id):
        raise ErrorDominio(
            "IDEMPOTENCY_KEY_DISTINTA_DEL_LOTE", "La Idempotency-Key debe ser igual a lote_id.", status=422
        )


def _rechazado(item: ItemSyncIn, motivo: str, *, conflicto: bool = False) -> ItemSyncOut:
    return ItemSyncOut(id=item.id, resultado="rechazado", motivo=motivo, conflicto=conflicto)


def _tecnico(item: ItemSyncIn, motivo: str) -> ItemSyncOut:
    """Rechazo técnico (D-01): a Sentry solo con el código, el tipo y el id del ítem (nunca el payload)."""
    sentry_sdk.capture_message(f"sync: rechazo técnico {motivo} ({item.tipo}, {item.id})", level="warning")
    return _rechazado(item, motivo)


def _procesar(s: Session, ctx: ContextoLote, item: ItemSyncIn) -> ItemSyncOut:
    previo = registro.previo(s, ctx, item)
    if previo is not None:  # reenvío de un ítem con conflicto: nunca se reprocesa (D-03)
        if previo.reutilizado:
            return _tecnico(item, previo.motivo)
        return _rechazado(item, previo.motivo, conflicto=True)
    manejador = MANEJADORES.get(item.tipo)
    if manejador is None:
        return _tecnico(item, TIPO_NO_ADMITIDO)
    if _posterior_a_revocar(s, ctx, item):
        return _rechazo(s, ctx, item, TELEFONO_DESACTIVADO)
    punto = s.begin_nested()
    try:
        salida = manejador(s, ctx, item)
    except ErrorDominio as e:
        punto.rollback()
        return _rechazo(s, ctx, item, e.codigo)
    except BaseException:
        punto.rollback()
        raise
    punto.commit()
    return salida


def _rechazo(s: Session, ctx: ContextoLote, item: ItemSyncIn, motivo: str) -> ItemSyncOut:
    """Rechazo del ítem; si es de negocio, su conflicto en un SAVEPOINT propio (D-02, Pitfall 1).

    Se llama **después** del rollback del SAVEPOINT del ítem: el conflicto no se deshace con él. Si el
    registro falla, se deshace solo su SAVEPOINT y el ítem sigue rechazado con su motivo
    y `conflicto = False`.
    """
    if not clasificacion.es_de_negocio(motivo):
        return _tecnico(item, motivo)
    punto = s.begin_nested()
    try:
        registrado = registro.registrar(s, ctx, item, motivo)
    except RechazoSync as e:  # el mismo ítem con otro contenido (carrera de dos lotes, WR-06)
        punto.rollback()
        return _tecnico(item, e.codigo)
    except Exception as e:
        punto.rollback()
        sentry_sdk.capture_message(
            f"sync: no se pudo registrar el conflicto {motivo} ({type(e).__name__})", level="warning"
        )
        return _rechazado(item, motivo)
    punto.commit()
    return _rechazado(item, motivo, conflicto=registrado)


def registrar_lote(
    s: Session,
    p: Principal,
    telefono: Telefono,
    clave: str,
    lote: LoteSyncIn,
    *,
    cola_restante: int | None = None,
) -> dict[str, Any]:
    """Procesa el lote ítem por ítem (aceptado | duplicado | rechazado) una sola vez por (usuario, lote)."""
    fijar_contexto(s, p)
    _validar_lote(clave, lote)
    actor = uuid.UUID(p.user_id)

    def ejecutar() -> dict[str, Any]:
        ctx = ContextoLote(
            actor=actor,
            hoja=hoja_de_hoy(s, actor, bloquear=True),
            dispositivo_id=telefono.dispositivo_id,
            revocado_en=telefono.revocado_en if telefono.estado == REVOCADO else None,
            ahora=datetime.now(UTC),
            lote_id=lote.lote_id,
        )
        items = [_procesar(s, ctx, i).model_dump(mode="json") for i in lote.items]
        return {"lote_id": str(lote.lote_id), "items": items}

    respuesta = idempotente(
        s,
        ambito=f"sync.eventos:{p.user_id}",
        clave=clave,
        cuerpo=lote.model_dump(mode="json"),
        ejecutar=ejecutar,
    )
    s.execute(_ULTIMA_SINCRONIZACION, {"t": telefono.id, "n": cola_restante})
    return respuesta
