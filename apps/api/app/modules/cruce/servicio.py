"""Escrituras del cruce: causas, corrección, error corregido e inicio (D-07 a D-10; ADR-038 §6 y §7).

Trabaja en la transacción de quien llama, con el contexto RLS ya fijado, y no confirma. Todo es de solo
agregar: corregir o cambiar es otra fila. Cada escritura:

- toma el candado de cuenta y día de `medir_dia`, y después el de la cuenta si toca el logro;
- es idempotente por `Idempotency-Key` y deja auditoría con ids, códigos y fechas, nunca el texto;
- guarda el logro si con ella se completan los diez días.
"""

import uuid
from collections.abc import Callable, Collection, Mapping
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.idempotency import idempotente
from app.modules.cruce.avance import CAUSA_ERROR_PLATAFORMA, correccion_vigente
from app.modules.cruce.consulta import DiaSinCruce
from app.modules.cruce.errores import (
    CausaInvalida,
    CausaNoEncontrada,
    CausaYaAnotada,
    CausaYaCorregida,
    CuentaNoEncontrada,
    DiaMedidoDeNuevo,
    DiferenciaNoEncontrada,
    FechaAnterior,
    FechaFutura,
    MotivoRequerido,
    SinErrorPorCorregir,
    SinPermisoCorregirError,
)
from app.modules.cruce.esquemas import (
    CausaCorregidaOut,
    CausasAnotadasOut,
    CausasIn,
    CorreccionCausaIn,
    ErrorCorregidoIn,
    ErrorCorregidoOut,
    InicioIn,
    InicioOut,
)
from app.modules.cruce.medicion import dias_para_avance, registrar_logro
from app.modules.envios.plazos import BOGOTA
from app.modules.reportes import diario

#: Antes no había operación. Acota además el calendario que recorren las lecturas desde el inicio.
FECHA_MINIMA = date(2020, 1, 1)

OBJETO = "cruce"

_BLOQUEAR = text("select pg_advisory_xact_lock(hashtextextended(:llave, 0))")
_MEDICION_VIGENTE = text(
    "select id from app.cruce_mediciones where cuenta_id = :cuenta and dia = :dia"
    " order by numero desc limit 1"
)
_CAUSA_ACTIVA = text("select 1 from app.causas_cruce where codigo = :causa and activo")
_DE_LA_MEDICION = (
    " from app.cruce_diferencias d where d.cuenta_id = :cuenta and d.medicion_id = :medicion"
    " and (cast(:guia as text) is null or d.guia = :guia)"
    " and (cast(:concepto as text) is null or d.concepto = :concepto)"
    " and (cast(:situacion as text) is null or d.situacion = :situacion)"
)
_EXISTE_DIFERENCIA = text("select 1" + _DE_LA_MEDICION)
# Las que siguen sin causa: una sola sentencia, sean una o cientos. Nunca toca una anotada.
_ANOTAR = text(
    "insert into app.cruce_causas (cuenta_id, dia, guia, concepto, situacion, causa, nota, medicion_id,"  # noqa: S608
    " lote_id, actor_id) select d.cuenta_id, d.dia, d.guia, d.concepto, d.situacion, :causa, :nota,"
    " d.medicion_id, cast(:lote as uuid), :actor"
    + _DE_LA_MEDICION
    + " and not exists (select 1 from app.cruce_causas c where c.cuenta_id = d.cuenta_id and c.dia = d.dia"
    " and c.guia = d.guia and c.concepto = d.concepto and c.situacion = d.situacion) returning id"
)
_CAUSA = text(
    "select dia, guia, concepto, situacion, causa from app.cruce_causas"
    " where id = :id and cuenta_id = :cuenta"
)
_YA_CORREGIDA = text("select 1 from app.cruce_causas where reemplaza_id = :id")
_CORREGIR = text(
    "insert into app.cruce_causas (cuenta_id, dia, guia, concepto, situacion, causa, nota,"
    " motivo_correccion, reemplaza_id, medicion_id, actor_id) values (:cuenta, :dia, :guia, :concepto,"
    " :situacion, :causa, :nota, :motivo, :reemplaza, :medicion, :actor) returning id"
)
_ULTIMA_CORRECCION = text(
    "select max(corregido_en) from app.cruce_errores_corregidos where cuenta_id = :cuenta and dia = :dia"
)
_MARCAR_CORREGIDO = text(
    "insert into app.cruce_errores_corregidos (cuenta_id, dia, nota, actor_id)"
    " values (:cuenta, :dia, :nota, :actor) returning id"
)
_HAY_CUENTA = text("select 1 from app.cuentas where id = :cuenta")
_INICIO = text(
    "select dia from app.cruce_inicios where cuenta_id = :cuenta order by registrado_en desc, id desc limit 1"
)
_REGISTRAR_INICIO = text(
    "insert into app.cruce_inicios (cuenta_id, dia, motivo, actor_id)"
    " values (:cuenta, :dia, :motivo, :actor) returning id"
)
# Desde el inicio un reconteo pendiente deja el día en espera, y antes puede dejar de hacerlo: en los dos
# casos hay que volver a medir.
_POR_RECONTAR = text(
    "select dia, resultado from (select distinct on (dia) dia, resultado, contenido"
    " from app.cruce_mediciones where cuenta_id = :cuenta order by dia, numero desc) m"
    " where contenido ->> 'reconteo' = 'PENDIENTE'"
    " and (dia >= :inicio or (contenido ->> 'en_espera')::boolean) order by dia"
)


