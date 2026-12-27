"""Lectura y guardado de cada original, una vez (ADR-038 §1 y §4).

Trabaja en la transacción de quien llama, con el contexto RLS ya fijado, y no confirma. `cruce_archivos` y
`cruce_hechos` son de solo inserción. El cruce nunca cambia la importación: un problema con el original
queda en `cruce_archivos.error` y ese archivo no cubre ningún día.
"""

import hashlib
import json
import uuid
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from itertools import batched
from typing import Any, Final

import sentry_sdk
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import get_settings
from app.modules.conectores.imile.errores import ImportacionNoEncontrada
from app.modules.cruce import lector
from app.modules.cruce.tipos import Hecho, TipoArchivoCruce, dia_de_ilegibles
from app.modules.envios.plazos import BOGOTA
from app.modules.reportes import diario

#: Veces que se busca un original que Storage no encuentra; quien vuelve a llamar es el barrido.
MAX_INTENTOS: Final = 5
_TERMINADAS = frozenset({"COMPLETADA", "COMPLETADA_CON_ERRORES", "FALLIDA"})
_NO_ENCONTRADO = "ORIGINAL_NO_ENCONTRADO"

_IMPORTACION = text(
    "select cuenta_id, tipo, estado, sha256, ruta_storage, creado_en from app.importaciones where id = :i"
)
_ULTIMO_INTENTO = text(
    "select intento, tipo, error, primer_dia, ultimo_dia, jsonb_array_length(ilegibles) > 0 as con_ilegibles"
    " from app.cruce_archivos where importacion_id = :i order by intento desc limit 1"
)
_INSERTAR_ARCHIVO = text(
    "insert into app.cruce_archivos (cuenta_id, importacion_id, intento, tipo, sha256, cargado_en, filas,"
    " ilegibles, primer_dia, ultimo_dia, error) values (:cuenta, :importacion, :intento, :tipo, :sha256,"
    " :cargado_en, :filas, cast(:ilegibles as jsonb), :primer_dia, :ultimo_dia, :error)"
    " on conflict do nothing returning id"
)
_INSERTAR_HECHO = text(
    "insert into app.cruce_hechos (cuenta_id, archivo_id, tipo, guia, hora, dia)"
    " values (:cuenta, :archivo, :tipo, :guia, :hora, :dia) on conflict do nothing"
)
_EN_ESPERA = text(
    "select dia from (select distinct on (dia) dia, resultado from app.cruce_mediciones"
    " where cuenta_id = :cuenta order by dia, numero desc) m where resultado = 'EN_ESPERA'"
)


@dataclass(frozen=True)
class Leido:
    """Lo que hay que volver a medir por un archivo: `dias` en orden y el tipo para el motivo."""

    cuenta_id: uuid.UUID
    dias: list[date]
    tipo: TipoArchivoCruce


