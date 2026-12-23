"""Registro del conflicto de un ítem rechazado de la cola (fase 3.5; D-02, D-03, D-07, D-09;
ADR-034 §2, §3, §5).

Es el gancho del lote (`sync.servicio`, plan 07): se llama **después** del rollback del SAVEPOINT del ítem,
en un SAVEPOINT propio, solo con códigos de negocio (`clasificacion.es_de_negocio`). No es un evento:
`app.eventos` no cambia (regla 2).

- `registrar`: guarda el ítem completo en `app.conflictos_sync` con id = `evento_id_sync(actor, ítem)`. El
  envío y la cuenta salen del envío real (payload `envio_id` o el envío del `bulto_id`), nunca de lo que diga
  el teléfono (T-3.5-15); solo se guardan los bultos del payload que son de ese envío, y la hoja es la vigente
  del primero si es del repartidor que reportó (CR-01: si el bulto ya está en la hoja de otro, null; así el
  recaudo nunca queda en la custodia de otro repartidor y la bandeja avisa OTRA_HOJA). Sin envío resoluble
  no escribe nada y devuelve False. El documento del receptor va a sus columnas y nunca al jsonb (D-07).
  Upsert por id: dos lotes concurrentes dejan una sola fila con `veces = 2`; si el segundo trae otro
  contenido (otra huella), RechazoSync(ITEM_REUTILIZADO) como en `previo` (WR-06).
  La primera vez declara las evidencias del payload contra el conflicto (D-09) en su propio SAVEPOINT: una
  lista que no valida o un id de evidencia ya usado por otro ítem dejan el conflicto sin evidencias, nunca
  sin conflicto. En ese caso devuelve False (WR-02): el ítem responde `conflicto = false` para que el
  teléfono no suba fotos que el servidor no declaró (404 para siempre) y el caso va a Sentry sin payload.
  WR-05 (opción 2): con motivo TELEFONO_DESACTIVADO el conflicto se registra (hecho de la calle, ADR-034 §1)
  pero sus evidencias no se declaran nunca: si el ítem trae fotos devuelve False por la misma ruta (la
  primera vez, a Sentry), también en la carrera de dos lotes.
- `previo`: el reenvío de un ítem que ya tiene conflicto no se reprocesa (D-03, RESEARCH Patrón 2). Con la
  misma huella cuenta el reenvío (`veces`, `ultimo_en`) y devuelve el motivo original; con otra,
  ITEM_REUTILIZADO sin tocar el conflicto. Nunca espera el candado del conflicto (WR-03): si se está
  resolviendo, el reenvío no se cuenta.
- `huella`: sha256 del json canónico de `{tipo, hora_dispositivo, payload}` (el `_hash` de
  `core.idempotency`); se guarda aparte porque el documento se borra al resolver y la comparación debe seguir
  dando lo mismo.

Importa solo `sync.comun`, `sync.esquemas`, `sync.errores`, `entregas.evidencias`, `entregas.esquemas` y
`core.idempotency`: nunca `sync.tipos` ni `sync.servicio` (sin ciclo, como `sync/comun.py`).
"""

import copy
import json
import uuid
from dataclasses import dataclass
from typing import Any

import sentry_sdk
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.idempotency import _hash
from app.modules.entregas import evidencias
from app.modules.entregas.esquemas import EvidenciaDeclarada
from app.modules.sync.comun import ContextoLote, evento_id_sync
from app.modules.sync.errores import ITEM_REUTILIZADO, TELEFONO_DESACTIVADO, RechazoSync
from app.modules.sync.esquemas import ItemSyncIn

