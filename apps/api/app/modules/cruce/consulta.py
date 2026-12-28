"""Lectura del cruce para la consola, con el contexto RLS que ya trae la sesión (ADR-038 §5 a §7).

Aquí no hay reglas: el resultado de cada día sale de `medicion.dias_para_avance` y los días seguidos, de
`avance.avance`, la misma función que decide la compuerta. Siempre se calculan sobre todos los días y después
se filtra o pagina.
"""

import uuid
from collections.abc import Collection
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.cruce import vigente
from app.modules.cruce.avance import (
    CAUSA_ERROR_PLATAFORMA,
    META,
    Avance,
    DiaCruce,
    SituacionAvance,
    avance,
    correccion_vigente,
)
from app.modules.cruce.esquemas import (
    AccionAvance,
    AccionDia,
    AccionDiferencia,
    AccionLote,
    ArchivoDiaOut,
    AvanceOut,
    AvisoAvanceOut,
    CasillaOut,
    CausaAnotadaOut,
    CausaCruceOut,
    ComparacionOut,
    DetalleDiaOut,
    DiaCruceOut,
    DiferenciaOut,
    EntradaHistorialOut,
    ErrorPlataformaOut,
    FiltroCausa,
    PaginaDiasCruce,
    PaginaDiferencias,
    ReconteoDiaOut,
    ReinicioOut,
    TipoEntrada,
)
from app.modules.cruce.medicion import dias_para_avance
from app.modules.cruce.tipos import Concepto, Resultado, SituacionCruce


class DiaSinCruce(ErrorDominio):
    """El día no tiene ninguna medición. 404."""

    def __init__(self) -> None:
        super().__init__("CRUCE_DIA_NO_ENCONTRADO", "No hay cruce de ese día", status=404)


