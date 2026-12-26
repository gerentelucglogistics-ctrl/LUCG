"""Lecturas de la PQR: la lista, la ficha con su envío, su plazo y su historial, y quién puede responder
(ADR-037).

La cuenta y el envío se unen con `left join`: una PQR puede no tener ninguno. La visibilidad la da la RLS de
la transacción de quien llama (solo interna): lo que no se ve responde como lo que no existe.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.permisos import PERMISOS, permisos_de
from app.modules.envios import semaforo
from app.modules.envios.estados import TERMINALES, EstadoOperativo, TipoEvento, origenes
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.pqr import filtros, plazos
from app.modules.pqr.errores import FiltroContradictorio, PqrNoEncontrada
from app.modules.pqr.esquemas import (
    MOTIVOS_SINIESTRO,
    AccionPqr,
    BultoSiniestrableOut,
    ClasePqr,
    EnvioDePqrOut,
    EnvioPqrOut,
    EstadoPqr,
    FiltroEstadoPqr,
    MovimientoPqrOut,
    PaginaPqr,
    PqrFilaOut,
    PqrOut,
    ResponsablePqrOut,
)

_FICHA = text(
    "select p.id, p.numero, p.estado, p.version, p.clase, p.motivo_reclamo, p.descripcion, p.valor_declarado,"
    " p.nombre, p.relacion, p.telefono, p.correo, p.canal, p.recibida_en, p.inicio_plazo, p.vence_en,"
    " p.creado_en, p.cuenta_id, p.envio_id, p.responsable_id, c.nombre as cuenta_nombre,"
    " coalesce(c.tipo = 'ALIADO', false) as responde_aliado, u.nombre as registrado_por_nombre,"
    " r.nombre as responsable_nombre, e.guia_lucg, e.estado_operativo::text as estado_operativo,"
    " e.fecha_limite, e.cuenta_id as envio_cuenta_id"
    " from app.pqr p"
    " left join app.cuentas c on c.id = p.cuenta_id"
    " left join app.usuarios u on u.id = p.registrado_por"
    " left join app.usuarios r on r.id = p.responsable_id"
    " left join app.envios e on e.id = p.envio_id"
    " where p.id = :p"
)
_MOVIMIENTOS = text(
    "select m.id, m.tipo, m.texto, m.motivo, m.fecha, m.canal, m.vence_en, m.registrado_en,"
    " case when m.tipo = 'RESPUESTA' then m.fecha <= m.vence_en end as a_tiempo,"
    " m.antes, m.despues, m.archivo_ruta is not null as tiene_adjunto, u.nombre as actor_nombre"
    " from app.pqr_movimientos m"
    " left join app.usuarios u on u.id = m.actor_id"
    " where m.pqr_id = :p order by m.registrado_en, m.id"
)
_SINIESTRABLES = text(
    "select id, codigo from app.bultos where envio_id = :e and estado::text = any(:admite)"
    " order by codigo, id"
)
_ADMITE_SINIESTRO = sorted(origenes(TipoEvento.SINIESTRO))
#: Id guardado en `antes` o `despues` → (nombre que se muestra, consulta). Sin filtrar por estado: el
#: historial conserva el nombre de quien hoy está inactivo.
_NOMBRES = {
    "responsable_id": (
        "responsable_nombre",
        text("select id, nombre from app.usuarios where id = any(cast(:i as uuid[]))"),
    ),
    "cuenta_id": (
        "cuenta_nombre",
        text("select id, nombre from app.cuentas where id = any(cast(:i as uuid[]))"),
    ),
    "envio_id": (
        "guia_lucg",
        text("select id, guia_lucg from app.envios where id = any(cast(:i as uuid[]))"),
    ),
}

_POR_ESTADO: dict[FiltroEstadoPqr, str] = {
    "sin_cerrar": "p.estado <> 'CERRADA'",
    "cerradas": "p.estado = 'CERRADA'",
    "todas": "true",
}
#: Sin cerrar primero, por vencimiento; después las cerradas, la más reciente arriba. `numero` desempata.
_ORDEN = (
    " order by p.estado = 'CERRADA', case when p.estado <> 'CERRADA' then p.vence_en end,"
    " p.cerrada_en desc, p.numero"
)
_EXISTE = text("select 1 from app.pqr where id = :p")
_RESPONSABLES = text(
    "select id, nombre from app.usuarios where org_tipo = 'lucg' and estado = 'ACTIVO'"
    " and roles && cast(:roles as text[]) order by lower(nombre), id"
)


@dataclass(frozen=True)
class FiltrosPqr:
    """Filtros de la lista. `plazo` deja fuera las cerradas; `cuenta_id` y `sin_cuenta` se excluyen."""

    estado: FiltroEstadoPqr = "sin_cerrar"
    plazo: filtros.FiltroPlazoPqr | None = None
    clase: ClasePqr | None = None
    cuenta_id: uuid.UUID | None = None
    sin_cuenta: bool = False
    envio_id: uuid.UUID | None = None


def lista(
    s: Session,
    principal: Principal,
    filtros_: FiltrosPqr,
    posicion: int,
    limite: int,
    *,
    hoy: date | None = None,
) -> PaginaPqr:
    """Página de la lista con el total de lo filtrado (422 FILTRO_CONTRADICTORIO). No trae datos de quien
    presenta la PQR."""
    if filtros_.cuenta_id is not None and filtros_.sin_cuenta:
        raise FiltroContradictorio()
    fijar_contexto(s, principal)
    dia = hoy or hoy_bogota()
    condiciones = [_POR_ESTADO[filtros_.estado]]
    parametros: dict[str, object] = {}
    if filtros_.plazo is not None:
        condiciones.append(filtros.PLAZO[filtros_.plazo])
        parametros |= filtros.parametros_de_plazo(dia)
    for columna, valor in (
        ("clase", filtros_.clase),
        ("cuenta_id", filtros_.cuenta_id),
        ("envio_id", filtros_.envio_id),
    ):
        if valor is not None:
            condiciones.append(f"p.{columna} = :{columna}")
            parametros[columna] = valor
    if filtros_.sin_cuenta:
        condiciones.append("p.cuenta_id is null")
    donde = " where " + " and ".join(f"({c})" for c in condiciones)
    conteo = text("select count(*) from app.pqr p" + donde)  # noqa: S608 (constantes)
    total: int = s.execute(conteo, parametros).scalar_one()
    sql = text(
        "select p.id, p.numero, p.clase, p.estado, p.cuenta_id, c.nombre as cuenta_nombre,"  # noqa: S608
        " coalesce(c.tipo = 'ALIADO', false) as responde_aliado, p.recibida_en, p.vence_en, p.envio_id,"
        " e.guia_lucg, r.nombre as responsable_nombre,"
        " case when p.estado = 'CERRADA' then (select max(m.fecha) from app.pqr_movimientos m"
        " where m.pqr_id = p.id and m.tipo = 'RESPUESTA') end as respondida_en"
        " from app.pqr p"
        " left join app.cuentas c on c.id = p.cuenta_id"
        " left join app.usuarios r on r.id = p.responsable_id"
        " left join app.envios e on e.id = p.envio_id" + donde + _ORDEN + " offset :posicion limit :limite"
    )
    filas = s.execute(sql, {**parametros, "posicion": posicion, "limite": limite}).mappings()
    return PaginaPqr(total=total, filas=[_fila(f, dia) for f in filas])


def _fila(fila: RowMapping, hoy: date) -> PqrFilaOut:
    envio = None
    if fila["envio_id"] is not None:
        envio = EnvioDePqrOut(id=fila["envio_id"], guia_lucg=fila["guia_lucg"])
    plazo = plazos.plazo_de(fila["vence_en"], hoy, respondida_en=fila["respondida_en"])
    return PqrFilaOut.model_validate({**fila, "envio": envio, "plazo": plazo})


def responsables(s: Session, principal: Principal) -> list[ResponsablePqrOut]:
    """Usuarios activos que pueden responder una PQR, por nombre."""
    fijar_contexto(s, principal)
    filas = s.execute(_RESPONSABLES, {"roles": sorted(PERMISOS["pqr.gestionar"])}).mappings()
    return [ResponsablePqrOut.model_validate(dict(f)) for f in filas]


def exigir_existente(s: Session, principal: Principal, pqr_id: uuid.UUID) -> None:
    """404 si la PQR no existe o no se ve."""
    fijar_contexto(s, principal)
    if s.execute(_EXISTE, {"p": pqr_id}).scalar() is None:
        raise PqrNoEncontrada()


def detalle(
    s: Session,
    principal: Principal,
    pqr_id: uuid.UUID,
    *,
    hoy: date | None = None,
    ahora: datetime | None = None,
) -> PqrOut:
    """Ficha de la PQR (404 si no existe o no se ve). `hoy` (Bogotá) da el plazo y `ahora`, el nivel del
    envío."""
    fila = s.execute(_FICHA, {"p": pqr_id}).mappings().one_or_none()
    if fila is None:
        raise PqrNoEncontrada()
    movimientos = _movimientos(s, pqr_id)
    respondida_en = None
    if fila["estado"] == "CERRADA":
        respondida_en = next((m.fecha for m in reversed(movimientos) if m.tipo == "RESPUESTA"), None)
    responsable = None
    if fila["responsable_id"] is not None:
        responsable = ResponsablePqrOut(id=fila["responsable_id"], nombre=fila["responsable_nombre"])
    envio = _envio(s, fila, ahora or datetime.now(UTC))
    siniestrable = envio is not None and bool(envio.bultos_siniestrables) and puede_siniestrar(principal)
    return PqrOut.model_validate(
        {
            **fila,
            "responsable": responsable,
            "envio": envio,
            "plazo": plazos.plazo_de(fila["vence_en"], hoy or hoy_bogota(), respondida_en=respondida_en),
            "acciones_permitidas": _acciones(principal, fila["estado"], siniestrable),
            "movimientos": movimientos,
        }
    )


def _movimientos(s: Session, pqr_id: uuid.UUID) -> list[MovimientoPqrOut]:
    """El historial con los ids de `antes` y `despues` ya resueltos a nombres: una consulta por tabla."""
    filas = [dict(m) for m in s.execute(_MOVIMIENTOS, {"p": pqr_id}).mappings()]
    lados = [lado for f in filas for lado in (f["antes"], f["despues"]) if lado]
    for clave, (nombre, sql) in _NOMBRES.items():
        ids = list({lado[clave] for lado in lados if lado.get(clave)})
        if not ids:
            continue
        nombres = {str(i): valor for i, valor in s.execute(sql, {"i": ids})}
        for lado in lados:
            lado[nombre] = nombres.get(lado.get(clave))
    # Los ids que quedan en cada lado los descarta `DatosMovimientoOut`.
    return [MovimientoPqrOut.model_validate(f) for f in filas]


def _envio(s: Session, fila: RowMapping, ahora: datetime) -> EnvioPqrOut | None:
    """El envío de la PQR con su semáforo; uno terminado ya no tiene nivel."""
    if fila["envio_id"] is None:
        return None
    estado = EstadoOperativo(fila["estado_operativo"])
    nivel = None
    if fila["fecha_limite"] is not None and estado not in TERMINALES:
        cuenta = fila["envio_cuenta_id"]
        horas = semaforo.horas_amarillo_por_cuenta(s, [cuenta])[cuenta]
        nivel = semaforo.nivel_de(fila["fecha_limite"], horas, ahora)
    return EnvioPqrOut(
        id=fila["envio_id"],
        guia_lucg=fila["guia_lucg"],
        estado_operativo=estado,
        fecha_limite=fila["fecha_limite"],
        nivel=nivel,
        calculado_en=ahora,
        # Solo un reclamo por pérdida o daño los ofrece (D-03).
        bultos_siniestrables=(
            bultos_siniestrables(s, fila["envio_id"]) if fila["motivo_reclamo"] in MOTIVOS_SINIESTRO else []
        ),
    )


def bultos_siniestrables(s: Session, envio_id: uuid.UUID) -> list[BultoSiniestrableOut]:
    """Los bultos del envío que la matriz deja siniestrar, por código."""
    filas = s.execute(_SINIESTRABLES, {"e": envio_id, "admite": _ADMITE_SINIESTRO}).mappings()
    return [BultoSiniestrableOut.model_validate(dict(f)) for f in filas]


def puede_siniestrar(principal: Principal) -> bool:
    """Declarar exige gestionar la PQR y el permiso del evento (T-4.3-23)."""
    return {"pqr.gestionar", "envios.siniestro"} <= permisos_de(principal.roles)


def _acciones(principal: Principal, estado: EstadoPqr, siniestrable: bool) -> Sequence[AccionPqr]:
    """Lo que esta persona puede hacer con la PQR."""
    if "pqr.gestionar" not in permisos_de(principal.roles):
        return []
    if estado == "CERRADA":
        return ["REABRIR"]
    acciones: list[AccionPqr] = ["NOTA", "RESPONSABLE", "CORREGIR", "RESPONDER"]
    if siniestrable:
        acciones.append("SINIESTRO")
    return acciones