def anotar_causas(
    s: Session, p: Principal, cuenta_id: uuid.UUID, dia: date, datos: CausasIn, clave: str
) -> CausasAnotadasOut:
    """La causa de una diferencia o de todas las sin causa de un filtro, sobre la medición que se veía.

    404 CRUCE_DIA_NO_ENCONTRADO o DIFERENCIA_NO_ENCONTRADA; 409 DIA_MEDIDO_DE_NUEVO o CAUSA_YA_ANOTADA; 422
    CAUSA_INVALIDA.
    """

    def _ejecutar() -> CausasAnotadasOut:
        _exigir_causa(s, datos.causa)
        if _medicion_vigente(s, cuenta_id, dia) != datos.medicion_id:
            raise DiaMedidoDeNuevo()
        una = datos.diferencia
        filtro: dict[str, Any] = {
            "cuenta": cuenta_id,
            "medicion": datos.medicion_id,
            "guia": una.guia if una else None,
            "concepto": una.concepto if una else None,
            "situacion": una.situacion if una else datos.filtro and datos.filtro.situacion,
        }
        lote = None if una else uuid.uuid4()
        actor = uuid.UUID(p.user_id)
        anotadas = list(
            s.execute(
                _ANOTAR,
                {**filtro, "causa": datos.causa, "nota": datos.nota, "lote": lote, "actor": actor},
            ).scalars()
        )
        if not anotadas:
            if una and s.execute(_EXISTE_DIFERENCIA, filtro).first() is None:
                raise DiferenciaNoEncontrada()
            raise CausaYaAnotada()
        _auditar(
            s,
            actor,
            "CRUCE_CAUSA_ANOTADA",
            lote or anotadas[0],
            {
                "cuenta_id": cuenta_id,
                "dia": dia,
                "medicion_id": datos.medicion_id,
                "causa": datos.causa,
                "cantidad": len(anotadas),
                "concepto": filtro["concepto"],
                "situacion": filtro["situacion"],
            },
        )
        _guardar_logro(s, cuenta_id)
        return CausasAnotadasOut(medicion_id=datos.medicion_id, lote_id=lote, cantidad=len(anotadas))

    _bloquear_dia(s, cuenta_id, dia)
    cuerpo = {"cuenta_id": cuenta_id, "dia": dia}
    return _una_vez(s, "cruce.causas", clave, cuerpo, datos, _ejecutar, CausasAnotadasOut)


