"""Servicio de cuentas (fase 2.1; D-05, D-11, D-12, D-21): alta, edición, estado y cláusula de transmisión.

Las funciones reciben `hoy` (fecha de Bogotá) y `actor_id` inyectados y no hacen commit. Nada se borra: una
cuenta se desactiva con motivo y se reactiva (D-11). La auditoría nunca guarda NIT ni contacto en claro: solo
marcas (`nit_cambiado`, `contacto_cambiado`). Lo que ya está en bodega o en ruta de una cuenta inactiva sigue
su curso (plan 08); sus usuarios externos pierden el acceso por D-01 (`estado_cuenta`).
"""

import json
import uuid
from datetime import date
from typing import Any, Literal

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.modules.cuentas import contratos
from app.modules.cuentas.errores import (
    ClausulaSoloAliado,
    ContratoInicialRequerido,
    CuentaNoEncontrada,
    CuentaSinConector,
    CuentaYaActiva,
    CuentaYaInactiva,
)
from app.modules.cuentas.esquemas import (
    ClausulaTransmisionIn,
    ClausulaTransmisionOut,
    CuentaCambiosIn,
    CuentaFichaOut,
    CuentaIn,
    CuentaOpcionOut,
    CuentaOut,
    EstadoCuenta,
)
from app.modules.envios.servicio import contratos_vigentes

OBJETO_CUENTA = "cuenta"

# 1.2 no guarda el conector en la cuenta: lo asocia `app.importaciones.conector`, y la cuenta de IMILE se
# llama IMILE (seed y runbook). Una cuenta ALIADO usa el conector si su nombre empieza por el del conector o
# si ya tiene importaciones de él. Es la única definición (D-03 de 2.3): la usan el listado, la ficha,
# `usa_conector`, `exigir_conector` y el nivel etiqueta del resolvedor de envíos (D-08 de 2.4). Fragmento
# sobre el alias `c` de app.cuentas, con el parámetro `:conector`. Con RLS, la lectura solo ve lo que el
# contexto permite.
PREDICADO_CONECTOR = """
    c.tipo = 'ALIADO'
    and (
      upper(btrim(c.nombre)) like upper(:conector) || '%'
      or exists (select 1 from app.importaciones i where i.cuenta_id = c.id and i.conector = :conector)
    )
"""
# Conector por el que responde `CuentaOut.usa_conector` (D-02 de 3.5.1): hoy hay uno solo.
_CONECTOR_SALIDA = "IMILE"
_LISTAR = text(  # solo se componen constantes del módulo; los valores van como parámetros
    f"""
    select c.id, c.nombre, c.tipo::text as tipo, c.estado, c.clausula_transmision,
      ({PREDICADO_CONECTOR}) as usa_conector
    from app.cuentas c
    where (cast(:tipo as text) is null or c.tipo::text = :tipo)
      and (cast(:estado as text) is null or c.estado = :estado)
      and (not cast(:solo_conector as boolean) or ({PREDICADO_CONECTOR}))
    """  # noqa: S608
)
_OPCIONES = text("select c.id, c.nombre from app.cuentas c order by lower(c.nombre), c.id")
_USA_CONECTOR = text(
    f"select exists (select 1 from app.cuentas c where c.id = :id and ({PREDICADO_CONECTOR}))"  # noqa: S608
)
_ESTADO_CONECTOR = text(
    f"select ({PREDICADO_CONECTOR}) from app.cuentas c where c.id = :id"  # noqa: S608
)
_COLUMNAS_FICHA = (  # solo se componen constantes del módulo
    "select c.id, c.nombre, c.tipo::text as tipo, c.nit, c.estado, c.contacto, c.clausula_transmision,"  # noqa: S608
    f" c.correos_notificacion, ({PREDICADO_CONECTOR}) as usa_conector"
    " from app.cuentas c where c.id = :id"
)
_FICHA = text(_COLUMNAS_FICHA)
_BLOQUEAR = text(_COLUMNAS_FICHA + " for update of c")
_INSERTAR = text(
    "insert into app.cuentas (tipo, nombre, nit, contacto)"
    " values (cast(:tipo as app.tipo_cuenta), :nombre, :nit, cast(:contacto as jsonb)) returning id"
)
_ACTUALIZAR = text(
    "update app.cuentas set nombre = :nombre, nit = :nit, contacto = cast(:contacto as jsonb),"
    " correos_notificacion = cast(:correos as text[]), actualizado_en = now() where id = :id"
)
_CAMBIAR_ESTADO = text("update app.cuentas set estado = :estado, actualizado_en = now() where id = :id")
_FIJAR_CLAUSULA = text(
    "update app.cuentas set clausula_transmision = cast(:clausula as jsonb), actualizado_en = now()"
    " where id = :id"
)


def _clausula(f: RowMapping) -> ClausulaTransmisionOut | None:
    c = f["clausula_transmision"]
    return None if c is None else ClausulaTransmisionOut.model_validate(c)


