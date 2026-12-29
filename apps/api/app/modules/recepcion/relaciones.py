"""Relación de llegada por archivo: crear, procesar por fila, avance y consultas (D-01..D-05; R30; ADR-014).

Mismo patrón que el conector IMILE (`conectores/imile/servicio.py`), con estas diferencias:

- `crear_relacion` lee el archivo (422 sin tocar Storage), exige cuenta ACTIVA, contrato vigente y que la
  cuenta NO use el conector IMILE (D-03: 409 `CUENTA_CON_CONECTOR` antes de Storage), guarda el original en
  `importaciones/relaciones/{fecha Bogotá}/{sha256}.{xlsx|csv}` y registra la relación IMPORTANDO
  (idempotente por `Idempotency-Key`; reenviar una que quedó FALLIDA crea otra).
- `procesar_relacion` verifica el sha256 del original y registra cada fila en su propia transacción:
  `RELACION_IMPORTADA` (actor USUARIO = quien subió el archivo, id uuid5 por cuenta, relación y referencia)
  crea el envío en GUIA_CREADA con sus bultos, y en la misma transacción van los `relacion_bultos` (lo que se
  espera, D-04) y la fila del reporte. Reanudar salta las filas ya escritas (unique (relacion_id, fila)).
- No usa la tabla de importaciones IMILE (D-02): una relación atascada no bloquea el cierre de mes IMILE.

Ninguna línea escribe en app.eventos, app.envios ni app.bultos: eso solo lo hace `registrar_evento` (regla 3).
Los motivos del reporte y lo que va a Sentry son códigos e ids, nunca valores de celdas.
"""

import hashlib
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

import sentry_sdk
from sqlalchemy import RowMapping, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core import storage
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.db import conexion_caida, fijar_contexto
from app.core.errors import ErrorDominio
from app.core.idempotency import ejecutar_idempotente, reemplazar_respuesta
from app.modules.conectores.imile.columnas import MAX_BYTES, MIME_XLSX
from app.modules.conectores.imile.errores import (
    ArchivoDemasiadoGrande,
    ArchivoInvalido,
    CuentaSinContrato,
    ErrorFila,
    OriginalNoEncontrado,
)
from app.modules.conectores.imile.lectura import FilaLeida
from app.modules.conectores.imile.normalizacion import clave_catalogo
from app.modules.conectores.imile.servicio import _catalogo
from app.modules.cuentas.servicio import cuentas_con_conector, usa_conector
from app.modules.envios.errores import EventoIdReutilizado, TransicionInvalida
from app.modules.envios.esquemas import DatosEnvioNuevo, EventoNuevo
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import (
    contrato_vigente,
    exigir_cuenta_activa,
    registrar_evento,
    reglas_del_contrato,
)
from app.modules.recepcion import plantilla
from app.modules.recepcion.errores import CuentaConConector, EnvioYaAnunciado, RelacionNoEncontrada
from app.modules.recepcion.esquemas import (
    Avance,
    CuentaRelacionOut,
    DetalleRelacionOut,
    FilaRelacionOut,
    PaginaRelacionesOut,
    RelacionOut,
    ResultadoFilaRelacion,
)
from app.modules.recepcion.plantilla import FilaRelacion, Formato

#: Espacio de nombres de los ids de RELACION_IMPORTADA (uuid5): reenviar la misma fila da el mismo evento.
NAMESPACE_RELACIONES = uuid.UUID("5fdbc461-683c-4bef-a330-367d4edfe71d")
#: Tipo de la referencia externa con que la cuenta identifica su envío.
TIPO_REFERENCIA = "referencia_cuenta"
#: Tamaño máximo del archivo (el mismo de IMILE: 10 MB).
MAX_BYTES_RELACION = MAX_BYTES
CONECTOR_IMILE: Literal["IMILE"] = "IMILE"

