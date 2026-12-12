"""Repartidores y tarifas con auditoría: el mismo servicio para la API y el CLI de carga (fase 1.4; D-04,
D-05, D-11, R14).

Los servicios no hacen commit. La auditoría guarda ids y marcas (`documento_cambiado`), nunca el nombre ni el
número de documento en claro (Pitfall 8). No hay reglas de subordinación: ningún bloqueo, sanción ni descuento
automático (PR-11).

Cambiar una tarifa que cambia la tarifa vigente de cargos ya generados exige `corregir` con motivo: se
reversan y se regeneran en la misma transacción del coordinador (D-05, D-04).
"""

# ruff: noqa: S608
import json
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.engine import RowMapping
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.conectores.imile.normalizacion import normalizar_texto
from app.modules.envios.plazos import BOGOTA
from app.modules.liquidacion import calculo
from app.modules.liquidacion.auditoria import auditar
from app.modules.liquidacion.calculo import Tarifa
from app.modules.liquidacion.cargos_servicio import (
    CargoActivo,
    bloquear_tarifas,
    cargos_activos_del_repartidor_en_todas_las_cuentas,
)
from app.modules.liquidacion.errores import (
    CategoriaInvalida,
    DocumentoRepetido,
    DocumentoTipoNoValido,
    MotivoObligatorio,
    MunicipioInvalido,
    RepartidorDuplicado,
    RepartidorNoEncontrado,
    TarifaAfectaCargos,
    TarifaNoEncontrada,
    TarifaSolapada,
    TarifaVigenciaInvalida,
    VencimientoRequerido,
    VinculacionNoValida,
)
from app.modules.liquidacion.esquemas import (
    AlertaDocumentos,
    DocumentoRepartidorIn,
    DocumentoRepartidorOut,
    EstadoDocumento,
    RepartidorCambiosIn,
    RepartidorIn,
    RepartidorOut,
    TarifaCambiosIn,
    TarifaIn,
    TarifaOut,
)
from app.modules.liquidacion.reversos import revertir_y_regenerar, tarifas_de

OBJETO_REPARTIDOR = "repartidores"
OBJETO_TARIFA = "tarifas_repartidor"
TIPO_LICENCIA = "LICENCIA"
_UNICO_DOCUMENTO = "repartidores_documento_unico"
_SIN_SOLAPE = "tarifas_sin_solape"

AVISO_DIAS_DEFECTO = 30
VINCULACION_DEFECTO = "POR_ENTREGA"
_ORDEN_ALERTA: dict[str, int] = {"VIGENTE": 0, "POR_VENCER": 1, "VENCIDO": 2}

_COL_REP = "id, nombre, tipo_documento, documento, activo, vinculacion, documentos, usuario_id, municipios"
_REPARTIDORES = text(f"select {_COL_REP} from app.repartidores order by nombre, id")
_REPARTIDORES_LIBRES = text(
    f"select {_COL_REP} from app.repartidores where usuario_id is null order by nombre, id"
)
_AVISO_DIAS = text("select valor from app.parametros where clave = 'documentos_aviso_dias'")
_VINCULACION_ACTIVA = text("select 1 from app.vinculaciones where codigo = :c and activo")
_TIPOS_DOCUMENTO = text("select codigo, vence from app.tipos_documento_repartidor where activo")
_CATEGORIA_ACTIVA = text("select 1 from app.categorias_licencia where codigo = :c and activo")
_MUNICIPIOS_EXISTENTES = text("select count(*) from app.municipios where codigo = any(:c)")
_REPARTIDOR = text(f"select {_COL_REP} from app.repartidores where id = :id for update")
_INSERTAR_REPARTIDOR = text(
    "insert into app.repartidores (nombre, nombre_normalizado, tipo_documento, documento, activo,"
    " vinculacion, documentos, municipios)"
    " values (:nombre, :nn, :tipo, :doc, :activo, :vinc, cast(:docs as jsonb), :mun)"
    f" returning {_COL_REP}"
)
_ACTUALIZAR_REPARTIDOR = text(
    "update app.repartidores set nombre = :nombre, nombre_normalizado = :nn, tipo_documento = :tipo,"
    " documento = :doc, activo = :activo, vinculacion = :vinc, documentos = cast(:docs as jsonb),"
    f" municipios = :mun where id = :id returning {_COL_REP}"
)
_POR_DOCUMENTO = text(
    "select id from app.repartidores where documento = :doc"
    " and (cast(:tipo as text) is null or tipo_documento = :tipo)"
)
_POR_NOMBRE = text("select id from app.repartidores where nombre_normalizado = :nn")
_COL_TAR = "id, repartidor_id, valor, vigente_desde, vigente_hasta, municipio_codigo"
_TARIFAS = text(
    f"select {_COL_TAR} from app.tarifas_repartidor where repartidor_id = :r order by vigente_desde desc, id"
)
_TARIFA = text(
    f"select {_COL_TAR} from app.tarifas_repartidor where id = :id and repartidor_id = :r for update"
)
_INSERTAR_TARIFA = text(
    "insert into app.tarifas_repartidor (repartidor_id, municipio_codigo, valor, vigente_desde,"
    " vigente_hasta)"
    f" values (:r, :m, :v, :d, :h) returning {_COL_TAR}"
)
_ACTUALIZAR_TARIFA = text(
    f"update app.tarifas_repartidor set valor = :v, vigente_hasta = :h where id = :id returning {_COL_TAR}"
)
_EXISTE_REPARTIDOR = text("select 1 from app.repartidores where id = :id")


