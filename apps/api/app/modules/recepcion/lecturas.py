"""Recepción por escaneo contra una relación de llegada (D-05, D-07, D-09, D-14; R31; ADR-024).

Cada lectura recibe al instante un bulto con su RECEPCION_ESCANEO (actor USUARIO = el operador, custodia
BODEGA en la bodega principal activa, `hora_dispositivo` conservada). Todo evento pasa por `registrar_evento`
(regla 3): este módulo nunca escribe en app.eventos, app.envios ni app.bultos; solo cambia el estado de las
relaciones.

Orden de una lectura (RESEARCH 2.3.1, Patrón 2; Pitfalls 3 y 4 de 2.3), en la transacción de la sesión:
1. La relación de la sesión debe estar lista para recibir (`recibe`: no IMPORTANDO ni FALLIDA, ni una de
   captura CERRADA, ADR-027 §4).
2. `_identificar` con la cuenta de la relación (D-03, ADR-026, ADR-027): una etiqueta LUCG (`<guía>-NN`)
   señala primero su bulto único; si no lo es, una sola consulta de candidatos (código de
   bulto, referencia externa o guía LUCG, cada uno con su relación). La relación de la sesión primero, en
   cualquier estado del bulto; si no lo tiene, las otras relaciones de la cuenta que reciben, eligiendo solo
   el único por recibir (varios → AMBIGUO). Nivel bulto antes que nivel envío. Lo de otra cuenta o de una
   relación que no recibe es NO_ENCONTRADO, sin detalles (T-2.3-45). No usa el resolvedor de la consola (R10).
3. Candados en orden fijo: las relaciones implicadas (`FOR UPDATE`, por id) y después el envío (`FOR UPDATE`;
   `registrar_evento` vuelve a tomarlo sin problema). El bulto se relee con el envío bloqueado: dos lecturas
   concurrentes de la misma referencia reciben bultos distintos.
4. Nivel bulto: ese bulto. Referencia o guía LUCG: si los bultos del envío traen código propio,
   LEER_CODIGO_BULTO sin eventos (D-05, ME-01: hay que leer el rótulo de la caja); si no, el primer bulto por
   recibir de la relación por (codigo, id).
5. Un bulto de otra relación de la cuenta se recibe en esa (RECIBIDO_OTRA_RELACION); una relación CERRADA que
   recibe vuelve a EN_RECEPCION (acta complementaria, ADR-024).
6. Con `danado`, DIFERENCIA_RECEPCION en la misma transacción (D-09); sobre un bulto ya recibido identificado
   por su código, solo la diferencia.

La `Idempotency-Key` de cada escritura se resuelve con `ejecutar_idempotente` dentro de un savepoint: si otra
petición con la misma clave guardó primero, lo hecho aquí se deshace y se devuelve la respuesta guardada.
"""

import hashlib
import re
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.db import fijar_contexto
from app.core.idempotency import ejecutar_idempotente
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.resolver import LONGITUD_MAXIMA, MAX_CANDIDATOS
from app.modules.envios.servicio import registrar_evento
from app.modules.etiquetas.codigo import codigo_mostrado, leer_etiqueta
from app.modules.recepcion import relaciones
from app.modules.recepcion.errores import (
    BultoFueraDeRelacion,
    CausaInvalida,
    CodigoEsperado,
    FotoDemasiadoGrande,
    FotoInvalida,
    FotoNoEncontrada,
    FotoObligatoria,
    LecturaEnActa,
    LecturaNoAnulable,
    OrigenInvalido,
    RelacionNoAbierta,
    RelacionNoEncontrada,
)
from app.modules.recepcion.esquemas import (
    CandidatoLecturaOut,
    DanoIn,
    EstadoRecepcionOut,
    LecturaOut,
    LecturaRecienteOut,
    ResultadoLectura,
    SobranteCreadoOut,
    SobranteOut,
)
from app.modules.recepcion.relaciones import avance

#: Orígenes de una novedad (docs/dominio/catalogos.md; B-05: aliado y tercero se registran como EXTERNO).
ORIGENES = frozenset({"DESTINATARIO", "REMITENTE", "EXTERNO", "LUCG", "OTRO"})
#: Estados de bulto que todavía no llegaron a LUCG (los mismos del avance).
POR_RECIBIR = ("GUIA_CREADA", "PENDIENTE_RECOGIDA", "EN_TRANSITO_A_LUCG")
#: Estados de una relación que admiten recepción (una CERRADA por archivo vuelve a EN_RECEPCION, ADR-024;
#: una de captura CERRADA no recibe: la regla completa es `recibe`).
RECIBEN = frozenset({"ABIERTA", "EN_RECEPCION", "CERRADA"})
#: Estados de una relación que anuncian sus bultos aunque ya estén recibidos (no admiten sobrante, D-08).
_ANUNCIAN = frozenset({"IMPORTANDO", "ABIERTA", "EN_RECEPCION"})
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_AMBITO_LECTURAS = "recepcion.lecturas"
_AMBITO_SOBRANTES = "recepcion.sobrantes"
_AMBITO_ANULACIONES = "recepcion.anulaciones"
#: Tope de una foto (el mismo `file_size_limit` del bucket evidencias) y su firma JPEG.
MAX_BYTES_FOTO = 512 * 1024
_FIRMA_JPEG = b"\xff\xd8\xff"
#: Vigencia de la URL firmada de una foto (T-2.3-16, T-2.3-47).
SEGUNDOS_URL_FOTO = 300
#: Estados de un bulto cuya lectura se puede deshacer (recibido y todavía sin clasificar).
_ANULABLES = ("RECIBIDO_BODEGA", "CON_DIFERENCIA_RECEPCION")
#: Últimas lecturas que muestra la sesión de recepción.
ULTIMAS_LECTURAS = 20


