"""Contratos versionados por vigencia (fase 2.1; D-05, D-07, D-08, D-10, D-21; ADR-021).

Una cuenta tiene una cadena continua de contratos: crear uno cierra el abierto el día antes (misma
transacción, cuenta bloqueada con `for update`); nada se borra; solo se edita un contrato futuro. Las
funciones reciben `hoy` (fecha de Bogotá) y `actor_id` inyectados y no hacen commit.

Los traslapes que cerrarían un contrato antes de su propio inicio (check `contratos_vigencia_valida`, no
mapeado) se detectan aquí, antes de escribir, y salen como 409 `CONTRATO_TRASLAPADO` (T-2.1-95). La exclusión
gist de 0012 es la segunda defensa. La auditoría no guarda el operador responsable: solo
`operador_responsable_presente`.

Reanudación (WR-02, ADR-021): si el último contrato de la cuenta ya terminó antes de hoy (dato heredado
cerrado sin siguiente), la cuenta no tiene contrato hoy y la continuidad es imposible sin retroactividad; el
nuevo empieza desde hoy y el hueco, todo en el pasado, lo admite `t_contratos_sin_huecos`. Al final de cada
escritura el trigger diferido de huecos se comprueba dentro de un savepoint para que una falla salga como 409
`CONTRATO_CON_HUECO` y no como 500 al commit (IN-06).
"""

import json
import uuid
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, get_args

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.core.restricciones import savepoint
from app.modules.conectores.imile.calidad import UmbralesCalidad
from app.modules.cuentas.errores import (
    ContratoConHueco,
    ContratoNoEncontrado,
    ContratoRetroactivo,
    ContratoTraslapado,
    ContratoVigenteInmutable,
    CuentaNoEncontrada,
    HabilitacionPostalRequerida,
    OperadorResponsableRequerido,
    ReceptorNoValido,
)
from app.modules.cuentas.esquemas import (
    ContratoCambiosIn,
    ContratoIn,
    ContratoOut,
    EstadoContrato,
    ModalidadLegal,
    OpcionesContratoOut,
    ReceptorOpcionOut,
)
from app.modules.cuentas.reglas import FormatoReporte, ReglasContrato
from app.modules.envios.estados import EstadoOperativo
from app.modules.envios.vencimientos import TipoMulta

OBJETO_CONTRATO = "contrato"
_SIN_TRASLAPE = "contratos_sin_traslape"
_SIN_HUECOS = "t_contratos_sin_huecos"
_UN_DIA = timedelta(days=1)

_BLOQUEAR_CUENTA = text("select id from app.cuentas where id = :c for update")
_EXISTE_CUENTA = text("select 1 from app.cuentas where id = :c")
_CONTRATOS = text(
    "select id, cuenta_id, vigente_desde, vigente_hasta, reglas, formato_reporte, modalidad_legal,"
    " operador_responsable from app.contratos where cuenta_id = :c order by vigente_desde desc"
)
_RECEPTORES_ACTIVOS = text("select codigo, nombre from app.tipos_receptor where activo order by codigo")
_HABILITACION = text("select valor from app.parametros where clave = 'lucg_habilitacion_postal'")
_INSERTAR = text(
    "insert into app.contratos (cuenta_id, vigente_desde, reglas, formato_reporte, modalidad_legal,"
    " operador_responsable) values (:c, :d, cast(:r as jsonb), cast(:f as jsonb), :m, cast(:o as jsonb))"
    " returning id"
)
_CERRAR = text("update app.contratos set vigente_hasta = :h where id = :id")
_ACTUALIZAR = text(
    "update app.contratos set vigente_desde = :d, reglas = cast(:r as jsonb),"
    " formato_reporte = cast(:f as jsonb), modalidad_legal = :m, operador_responsable = cast(:o as jsonb)"
    " where id = :id"
)


# --- serialización --------------------------------------------------------------------------------


def _numero(valor: object) -> int | float:
    """Montos (Decimal) se guardan como número JSON (el resto de la API lee las reglas con `json.loads`)."""
    if isinstance(valor, Decimal):
        return int(valor) if valor == valor.to_integral_value() else float(valor)
    raise TypeError(f"no serializable: {type(valor).__name__}")


def _json(valor: Any) -> str | None:
    return None if valor is None else json.dumps(valor, default=_numero)


def _reglas_json(reglas: ReglasContrato) -> dict[str, Any]:
    return json.loads(json.dumps(reglas.model_dump(mode="python"), default=_numero))  # type: ignore[no-any-return]