def _restriccion(e: IntegrityError) -> str | None:
    diag = getattr(e.orig, "diag", None)
    nombre = getattr(diag, "constraint_name", None)
    return nombre if isinstance(nombre, str) else None


@contextmanager
def _savepoint(s: Session, restriccion: str, error: Callable[[], ErrorDominio]) -> Iterator[None]:
    """SAVEPOINT cuya violación de `restriccion` se vuelve el error de dominio; otra integridad se propaga."""
    try:
        with s.begin_nested():
            yield
    except IntegrityError as e:
        if _restriccion(e) == restriccion:
            raise error() from e
        raise


def estado_documento(d: DocumentoRepartidorIn, hoy: date, aviso_dias: int) -> EstadoDocumento:
    """Estado de vencimiento con `hoy` (Bogotá) inyectado; el navegador no calcula fechas (regla 5)."""
    if d.vence is None:
        return "SIN_FECHA"
    if d.vence < hoy:
        return "VENCIDO"
    if d.vence <= hoy + timedelta(days=aviso_dias):
        return "POR_VENCER"
    return "VIGENTE"


def _alerta(estados: Sequence[EstadoDocumento]) -> AlertaDocumentos:
    """El peor estado de los documentos; SIN_FECHA no alerta."""
    if not estados:
        return "SIN_DOCUMENTOS"
    peor = max(_ORDEN_ALERTA.get(e, 0) for e in estados)
    return "VENCIDO" if peor == 2 else "POR_VENCER" if peor == 1 else "VIGENTE"


def hoy_bogota() -> date:
    return datetime.now(UTC).astimezone(BOGOTA).date()


def aviso_dias(s: Session) -> int:
    """`documentos_aviso_dias` de app.parametros (2.1); 30 si falta o no es un entero no negativo. Lo usan
    las fichas y la aptitud del vehículo (ADR-029 §4)."""
    valor = s.execute(_AVISO_DIAS).scalar()
    try:
        dias = int(str(valor))
    except ValueError:
        return AVISO_DIAS_DEFECTO
    return dias if dias >= 0 else AVISO_DIAS_DEFECTO


def _documentos_json(docs: Sequence[DocumentoRepartidorIn]) -> str:
    """Sin la clave `categoria` cuando no hay: los documentos de 2.1 se guardan igual que antes."""
    return json.dumps(
        [d.model_dump(mode="json", exclude=None if d.categoria else {"categoria"}) for d in docs]
    )


def _validar_vinculacion(s: Session, codigo: str) -> None:
    if s.execute(_VINCULACION_ACTIVA, {"c": codigo}).first() is None:
        raise VinculacionNoValida()


def _validar_documentos(s: Session, docs: Sequence[DocumentoRepartidorIn]) -> None:
    """Un documento por tipo, tipo del catálogo activo y vencimiento obligatorio si el tipo vence. La
    categoría solo en LICENCIA y del catálogo activo de app.categorias_licencia (PR-13, D-16)."""
    vencen = {r["codigo"]: r["vence"] for r in s.execute(_TIPOS_DOCUMENTO).mappings()}
    vistos: set[str] = set()
    for d in docs:
        if d.tipo not in vencen:
            raise DocumentoTipoNoValido()
        if d.tipo in vistos:
            raise DocumentoRepetido()
        vistos.add(d.tipo)
        if vencen[d.tipo] and d.vence is None:
            raise VencimientoRequerido()
        if d.categoria is not None and (
            d.tipo != TIPO_LICENCIA or s.execute(_CATEGORIA_ACTIVA, {"c": d.categoria}).first() is None
        ):
            raise CategoriaInvalida()


