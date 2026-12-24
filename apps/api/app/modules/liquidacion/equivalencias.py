"""Equivalencias DA de IMILE → repartidor: lista, confirmar, no liquidable y reasignar (fase 1.4; D-09, D-10,
D-13, D-14).

Los servicios no hacen commit: los llama el router con el principal de un coordinador. Cada acción deja una
fila en `app.auditoria` con actor, motivo y estado antes y después (ids, nunca nombres).
"""

import uuid
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.engine import RowMapping
from sqlalchemy.orm import Session

from app.modules.conectores.imile.normalizacion import normalizar_texto
from app.modules.cuentas.servicio import exigir_conector
from app.modules.envios.consulta import entregas_para_cargos, entregas_por_da
from app.modules.liquidacion.auditoria import auditar
from app.modules.liquidacion.cargos_servicio import cargos_activos, tomar_bloqueos
from app.modules.liquidacion.errores import (
    EquivalenciaNoConfirmada,
    EquivalenciaNoEncontrada,
    EquivalenciaYaConfirmada,
    RepartidorInactivo,
    RepartidorNoEncontrado,
)
from app.modules.liquidacion.esquemas import (
    ConfirmarEquivalenciaIn,
    ConteosEquivalenciasOut,
    EquivalenciaOut,
    EstadoEquivalencia,
    NoLiquidableIn,
    PaginaEquivalenciasOut,
    ReasignarEquivalenciaIn,
    SugerenciaOut,
)
from app.modules.liquidacion.reversos import revertir_y_regenerar

OBJETO = "equivalencias_repartidor"
ResultadoPorDa = Literal["CREADA", "CONFIRMADA", "NO_LIQUIDABLE", "SIN_CAMBIO", "CONFLICTO"]

_COL_EQ = "e.id, e.cuenta_id, e.nombre_externo_normalizado as da, e.repartidor_id, e.confirmado, e.motivo"
_COLUMNAS = (
    f"{_COL_EQ}, e.confirmado_por, e.confirmado_en, e.sugerido_repartidor_id as sugerido, e.distancia,"
    " r.nombre as sugerido_nombre"
)
_DESDE_EQ = " from app.equivalencias_repartidor e"
_DESDE = f"{_DESDE_EQ} left join app.repartidores r on r.id = e.sugerido_repartidor_id"
_TODAS = text(f"select {_COLUMNAS}{_DESDE} where e.cuenta_id = :c")
_UNA = text(f"select {_COLUMNAS}{_DESDE} where e.id = :id")
_CUENTA = text("select cuenta_id from app.equivalencias_repartidor where id = :id")
_BLOQUEAR = text(f"select {_COL_EQ}{_DESDE_EQ} where e.id = :id for update")
_POR_DA = text(
    f"select {_COL_EQ}{_DESDE_EQ} where e.cuenta_id = :c and e.nombre_externo_normalizado = :da for update"
)
_CAMBIAR = text(
    "update app.equivalencias_repartidor set repartidor_id = :r, confirmado = true, motivo = :m,"
    " confirmado_por = :actor, confirmado_en = now() where id = :id"
)
_INSERTAR = text(
    "insert into app.equivalencias_repartidor (cuenta_id, nombre_externo_normalizado, repartidor_id,"
    " confirmado,"
    " motivo, confirmado_por, confirmado_en) values (:c, :da, :r, true, :m, :actor, now())"
    " on conflict (cuenta_id, nombre_externo_normalizado) do nothing returning id"
)
_REPARTIDOR = text("select activo from app.repartidores where id = :id")


def _estado(confirmado: bool, repartidor_id: uuid.UUID | None) -> EstadoEquivalencia:
    if not confirmado:
        return "PENDIENTE"
    return "CONFIRMADA" if repartidor_id is not None else "NO_LIQUIDABLE"


def _fila_a_salida(f: RowMapping, entregas: int) -> EquivalenciaOut:
    sugerencia = None
    if f["sugerido"] is not None and not f["confirmado"]:
        sugerencia = SugerenciaOut(
            repartidor_id=f["sugerido"], nombre=f["sugerido_nombre"], distancia=f["distancia"] or 0
        )
    return EquivalenciaOut(
        id=f["id"],
        cuenta_id=f["cuenta_id"],
        da=f["da"],
        entregas=entregas,
        estado=_estado(f["confirmado"], f["repartidor_id"]),
        repartidor_id=f["repartidor_id"],
        sugerencia=sugerencia,
        motivo=f["motivo"],
        confirmado_por=f["confirmado_por"],
        confirmado_en=f["confirmado_en"],
    )


