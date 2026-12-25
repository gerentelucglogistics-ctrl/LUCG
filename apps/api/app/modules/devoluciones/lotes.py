"""El lote de devolución como documento: abrir, cerrar, anular y editar la referencia (fase 4.1, D-07, D-08,
D-10, D-17; ADR-035 §4 y §5). Los bultos se leen en `lecturas.py`.

Solo cerrar registra eventos: un LOTE_DEVOLUCION por bulto, todos o ninguno, con el lote y sus envíos
bloqueados y todo releído (D-08). En la misma transacción se congela el acta con su huella.

El PDF del acta lo genera el worker (`procesar_lote`) desde el contenido congelado.

Candados: el lote `for update` es el primer candado de negocio de toda escritura sobre uno existente
(`bloquear_lote`, con espera limitada: `candados.py`), y después van los envíos. Nunca `for share`: dos
lectores que quisieran subirlo a exclusivo se bloquearían entre sí. El worker no lo toma: solo fija el PDF.
"""

import hashlib
import json
import uuid
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Row, text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente
from app.core.restricciones import savepoint
from app.modules.cuentas.errores import CuentaNoEncontrada
from app.modules.devoluciones import consulta
from app.modules.devoluciones.candados import tomar_candado
from app.modules.devoluciones.contenido import (
    ContenidoActaDevolucion,
    CuentaDevolucion,
    RenglonDevolucion,
    TotalesDevolucion,
)
from app.modules.devoluciones.errores import (
    CuentaSinDevoluciones,
    LoteCambio,
    LoteNoAbierto,
    LoteNoEncontrado,
    LoteTerminado,
    LoteVacio,
    LoteYaAbierto,
)
from app.modules.devoluciones.esquemas import AbrirLoteIn, LoteResumenOut
from app.modules.devoluciones.motivos import describir_motivo
from app.modules.devoluciones.pdf import renderizar_acta_devolucion
from app.modules.envios.devolucion import PARAMETROS_RIGE, RIGE
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.recepcion.contenido import huella

OBJETO_LOTE = "lote_devolucion"
#: Tope de bultos por lote (ADR-035 §4): en dev, cada bulto cuesta 55 ms al cerrar y 62 ms al recibir. Con 250
#: son unos 16 s; con 500, el recibo pasaría de 30 s. La medición local se repite con
#: `MEDIR_LOTE=1 uv run pytest -s tests/devoluciones/test_tope_lote.py -k medir`.
MAX_BULTOS_LOTE = 250
#: Ids de los eventos del cierre: `uuid5(NAMESPACE_DEVOLUCIONES, "<lote>:<bulto>")`. No salen de la clave: un
#: bulto tiene a lo sumo un LOTE_DEVOLUCION por lote.
NAMESPACE_DEVOLUCIONES = uuid.uuid5(uuid.NAMESPACE_URL, "lucg/devoluciones")