def corregir_causa(
    s: Session,
    p: Principal,
    cuenta_id: uuid.UUID,
    causa_id: uuid.UUID,
    datos: CorreccionCausaIn,
    clave: str,
    *,
    permisos: Collection[str],
) -> CausaCorregidaOut:
    """Otra fila que reemplaza la causa vigente, con motivo; la anterior queda.

    404 CAUSA_NO_ENCONTRADA; 409 CAUSA_YA_CORREGIDA; 403 SIN_PERMISO_CORREGIR_ERROR al salir de
    ERROR_PLATAFORMA sin `cruce.corregir_error`; 422 CAUSA_INVALIDA.
    """
    anterior = s.execute(_CAUSA, {"id": causa_id, "cuenta": cuenta_id}).one_or_none()
    if anterior is None:
        raise CausaNoEncontrada()

    def _ejecutar() -> CausaCorregidaOut:
        _exigir_causa(s, datos.causa)
        if s.execute(_YA_CORREGIDA, {"id": causa_id}).first() is not None:
            raise CausaYaCorregida()
        sale_del_error = anterior.causa == CAUSA_ERROR_PLATAFORMA != datos.causa
        if sale_del_error and "cruce.corregir_error" not in permisos:
            raise SinPermisoCorregirError()
        actor = uuid.UUID(p.user_id)
        nueva: uuid.UUID = s.execute(
            _CORREGIR,
            {
                "cuenta": cuenta_id,
                "dia": anterior.dia,
                "guia": anterior.guia,
                "concepto": anterior.concepto,
                "situacion": anterior.situacion,
                "causa": datos.causa,
                "nota": datos.nota,
                "motivo": datos.motivo,
                "reemplaza": causa_id,
                "medicion": _medicion_vigente(s, cuenta_id, anterior.dia),
                "actor": actor,
            },
        ).scalar_one()
        _auditar(
            s,
            actor,
            "CRUCE_CAUSA_CORREGIDA",
            nueva,
            {"cuenta_id": cuenta_id, "dia": anterior.dia, "causa": datos.causa},
            antes={"causa": anterior.causa},
        )
        _guardar_logro(s, cuenta_id)
        return CausaCorregidaOut(id=nueva)

    _bloquear_dia(s, cuenta_id, anterior.dia)
    cuerpo = {"cuenta_id": cuenta_id, "causa_id": causa_id}
    return _una_vez(s, "cruce.correccion", clave, cuerpo, datos, _ejecutar, CausaCorregidaOut)


def marcar_error_corregido(
    s: Session,
    p: Principal,
    cuenta_id: uuid.UUID,
    dia: date,
    datos: ErrorCorregidoIn,
    clave: str,
) -> ErrorCorregidoOut:
    """404 CRUCE_DIA_NO_ENCONTRADO; 409 SIN_ERROR_POR_CORREGIR. El error se lee de todas las causas del día,
    siga o no su diferencia (ADR-038 §6)."""

    def _ejecutar() -> ErrorCorregidoOut:
        medidos = dias_para_avance(s, cuenta_id, dia, dia)
        if not medidos:
            raise DiaSinCruce()
        error_desde = medidos[0].error_desde
        corregido_en = s.execute(_ULTIMA_CORRECCION, {"cuenta": cuenta_id, "dia": dia}).scalar_one()
        if error_desde is None or correccion_vigente(error_desde, corregido_en):
            raise SinErrorPorCorregir()
        actor = uuid.UUID(p.user_id)
        nueva: uuid.UUID = s.execute(
            _MARCAR_CORREGIDO, {"cuenta": cuenta_id, "dia": dia, "nota": datos.nota, "actor": actor}
        ).scalar_one()
        _auditar(s, actor, "CRUCE_ERROR_CORREGIDO", nueva, {"cuenta_id": cuenta_id, "dia": dia})
        _guardar_logro(s, cuenta_id)
        return ErrorCorregidoOut(id=nueva, dia=dia)

    _bloquear_dia(s, cuenta_id, dia)
    cuerpo = {"cuenta_id": cuenta_id, "dia": dia}
    return _una_vez(s, "cruce.error_corregido", clave, cuerpo, datos, _ejecutar, ErrorCorregidoOut)