# --- lectura --------------------------------------------------------------------------------------


def _estado(f: RowMapping, hoy: date) -> EstadoContrato:
    if f["vigente_desde"] > hoy:
        return "PROGRAMADO"
    if f["vigente_hasta"] is not None and f["vigente_hasta"] < hoy:
        return "CERRADO"
    return "VIGENTE"


def _salida(f: RowMapping, hoy: date) -> ContratoOut:
    return ContratoOut(
        id=f["id"],
        cuenta_id=f["cuenta_id"],
        vigente_desde=f["vigente_desde"],
        vigente_hasta=f["vigente_hasta"],
        estado=_estado(f, hoy),
        reglas=f["reglas"],
        formato_reporte=f["formato_reporte"],
        modalidad_legal=f["modalidad_legal"],
        operador_responsable=f["operador_responsable"],
    )


def _contratos_de(s: Session, cuenta_id: uuid.UUID) -> Sequence[RowMapping]:
    return s.execute(_CONTRATOS, {"c": cuenta_id}).mappings().all()


def listar_contratos(s: Session, cuenta_id: uuid.UUID, *, hoy: date) -> list[ContratoOut]:
    """Contratos de la cuenta, el más reciente primero, con estado VIGENTE, PROGRAMADO o CERRADO."""
    if s.execute(_EXISTE_CUENTA, {"c": cuenta_id}).first() is None:
        raise CuentaNoEncontrada()
    return [_salida(f, hoy) for f in _contratos_de(s, cuenta_id)]


def obtener_contrato(s: Session, cuenta_id: uuid.UUID, contrato_id: uuid.UUID, *, hoy: date) -> ContratoOut:
    """Un contrato de la cuenta con su estado (lo relee el reenvío idempotente)."""
    fila = next((f for f in _contratos_de(s, cuenta_id) if f["id"] == contrato_id), None)
    if fila is None:
        raise ContratoNoEncontrado()
    return _salida(fila, hoy)


def opciones_contrato(s: Session) -> OpcionesContratoOut:
    """Valores por defecto, esquema y catálogos del formulario de contrato (D-10)."""
    receptores = s.execute(_RECEPTORES_ACTIVOS).mappings().all()
    return OpcionesContratoOut(
        defecto=ReglasContrato().model_dump(mode="json"),
        esquema=ReglasContrato.model_json_schema(),
        receptores=[ReceptorOpcionOut(codigo=r["codigo"], nombre=r["nombre"]) for r in receptores],
        estados_facturables=[e.value for e in EstadoOperativo],
        tipos_multa=list(get_args(TipoMulta)),
        plantillas_formato=list(get_args(FormatoReporte.model_fields["plantilla"].annotation)),
        modalidades=list(get_args(ModalidadLegal)),
        umbrales_calidad=UmbralesCalidad().model_dump(mode="json"),
    )


# --- validaciones de servicio ---------------------------------------------------------------------


def _validar_receptores(s: Session, reglas: ReglasContrato) -> None:
    activos = {r["codigo"] for r in s.execute(_RECEPTORES_ACTIVOS).mappings()}
    if not set(reglas.receptores_permitidos) <= activos:
        raise ReceptorNoValido()


def _validar_modalidad(s: Session, modalidad: str, operador: Mapping[str, Any] | None) -> None:
    """D-21: servicio propio exige la habilitación postal de LUCG; subcontratista, el operador responsable."""
    if modalidad == "SERVICIO_PROPIO":
        if s.execute(_HABILITACION).scalar() is None:
            raise HabilitacionPostalRequerida()
    elif not operador:
        raise OperadorResponsableRequerido()


def _bloquear_cuenta(s: Session, cuenta_id: uuid.UUID) -> None:
    if s.execute(_BLOQUEAR_CUENTA, {"c": cuenta_id}).first() is None:
        raise CuentaNoEncontrada()


def _exigir_sin_huecos(s: Session) -> None:
    """Comprueba ya el trigger diferido de huecos (y lo vuelve a diferir) para mapear su falla (IN-06)."""
    with savepoint(s, _SIN_HUECOS, ContratoConHueco):
        s.execute(text(f"set constraints app.{_SIN_HUECOS} immediate"))
    s.execute(text(f"set constraints app.{_SIN_HUECOS} deferred"))