_CUENTA_EXISTE = text("select exists (select 1 from app.cuentas where id = :c)")
_HAY_POR_DEVOLVER = text(
    f"select exists (select 1 from app.devoluciones d where d.cuenta_id = :c and {RIGE})"  # noqa: S608 (constantes)
)
# Al abrir no hay lote que bloquear todavía: la cuenta hace de candado.
_BLOQUEAR_APERTURA = text("select pg_advisory_xact_lock(hashtextextended(:k, 0))")
_ABIERTO = text("select id, numero from app.lotes_devolucion where cuenta_id = :c and estado = 'ABIERTO'")
_INSERTAR = text(
    "insert into app.lotes_devolucion (cuenta_id, referencia_aliado, abierto_por)"
    " values (:c, :ref, :u) returning id, numero"
)
_BLOQUEAR = text(
    "select estado, cuenta_id, referencia_aliado from app.lotes_devolucion where id = :l for update"
)
_VACIAR = text("delete from app.lote_devolucion_bultos where lote_id = :l returning id")
_ANULAR = text(
    "update app.lotes_devolucion set estado = 'ANULADO', anulado_por = :u, anulado_en = now(),"
    " motivo_anulacion = :m where id = :l"
)
# En orden de id: dos escrituras con envíos en común no se cruzan.
_BLOQUEAR_ENVIOS = text(
    "select id from app.envios where id in"
    " (select envio_id from app.lote_devolucion_bultos where lote_id = :l) order by id for update"
)
_AHORA = text("select clock_timestamp()")
# Todo en un solo update: el trigger de 0029 congela el lote al salir de ABIERTO.
_CERRAR = text(
    "update app.lotes_devolucion set estado = 'CERRADO', contenido = cast(:contenido as jsonb), huella = :h,"
    " cerrado_por = :u, cerrado_en = :en where id = :l"
)
_DECISIONES_EN_LOTE = text(
    "update app.devoluciones set estado = 'EN_LOTE', lote_id = :l where id in"
    " (select devolucion_id from app.lote_devolucion_bultos where lote_id = :l)"
)
_REFERENCIA = text("update app.lotes_devolucion set referencia_aliado = :ref where id = :l")


def bloquear_lote(s: Session, lote_id: uuid.UUID) -> Row[Any]:
    """Toma el lote `for update` y devuelve su estado guardado, cuenta y referencia (404 si no existe; 409
    LOTE_OCUPADO si otra operación no lo suelta a tiempo)."""
    fila = tomar_candado(s, _BLOQUEAR, {"l": lote_id})
    if fila is None:
        raise LoteNoEncontrado()
    return fila


def bloquear_lote_abierto(s: Session, lote_id: uuid.UUID) -> Row[Any]:
    """`bloquear_lote` que exige el lote ABIERTO (409 LOTE_NO_ABIERTO)."""
    fila = bloquear_lote(s, lote_id)
    if fila.estado != "ABIERTO":
        raise LoteNoAbierto()
    return fila


def _una_vez(
    s: Session,
    principal: Principal,
    *,
    lote_id: uuid.UUID,
    ambito: str,
    clave: str,
    cuerpo: Mapping[str, Any],
    ejecutar: Callable[[uuid.UUID], LoteResumenOut],
) -> LoteResumenOut:
    """Contexto, candado, actor e idempotencia de una escritura sobre un lote que existe (404 si no).

    El lote antes que la clave: un reenvío que llega con la primera petición en curso la espera y encuentra su
    respuesta guardada, en vez de un error por algo que sí se hizo."""
    fijar_contexto(s, principal)
    bloquear_lote(s, lote_id)
    return _idempotente(s, principal, ambito=ambito, clave=clave, cuerpo=cuerpo, ejecutar=ejecutar)


def _idempotente(
    s: Session,
    principal: Principal,
    *,
    ambito: str,
    clave: str,
    cuerpo: Mapping[str, Any],
    ejecutar: Callable[[uuid.UUID], LoteResumenOut],
) -> LoteResumenOut:
    actor = uuid.UUID(principal.user_id)
    respuesta = idempotente(
        s, ambito=ambito, clave=clave, cuerpo=cuerpo, ejecutar=lambda: ejecutar(actor).model_dump(mode="json")
    )
    return LoteResumenOut.model_validate(respuesta)


def abrir_lote(s: Session, principal: Principal, *, datos: AbrirLoteIn, clave: str) -> LoteResumenOut:
    """Abre el lote de una cuenta con envíos por devolver (404 CUENTA_NO_ENCONTRADA; 409 LOTE_YA_ABIERTO o
    CUENTA_SIN_DEVOLUCIONES). Uno abierto por cuenta."""
    fijar_contexto(s, principal)
    # Antes que la clave, como en `_una_vez`.
    tomar_candado(s, _BLOQUEAR_APERTURA, {"k": f"devoluciones.lote.abrir:{datos.cuenta_id}"})
    return _idempotente(
        s,
        principal,
        ambito="devoluciones.lote.abrir",
        clave=clave,
        cuerpo=datos.model_dump(mode="json"),
        ejecutar=lambda actor: _abrir(s, actor, datos),
    )