_LOGRO = text("select completado_el from app.cruce_logros where cuenta_id = :cuenta")
# Un día en espera con sus archivos completos espera el reconteo.
_ARCHIVOS_COMPLETOS = "coalesce(jsonb_array_length(m.contenido #> '{cobertura,faltan}') = 0, false)"
# Las mediciones `:ids`, una por día. `primera_comparada`: el número de la primera medición del día, hasta
# esa, que no quedó en espera.
_VIGENTES = text(
    "select m.dia, m.id, m.numero, m.diferencias, m.medido_en,"  # noqa: S608 (constantes)
    " (m.contenido ->> 'entregas_sin_hoja')::int as entregas_sin_hoja,"
    f" {_ARCHIVOS_COMPLETOS} as archivos_completos,"
    " (select min(p.numero) from app.cruce_mediciones p where p.cuenta_id = m.cuenta_id and p.dia = m.dia"
    " and p.numero <= m.numero and p.resultado <> 'EN_ESPERA') as primera_comparada"
    " from app.cruce_mediciones m where m.cuenta_id = :cuenta and m.id = any(:ids)"
)
_MEDICIONES_DEL_DIA = text(
    "select numero, resultado, motivo, medido_en,"  # noqa: S608 (constantes)
    f" {_ARCHIVOS_COMPLETOS} as archivos_completos from app.cruce_mediciones m"
    " where cuenta_id = :cuenta and dia = :dia order by numero"
)
_CONTENIDO = text(
    "select contenido, (select count(*) from app.cruce_diferencias d where d.medicion_id = m.id"
    " and d.concepto = 'RECONTEO') as del_reconteo from app.cruce_mediciones m where id = :medicion"
)
_NOMBRES_DE_ARCHIVO = text("select id, nombre_archivo from app.importaciones where id = any(:ids)")
# Los dos candados con los que el worker encola `medir_cruce`: el de la cuenta usa el índice de la cola y el
# del día dice cuál es.
_EN_COLA = text(
    "select exists (select 1 from public.procrastinate_jobs where lock = :cuenta and queueing_lock = :dia"
    " and status in ('todo', 'doing'))"
)
# Las causas anotadas de una vez (`lote_id`) son una sola entrada.
_CAUSAS_ANOTADAS = text(
    "select count(*) as cantidad, c.causa, k.nombre, c.nota, u.nombre as autor,"
    " max(c.registrado_en) as hora from app.cruce_causas c"
    " join app.causas_cruce k on k.codigo = c.causa left join app.usuarios u on u.id = c.actor_id"
    " where c.cuenta_id = :cuenta and c.dia = :dia and c.reemplaza_id is null"
    " group by coalesce(c.lote_id, c.id), c.causa, k.nombre, c.nota, u.nombre"
)
_CAUSAS_CORREGIDAS = text(
    "select c.guia, c.causa, k.nombre, a.causa as antes, ka.nombre as nombre_antes, c.motivo_correccion,"
    " u.nombre as autor, c.registrado_en as hora from app.cruce_causas c"
    " join app.cruce_causas a on a.id = c.reemplaza_id"
    " join app.causas_cruce k on k.codigo = c.causa join app.causas_cruce ka on ka.codigo = a.causa"
    " left join app.usuarios u on u.id = c.actor_id where c.cuenta_id = :cuenta and c.dia = :dia"
)
_ERRORES_CORREGIDOS_DEL_DIA = text(
    "select e.nota, u.nombre as autor, e.corregido_en as hora from app.cruce_errores_corregidos e"
    " left join app.usuarios u on u.id = e.actor_id where e.cuenta_id = :cuenta and e.dia = :dia"
)
# Cada diferencia de la medición con su causa vigente: la que ninguna otra reemplaza (ADR-038 §6).
_CON_CAUSA = (
    "with f as (select d.guia, d.concepto, d.situacion, d.envio_id, d.valor_archivo, d.valor_plataforma,"
    " c.id as causa_id, c.causa, k.nombre, c.nota, u.nombre as autor, c.registrado_en"
    " from app.cruce_diferencias d"
    " left join app.cruce_causas c on c.cuenta_id = d.cuenta_id and c.dia = d.dia and c.guia = d.guia"
    " and c.concepto = d.concepto and c.situacion = d.situacion"
    " and not exists (select 1 from app.cruce_causas r where r.reemplaza_id = c.id)"
    " left join app.causas_cruce k on k.codigo = c.causa left join app.usuarios u on u.id = c.actor_id"
    " where d.cuenta_id = :cuenta and d.medicion_id = :medicion) "
)
_FILTRO = (
    " where (cast(:situacion as text) is null or situacion = :situacion)"
    " and (cast(:causa as text) is null or (causa is null) = (:causa = 'SIN_CAUSA'))"
)
_TOTAL_DIFERENCIAS = text(
    _CON_CAUSA  # noqa: S608 (constantes)
    + "select count(*) as total, count(*) filter (where causa is null) as sin_causa from f"
    + _FILTRO
)
# Sin causa primero; la guía ordenada byte a byte, como en la medición.
_DIFERENCIAS = text(
    _CON_CAUSA  # noqa: S608 (constantes)
    + "select * from f"
    + _FILTRO
    + ' order by (causa is not null), guia collate "C", concepto, situacion offset :posicion limit :limite'
)
_SITUACIONES = text(
    "select distinct situacion from app.cruce_diferencias"
    " where cuenta_id = :cuenta and medicion_id = :medicion order by situacion"
)
_CAUSAS = text("select codigo, nombre from app.causas_cruce where activo order by orden, codigo")


@dataclass(frozen=True)
class _Cruce:
    """Los días medidos de la cuenta y lo que hacen con los días seguidos."""

    inicio: date | None
    dias: dict[date, DiaCruce]
    vigentes: dict[date, RowMapping]
    corregidos: dict[date, datetime]
    avance: Avance