def _municipios(s: Session, codigos: Sequence[str]) -> list[str]:
    """Sin repetidos (en el orden dado) y todos de app.municipios (D-10)."""
    unicos = list(dict.fromkeys(codigos))
    if unicos and s.execute(_MUNICIPIOS_EXISTENTES, {"c": unicos}).scalar_one() != len(unicos):
        raise MunicipioInvalido()
    return unicos


def _repartidor_out(f: RowMapping, hoy: date, aviso: int) -> RepartidorOut:
    docs = [DocumentoRepartidorIn.model_validate(d) for d in f["documentos"]]
    estados = [estado_documento(d, hoy, aviso) for d in docs]
    return RepartidorOut(
        id=f["id"],
        nombre=f["nombre"],
        tipo_documento=f["tipo_documento"],
        numero_documento=f["documento"],
        activo=f["activo"],
        sin_documento=f["documento"] is None,
        vinculacion=f["vinculacion"],
        usuario_id=f["usuario_id"],
        documentos=[
            DocumentoRepartidorOut(**d.model_dump(), estado=e) for d, e in zip(docs, estados, strict=True)
        ],
        alerta_documentos=_alerta(estados),
        municipios=list(f["municipios"]),
    )


def _tarifa_out(f: RowMapping) -> TarifaOut:
    return TarifaOut(**{k: f[k] for k in TarifaOut.model_fields})


def _tarifa_json(t: RowMapping) -> dict[str, Any]:
    return {
        "valor": str(t["valor"]),
        "vigente_desde": t["vigente_desde"].isoformat(),
        "vigente_hasta": None if t["vigente_hasta"] is None else t["vigente_hasta"].isoformat(),
        "municipio_codigo": t["municipio_codigo"],
    }


# --- repartidores --------------------------------------------------------------------------------------


def listar_repartidores(
    s: Session, hoy: date | None = None, *, sin_usuario: bool = False
) -> list[RepartidorOut]:
    """`sin_usuario` deja solo las fichas libres, las que se pueden invitar como usuario (D-17)."""
    hoy, aviso = hoy or hoy_bogota(), aviso_dias(s)
    consulta = _REPARTIDORES_LIBRES if sin_usuario else _REPARTIDORES
    return [_repartidor_out(f, hoy, aviso) for f in s.execute(consulta).mappings()]


def buscar_repartidor(
    s: Session, *, tipo_documento: str | None, numero_documento: str | None, nombre: str
) -> uuid.UUID | Literal["AMBIGUO"] | None:
    """Por documento si viene; si no, por nombre normalizado. Más de uno → AMBIGUO."""
    if numero_documento:
        ids = s.execute(_POR_DOCUMENTO, {"doc": numero_documento, "tipo": tipo_documento}).scalars().all()
    else:
        ids = s.execute(_POR_NOMBRE, {"nn": normalizar_texto(nombre)}).scalars().all()
    if len(ids) > 1:
        return "AMBIGUO"
    return uuid.UUID(str(ids[0])) if ids else None


def crear_repartidor(
    s: Session, datos: RepartidorIn, *, actor_id: uuid.UUID, hoy: date | None = None
) -> RepartidorOut:
    vinculacion = datos.vinculacion or VINCULACION_DEFECTO
    documentos = datos.documentos or []
    _validar_vinculacion(s, vinculacion)
    _validar_documentos(s, documentos)
    municipios = _municipios(s, datos.municipios)
    params = {
        "nombre": datos.nombre,
        "nn": normalizar_texto(datos.nombre),
        "tipo": datos.tipo_documento,
        "doc": datos.numero_documento,
        "activo": datos.activo,
        "vinc": vinculacion,
        "docs": _documentos_json(documentos),
        "mun": municipios,
    }
    with _savepoint(s, _UNICO_DOCUMENTO, RepartidorDuplicado):
        f = s.execute(_INSERTAR_REPARTIDOR, params).mappings().one()
    creado: dict[str, Any] = {"documento": f["documento"] is not None, "activo": f["activo"]}
    if datos.vinculacion is not None:
        creado["vinculacion_cambiada"] = True
    if documentos:
        creado["documentos_cambiados"] = True
    if municipios:
        creado["municipios_cambiados"] = True
    auditar(
        s,
        actor_id=actor_id,
        accion="REPARTIDOR_CREADO",
        objeto=OBJETO_REPARTIDOR,
        objeto_id=f["id"],
        antes=None,
        despues=creado,
        motivo=None,
    )
    return _repartidor_out(f, hoy or hoy_bogota(), aviso_dias(s))