def _salida(s: Session, equivalencia_id: uuid.UUID) -> EquivalenciaOut:
    f = s.execute(_UNA, {"id": equivalencia_id}).mappings().one()
    return _fila_a_salida(f, entregas_por_da(s, f["cuenta_id"]).get(f["da"], 0))


def listar_equivalencias(
    s: Session,
    cuenta_id: uuid.UUID,
    *,
    estado: EstadoEquivalencia | None,
    posicion: int,
    limite: int,
) -> PaginaEquivalenciasOut:
    """DA de la cuenta con su estado, sugerencia y número de entregas; los de más entregas primero."""
    entregas = entregas_por_da(s, cuenta_id)
    todas = [
        _fila_a_salida(f, entregas.get(f["da"], 0)) for f in s.execute(_TODAS, {"c": cuenta_id}).mappings()
    ]
    conteos = {e: 0 for e in ("PENDIENTE", "CONFIRMADA", "NO_LIQUIDABLE")}
    for t in todas:
        conteos[t.estado] += 1
    visibles = [t for t in todas if estado is None or t.estado == estado]
    visibles.sort(key=lambda t: (-t.entregas, t.da))
    return PaginaEquivalenciasOut(
        total=len(visibles),
        posicion=posicion,
        limite=limite,
        conteos=ConteosEquivalenciasOut(**conteos),
        items=visibles[posicion : posicion + limite],
    )


def _cuenta_de(s: Session, equivalencia_id: uuid.UUID) -> uuid.UUID:
    cuenta: uuid.UUID | None = s.execute(_CUENTA, {"id": equivalencia_id}).scalar_one_or_none()
    if cuenta is None:
        raise EquivalenciaNoEncontrada()
    return cuenta


def _bloquear(s: Session, equivalencia_id: uuid.UUID, *, con_cargos: bool) -> RowMapping:
    """Fila de la equivalencia bloqueada, si su cuenta usa el conector IMILE (D-05 de 3.5.1), lo que se
    comprueba antes de cualquier bloqueo. Con cargos en juego toma antes los bloqueos de la cuenta (orden que
    la generación: bloqueo de cuenta y luego la fila)."""
    cuenta = _cuenta_de(s, equivalencia_id)
    exigir_conector(s, cuenta, "IMILE")
    if con_cargos:
        tomar_bloqueos(s, cuenta)
    return s.execute(_BLOQUEAR, {"id": equivalencia_id}).mappings().one()


def _exigir_repartidor_activo(s: Session, repartidor_id: uuid.UUID) -> None:
    activo = s.execute(_REPARTIDOR, {"id": repartidor_id}).scalar_one_or_none()
    if activo is None:
        raise RepartidorNoEncontrado()
    if not activo:
        raise RepartidorInactivo()


def _estado_json(confirmado: bool, repartidor_id: uuid.UUID | None) -> dict[str, Any]:
    return {
        "estado": _estado(confirmado, repartidor_id),
        "repartidor_id": None if repartidor_id is None else str(repartidor_id),
    }


def _datos_auditoria(
    f: RowMapping, repartidor_id: uuid.UUID | None, motivo: str | None, actor_id: uuid.UUID, accion: str
) -> dict[str, Any]:
    """Argumentos de `auditar` para un cambio de destino: estados antes y después, solo ids."""
    return {
        "actor_id": actor_id,
        "accion": accion,
        "objeto": OBJETO,
        "objeto_id": f["id"],
        "antes": _estado_json(f["confirmado"], f["repartidor_id"]),
        "despues": _estado_json(True, repartidor_id),
        "motivo": motivo,
    }


def _aplicar(
    s: Session, f: RowMapping, repartidor_id: uuid.UUID | None, motivo: str | None, actor_id: uuid.UUID
) -> None:
    s.execute(_CAMBIAR, {"r": repartidor_id, "m": motivo, "actor": actor_id, "id": f["id"]})


def confirmar(
    s: Session, equivalencia_id: uuid.UUID, datos: ConfirmarEquivalenciaIn, *, actor_id: uuid.UUID
) -> EquivalenciaOut:
    """PENDIENTE → CONFIRMADA. Repetir con el mismo repartidor no cambia nada; con otro, hay que reasignar."""
    f = _bloquear(s, equivalencia_id, con_cargos=False)
    if f["confirmado"]:
        if f["repartidor_id"] == datos.repartidor_id:
            return _salida(s, equivalencia_id)
        raise EquivalenciaYaConfirmada()
    _exigir_repartidor_activo(s, datos.repartidor_id)
    _aplicar(s, f, datos.repartidor_id, datos.motivo, actor_id)
    auditar(s, **_datos_auditoria(f, datos.repartidor_id, datos.motivo, actor_id, "EQUIVALENCIA_CONFIRMADA"))
    return _salida(s, equivalencia_id)


