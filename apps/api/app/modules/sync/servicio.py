"""Lote idempotente de `/sync/eventos` (D-02, D-13; ADR-030 §3; reglas 3 y 4).

- `Idempotency-Key` = `lote_id` (si no, 422 IDEMPOTENCY_KEY_DISTINTA_DEL_LOTE). Ámbito **por usuario**
  (`sync.eventos:<usuario>`): dos usuarios con el mismo `lote_id` no comparten respuesta. Reenviar el lote
  devuelve lo guardado; con otro cuerpo, 422 IDEMPOTENCY_KEY_REUTILIZADA. La respuesta guardada solo lleva
  ids, resultados, códigos y horas (WR-05).
- No hay orden por `hora_dispositivo` (Pitfall 7): los ítems se procesan en el orden recibido.
- La hoja de hoy del usuario de la sesión se bloquea una vez (FOR SHARE) al empezar; cada manejador bloquea
  después el envío de su bulto (orden hoja → envío, Pitfall 8).
- Cada ítem va en su propio SAVEPOINT: un `ErrorDominio` rechaza solo ese ítem (su `codigo` es el `motivo`) y
  no deshace los aceptados; un error inesperado hace fallar la petición (500) y la app reintenta. El commit
  ocurre antes de responder (`SesionDep` con `scope="function"`).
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

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.errors import ErrorDominio
from app.core.idempotency import idempotente
from app.modules.dispositivos.dependencias import Telefono
from app.modules.dispositivos.servicio import REVOCADO
from app.modules.hojas_ruta.repartidor import hoja_de_hoy
from app.modules.sync.comun import ContextoLote, evento_id_sync
from app.modules.sync.errores import TELEFONO_DESACTIVADO, TIPO_NO_ADMITIDO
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


def _rechazado(item: ItemSyncIn, motivo: str) -> ItemSyncOut:
    return ItemSyncOut(id=item.id, resultado="rechazado", motivo=motivo)


def _procesar(s: Session, ctx: ContextoLote, item: ItemSyncIn) -> ItemSyncOut:
    manejador = MANEJADORES.get(item.tipo)
    if manejador is None:
        return _rechazado(item, TIPO_NO_ADMITIDO)
    if _posterior_a_revocar(s, ctx, item):
        return _rechazado(item, TELEFONO_DESACTIVADO)
    punto = s.begin_nested()
    try:
        salida = manejador(s, ctx, item)
    except ErrorDominio as e:
        punto.rollback()
        return _rechazado(item, e.codigo)
    except BaseException:
        punto.rollback()
        raise
    punto.commit()
    return salida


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