def _salida(f: RowMapping, vigente: bool) -> CuentaOut:
    clausula = _clausula(f)
    return CuentaOut(
        id=f["id"],
        nombre=f["nombre"],
        tipo=f["tipo"],
        contrato_vigente=vigente,
        estado=f["estado"],
        clausula_transmision=clausula,
        clausula_pendiente=f["tipo"] == "ALIADO" and clausula is None,
        usa_conector=f["usa_conector"],
    )


def listar_cuentas(
    s: Session,
    *,
    tipo: str | None = None,
    estado: EstadoCuenta | None = None,
    conector: Literal["IMILE"] | None = None,
) -> list[CuentaOut]:
    """Cuentas visibles con filtros opcionales; con contrato vigente primero y luego por nombre.

    `contrato_vigente` sale de `envios.servicio.contratos_vigentes` (fecha de Bogotá); no se recalcula aquí.
    """
    parametros = {
        "tipo": tipo,
        "estado": estado,
        "conector": _CONECTOR_SALIDA,
        "solo_conector": conector is not None,
    }
    filas = s.execute(_LISTAR, parametros).mappings().all()
    vigentes = contratos_vigentes(s, [f["id"] for f in filas])
    cuentas = [_salida(f, f["id"] in vigentes) for f in filas]
    return sorted(cuentas, key=lambda c: (not c.contrato_vigente, c.nombre.casefold()))


def opciones_cuentas(s: Session) -> list[CuentaOpcionOut]:
    """Todas las cuentas visibles (activas e inactivas: una inactiva puede tener bultos retenidos o en
    bodega), solo id y nombre, por nombre. Para los filtros de Retenidos y de Inventario (ME-03 de 2.5)."""
    return [CuentaOpcionOut.model_validate(dict(f)) for f in s.execute(_OPCIONES).mappings()]


def cuentas_con_conector(s: Session, conector: Literal["IMILE"]) -> list[CuentaOut]:
    """Cuentas ALIADO del conector, con contrato vigente primero y luego por nombre."""
    return listar_cuentas(s, conector=conector)


def usa_conector(s: Session, cuenta_id: uuid.UUID, conector: str) -> bool:
    """True si la cuenta trabaja con el conector (mismo predicado que el listado, D-03 de 2.3).

    Una cuenta inexistente o no visible con el contexto RLS actual no usa el conector.
    """
    return bool(s.execute(_USA_CONECTOR, {"id": cuenta_id, "conector": conector}).scalar_one())


def exigir_conector(s: Session, cuenta_id: uuid.UUID, conector: str) -> None:
    """Lanza `CuentaSinConector` solo si la cuenta existe, es visible y no usa el conector (D-14 de 3.5.1).

    Una cuenta inexistente u oculta por RLS no lanza: quien llama conserva su respuesta de siempre, así que el
    409 no revela que la cuenta existe.
    """
    usa = s.execute(_ESTADO_CONECTOR, {"id": cuenta_id, "conector": conector}).scalar_one_or_none()
    if usa is False:
        raise CuentaSinConector()


def _ficha(s: Session, f: RowMapping, *, hoy: date) -> CuentaFichaOut:
    vigente = next(
        (c for c in contratos.listar_contratos(s, f["id"], hoy=hoy) if c.estado == "VIGENTE"), None
    )
    base = _salida(f, vigente is not None)
    return CuentaFichaOut(
        **base.model_dump(),
        nit=f["nit"],
        contacto=f["contacto"],
        contrato=vigente,
        correos_notificacion=list(f["correos_notificacion"]),
    )


def obtener_cuenta(s: Session, cuenta_id: uuid.UUID, *, hoy: date) -> CuentaFichaOut:
    """Ficha de la cuenta con su contrato vigente; 404 si no existe o no es visible."""
    f = s.execute(_FICHA, {"id": cuenta_id, "conector": _CONECTOR_SALIDA}).mappings().first()
    if f is None:
        raise CuentaNoEncontrada()
    return _ficha(s, f, hoy=hoy)


def _bloquear(s: Session, cuenta_id: uuid.UUID) -> RowMapping:
    f = s.execute(_BLOQUEAR, {"id": cuenta_id, "conector": _CONECTOR_SALIDA}).mappings().first()
    if f is None:
        raise CuentaNoEncontrada()
    return f


