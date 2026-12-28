"""Medición de un día del cruce (ADR-038 §4): junta las fuentes, la comparación y el reconteo.

Trabaja en la transacción de quien llama, con el contexto RLS ya fijado, y no confirma: las tres fuentes se
leen con una sola foto si quien llama abre `diario.sesion_de_foto`. Las tablas `cruce_*` son de solo
inserción, así que cada medición sale completa.
"""

import json
import uuid
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import asdict
from datetime import date, datetime, time, timedelta
from itertools import batched
from typing import Any, Final

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.cruce import fuentes, vigente
from app.modules.cruce.avance import (
    CAUSA_ERROR_PLATAFORMA,
    DiaCruce,
    Llave,
    avance,
    resultado_del_dia,
)
from app.modules.cruce.comparacion import Comparacion, EstadoCobertura, comparar
from app.modules.cruce.reconteo_dia import EstadoReconteo, ReconteoDia, recontar_dia
from app.modules.cruce.tipos import (
    Concepto,
    Diferencia,
    Medicion,
    Resultado,
    SituacionCruce,
    TipoArchivoCruce,
    Valores,
    dia_de_ilegibles,
)
from app.modules.envios.plazos import BOGOTA
from app.modules.recepcion.contenido import huella

#: Cuántos días atrás desde hoy se recuentan los anteriores al inicio registrado (ADR-038, «Volumen medido»).
#: Con 2.000 guías al día, recontar un día de la carga inicial cuesta cerca de un minuto: con 35 la carga no
#: cabría en 20 minutos. Siete cubren una semana de registros tardíos.
DIAS_RECONTEO: Final = 7

_VALORES = ("valor_archivo", "valor_plataforma", "valor_propio")