def _ya_abierto(s: Session, cuenta_id: uuid.UUID) -> LoteYaAbierto:
    abierto = s.execute(_ABIERTO, {"c": cuenta_id}).one()
    return LoteYaAbierto(abierto.id, abierto.numero)


def _abrir(s: Session, actor: uuid.UUID, datos: AbrirLoteIn) -> LoteResumenOut:
    cuenta = datos.cuenta_id
    if not s.execute(_CUENTA_EXISTE, {"c": cuenta}).scalar_one():
        raise CuentaNoEncontrada()
    # Antes que las devoluciones: con un lote abierto, ese es el aviso útil aunque ya no quede nada por leer.
    if s.execute(_ABIERTO, {"c": cuenta}).one_or_none() is not None:
        raise _ya_abierto(s, cuenta)
    if not s.execute(_HAY_POR_DEVOLVER, {"c": cuenta, **PARAMETROS_RIGE}).scalar_one():
        raise CuentaSinDevoluciones()
    # El candado ya pone en fila dos aperturas; el índice es la segunda defensa. El abierto se
    # consulta ya fuera del savepoint.
    with savepoint(s, "lotes_devolucion_uno_abierto", lambda: _ya_abierto(s, cuenta)):
        fila = s.execute(_INSERTAR, {"c": cuenta, "ref": datos.referencia_aliado, "u": actor}).one()
    auditar(
        s,
        actor_id=actor,
        accion="LOTE_DEVOLUCION_ABIERTO",
        objeto=OBJETO_LOTE,
        objeto_id=fila.id,
        antes=None,
        despues={"numero": fila.numero, **datos.model_dump(mode="json")},
        motivo=None,
    )
    return consulta.resumen(s, fila.id)


def cerrar_lote(s: Session, principal: Principal, *, lote_id: uuid.UUID, clave: str) -> LoteResumenOut:
    """Cierra un lote ABIERTO: un LOTE_DEVOLUCION por bulto y el acta congelada, o nada (404; 409
    LOTE_NO_ABIERTO, LOTE_VACIO o LOTE_CAMBIO con `extra.bultos`). Misma clave: misma respuesta."""
    return _una_vez(
        s,
        principal,
        lote_id=lote_id,
        ambito="devoluciones.lote.cerrar",
        clave=clave,
        cuerpo={"lote_id": str(lote_id)},
        ejecutar=lambda actor: _cerrar(s, actor, lote_id),
    )