_AMBITO = "relaciones"
_MIME: dict[Formato, str] = {"XLSX": MIME_XLSX, "CSV": "text/csv"}
#: Estados de los bultos que todavía no llegaron a LUCG (el resto cuenta como recibido).
_SIN_RECIBIR = ("GUIA_CREADA", "PENDIENTE_RECOGIDA", "EN_TRANSITO_A_LUCG")
_DANADO = "CON_DIFERENCIA_RECEPCION"
SHA256_NO_COINCIDE = "SHA256_NO_COINCIDE"
ERROR_INESPERADO = "ERROR_INESPERADO"


@dataclass(frozen=True)
class RelacionCreada:
    """Relación registrada y si hay que encolar su procesamiento (estado IMPORTANDO en la base)."""

    relacion: RelacionOut
    encolar: bool


def ruta_original(sha256: str, formato: Formato, cuando: datetime) -> str:
    """`relaciones/{AAAA-MM-DD en Bogotá}/{sha256}.{xlsx|csv}` (la arma el servidor, nunca el cliente)."""
    return f"relaciones/{cuando.astimezone(BOGOTA):%Y-%m-%d}/{sha256}.{formato.lower()}"


# --- lectura ---------------------------------------------------------------------------------------

_SELECT = (
    "select r.*, c.nombre as cuenta_nombre from app.relaciones r join app.cuentas c on c.id = r.cuenta_id"
)
_SELECT_RELACION = text(_SELECT + " where r.id = :id")
_BLOQUEAR_RELACION = text(_SELECT + " where r.id = :id for update of r")


def _leer(s: Session, relacion_id: uuid.UUID, *, bloquear: bool = False) -> RowMapping:
    sql = _BLOQUEAR_RELACION if bloquear else _SELECT_RELACION
    fila = s.execute(sql, {"id": relacion_id}).mappings().one_or_none()
    if fila is None:  # no existe o la RLS no la deja ver
        raise RelacionNoEncontrada()
    return fila


def _out(fila: RowMapping) -> RelacionOut:
    return RelacionOut.model_validate(dict(fila))


def leer_relacion(s: Session, relacion_id: uuid.UUID) -> RelacionOut:
    """La relación visible en el contexto de `s`; RelacionNoEncontrada (404) si no existe o no se ve."""
    return _out(_leer(s, relacion_id))


_FILTRADAS = (
    " where (cast(:c as uuid) is null or r.cuenta_id = :c) and (cast(:e as text) is null or r.estado = :e)"
)
_TOTAL = text("select count(*) from app.relaciones r" + _FILTRADAS)  # noqa: S608 (constantes)
_PAGINA = text(_SELECT + _FILTRADAS + " order by r.creado_en desc, r.id offset :pos limit :lim")


def listar(
    s: Session, *, cuenta_id: uuid.UUID | None, estado: str | None, posicion: int, limite: int
) -> PaginaRelacionesOut:
    """Relaciones, la más reciente primero; `cuenta_id` y `estado` filtran solo si vienen."""
    filtros = {"c": cuenta_id, "e": estado}
    total = s.execute(_TOTAL, filtros).scalar_one()
    filas = s.execute(_PAGINA, {**filtros, "pos": posicion, "lim": limite}).mappings().all()
    return PaginaRelacionesOut(total=total, posicion=posicion, limite=limite, items=[_out(f) for f in filas])


_AVANCE = text(
    "select"
    " (select count(*) from app.relacion_bultos rb where rb.relacion_id = :id and rb.anunciado) as esperados,"
    " (select count(*) from app.relacion_bultos rb join app.bultos b on b.id = rb.bulto_id"
    "   where rb.relacion_id = :id and rb.anunciado and b.estado::text <> all(:sin_recibir)) as recibidos,"
    " (select count(*) from app.relacion_bultos rb join app.bultos b on b.id = rb.bulto_id"
    "   where rb.relacion_id = :id and b.estado::text = :danado) as danados,"
    " (select count(*) from app.recepcion_novedades"
    "   where relacion_id = :id and tipo = 'SOBRANTE') as sobrantes"
)


