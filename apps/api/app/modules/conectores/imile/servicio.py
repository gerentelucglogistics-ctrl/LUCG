"""Servicio del conector IMILE: crear, procesar y consultar importaciones (R20, R21, R22; ADR-014).

El endpoint (plan 08), el worker (plan 06) y el CLI (plan 07) llaman a estas mismas funciones (D-02).

- `crear_importacion` valida el archivo, exige cuenta ACTIVA (D-11 de 2.1), que use el conector IMILE (D-05
  de 3.5.1) y contrato vigente, en ese orden; guarda el original en el bucket privado y registra la
  importación PENDIENTE (idempotente por `Idempotency-Key`; sin clave, D-04: cada subida es una importación
  nueva). Reenviar con la misma clave reencola una PENDIENTE o PROCESANDO (reanudar) y crea una nueva si la
  repetida quedó FALLIDA.
- `procesar_importacion` descarga el original y registra cada fila en su propia transacción, con el INSERT
  del reporte en la misma transacción del evento; reanudar salta las filas ya escritas.
  Errores de infraestructura (base caída, Storage no disponible) se propagan para que el job reintente
  sin culpar a la fila (Pitfall 7); problemas del original (ausente, alterado, ilegible) dejan la
  importación FALLIDA; un error inesperado de una fila la deja en error y va a Sentry sin valores.
  La bodega principal activa se lee una vez y va en cada IMILE_LLEGADA (D-15 de 2.2); sin ella, la
  importación queda FALLIDA `SIN_BODEGA_PRINCIPAL` antes de procesar filas.
- `obtener_importacion` lee el reporte con el contexto RLS que ya trae la sesión (no lo fija) y exige que la
  cuenta de la importación use el conector.

Ninguna línea de este módulo escribe en app.eventos ni en app.envios: eso solo lo hace `registrar_evento`
(regla 3). `app.set_contexto` es local a la transacción: se fija al comienzo de cada una (Pitfall 6).
"""

import hashlib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime

import sentry_sdk
from sqlalchemy import RowMapping, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import conexion_caida, fijar_contexto
from app.core.errors import ErrorDominio
from app.core.idempotency import ejecutar_idempotente, reemplazar_respuesta
from app.modules.conectores.imile import lectura, payloads, storage
from app.modules.conectores.imile.columnas import TipoArchivo
from app.modules.conectores.imile.errores import (
    ArchivoDemasiadoGrande,
    ArchivoInvalido,
    ArchivoNoReconocido,
    CuentaSinContrato,
    ErrorFila,
    ImportacionNoEncontrada,
    OriginalNoEncontrado,
)
from app.modules.conectores.imile.esquemas import (
    ConteosOut,
    FilaImportacionOut,
    ImportacionOut,
    OrigenImportacion,
    PaginaImportacionesOut,
    ReporteImportacionOut,
    ResultadoFila,
)
from app.modules.conectores.imile.lectura import FilaLeida
from app.modules.conectores.imile.normalizacion import Catalogos, clave_catalogo
from app.modules.cuentas.servicio import exigir_conector
from app.modules.envios.errores import EventoIdReutilizado
from app.modules.envios.esquemas import EventoRegistrado
from app.modules.envios.estados import MARCA_FUERA_COBERTURA, MARCA_SIN_LLEGADA
from app.modules.envios.servicio import contrato_vigente, exigir_cuenta_activa, registrar_evento

_CONTEOS = tuple(ConteosOut.model_fields)
#: Estados finales con filas aplicadas (tras ellos se recalcula la calidad, D-11 de 1.3).
COMPLETADAS = frozenset({"COMPLETADA", "COMPLETADA_CON_ERRORES"})
_TERMINALES = COMPLETADAS | {"FALLIDA"}
#: Estados en los que un reenvío con la misma clave vuelve a encolar el procesamiento (reanudable).
_POR_ENCOLAR = frozenset({"PENDIENTE", "PROCESANDO"})
_AMBITO = "importaciones-imile"


@dataclass(frozen=True)
class ImportacionCreada:
    """Importación registrada y si hay que encolar su procesamiento (estado PENDIENTE en la base)."""

    importacion: ImportacionOut
    encolar: bool