def _cerrar(s: Session, actor: uuid.UUID, lote_id: uuid.UUID) -> LoteResumenOut:
    cuenta_id = bloquear_lote_abierto(s, lote_id).cuenta_id
    s.execute(_BLOQUEAR_ENVIOS, {"l": lote_id})
    # Releído con todo bloqueado: desde aquí nadie cambia los bultos ni las decisiones del lote.
    if consulta.cifras(s, lote_id, cuenta_id)["en_lote"] == 0:
        raise LoteVacio()
    if impedidos := consulta.impedimentos(s, lote_id, cuenta_id):
        raise LoteCambio(impedidos)
    lote = consulta.resumen(s, lote_id)
    cerrada_en = s.execute(_AHORA).scalar_one()
    bultos = consulta.bultos_del_acta(s, lote_id)
    renglones = []
    for b in bultos:
        motivo = describir_motivo(b.motivo_origen, b.motivo_codigo, b.motivo_nombre, b.motivo_alias)
        registrar_evento(
            s,
            EventoNuevo(
                id=uuid.uuid5(NAMESPACE_DEVOLUCIONES, f"{lote_id}:{b.bulto_id}"),
                envio_id=b.envio_id,
                bulto_id=b.bulto_id,
                tipo=TipoEvento.LOTE_DEVOLUCION,
                actor_tipo=ActorTipo.USUARIO,
                actor_id=actor,
                payload={
                    "lote_id": str(lote_id),
                    "lote_numero": lote.numero,
                    "motivo": motivo.nombre,
                    "motivo_crc": motivo.crc,
                },
            ),
        )
        renglones.append(
            RenglonDevolucion(
                guia=b.guia,
                referencia=b.referencia,
                bulto=consulta.codigo_de(b, b.guia),
                motivo=motivo.nombre,
                motivo_crc=motivo.crc,
            )
        )
    contenido = ContenidoActaDevolucion(
        numero=lote.numero,
        cuenta=CuentaDevolucion(id=cuenta_id, nombre=lote.cuenta),
        cerrada_en=cerrada_en,
        totales=TotalesDevolucion(envios=len({b.envio_id for b in bultos}), bultos=len(bultos)),
        renglones=renglones,
    ).model_dump(mode="json")
    sello = huella(contenido)
    s.execute(
        _CERRAR,
        {"l": lote_id, "contenido": json.dumps(contenido), "h": sello, "u": actor, "en": cerrada_en},
    )
    s.execute(_DECISIONES_EN_LOTE, {"l": lote_id})
    auditar(
        s,
        actor_id=actor,
        accion="LOTE_DEVOLUCION_CERRADO",
        objeto=OBJETO_LOTE,
        objeto_id=lote_id,
        antes={"estado": "ABIERTO"},
        despues={"estado": "CERRADO", "huella": sello, "totales": contenido["totales"]},
        motivo=None,
    )
    return consulta.resumen(s, lote_id)


def anular_lote(
    s: Session, principal: Principal, *, lote_id: uuid.UUID, motivo: str, clave: str
) -> LoteResumenOut:
    """Anula un lote ABIERTO: saca sus bultos y los envíos siguen por devolver (404; 409 LOTE_NO_ABIERTO)."""
    return _una_vez(
        s,
        principal,
        lote_id=lote_id,
        ambito="devoluciones.lote.anular",
        clave=clave,
        cuerpo={"lote_id": str(lote_id), "motivo": motivo},
        ejecutar=lambda actor: _anular(s, actor, lote_id, motivo),
    )


def _anular(s: Session, actor: uuid.UUID, lote_id: uuid.UUID, motivo: str) -> LoteResumenOut:
    bloquear_lote_abierto(s, lote_id)
    quitados = len(s.execute(_VACIAR, {"l": lote_id}).all())  # antes del estado: el trigger exige ABIERTO
    s.execute(_ANULAR, {"l": lote_id, "u": actor, "m": motivo})
    # El motivo queda solo en el lote, como el de cancelar una decisión.
    auditar(
        s,
        actor_id=actor,
        accion="LOTE_DEVOLUCION_ANULADO",
        objeto=OBJETO_LOTE,
        objeto_id=lote_id,
        antes={"estado": "ABIERTO"},
        despues={"estado": "ANULADO", "bultos_quitados": quitados},
        motivo=None,
    )
    return consulta.resumen(s, lote_id)


def cambiar_referencia(
    s: Session, principal: Principal, *, lote_id: uuid.UUID, referencia: str | None, clave: str
) -> LoteResumenOut:
    """Cambia o borra la referencia de devolución del aliado (D-17), que no entra en la huella (404; 409
    LOTE_TERMINADO)."""
    return _una_vez(
        s,
        principal,
        lote_id=lote_id,
        ambito="devoluciones.lote.referencia",
        clave=clave,
        cuerpo={"lote_id": str(lote_id), "referencia_aliado": referencia},
        ejecutar=lambda actor: _cambiar_referencia(s, actor, lote_id, referencia),
    )


