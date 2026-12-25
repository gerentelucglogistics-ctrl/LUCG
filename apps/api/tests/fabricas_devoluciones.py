"""Fábricas de devoluciones (fase 4.1, ADR-035): la decisión «por devolver» y el lote en un estado dado.

Insertan directo en las tablas de la 0029, sin pasar por `modules/devoluciones`: así las pruebas de otros
módulos no dependen de sus rutas. Los eventos LOTE_DEVOLUCION sí van por `registrar_evento` (regla 3).
Funciones y no fixtures; no confirman y exigen un contexto interno en la sesión.
"""

import json
import uuid
from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.devoluciones.contenido import (
    ContenidoActaDevolucion,
    CuentaDevolucion,
    RenglonDevolucion,
    TotalesDevolucion,
)
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.recepcion.contenido import huella
from tests.envios.conftest import UBICACION, Actores, de_usuario, nuevo_evento
from tests.fabricas import crear_actor

_DECISION = text(
    "insert into app.devoluciones (cuenta_id, envio_id, motivo_origen, motivo_codigo, observacion,"
    " decidido_por)"
    " select cuenta_id, id, 'CATALOGO', :m, case when :m = 'OTRO' then 'Preparación de prueba' end, :u"
    " from app.envios where id = :e returning id"
)
_VIGENTE = text("select id from app.devoluciones where envio_id = :e and estado = 'POR_DEVOLVER'")
_CERRAR = text(
    "update app.lotes_devolucion set estado = 'CERRADO', cerrado_por = :u, cerrado_en = :en,"
    " contenido = cast(:contenido as jsonb), huella = :h where id = :l"
)
_CABECERA = text(
    "select l.numero, c.nombre as cuenta, clock_timestamp() as ahora from app.lotes_devolucion l"
    " join app.cuentas c on c.id = l.cuenta_id where l.id = :l"
)
_GUIA_Y_CODIGO = text(
    "select e.guia_lucg as guia, b.codigo from app.bultos b join app.envios e on e.id = b.envio_id"
    " where b.id = :b"
)
_LISTO = text(
    "update app.lotes_devolucion set estado = 'LISTO_PARA_RECOGER', modalidad = 'CUENTA_RECOGE',"
    " listo_en = clock_timestamp() where id = :l"
)
_SALIDA = text(
    "update app.lotes_devolucion set estado = 'CON_SALIDA', modalidad = 'LUCG_ENVIA',"
    " salida_en = clock_timestamp(), salida_registrada_por = :u where id = :l"
)
_ANULAR = text(
    "update app.lotes_devolucion set estado = 'ANULADO', anulado_por = :u, anulado_en = clock_timestamp(),"
    " motivo_anulacion = 'Preparación de prueba' where id = :l"
)
_ESTADOS = ("ABIERTO", "CERRADO", "LISTO_PARA_RECOGER", "CON_SALIDA", "ANULADO")


def sembrar_por_devolver(
    s: Session, envio: uuid.UUID, actor: uuid.UUID, motivo: str = "SOLICITADO_POR_CUENTA"
) -> uuid.UUID:
    """Decisión POR_DEVOLVER del envío con un motivo de `app.motivos_devolucion`. Devuelve su id."""
    decision: uuid.UUID = s.execute(_DECISION, {"e": envio, "m": motivo, "u": actor}).scalar_one()
    return decision


def cancelar_por_devolver(s: Session, decision: uuid.UUID, actor: uuid.UUID) -> None:
    """La decisión pasa a CANCELADA, con motivo (D-06)."""
    s.execute(
        text(
            "update app.devoluciones set estado = 'CANCELADA', cancelado_por = :u, cancelado_en = now(),"
            " motivo_cancelacion = 'Preparación de prueba' where id = :d"
        ),
        {"d": decision, "u": actor},
    )


def _motivo(s: Session, decision: uuid.UUID) -> str:
    """Nombre del motivo del catálogo de la decisión, como va en el evento (ADR-035 §2)."""
    motivo: str = s.execute(
        text(
            "select m.nombre from app.devoluciones d join app.motivos_devolucion m "
            " on m.codigo = d.motivo_codigo where d.id = :d"
        ),
        {"d": decision},
    ).scalar_one()
    return motivo