def avance(s: Session, relacion_id: uuid.UUID) -> Avance:
    """Esperados (los bultos anunciados de la relación), recibidos, faltantes, sobrantes y dañados.

    Los bultos de un envío capturado desde un sobrante (`anunciado = false`, D-02 de 2.4) no cuentan en
    esperados ni en recibidos (la caja sigue siendo un sobrante); sí en dañados. Contexto de `s`.
    """
    f = (
        s.execute(_AVANCE, {"id": relacion_id, "sin_recibir": list(_SIN_RECIBIR), "danado": _DANADO})
        .mappings()
        .one()
    )
    return Avance(
        esperados=f["esperados"],
        recibidos=f["recibidos"],
        faltantes=f["esperados"] - f["recibidos"],
        sobrantes=f["sobrantes"],
        danados=f["danados"],
    )


def detalle(
    s: Session,
    relacion_id: uuid.UUID,
    *,
    resultado: ResultadoFilaRelacion | None = None,
    desde_fila: int = 2,
    limite: int = 100,
) -> DetalleRelacionOut:
    """Relación, avance y una página del reporte (`fila >= desde_fila`, a lo sumo `limite`); 404 si no."""
    relacion = _out(_leer(s, relacion_id))
    filas = (
        s.execute(
            text(
                "select fila, resultado, referencia, envio_id, motivo from app.relacion_filas"
                " where relacion_id = :id and fila >= :desde and (cast(:r as text) is null or resultado = :r)"
                " order by fila limit :lim"
            ),
            {"id": relacion_id, "desde": desde_fila, "r": resultado, "lim": limite + 1},
        )
        .mappings()
        .all()
    )
    pagina = [FilaRelacionOut.model_validate(f) for f in filas[:limite]]
    siguiente = filas[limite]["fila"] if len(filas) > limite else None
    return DetalleRelacionOut(
        **relacion.model_dump(), avance=avance(s, relacion_id), filas=pagina, siguiente_fila=siguiente
    )


_CUENTAS_ACTIVAS = text(
    "select id, nombre, tipo::text as tipo from app.cuentas"
    " where estado = 'ACTIVA' and id <> all(cast(:excluidas as uuid[])) order by nombre, id"
)


def cuentas_para_relacion(s: Session) -> list[CuentaRelacionOut]:
    """Cuentas ACTIVAS que no usan el conector IMILE (selector de la consola, D-03).

    Las del conector salen de `cuentas.servicio` (única definición del predicado).
    """
    imile = [c.id for c in cuentas_con_conector(s, CONECTOR_IMILE)]
    filas = s.execute(_CUENTAS_ACTIVAS, {"excluidas": imile}).mappings().all()
    return [CuentaRelacionOut.model_validate(f) for f in filas]


# --- creación --------------------------------------------------------------------------------------


