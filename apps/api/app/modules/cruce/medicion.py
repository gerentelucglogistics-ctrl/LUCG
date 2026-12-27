"""Lectura de cada original y medición de un día del cruce (ADR-038 §1 y §4).

Las dos funciones trabajan en la transacción de quien llama, con el contexto RLS ya fijado, y no confirman.
Las tablas `cruce_*` son de solo inserción. Por ahora, solo ENTREGAS y archivos legibles.
"""

import hashlib
import json
import uuid
from collections.abc import Sequence
from dataclasses import asdict
from datetime import date, datetime, timedelta
from itertools import batched

import sentry_sdk
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import get_settings
from app.modules.cruce import lector
from app.modules.cruce.tipos import (
    ArchivoLeido,
    Concepto,
    Diferencia,
    Medicion,
    Resultado,
    Situacion,
    TipoArchivo,
)
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.pasos import (
    LOTE_HISTORIAS,
    HistoriaNoDerivable,
    Paso,
    facturable_por_fecha,
    leer_historias,
    pasos,
)
from app.modules.envios.plazos import BOGOTA
from app.modules.recepcion.contenido import huella
from app.modules.reportes import diario

#: Tipo de la referencia externa con la que un envío de aliado guarda su guía.
_REFERENCIA_GUIA = "guia_aliado"

# --- el original ----------------------------------------------------------------------------------------

_IMPORTACION = text(
    "select cuenta_id, tipo, sha256, ruta_storage, creado_en from app.importaciones where id = :i"
)
_YA_LEIDO = text(
    "select error, primer_dia, ultimo_dia from app.cruce_archivos where importacion_id = :i"
    " order by intento desc limit 1"
)
_INSERTAR_ARCHIVO = text(
    "insert into app.cruce_archivos (cuenta_id, importacion_id, tipo, sha256, cargado_en, filas, ilegibles,"
    " primer_dia, ultimo_dia, error) values (:cuenta, :importacion, :tipo, :sha256, :cargado_en, :filas,"
    " cast(:ilegibles as jsonb), :primer_dia, :ultimo_dia, :error) on conflict do nothing returning id"
)
_INSERTAR_HECHO = text(
    "insert into app.cruce_hechos (cuenta_id, archivo_id, tipo, guia, hora, dia)"
    " values (:cuenta, :archivo, :tipo, :guia, :hora, :dia) on conflict do nothing"
)
_DIAS_CON_HECHOS = text(
    "select distinct dia from app.cruce_hechos where cuenta_id = :cuenta and tipo = :tipo"
    " and dia between :primero and :ultimo order by dia"
)


def leer_archivo(s: Session, importacion_id: uuid.UUID) -> list[date]:
    """Relee el original de la importación y guarda lo que dice. Devuelve los días con hechos que toca.

    Un original que no coincide con su `sha256` queda con error y no aporta nada (T-4.4-07). Uno ya leído no
    se baja otra vez: se devuelven sus días, así un job repetido no pierde ninguno. Las llegadas todavía no
    se leen.
    """
    imp = s.execute(_IMPORTACION, {"i": importacion_id}).one_or_none()
    if imp is None or imp.tipo != TipoArchivo.ENTREGAS:
        return []
    previo = s.execute(_YA_LEIDO, {"i": importacion_id}).one_or_none()
    if previo is not None:
        if previo.error is not None or previo.primer_dia is None:
            return []
        rango = (previo.primer_dia, previo.ultimo_dia)
        return _dias_con_hechos(s, imp.cuenta_id, *rango)

    datos = storage.descargar(get_settings().storage_bucket_importaciones, imp.ruta_storage)
    fila = {
        "cuenta": imp.cuenta_id,
        "importacion": importacion_id,
        "tipo": imp.tipo,
        "sha256": imp.sha256,
        "cargado_en": imp.creado_en,
    }
    if hashlib.sha256(datos).hexdigest() != imp.sha256:
        vacia = {"filas": 0, "ilegibles": "[]", "primer_dia": None, "ultimo_dia": None}
        s.execute(_INSERTAR_ARCHIVO, {**fila, **vacia, "error": "SHA256_NO_COINCIDE"})
        sentry_sdk.capture_message("cruce: el original no coincide con su sha256", level="error")
        return []
    leido = lector.leer(datos)
    archivo = s.execute(
        _INSERTAR_ARCHIVO,
        {
            **fila,
            "filas": leido.filas,
            "ilegibles": json.dumps([asdict(i) for i in leido.ilegibles]),
            "primer_dia": leido.primer_dia,
            "ultimo_dia": leido.ultimo_dia,
            "error": None,
        },
    ).scalar_one_or_none()
    if archivo is None:  # otra ejecución lo guardó primero
        return []
    _guardar_hechos(s, imp.cuenta_id, archivo, leido)
    # También los días cuyos hechos ya estaban: la plataforma pudo cambiar al importar de nuevo.
    return sorted({h.dia for h in leido.hechos})