def sembrar_lote(
    s: Session,
    cuenta: uuid.UUID,
    bultos: Sequence[uuid.UUID],
    estado: str = "ABIERTO",
    *,
    actor: uuid.UUID | None = None,
) -> uuid.UUID:
    """Lote de la cuenta con esos bultos leídos, en `estado`. Devuelve su id.

    Usa la decisión vigente de cada envío o la crea. En los estados cerrados registra un LOTE_DEVOLUCION por
    bulto, congela un acta con su huella y deja las decisiones EN_LOTE; en ANULADO el lote queda sin bultos y
    las decisiones, vigentes. `actor` es un coordinador nuevo si no se pasa."""
    if estado not in _ESTADOS:
        raise ValueError(f"estado de lote desconocido: {estado}")
    actor = actor or crear_actor(s, "coordinador")
    lote: uuid.UUID = s.execute(
        text("insert into app.lotes_devolucion (cuenta_id, abierto_por) values (:c, :u) returning id"),
        {"c": cuenta, "u": actor},
    ).scalar_one()
    p = {"l": lote, "u": actor}
    decisiones: dict[uuid.UUID, uuid.UUID] = {}
    envio_de: dict[uuid.UUID, uuid.UUID] = {}
    for bulto in bultos:
        envio = s.execute(text("select envio_id from app.bultos where id = :b"), {"b": bulto}).scalar_one()
        envio_de[bulto] = envio
        if envio not in decisiones:
            vigente = s.execute(_VIGENTE, {"e": envio}).scalar_one_or_none()
            decisiones[envio] = vigente or sembrar_por_devolver(s, envio, actor)
        s.execute(
            text(
                "insert into app.lote_devolucion_bultos (cuenta_id, lote_id, devolucion_id, envio_id,"
                " bulto_id, leido_por) values (:c, :l, :d, :e, :b, :u)"
            ),
            {**p, "c": cuenta, "d": decisiones[envio], "e": envio, "b": bulto},
        )
    if estado == "ABIERTO":
        return lote
    if estado == "ANULADO":
        s.execute(text("delete from app.lote_devolucion_bultos where lote_id = :l"), p)
        s.execute(_ANULAR, p)
        return lote
    cabecera = s.execute(_CABECERA, p).one()
    payload = {"lote_id": str(lote), "lote_numero": cabecera.numero}
    renglones = []
    for bulto, envio in envio_de.items():
        motivo = _motivo(s, decisiones[envio])
        fila = s.execute(_GUIA_Y_CODIGO, {"b": bulto}).one()
        renglones.append(
            RenglonDevolucion(
                guia=fila.guia, referencia=None, bulto=fila.codigo, motivo=motivo, motivo_crc="Otros"
            )
        )
        ev = nuevo_evento(
            TipoEvento.LOTE_DEVOLUCION,
            ActorTipo.USUARIO,
            actor_id=actor,
            envio_id=envio,
            bulto_id=bulto,
            hora_dispositivo=None,
            payload={**payload, "motivo": motivo, "motivo_crc": "Otros"},
        )
        registrar_evento(s, ev)
    contenido = ContenidoActaDevolucion(
        numero=cabecera.numero,
        cuenta=CuentaDevolucion(id=cuenta, nombre=cabecera.cuenta),
        cerrada_en=cabecera.ahora,
        totales=TotalesDevolucion(envios=len(decisiones), bultos=len(renglones)),
        renglones=renglones,
    ).model_dump(mode="json")
    s.execute(
        _CERRAR,
        {**p, "en": cabecera.ahora, "contenido": json.dumps(contenido), "h": huella(contenido)},
    )
    s.execute(
        text("update app.devoluciones set estado = 'EN_LOTE', lote_id = :l where id = any(:d)"),
        {**p, "d": list(decisiones.values())},
    )
    if estado == "LISTO_PARA_RECOGER":
        s.execute(_LISTO, p)
    elif estado == "CON_SALIDA":
        s.execute(_SALIDA, p)
    return lote


def sembrar_recibo(s: Session, lote: uuid.UUID, bultos: Sequence[uuid.UUID], actor: uuid.UUID) -> None:
    """Recibo del lote por esos bultos, sin los eventos DEVUELTO: el estado de cada bulto lo pone quien
    llama (`llevar_bulto`)."""
    recibo: uuid.UUID = s.execute(
        text(
            "insert into app.recibos_devolucion (cuenta_id, lote_id, recibio_nombre, fecha_recibo,"
            " archivo_ruta, archivo_sha256, archivo_mime, registrado_por)"
            " select cuenta_id, id, 'Quien recibe', current_date, 'prueba/acta.jpg', repeat('0', 64),"
            " 'image/jpeg', :u from app.lotes_devolucion where id = :l returning id"
        ),
        {"l": lote, "u": actor},
    ).scalar_one()
    for bulto in bultos:
        s.execute(
            text(
                "insert into app.recibo_devolucion_bultos (cuenta_id, recibo_id, lote_id, bulto_id)"
                " select cuenta_id, id, lote_id, :b from app.recibos_devolucion where id = :r"
            ),
            {"r": recibo, "b": bulto},
        )


def llevar_bulto(
    s: Session, actores: Actores, envio: uuid.UUID, bulto: uuid.UUID, estado: EstadoOperativo
) -> None:
    """Pone el bulto en `estado` con una CORRECCION (regla 3)."""
    payload = {
        "motivo": "Preparación de la prueba",
        "estado_destino": estado.value,
        "custodia": {"tipo": "BODEGA", "id": str(UBICACION)},
    }
    ev = de_usuario(actores, TipoEvento.CORRECCION, envio_id=envio, bulto_id=bulto, payload=payload)
    registrar_evento(s, ev)