def crear_relacion(
    s: Session,
    *,
    principal: Principal,
    cuenta_id: uuid.UUID,
    datos: bytes,
    nombre_archivo: str | None,
    formato: Formato,
    fecha_anunciada: date,
    clave: str | None,
    ahora: datetime,
) -> RelacionCreada:
    """Valida, guarda el original en Storage y registra la relación IMPORTANDO; hace commit.

    El archivo se lee antes de subir nada (422 sin tocar Storage ni la base). Con `clave`, reenviar el mismo
    archivo devuelve la misma relación; otro archivo con la misma clave es 422.
    """
    if len(datos) > MAX_BYTES_RELACION:
        raise ArchivoDemasiadoGrande(MAX_BYTES_RELACION)
    plantilla.leer_filas(datos, formato)  # ArchivoInvalido (422) antes de Storage
    fijar_contexto(s, principal)
    exigir_cuenta_activa(s, cuenta_id)
    if contrato_vigente(s, cuenta_id) is None:
        raise CuentaSinContrato()
    if usa_conector(s, cuenta_id, CONECTOR_IMILE):
        raise CuentaConConector()  # D-03: antes de Storage
    sha256 = hashlib.sha256(datos).hexdigest()

    def insertar() -> RelacionOut:
        ruta = ruta_original(sha256, formato, ahora)
        storage.subir(get_settings().storage_bucket_importaciones, ruta, datos, _MIME[formato])
        nueva = s.execute(
            text(
                "insert into app.relaciones (cuenta_id, nombre_archivo, sha256, formato, ruta_original,"
                " fecha_anunciada, creado_por, creado_en)"
                " values (:c, :nombre, :sha, :formato, :ruta, :fecha, cast(:u as uuid), :ahora) returning id"
            ),
            {
                "c": cuenta_id,
                "nombre": nombre_archivo,
                "sha": sha256,
                "formato": formato,
                "ruta": ruta,
                "fecha": fecha_anunciada,
                "u": principal.user_id,
                "ahora": ahora,
            },
        ).scalar_one()
        return _out(_leer(s, uuid.UUID(str(nueva))))

    if clave is None:
        relacion = insertar()
    else:
        # Savepoint: si otra petición con la misma clave guardó primero (carrera), ejecutar_idempotente
        # devuelve la suya y la relación insertada aquí se deshace en vez de quedar huérfana.
        punto = s.begin_nested()
        insertada: list[str] = []

        def ejecutar() -> dict[str, object]:
            respuesta = insertar().model_dump(mode="json")
            insertada.append(str(respuesta["id"]))
            return respuesta

        try:
            respuesta = ejecutar_idempotente(
                s,
                ambito=_AMBITO,
                clave=clave,
                cuerpo={
                    "sha256": sha256,
                    "cuenta_id": str(cuenta_id),
                    "formato": formato,
                    "fecha_anunciada": fecha_anunciada.isoformat(),
                },
                ejecutar=ejecutar,
            )
        except BaseException:
            punto.rollback()
            raise
        if insertada and insertada[0] != str(respuesta["id"]):
            punto.rollback()
        else:
            punto.commit()
        # Estado actual, no el guardado: una relación ya importada no se encola otra vez; una IMPORTANDO sí
        # (caída entre el commit y el encolado); una FALLIDA se reemplaza por una nueva con la misma clave.
        relacion = _out(_leer(s, uuid.UUID(str(respuesta["id"]))))
        if relacion.estado == "FALLIDA":
            relacion = insertar()
            reemplazar_respuesta(s, ambito=_AMBITO, clave=clave, respuesta=relacion.model_dump(mode="json"))
    s.commit()
    return RelacionCreada(relacion=relacion, encolar=relacion.estado == "IMPORTANDO")


_CON_BULTOS = text("select exists (select 1 from app.relacion_bultos where relacion_id = :id)")


def marcar_fallida(s: Session, relacion_id: uuid.UUID, codigo: str) -> None:
    """Cierra con el código del error la importación de una relación que aún se importa; hace commit.

    Sin envíos creados queda FALLIDA (subir el archivo de nuevo crea otra). Con envíos ya creados (commit por
    fila) queda ABIERTA con `codigo_error` y los contadores de lo procesado (ME-02): esos envíos se pueden
    recibir y salen en el acta; una FALLIDA los dejaría huérfanos. Un id inexistente o una relación ya
    importada es no-op (un job huérfano no falla en bucle).
    """
    fijar_contexto(s, None)
    if s.execute(_CON_BULTOS, {"id": relacion_id}).scalar_one():
        s.execute(_ABRIR, {"id": relacion_id, "e": codigo})
    else:
        s.execute(
            text(
                "update app.relaciones set estado = 'FALLIDA', codigo_error = :e"
                " where id = :id and estado = 'IMPORTANDO'"
            ),
            {"id": relacion_id, "e": codigo},
        )
    s.commit()


# --- procesamiento ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Contexto:
    """Lo que comparten todas las filas de una relación."""

    relacion_id: uuid.UUID
    cuenta_id: uuid.UUID
    creado_por: uuid.UUID
    creado_en: datetime
    sha256: str
    municipios: dict[str, str]
    recaudo_permitido: bool


