"""Guardar cada original una vez (fase 4.4, ADR-038 §1 y §4)."""

import uuid
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import storage
from app.jobs import worker
from app.modules.conectores.imile.errores import ImportacionNoEncontrada, StorageNoDisponible
from app.modules.cruce import archivos, lector
from app.modules.cruce.tipos import TipoArchivoCruce
from app.modules.envios.plazos import BOGOTA
from app.modules.reportes import diario
from tests.conectores.imile.conftest import importar_bytes
from tests.conftest import StorageFalso
from tests.cruce import libros
from tests.cruce.conftest import DIAS, Cruzar, Importar, guia_unica, mediciones

DIA, OTRO_DIA = DIAS[0], DIAS[1]

_ARCHIVOS = text(
    "select intento, tipo, error, filas, jsonb_array_length(ilegibles), primer_dia, ultimo_dia"
    " from app.cruce_archivos where importacion_id = :i order by intento"
)
_HECHOS = text("select tipo, guia, dia from app.cruce_hechos where cuenta_id = :c order by dia, guia")


def archivos_de(s: Session, importacion: uuid.UUID) -> list[tuple[Any, ...]]:
    return [tuple(f) for f in s.execute(_ARCHIVOS, {"i": importacion})]


def hechos(s: Session, cuenta: uuid.UUID) -> list[tuple[Any, ...]]:
    return [tuple(f) for f in s.execute(_HECHOS, {"c": cuenta})]


def hasta_ayer(s: Session, desde: date) -> list[date]:
    ayer = diario.hora_de_la_base(s).astimezone(BOGOTA).date() - timedelta(days=1)
    return [desde + timedelta(days=k) for k in range((ayer - desde).days + 1)]


@pytest.fixture
def descargas(monkeypatch: pytest.MonkeyPatch, storage_falso: StorageFalso) -> list[str]:
    """Las rutas que se bajan de Storage."""
    bajadas: list[str] = []
    original = storage.descargar

    def _descargar(bucket: str, ruta: str) -> bytes:
        bajadas.append(ruta)
        return original(bucket, ruta)

    monkeypatch.setattr(storage, "descargar", _descargar)
    return bajadas


def test_dos_archivos_que_se_solapan_no_duplican_hechos(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, importar: Importar
) -> None:
    a, b, c = sorted(guia_unica() for _ in range(3))
    primera = importar(cuenta_imile, [(a, DIA), (b, DIA)])
    segunda = importar(cuenta_imile, [(b, DIA), (c, OTRO_DIA)])

    assert archivos.leer_archivo(sesion_lucg, primera.id).dias == hasta_ayer(sesion_lucg, DIA)
    # El segundo solo estrena un hecho, pero vuelve a medir desde el primer día que abarca.
    assert archivos.leer_archivo(sesion_lucg, segunda.id).dias == hasta_ayer(sesion_lucg, DIA)

    assert hechos(sesion_lucg, cuenta_imile) == [
        ("ENTREGAS", a, DIA),
        ("ENTREGAS", b, DIA),
        ("ENTREGAS", c, OTRO_DIA),
    ]