_ULTIMA = text(
    "select numero, huella from app.cruce_mediciones where cuenta_id = :cuenta and dia = :dia"
    " order by numero desc limit 1"
)
# En `REPEATABLE READ` la foto es anterior al candado: si otra medición del día se confirmó entretanto, este
# insert falla por serialización (pasajero) y el reintento ya la ve.
_INSERTAR_MEDICION = text(
    "insert into app.cruce_mediciones (cuenta_id, dia, numero, huella, motivo, resultado, contenido,"
    " diferencias) values (:cuenta, :dia, :numero, :huella, :motivo, :resultado, cast(:contenido as jsonb),"
    " :diferencias) on conflict (cuenta_id, dia, numero) do nothing returning id"
)
_INSERTAR_DIFERENCIA = text(
    "insert into app.cruce_diferencias (cuenta_id, medicion_id, dia, guia, concepto, situacion, envio_id,"
    " valor_archivo, valor_plataforma, valor_propio) values (:cuenta, :medicion, :dia, :guia, :concepto,"
    " :situacion, :envio_id, cast(:valor_archivo as jsonb), cast(:valor_plataforma as jsonb),"
    " cast(:valor_propio as jsonb))"
)
_ARCHIVOS_LEIDOS = text(
    "select id, importacion_id, tipo, sha256, cargado_en, primer_dia, ultimo_dia,"
    " jsonb_array_length(ilegibles) > 0 as con_ilegibles from app.cruce_archivos"
    " where cuenta_id = :cuenta and error is null order by cargado_en, leido_en"
)
# Nombrar los tipos deja usar el índice de `cruce_hechos` por día.
_CON_HECHOS_DEL_DIA = text(
    "select distinct archivo_id from app.cruce_hechos where cuenta_id = :cuenta"
    " and tipo in ('LLEGADA', 'ENTREGAS') and dia = :dia"
)
# La versión vigente de cada causa: la que ninguna otra reemplaza (ADR-038 §6). `causa_desde` es cuándo se
# anotó esa causa: cambiar solo la nota es otra versión, pero no otro error.
_CAUSAS_VIGENTES = text(
    "with recursive vigentes as (select c.* from app.cruce_causas c"
    " where c.cuenta_id = :cuenta and c.dia between :desde and :hasta"
    " and not exists (select 1 from app.cruce_causas r where r.reemplaza_id = c.id)),"
    " versiones as (select id as vigente, causa, reemplaza_id, registrado_en from vigentes"
    " union all select v.vigente, a.causa, a.reemplaza_id, a.registrado_en from versiones v"
    " join app.cruce_causas a on a.id = v.reemplaza_id and a.causa = v.causa),"
    " desde as (select vigente, min(registrado_en) as causa_desde from versiones group by vigente)"
    " select dia, guia, concepto, situacion, causa, causa_desde from vigentes join desde on vigente = id"
)
_LOGRADO = text("select exists (select 1 from app.cruce_logros where cuenta_id = :cuenta)")
_ULTIMAS_DESDE = text(
    "select distinct on (dia) id, dia, resultado,"
    " coalesce((contenido ->> 'hubo_operacion')::boolean, false) as hubo_operacion"
    " from app.cruce_mediciones where cuenta_id = :cuenta and dia between :desde and :hasta"
    " order by dia, numero desc"
)
_LLAVES_DE_MEDICIONES = text(
    "select medicion_id, guia, concepto, situacion from app.cruce_diferencias"
    " where cuenta_id = :cuenta and medicion_id = any(:mediciones)"
)
# Desde el inicio un reconteo pendiente deja el día en espera, y antes puede dejar de hacerlo: en los dos
# casos hay que volver a medir.
_POR_RECONTAR = text(
    "select dia, resultado from (select distinct on (dia) dia, resultado, contenido"
    " from app.cruce_mediciones where cuenta_id = :cuenta order by dia, numero desc) m"
    " where contenido ->> 'reconteo' = 'PENDIENTE'"
    " and (dia >= :inicio or (contenido ->> 'en_espera')::boolean) order by dia"
)
_POR_MEDIR = text(
    "select exists (select 1 from public.procrastinate_jobs where lock = :cuenta"
    " and task_name = 'medir_cruce'"
    " and status = any(cast(:estados as public.procrastinate_job_status[]))"
    " and cast(args ->> 'dia' as date) >= :inicio)"
)
_GUARDAR_LOGRO = text(
    "insert into app.cruce_logros (cuenta_id, completado_el, inicio) values (:cuenta, :completado, :inicio)"
    " on conflict (cuenta_id) do nothing"
)


def medir_dia(s: Session, cuenta_id: uuid.UUID, dia: date, *, motivo: str) -> bool:
    """Compara el día y guarda una medición nueva solo si cambió (ADR-015). True si la guardó.

    Hoy y los días futuros no se miden. La primera medición de un día lleva el motivo PRIMERA. Un día sin
    cubrir queda EN_ESPERA y sin diferencias. El logro lo guarda después `guardar_logro`, en otra transacción.
    """
    hoy = vigente.hoy(s)
    if dia >= hoy:
        return False
    vigente.bloquear(s, vigente.llave_dia(cuenta_id, dia))
    medicion = _medir(s, cuenta_id, dia, hoy)
    diferencias = [asdict(d) for d in medicion.diferencias]
    nueva = huella({"contenido": medicion.contenido, "diferencias": diferencias})
    ultima = s.execute(_ULTIMA, {"cuenta": cuenta_id, "dia": dia}).one_or_none()
    if ultima is not None and ultima.huella == nueva:
        return False
    id_ = s.execute(
        _INSERTAR_MEDICION,
        {
            "cuenta": cuenta_id,
            "dia": dia,
            "numero": 1 if ultima is None else ultima.numero + 1,
            "huella": nueva,
            "motivo": "PRIMERA" if ultima is None else motivo,
            "resultado": medicion.resultado,
            "contenido": json.dumps(medicion.contenido),
            "diferencias": len(diferencias),
        },
    ).scalar_one_or_none()
    if id_ is None:
        return False
    for lote in batched(diferencias, 1000):
        s.execute(
            _INSERTAR_DIFERENCIA,
            [
                {
                    **d,
                    "cuenta": cuenta_id,
                    "medicion": id_,
                    "dia": dia,
                    # Sin valor es NULL de SQL: la 0032 rechaza el `null` de JSON.
                    **{k: None if d[k] is None else json.dumps(d[k]) for k in _VALORES},
                }
                for d in lote
            ],
        )
    return True