@dataclass(frozen=True)
class _Armada:
    evento: EventoNuevo
    envio: DatosEnvioNuevo
    codigos: list[tuple[str, bool]]


def id_evento(cuenta_id: uuid.UUID, relacion_id: uuid.UUID, referencia: str) -> uuid.UUID:
    """Id determinista de RELACION_IMPORTADA: reprocesar la fila nunca duplica el evento."""
    return uuid.uuid5(NAMESPACE_RELACIONES, f"{cuenta_id}|RELACION|{relacion_id}|{referencia}")


def armar_datos_envio(
    *,
    cuenta_id: uuid.UUID,
    fila: FilaRelacion,
    tipo_referencia: str,
    municipios: Mapping[str, str],
    recaudo_permitido: bool,
    remitente: dict[str, str] | None = None,
) -> tuple[DatosEnvioNuevo, list[tuple[str, bool]]]:
    """Datos del envío nuevo de una fila válida y sus códigos de bulto con `codigo_propio` (D-04 de 2.4).

    Única definición para la relación por archivo y la captura: municipio del catálogo
    (MUNICIPIO_DESCONOCIDO), recaudo 0 o vacío = sin recaudo, RECAUDO_NO_PERMITIDO si el contrato no lo
    admite. Lanza `ErrorFila` con el código. Los datos personales van en el envío, nunca en un payload.
    """
    municipio = municipios.get(clave_catalogo(fila.municipio_texto))
    if municipio is None:
        raise ErrorFila("MUNICIPIO_DESCONOCIDO")
    recaudo = fila.recaudo if fila.recaudo else None  # 0 o vacío: sin recaudo
    if recaudo is not None and not recaudo_permitido:
        raise ErrorFila("RECAUDO_NO_PERMITIDO")
    codigos = plantilla.codigos_de_bultos(fila.referencia, fila.bultos, fila.codigos_bulto)
    destinatario: dict[str, str] = {"nombre": fila.destinatario, "telefono": fila.telefono}
    if fila.observaciones:
        destinatario["indicaciones"] = fila.observaciones
    envio = DatosEnvioNuevo(
        cuenta_id=cuenta_id,
        referencias=[(tipo_referencia, fila.referencia)],
        bultos=[c for c, _ in codigos],
        municipio_codigo=municipio,
        direccion=fila.direccion,
        destinatario=destinatario,
        remitente=remitente or {},
        monto_recaudo=recaudo,
        valor_declarado=fila.valor_declarado,
        peso_kg=fila.peso_kg,
    )
    return envio, codigos


def contexto_cuenta(s: Session, cuenta_id: uuid.UUID) -> tuple[dict[str, str], bool]:
    """Catálogo de municipios y si el contrato vigente de la cuenta admite recaudo (`recaudo_permitido`)."""
    reglas = reglas_del_contrato(contrato_vigente(s, cuenta_id))
    return _catalogo(s, "municipios"), reglas.get("recaudo_permitido") is True


_TIPO_CUENTA = text("select tipo::text from app.cuentas where id = :c")


def exige_remitente(s: Session, cuenta_id: uuid.UUID) -> bool:
    """Una cuenta OCASIONAL exige el remitente en la captura (D-04 de 2.4); la consola lo lee de la API."""
    return bool(s.execute(_TIPO_CUENTA, {"c": cuenta_id}).scalar_one() == "OCASIONAL")