def _exigir_contrato(s: Session, cuenta_id: uuid.UUID) -> None:
    """Contrato vigente en la fecha de Bogotá (mismo criterio que registrar_evento); si no, CuentaSinContrato.

    No depende del nombre de la cuenta (D-07 de 0.4).
    """
    if contrato_vigente(s, cuenta_id) is None:
        raise CuentaSinContrato()


def _exigir_cuenta_activa(s: Session, cuenta_id: uuid.UUID) -> None:
    """D-11 de 2.1: una cuenta INACTIVA no crea importaciones nuevas → CuentaInactiva (409 CUENTA_INACTIVA).

    Pregunta 3 de RESEARCH (adoptada): solo se exige al crear la importación. Una importación ya encolada
    antes de desactivar la cuenta termina; `procesar_importacion` no vuelve a exigirlo y las filas de guías
    nuevas quedan en error por fila CUENTA_INACTIVA (lo rechaza `registrar_evento` al crear el envío), sin
    abortar el lote; las filas de envíos existentes se aplican.
    """
    exigir_cuenta_activa(s, cuenta_id)


def _importacion_out(fila: RowMapping) -> ImportacionOut:
    return ImportacionOut.model_validate(
        {**fila, "conteos": ConteosOut.model_validate({c: fila[c] for c in _CONTEOS})}
    )


_SELECT_IMPORTACION = "select * from app.importaciones where id = :id"
_SELECT_IMPORTACION_BLOQUEADA = _SELECT_IMPORTACION + " for update"


def _leer_importacion(s: Session, importacion_id: uuid.UUID, *, bloquear: bool = False) -> RowMapping:
    sql = _SELECT_IMPORTACION_BLOQUEADA if bloquear else _SELECT_IMPORTACION
    fila = s.execute(text(sql), {"id": importacion_id}).mappings().one_or_none()
    if fila is None:  # no existe o la RLS no la deja ver
        raise ImportacionNoEncontrada()
    return fila


# Un solo WHERE para el total y la página; `tipo` y `estado` filtran solo si vienen.
_IMPORTACIONES_FILTRADAS = """
    from app.importaciones
    where cuenta_id = :c
      and (cast(:t as text) is null or tipo = :t)
      and (cast(:e as text) is null or estado = :e)
"""
_TOTAL_IMPORTACIONES = "select count(*)" + _IMPORTACIONES_FILTRADAS
_PAGINA_IMPORTACIONES = (
    "select *" + _IMPORTACIONES_FILTRADAS + " order by creado_en desc, id offset :pos limit :lim"
)


def listar_importaciones(
    s: Session,
    cuenta_id: uuid.UUID,
    *,
    tipo: str | None,
    estado: str | None,
    posicion: int,
    limite: int,
) -> PaginaImportacionesOut:
    """Historial de importaciones de la cuenta, más reciente primero (D-01.2 de 1.5).

    Usa el contexto RLS que ya trae la sesión; `tipo` y `estado` filtran solo si vienen.
    """
    filtros = {"c": cuenta_id, "t": tipo, "e": estado}
    total = s.execute(text(_TOTAL_IMPORTACIONES), filtros).scalar_one()
    filas = (
        s.execute(text(_PAGINA_IMPORTACIONES), {**filtros, "pos": posicion, "lim": limite}).mappings().all()
    )
    return PaginaImportacionesOut(
        total=total, posicion=posicion, limite=limite, items=[_importacion_out(f) for f in filas]
    )


