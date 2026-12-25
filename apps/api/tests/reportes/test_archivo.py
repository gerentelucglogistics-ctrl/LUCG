"""El Excel del reporte diario se guarda una vez (4.2, T-4.2-32, ADR-036 §6).

Todo corre en la transacción de `sesion_lucg`, con `storage_falso`; los `commit` de `procesar_reporte` solo
liberan savepoints.
"""

import hashlib
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core import storage
from app.modules.reportes import archivo
from app.modules.reportes.errores import IntegridadReporte
from tests.conftest import StorageFalso
from tests.envios.conftest import Actores
from tests.reportes.conftest import DIA, ahora_de
from tests.reportes.test_calculo_diario import crear, hora
from tests.reportes.test_diario import emitir_dia, fila

_NOTIFICAR = text(
    "insert into app.notificaciones (cuenta_id, reporte_diario_id, estado, destinatarios)"
    " values (:c, :r, 'PENDIENTE', array['a@x.test']) returning id"
)
_PENDIENTES = text(
    "select id from app.notificaciones where reporte_diario_id = :r and estado = 'PENDIENTE'"
    " order by creado_en, id"
)


@pytest.fixture
def reporte(sesion_lucg: Session, actores: Actores, cuenta_con_reporte: uuid.UUID) -> uuid.UUID:
    """Reporte de `DIA` con un envío recibido y sin Excel."""
    crear(sesion_lucg, actores, cuenta_con_reporte, hora(0, 8)).recibir(hora(0, 9))
    return emitir_dia(sesion_lucg, cuenta_con_reporte).reporte_id


def pendientes(s: Session, reporte_id: uuid.UUID) -> list[uuid.UUID]:
    return list(s.execute(_PENDIENTES, {"r": reporte_id}).scalars())


def guardado(s: Session, storage_falso: StorageFalso, reporte_id: uuid.UUID) -> bytes:
    """Los bytes a los que apunta la fila; comprueba que su sha256 es el guardado."""
    f: RowMapping = fila(s, reporte_id)
    datos = storage_falso["reportes", f["xlsx_ruta"]]
    assert hashlib.sha256(datos).hexdigest() == f["xlsx_sha256"]
    return datos


def test_sube_el_excel_fija_ruta_y_sha_y_da_las_pendientes(
    sesion_lucg: Session, reporte: uuid.UUID, cuenta_con_reporte: uuid.UUID, storage_falso: StorageFalso
) -> None:
    s = sesion_lucg
    nid = s.execute(_NOTIFICAR, {"c": cuenta_con_reporte, "r": reporte}).scalar_one()

    ids = archivo.procesar_reporte(s, reporte)

    assert nid in ids and ids == pendientes(s, reporte)
    f = fila(s, reporte)
    # Solo ids y huella: ni el nombre de la cuenta ni guías.
    assert f["xlsx_ruta"] == f"diarios/{cuenta_con_reporte}/{reporte}/{f['xlsx_sha256']}.xlsx"
    assert list(storage_falso) == [("reportes", f["xlsx_ruta"])]
    assert guardado(s, storage_falso, reporte).startswith(b"PK")


def test_la_segunda_corrida_no_genera_ni_sube_otro(
    sesion_lucg: Session,
    reporte: uuid.UUID,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    s.execute(_NOTIFICAR, {"c": cuenta_con_reporte, "r": reporte})
    primeras = archivo.procesar_reporte(s, reporte)
    antes = dict(fila(s, reporte)), dict(storage_falso)

    def prohibido(*args: object) -> bytes:
        raise AssertionError("no se vuelve a generar ni a subir")

    monkeypatch.setattr(archivo, "exportar_diario", prohibido)
    monkeypatch.setattr(storage, "subir", prohibido)

    assert archivo.procesar_reporte(s, reporte) == primeras
    assert (dict(fila(s, reporte)), dict(storage_falso)) == antes


def test_dos_corridas_cruzadas_dejan_la_fila_con_el_archivo_de_su_sha(
    sesion_lucg: Session, reporte: uuid.UUID, storage_falso: StorageFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sesion_lucg
    generados: list[bytes] = []
    exportar, subir = archivo.exportar_diario, storage.subir

    def distinto(contenido: dict[str, object]) -> bytes:
        generados.append(exportar(contenido) + str(len(generados)).encode())
        return generados[-1]

    def cruzada(bucket: str, ruta: str, datos: bytes, mime: str) -> None:
        # La primera corrida se queda a medias y otra la termina entera.
        if len(generados) == 1:
            archivo.procesar_reporte(s, reporte)
        subir(bucket, ruta, datos, mime)

    monkeypatch.setattr(archivo, "exportar_diario", distinto)
    monkeypatch.setattr(storage, "subir", cruzada)

    archivo.procesar_reporte(s, reporte)

    assert len(generados) == 2 and len(storage_falso) == 2
    assert guardado(s, storage_falso, reporte) == generados[1]


def test_contenido_que_no_coincide_con_su_huella_no_sube_nada(
    sesion_lucg: Session, reporte: uuid.UUID, storage_falso: StorageFalso
) -> None:
    s = sesion_lucg
    alterado = s.execute(
        text(
            "insert into app.reportes_diarios (cuenta_id, dia, contenido, huella, totales, con_contenido,"
            " datos_hasta, datos_incompletos) select cuenta_id, dia + 1, contenido, repeat('0', 64), totales,"
            " con_contenido, datos_hasta, datos_incompletos from app.reportes_diarios where id = :r"
            " returning id"
        ),
        {"r": reporte},
    ).scalar_one()

    with pytest.raises(IntegridadReporte) as e:
        archivo.procesar_reporte(s, alterado)

    assert e.value.codigo == "INTEGRIDAD_REPORTE"
    assert not storage_falso and fila(s, alterado)["xlsx_ruta"] is None


@pytest.mark.parametrize("causa", ["sin_contenido", "inexistente"])
def test_sin_contenido_o_inexistente_no_hace_nada(
    sesion_lucg: Session, cuenta_con_reporte: uuid.UUID, storage_falso: StorageFalso, causa: str
) -> None:
    reporte_id = uuid.uuid4()
    if causa == "sin_contenido":
        reporte_id = emitir_dia(sesion_lucg, cuenta_con_reporte).reporte_id

    assert archivo.procesar_reporte(sesion_lucg, reporte_id) == []
    assert not storage_falso


def test_storage_caido_propaga_y_deja_la_fila_sin_ruta(
    sesion_lucg: Session, reporte: uuid.UUID, storage_falso: StorageFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    def caido(*args: object) -> None:
        raise storage.StorageNoDisponible()

    monkeypatch.setattr(storage, "subir", caido)

    with pytest.raises(storage.StorageNoDisponible):
        archivo.procesar_reporte(sesion_lucg, reporte)

    f = fila(sesion_lucg, reporte)
    assert (f["xlsx_ruta"], f["xlsx_sha256"]) == (None, None)


def test_reportes_sin_excel_da_los_de_mas_de_diez_minutos_con_contenido(
    sesion_lucg: Session,
    reporte: uuid.UUID,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
) -> None:
    s = sesion_lucg
    vacio = emitir_dia(s, cuenta_con_reporte, -1).reporte_id

    def vistos(minutos: int) -> set[uuid.UUID]:
        ahora = ahora_de(DIA) + timedelta(minutes=minutos)
        return {reporte, vacio} & set(archivo.reportes_sin_excel(s, ahora=ahora))

    assert vistos(10) == set()
    assert vistos(11) == {reporte}

    archivo.procesar_reporte(s, reporte)

    assert vistos(11) == set()