def registrar_inicio(
    s: Session, p: Principal, cuenta_id: uuid.UUID, datos: InicioIn, clave: str
) -> tuple[InicioOut, list[date]]:
    """El primer día en que todos usan la app; cambiarlo es otra fila con motivo.

    Devuelve además los días que hay que volver a medir, también en un reenvío: así repara un encolado
    perdido. 404 CUENTA_NO_ENCONTRADA; 422 FECHA_FUTURA, FECHA_ANTERIOR o MOTIVO_REQUERIDO.
    """

    def _ejecutar() -> InicioOut:
        if datos.dia > _hoy(s):
            raise FechaFutura()
        if datos.dia < FECHA_MINIMA:
            raise FechaAnterior()
        anterior: date | None = s.execute(_INICIO, {"cuenta": cuenta_id}).scalar_one_or_none()
        if anterior is not None and datos.motivo is None:
            raise MotivoRequerido()
        actor = uuid.UUID(p.user_id)
        nuevo: uuid.UUID = s.execute(
            _REGISTRAR_INICIO,
            {"cuenta": cuenta_id, "dia": datos.dia, "motivo": datos.motivo, "actor": actor},
        ).scalar_one()
        _auditar(
            s,
            actor,
            "CRUCE_INICIO",
            nuevo,
            {"cuenta_id": cuenta_id, "dia": datos.dia},
            antes=None if anterior is None else {"dia": anterior},
        )
        _guardar_logro(s, cuenta_id)
        return InicioOut(id=nuevo, dia=datos.dia)

    if s.execute(_HAY_CUENTA, {"cuenta": cuenta_id}).first() is None:
        raise CuentaNoEncontrada()
    _bloquear_dia(s, cuenta_id, datos.dia)
    # Dos inicios a la vez no pueden pasar los dos sin motivo.
    _bloquear_cuenta(s, cuenta_id)
    cuerpo = {"cuenta_id": cuenta_id}
    salida = _una_vez(s, "cruce.inicio", clave, cuerpo, datos, _ejecutar, InicioOut)
    return salida, [dia for dia, _ in _por_recontar(s, cuenta_id)]


def _una_vez[Salida: BaseModel](
    s: Session,
    ambito: str,
    clave: str,
    cuerpo: Mapping[str, Any],
    datos: BaseModel,
    ejecutar: Callable[[], Salida],
    modelo: type[Salida],
) -> Salida:
    respuesta = idempotente(
        s,
        ambito=ambito,
        clave=clave,
        cuerpo={**cuerpo, **datos.model_dump(mode="json")},
        ejecutar=lambda: ejecutar().model_dump(mode="json"),
    )
    return modelo.model_validate(respuesta)


def _bloquear_dia(s: Session, cuenta_id: uuid.UUID, dia: date) -> None:
    s.execute(_BLOQUEAR, {"llave": f"cruce:{cuenta_id}:{dia.isoformat()}"})


def _bloquear_cuenta(s: Session, cuenta_id: uuid.UUID) -> None:
    s.execute(_BLOQUEAR, {"llave": f"cruce:{cuenta_id}"})


def _hoy(s: Session) -> date:
    return diario.hora_de_la_base(s).astimezone(BOGOTA).date()


def _medicion_vigente(s: Session, cuenta_id: uuid.UUID, dia: date) -> uuid.UUID:
    id_: uuid.UUID | None = s.execute(
        _MEDICION_VIGENTE, {"cuenta": cuenta_id, "dia": dia}
    ).scalar_one_or_none()
    if id_ is None:
        raise DiaSinCruce()
    return id_


def _exigir_causa(s: Session, causa: str) -> None:
    if s.execute(_CAUSA_ACTIVA, {"causa": causa}).first() is None:
        raise CausaInvalida()


def _por_recontar(s: Session, cuenta_id: uuid.UUID) -> list[tuple[date, str]]:
    """(día, resultado) de los días con reconteo pendiente que el inicio vigente obliga a volver a medir."""
    inicio: date | None = s.execute(_INICIO, {"cuenta": cuenta_id}).scalar_one_or_none()
    if inicio is None:
        return []
    filas = s.execute(_POR_RECONTAR, {"cuenta": cuenta_id, "inicio": inicio})
    return [(f.dia, f.resultado) for f in filas]


def _guardar_logro(s: Session, cuenta_id: uuid.UUID) -> None:
    """`registrar_logro` hasta ayer. El candado de la cuenta deja ver lo que otra escritura confirmó.

    El logro no se retira, así que no se guarda mientras un día desde el inicio se vea comparado con el
    reconteo pendiente: lo guardará su nueva medición.
    """
    _bloquear_cuenta(s, cuenta_id)
    if all(resultado == "EN_ESPERA" for _, resultado in _por_recontar(s, cuenta_id)):
        registrar_logro(s, cuenta_id, _hoy(s) - timedelta(days=1))


def _auditar(
    s: Session,
    actor: uuid.UUID,
    accion: str,
    objeto_id: uuid.UUID,
    despues: Mapping[str, Any],
    *,
    antes: Mapping[str, Any] | None = None,
) -> None:
    auditar(
        s,
        actor_id=actor,
        accion=accion,
        objeto=OBJETO,
        objeto_id=objeto_id,
        antes=antes,
        despues=despues,
        motivo=None,
    )