def test_una_llegada_deja_sus_hechos_y_encola_con_su_motivo(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    storage_falso: StorageFalso,
    cruzar: Cruzar,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    guia = guia_unica()
    imp = importar_bytes(sesion_lucg, cuenta_imile, libros.llegada([(guia, f"{DIA} 08:00:00")]))
    encoladas: list[tuple[uuid.UUID, date, str]] = []
    monkeypatch.setattr(worker, "encolar_medicion", lambda c, d, m: encoladas.append((c, d, m)))

    cruzar(imp.id)

    assert hechos(sesion_lucg, cuenta_imile) == [("LLEGADA", guia, DIA)]
    assert archivos_de(sesion_lucg, imp.id) == [(1, "LLEGADA", None, 1, 0, DIA, DIA)]
    assert encoladas == [(cuenta_imile, d, "ARCHIVO_LLEGADA") for d in hasta_ayer(sesion_lucg, DIA)]


def test_un_dia_sin_archivo_que_lo_cubra_queda_en_espera(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, importar: Importar, cruzar: Cruzar
) -> None:
    cruzar(importar(cuenta_imile, [(guia_unica(), DIA)]).id)

    # Falta el archivo de llegadas: cada día hasta ayer se mide y espera.
    assert mediciones(sesion_lucg, cuenta_imile) == [
        (d, 1, "EN_ESPERA", 0) for d in hasta_ayer(sesion_lucg, DIA)
    ]


def test_una_importacion_fallida_con_libro_legible_deja_sus_hechos(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, importar: Importar
) -> None:
    guia = guia_unica()
    imp = importar(cuenta_imile, [(guia, DIA)])
    sesion_lucg.execute(text("update app.importaciones set estado = 'FALLIDA' where id = :i"), {"i": imp.id})

    archivos.leer_archivo(sesion_lucg, imp.id)

    assert hechos(sesion_lucg, cuenta_imile) == [("ENTREGAS", guia, DIA)]


def test_una_importacion_sin_terminar_todavia_no_se_lee(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, importar: Importar, descargas: list[str]
) -> None:
    imp = importar(cuenta_imile, [(guia_unica(), DIA)])
    descargas.clear()
    sesion_lucg.execute(
        text("update app.importaciones set estado = 'PROCESANDO' where id = :i"), {"i": imp.id}
    )

    assert archivos.leer_archivo(sesion_lucg, imp.id).dias == []
    assert (descargas, archivos_de(sesion_lucg, imp.id)) == ([], [])


def test_una_importacion_que_no_existe(sesion_lucg: Session) -> None:
    with pytest.raises(ImportacionNoEncontrada):
        archivos.leer_archivo(sesion_lucg, uuid.uuid4())


def test_leer_dos_veces_no_baja_ni_inserta_la_segunda(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, importar: Importar, descargas: list[str]
) -> None:
    imp = importar(cuenta_imile, [(guia_unica(), DIA)])
    descargas.clear()
    primera = archivos.leer_archivo(sesion_lucg, imp.id)
    antes = (archivos_de(sesion_lucg, imp.id), hechos(sesion_lucg, cuenta_imile))

    assert archivos.leer_archivo(sesion_lucg, imp.id) == primera
    assert len(descargas) == 1
    assert (archivos_de(sesion_lucg, imp.id), hechos(sesion_lucg, cuenta_imile)) == antes
    assert (primera.cuenta_id, primera.tipo) == (cuenta_imile, TipoArchivoCruce.ENTREGAS)


def test_un_original_cambiado_queda_con_error_y_la_importacion_intacta(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    importar: Importar,
    storage_falso: StorageFalso,
    descargas: list[str],
) -> None:
    imp = importar(cuenta_imile, [(guia_unica(), DIA)])
    (ruta,) = list(storage_falso)
    storage_falso[ruta] += b"0"
    descargas.clear()
    fila = text("select * from app.importaciones where id = :i")
    antes = sesion_lucg.execute(fila, {"i": imp.id}).one()

    assert archivos.leer_archivo(sesion_lucg, imp.id).dias == []
    assert archivos.leer_archivo(sesion_lucg, imp.id).dias == []

    assert archivos_de(sesion_lucg, imp.id) == [(1, "ENTREGAS", "SHA256_NO_COINCIDE", 0, 0, None, None)]
    assert hechos(sesion_lucg, cuenta_imile) == []
    assert len(descargas) == 1
    assert sesion_lucg.execute(fila, {"i": imp.id}).one() == antes


@pytest.mark.parametrize(
    ("fallo", "error"),
    [(lector.LibroIlegible, "LIBRO_ILEGIBLE"), (lector.DemasiadasFilas, "DEMASIADAS_FILAS")],
)
def test_un_libro_que_no_se_puede_leer_queda_con_error(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    importar: Importar,
    descargas: list[str],
    monkeypatch: pytest.MonkeyPatch,
    fallo: type[ValueError],
    error: str,
) -> None:
    imp = importar(cuenta_imile, [(guia_unica(), DIA)])
    descargas.clear()

    def falla(_datos: bytes) -> None:
        raise fallo("x")

    monkeypatch.setattr(lector, "leer", falla)

    archivos.leer_archivo(sesion_lucg, imp.id)
    archivos.leer_archivo(sesion_lucg, imp.id)

    assert archivos_de(sesion_lucg, imp.id) == [(1, "ENTREGAS", error, 0, 0, None, None)]
    assert len(descargas) == 1


def test_con_storage_caido_se_propaga_y_no_se_escribe_nada(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    importar: Importar,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imp = importar(cuenta_imile, [(guia_unica(), DIA)])

    def caido(_bucket: str, _ruta: str) -> bytes:
        raise StorageNoDisponible()

    monkeypatch.setattr(storage, "descargar", caido)

    with pytest.raises(StorageNoDisponible) as err:
        archivos.leer_archivo(sesion_lucg, imp.id)

    assert worker.es_reintentable(err.value)
    assert archivos_de(sesion_lucg, imp.id) == []


def test_un_original_ausente_se_vuelve_a_buscar_y_el_intento_anterior_queda(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, importar: Importar, storage_falso: StorageFalso
) -> None:
    guia = guia_unica()
    imp = importar(cuenta_imile, [(guia, DIA)])
    (clave,) = list(storage_falso)
    datos = storage_falso.pop(clave)

    assert archivos.leer_archivo(sesion_lucg, imp.id).dias == []
    storage_falso[clave] = datos
    assert archivos.leer_archivo(sesion_lucg, imp.id).dias == hasta_ayer(sesion_lucg, DIA)
    # Leído el intento 2, ya no hay un tercero.
    archivos.leer_archivo(sesion_lucg, imp.id)

    assert archivos_de(sesion_lucg, imp.id) == [
        (1, "ENTREGAS", "ORIGINAL_NO_ENCONTRADO", 0, 0, None, None),
        (2, "ENTREGAS", None, 1, 0, DIA, DIA),
    ]
    assert hechos(sesion_lucg, cuenta_imile) == [("ENTREGAS", guia, DIA)]


def test_un_original_ausente_se_busca_hasta_cinco_veces(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    importar: Importar,
    storage_falso: StorageFalso,
    descargas: list[str],
) -> None:
    imp = importar(cuenta_imile, [(guia_unica(), DIA)])
    storage_falso.clear()
    descargas.clear()

    for _ in range(7):
        archivos.leer_archivo(sesion_lucg, imp.id)

    assert [a[0] for a in archivos_de(sesion_lucg, imp.id)] == [1, 2, 3, 4, 5]
    assert len(descargas) == 5


@pytest.mark.parametrize("cargado_hace", [3, 0])
def test_sin_ninguna_hora_legible_las_filas_quedan_en_el_dia_de_la_carga(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: StorageFalso, cargado_hace: int
) -> None:
    imp = importar_bytes(sesion_lucg, cuenta_imile, libros.entregas([(guia_unica(), "ayer por la tarde")]))
    carga = diario.hora_de_la_base(sesion_lucg).astimezone(BOGOTA) - timedelta(days=cargado_hace)
    sesion_lucg.execute(
        text("update app.importaciones set creado_en = :t where id = :i"), {"t": carga, "i": imp.id}
    )

    primera = archivos.leer_archivo(sesion_lucg, imp.id)
    repetida = archivos.leer_archivo(sesion_lucg, imp.id)

    assert archivos_de(sesion_lucg, imp.id) == [(1, "ENTREGAS", None, 1, 1, None, None)]
    # Cargado hoy, ese día lo mide el barrido después de medianoche.
    assert primera.dias == repetida.dias == hasta_ayer(sesion_lucg, carga.date())
    assert len(primera.dias) == cargado_hace


def test_los_dias_en_espera_entran_sin_arrastrar_los_que_les_siguen(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, importar: Importar
) -> None:
    insertar = text(
        "insert into app.cruce_mediciones (cuenta_id, dia, numero, huella, motivo, resultado, contenido,"
        " diferencias) values (:c, :d, :n, repeat('0', 64), 'MANUAL', :r, '{}', 0)"
    )
    espera, resuelto = DIA - timedelta(days=4), DIA - timedelta(days=9)
    for dia, numero, resultado in [
        (resuelto, 1, "EN_ESPERA"),
        (resuelto, 2, "SIN_DIFERENCIAS"),  # ya no está en espera
        (espera, 1, "EN_ESPERA"),
    ]:
        sesion_lucg.execute(insertar, {"c": cuenta_imile, "d": dia, "n": numero, "r": resultado})
    imp = importar(cuenta_imile, [(guia_unica(), DIA)])

    assert archivos.leer_archivo(sesion_lucg, imp.id).dias == [espera, *hasta_ayer(sesion_lucg, DIA)]


def test_un_archivo_que_solo_trae_hoy_no_tiene_dias_para_medir(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, importar: Importar
) -> None:
    ahora = diario.hora_de_la_base(sesion_lucg).astimezone(BOGOTA)

    assert (
        archivos.dias_afectados(
            sesion_lucg,
            cuenta_imile,
            primer_dia=ahora.date(),
            ultimo_dia=ahora.date(),
            con_ilegibles=True,
            cargado_en=datetime.now(BOGOTA),
        )
        == []
    )