def actualizar_repartidor(
    s: Session,
    repartidor_id: uuid.UUID,
    cambios: RepartidorCambiosIn,
    *,
    actor_id: uuid.UUID,
    hoy: date | None = None,
) -> RepartidorOut:
    actual = s.execute(_REPARTIDOR, {"id": repartidor_id}).mappings().first()
    if actual is None:
        raise RepartidorNoEncontrado()
    campos = cambios.model_fields_set
    nombre = cambios.nombre if "nombre" in campos and cambios.nombre is not None else actual["nombre"]
    tipo = cambios.tipo_documento if "tipo_documento" in campos else actual["tipo_documento"]
    doc = cambios.numero_documento if "numero_documento" in campos else actual["documento"]
    activo = cambios.activo if "activo" in campos and cambios.activo is not None else actual["activo"]
    vinculacion = (
        cambios.vinculacion if "vinculacion" in campos and cambios.vinculacion else actual["vinculacion"]
    )
    if vinculacion != actual["vinculacion"]:
        _validar_vinculacion(s, vinculacion)
    docs_actuales = [DocumentoRepartidorIn.model_validate(d) for d in actual["documentos"]]
    documentos = (
        cambios.documentos if "documentos" in campos and cambios.documentos is not None else docs_actuales
    )
    _validar_documentos(s, documentos)
    municipios_actuales = list(actual["municipios"])
    municipios = _municipios(s, cambios.municipios) if cambios.municipios is not None else municipios_actuales
    params = {
        "id": repartidor_id,
        "nombre": nombre,
        "nn": normalizar_texto(nombre),
        "tipo": tipo,
        "doc": doc,
        "activo": activo,
        "vinc": vinculacion,
        "docs": _documentos_json(documentos),
        "mun": municipios,
    }
    with _savepoint(s, _UNICO_DOCUMENTO, RepartidorDuplicado):
        f = s.execute(_ACTUALIZAR_REPARTIDOR, params).mappings().one()
    despues: dict[str, Any] = {}
    if (tipo, doc) != (actual["tipo_documento"], actual["documento"]):
        despues["documento_cambiado"] = True
    if nombre != actual["nombre"]:
        despues["nombre_cambiado"] = True
    if activo != actual["activo"]:
        despues["activo"] = activo
    if vinculacion != actual["vinculacion"]:
        despues["vinculacion_cambiada"] = True
    if documentos != docs_actuales:
        despues["documentos_cambiados"] = True
    if municipios != municipios_actuales:
        despues["municipios_cambiados"] = True
    auditar(
        s,
        actor_id=actor_id,
        accion="REPARTIDOR_ACTUALIZADO",
        objeto=OBJETO_REPARTIDOR,
        objeto_id=repartidor_id,
        antes=None,
        despues=despues,
        motivo=None,
    )
    return _repartidor_out(f, hoy or hoy_bogota(), aviso_dias(s))


# --- tarifas -------------------------------------------------------------------------------------------


def listar_tarifas(s: Session, repartidor_id: uuid.UUID) -> list[TarifaOut]:
    return [_tarifa_out(f) for f in s.execute(_TARIFAS, {"r": repartidor_id}).mappings()]


def cargos_afectados(
    s: Session, repartidor_id: uuid.UUID, tarifas_resultantes: Sequence[Tarifa]
) -> list[CargoActivo]:
    """Cargos activos del repartidor cuya tarifa vigente, con las tarifas tal como quedarían, ya no es la
    suya o tiene otro valor."""
    afectados = []
    for c in cargos_activos_del_repartidor_en_todas_las_cuentas(s, repartidor_id):
        t = calculo.tarifa_vigente(tarifas_resultantes, repartidor_id, c.fecha_entrega, c.municipio_codigo)
        if t is None or t.id != c.tarifa_id or t.valor != c.valor_unitario:
            afectados.append(c)
    return afectados