def _guardar_hechos(s: Session, cuenta_id: uuid.UUID, archivo: uuid.UUID, leido: ArchivoLeido) -> None:
    for lote in batched(leido.hechos, 1000):
        s.execute(
            _INSERTAR_HECHO,
            [{"cuenta": cuenta_id, "archivo": archivo, **asdict(h)} for h in lote],
        )


def _dias_con_hechos(s: Session, cuenta_id: uuid.UUID, primero: date, ultimo: date) -> list[date]:
    filtros = {"cuenta": cuenta_id, "tipo": TipoArchivo.ENTREGAS, "primero": primero, "ultimo": ultimo}
    return list(s.execute(_DIAS_CON_HECHOS, filtros).scalars())


# --- la medición ----------------------------------------------------------------------------------------

_BLOQUEAR = text("select pg_advisory_xact_lock(hashtextextended(:llave, 0))")
# La entrega de una guía es la más temprana entre todos los archivos (ADR-038 §2).
_ENTREGADAS_SEGUN_ARCHIVOS = text(
    "select guia, min(hora) as hora from app.cruce_hechos where cuenta_id = :cuenta and tipo = 'ENTREGAS'"
    " and guia in (select guia from app.cruce_hechos where cuenta_id = :cuenta and tipo = 'ENTREGAS'"
    "  and dia = :dia)"
    " group by guia having (min(hora) at time zone 'America/Bogota')::date = :dia"
)
# Los envíos que pudieron quedar entregados ese día. `hora_servidor` solo recorta: nada se registra antes de
# ocurrir (con un día de margen).
_CON_ENTREGA_EL_DIA = text(
    "select distinct v.envio_id from app.eventos v where v.cuenta_id = :cuenta"
    " and v.tipo = any(cast(:tipos as app.tipo_evento[])) and v.hora_servidor >= :desde"
    " and (coalesce(app.hora_efectiva(v), v.hora_servidor) at time zone 'America/Bogota')::date = :dia"
)
_ENVIOS_DE_GUIAS = text(
    "select valor as guia, envio_id from app.referencias_externas"
    " where cuenta_id = :cuenta and tipo = :tipo and valor = any(:guias)"
)
_GUIAS_DE_ENVIOS = text(
    "select e.id, coalesce((select min(r.valor) from app.referencias_externas r"
    "   where r.envio_id = e.id and r.tipo = :tipo), e.guia_lucg) as guia"
    " from app.envios e where e.cuenta_id = :cuenta and e.id = any(:envios)"
)
_ULTIMA = text(
    "select numero, huella from app.cruce_mediciones where cuenta_id = :cuenta and dia = :dia"
    " order by numero desc limit 1"
)
_INSERTAR_MEDICION = text(
    "insert into app.cruce_mediciones (cuenta_id, dia, numero, huella, motivo, resultado, contenido,"
    " diferencias) values (:cuenta, :dia, :numero, :huella, :motivo, :resultado, cast(:contenido as jsonb),"
    " :diferencias) returning id"
)
_INSERTAR_DIFERENCIA = text(
    "insert into app.cruce_diferencias (cuenta_id, medicion_id, dia, guia, concepto, situacion, envio_id,"
    " valor_archivo, valor_plataforma, valor_propio) values (:cuenta, :medicion, :dia, :guia, :concepto,"
    " :situacion, :envio_id, cast(:valor_archivo as jsonb), cast(:valor_plataforma as jsonb),"
    " cast(:valor_propio as jsonb))"
)


def medir_dia(s: Session, cuenta_id: uuid.UUID, dia: date, *, motivo: str) -> bool:
    """Compara el día y guarda una medición nueva solo si cambió (ADR-015). True si la guardó.

    Hoy y los días futuros no se miden. La primera medición de un día lleva el motivo PRIMERA.
    """
    if dia >= diario.hora_de_la_base(s).astimezone(BOGOTA).date():
        return False
    s.execute(_BLOQUEAR, {"llave": f"cruce:{cuenta_id}:{dia.isoformat()}"})
    medicion = _comparar(s, cuenta_id, dia)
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
    ).scalar_one()
    if diferencias:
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
                for d in diferencias
            ],
        )
    return True


_VALORES = ("valor_archivo", "valor_plataforma", "valor_propio")


