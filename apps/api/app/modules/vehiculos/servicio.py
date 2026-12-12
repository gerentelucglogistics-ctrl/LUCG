"""Catálogo de vehículos con conductores autorizados y vehículo por defecto (fase 3.1, R34, D-14, D-15).

- La placa llega normalizada (esquema) y es única: la carrera la resuelve el índice `vehiculos_placa` (409).
- Tipo y categoría del catálogo activo (regla 8); solo se revalidan si cambian, así un código desactivado
  después no impide editar lo demás.
- Propietario coherente: LUCG sin más datos, REPARTIDOR con ficha existente (queda también como conductor
  autorizado) o PROVEEDOR con nombre.
- Un repartidor tiene a lo sumo un vehículo por defecto: marcar uno nuevo quita la marca del anterior en la
  misma transacción (auditado en el vehículo anterior); una carrera choca con `vehiculo_por_defecto` (409).
- Los conductores se reemplazan (delete + insert) al editar; desactivar no los toca.
- Toda escritura se audita con marcas, sin nombres ni placas (T-3.1-29, T-3.1-30). Los servicios no hacen
  commit.
- SOAT y RTM salen con su estado calculado con hoy de Bogotá y `documentos_aviso_dias` (regla 5).
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import RowMapping
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.modules.liquidacion.repartidores import _savepoint, aviso_dias, hoy_bogota
from app.modules.vehiculos.aptitud import estado_vencimiento
from app.modules.vehiculos.errores import (
    CatalogoInvalido,
    ConductorInvalido,
    PlacaDuplicada,
    PorDefectoDuplicado,
    PropietarioInvalido,
    VehiculoNoEncontrado,
)
from app.modules.vehiculos.esquemas import (
    CatalogosVehiculoOut,
    ConductorIn,
    ConductorOut,
    FiltroDocumentos,
    FiltroEstado,
    OpcionCatalogoOut,
    PropietarioTipo,
    VehiculoCambiosIn,
    VehiculoIn,
    VehiculoOut,
)

OBJETO = "vehiculos"
_UNICA_PLACA = "vehiculos_placa"
_UNICO_POR_DEFECTO = "vehiculo_por_defecto"

_COLUMNAS = (
    "v.id, v.placa, v.tipo, v.capacidad, v.propietario_tipo, v.propietario_repartidor_id,"
    " coalesce(v.propietario_nombre, p.nombre) as propietario_nombre, v.categoria_licencia_requerida,"
    " v.soat_vence, v.rtm_vence, v.activo"
)
_DESDE = " from app.vehiculos v left join app.repartidores p on p.id = v.propietario_repartidor_id"
_VEHICULOS = text(
    f"select {_COLUMNAS}{_DESDE}"
    " where (cast(:activo as boolean) is null or v.activo = :activo) order by v.placa"
)
_VEHICULO = text(f"select {_COLUMNAS}{_DESDE} where v.id = :id")
_BLOQUEAR = text(
    "select id, placa, tipo, capacidad, propietario_tipo, propietario_repartidor_id, propietario_nombre,"
    " categoria_licencia_requerida, soat_vence, rtm_vence, activo from app.vehiculos where id = :id"
    " for update"
)
_CONDUCTORES = text(
    "select c.vehiculo_id, c.repartidor_id, r.nombre, c.por_defecto from app.vehiculo_conductores c"
    " join app.repartidores r on r.id = c.repartidor_id where c.vehiculo_id = any(:v)"
    " order by c.por_defecto desc, r.nombre, c.repartidor_id"
)
_TIPO_ACTIVO = text("select 1 from app.tipos_vehiculo where codigo = :c and activo")
_CATEGORIA_ACTIVA = text("select 1 from app.categorias_licencia where codigo = :c and activo")
_TIPOS = text("select codigo, nombre from app.tipos_vehiculo where activo order by codigo")
_CATEGORIAS = text("select codigo, nombre from app.categorias_licencia where activo order by codigo")
_REPARTIDORES_EXISTENTES = text("select count(*) from app.repartidores where id = any(:r)")
_INSERTAR = text(
    "insert into app.vehiculos (placa, tipo, capacidad, propietario_tipo, propietario_repartidor_id,"
    " propietario_nombre, categoria_licencia_requerida, soat_vence, rtm_vence, activo, creado_por)"
    " values (:placa, :tipo, :capacidad, :propietario_tipo, :propietario_repartidor_id, :propietario_nombre,"
    " :categoria_licencia_requerida, :soat_vence, :rtm_vence, :activo, :actor) returning id"
)
_ACTUALIZAR = text(
    "update app.vehiculos set placa = :placa, tipo = :tipo, capacidad = :capacidad,"
    " propietario_tipo = :propietario_tipo, propietario_repartidor_id = :propietario_repartidor_id,"
    " propietario_nombre = :propietario_nombre, categoria_licencia_requerida = :categoria_licencia_requerida,"
    " soat_vence = :soat_vence, rtm_vence = :rtm_vence, activo = :activo, actualizado_en = now()"
    " where id = :id"
)
_QUITAR_POR_DEFECTO_ANTERIOR = text(
    "update app.vehiculo_conductores set por_defecto = false"
    " where repartidor_id = any(:r) and por_defecto and vehiculo_id <> :v"
    " returning vehiculo_id, repartidor_id"
)
_BORRAR_CONDUCTORES = text("delete from app.vehiculo_conductores where vehiculo_id = :v")
_INSERTAR_CONDUCTOR = text(
    "insert into app.vehiculo_conductores (vehiculo_id, repartidor_id, por_defecto) values (:v, :r, :d)"
)

#: Campos de `app.vehiculos` que el alta y la edición escriben (en el orden de las sentencias).
_CAMPOS = (
    "placa",
    "tipo",
    "capacidad",
    "propietario_tipo",
    "propietario_repartidor_id",
    "propietario_nombre",
    "categoria_licencia_requerida",
    "soat_vence",
    "rtm_vence",
    "activo",
)
#: Campos que la auditoría registra con su valor (sin datos personales); el resto, como marca `*_cambiado`.
_AUDITABLES_CON_VALOR = frozenset(
    {
        "tipo",
        "capacidad",
        "propietario_tipo",
        "categoria_licencia_requerida",
        "soat_vence",
        "rtm_vence",
        "activo",
    }
)


# --- lectura -------------------------------------------------------------------------------------------


def _conductores(s: Session, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[ConductorOut]]:
    por_vehiculo: dict[uuid.UUID, list[ConductorOut]] = defaultdict(list)
    if ids:
        for f in s.execute(_CONDUCTORES, {"v": list(ids)}).mappings():
            por_vehiculo[f["vehiculo_id"]].append(
                ConductorOut(
                    repartidor_id=f["repartidor_id"], nombre=f["nombre"], por_defecto=f["por_defecto"]
                )
            )
    return por_vehiculo


def _salidas(s: Session, filas: Sequence[RowMapping], hoy: date | None) -> list[VehiculoOut]:
    fecha, aviso = hoy or hoy_bogota(), aviso_dias(s)
    conductores = _conductores(s, [f["id"] for f in filas])
    return [
        VehiculoOut(
            **f,
            soat_estado=estado_vencimiento(f["soat_vence"], fecha, aviso),
            rtm_estado=estado_vencimiento(f["rtm_vence"], fecha, aviso),
            conductores=conductores.get(f["id"], []),
        )
        for f in filas
    ]


def listar(
    s: Session,
    *,
    estado: FiltroEstado | None = None,
    documentos: FiltroDocumentos | None = None,
    hoy: date | None = None,
) -> list[VehiculoOut]:
    """Vehículos por placa. `documentos="por_vencer"` deja los que tienen SOAT o RTM por vencer, vencido o sin
    fecha (todo lo que no es VIGENTE)."""
    activo = None if estado is None else estado == "activo"
    filas = list(s.execute(_VEHICULOS, {"activo": activo}).mappings())
    salidas = _salidas(s, filas, hoy)
    if documentos == "por_vencer":
        salidas = [v for v in salidas if v.soat_estado != "VIGENTE" or v.rtm_estado != "VIGENTE"]
    return salidas


def detalle(s: Session, vehiculo_id: uuid.UUID, *, hoy: date | None = None) -> VehiculoOut:
    f = s.execute(_VEHICULO, {"id": vehiculo_id}).mappings().first()
    if f is None:
        raise VehiculoNoEncontrado()
    return _salidas(s, [f], hoy)[0]


def catalogos(s: Session) -> CatalogosVehiculoOut:
    return CatalogosVehiculoOut(
        tipos=[OpcionCatalogoOut(**f) for f in s.execute(_TIPOS).mappings()],
        categorias=[OpcionCatalogoOut(**f) for f in s.execute(_CATEGORIAS).mappings()],
    )


# --- validación ----------------------------------------------------------------------------------------


def _validar_catalogo(s: Session, consulta: Any, codigo: str) -> None:
    if s.execute(consulta, {"c": codigo}).first() is None:
        raise CatalogoInvalido()


def _repartidores_existen(s: Session, ids: Sequence[uuid.UUID]) -> bool:
    unicos = list(set(ids))
    return not unicos or s.execute(_REPARTIDORES_EXISTENTES, {"r": unicos}).scalar_one() == len(unicos)


def _propietario(
    s: Session, tipo: PropietarioTipo, repartidor_id: uuid.UUID | None, nombre: str | None
) -> tuple[uuid.UUID | None, str | None]:
    """(repartidor, nombre) coherentes con el tipo: lo que no corresponde al tipo se descarta."""
    if tipo == "REPARTIDOR":
        if repartidor_id is None or not _repartidores_existen(s, [repartidor_id]):
            raise PropietarioInvalido()
        return repartidor_id, None
    if tipo == "PROVEEDOR":
        if not nombre:
            raise PropietarioInvalido()
        return None, nombre
    return None, None


def _con_propietario(conductores: Sequence[ConductorIn], propietario: uuid.UUID | None) -> list[ConductorIn]:
    """El repartidor propietario siempre queda entre los autorizados (D-14)."""
    lista = list(conductores)
    if propietario is not None and all(c.repartidor_id != propietario for c in lista):
        lista.append(ConductorIn(repartidor_id=propietario))
    return lista


# --- escritura -----------------------------------------------------------------------------------------


def _reemplazar_conductores(
    s: Session, vehiculo_id: uuid.UUID, conductores: Sequence[ConductorIn], *, actor_id: uuid.UUID
) -> None:
    """Quita la marca por defecto anterior de cada repartidor que la recibe aquí (auditado en el vehículo que
    la pierde) y reemplaza los autorizados. Una carrera con otra marca responde POR_DEFECTO_DUPLICADO."""
    if not _repartidores_existen(s, [c.repartidor_id for c in conductores]):
        raise ConductorInvalido()
    con_marca = [c.repartidor_id for c in conductores if c.por_defecto]
    with _savepoint(s, _UNICO_POR_DEFECTO, PorDefectoDuplicado):
        quitadas = (
            s.execute(_QUITAR_POR_DEFECTO_ANTERIOR, {"r": con_marca, "v": vehiculo_id}).mappings().all()
            if con_marca
            else []
        )
        s.execute(_BORRAR_CONDUCTORES, {"v": vehiculo_id})
        for c in conductores:
            s.execute(_INSERTAR_CONDUCTOR, {"v": vehiculo_id, "r": c.repartidor_id, "d": c.por_defecto})
    for q in quitadas:
        auditar(
            s,
            actor_id=actor_id,
            accion="VEHICULO_ACTUALIZADO",
            objeto=OBJETO,
            objeto_id=q["vehiculo_id"],
            antes={"por_defecto_de": str(q["repartidor_id"])},
            despues={"por_defecto_movido_a": str(vehiculo_id)},
            motivo=None,
        )


def _clave_conductores(conductores: Sequence[ConductorIn | ConductorOut]) -> set[tuple[uuid.UUID, bool]]:
    return {(c.repartidor_id, c.por_defecto) for c in conductores}


def crear(s: Session, datos: VehiculoIn, *, actor_id: uuid.UUID, hoy: date | None = None) -> VehiculoOut:
    _validar_catalogo(s, _TIPO_ACTIVO, datos.tipo)
    _validar_catalogo(s, _CATEGORIA_ACTIVA, datos.categoria_licencia_requerida)
    rep, nombre = _propietario(
        s, datos.propietario_tipo, datos.propietario_repartidor_id, datos.propietario_nombre
    )
    valores = {
        **datos.model_dump(include=set(_CAMPOS)),
        "propietario_repartidor_id": rep,
        "propietario_nombre": nombre,
    }
    with _savepoint(s, _UNICA_PLACA, PlacaDuplicada):
        vehiculo_id = uuid.UUID(str(s.execute(_INSERTAR, {**valores, "actor": actor_id}).scalar_one()))
    conductores = _con_propietario(datos.conductores, rep)
    _reemplazar_conductores(s, vehiculo_id, conductores, actor_id=actor_id)
    auditar(
        s,
        actor_id=actor_id,
        accion="VEHICULO_CREADO",
        objeto=OBJETO,
        objeto_id=vehiculo_id,
        antes=None,
        despues={
            **{k: valores[k] for k in sorted(_AUDITABLES_CON_VALOR)},
            "conductores": len(conductores),
            "por_defecto": sum(c.por_defecto for c in conductores),
        },
        motivo=None,
    )
    return detalle(s, vehiculo_id, hoy=hoy)


def editar(
    s: Session,
    vehiculo_id: uuid.UUID,
    cambios: VehiculoCambiosIn,
    *,
    actor_id: uuid.UUID,
    hoy: date | None = None,
) -> VehiculoOut:
    """Edición parcial: solo cambia lo enviado (un `null` explícito borra SOAT o RTM). `activo = false` se
    audita como VEHICULO_DESACTIVADO."""
    actual = s.execute(_BLOQUEAR, {"id": vehiculo_id}).mappings().first()
    if actual is None:
        raise VehiculoNoEncontrado()
    enviados = cambios.model_fields_set
    anulables = {"propietario_repartidor_id", "propietario_nombre", "soat_vence", "rtm_vence"}
    nuevos: dict[str, Any] = {
        k: getattr(cambios, k)
        if k in enviados and (getattr(cambios, k) is not None or k in anulables)
        else actual[k]
        for k in _CAMPOS
    }
    if nuevos["tipo"] != actual["tipo"]:
        _validar_catalogo(s, _TIPO_ACTIVO, nuevos["tipo"])
    if nuevos["categoria_licencia_requerida"] != actual["categoria_licencia_requerida"]:
        _validar_catalogo(s, _CATEGORIA_ACTIVA, nuevos["categoria_licencia_requerida"])
    nuevos["propietario_repartidor_id"], nuevos["propietario_nombre"] = _propietario(
        s, nuevos["propietario_tipo"], nuevos["propietario_repartidor_id"], nuevos["propietario_nombre"]
    )
    with _savepoint(s, _UNICA_PLACA, PlacaDuplicada):
        s.execute(_ACTUALIZAR, {**nuevos, "id": vehiculo_id})

    previos = _conductores(s, [vehiculo_id]).get(vehiculo_id, [])
    base: Sequence[ConductorIn] = (
        cambios.conductores
        if cambios.conductores is not None
        else [ConductorIn(repartidor_id=c.repartidor_id, por_defecto=c.por_defecto) for c in previos]
    )
    conductores = _con_propietario(base, nuevos["propietario_repartidor_id"])
    conductores_cambiados = _clave_conductores(conductores) != _clave_conductores(previos)
    if conductores_cambiados:
        _reemplazar_conductores(s, vehiculo_id, conductores, actor_id=actor_id)

    despues: dict[str, Any] = {}
    for k in _CAMPOS:
        if nuevos[k] != actual[k]:
            if k in _AUDITABLES_CON_VALOR:
                despues[k] = nuevos[k]
            else:
                despues[f"{k}_cambiado"] = True
    if conductores_cambiados:
        despues["conductores_cambiados"] = True
    desactivado = actual["activo"] and not nuevos["activo"]
    auditar(
        s,
        actor_id=actor_id,
        accion="VEHICULO_DESACTIVADO" if desactivado else "VEHICULO_ACTUALIZADO",
        objeto=OBJETO,
        objeto_id=vehiculo_id,
        antes=None,
        despues=despues,
        motivo=None,
    )
    return detalle(s, vehiculo_id, hoy=hoy)