def _bloquear_y_exigir_repartidor(s: Session, repartidor_id: uuid.UUID) -> None:
    """Bloqueos de tarifas primero y sin bloquear la fila del repartidor: un generador con los bloqueos de su
    cuenta inserta cargos con FK al repartidor (FOR KEY SHARE) y un FOR UPDATE aquí lo interbloquearía."""
    bloquear_tarifas(s)
    if s.execute(_EXISTE_REPARTIDOR, {"id": repartidor_id}).first() is None:
        raise RepartidorNoEncontrado()


def _regenerar(
    s: Session, repartidor_id: uuid.UUID, *, corregir: bool, motivo: str | None, actor_id: uuid.UUID
) -> int:
    """Reversa y regenera los cargos que la tarifa ya guardada cambia; devuelve cuántos reversó."""
    afectados = cargos_afectados(s, repartidor_id, tarifas_de(s, repartidor_id))
    if not afectados:
        return 0
    if not corregir:
        raise TarifaAfectaCargos()
    if not motivo:
        raise MotivoObligatorio()
    por_cuenta: dict[uuid.UUID, list[CargoActivo]] = defaultdict(list)
    for c in afectados:
        por_cuenta[c.cuenta_id].append(c)
    for cuenta in sorted(por_cuenta, key=lambda c: c.int):
        revertir_y_regenerar(
            s,
            cuenta_id=cuenta,
            cargos=por_cuenta[cuenta],
            repartidor_nuevo=repartidor_id,
            actor_id=actor_id,
            motivo=motivo,
        )
    return len(afectados)


def _validar_vigencia(desde: date, hasta: date | None) -> None:
    if hasta is not None and hasta < desde:
        raise TarifaVigenciaInvalida()


def crear_tarifa(s: Session, repartidor_id: uuid.UUID, datos: TarifaIn, *, actor_id: uuid.UUID) -> TarifaOut:
    """Crea la tarifa. Si cambia la vigente de cargos ya generados exige `corregir` con motivo."""
    _validar_vigencia(datos.vigente_desde, datos.vigente_hasta)
    _bloquear_y_exigir_repartidor(s, repartidor_id)
    params = {
        "r": repartidor_id,
        "m": datos.municipio_codigo,
        "v": datos.valor,
        "d": datos.vigente_desde,
        "h": datos.vigente_hasta,
    }
    with _savepoint(s, _SIN_SOLAPE, TarifaSolapada):
        f = s.execute(_INSERTAR_TARIFA, params).mappings().one()
        reversados = _regenerar(
            s, repartidor_id, corregir=datos.corregir, motivo=datos.motivo, actor_id=actor_id
        )
        auditar(
            s,
            actor_id=actor_id,
            accion="TARIFA_CREADA",
            objeto=OBJETO_TARIFA,
            objeto_id=f["id"],
            antes=None,
            despues={**_tarifa_json(f), "repartidor_id": str(repartidor_id), "reversados": reversados},
            motivo=datos.motivo,
        )
    return _tarifa_out(f)


def corregir_tarifa(
    s: Session,
    repartidor_id: uuid.UUID,
    tarifa_id: uuid.UUID,
    cambios: TarifaCambiosIn,
    *,
    actor_id: uuid.UUID,
) -> TarifaOut:
    """Corrige valor o fin de vigencia. Si cambia la vigente de cargos ya generados exige `corregir`."""
    _bloquear_y_exigir_repartidor(s, repartidor_id)
    actual = s.execute(_TARIFA, {"id": tarifa_id, "r": repartidor_id}).mappings().first()
    if actual is None:
        raise TarifaNoEncontrada()
    valor = cambios.valor if cambios.valor is not None else actual["valor"]
    hasta = cambios.vigente_hasta if "vigente_hasta" in cambios.model_fields_set else actual["vigente_hasta"]
    _validar_vigencia(actual["vigente_desde"], hasta)
    with _savepoint(s, _SIN_SOLAPE, TarifaSolapada):
        f = s.execute(_ACTUALIZAR_TARIFA, {"id": tarifa_id, "v": valor, "h": hasta}).mappings().one()
        reversados = _regenerar(
            s, repartidor_id, corregir=cambios.corregir, motivo=cambios.motivo, actor_id=actor_id
        )
        auditar(
            s,
            actor_id=actor_id,
            accion="TARIFA_CORREGIDA",
            objeto=OBJETO_TARIFA,
            objeto_id=tarifa_id,
            antes=_tarifa_json(actual),
            despues={**_tarifa_json(f), "reversados": reversados},
            motivo=cambios.motivo,
        )
    return _tarifa_out(f)