def _cerrar(
    s: Session, contrato: RowMapping, hasta: date, *, actor_id: uuid.UUID | None, cuenta_id: uuid.UUID
) -> None:
    s.execute(_CERRAR, {"h": hasta, "id": contrato["id"]})
    auditar(
        s,
        actor_id=actor_id,
        accion="CONTRATO_CERRADO",
        objeto=OBJETO_CONTRATO,
        objeto_id=contrato["id"],
        antes={"vigente_hasta": contrato["vigente_hasta"]},
        despues={"vigente_hasta": hasta, "cuenta_id": cuenta_id},
        motivo=None,
    )


def _datos_auditables(
    *,
    cuenta_id: uuid.UUID,
    desde: date,
    hasta: date | None,
    reglas: Any,
    formato: Any,
    modalidad: str,
    operador: Any,
) -> dict[str, Any]:
    """Lo que queda en la auditoría: sin el operador responsable (razón social y NIT), solo su presencia."""
    return {
        "cuenta_id": cuenta_id,
        "vigente_desde": desde,
        "vigente_hasta": hasta,
        "reglas": reglas,
        "formato_reporte": formato,
        "modalidad_legal": modalidad,
        "operador_responsable_presente": bool(operador),
    }


# --- crear ----------------------------------------------------------------------------------------


def crear_contrato(
    s: Session, cuenta_id: uuid.UUID, datos: ContratoIn, *, hoy: date, actor_id: uuid.UUID | None
) -> ContratoOut:
    """Crea el contrato y cierra el abierto el día antes (D-07, D-08).

    El primero de la cuenta puede empezar hoy; los siguientes, desde mañana. Si el contrato abierto está
    programado y empieza el mismo día o después, es 409 (cerrarlo en D - 1 violaría su vigencia): se edita con
    PATCH. Sin contrato abierto, el nuevo empieza el día siguiente al último cierre; si ese cierre ya pasó
    (reanudación), empieza desde hoy.
    """
    _bloquear_cuenta(s, cuenta_id)
    _validar_receptores(s, datos.reglas)
    operador = datos.operador_responsable.model_dump() if datos.operador_responsable else None
    _validar_modalidad(s, datos.modalidad_legal, operador)

    existentes = _contratos_de(s, cuenta_id)
    desde = datos.vigente_desde
    abierto = next((f for f in existentes if f["vigente_hasta"] is None), None)
    # Hay contrato hoy o después (abierto, o el último cerrado hoy o más tarde): el nuevo empieza mañana.
    cubre_hoy = bool(existentes) and (abierto is not None or existentes[0]["vigente_hasta"] >= hoy)
    if desde < hoy or (cubre_hoy and desde <= hoy):
        raise ContratoRetroactivo()
    if abierto is not None and abierto["vigente_desde"] >= desde:
        raise ContratoTraslapado()
    if abierto is None and cubre_hoy and desde != existentes[0]["vigente_hasta"] + _UN_DIA:
        raise ContratoConHueco()

    if abierto is not None:
        _cerrar(s, abierto, desde - _UN_DIA, actor_id=actor_id, cuenta_id=cuenta_id)
    reglas = _reglas_json(datos.reglas)
    formato = datos.formato_reporte.model_dump(mode="json")
    with savepoint(s, _SIN_TRASLAPE, ContratoTraslapado):
        contrato_id = s.execute(
            _INSERTAR,
            {
                "c": cuenta_id,
                "d": desde,
                "r": _json(reglas),
                "f": _json(formato),
                "m": datos.modalidad_legal,
                "o": _json(operador),
            },
        ).scalar_one()
    _exigir_sin_huecos(s)
    auditar(
        s,
        actor_id=actor_id,
        accion="CONTRATO_CREADO",
        objeto=OBJETO_CONTRATO,
        objeto_id=contrato_id,
        antes=None,
        despues=_datos_auditables(
            cuenta_id=cuenta_id,
            desde=desde,
            hasta=None,
            reglas=reglas,
            formato=formato,
            modalidad=datos.modalidad_legal,
            operador=operador,
        ),
        motivo=None,
    )
    nuevo = next(f for f in _contratos_de(s, cuenta_id) if f["id"] == contrato_id)
    return _salida(nuevo, hoy)


# --- editar un contrato futuro --------------------------------------------------------------------