def _armar(ctx: _Contexto, fila: FilaRelacion) -> _Armada:
    """Evento y datos del envío de una fila válida; `ErrorFila` con código si el catálogo o el contrato no
    la admiten. Los datos del destinatario van en el envío, nunca en el payload inmutable (T-2.3-36)."""
    envio, codigos = armar_datos_envio(
        cuenta_id=ctx.cuenta_id,
        fila=fila,
        tipo_referencia=TIPO_REFERENCIA,
        municipios=ctx.municipios,
        recaudo_permitido=ctx.recaudo_permitido,
    )
    return _Armada(
        evento=EventoNuevo(
            id=id_evento(ctx.cuenta_id, ctx.relacion_id, fila.referencia),
            tipo=TipoEvento.RELACION_IMPORTADA,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=ctx.creado_por,
            hora_dispositivo=ctx.creado_en,
            payload={"relacion_id": str(ctx.relacion_id), "fila": fila.numero, "sha256": ctx.sha256},
        ),
        envio=envio,
        codigos=codigos,
    )


def _insertar_fila(
    s: Session,
    ctx: _Contexto,
    fila: int,
    resultado: ResultadoFilaRelacion,
    *,
    referencia: str | None = None,
    envio_id: uuid.UUID | None = None,
    motivo: str | None = None,
) -> None:
    s.execute(
        text(
            "insert into app.relacion_filas"
            " (relacion_id, cuenta_id, fila, resultado, referencia, envio_id, motivo)"
            " values (:r, :c, :f, :res, :ref, :e, :m) on conflict (relacion_id, fila) do nothing"
        ),
        {
            "r": ctx.relacion_id,
            "c": ctx.cuenta_id,
            "f": fila,
            "res": resultado,
            "ref": referencia,
            "e": envio_id,
            "m": motivo,
        },
    )


def insertar_bultos(
    s: Session,
    *,
    relacion_id: uuid.UUID,
    cuenta_id: uuid.UUID,
    envio_id: uuid.UUID,
    codigos: list[tuple[str, bool]],
    anunciado: bool = True,
) -> None:
    """Un `relacion_bultos` por bulto del envío recién creado, en el orden de `codigos` (posición 1..n, D-04).

    `anunciado = False` para el envío capturado desde un sobrante (D-02 de 2.4): no suma a lo esperado.
    """
    ids: dict[str, uuid.UUID] = {
        codigo: id_
        for codigo, id_ in s.execute(
            text("select codigo, id from app.bultos where envio_id = :e"), {"e": envio_id}
        )
    }
    s.execute(
        text(
            "insert into app.relacion_bultos"
            " (relacion_id, cuenta_id, envio_id, bulto_id, posicion, codigo_propio, anunciado)"
            " values (:r, :c, :e, :b, :p, :propio, :anunciado)"
        ),
        [
            {
                "r": relacion_id,
                "c": cuenta_id,
                "e": envio_id,
                "b": ids[codigo],
                "p": i,
                "propio": propio,
                "anunciado": anunciado,
            }
            for i, (codigo, propio) in enumerate(codigos, start=1)
        ],
    )


_YA_ANUNCIADA = text(
    "select exists (select 1 from app.referencias_externas where cuenta_id = :c and tipo = :t and valor = :v)"
)


def _reiniciar_transaccion(s: Session) -> None:
    """Descarta lo hecho por la fila y vuelve a fijar el contexto de sistema (es local a la transacción)."""
    s.rollback()
    fijar_contexto(s, None)