def _cruce(s: Session, cuenta_id: uuid.UUID) -> _Cruce:
    ayer = vigente.hoy(s) - timedelta(days=1)
    dias = dias_para_avance(s, cuenta_id, date.min, date.max)
    # Por id: el worker puede guardar otra medición entre las dos lecturas.
    ids = [d.medicion_id for d in dias]
    vigentes = {f["dia"]: f for f in s.execute(_VIGENTES, {"cuenta": cuenta_id, "ids": ids}).mappings()}
    inicio = vigente.inicio(s, cuenta_id)
    corregidos = vigente.errores_corregidos(s, cuenta_id)
    # Nadie mide hoy, pero si hubiera un día posterior a ayer también se lista con su efecto.
    hasta = max([ayer, *vigentes])
    return _Cruce(
        inicio,
        {d.dia: d for d in dias},
        vigentes,
        corregidos,
        avance(dias, inicio, corregidos, hasta=hasta, primer_inicio=vigente.primer_inicio(s, cuenta_id)),
    )


def leer_avance(s: Session, cuenta_id: uuid.UUID, *, permisos: Collection[str]) -> AvanceOut:
    cruce = _cruce(s, cuenta_id)
    a = cruce.avance
    situacion, completado_el = a.situacion, a.completado_el
    # El logro guardado no se retira aunque los días de hoy ya no lo digan (ADR-038 §7).
    logrado: date | None = s.execute(_LOGRO, {"cuenta": cuenta_id}).scalar_one_or_none()
    if logrado is not None:
        situacion, completado_el = SituacionAvance.COMPLETO, logrado
    accion = AccionAvance.REGISTRAR_INICIO if cruce.inicio is None else AccionAvance.CAMBIAR_INICIO
    return AvanceOut(
        situacion=situacion,
        numero=a.numero,
        meta=META,
        inicio=cruce.inicio,
        casillas=[CasillaOut(numero=c.numero, dia=c.dia) for c in a.casillas],
        reinicio=None if a.reinicio is None else ReinicioOut(**asdict(a.reinicio)),
        aviso=None
        if a.aviso is None
        else AvisoAvanceOut(**asdict(a.aviso), falta_reconteo=_falta_reconteo(cruce, a.aviso.dia)),
        completado_el=completado_el,
        acciones_permitidas=[accion] if "cruce.anotar" in permisos else [],
    )


def _falta_reconteo(cruce: _Cruce, dia: date) -> bool:
    """El día espera y no por un archivo. Un día sin medición espera sus archivos."""
    medido, fila = cruce.dias.get(dia), cruce.vigentes.get(dia)
    if medido is None or fila is None or medido.resultado is not Resultado.EN_ESPERA:
        return False
    return bool(fila["archivos_completos"])


def _dia(cruce: _Cruce, dia: date) -> DiaCruceOut:
    medido, fila, efecto = cruce.dias[dia], cruce.vigentes[dia], cruce.avance.efectos[dia]
    en_espera = medido.resultado is Resultado.EN_ESPERA
    primera = fila["primera_comparada"]
    return DiaCruceOut(
        dia=dia,
        resultado=medido.resultado,
        efecto=efecto.efecto,
        numero=efecto.numero,
        diferencias=None if en_espera else fila["diferencias"],
        sin_causa=None if en_espera else medido.sin_causa,
        entregas_sin_hoja=None if en_espera else fila["entregas_sin_hoja"],
        cambio_despues=primera is not None and fila["numero"] > primera,
        falta_reconteo=_falta_reconteo(cruce, dia),
        medido_en=fila["medido_en"],
    )


def listar_dias(
    s: Session, cuenta_id: uuid.UUID, *, resultado: Resultado | None, posicion: int, limite: int
) -> PaginaDiasCruce:
    """Cada día medido, el más reciente primero."""
    cruce = _cruce(s, cuenta_id)
    dias = [
        d
        for d in sorted(cruce.dias, reverse=True)
        if resultado is None or cruce.dias[d].resultado is resultado
    ]
    return PaginaDiasCruce(
        total=len(dias),
        posicion=posicion,
        limite=limite,
        items=[_dia(cruce, d) for d in dias[posicion : posicion + limite]],
    )