def _validar_nuevo_inicio(
    existentes: Sequence[RowMapping], actual: RowMapping, nuevo: date, *, hoy: date
) -> RowMapping | None:
    """Reglas de fecha de mover un contrato futuro; devuelve el anterior de la cadena que hay que re-cerrar.

    Un anterior que terminó antes de hoy (reanudación) no se re-cierra ni impide empezar hoy.
    """
    anterior = next((f for f in existentes if f["vigente_desde"] < actual["vigente_desde"]), None)
    if anterior is not None and anterior["vigente_hasta"] is not None and anterior["vigente_hasta"] < hoy:
        anterior = None
    if nuevo < hoy or (anterior is not None and nuevo <= hoy):
        raise ContratoRetroactivo()
    if anterior is not None and anterior["vigente_desde"] >= nuevo:
        raise ContratoTraslapado()
    if actual["vigente_hasta"] is not None and nuevo > actual["vigente_hasta"]:
        raise ContratoTraslapado()  # pasaría por encima de su siguiente: se mueve primero el siguiente
    return anterior


def editar_contrato_futuro(
    s: Session,
    cuenta_id: uuid.UUID,
    contrato_id: uuid.UUID,
    cambios: ContratoCambiosIn,
    *,
    hoy: date,
    actor_id: uuid.UUID | None,
) -> ContratoOut:
    """Edita un contrato que aún no empieza; uno vigente o cerrado es 409 `CONTRATO_VIGENTE_INMUTABLE` (D-07).

    Mover `vigente_desde` vuelve a cerrar el anterior en el nuevo D - 1. Los dos UPDATE se ordenan para no
    traslapar nunca: más tarde, primero el programado y luego se extiende el anterior; más temprano, primero
    se acorta el anterior y luego se mueve el programado.
    """
    _bloquear_cuenta(s, cuenta_id)
    existentes = _contratos_de(s, cuenta_id)
    actual = next((f for f in existentes if f["id"] == contrato_id), None)
    if actual is None:
        raise ContratoNoEncontrado()
    if actual["vigente_desde"] <= hoy:
        raise ContratoVigenteInmutable()

    enviados = cambios.model_fields_set
    desde = cambios.vigente_desde if cambios.vigente_desde is not None else actual["vigente_desde"]
    reglas = _reglas_json(cambios.reglas) if cambios.reglas is not None else actual["reglas"]
    formato = (
        cambios.formato_reporte.model_dump(mode="json")
        if cambios.formato_reporte is not None
        else actual["formato_reporte"]
    )
    modalidad = cambios.modalidad_legal or actual["modalidad_legal"]
    if "operador_responsable" in enviados:
        operador = cambios.operador_responsable.model_dump() if cambios.operador_responsable else None
    else:
        operador = actual["operador_responsable"]
    if cambios.reglas is not None:
        _validar_receptores(s, cambios.reglas)
    _validar_modalidad(s, modalidad, operador)

    anterior = None
    if desde != actual["vigente_desde"]:
        anterior = _validar_nuevo_inicio(existentes, actual, desde, hoy=hoy)

    antes = _datos_auditables(
        cuenta_id=cuenta_id,
        desde=actual["vigente_desde"],
        hasta=actual["vigente_hasta"],
        reglas=actual["reglas"],
        formato=actual["formato_reporte"],
        modalidad=actual["modalidad_legal"],
        operador=actual["operador_responsable"],
    )
    with savepoint(s, _SIN_TRASLAPE, ContratoTraslapado):
        if anterior is not None and desde < actual["vigente_desde"]:
            _cerrar(s, anterior, desde - _UN_DIA, actor_id=actor_id, cuenta_id=cuenta_id)
        s.execute(
            _ACTUALIZAR,
            {
                "d": desde,
                "r": _json(reglas),
                "f": _json(formato),
                "m": modalidad,
                "o": _json(operador),
                "id": contrato_id,
            },
        )
        if anterior is not None and desde > actual["vigente_desde"]:
            _cerrar(s, anterior, desde - _UN_DIA, actor_id=actor_id, cuenta_id=cuenta_id)
    _exigir_sin_huecos(s)
    auditar(
        s,
        actor_id=actor_id,
        accion="CONTRATO_EDITADO",
        objeto=OBJETO_CONTRATO,
        objeto_id=contrato_id,
        antes=antes,
        despues=_datos_auditables(
            cuenta_id=cuenta_id,
            desde=desde,
            hasta=actual["vigente_hasta"],
            reglas=reglas,
            formato=formato,
            modalidad=modalidad,
            operador=operador,
        ),
        motivo=None,
    )
    editado = next(f for f in _contratos_de(s, cuenta_id) if f["id"] == contrato_id)
    return _salida(editado, hoy)