def crear_cuenta(s: Session, datos: CuentaIn, *, actor_id: uuid.UUID, hoy: date) -> CuentaFichaOut:
    """Alta de cuenta con su contrato inicial en la misma transacción (D-05, D-12).

    OCASIONAL y TIENDA exigen `contrato_inicial` (sus reglas por defecto son las de `ReglasContrato()`); en
    ALIADO y DIRECTO es opcional. Si el contrato falla, la cuenta tampoco queda (savepoint).
    """
    if datos.contrato_inicial is None and datos.tipo in ("OCASIONAL", "TIENDA"):
        raise ContratoInicialRequerido()
    contacto = datos.contacto.model_dump(exclude_none=True) if datos.contacto else {}
    with s.begin_nested():
        cuenta_id = s.execute(
            _INSERTAR,
            {"tipo": datos.tipo, "nombre": datos.nombre, "nit": datos.nit, "contacto": json.dumps(contacto)},
        ).scalar_one()
        if datos.contrato_inicial is not None:
            contratos.crear_contrato(s, cuenta_id, datos.contrato_inicial, hoy=hoy, actor_id=actor_id)
    auditar(
        s,
        actor_id=actor_id,
        accion="CUENTA_CREADA",
        objeto=OBJETO_CUENTA,
        objeto_id=cuenta_id,
        antes=None,
        despues={
            "tipo": datos.tipo,
            "nit_presente": datos.nit is not None,
            "contacto_presente": bool(contacto),
            "contrato_inicial": datos.contrato_inicial is not None,
        },
        motivo=None,
    )
    return obtener_cuenta(s, cuenta_id, hoy=hoy)


def actualizar_cuenta(
    s: Session, cuenta_id: uuid.UUID, cambios: CuentaCambiosIn, *, actor_id: uuid.UUID, hoy: date
) -> CuentaFichaOut:
    """Edita nombre, NIT, contacto y correos de notificación; lo que no viene no se toca, el tipo no se edita.

    Los correos son datos personales: la auditoría solo marca `correos_notificacion_cambiados` (D-13 de 2.3).
    """
    actual = _bloquear(s, cuenta_id)
    campos = cambios.model_fields_set
    nombre = cambios.nombre if "nombre" in campos and cambios.nombre is not None else actual["nombre"]
    nit = cambios.nit if "nit" in campos else actual["nit"]
    contacto = actual["contacto"]
    if "contacto" in campos:
        contacto = cambios.contacto.model_dump(exclude_none=True) if cambios.contacto else {}
    correos = list(actual["correos_notificacion"])
    if "correos_notificacion" in campos:
        correos = cambios.correos_notificacion
    s.execute(
        _ACTUALIZAR,
        {"id": cuenta_id, "nombre": nombre, "nit": nit, "contacto": json.dumps(contacto), "correos": correos},
    )
    despues: dict[str, Any] = {}
    if nombre != actual["nombre"]:
        despues["nombre_cambiado"] = True
    if nit != actual["nit"]:
        despues["nit_cambiado"] = True
    if contacto != actual["contacto"]:
        despues["contacto_cambiado"] = True
    if correos != list(actual["correos_notificacion"]):
        despues["correos_notificacion_cambiados"] = True
    auditar(
        s,
        actor_id=actor_id,
        accion="CUENTA_ACTUALIZADA",
        objeto=OBJETO_CUENTA,
        objeto_id=cuenta_id,
        antes=None,
        despues=despues,
        motivo=None,
    )
    return obtener_cuenta(s, cuenta_id, hoy=hoy)


def cambiar_estado_cuenta(
    s: Session,
    cuenta_id: uuid.UUID,
    nuevo: EstadoCuenta,
    motivo: str,
    *,
    actor_id: uuid.UUID,
    hoy: date,
) -> CuentaFichaOut:
    """Desactiva (INACTIVA) o reactiva (ACTIVA) con motivo; repetir el estado es 409 (D-11)."""
    actual = _bloquear(s, cuenta_id)
    if actual["estado"] == nuevo:
        raise CuentaYaInactiva() if nuevo == "INACTIVA" else CuentaYaActiva()
    s.execute(_CAMBIAR_ESTADO, {"id": cuenta_id, "estado": nuevo})
    auditar(
        s,
        actor_id=actor_id,
        accion="CUENTA_DESACTIVADA" if nuevo == "INACTIVA" else "CUENTA_REACTIVADA",
        objeto=OBJETO_CUENTA,
        objeto_id=cuenta_id,
        antes={"estado": actual["estado"]},
        despues={"estado": nuevo},
        motivo=motivo,
    )
    return obtener_cuenta(s, cuenta_id, hoy=hoy)


def fijar_clausula_transmision(
    s: Session, cuenta_id: uuid.UUID, datos: ClausulaTransmisionIn, *, actor_id: uuid.UUID, hoy: date
) -> CuentaFichaOut:
    """Registra la cláusula de transmisión internacional firmada; solo cuentas ALIADO (D-21, DP-09)."""
    actual = _bloquear(s, cuenta_id)
    if actual["tipo"] != "ALIADO":
        raise ClausulaSoloAliado()
    clausula = {"version": datos.version, "firmada_el": datos.firmada_el.isoformat()}
    s.execute(_FIJAR_CLAUSULA, {"id": cuenta_id, "clausula": json.dumps(clausula)})
    auditar(
        s,
        actor_id=actor_id,
        accion="CLAUSULA_TRANSMISION_REGISTRADA",
        objeto=OBJETO_CUENTA,
        objeto_id=cuenta_id,
        antes={"clausula_transmision": actual["clausula_transmision"]},
        despues={"clausula_transmision": clausula},
        motivo=None,
    )
    return obtener_cuenta(s, cuenta_id, hoy=hoy)