def leer_dia(s: Session, cuenta_id: uuid.UUID, dia: date, *, permisos: Collection[str]) -> DetalleDiaOut:
    """404 CRUCE_DIA_NO_ENCONTRADO."""
    cruce = _cruce(s, cuenta_id)
    if dia not in cruce.dias:
        raise DiaSinCruce()
    medido, base = cruce.dias[dia], _dia(cruce, dia)
    medicion_id = cruce.vigentes[dia]["id"]
    contenido, del_reconteo = s.execute(_CONTENIDO, {"medicion": medicion_id}).one()

    error = None
    if medido.resultado is Resultado.ERROR_PLATAFORMA or medido.error_desde is not None:
        corregido_en = correccion_vigente(medido.error_desde, cruce.corregidos.get(dia))
        error = ErrorPlataformaOut(corregido_en=corregido_en)
    sin_corregir = error is not None and error.corregido_en is None

    totales = {} if medido.resultado is Resultado.EN_ESPERA else contenido.get("totales", {})
    estado = contenido.get("reconteo")
    candados = {"cuenta": vigente.llave_cuenta(cuenta_id), "dia": vigente.llave_dia(cuenta_id, dia)}
    return DetalleDiaOut(
        **base.model_dump(),
        medicion_id=medicion_id,
        archivos=_archivos(s, contenido.get("archivos", [])),
        # En el orden de los conceptos: llegadas, entregas y pendientes.
        comparacion=[ComparacionOut(concepto=c, **totales[c]) for c in Concepto if c in totales],
        reconteo=None if estado is None else ReconteoDiaOut(estado=estado, diferencias=del_reconteo),
        faltan=contenido.get("cobertura", {}).get("faltan", []),
        midiendo=s.execute(_EN_COLA, candados).scalar_one(),
        error_plataforma=error,
        historial=_historial(s, cuenta_id, dia),
        acciones_permitidas=(
            [AccionDia.MARCAR_ERROR_CORREGIDO] if sin_corregir and "cruce.corregir_error" in permisos else []
        ),
    )


def _archivos(s: Session, usados: list[dict[str, Any]]) -> list[ArchivoDiaOut]:
    ids = [uuid.UUID(a["importacion_id"]) for a in usados]
    nombres = {str(f.id): f.nombre_archivo for f in s.execute(_NOMBRES_DE_ARCHIVO, {"ids": ids})}
    return [
        ArchivoDiaOut(
            importacion_id=a["importacion_id"],
            tipo=a["tipo"],
            nombre=nombres.get(a["importacion_id"]),
            cargado_en=a["cargado_en"],
        )
        for a in usados
    ]