def leer_archivo(s: Session, importacion_id: uuid.UUID) -> Leido:
    """Relee el original de una importación terminada, también FALLIDA, y guarda lo que dice.

    Uno ya leído, o con un error definitivo, no se baja otra vez; uno leído devuelve los mismos días, así un
    job repetido no pierde ninguno. Uno que no se encontró se busca de nuevo en cada llamado, hasta
    `MAX_INTENTOS`. Storage caído se propaga sin escribir nada.
    """
    imp = s.execute(_IMPORTACION, {"i": importacion_id}).one_or_none()
    if imp is None:
        raise ImportacionNoEncontrada()
    nada = Leido(imp.cuenta_id, [], TipoArchivoCruce(imp.tipo))
    if imp.estado not in _TERMINADAS:
        return nada
    previo = s.execute(_ULTIMO_INTENTO, {"i": importacion_id}).one_or_none()
    if previo is not None and previo.error != _NO_ENCONTRADO:
        if previo.error is not None:
            return nada
        dias = dias_afectados(
            s,
            imp.cuenta_id,
            primer_dia=previo.primer_dia,
            ultimo_dia=previo.ultimo_dia,
            con_ilegibles=previo.con_ilegibles,
            cargado_en=imp.creado_en,
        )
        return Leido(imp.cuenta_id, dias, TipoArchivoCruce(previo.tipo))
    intento = 1 if previo is None else previo.intento + 1
    if intento > MAX_INTENTOS:
        return nada

    fila: dict[str, Any] = {
        "cuenta": imp.cuenta_id,
        "importacion": importacion_id,
        "intento": intento,
        "tipo": imp.tipo,
        "sha256": imp.sha256,
        "cargado_en": imp.creado_en,
        "filas": 0,
        "ilegibles": "[]",
        "primer_dia": None,
        "ultimo_dia": None,
        "error": None,
    }

    def con_error(error: str) -> Leido:
        s.execute(_INSERTAR_ARCHIVO, {**fila, "error": error})
        sentry_sdk.capture_message(f"cruce: original sin leer ({error})", level="error")
        return nada

    try:
        datos = storage.descargar(get_settings().storage_bucket_importaciones, imp.ruta_storage)
    except storage.ObjetoNoEncontrado:
        return con_error(_NO_ENCONTRADO)
    if hashlib.sha256(datos).hexdigest() != imp.sha256:  # T-4.4-17: el original cambió
        return con_error("SHA256_NO_COINCIDE")
    try:
        leido = lector.leer(datos)
    except lector.DemasiadasFilas:
        return con_error("DEMASIADAS_FILAS")
    except lector.LibroIlegible:
        return con_error("LIBRO_ILEGIBLE")

    archivo = s.execute(
        _INSERTAR_ARCHIVO,
        {
            **fila,
            "tipo": leido.tipo,
            "filas": leido.filas,
            "ilegibles": json.dumps([asdict(i) for i in leido.ilegibles]),
            "primer_dia": leido.primer_dia,
            "ultimo_dia": leido.ultimo_dia,
        },
    ).scalar_one_or_none()
    if archivo is not None:  # si no, otra ejecución lo guardó primero
        _guardar_hechos(s, imp.cuenta_id, archivo, leido.hechos)
    dias = dias_afectados(
        s,
        imp.cuenta_id,
        primer_dia=leido.primer_dia,
        ultimo_dia=leido.ultimo_dia,
        con_ilegibles=bool(leido.ilegibles),
        cargado_en=imp.creado_en,
    )
    return Leido(imp.cuenta_id, dias, leido.tipo)


def dias_afectados(
    s: Session,
    cuenta_id: uuid.UUID,
    *,
    primer_dia: date | None,
    ultimo_dia: date | None,
    con_ilegibles: bool,
    cargado_en: datetime,
) -> list[date]:
    """Desde el menor entre el primer día del archivo y el día de sus filas ilegibles hasta ayer, más los
    días en espera de la cuenta.

    Va hasta ayer porque una llegada tardía cambia también los pendientes de los días siguientes, y porque
    importar de nuevo puede cambiar la plataforma sin agregar hechos. Medir un día sin cambios no agrega nada.
    De los días en espera entran solo ellos, no los que les siguen: uno que nunca se cubra no alarga cada
    carga.
    """
    dias = set(s.execute(_EN_ESPERA, {"cuenta": cuenta_id}).scalars())
    desde = [primer_dia, dia_de_ilegibles(ultimo_dia, cargado_en) if con_ilegibles else None]
    if primero := min((d for d in desde if d is not None), default=None):
        ayer = diario.hora_de_la_base(s).astimezone(BOGOTA).date() - timedelta(days=1)
        dias.update(primero + timedelta(days=k) for k in range((ayer - primero).days + 1))
    return sorted(dias)


def _guardar_hechos(s: Session, cuenta_id: uuid.UUID, archivo: uuid.UUID, hechos: tuple[Hecho, ...]) -> None:
    for lote in batched(hechos, 1000):
        s.execute(_INSERTAR_HECHO, [{"cuenta": cuenta_id, "archivo": archivo, **asdict(h)} for h in lote])