def _procesar_fila(s: Session, ctx: _Contexto, numero: int, valida: FilaRelacion | ErrorFila) -> None:
    """Una fila en su propia transacción: evento, bultos esperados y fila del reporte juntos o ninguno."""
    fijar_contexto(s, None)
    if isinstance(valida, ErrorFila):
        _insertar_fila(s, ctx, numero, "error", motivo=valida.motivo)
        s.commit()
        return
    referencia = valida.referencia
    try:
        armada = _armar(ctx, valida)
    except ErrorFila as e:
        _insertar_fila(s, ctx, numero, "error", referencia=referencia, motivo=e.motivo)
        s.commit()
        return
    try:
        if s.execute(_YA_ANUNCIADA, {"c": ctx.cuenta_id, "t": TIPO_REFERENCIA, "v": referencia}).scalar_one():
            raise EnvioYaAnunciado()  # sin llamar a registrar_evento: no se toca el envío existente
        r = registrar_evento(s, armada.evento, envio_nuevo=armada.envio)
        if r.duplicado:
            _insertar_fila(s, ctx, numero, "repetida", referencia=referencia, envio_id=r.envio_id)
        elif not r.envio_creado:
            raise EnvioYaAnunciado()  # carrera con otra relación: se deshace lo aplicado
        else:
            insertar_bultos(
                s,
                relacion_id=ctx.relacion_id,
                cuenta_id=ctx.cuenta_id,
                envio_id=r.envio_id,
                codigos=armada.codigos,
            )
            _insertar_fila(s, ctx, numero, "creada", referencia=referencia, envio_id=r.envio_id)
    except EventoIdReutilizado:
        _reiniciar_transaccion(s)
        _insertar_fila(s, ctx, numero, "repetida", referencia=referencia)
    except ErrorDominio as e:
        _reiniciar_transaccion(s)
        # La matriz rechaza RELACION_IMPORTADA sobre un envío que ya existe: ya fue anunciado.
        motivo = EnvioYaAnunciado().codigo if isinstance(e, TransicionInvalida) else e.codigo
        _insertar_fila(s, ctx, numero, "error", referencia=referencia, motivo=motivo)
    except DBAPIError as e:
        if conexion_caida(e):
            # La base se cayó: se propaga para que el job reintente; la fila no se escribe (Pitfall 7).
            with suppress(DBAPIError):
                s.rollback()
            raise
        _inesperado(s, ctx, numero, referencia, e)
    except Exception as e:  # una fila rara no debe tumbar la relación entera
        _inesperado(s, ctx, numero, referencia, e)
    s.commit()


def _inesperado(s: Session, ctx: _Contexto, fila: int, referencia: str, e: Exception) -> None:
    """Fila en error ERROR_INESPERADO y aviso a Sentry solo con metadatos (sin frames ni valores)."""
    _reiniciar_transaccion(s)
    _insertar_fila(s, ctx, fila, "error", referencia=referencia, motivo=ERROR_INESPERADO)
    sentry_sdk.capture_message(
        f"relación de llegada: fila con error inesperado ({type(e).__name__})",
        level="error",
        tags={"relacion_id": str(ctx.relacion_id), "fila": str(fila)},
    )


#: Contadores = agregado de relacion_filas; la relación queda ABIERTA (con `codigo_error` si el job falló).
_ABRIR = text(
    "update app.relaciones r set"
    " envios_creados = a.creadas, filas_repetidas = a.repetidas, filas_error = a.errores,"
    " estado = 'ABIERTA', codigo_error = :e"
    " from (select"
    "  count(*) filter (where resultado = 'creada') as creadas,"
    "  count(*) filter (where resultado = 'repetida') as repetidas,"
    "  count(*) filter (where resultado = 'error') as errores"
    "  from app.relacion_filas where relacion_id = :id) a"
    " where r.id = :id and r.estado = 'IMPORTANDO'"
)


def _cerrar(s: Session, relacion_id: uuid.UUID) -> RelacionOut:
    """Contadores = agregado de relacion_filas; la relación queda ABIERTA para recibir; hace commit."""
    fijar_contexto(s, None)
    s.execute(_ABRIR, {"id": relacion_id, "e": None})
    relacion = _out(_leer(s, relacion_id))
    s.commit()
    return relacion


def _releer(s: Session, relacion_id: uuid.UUID) -> RelacionOut:
    fijar_contexto(s, None)
    relacion = _out(_leer(s, relacion_id))
    s.commit()
    return relacion