def _historial(s: Session, cuenta_id: uuid.UUID, dia: date) -> list[EntradaHistorialOut]:
    filtros = {"cuenta": cuenta_id, "dia": dia}
    entradas: list[EntradaHistorialOut] = []
    anterior: str | None = None
    faltaba_reconteo = False
    for m in s.execute(_MEDICIONES_DEL_DIA, filtros):
        falta_reconteo = m.resultado == Resultado.EN_ESPERA and m.archivos_completos
        entradas.append(
            EntradaHistorialOut(
                tipo=TipoEntrada.MEDICION,
                hora=m.medido_en,
                resultado=m.resultado,
                resultado_anterior=anterior,
                motivo_medicion=m.motivo,
                falta_reconteo=falta_reconteo,
                faltaba_reconteo=faltaba_reconteo,
            )
        )
        anterior, faltaba_reconteo = m.resultado, falta_reconteo
    entradas += [
        EntradaHistorialOut(
            tipo=TipoEntrada.CAUSA_ANOTADA,
            hora=c.hora,
            autor=c.autor,
            cantidad=c.cantidad,
            causa=CausaCruceOut(codigo=c.causa, nombre=c.nombre),
            nota=c.nota,
        )
        for c in s.execute(_CAUSAS_ANOTADAS, filtros)
    ]
    entradas += [
        EntradaHistorialOut(
            tipo=TipoEntrada.CAUSA_CORREGIDA,
            hora=c.hora,
            autor=c.autor,
            guia=c.guia,
            causa=CausaCruceOut(codigo=c.causa, nombre=c.nombre),
            causa_anterior=CausaCruceOut(codigo=c.antes, nombre=c.nombre_antes),
            nota=c.motivo_correccion,
        )
        for c in s.execute(_CAUSAS_CORREGIDAS, filtros)
    ]
    entradas += [
        EntradaHistorialOut(tipo=TipoEntrada.ERROR_CORREGIDO, hora=e.hora, autor=e.autor, nota=e.nota)
        for e in s.execute(_ERRORES_CORREGIDOS_DEL_DIA, filtros)
    ]
    return sorted(entradas, key=lambda e: e.hora, reverse=True)


def listar_diferencias(
    s: Session,
    cuenta_id: uuid.UUID,
    dia: date,
    *,
    situacion: SituacionCruce | None,
    causa: FiltroCausa | None,
    posicion: int,
    limite: int,
    permisos: Collection[str],
) -> PaginaDiferencias:
    """Las de la medición vigente. 404 CRUCE_DIA_NO_ENCONTRADO."""
    medicion_id = vigente.medicion(s, cuenta_id, dia)
    if medicion_id is None:
        raise DiaSinCruce()
    base = {"cuenta": cuenta_id, "medicion": medicion_id}
    filtros = {**base, "situacion": situacion, "causa": causa}
    total, sin_causa = s.execute(_TOTAL_DIFERENCIAS, filtros).one()
    filas = s.execute(_DIFERENCIAS, {**filtros, "posicion": posicion, "limite": limite}).mappings()
    return PaginaDiferencias(
        medicion_id=medicion_id,
        total=total,
        sin_causa=sin_causa,
        posicion=posicion,
        limite=limite,
        situaciones=list(s.execute(_SITUACIONES, base).scalars()),
        acciones_permitidas=(
            [AccionLote.ANOTAR_CAUSAS] if sin_causa > 1 and "cruce.anotar" in permisos else []
        ),
        items=[_diferencia(f, permisos) for f in filas],
    )


def _diferencia(f: RowMapping, permisos: Collection[str]) -> DiferenciaOut:
    causa = None
    if f["causa"] is not None:
        causa = CausaAnotadaOut(
            id=f["causa_id"],
            codigo=f["causa"],
            nombre=f["nombre"],
            nota=f["nota"],
            autor=f["autor"],
            registrada_en=f["registrado_en"],
        )
    acciones = []
    if "cruce.anotar" in permisos:
        if causa is None:
            acciones = [AccionDiferencia.ANOTAR_CAUSA]
        # Sacar una causa de ERROR_PLATAFORMA es solo del superadministrador (ADR-038 §6).
        elif causa.codigo != CAUSA_ERROR_PLATAFORMA or "cruce.corregir_error" in permisos:
            acciones = [AccionDiferencia.CORREGIR_CAUSA]
    return DiferenciaOut.model_validate(
        {
            "guia": f["guia"],
            "envio_id": f["envio_id"],
            "concepto": f["concepto"],
            "situacion": f["situacion"],
            "archivo": f["valor_archivo"] or [],
            "plataforma": f["valor_plataforma"] or [],
            "causa": causa,
            "acciones_permitidas": acciones,
        }
    )


def listar_causas(s: Session) -> list[CausaCruceOut]:
    """Las causas activas, en su orden (regla 8)."""
    return [CausaCruceOut.model_validate(dict(f)) for f in s.execute(_CAUSAS).mappings()]