def _medir(s: Session, cuenta_id: uuid.UUID, dia: date, hoy: date) -> Medicion:
    eventos = fuentes.eventos_del_dia(s, cuenta_id, dia)
    comparacion = comparar(
        dia,
        fuentes.archivos_del_dia(s, cuenta_id, dia),
        fuentes.plataforma(s, cuenta_id, dia, eventos),
        fuentes.propios(s, cuenta_id, dia, eventos),
    )
    inicio = vigente.inicio(s, cuenta_id)
    cubierto = comparacion.cobertura.estado is EstadoCobertura.CUBIERTO
    desde_el_inicio = inicio is not None and dia >= inicio
    reconteo: ReconteoDia | None = None
    if cubierto:
        reconteo = ReconteoDia(EstadoReconteo.PENDIENTE)
        if desde_el_inicio or dia >= hoy - timedelta(days=DIAS_RECONTEO):
            reconteo = recontar_dia(s, cuenta_id, dia)
    pendiente = reconteo is not None and reconteo.estado is EstadoReconteo.PENDIENTE
    en_espera = not cubierto or (pendiente and desde_el_inicio)

    del_reconteo = [] if reconteo is None else _del_reconteo(s, cuenta_id, reconteo)
    diferencias = agrupar([*comparacion.diferencias, *del_reconteo])
    resultado = resultado_del_dia(
        en_espera=en_espera,
        hubo_operacion=comparacion.hubo_operacion,
        diferencias=[(d.guia, d.concepto, d.situacion) for d in diferencias],
        causas={llave: causa for _, llave, causa, _ in _causas(s, cuenta_id, dia, dia)},
    )
    contenido = _contenido(s, cuenta_id, dia, comparacion, reconteo, en_espera=en_espera)
    return Medicion(resultado, tuple(diferencias), contenido)


def _del_reconteo(s: Session, cuenta_id: uuid.UUID, reconteo: ReconteoDia) -> list[Diferencia]:
    guia_de = fuentes.guias_de(s, cuenta_id, list({d.envio_id for d in reconteo.diferencias}))
    return [
        Diferencia(
            guia_de.get(d.envio_id, d.guia_lucg),
            Concepto.RECONTEO,
            SituacionCruce.RECONTEO_NO_COINCIDE,
            d.envio_id,
            None,
            [{"total": d.total, "situacion": d.situacion}],
            None,
        )
        for d in reconteo.diferencias
    ]


def agrupar(diferencias: Iterable[Diferencia]) -> list[Diferencia]:
    """Una por (guía, concepto, situación), ordenadas así, con las listas `valor_*` unidas sin descartar
    ningún valor. Barajar la entrada no cambia la salida."""
    grupos: defaultdict[tuple[str, str, str], list[Diferencia]] = defaultdict(list)
    for d in diferencias:
        grupos[d.guia, d.concepto, d.situacion].append(d)
    salida = []
    for _, grupo in sorted(grupos.items()):
        primera = grupo[0]
        salida.append(
            Diferencia(
                primera.guia,
                primera.concepto,
                primera.situacion,
                min((d.envio_id for d in grupo if d.envio_id is not None), default=None),
                _unir([d.valor_archivo for d in grupo]),
                _unir([d.valor_plataforma for d in grupo]),
                _unir([d.valor_propio for d in grupo]),
            )
        )
    return salida


def _unir(listas: Sequence[Valores]) -> Valores:
    if all(v is None for v in listas):
        return None

    def orden(valor: dict[str, Any]) -> tuple[str, int, str]:
        # Las filas de un archivo, por número y no como texto (la 9 antes que la 10).
        return str(valor.get("archivo", "")), valor.get("fila", 0), json.dumps(valor, sort_keys=True)

    return sorted((valor for lista in listas if lista for valor in lista), key=orden)