def _cargos_del_da(s: Session, f: RowMapping) -> list[Any]:
    eventos = {e.evento_id for e in entregas_para_cargos(s, f["cuenta_id"], da_normalizado=f["da"])}
    return cargos_activos(s, f["cuenta_id"], evento_ids=eventos)


def _cambiar_destino(
    s: Session,
    f: RowMapping,
    repartidor_id: uuid.UUID | None,
    motivo: str,
    actor_id: uuid.UUID,
    accion: str,
) -> None:
    """Reversa los cargos activos del DA, regenera para el repartidor nuevo y deja la equivalencia al día."""
    cargos = _cargos_del_da(s, f)
    if cargos:
        revertir_y_regenerar(
            s,
            cuenta_id=f["cuenta_id"],
            cargos=cargos,
            repartidor_nuevo=repartidor_id,
            actor_id=actor_id,
            motivo=motivo,
        )
    _aplicar(s, f, repartidor_id, motivo, actor_id)
    auditar(s, **_datos_auditoria(f, repartidor_id, motivo, actor_id, accion))


def marcar_no_liquidable(
    s: Session, equivalencia_id: uuid.UUID, datos: NoLiquidableIn, *, actor_id: uuid.UUID
) -> EquivalenciaOut:
    """El DA no es repartidor de la operación (D-09): sin cargos nuevos; se reversan los que había."""
    f = _bloquear(s, equivalencia_id, con_cargos=True)
    if f["confirmado"] and f["repartidor_id"] is None:
        return _salida(s, equivalencia_id)
    _cambiar_destino(s, f, None, datos.motivo, actor_id, "EQUIVALENCIA_NO_LIQUIDABLE")
    return _salida(s, equivalencia_id)


def reasignar(
    s: Session, equivalencia_id: uuid.UUID, datos: ReasignarEquivalenciaIn, *, actor_id: uuid.UUID
) -> EquivalenciaOut:
    """Cambia el destino de una equivalencia confirmada, con reversos y cargos nuevos (D-14)."""
    f = _bloquear(s, equivalencia_id, con_cargos=True)
    if not f["confirmado"]:
        raise EquivalenciaNoConfirmada()
    if datos.repartidor_id is not None:
        _exigir_repartidor_activo(s, datos.repartidor_id)
    if f["repartidor_id"] == datos.repartidor_id:
        return _salida(s, equivalencia_id)
    _cambiar_destino(s, f, datos.repartidor_id, datos.motivo, actor_id, "EQUIVALENCIA_REASIGNADA")
    return _salida(s, equivalencia_id)


def confirmar_por_da(
    s: Session,
    cuenta_id: uuid.UUID,
    da: str,
    *,
    repartidor_id: uuid.UUID | None,
    motivo: str | None,
    actor_id: uuid.UUID,
) -> ResultadoPorDa:
    """Para el CLI: crea o confirma la equivalencia del DA; nunca reasigna (otro destino → CONFLICTO).

    Como `confirmar`, un repartidor inactivo o inexistente es error (el CLI cuenta la fila con error).
    """
    clave = {"c": cuenta_id, "da": normalizar_texto(da)}
    resultado: ResultadoPorDa = "CONFIRMADA" if repartidor_id is not None else "NO_LIQUIDABLE"
    accion = f"EQUIVALENCIA_{resultado}"
    f = s.execute(_POR_DA, clave).mappings().first()
    if repartidor_id is not None and (f is None or not f["confirmado"]):
        _exigir_repartidor_activo(s, repartidor_id)
    if f is None:
        nuevo = s.execute(
            _INSERTAR, {**clave, "r": repartidor_id, "m": motivo, "actor": actor_id}
        ).scalar_one_or_none()
        if nuevo is not None:
            auditar(
                s,
                actor_id=actor_id,
                accion=accion,
                objeto=OBJETO,
                objeto_id=nuevo,
                antes=None,
                despues=_estado_json(True, repartidor_id),
                motivo=motivo,
            )
            return "CREADA"
        # Otra transacción la creó entre la lectura y el insert: se relee ya existente.
        f = s.execute(_POR_DA, clave).mappings().one()
    if f["confirmado"]:
        return "SIN_CAMBIO" if f["repartidor_id"] == repartidor_id else "CONFLICTO"
    _aplicar(s, f, repartidor_id, motivo, actor_id)
    auditar(s, **_datos_auditoria(f, repartidor_id, motivo, actor_id, accion))
    return resultado
