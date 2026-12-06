"""Repartidores y tarifas con auditoría: el mismo servicio para la API y el CLI de carga (fase 1.4; D-04,
D-05, D-11, R14).

Los servicios no hacen commit. La auditoría guarda ids y marcas (`documento_cambiado`), nunca el nombre ni el
número de documento en claro (Pitfall 8). No hay reglas de subordinación: ningún bloqueo, sanción ni descuento
automático (PR-11).

Cambiar una tarifa que cambia la tarifa vigente de cargos ya generados exige `corregir` con motivo: se
reversan y se regeneran en la misma transacción del coordinador (D-05, D-04).
"""

# ruff: noqa: S608
import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.engine import RowMapping
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.conectores.imile.normalizacion import normalizar_texto
from app.modules.liquidacion import calculo
from app.modules.liquidacion.auditoria import auditar
from app.modules.liquidacion.calculo import Tarifa
from app.modules.liquidacion.cargos_servicio import (
    CargoActivo,
    cargos_activos_del_repartidor_en_todas_las_cuentas,
    tomar_bloqueos,
)
from app.modules.liquidacion.errores import (
    MotivoObligatorio,
    RepartidorDuplicado,
    RepartidorNoEncontrado,
    TarifaAfectaCargos,
    TarifaNoEncontrada,
    TarifaSolapada,
    TarifaVigenciaInvalida,
)
from app.modules.liquidacion.esquemas import (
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
_UNICO_DOCUMENTO = "repartidores_documento_unico"
_SIN_SOLAPE = "tarifas_sin_solape"

_COL_REP = "id, nombre, tipo_documento, documento, activo"
_REPARTIDORES = text(f"select {_COL_REP} from app.repartidores order by nombre, id")
_REPARTIDOR = text(f"select {_COL_REP} from app.repartidores where id = :id for update")
_INSERTAR_REPARTIDOR = text(
    "insert into app.repartidores (nombre, nombre_normalizado, tipo_documento, documento, activo)"
    f" values (:nombre, :nn, :tipo, :doc, :activo) returning {_COL_REP}"
)
_ACTUALIZAR_REPARTIDOR = text(
    "update app.repartidores set nombre = :nombre, nombre_normalizado = :nn, tipo_documento = :tipo,"
    f" documento = :doc, activo = :activo where id = :id returning {_COL_REP}"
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
_CUENTAS_CON_CARGOS = text(
    "select distinct cuenta_id from app.cargos where repartidor_id = :r and cantidad = 1"
)


def _restriccion(e: IntegrityError) -> str | None:
    diag = getattr(e.orig, "diag", None)
    nombre = getattr(diag, "constraint_name", None)
    return nombre if isinstance(nombre, str) else None


def _repartidor_out(f: RowMapping) -> RepartidorOut:
    return RepartidorOut(
        id=f["id"],
        nombre=f["nombre"],
        tipo_documento=f["tipo_documento"],
        numero_documento=f["documento"],
        activo=f["activo"],
        sin_documento=f["documento"] is None,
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


def listar_repartidores(s: Session) -> list[RepartidorOut]:
    return [_repartidor_out(f) for f in s.execute(_REPARTIDORES).mappings()]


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


def crear_repartidor(s: Session, datos: RepartidorIn, *, actor_id: uuid.UUID) -> RepartidorOut:
    params = {
        "nombre": datos.nombre,
        "nn": normalizar_texto(datos.nombre),
        "tipo": datos.tipo_documento,
        "doc": datos.numero_documento,
        "activo": datos.activo,
    }
    try:
        with s.begin_nested():
            f = s.execute(_INSERTAR_REPARTIDOR, params).mappings().one()
    except IntegrityError as e:
        if _restriccion(e) == _UNICO_DOCUMENTO:
            raise RepartidorDuplicado() from e
        raise
    auditar(
        s,
        actor_id=actor_id,
        accion="REPARTIDOR_CREADO",
        objeto=OBJETO_REPARTIDOR,
        objeto_id=f["id"],
        antes=None,
        despues={"documento": f["documento"] is not None, "activo": f["activo"]},
        motivo=None,
    )
    return _repartidor_out(f)


def actualizar_repartidor(
    s: Session, repartidor_id: uuid.UUID, cambios: RepartidorCambiosIn, *, actor_id: uuid.UUID
) -> RepartidorOut:
    actual = s.execute(_REPARTIDOR, {"id": repartidor_id}).mappings().first()
    if actual is None:
        raise RepartidorNoEncontrado()
    campos = cambios.model_fields_set
    nombre = cambios.nombre if "nombre" in campos and cambios.nombre is not None else actual["nombre"]
    tipo = cambios.tipo_documento if "tipo_documento" in campos else actual["tipo_documento"]
    doc = cambios.numero_documento if "numero_documento" in campos else actual["documento"]
    activo = cambios.activo if "activo" in campos and cambios.activo is not None else actual["activo"]
    params = {
        "id": repartidor_id,
        "nombre": nombre,
        "nn": normalizar_texto(nombre),
        "tipo": tipo,
        "doc": doc,
        "activo": activo,
    }
    try:
        with s.begin_nested():
            f = s.execute(_ACTUALIZAR_REPARTIDOR, params).mappings().one()
    except IntegrityError as e:
        if _restriccion(e) == _UNICO_DOCUMENTO:
            raise RepartidorDuplicado() from e
        raise
    despues: dict[str, Any] = {}
    if (tipo, doc) != (actual["tipo_documento"], actual["documento"]):
        despues["documento_cambiado"] = True
    if nombre != actual["nombre"]:
        despues["nombre_cambiado"] = True
    if activo != actual["activo"]:
        despues["activo"] = activo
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
    return _repartidor_out(f)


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


def _exigir_repartidor(s: Session, repartidor_id: uuid.UUID) -> None:
    if s.execute(_REPARTIDOR, {"id": repartidor_id}).first() is None:
        raise RepartidorNoEncontrado()


def _bloquear_cuentas(s: Session, repartidor_id: uuid.UUID) -> None:
    """Bloqueos de cada cuenta con cargos del repartidor, en orden de cuenta_id (sin interbloqueos)."""
    cuentas = sorted(s.execute(_CUENTAS_CON_CARGOS, {"r": repartidor_id}).scalars(), key=lambda c: c.int)
    for cuenta in cuentas:
        tomar_bloqueos(s, cuenta)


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
    _exigir_repartidor(s, repartidor_id)
    _validar_vigencia(datos.vigente_desde, datos.vigente_hasta)
    _bloquear_cuentas(s, repartidor_id)
    params = {
        "r": repartidor_id,
        "m": datos.municipio_codigo,
        "v": datos.valor,
        "d": datos.vigente_desde,
        "h": datos.vigente_hasta,
    }
    try:
        with s.begin_nested():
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
    except IntegrityError as e:
        if _restriccion(e) == _SIN_SOLAPE:
            raise TarifaSolapada() from e
        raise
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
    _exigir_repartidor(s, repartidor_id)
    actual = s.execute(_TARIFA, {"id": tarifa_id, "r": repartidor_id}).mappings().first()
    if actual is None:
        raise TarifaNoEncontrada()
    valor = cambios.valor if cambios.valor is not None else actual["valor"]
    hasta = cambios.vigente_hasta if "vigente_hasta" in cambios.model_fields_set else actual["vigente_hasta"]
    _validar_vigencia(actual["vigente_desde"], hasta)
    _bloquear_cuentas(s, repartidor_id)
    try:
        with s.begin_nested():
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
    except IntegrityError as e:
        if _restriccion(e) == _SIN_SOLAPE:
            raise TarifaSolapada() from e
        raise
    return _tarifa_out(f)