def crear_importacion(
    s: Session,
    *,
    cuenta_id: uuid.UUID,
    datos: bytes,
    nombre_archivo: str | None,
    origen: OrigenImportacion,
    principal: Principal | None,
    clave: str | None,
) -> ImportacionCreada:
    """Valida, guarda el original en Storage y registra la importación PENDIENTE; hace commit.

    El tipo se detecta antes de subir nada (422 sin tocar Storage ni la base). Con `clave`, reenviar el mismo
    archivo a la misma cuenta devuelve la misma importación; otro archivo con la misma clave es 422.
    """
    tipo = lectura.tipo_de(datos)  # también rechaza el archivo demasiado grande
    fijar_contexto(s, principal)
    _exigir_cuenta_activa(s, cuenta_id)
    exigir_conector(s, cuenta_id, "IMILE")
    _exigir_contrato(s, cuenta_id)
    sha256 = hashlib.sha256(datos).hexdigest()

    def insertar() -> ImportacionOut:
        ruta = storage.ruta_original(sha256, datetime.now(UTC))
        storage.subir(ruta, datos)
        fila = (
            s.execute(
                text(
                    "insert into app.importaciones"
                    " (cuenta_id, tipo, sha256, ruta_storage, nombre_archivo, origen, usuario_id)"
                    " values (:c, :t, :sha, :ruta, :nombre, :origen, cast(:u as uuid)) returning *"
                ),
                {
                    "c": cuenta_id,
                    "t": tipo.value,
                    "sha": sha256,
                    "ruta": ruta,
                    "nombre": nombre_archivo,
                    "origen": origen,
                    "u": principal.user_id if principal else None,
                },
            )
            .mappings()
            .one()
        )
        return _importacion_out(fila)

    if clave is None:
        importacion = insertar()
    else:
        # Savepoint: si otra petición con la misma clave guardó primero (carrera), ejecutar_idempotente
        # devuelve la suya y la importación insertada aquí se deshace en vez de quedar huérfana.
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
                cuerpo={"sha256": sha256, "cuenta_id": str(cuenta_id), "tipo": tipo.value},
                ejecutar=ejecutar,
            )
        except BaseException:
            punto.rollback()
            raise
        if insertada and insertada[0] != str(respuesta["id"]):
            punto.rollback()
        else:
            punto.commit()
        # Estado actual (no el guardado en la respuesta idempotente): un reenvío de algo ya completado no se
        # encola otra vez; uno PENDIENTE (caída entre el commit y el encolado) o PROCESANDO (el job se cayó a
        # mitad; es reanudable y el lock por importación evita dos a la vez) sí. Uno que quedó FALLIDA
        # (original ausente, alterado o ilegible) es una importación nueva y la clave pasa a devolver esa.
        importacion = _importacion_out(_leer_importacion(s, uuid.UUID(str(respuesta["id"]))))
        if importacion.estado == "FALLIDA":
            importacion = insertar()
            reemplazar_respuesta(
                s, ambito=_AMBITO, clave=clave, respuesta=importacion.model_dump(mode="json")
            )
    s.commit()
    return ImportacionCreada(importacion=importacion, encolar=importacion.estado in _POR_ENCOLAR)


def obtener_importacion(
    s: Session,
    importacion_id: uuid.UUID,
    *,
    resultado: ResultadoFila | None = None,
    desde_fila: int = 2,
    limite: int = 100,
) -> ReporteImportacionOut:
    """Reporte con una página de filas (`fila >= desde_fila`, a lo sumo `limite`), con el contexto de `s`."""
    importacion = _importacion_out(_leer_importacion(s, importacion_id))
    exigir_conector(s, importacion.cuenta_id, "IMILE")
    filas = (
        s.execute(
            text(
                "select fila, guia, resultado, motivo, diferencias, marcas, evento_id, envio_id"
                " from app.importacion_filas where importacion_id = :id and fila >= :desde"
                " and (cast(:r as text) is null or resultado = :r)"
                " order by fila limit :lim"
            ),
            {"id": importacion_id, "desde": desde_fila, "r": resultado, "lim": limite + 1},
        )
        .mappings()
        .all()
    )
    pagina = [FilaImportacionOut.model_validate(f) for f in filas[:limite]]
    siguiente = filas[limite]["fila"] if len(filas) > limite else None
    return ReporteImportacionOut(**importacion.model_dump(), filas=pagina, siguiente_fila=siguiente)


def marcar_fallida(s: Session, importacion_id: uuid.UUID, error: str) -> None:
    """Deja la importación FALLIDA con el código del error; hace commit. Un id inexistente es no-op.

    El no-op evita que un job huérfano (plan 06) falle en bucle.
    """
    fijar_contexto(s, None)
    s.execute(
        text(
            "update app.importaciones set estado = 'FALLIDA', error = :e, terminado_en = now() where id = :id"
        ),
        {"id": importacion_id, "e": error},
    )
    s.commit()