def _contenido(
    s: Session,
    cuenta_id: uuid.UUID,
    dia: date,
    comparacion: Comparacion,
    reconteo: ReconteoDia | None,
    *,
    en_espera: bool,
) -> dict[str, Any]:
    """Lo que la medición guarda además de sus diferencias. Nada depende del momento en que se mide."""
    return {
        "dia": dia.isoformat(),
        "totales": {concepto: asdict(total) for concepto, total in comparacion.totales.items()},
        "cobertura": {
            "estado": comparacion.cobertura.estado,
            "faltan": list(comparacion.cobertura.faltan),
        },
        "archivos": _archivos_usados(s, cuenta_id, dia),
        "entregas_sin_hoja": comparacion.entregas_sin_hoja,
        "hubo_operacion": comparacion.hubo_operacion,
        # None: con la cobertura incompleta no se recuenta.
        "reconteo": None if reconteo is None else reconteo.estado,
        "en_espera": en_espera,
    }


def _archivos_usados(s: Session, cuenta_id: uuid.UUID, dia: date) -> list[dict[str, str]]:
    """Los originales de los que sale algo de `dia`: los que trajeron primero algún hecho suyo, los que tienen
    filas ilegibles que caen ese día y, por tipo, el primero que lo cubre.

    No entran los demás: cada archivo acumulado que se carga después abarca los días viejos, y con todos en la
    lista cada carga repetiría la medición de cada día.
    """
    cuenta = {"cuenta": cuenta_id, "dia": dia}
    leidos = s.execute(_ARCHIVOS_LEIDOS, cuenta).all()
    usados = set(s.execute(_CON_HECHOS_DEL_DIA, cuenta).scalars())
    usados |= {
        a.id for a in leidos if a.con_ilegibles and dia_de_ilegibles(a.ultimo_dia, a.cargado_en) == dia
    }
    cierre = datetime.combine(dia + timedelta(days=1), time.min, BOGOTA)
    for tipo in TipoArchivoCruce:
        llegan = [
            a
            for a in leidos
            if a.tipo == tipo and a.cargado_en >= cierre and a.ultimo_dia and a.ultimo_dia >= dia
        ]
        abarcan = [a for a in llegan if a.primer_dia <= dia]
        usados |= {a.id for a in (abarcan or llegan)[:1]}
    return [
        {
            "importacion_id": str(a.importacion_id),
            "tipo": a.tipo,
            "sha256": a.sha256,
            "cargado_en": a.cargado_en.astimezone(BOGOTA).isoformat(),
        }
        for a in leidos
        if a.id in usados
    ]


def _causas(
    s: Session, cuenta_id: uuid.UUID, desde: date, hasta: date
) -> list[tuple[date, Llave, str, datetime]]:
    filtros = {"cuenta": cuenta_id, "desde": desde, "hasta": hasta}
    return [
        (f.dia, (f.guia, f.concepto, f.situacion), f.causa, f.causa_desde)
        for f in s.execute(_CAUSAS_VIGENTES, filtros)
    ]


# --- los días seguidos ----------------------------------------------------------------------------------