def _filas_del_original(s: Session, rel: RowMapping) -> list[FilaLeida] | None:
    """Filas del original guardado; None si quedó FALLIDA (ausente, alterado o ilegible).

    `StorageNoDisponible` y `StorageNoConfigurado` se propagan: el job reintenta.
    """
    relacion_id = uuid.UUID(str(rel["id"]))
    try:
        datos = storage.descargar(get_settings().storage_bucket_importaciones, rel["ruta_original"])
    except storage.ObjetoNoEncontrado:
        marcar_fallida(s, relacion_id, OriginalNoEncontrado().codigo)
        return None
    if hashlib.sha256(datos).hexdigest() != rel["sha256"]:  # T-2.3-37: original sustituido
        marcar_fallida(s, relacion_id, SHA256_NO_COINCIDE)
        return None
    try:
        return plantilla.leer_filas(datos, rel["formato"])
    except (ArchivoInvalido, ArchivoDemasiadoGrande) as e:
        marcar_fallida(s, relacion_id, e.codigo)
        return None


@contextmanager
def _bloqueo_relacion(s: Session, relacion_id: uuid.UUID) -> Iterator[bool]:
    """Advisory lock de sesión por relación en una conexión propia, abierta durante todo el proceso.

    De sesión (no de transacción) para sobrevivir a los commits por fila; en conexión aparte porque la
    `Session` puede devolver la suya al pool entre transacciones. Si no se puede soltar, la conexión se
    invalida (cerrarla libera el lock).
    """
    clave = {"k": f"relacion:{relacion_id}"}
    con = s.get_bind().engine.connect()
    try:
        obtenido = bool(
            con.execute(text("select pg_try_advisory_lock(hashtextextended(:k, 0))"), clave).scalar()
        )
        con.commit()
        try:
            yield obtenido
        finally:
            if obtenido:
                try:
                    con.execute(text("select pg_advisory_unlock(hashtextextended(:k, 0))"), clave)
                    con.commit()
                except DBAPIError:
                    con.invalidate()
    finally:
        con.close()


def procesar_relacion(s: Session, relacion_id: uuid.UUID) -> RelacionOut:
    """Procesa la relación fila por fila con commit por fila; reanudable e idempotente.

    Una relación que ya no está IMPORTANDO se devuelve sin tocar. Las filas ya escritas se saltan. Si otra
    ejecución tiene la relación (advisory lock), se devuelve su estado actual sin procesar.
    """
    with _bloqueo_relacion(s, relacion_id) as obtenido:
        if not obtenido:
            return _releer(s, relacion_id)
        return _procesar(s, relacion_id)


def _procesar(s: Session, relacion_id: uuid.UUID) -> RelacionOut:
    fijar_contexto(s, None)
    rel = _leer(s, relacion_id, bloquear=True)
    if rel["estado"] != "IMPORTANDO":
        s.rollback()
        return _out(rel)
    s.commit()

    filas = _filas_del_original(s, rel)
    if filas is None:
        return _releer(s, relacion_id)

    fijar_contexto(s, None)
    cuenta_id = uuid.UUID(str(rel["cuenta_id"]))
    municipios, recaudo_permitido = contexto_cuenta(s, cuenta_id)
    ctx = _Contexto(
        relacion_id=relacion_id,
        cuenta_id=cuenta_id,
        creado_por=uuid.UUID(str(rel["creado_por"])),
        creado_en=rel["creado_en"],
        sha256=rel["sha256"],
        municipios=municipios,
        recaudo_permitido=recaudo_permitido,
    )
    hechas = set(
        s.execute(
            text("select fila from app.relacion_filas where relacion_id = :id"), {"id": relacion_id}
        ).scalars()
    )
    s.execute(
        text("update app.relaciones set filas_total = :n where id = :id"),
        {"id": relacion_id, "n": len(filas)},
    )
    s.commit()

    # Referencias y códigos del archivo: se recorren todas las filas para que reanudar valide igual.
    vistos = plantilla.Vistos()
    for fila in filas:
        valida: FilaRelacion | ErrorFila
        try:
            valida = plantilla.validar_fila(fila, vistos)
        except ErrorFila as e:
            valida = e
        if fila.numero not in hechas:
            _procesar_fila(s, ctx, fila.numero, valida)
    return _cerrar(s, relacion_id)