def _cambiar_referencia(
    s: Session, actor: uuid.UUID, lote_id: uuid.UUID, referencia: str | None
) -> LoteResumenOut:
    antes = bloquear_lote(s, lote_id).referencia_aliado
    if consulta.resumen(s, lote_id).estado in consulta.ESTADOS_TERMINADOS:
        raise LoteTerminado()
    s.execute(_REFERENCIA, {"l": lote_id, "ref": referencia})
    auditar(
        s,
        actor_id=actor,
        accion="LOTE_DEVOLUCION_REFERENCIA",
        objeto=OBJETO_LOTE,
        objeto_id=lote_id,
        antes={"referencia_aliado": antes},
        despues={"referencia_aliado": referencia},
        motivo=None,
    )
    return consulta.resumen(s, lote_id)


# --- PDF del acta, en el worker (D-10) ------------------------------------------------------------------

#: Margen antes de reprocesar un lote sin PDF: su job (encolado al cerrar) puede seguir en curso.
ESPERA_REPROCESO = timedelta(minutes=10)
_LOTE_JOB = text("select cuenta_id, contenido, huella, pdf_sha256 from app.lotes_devolucion where id = :l")
_FIJAR_PDF = text(
    "update app.lotes_devolucion set pdf_ruta = :ruta, pdf_sha256 = :sha where id = :l and pdf_sha256 is null"
)
_NOTIFICACIONES_PENDIENTES = text(
    "select id from app.notificaciones where lote_devolucion_id = :l and estado = 'PENDIENTE'"
    " order by creado_en, id"
)
_SIN_PDF = text(
    "select id from app.lotes_devolucion where pdf_sha256 is null and contenido is not null"
    " and cerrado_en <= :limite order by cerrado_en, id"
)


def ruta_pdf(cuenta_id: uuid.UUID, lote_id: uuid.UUID) -> str:
    """Ruta en el bucket de actas, con prefijo propio: el bucket ya tiene las actas de recepción y conteos."""
    return f"devoluciones/actas/{cuenta_id}/{lote_id}.pdf"


def procesar_lote(s: Session, lote_id: uuid.UUID) -> list[uuid.UUID]:
    """Genera y sube el PDF del acta y fija su ruta y su sha una sola vez; reanudable. Devuelve los ids de las
    notificaciones PENDIENTE del lote, para encolar su envío.

    Un lote inexistente o sin acta es no-op. El contenido se verifica contra su huella antes de imprimir.
    """
    fijar_contexto(s, None)
    lote = s.execute(_LOTE_JOB, {"l": lote_id}).one_or_none()
    if lote is None or lote.contenido is None:
        s.rollback()
        return []
    consulta.verificar_huella(lote_id, lote.contenido, lote.huella)
    s.commit()  # sin transacción abierta mientras se imprime y se sube

    ruta = sha = None
    if lote.pdf_sha256 is None:
        # Determinista: el mismo contenido da los mismos bytes, así que reintentar la subida es inocuo.
        datos = renderizar_acta_devolucion(lote.contenido, lote.huella)
        ruta = ruta_pdf(lote.cuenta_id, lote_id)
        storage.subir(get_settings().storage_bucket_actas, ruta, datos, "application/pdf")
        sha = hashlib.sha256(datos).hexdigest()
    fijar_contexto(s, None)
    if sha is not None:
        s.execute(_FIJAR_PDF, {"l": lote_id, "ruta": ruta, "sha": sha})
    pendientes = list(s.execute(_NOTIFICACIONES_PENDIENTES, {"l": lote_id}).scalars())
    s.commit()
    return pendientes


def lotes_sin_pdf(s: Session, *, ahora: datetime) -> list[uuid.UUID]:
    """Lotes cerrados hace más de ESPERA_REPROCESO que aún no tienen PDF: un encolado perdido tras el commit o
    un job que agotó sus reintentos. No confirma."""
    fijar_contexto(s, None)
    return list(s.execute(_SIN_PDF, {"limite": ahora - ESPERA_REPROCESO}).scalars())