# --- utilidades ----------------------------------------------------------------------------------


def _idempotente(
    s: Session,
    *,
    ambito: str,
    clave: str | None,
    cuerpo: Mapping[str, Any],
    ejecutar: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    """`ejecutar_idempotente` en un savepoint (regla 4). Sin clave ejecuta sin más.

    Si otra petición con la misma clave guardó su respuesta primero (carrera), lo escrito aquí se deshace: una
    misma lectura reenviada nunca registra dos eventos.
    """
    if clave is None:
        return ejecutar()
    punto = s.begin_nested()
    hecho: list[dict[str, Any]] = []

    def _ejecutar() -> dict[str, Any]:
        hecho.append(ejecutar())
        return hecho[0]

    try:
        respuesta = ejecutar_idempotente(s, ambito=ambito, clave=clave, cuerpo=cuerpo, ejecutar=_ejecutar)
    except BaseException:
        punto.rollback()
        raise
    if hecho and respuesta is not hecho[0]:
        punto.rollback()
    else:
        punto.commit()
    return respuesta


def recibe(estado: str, origen: str) -> bool:
    """Si una relación en `estado` admite recepción (lecturas, sobrantes, anulaciones). Única definición.

    Una relación por archivo CERRADA sigue recibiendo y vuelve a EN_RECEPCION (ADR-024); una de captura
    CERRADA no (ADR-027 §4): reabrirla chocaría con otra captura abierta de la cuenta.
    """
    return estado in RECIBEN and not (origen == "CAPTURA" and estado == "CERRADA")


def relacion_de_sesion(s: Session, relacion_id: uuid.UUID) -> RowMapping:
    """La relación (404 si no existe o no es visible) lista para recibir (409 RELACION_NO_ABIERTA si no)."""
    fila = (
        s.execute(
            text("select id, cuenta_id, estado, origen from app.relaciones where id = :id"),
            {"id": relacion_id},
        )
        .mappings()
        .one_or_none()
    )
    if fila is None:
        raise RelacionNoEncontrada()
    if not recibe(fila["estado"], fila["origen"]):
        raise RelacionNoAbierta()
    return fila


def bloquear_relaciones(s: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, bool]:
    """FOR UPDATE de las relaciones, en orden de id (sin interbloqueos entre sesiones); id → si recibe."""
    filas = s.execute(
        text("select id, estado, origen from app.relaciones where id = any(:ids) order by id for update"),
        {"ids": sorted(ids)},
    ).all()
    return {uuid.UUID(str(f.id)): recibe(f.estado, f.origen) for f in filas}


def abrir_recepcion(s: Session, relacion_id: uuid.UUID) -> None:
    """La relación que recibe pasa a EN_RECEPCION (desde ABIERTA o, si llegó tarde, desde CERRADA)."""
    s.execute(
        text(
            "update app.relaciones set estado = 'EN_RECEPCION'"
            " where id = :id and estado in ('ABIERTA', 'CERRADA')"
        ),
        {"id": relacion_id},
    )


def bodega_principal(s: Session) -> uuid.UUID | None:
    """Bodega principal activa (custodia BODEGA APARTADO); sin ella `registrar_evento` rechaza la custodia."""
    bodega = s.execute(text("select id from app.bodegas where principal and activo")).scalar_one_or_none()
    return None if bodega is None else uuid.UUID(str(bodega))


def ruta_foto(cuenta_id: uuid.UUID, sha256: str) -> str:
    """`recepcion/{cuenta}/{sha256}.jpg` en el bucket evidencias (la arma el servidor, nunca el cliente)."""
    return f"recepcion/{cuenta_id}/{sha256}.jpg"


def exigir_foto(cuenta_id: uuid.UUID, foto_id: str) -> None:
    """La foto existe en Storage para la cuenta; FOTO_NO_ENCONTRADA si el id no es un sha256 o no está."""
    if not _SHA256.fullmatch(foto_id):
        raise FotoNoEncontrada()
    try:
        storage.descargar(get_settings().storage_bucket_evidencias, ruta_foto(cuenta_id, foto_id))
    except storage.ObjetoNoEncontrado:
        raise FotoNoEncontrada() from None


def _validar_dano(s: Session, cuenta_id: uuid.UUID, danado: DanoIn) -> None:
    """D-09: causa activa del catálogo, origen permitido y foto obligatoria que exista en Storage."""
    activa = s.execute(
        text("select exists (select 1 from app.causas_novedad where codigo = :c and activo)"),
        {"c": danado.causa},
    ).scalar_one()
    if not activa:
        raise CausaInvalida()
    if danado.origen not in ORIGENES:
        raise OrigenInvalido()
    if danado.foto_id is None:
        raise FotoObligatoria()
    exigir_foto(cuenta_id, danado.foto_id)


# --- identificación de lo leído (D-03, ME-06; ADR-026) ---------------------------------------------

# Candidatos de lo leído dentro de la cuenta de la relación (además de la RLS; T-2.3.1-09): un bulto por su
# código o los bultos de un envío por su referencia externa o su guía LUCG, cada uno con la relación que lo
# anunció. Un código puede repetirse entre relaciones de la cuenta (0018), así que nunca se espera una fila.
_CANDIDATOS = text(
    "with n as ("
    "  select 'bulto' as nivel, b.envio_id, b.id as bulto_id from app.bultos b"
    "   where b.cuenta_id = :c and b.codigo = :v"
    "  union all"
    "  select 'envio', x.envio_id, null::uuid from app.referencias_externas x"
    "   where x.cuenta_id = :c and x.valor = :v"
    "  union all"
    "  select 'envio', e.id, null::uuid from app.envios e where e.cuenta_id = :c and e.guia_lucg = :v"
    ")"
    " select distinct n.nivel, rb.relacion_id, r.estado as estado_relacion, r.fecha_anunciada, rb.cuenta_id,"
    "  rb.envio_id, rb.bulto_id, rb.posicion, b.estado::text as estado_bulto, rb.codigo_propio, e.guia_lucg,"
    "  e.estado_operativo::text as estado_operativo"
    " from n join app.relacion_bultos rb"
    "   on rb.envio_id = n.envio_id and (n.bulto_id is null or rb.bulto_id = n.bulto_id)"
    " join app.relaciones r on r.id = rb.relacion_id"
    " join app.bultos b on b.id = rb.bulto_id"
    " join app.envios e on e.id = rb.envio_id"
    " order by r.fecha_anunciada, e.guia_lucg, rb.posicion"
)


# El bulto de una etiqueta LUCG (ADR-027): guía y posición en la cuenta (filtro explícito además de la RLS,
# T-2.4-18), con las mismas columnas que `_CANDIDATOS`. Un bulto puede estar en más de una relación.
_ETIQUETA = text(
    "select 'bulto' as nivel, rb.relacion_id, r.estado as estado_relacion, r.fecha_anunciada, rb.cuenta_id,"
    " rb.envio_id, rb.bulto_id, rb.posicion, b.estado::text as estado_bulto, rb.codigo_propio, e.guia_lucg,"
    " e.estado_operativo::text as estado_operativo"
    " from app.envios e join app.relacion_bultos rb on rb.envio_id = e.id"
    " join app.relaciones r on r.id = rb.relacion_id"
    " join app.bultos b on b.id = rb.bulto_id"
    " where e.cuenta_id = :c and rb.cuenta_id = :c and e.guia_lucg = :g and rb.posicion = :p"
    " order by r.fecha_anunciada, rb.relacion_id"
)


@dataclass(frozen=True)
class Identificacion:
    """Lo leído señala un envío de la relación `destino`: un bulto (nivel bulto) o el envío (nivel envío).

    `codigo_propio` dice si los bultos del envío traen el código impreso por la cuenta (D-05, ME-01).
    """

    envio_id: uuid.UUID
    bulto_id: uuid.UUID | None
    destino: uuid.UUID
    codigo_propio: bool
    guia_lucg: str


@dataclass(frozen=True)
class Terminal:
    """La lectura termina sin recibir nada (NO_ENCONTRADO, AMBIGUO o YA_RECIBIDO) y sin eventos."""

    resultado: ResultadoLectura
    datos: dict[str, Any] = field(default_factory=dict)


def _candidatos(s: Session, cuenta_id: uuid.UUID, codigo: str) -> list[RowMapping]:
    return list(s.execute(_CANDIDATOS, {"c": cuenta_id, "v": codigo}).mappings().all())


def _por_etiqueta(
    s: Session, cuenta_id: uuid.UUID, codigo: str, relacion_id: uuid.UUID | None = None
) -> RowMapping | None:
    """El bulto de la cuenta que señala una etiqueta LUCG (ADR-027); None si no es etiqueta o no existe.

    Si el bulto está en varias relaciones: la de la sesión, si no la primera que recibe, si no la primera.
    """
    etiqueta = leer_etiqueta(codigo)
    if etiqueta is None:
        return None
    guia, posicion = etiqueta
    filas = s.execute(_ETIQUETA, {"c": cuenta_id, "g": guia, "p": posicion}).mappings().all()
    for elegible in (
        lambda f: f["relacion_id"] == relacion_id,
        lambda f: f["estado_relacion"] in RECIBEN,
        lambda f: True,
    ):
        fila = next((f for f in filas if elegible(f)), None)
        if fila is not None:
            return fila
    return None


def _ambiguo(filas: list[RowMapping]) -> Terminal:
    """AMBIGUO con un candidato por fila (ya vienen en orden de fecha anunciada y guía), sin escribir.

    Como mucho `MAX_CANDIDATOS`, el mismo tope del resolvedor de la consola. Un candidato de nivel bulto lleva
    su `bulto_id` y su `posicion`, para etiquetar a pedido el que corresponda (D-08).
    """
    candidatos = [
        CandidatoLecturaOut(
            envio_id=f["envio_id"],
            cuenta_id=f["cuenta_id"],
            guia_lucg=f["guia_lucg"],
            estado_operativo=f["estado_operativo"],
            relacion_id=f["relacion_id"],
            fecha_anunciada=f["fecha_anunciada"],
            bulto_id=f["bulto_id"] if f["nivel"] == "bulto" else None,
            posicion=f["posicion"] if f["nivel"] == "bulto" else None,
        )
        for f in filas[:MAX_CANDIDATOS]
    ]
    return Terminal("AMBIGUO", {"candidatos": candidatos})


def _unicas(filas: list[RowMapping], clave: str) -> list[RowMapping]:
    """La primera fila por `clave` (bulto_id o envio_id), conservando el orden."""
    vistas: dict[Any, RowMapping] = {}
    for f in filas:
        vistas.setdefault(f[clave], f)
    return list(vistas.values())


def _identificacion(f: RowMapping, *, bulto: bool) -> Identificacion:
    return Identificacion(
        envio_id=uuid.UUID(str(f["envio_id"])),
        bulto_id=uuid.UUID(str(f["bulto_id"])) if bulto else None,
        destino=uuid.UUID(str(f["relacion_id"])),
        codigo_propio=bool(f["codigo_propio"]),
        guia_lucg=str(f["guia_lucg"]),
    )


def _identificar(
    s: Session, cuenta_id: uuid.UUID, relacion_id: uuid.UUID, codigo: str
) -> Identificacion | Terminal:
    """Qué bulto o envío señala lo leído en la sesión de `relacion_id` (D-03, ADR-026). Sin candados.

    0. Una etiqueta LUCG de la cuenta (ADR-027) señala un bulto único, antes que cualquier otro nivel y nunca
       AMBIGUO: el de la sesión, o el de otra relación que recibe; en una que no recibe, NO_ENCONTRADO.
    1. La relación de la sesión primero, en cualquier estado del bulto: un doble escaneo o el daño de un bulto
       ya recibido caen en el de la sesión, nunca en el homónimo de otra relación (Pitfall 2).
    2. Si la sesión no lo tiene, las otras relaciones de la cuenta que reciben (ABIERTA, EN_RECEPCION,
       CERRADA); lo que solo está en una IMPORTANDO o FALLIDA, o en otra cuenta, es NO_ENCONTRADO.
    3. Dentro del alcance, nivel bulto (código) antes que nivel envío (referencia o guía LUCG).
    4. Fuera de la sesión, entre homónimos se elige solo el único por recibir; varios → AMBIGUO; ninguno →
       YA_RECIBIDO (un solo candidato se identifica tal cual, como en 2.3).
    5. Nivel envío: un valor puede señalar varios envíos (la unicidad de referencias es por cuenta, tipo y
       valor) → AMBIGUO, un candidato por envío.
    """
    etiqueta = _por_etiqueta(s, cuenta_id, codigo, relacion_id)
    if etiqueta is not None:
        if etiqueta["relacion_id"] == relacion_id or etiqueta["estado_relacion"] in RECIBEN:
            return _identificacion(etiqueta, bulto=True)
        return Terminal("NO_ENCONTRADO")

    filas = _candidatos(s, cuenta_id, codigo)
    alcance = [f for f in filas if f["relacion_id"] == relacion_id]
    en_sesion = bool(alcance)
    if not en_sesion:
        alcance = [f for f in filas if f["estado_relacion"] in RECIBEN]
    if not alcance:
        return Terminal("NO_ENCONTRADO")

    bultos = _unicas([f for f in alcance if f["nivel"] == "bulto"], "bulto_id")
    if bultos:
        if len(bultos) == 1:
            return _identificacion(bultos[0], bulto=True)
        if en_sesion:
            # Defensa: no debería ocurrir. Antes de 0018 los códigos eran únicos por cuenta y la plantilla
            # rechaza un código repetido en otra fila (CODIGO_EN_OTRA_FILA); si aparece, no se elige.
            return _ambiguo(bultos)
        por_recibir = [f for f in bultos if f["estado_bulto"] in POR_RECIBIR]
        if len(por_recibir) == 1:
            return _identificacion(por_recibir[0], bulto=True)
        if por_recibir:
            return _ambiguo(por_recibir)
        primero = bultos[0]
        datos = {"relacion_id": primero["relacion_id"], "envio_id": primero["envio_id"]}
        return Terminal("YA_RECIBIDO", datos)

    envios = _unicas(alcance, "envio_id")
    if len(envios) > 1:
        return _ambiguo(envios)
    return _identificacion(envios[0], bulto=False)


def codigo_esperado(
    s: Session, cuenta_id: uuid.UUID, codigo: str, relacion_id: uuid.UUID | None = None
) -> bool:
    """True si `codigo` es de un bulto que una relación de la cuenta espera: no admite sobrante (D-08, ME-05).

    Usa los mismos candidatos y la misma prioridad que la lectura (así lectura y sobrante nunca discrepan).
    Una etiqueta LUCG de un bulto de la cuenta siempre es esperada (ADR-027): nunca se ofrece como sobrante.
    Con `relacion_id` (la sesión de recepción), como en `_identificar`:
    - si la relación de la sesión tiene lo leído, decide ella: un código de bulto que anunció es esperado
      aunque ya esté recibido o la relación esté CERRADA (WR-02); una referencia o guía LUCG, solo si a su
      envío le queda algún bulto por recibir en la sesión (la N+1 lectura es una caja de más);
    - si no lo tiene, solo cuentan los homónimos por recibir de las otras relaciones: uno ya recibido en
      otra relación no hace esperada la caja de esta, que con rótulos genéricos es una caja de más (WR-01).
    Fuera de la sesión (sin `relacion_id`), por cuenta:
    - por código (nivel bulto): una relación IMPORTANDO, ABIERTA o EN_RECEPCION lo tiene, aunque ya esté
      recibido, o sigue por recibir en una CERRADA (llega tarde: acta complementaria);
    - por referencia o guía LUCG: algún bulto del envío sigue por recibir en una de esas relaciones. La N+1
      lectura de una referencia con N bultos ya recibidos no es esperada: es una caja de más.
    """
    limpio = codigo.strip()
    if not limpio or len(limpio) > LONGITUD_MAXIMA:
        return False
    if _por_etiqueta(s, cuenta_id, limpio) is not None:
        return True
    filas = _candidatos(s, cuenta_id, limpio)
    if relacion_id is not None:
        propias = [f for f in filas if f["relacion_id"] == relacion_id]
        if propias:
            if any(f["nivel"] == "bulto" for f in propias):
                return True
            return any(f["estado_bulto"] in POR_RECIBIR for f in propias)
    por_codigo = [f for f in filas if f["nivel"] == "bulto"]

    def esperado(f: RowMapping, *, aunque_recibido: bool) -> bool:
        por_recibir = f["estado_bulto"] in POR_RECIBIR
        if f["estado_relacion"] in _ANUNCIAN:
            return aunque_recibido or por_recibir
        return f["estado_relacion"] == "CERRADA" and por_recibir

    if por_codigo:
        return any(esperado(f, aunque_recibido=relacion_id is None) for f in por_codigo)
    return any(esperado(f, aunque_recibido=False) for f in filas)


# --- recibir -------------------------------------------------------------------------------------


_SIGUIENTE_POR_RECIBIR = text(
    "select b.id from app.bultos b join app.relacion_bultos rb on rb.bulto_id = b.id"
    " where b.envio_id = :e and rb.relacion_id = :r and b.estado::text = any(:por_recibir)"
    " order by b.codigo, b.id limit 1"
)
# `de_captura` (aquí y en `_ULTIMAS`): el bulto no lo anunció un archivo (relación CAPTURA o sobrante
# capturado); se muestra con su etiqueta LUCG, no con el código sintético (pregunta abierta 2 de 2.4).
_BULTO = text(
    "select b.id, b.codigo, b.estado::text as estado, b.envio_id, e.guia_lucg, rb.posicion,"
    " (select count(*) from app.relacion_bultos x where x.relacion_id = rb.relacion_id"
    "   and x.envio_id = rb.envio_id) as total, (r.origen = 'CAPTURA' or not rb.anunciado) as de_captura"
    " from app.bultos b join app.envios e on e.id = b.envio_id"
    " join app.relacion_bultos rb on rb.bulto_id = b.id join app.relaciones r on r.id = rb.relacion_id"
    " where b.id = :b and rb.relacion_id = :r"
)


def _codigo_mostrado(f: RowMapping) -> str:
    """El código de bulto que ve la operación (`codigo_mostrado`) para una fila de `_BULTO` o `_ULTIMAS`."""
    return codigo_mostrado(
        str(f["codigo"]),
        de_captura=bool(f["de_captura"]),
        guia=str(f["guia_lucg"]),
        posicion=int(f["posicion"]),
    )


def recibir(
    s: Session,
    *,
    principal: Principal,
    relacion_id: uuid.UUID,
    codigo: str,
    danado: DanoIn | None,
    hora_dispositivo: datetime,
    clave: str | None = None,
) -> LecturaOut:
    """Recibe el bulto que corresponde a lo leído (o explica por qué no) en la transacción de `s`.

    Con `clave`, reenviar la misma lectura devuelve la misma respuesta sin otro evento; la misma clave con
    otra lectura es 422 IDEMPOTENCY_KEY_REUTILIZADA. `hora_dispositivo` no entra en la comparación (como
    `ahora` en los sobrantes): un reintento puede traer otra hora del navegador y sigue siendo la misma
    lectura; vale la hora de la primera.
    """
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    cuerpo = {
        "relacion_id": str(relacion_id),
        "codigo": codigo,
        "danado": None if danado is None else danado.model_dump(mode="json"),
    }

    def ejecutar() -> dict[str, Any]:
        return _recibir(s, actor, relacion_id, codigo, danado, hora_dispositivo).model_dump(mode="json")

    respuesta = _idempotente(s, ambito=_AMBITO_LECTURAS, clave=clave, cuerpo=cuerpo, ejecutar=ejecutar)
    return LecturaOut.model_validate(respuesta)


def _recibir(
    s: Session,
    actor: uuid.UUID,
    relacion_id: uuid.UUID,
    codigo: str,
    danado: DanoIn | None,
    hora: datetime,
) -> LecturaOut:
    rel = relacion_de_sesion(s, relacion_id)
    cuenta_id = uuid.UUID(str(rel["cuenta_id"]))
    if danado is not None:
        _validar_dano(s, cuenta_id, danado)

    def salida(resultado: ResultadoLectura, **datos: Any) -> LecturaOut:
        # La API decide si se ofrece el sobrante (regla 5, ME-05), no la consola.
        admite = resultado in ("NO_ENCONTRADO", "YA_RECIBIDO") and not codigo_esperado(
            s, cuenta_id, codigo, relacion_id
        )
        return LecturaOut(resultado=resultado, avance=avance(s, relacion_id), admite_sobrante=admite, **datos)

    if len(codigo) > LONGITUD_MAXIMA:  # ningún código ni referencia guardado es tan largo
        return salida("NO_ENCONTRADO")
    identificacion = _identificar(s, cuenta_id, relacion_id, codigo.strip())
    if isinstance(identificacion, Terminal):
        return salida(identificacion.resultado, **identificacion.datos)
    envio_id, bulto_leido, destino = identificacion.envio_id, identificacion.bulto_id, identificacion.destino
    if bulto_leido is None and identificacion.codigo_propio:
        # D-05, ME-01: la cuenta rotuló cada caja; leer la referencia o la guía no dice cuál llegó. No se
        # registra nada (tampoco con `danado`) y la consola pide leer el rótulo de la caja.
        datos = {"relacion_id": destino, "envio_id": envio_id, "guia_lucg": identificacion.guia_lucg}
        return salida("LEER_CODIGO_BULTO", **datos)

    # Candados: relaciones (por id) y después el envío; el bulto se elige con el envío bloqueado (Pitfall 4).
    reciben = bloquear_relaciones(s, {relacion_id, destino})
    if not reciben.get(relacion_id):
        raise RelacionNoAbierta()
    if not reciben.get(destino):  # la otra relación aún se importa, falló o es una captura cerrada
        return salida("NO_ENCONTRADO")
    s.execute(text("select id from app.envios where id = :e for update"), {"e": envio_id})

    bulto_id = bulto_leido
    if bulto_id is None:
        siguiente = s.execute(
            _SIGUIENTE_POR_RECIBIR, {"e": envio_id, "r": destino, "por_recibir": list(POR_RECIBIR)}
        ).scalar_one_or_none()
        if siguiente is None:  # D-05: N lecturas reciben N bultos; la N+1 no recibe nada
            return salida("YA_RECIBIDO", relacion_id=destino, envio_id=envio_id)
        bulto_id = uuid.UUID(str(siguiente))
    bulto = s.execute(_BULTO, {"b": bulto_id, "r": destino}).mappings().one()
    datos = {
        "relacion_id": destino,
        "envio_id": envio_id,
        "guia_lucg": bulto["guia_lucg"],
        "bulto_id": bulto_id,
        "codigo_bulto": _codigo_mostrado(bulto),
        "posicion": f"{bulto['posicion']} de {bulto['total']}",
    }

    base = {
        "envio_id": envio_id,
        "bulto_id": bulto_id,
        "actor_tipo": ActorTipo.USUARIO,
        "actor_id": actor,
        "hora_dispositivo": hora,
        "ubicacion_id": bodega_principal(s),
    }
    por_recibir = bulto["estado"] in POR_RECIBIR
    if not por_recibir and danado is None:
        return salida("YA_RECIBIDO", **datos)
    if por_recibir:
        registrar_evento(
            s,
            EventoNuevo(
                id=uuid.uuid4(),
                tipo=TipoEvento.RECEPCION_ESCANEO,
                payload={"relacion_id": str(destino)},
                **base,
            ),
        )
    if danado is not None:
        registrar_evento(
            s,
            EventoNuevo(
                id=uuid.uuid4(),
                tipo=TipoEvento.DIFERENCIA_RECEPCION,
                payload={
                    "causa": danado.causa,
                    "origen": danado.origen,
                    "foto_sha256": danado.foto_id,
                    "observacion": danado.observacion,
                },
                **base,
            ),
        )
    abrir_recepcion(s, destino)
    if not por_recibir:
        return salida("DANO_REGISTRADO", **datos)
    return salida("RECIBIDO" if destino == relacion_id else "RECIBIDO_OTRA_RELACION", **datos)


# --- sobrantes (D-08) ----------------------------------------------------------------------------

_COLUMNAS_SOBRANTE = (
    "id, codigo_leido, observacion, foto_sha256 as foto_id, registrado_por, registrado_en, acta_id"
)
_SOBRANTE_PENDIENTE = text(
    f"select {_COLUMNAS_SOBRANTE} from app.recepcion_novedades"  # noqa: S608 (columnas constantes)
    " where relacion_id = :r and tipo = 'SOBRANTE' and codigo_leido = :codigo and acta_id is null"
    " order by registrado_en, id limit 1"
)


def registrar_sobrante(
    s: Session,
    *,
    principal: Principal,
    relacion_id: uuid.UUID,
    codigo: str,
    observacion: str | None,
    foto_id: str | None,
    ahora: datetime,
    clave: str | None = None,
) -> SobranteCreadoOut:
    """Novedad SOBRANTE confirmada por el operador (D-08): sin envío ni evento; la incluye el próximo acta.

    Un mismo `codigo` ya registrado como sobrante de la relación y aún fuera de acta no crea otra novedad,
    aunque llegue con otra clave: devuelve esa con `ya_registrado` (compuerta H2: cuatro toques dejaron cuatro
    sobrantes de una caja). Si ya quedó en un acta, el código vuelve a contar para la complementaria.

    Toma el candado de la relación (Pitfall 3) y la deja EN_RECEPCION. `ahora` (hora del servidor) no entra en
    la comparación de idempotencia: un reintento trae otra hora y es la misma escritura.
    """
    fijar_contexto(s, principal)
    cuerpo = {
        "relacion_id": str(relacion_id),
        "codigo": codigo,
        "observacion": observacion,
        "foto_id": foto_id,
    }

    def ejecutar() -> dict[str, Any]:
        rel = relacion_de_sesion(s, relacion_id)
        if codigo_esperado(s, uuid.UUID(str(rel["cuenta_id"])), codigo, relacion_id):
            raise CodigoEsperado()  # D-08, ME-05: un bulto anunciado se recibe, no es sobrante
        if foto_id is not None:
            exigir_foto(uuid.UUID(str(rel["cuenta_id"])), foto_id)
        if not bloquear_relaciones(s, {relacion_id}).get(relacion_id):
            raise RelacionNoAbierta()
        # Con el candado de la relación tomado: el mismo código ya registrado y aún fuera de acta es la misma
        # caja (otro toque del operador con otra clave); se devuelve ese sobrante, sin otra novedad.
        previo = s.execute(_SOBRANTE_PENDIENTE, {"r": relacion_id, "codigo": codigo}).mappings().one_or_none()
        if previo is not None:
            existente = SobranteCreadoOut(**dict(previo), avance=avance(s, relacion_id), ya_registrado=True)
            return existente.model_dump(mode="json")
        fila = (
            s.execute(
                text(
                    "insert into app.recepcion_novedades (cuenta_id, relacion_id, tipo, codigo_leido,"  # noqa: S608 (columnas constantes)
                    " observacion, foto_sha256, registrado_por, registrado_en)"
                    " values (:c, :r, 'SOBRANTE', :codigo, :obs, :foto, :u, :ahora)"
                    f" returning {_COLUMNAS_SOBRANTE}"
                ),
                {
                    "c": rel["cuenta_id"],
                    "r": relacion_id,
                    "codigo": codigo,
                    "obs": observacion,
                    "foto": foto_id,
                    "u": principal.user_id,
                    "ahora": ahora,
                },
            )
            .mappings()
            .one()
        )
        abrir_recepcion(s, relacion_id)
        sobrante = SobranteCreadoOut(**dict(fila), avance=avance(s, relacion_id))
        return sobrante.model_dump(mode="json")

    respuesta = _idempotente(s, ambito=_AMBITO_SOBRANTES, clave=clave, cuerpo=cuerpo, ejecutar=ejecutar)
    return SobranteCreadoOut.model_validate(respuesta)


# --- fotos (D-09, regla 6) -----------------------------------------------------------------------


def subir_foto(s: Session, *, relacion_id: uuid.UUID, datos: bytes) -> str:
    """Sube un JPEG (≤ 512 KB) a `evidencias/recepcion/{cuenta}/{sha256}.jpg` y devuelve el sha256.

    Idempotente por construcción: la ruta sale del contenido y la subida usa `x-upsert`, así que reenviar los
    mismos bytes escribe el mismo objeto y devuelve el mismo id (T-2.3-46).
    """
    rel = relacion_de_sesion(s, relacion_id)
    if len(datos) > MAX_BYTES_FOTO:
        raise FotoDemasiadoGrande()
    if not datos.startswith(_FIRMA_JPEG):
        raise FotoInvalida()
    sha256 = hashlib.sha256(datos).hexdigest()
    ruta = ruta_foto(uuid.UUID(str(rel["cuenta_id"])), sha256)
    storage.subir(get_settings().storage_bucket_evidencias, ruta, datos, "image/jpeg")
    return sha256


_FOTO_REFERENCIADA = text(
    "select exists (select 1 from app.recepcion_novedades where relacion_id = :r and foto_sha256 = :f)"
    " or exists (select 1 from app.eventos e join app.relacion_bultos rb on rb.bulto_id = e.bulto_id"
    "   where rb.relacion_id = :r and e.tipo = 'DIFERENCIA_RECEPCION' and e.payload->>'foto_sha256' = :f)"
)


def url_foto(s: Session, *, relacion_id: uuid.UUID, sha256: str) -> str:
    """URL firmada (300 s) de una foto referenciada por una novedad o un evento de la relación (T-2.3-47).

    Una foto que la relación no referencia es FOTO_NO_ENCONTRADA aunque esté en Storage.
    """
    rel = relaciones.leer_relacion(s, relacion_id)
    if (
        not _SHA256.fullmatch(sha256)
        or not s.execute(_FOTO_REFERENCIADA, {"r": relacion_id, "f": sha256}).scalar_one()
    ):
        raise FotoNoEncontrada()
    ruta = ruta_foto(rel.cuenta_id, sha256)
    return storage.firmar_lectura(get_settings().storage_bucket_evidencias, ruta, SEGUNDOS_URL_FOTO)


# --- deshacer una lectura (D-10, ADR-024 punto 10) -----------------------------------------------

_BULTO_DE_LA_RELACION = text(
    "select b.envio_id, b.estado::text as estado, rb.anunciado from app.relacion_bultos rb"
    " join app.bultos b on b.id = rb.bulto_id where rb.relacion_id = :r and rb.bulto_id = :b"
)
# Un bulto anunciado está en el acta por su renglón RECIBIDO/DANADO; uno de un sobrante con envío
# (`anunciado = false`), por el renglón SOBRANTE de su novedad, que no lleva `bulto_id` (HI-01).
_EN_ACTA = text(
    "select exists (select 1 from app.acta_renglones where bulto_id = :b and tipo in ('RECIBIDO', 'DANADO'))"
    " or exists (select 1 from app.relacion_bultos rb"
    "   join app.recepcion_novedades n on n.envio_id = rb.envio_id"
    "   where rb.bulto_id = :b and not rb.anunciado and n.acta_id is not null)"
)
_ULTIMA_RECEPCION = text(
    "select id from app.eventos where bulto_id = :b and tipo = 'RECEPCION_ESCANEO'"
    " order by hora_servidor desc, id desc limit 1"
)


def anular_lectura(
    s: Session,
    *,
    principal: Principal,
    relacion_id: uuid.UUID,
    bulto_id: uuid.UUID,
    motivo: str,
    clave: str | None = None,
) -> uuid.UUID:
    """CORRECCION del bulto a GUIA_CREADA con custodia de la cuenta (ALIADO); devuelve el id del evento.

    Solo con `envios.corregir` (coordinador o superadministrador; `registrar_evento` lo verifica: bodega →
    CORRECCION_SIN_PERMISO). Si la lectura ya quedó en un acta → LECTURA_EN_ACTA; la de un bulto de un
    sobrante con envío nunca se deshace (LECTURA_NO_ANULABLE, HI-01). Si se deshacen todas las
    lecturas de un envío, la siguiente recepción vuelve a fijar `fecha_limite` (nueva primera llegada,
    ADR-024 punto 11). La idempotencia guarda solo el id del evento.
    """
    fijar_contexto(s, principal)
    cuerpo = {"relacion_id": str(relacion_id), "bulto_id": str(bulto_id), "motivo": motivo}

    def ejecutar() -> dict[str, Any]:
        relacion_de_sesion(s, relacion_id)
        if not bloquear_relaciones(s, {relacion_id}).get(relacion_id):
            raise RelacionNoAbierta()
        bulto = s.execute(_BULTO_DE_LA_RELACION, {"r": relacion_id, "b": bulto_id}).mappings().one_or_none()
        if bulto is None:
            raise BultoFueraDeRelacion()
        envio_id = uuid.UUID(str(bulto["envio_id"]))
        s.execute(text("select id from app.envios where id = :e for update"), {"e": envio_id})
        estado = s.execute(
            text("select estado::text from app.bultos where id = :b"), {"b": bulto_id}
        ).scalar_one()
        if estado not in _ANULABLES:
            raise LecturaNoAnulable()
        if s.execute(_EN_ACTA, {"b": bulto_id}).scalar_one():
            raise LecturaEnActa()
        if not bulto["anunciado"]:
            # Sobrante con envío: se recibe entero en el mismo acto (D-02 de 2.4); deshacer una caja dejaría
            # la novedad incoherente y el bulto fuera de toda acta (HI-01).
            raise LecturaNoAnulable()
        evento_id = uuid.uuid4()
        registrar_evento(
            s,
            EventoNuevo(
                id=evento_id,
                envio_id=envio_id,
                bulto_id=bulto_id,
                tipo=TipoEvento.CORRECCION,
                actor_tipo=ActorTipo.USUARIO,
                actor_id=uuid.UUID(principal.user_id),
                corrige_evento_id=s.execute(_ULTIMA_RECEPCION, {"b": bulto_id}).scalar_one_or_none(),
                payload={
                    "motivo": motivo,
                    "estado_destino": "GUIA_CREADA",
                    "custodia": {"tipo": "ALIADO", "id": None},
                },
            ),
        )
        return {"id": str(evento_id)}

    respuesta = _idempotente(s, ambito=_AMBITO_ANULACIONES, clave=clave, cuerpo=cuerpo, ejecutar=ejecutar)
    return uuid.UUID(str(respuesta["id"]))


# --- estado de la sesión de recepción ------------------------------------------------------------

_ULTIMAS = text(
    "select e.id as evento_id, e.envio_id, e.bulto_id, b.codigo, rb.posicion, en.guia_lucg,"
    " (r.origen = 'CAPTURA' or not rb.anunciado) as de_captura, (select count(*) from app.relacion_bultos x"
    "   where x.relacion_id = rb.relacion_id and x.envio_id = rb.envio_id) as total,"
    " b.estado::text as estado_bulto, e.actor_id, e.hora_servidor, e.hora_dispositivo"
    " from app.eventos e join app.relacion_bultos rb on rb.bulto_id = e.bulto_id"
    " join app.relaciones r on r.id = rb.relacion_id"
    " join app.bultos b on b.id = e.bulto_id join app.envios en on en.id = e.envio_id"
    " where rb.relacion_id = :r and e.tipo = 'RECEPCION_ESCANEO'"
    " order by e.hora_servidor desc, e.id desc limit :lim"
)
# Cada sobrante con el envío capturado desde él, si lo hay (D-02 de 2.4).
_SOBRANTES = text(
    "select n.id, n.codigo_leido, n.observacion, n.foto_sha256 as foto_id, n.registrado_por,"
    " n.registrado_en, n.acta_id, n.envio_id, e.guia_lucg"
    " from app.recepcion_novedades n left join app.envios e on e.id = n.envio_id"
    " where n.relacion_id = :r and n.tipo = 'SOBRANTE' order by n.registrado_en desc, n.id"
)


def estado_recepcion(s: Session, relacion_id: uuid.UUID) -> EstadoRecepcionOut:
    """Relación, avance, últimas 20 lecturas (sin datos del destinatario) y sobrantes; 404 si no se ve."""
    relacion = relaciones.leer_relacion(s, relacion_id)
    lecturas = s.execute(_ULTIMAS, {"r": relacion_id, "lim": ULTIMAS_LECTURAS}).mappings().all()
    sobrantes = s.execute(_SOBRANTES, {"r": relacion_id}).mappings().all()
    return EstadoRecepcionOut(
        relacion=relacion,
        avance=avance(s, relacion_id),
        lecturas=[
            LecturaRecienteOut.model_validate(
                {
                    **f,
                    "codigo_bulto": _codigo_mostrado(f),
                    "posicion": f"{f['posicion']} de {f['total']}",
                }
            )
            for f in lecturas
        ],
        sobrantes=[SobranteOut.model_validate(f) for f in sobrantes],
        exige_remitente=relaciones.exige_remitente(s, relacion.cuenta_id),
    )
