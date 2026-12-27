"""Contenido del reporte diario de una cuenta y un día, sin escribir nada (R52, R54; D-01..D-04, D-08, D-09
de 4.2, ADR-036 §3, §4).

Todo sale de la historia de cada envío (`envios.pasos`). Se recorren por lotes de `LOTE_HISTORIAS`, con dos
sentencias por lote y sin acumularlas en memoria. Solo entran catálogos, frases fijas, guías y referencias:
ningún dato de personas ni texto libre del payload (ADR-024). Quien emite fija la foto (`REPEATABLE READ`),
congela el resultado y avisa de los `errores`.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from itertools import batched
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.modules.cuentas.reglas import ReglasContrato
from app.modules.cuentas.servicio import usa_conector
from app.modules.envios.esquemas import CLAVE_SERVIDOR
from app.modules.envios.estados import (
    NO_TERMINALES,
    POR_RECIBIR,
    TERMINALES,
    ActorTipo,
    TipoEvento,
)
from app.modules.envios.intentos import PoliticaIntentos, politica
from app.modules.envios.pasos import (
    LOTE_HISTORIAS,
    EstadoAlCierre,
    HistoriaNoDerivable,
    Paso,
    estado_al_cierre,
    facturable_por_fecha,
    leer_historias,
    pasos,
)
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.seguimiento import aviso_datos
from app.modules.envios.vencimientos import dias_iniciados, es_vencido, retraso
from app.modules.reportes.activacion import inicio_del_tramo
from app.modules.reportes.contenido import (
    AvisoDatos,
    CodigoMovimiento,
    ContenidoDiario,
    CuentaReporte,
    EnvioNoDerivable,
    FilaMovimiento,
    FilaPendiente,
    TotalesDiario,
)
from app.modules.reportes.movimientos import (
    CLASE_DE_EVENTO,
    Movimiento,
    confirmaciones_sin_fila,
    movimientos_nuevos,
    texto_correccion,
    totales_de_movimientos,
)

_CONECTOR = "IMILE"
_REGLAS_DEFECTO = ReglasContrato()

_CUENTA = text("select nombre from app.cuentas where id = :cuenta")
# Los sin terminar hoy y, para quien ya terminó, los que tienen algo que informar: un evento que puede dejar
# movimiento, sin informar, registrado desde `desde`. Toda salida de los pendientes es uno de esos tipos.
_CANDIDATOS = text(
    "select e.id, e.guia_lucg, e.fecha_limite, m.nombre as municipio,"
    " (select min(r.valor) from app.referencias_externas r"
    "   where r.envio_id = e.id and r.tipo <> 'captura') as referencia"
    " from app.envios e left join app.municipios m on m.codigo = e.municipio_codigo"
    " where e.cuenta_id = :cuenta and (e.estado_operativo <> all(cast(:terminales as app.estado_operativo[]))"
    "  or exists (select 1 from app.eventos v where v.envio_id = e.id and v.hora_servidor >= :desde"
    "   and v.tipo = any(cast(:tipos as app.tipo_evento[]))"
    "   and (v.payload -> cast(:clave as text) -> 'conflicto') is null"
    "   and not exists (select 1 from app.reporte_diario_eventos r where r.evento_id = v.id)))"
)
_INFORMADOS = text(
    "select evento_id from app.reporte_diario_eventos where cuenta_id = :cuenta and evento_id = any(:eventos)"
)
_CAUSAS = text("select codigo, nombre from app.causas_novedad")
_SIN_TERMINAR = text(
    "select exists (select 1 from app.importaciones where cuenta_id = :cuenta and tipo = 'ENTREGAS'"
    " and estado in ('PENDIENTE', 'PROCESANDO'))"
)


@dataclass(frozen=True)
class CalculoDiario:
    """`eventos_informados`: los que la emisión anota para que no vuelvan a salir, también las entregas de
    IMILE que solo confirman la propia y no dejan fila. `errores`: el tipo de error de cada historia que no se
    pudo leer (sin guías ni valores)."""

    contenido: ContenidoDiario
    eventos_informados: tuple[uuid.UUID, ...]
    errores: tuple[str, ...]


def _utc(hora: datetime) -> datetime:
    return hora.astimezone(UTC)


def _intentos(ps: tuple[Paso, ...], cierre: datetime) -> PoliticaIntentos:
    """Intentos y fecha acordada con lo ocurrido hasta el cierre. Solo se usan `usados` y `fecha_acordada`,
    que no dependen del contrato."""
    hechos = [
        p for p in ps if not p.conflicto and p.evento.actor_tipo is ActorTipo.USUARIO and p.hecho_en <= cierre
    ]
    reprogramaciones: list[tuple[datetime, date | None]] = []
    for p in hechos:
        fecha = p.evento.payload.get("fecha_acordada")
        if p.evento.tipo is TipoEvento.REPROGRAMADO or (
            p.evento.tipo is TipoEvento.NOVEDAD_DECISION and fecha is not None
        ):
            reprogramaciones.append((p.hecho_en, None if fecha is None else date.fromisoformat(fecha)))
    return politica(
        [p.hecho_en for p in hechos if p.evento.tipo is TipoEvento.INTENTO_FALLIDO],
        [],
        intentos_max=_REGLAS_DEFECTO.intentos_max,
        ventana_dias=_REGLAS_DEFECTO.intentos_ventana_dias,
        entregado=False,
        ahora=cierre,
        reprogramaciones=reprogramaciones,
    )


def _ultima_causa(ps: tuple[Paso, ...], cierre: datetime) -> str | None:
    fallidos = [
        p
        for p in ps
        if not p.conflicto and p.evento.tipo is TipoEvento.INTENTO_FALLIDO and p.hecho_en <= cierre
    ]
    if not fallidos:
        return None
    ultimo = max(fallidos, key=lambda p: (p.hecho_en, p.evento.hora_servidor))
    causa: str | None = ultimo.evento.payload.get("causa")
    return causa


def _recibido_en(ps: tuple[Paso, ...], al_cierre: EstadoAlCierre, cierre: datetime) -> datetime | None:
    """La primera recepción; None si al cierre ningún bulto había salido de por recibir."""
    if all(b.estado is None or b.estado in POR_RECIBIR for b in al_cierre.bultos):
        return None
    horas = [
        p.hecho_en
        for p in ps
        if not p.conflicto
        and CLASE_DE_EVENTO.get(p.evento.tipo) is CodigoMovimiento.RECIBIDO
        and p.hecho_en <= cierre
    ]
    return _utc(min(horas)) if horas else None


def _fila_pendiente(
    envio: RowMapping,
    ps: tuple[Paso, ...],
    al_cierre: EstadoAlCierre,
    intentos: PoliticaIntentos,
    causas: Mapping[str, str],
    cierre: datetime,
) -> FilaPendiente:
    limite = None if envio["fecha_limite"] is None else _utc(envio["fecha_limite"])
    vencido = es_vencido(limite, cierre)
    return FilaPendiente(
        envio_id=envio["id"],
        guia_lucg=envio["guia_lucg"],
        referencia=envio["referencia"],
        estado=al_cierre.estado,
        recibido_en=_recibido_en(ps, al_cierre, cierre),
        fecha_limite=limite,
        vencido=vencido,
        dias_retraso=dias_iniciados(retraso(limite, cierre)) if limite is not None and vencido else None,
        ultima_causa=causas.get(_ultima_causa(ps, cierre) or ""),
        intentos=intentos.usados,
        fecha_acordada=intentos.fecha_acordada,
        bultos=len(al_cierre.bultos),
        municipio=envio["municipio"],
        con_novedad=intentos.usados > 0,
    )


def _fila_movimiento(
    envio: RowMapping, m: Movimiento, intentos: PoliticaIntentos, causas: Mapping[str, str]
) -> FilaMovimiento:
    causa = None
    if m.corregido is not None:
        causa = texto_correccion(m.corregido)
    elif m.causa_codigo is not None:
        causa = causas.get(m.causa_codigo)  # un código fuera del catálogo no sale
    de_novedad = m.codigo in (CodigoMovimiento.NOVEDAD, CodigoMovimiento.REPROGRAMADO)
    return FilaMovimiento(
        envio_id=envio["id"],
        guia_lucg=envio["guia_lucg"],
        referencia=envio["referencia"],
        movimiento=m.codigo,
        hecho_en=_utc(m.hecho_en),
        registrado_en=_utc(m.registrado_en),
        registrada_despues=m.registrada_despues,
        bultos=m.bultos,
        causa=causa,
        intento=m.intento,
        fecha_acordada=intentos.fecha_acordada if de_novedad else None,
        municipio=envio["municipio"],
    )


def _aviso(s: Session, cuenta_id: uuid.UUID, *, ahora: datetime, cierre: datetime) -> AvisoDatos | None:
    """D-08: solo con conector, sin archivo de entregas posterior al cierre o con uno sin terminar."""
    if not usa_conector(s, cuenta_id, _CONECTOR):
        return None
    ultima = aviso_datos(s, cuenta_id, ahora=ahora, hasta=ahora).ultima_importacion_entregas
    al_dia = ultima is not None and ultima > cierre
    if al_dia and not s.execute(_SIN_TERMINAR, {"cuenta": cuenta_id}).scalar_one():
        return None
    return AvisoDatos(ultimo_archivo_en=None if ultima is None else _utc(ultima))


def calcular_diario(
    s: Session,
    cuenta_id: uuid.UUID,
    dia: date,
    *,
    ahora: datetime,
    telefono: str | None,
    inicio_tramo: datetime | None = None,
) -> CalculoDiario:
    """El reporte del día de Bogotá `dia` con lo registrado hasta `ahora`, que queda como `datos_hasta` y
    `emitido_en`. Lee con el contexto RLS de `s` y no escribe. ValueError si la cuenta no tiene tramo activo
    ese día. Con `inicio_tramo` se usa ese y no se mira la activación (el reconteo del cruce, ADR-038 §9)."""
    inicio_tramo = inicio_tramo or inicio_del_tramo(s, cuenta_id, dia)
    if inicio_tramo is None:
        raise ValueError("la cuenta no tiene un tramo activo del reporte diario ese día")
    inicio_dia = datetime.combine(dia, time.min, BOGOTA)
    cierre = datetime.combine(dia + timedelta(days=1), time.min, BOGOTA) - timedelta(microseconds=1)

    nombre = s.execute(_CUENTA, {"cuenta": cuenta_id}).scalar_one()
    parametros: dict[str, Any] = {
        "cuenta": cuenta_id,
        "desde": min(inicio_tramo, inicio_dia),
        "terminales": sorted(e.value for e in TERMINALES),
        "tipos": sorted(t.value for t in (*CLASE_DE_EVENTO, TipoEvento.CORRECCION)),
        "clave": CLAVE_SERVIDOR,
    }
    envios = {f["id"]: f for f in s.execute(_CANDIDATOS, parametros).mappings()}
    facturable = facturable_por_fecha(s, cuenta_id)
    causas = {c.codigo: c.nombre for c in s.execute(_CAUSAS)}

    movimientos: list[FilaMovimiento] = []
    pendientes: list[FilaPendiente] = []
    no_derivables: list[EnvioNoDerivable] = []
    nuevos: list[uuid.UUID] = []
    errores: list[str] = []
    for lote in batched(envios, LOTE_HISTORIAS):
        historias = list(leer_historias(s, lote))
        eventos = [e.evento.id for h in historias for e in h.eventos]
        informados = frozenset(s.execute(_INFORMADOS, {"cuenta": cuenta_id, "eventos": eventos}).scalars())
        for historia in historias:
            envio = envios[historia.envio_id]
            try:
                todos = pasos(historia, facturable)
            except HistoriaNoDerivable as err:
                no_derivables.append(EnvioNoDerivable(envio_id=envio["id"], guia_lucg=envio["guia_lucg"]))
                errores.append(err.tipo)
                continue
            # La foto llega hasta `ahora`: los pasos van en orden de registro y esto es un prefijo.
            ps = tuple(p for p in todos if p.evento.hora_servidor <= ahora)
            intentos = _intentos(ps, cierre)
            for m in movimientos_nuevos(
                ps,
                inicio_tramo=inicio_tramo,
                inicio_dia=inicio_dia,
                cierre=cierre,
                informados=informados,
            ):
                movimientos.append(_fila_movimiento(envio, m, intentos, causas))
                nuevos.extend(m.eventos)
            nuevos += confirmaciones_sin_fila(
                ps, inicio_tramo=inicio_tramo, cierre=cierre, informados=informados
            )
            al_cierre = estado_al_cierre(ps, cierre)
            if al_cierre is not None and al_cierre.estado in NO_TERMINALES:
                pendientes.append(_fila_pendiente(envio, ps, al_cierre, intentos, causas, cierre))

    totales = totales_de_movimientos(movimientos)
    correcciones = sum(f.movimiento is CodigoMovimiento.CORRECCION for f in movimientos)
    contenido = ContenidoDiario(
        cuenta=CuentaReporte(id=cuenta_id, nombre=nombre),
        dia=dia,
        emitido_en=_utc(ahora),
        datos_hasta=_utc(ahora),
        aviso_datos=_aviso(s, cuenta_id, ahora=ahora, cierre=cierre),
        telefono=telefono,
        totales=TotalesDiario(
            recibidos=totales.recibidos,
            entregados=totales.entregados,
            con_novedad=totales.con_novedad,
            devueltos=totales.devueltos,
            pendientes=len(pendientes),
            vencidos=sum(f.vencido for f in pendientes),
        ),
        # Las correcciones no entran en los totales y se cuentan aparte.
        registrados_despues=sum(
            f.registrada_despues and f.movimiento is not CodigoMovimiento.CORRECCION for f in movimientos
        ),
        correcciones=correcciones,
        movimientos=movimientos,
        pendientes=pendientes,
        no_derivables=no_derivables,
    )
    return CalculoDiario(contenido, tuple(dict.fromkeys(nuevos)), tuple(errores))