# WR-03: el lote nunca espera el candado del conflicto. La resolución lo bloquea antes que al envío y el lote
# ya puede tener el envío bloqueado por un ítem aceptado: esperar aquí invertiría el orden (deadlock). Se lee
# sin bloquear y el reenvío solo se cuenta si nadie está resolviendo el conflicto en ese momento.
_PREVIO = text("select huella, motivo from app.conflictos_sync where id = :id")
_SUMAR = text(
    "update app.conflictos_sync set veces = veces + 1, ultimo_en = now()"
    " where id = (select id from app.conflictos_sync where id = :id for update skip locked)"
)
_ENVIO = text("select cuenta_id from app.envios where id = :e")
_ENVIO_DE_BULTO = text("select envio_id from app.bultos where id = :b")
# Los bultos del payload que son del envío, en el orden del payload; el primero da la hoja vigente, solo si
# es del repartidor que reportó (CR-01): la de otro repartidor no es la suya (LO_TIENE_OTRO, NO_EN_TU_HOJA…).
_HOJA_VIGENTE = text(
    "select b.id, case when r.usuario_id = :u then b.hoja_ruta_id end as hoja_ruta_id"
    " from unnest(cast(:b as uuid[])) with ordinality as p(id, n)"
    " join app.bultos b on b.id = p.id"
    " left join app.hojas_ruta h on h.id = b.hoja_ruta_id"
    " left join app.repartidores r on r.id = h.repartidor_id"
    " where b.envio_id = :e order by p.n"
)
_UPSERT = text(
    "insert into app.conflictos_sync (id, item_id, cuenta_id, envio_id, bultos, hoja_ruta_id, tipo, motivo,"
    " repartidor_usuario_id, dispositivo_id, lote_id, hora_dispositivo, huella, payload,"
    " receptor_documento_tipo, receptor_documento)"
    " values (:id, :item, :cuenta, :envio, :bultos, :hoja, :tipo, :motivo, :actor, :dispositivo, :lote,"
    " :hora, :huella, cast(:payload as jsonb), :documento_tipo, :documento)"
    " on conflict (id) do update set veces = app.conflictos_sync.veces + 1, ultimo_en = now()"
    " where app.conflictos_sync.huella = excluded.huella"  # WR-06: otro contenido no se suma
    " returning (xmax = 0) as nuevo"
)

_EVIDENCIAS = TypeAdapter(list[EvidenciaDeclarada])


@dataclass(frozen=True)
class PrevioConflicto:
    """Respuesta al reenvío de un ítem que ya tiene conflicto (D-03)."""

    motivo: str  # el motivo original, o ITEM_REUTILIZADO si el contenido cambió
    reutilizado: bool


def huella(item: ItemSyncIn) -> str:
    """sha256 del contenido original del ítem (D-03)."""
    return _hash(
        {"tipo": item.tipo, "hora_dispositivo": item.hora_dispositivo.isoformat(), "payload": item.payload}
    )


def _uuid(valor: Any) -> uuid.UUID | None:
    if valor is None:
        return None
    try:
        return uuid.UUID(str(valor))
    except ValueError:
        return None


def _bultos(payload: dict[str, Any]) -> list[uuid.UUID]:
    """`bultos` del payload (o `[bulto_id]`), sin los que no son uuid ni repetidos."""
    crudos = payload.get("bultos")
    if not isinstance(crudos, list):
        crudos = [payload.get("bulto_id")]
    ids = (_uuid(b) for b in crudos)
    return list(dict.fromkeys(b for b in ids if b is not None))


def _sin_documento(payload: dict[str, Any]) -> tuple[dict[str, Any], str | None, str | None]:
    """Copia del payload sin `receptor.documento(_tipo)` y esos dos valores aparte (D-07)."""
    limpio = copy.deepcopy(payload)
    receptor = limpio.get("receptor")
    if not isinstance(receptor, dict):
        return limpio, None, None
    tipo, documento = receptor.pop("documento_tipo", None), receptor.pop("documento", None)
    return limpio, None if tipo is None else str(tipo), None if documento is None else str(documento)