def _comparar(s: Session, cuenta_id: uuid.UUID, dia: date) -> Medicion:
    archivo = {
        f.guia: f.hora for f in s.execute(_ENTREGADAS_SEGUN_ARCHIVOS, {"cuenta": cuenta_id, "dia": dia})
    }
    filtros = {"cuenta": cuenta_id, "tipo": _REFERENCIA_GUIA, "guias": list(archivo)}
    envio_de = {f.guia: f.envio_id for f in s.execute(_ENVIOS_DE_GUIAS, filtros)}
    candidatos = s.execute(
        _CON_ENTREGA_EL_DIA,
        {
            "cuenta": cuenta_id,
            "tipos": [TipoEvento.IMILE_ENTREGA, TipoEvento.INTENTO_EXITOSO, TipoEvento.CORRECCION],
            "desde": datetime.combine(dia - timedelta(days=1), datetime.min.time(), BOGOTA),
            "dia": dia,
        },
    ).scalars()
    envios = list({*candidatos, *envio_de.values()})

    guia_de: dict[uuid.UUID, str] = {}
    entregados: dict[str, tuple[uuid.UUID, Paso]] = {}
    estado_de: dict[str, str] = {}
    sin_historia: dict[str, tuple[uuid.UUID, str]] = {}
    facturable = facturable_por_fecha(s, cuenta_id)
    for lote in batched(envios, LOTE_HISTORIAS):
        consulta = {"cuenta": cuenta_id, "tipo": _REFERENCIA_GUIA, "envios": list(lote)}
        guia_de.update((f.id, f.guia) for f in s.execute(_GUIAS_DE_ENVIOS, consulta))
        # La guía con la que el envío sale en los archivos manda sobre sus otras referencias.
        guia_de.update((envio, guia) for guia, envio in envio_de.items() if envio in guia_de)
        for historia in leer_historias(s, lote):
            guia = guia_de[historia.envio_id]
            try:
                todos = pasos(historia, facturable)
            except HistoriaNoDerivable as err:
                sin_historia[guia] = (historia.envio_id, err.tipo)
                continue
            if todos:
                estado_de[guia] = todos[-1].despues.estado or ""
            entrega = _entrega_vigente(todos)
            if entrega is not None and entrega.hecho_en.astimezone(BOGOTA).date() == dia:
                entregados[guia] = (historia.envio_id, entrega)

    diferencias: list[Diferencia] = []
    for guia in sorted({*archivo, *entregados, *sin_historia}):
        hora = archivo.get(guia)
        valor_archivo = None if hora is None else [{"hora": hora.astimezone(BOGOTA).isoformat()}]
        if guia in sin_historia:
            envio_id, tipo = sin_historia[guia]
            diferencias.append(
                _de_entregas(guia, Situacion.HISTORIA_ILEGIBLE, envio_id, valor_archivo, [{"error": tipo}])
            )
        elif guia not in entregados:
            existente = envio_de.get(guia)
            situacion = (
                Situacion.ARCHIVO_SIN_PLATAFORMA
                if existente is None
                else Situacion.IMILE_ENTREGADA_PLATAFORMA_NO
            )
            valor: list[dict[str, str | None]] | None = None
            if existente is not None:
                valor = [{"estado": estado_de.get(guia)}]
            diferencias.append(_de_entregas(guia, situacion, existente, valor_archivo, valor))
        elif guia not in archivo:
            diferencias.append(_solo_en_la_plataforma(guia, *entregados[guia]))
    contenido = {
        "dia": dia.isoformat(),
        "entregas": {"archivo": len(archivo), "plataforma": len(entregados)},
    }
    resultado = Resultado.POR_EXPLICAR if diferencias else Resultado.SIN_DIFERENCIAS
    return Medicion(resultado, tuple(diferencias), contenido)


def _entrega_vigente(todos: Sequence[Paso]) -> Paso | None:
    """El paso que dejó el envío ENTREGADO. Una CORRECCION que lo saca de ahí deshace la entrega, se
    registre cuando se registre."""
    entrega: Paso | None = None
    for p in todos:
        antes, despues = p.antes.estado, p.despues.estado
        if p.conflicto:
            continue
        if despues == EstadoOperativo.ENTREGADO and antes != EstadoOperativo.ENTREGADO:
            entrega = p
        elif p.evento.tipo is TipoEvento.CORRECCION and despues != EstadoOperativo.ENTREGADO:
            entrega = None
    return entrega


def _de_entregas(
    guia: str,
    situacion: Situacion,
    envio_id: uuid.UUID | None,
    valor_archivo: list[dict[str, str]] | None,
    valor_plataforma: list[dict[str, str | None]] | None,
) -> Diferencia:
    return Diferencia(
        guia, Concepto.ENTREGAS, situacion, envio_id, valor_archivo, valor_plataforma, valor_propio=None
    )


def _solo_en_la_plataforma(guia: str, envio_id: uuid.UUID, entrega: Paso) -> Diferencia:
    """Entregada ese día en la plataforma y en ningún archivo: desde la app o por otra vía."""
    en_la_app = entrega.evento.tipo is TipoEvento.INTENTO_EXITOSO and entrega.evento.actor_tipo is (
        ActorTipo.USUARIO
    )
    situacion = Situacion.APP_SIN_ARCHIVO if en_la_app else Situacion.PLATAFORMA_SIN_ARCHIVO
    hora = entrega.hecho_en.astimezone(BOGOTA).isoformat()
    valor: list[dict[str, str | None]] = [{"estado": EstadoOperativo.ENTREGADO.value, "hora": hora}]
    return _de_entregas(guia, situacion, envio_id, None, valor)