# --- procesamiento ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Contexto:
    """Lo que comparten todas las filas de una importación."""

    importacion_id: uuid.UUID
    cuenta_id: uuid.UUID
    tipo: TipoArchivo
    origen: payloads.Origen
    catalogos: Catalogos
    bodega_principal: uuid.UUID


#: Código de FALLIDA cuando no hay bodega principal activa (D-11/D-15 de 2.2): sin ella, una llegada dejaría
#: custodia BODEGA sin custodio.
SIN_BODEGA_PRINCIPAL = "SIN_BODEGA_PRINCIPAL"


def _bodega_principal(s: Session) -> uuid.UUID | None:
    """Id de la bodega principal activa del catálogo (D-15 de 2.2); se lee una vez por importación."""
    bodega = s.execute(text("select id from app.bodegas where principal and activo")).scalar_one_or_none()
    return None if bodega is None else uuid.UUID(str(bodega))


def _catalogo(s: Session, tabla: str) -> dict[str, str]:
    """`clave_catalogo(nombre|alias) → código` de los registros activos de un catálogo."""
    sql = {
        "municipios": "select codigo, nombre, alias from app.municipios where activo",
        "tipos_receptor": "select codigo, nombre, alias from app.tipos_receptor where activo",
    }[tabla]
    return {
        clave_catalogo(texto): codigo
        for codigo, nombre, alias in s.execute(text(sql))
        for texto in (nombre, *alias)
        if texto and texto.strip()
    }


def _insertar_fila(
    s: Session,
    ctx: _Contexto,
    fila: int,
    resultado: ResultadoFila,
    *,
    guia: str | None = None,
    motivo: str | None = None,
    diferencias: list[str] | None = None,
    marcas: list[str] | None = None,
    evento_id: uuid.UUID | None = None,
    envio_id: uuid.UUID | None = None,
) -> None:
    s.execute(
        text(
            "insert into app.importacion_filas (importacion_id, cuenta_id, fila, guia, resultado, motivo,"
            " diferencias, marcas, evento_id, envio_id)"
            " values (:i, :c, :f, :g, :r, :m, :d, :ma, :ev, :en)"
            " on conflict (importacion_id, fila) do nothing"
        ),
        {
            "i": ctx.importacion_id,
            "c": ctx.cuenta_id,
            "f": fila,
            "g": guia,
            "r": resultado,
            "m": motivo,
            "d": diferencias or [],
            "ma": marcas or [],
            "ev": evento_id,
            "en": envio_id,
        },
    )


def _resultado(r: EventoRegistrado) -> ResultadoFila:
    if r.duplicado:
        return "repetida"
    if r.conflicto is not None:
        return "conflicto"
    return "creada" if r.envio_creado else "aplicada"


def _envio_del_evento(s: Session, evento_id: uuid.UUID) -> uuid.UUID | None:
    envio = s.execute(text("select envio_id from app.eventos where id = :id"), {"id": evento_id}).scalar()
    return None if envio is None else uuid.UUID(str(envio))


def _reiniciar_transaccion(s: Session) -> None:
    """Descarta lo hecho por la fila y vuelve a fijar el contexto de sistema (es local a la transacción)."""
    s.rollback()
    fijar_contexto(s, None)