def dias_para_avance(s: Session, cuenta_id: uuid.UUID, desde: date, hasta: date) -> list[DiaCruce]:
    """La medición vigente de cada día entre `desde` y `hasta`, vista con las causas vigentes.

    El error de un día sale de **todas** sus causas cuya última versión es ERROR_PLATAFORMA, esté o no la
    diferencia en la medición vigente (ADR-038 §6): arreglar el fallo no borra el reinicio.
    """
    filtros = {"cuenta": cuenta_id, "desde": desde, "hasta": hasta}
    medidos = s.execute(_ULTIMAS_DESDE, filtros).all()
    llaves: defaultdict[uuid.UUID, list[Llave]] = defaultdict(list)
    ids = [m.id for m in medidos]
    for f in s.execute(_LLAVES_DE_MEDICIONES, {"cuenta": cuenta_id, "mediciones": ids}):
        llaves[f.medicion_id].append((f.guia, f.concepto, f.situacion))
    causas: defaultdict[date, dict[Llave, str]] = defaultdict(dict)
    error_desde: dict[date, datetime] = {}
    for dia, llave, causa, causa_desde in _causas(s, cuenta_id, desde, hasta):
        causas[dia][llave] = causa
        if causa == CAUSA_ERROR_PLATAFORMA:
            error_desde[dia] = max(causa_desde, error_desde.get(dia, causa_desde))
    return [
        DiaCruce(
            m.dia,
            resultado_del_dia(
                en_espera=m.resultado == Resultado.EN_ESPERA,
                hubo_operacion=m.hubo_operacion,
                diferencias=llaves[m.id],
                causas=causas[m.dia],
            ),
            m.hubo_operacion,
            _sin_causa(llaves[m.id], causas[m.dia]),
            error_desde.get(m.dia),
            m.id,
        )
        for m in medidos
    ]


def _sin_causa(llaves: Collection[Llave], causas: dict[Llave, str]) -> int:
    return sum(llave not in causas for llave in llaves)


def por_recontar(s: Session, cuenta_id: uuid.UUID) -> list[tuple[date, str]]:
    """(día, resultado) de los días con reconteo pendiente que el inicio vigente obliga a volver a medir."""
    inicio = vigente.inicio(s, cuenta_id)
    if inicio is None:
        return []
    filas = s.execute(_POR_RECONTAR, {"cuenta": cuenta_id, "inicio": inicio})
    return [(f.dia, f.resultado) for f in filas]


def guardar_logro(s: Session, cuenta_id: uuid.UUID, *, midiendo: bool = False) -> None:
    """`registrar_logro` hasta ayer, con el candado de la cuenta, que comparten las escrituras.

    En `READ COMMITTED` y nunca dentro de la foto con la que se mide: tarda, y un error anotado entretanto no
    se vería. El logro no se retira. `midiendo`: quien llama es el trabajo que mide.
    """
    vigente.bloquear(s, vigente.llave_cuenta(cuenta_id))
    registrar_logro(s, cuenta_id, vigente.hoy(s) - timedelta(days=1), midiendo=midiendo)


def registrar_logro(s: Session, cuenta_id: uuid.UUID, hasta: date, *, midiendo: bool = False) -> None:
    """Guarda cuándo se completaron los diez días seguidos, si ya pasó y no estaba guardado. No se retira
    (ADR-038 §7).

    Por eso no se guarda mientras un día desde el inicio se vea comparado con el reconteo pendiente o esté
    en la cola o midiéndose: lo guardará su nueva medición.
    """
    inicio = vigente.inicio(s, cuenta_id)
    if inicio is None or s.execute(_LOGRADO, {"cuenta": cuenta_id}).scalar_one():
        return
    if any(resultado != Resultado.EN_ESPERA for _, resultado in por_recontar(s, cuenta_id)):
        return
    # De cada cuenta se mide un día a la vez: si quien pregunta es ese trabajo, el que está en curso es él.
    estados = ["todo"] if midiendo else ["todo", "doing"]
    en_cola = {"cuenta": vigente.llave_cuenta(cuenta_id), "inicio": inicio, "estados": estados}
    if s.execute(_POR_MEDIR, en_cola).scalar_one():
        return
    corregidos = vigente.errores_corregidos(s, cuenta_id)
    primero = vigente.primer_inicio(s, cuenta_id) or inicio
    dias = dias_para_avance(s, cuenta_id, min(primero, inicio), hasta)
    completado = avance(dias, inicio, corregidos, hasta=hasta, primer_inicio=primero).completado_el
    if completado is not None:
        s.execute(_GUARDAR_LOGRO, {"cuenta": cuenta_id, "completado": completado, "inicio": inicio})