def _declarar(
    s: Session,
    ctx: ContextoLote,
    item: ItemSyncIn,
    *,
    conflicto_id: uuid.UUID,
    envio_id: uuid.UUID,
    cuenta_id: uuid.UUID,
) -> bool:
    """Evidencias del payload contra el conflicto (D-09); False si no validan o chocan y quedan sin declarar
    (WR-02: a Sentry solo el código, el tipo y el id del ítem)."""
    crudas = item.payload.get("evidencias")
    if not _trae_evidencias(item):
        return True
    try:
        declaradas = _EVIDENCIAS.validate_python(crudas)
    except ValidationError:
        return _sin_declarar(item, "PAYLOAD_INVALIDO")
    punto = s.begin_nested()
    try:
        evidencias.declarar(
            s,
            entrega_id=item.id,
            envio_id=envio_id,
            cuenta_id=cuenta_id,
            evento_id=None,
            declaradas=declaradas,
            usuario=ctx.actor,
            conflicto_id=conflicto_id,
        )
    except RechazoSync as e:
        punto.rollback()
        return _sin_declarar(item, e.codigo)
    punto.commit()
    return True


def _trae_evidencias(item: ItemSyncIn) -> bool:
    crudas = item.payload.get("evidencias")
    return isinstance(crudas, list) and bool(crudas)


def _sin_declarar(item: ItemSyncIn, codigo: str) -> bool:
    sentry_sdk.capture_message(
        f"conflictos: evidencias sin declarar {codigo} ({item.tipo}, {item.id})", level="warning"
    )
    return False


def registrar(s: Session, ctx: ContextoLote, item: ItemSyncIn, motivo: str) -> bool:
    """Guarda el conflicto del ítem rechazado con `motivo`. True si el teléfono puede contar con él
    (registrado con sus evidencias declaradas); False sin escribir si no hay envío resoluble, o con el
    conflicto escrito pero sus evidencias sin declarar (WR-02)."""
    bultos = _bultos(item.payload)
    envio_id = _uuid(item.payload.get("envio_id"))
    if envio_id is None and bultos:
        envio_id = s.execute(_ENVIO_DE_BULTO, {"b": bultos[0]}).scalar_one_or_none()
    if envio_id is None:
        return False
    cuenta_id = s.execute(_ENVIO, {"e": envio_id}).scalar_one_or_none()
    propios = s.execute(_HOJA_VIGENTE, {"b": bultos, "e": envio_id, "u": ctx.actor}).all()
    if cuenta_id is None or not propios:
        return False
    payload, documento_tipo, documento = _sin_documento(item.payload)
    conflicto_id = evento_id_sync(ctx.actor, item.id)
    nuevo = s.execute(
        _UPSERT,
        {
            "id": conflicto_id,
            "item": item.id,
            "cuenta": cuenta_id,
            "envio": envio_id,
            "bultos": [b for b, _ in propios],
            "hoja": propios[0][1],
            "tipo": item.tipo,
            "motivo": motivo,
            "actor": ctx.actor,
            "dispositivo": ctx.dispositivo_id,
            "lote": ctx.lote_id,
            "hora": item.hora_dispositivo,
            "huella": huella(item),
            "payload": json.dumps(payload, ensure_ascii=False),
            "documento_tipo": documento_tipo,
            "documento": documento,
        },
    ).scalar_one_or_none()
    if nuevo is None:  # el mismo id con otra huella (carrera de dos lotes, WR-06)
        raise RechazoSync(ITEM_REUTILIZADO)
    if motivo == TELEFONO_DESACTIVADO and _trae_evidencias(item):  # WR-05: un teléfono revocado no declara
        return _sin_declarar(item, TELEFONO_DESACTIVADO) if nuevo else False
    if nuevo:
        return _declarar(s, ctx, item, conflicto_id=conflicto_id, envio_id=envio_id, cuenta_id=cuenta_id)
    return True


def previo(s: Session, ctx: ContextoLote, item: ItemSyncIn) -> PrevioConflicto | None:
    """El conflicto ya registrado de este ítem (D-03): misma huella → cuenta el reenvío y devuelve el motivo
    original; otra → ITEM_REUTILIZADO sin tocarlo."""
    conflicto_id = evento_id_sync(ctx.actor, item.id)
    fila = s.execute(_PREVIO, {"id": conflicto_id}).one_or_none()
    if fila is None:
        return None
    if fila.huella != huella(item):
        return PrevioConflicto(ITEM_REUTILIZADO, reutilizado=True)
    s.execute(_SUMAR, {"id": conflicto_id})
    return PrevioConflicto(fila.motivo, reutilizado=False)