def _procesar_fila(s: Session, ctx: _Contexto, fila: FilaLeida) -> None:
    """Una fila en su propia transacción: evento y fila del reporte se confirman juntos o ninguno."""
    fijar_contexto(s, None)
    try:
        armada = payloads.armar(
            ctx.tipo,
            fila,
            cuenta_id=ctx.cuenta_id,
            origen=ctx.origen,
            catalogos=ctx.catalogos,
            bodega=ctx.bodega_principal,
        )
    except ErrorFila as e:
        _insertar_fila(s, ctx, fila.numero, "error", motivo=e.motivo)
        s.commit()
        return
    try:
        r = registrar_evento(s, armada.evento, envio_nuevo=armada.envio)
        _insertar_fila(
            s,
            ctx,
            fila.numero,
            _resultado(r),
            guia=armada.guia,
            marcas=r.marcas,
            evento_id=r.evento_id,
            envio_id=r.envio_id,
        )
    except EventoIdReutilizado as e:
        # D-11: mismo id con otro contenido; gana la primera versión y la fila lo reporta sin valores.
        _reiniciar_transaccion(s)
        _insertar_fila(
            s,
            ctx,
            fila.numero,
            "repetida",
            guia=armada.guia,
            diferencias=e.diferencias,
            evento_id=armada.evento.id,
            envio_id=_envio_del_evento(s, armada.evento.id),
        )
    except ErrorDominio as e:
        _reiniciar_transaccion(s)
        _insertar_fila(s, ctx, fila.numero, "error", guia=armada.guia, motivo=e.codigo)
    except DBAPIError as e:
        if conexion_caida(e):
            # La base se cayó: se propaga para que el job reintente; la fila no se escribe (Pitfall 7).
            with suppress(DBAPIError):
                s.rollback()
            raise
        _inesperado(s, ctx, fila.numero, armada.guia, e)
    except Exception as e:  # una fila rara no debe tumbar la importación entera
        _inesperado(s, ctx, fila.numero, armada.guia, e)
    s.commit()


def _inesperado(s: Session, ctx: _Contexto, fila: int, guia: str, e: Exception) -> None:
    """Fila en error ERROR_INESPERADO y aviso a Sentry solo con metadatos (sin frames ni valores)."""
    _reiniciar_transaccion(s)
    _insertar_fila(s, ctx, fila, "error", guia=guia, motivo="ERROR_INESPERADO")
    sentry_sdk.capture_message(
        f"importación IMILE: fila con error inesperado ({type(e).__name__})",
        level="error",
        tags={"importacion_id": str(ctx.importacion_id), "fila": str(fila)},
    )


def _cerrar(s: Session, importacion_id: uuid.UUID) -> ImportacionOut:
    """Contadores = agregado de importacion_filas; estado final según haya errores; hace commit."""
    fijar_contexto(s, None)
    fila = (
        s.execute(
            text(
                "update app.importaciones i set"
                " creadas = a.creadas, aplicadas = a.aplicadas, repetidas = a.repetidas,"
                " conflictos = a.conflictos, errores = a.errores,"
                " sin_llegada_registrada = a.sin_llegada, fuera_cobertura = a.fuera_cobertura,"
                " estado = case when a.errores > 0 then 'COMPLETADA_CON_ERRORES' else 'COMPLETADA' end,"
                " terminado_en = now()"
                " from (select"
                "  count(*) filter (where resultado = 'creada') as creadas,"
                "  count(*) filter (where resultado = 'aplicada') as aplicadas,"
                "  count(*) filter (where resultado = 'repetida') as repetidas,"
                "  count(*) filter (where resultado = 'conflicto') as conflictos,"
                "  count(*) filter (where resultado = 'error') as errores,"
                "  count(*) filter (where resultado not in ('repetida', 'error') and :sin = any(marcas))"
                "   as sin_llegada,"
                "  count(*) filter (where resultado not in ('repetida', 'error') and :fuera = any(marcas))"
                "   as fuera_cobertura"
                "  from app.importacion_filas where importacion_id = :id) a"
                " where i.id = :id returning i.*"
            ),
            {"id": importacion_id, "sin": MARCA_SIN_LLEGADA, "fuera": MARCA_FUERA_COBERTURA},
        )
        .mappings()
        .one()
    )
    s.commit()
    return _importacion_out(fila)


def _releer(s: Session, importacion_id: uuid.UUID) -> ImportacionOut:
    fijar_contexto(s, None)
    imp = _importacion_out(_leer_importacion(s, importacion_id))
    s.commit()
    return imp


def _filas_del_original(s: Session, imp: RowMapping) -> list[FilaLeida] | None:
    """Filas del original guardado; None si quedó FALLIDA (ausente, alterado, ilegible o de otro tipo).

    `StorageNoDisponible` y `StorageNoConfigurado` se propagan: el job reintenta (plan 06).
    """
    importacion_id = uuid.UUID(str(imp["id"]))
    try:
        datos = storage.descargar(imp["ruta_storage"])
    except OriginalNoEncontrado as e:
        marcar_fallida(s, importacion_id, e.codigo)
        return None
    if hashlib.sha256(datos).hexdigest() != imp["sha256"]:  # T-01.2-20: original sustituido
        marcar_fallida(s, importacion_id, "SHA256_NO_COINCIDE")
        return None
    try:
        tipo, filas = lectura.leer(datos)
    except (ArchivoInvalido, ArchivoNoReconocido, ArchivoDemasiadoGrande) as e:
        marcar_fallida(s, importacion_id, e.codigo)
        return None
    if tipo.value != imp["tipo"]:
        marcar_fallida(s, importacion_id, "TIPO_NO_COINCIDE")
        return None
    return filas


@contextmanager
def _bloqueo_importacion(s: Session, importacion_id: uuid.UUID) -> Iterator[bool]:
    """Advisory lock de sesión por importación en una conexión propia, abierta durante todo el proceso.

    Es de sesión (no de transacción) para sobrevivir a los commits por fila, y va en una conexión aparte
    porque la `Session` puede devolver la suya al pool entre transacciones. Si no se puede soltar, la
    conexión se invalida (cerrarla libera el lock; devolverla al pool lo dejaría tomado).
    """
    clave = {"k": f"importacion-imile:{importacion_id}"}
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


def procesar_importacion(s: Session, importacion_id: uuid.UUID) -> ImportacionOut:
    """Procesa la importación fila por fila con commit por fila; reanudable e idempotente.

    Una importación ya terminada se devuelve sin tocar. Las filas ya escritas en importacion_filas
    (unique (importacion_id, fila)) se saltan, así que reanudar tras una caída no duplica nada. Si otra
    ejecución tiene la importación (advisory lock), se devuelve su estado actual sin procesar.
    """
    with _bloqueo_importacion(s, importacion_id) as obtenido:
        if not obtenido:
            return _releer(s, importacion_id)
        return _procesar(s, importacion_id)


def _procesar(s: Session, importacion_id: uuid.UUID) -> ImportacionOut:
    fijar_contexto(s, None)
    imp = _leer_importacion(s, importacion_id, bloquear=True)
    if imp["estado"] in _TERMINALES:
        s.rollback()
        return _importacion_out(imp)
    s.execute(
        text(
            "update app.importaciones set estado = 'PROCESANDO', iniciado_en = coalesce(iniciado_en, now())"
            " where id = :id"
        ),
        {"id": importacion_id},
    )
    s.commit()

    filas = _filas_del_original(s, imp)
    if filas is None:
        return _releer(s, importacion_id)

    fijar_contexto(s, None)
    bodega = _bodega_principal(s)
    if bodega is None:
        # Antes de procesar filas: ningún evento sale sin custodio (D-11 de 2.2).
        marcar_fallida(s, importacion_id, SIN_BODEGA_PRINCIPAL)
        return _releer(s, importacion_id)
    ctx = _Contexto(
        importacion_id=importacion_id,
        cuenta_id=uuid.UUID(str(imp["cuenta_id"])),
        tipo=TipoArchivo(imp["tipo"]),
        origen=payloads.Origen(importacion_id=importacion_id, sha256=imp["sha256"]),
        catalogos=Catalogos(municipios=_catalogo(s, "municipios"), receptores=_catalogo(s, "tipos_receptor")),
        bodega_principal=bodega,
    )
    hechas = set(
        s.execute(
            text("select fila from app.importacion_filas where importacion_id = :id"), {"id": importacion_id}
        ).scalars()
    )
    s.execute(
        text("update app.importaciones set filas_total = :n where id = :id"),
        {"id": importacion_id, "n": len(filas)},
    )
    s.commit()

    for fila in filas:
        if fila.numero not in hechas:
            _procesar_fila(s, ctx, fila)
    return _cerrar(s, importacion_id)
