"""La prueba obligatoria de la fase (04.4-VALIDATION): lo que la plataforma no tiene, el cruce lo dice.

Se quita a propósito una entrega de la plataforma y se exige que el cruce la reporte. Si el cruce repitiera lo
que hizo la importación, estas pruebas fallarían.
"""

import uuid
from datetime import date
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.conectores.imile import servicio
from app.modules.conectores.imile.esquemas import ImportacionOut
from app.modules.cruce import medicion
from app.modules.cruce.tipos import TipoArchivoCruce
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.conectores.imile.conftest import importar_bytes, libro_de, valores_fila
from tests.conftest import StorageFalso
from tests.cruce.conftest import DIAS, Cruzar, Importar, archivo_vacio, guia_unica, mediciones
from tests.envios.conftest import nuevo_evento
from tests.fabricas import crear_actor, fijar_contexto

# Con los dos tipos de archivo cubiertos y sin medir los días posteriores al archivo.
pytestmark = pytest.mark.usefixtures("llegadas_cubiertas", "solo_dias_del_archivo")

DIA, OTRO_DIA = DIAS[0], DIAS[1]

_DIFERENCIAS = text(
    "select d.dia, d.guia, d.concepto, d.situacion from app.cruce_diferencias d"
    " where d.cuenta_id = :c order by d.dia, d.guia"
)
_MEDICION = text(
    "select id, huella, resultado, diferencias, medido_en from app.cruce_mediciones"
    " where cuenta_id = :c and dia = :d and numero = 1"
)


def diferencias(s: Session, cuenta: uuid.UUID) -> list[tuple[Any, ...]]:
    return [tuple(f) for f in s.execute(_DIFERENCIAS, {"c": cuenta})]


def test_sin_quitar_nada_no_hay_diferencias(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, importar: Importar, cruzar: Cruzar
) -> None:
    filas = [(guia_unica(), DIA), (guia_unica(), DIA), (guia_unica(), OTRO_DIA)]

    cruzar(importar(cuenta_imile, filas).id)

    assert diferencias(sesion_lucg, cuenta_imile) == []
    assert mediciones(sesion_lucg, cuenta_imile) == [
        (DIA, 1, "SIN_DIFERENCIAS", 0),
        (OTRO_DIA, 1, "SIN_DIFERENCIAS", 0),
    ]


def test_una_fila_que_el_importador_omite_en_silencio_sale_en_el_cruce(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    importar: Importar,
    cruzar: Cruzar,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    omitida = guia_unica()
    lectura_del_importador = servicio._filas_del_original

    def sin_una_fila(s: Session, imp: Any) -> Any:
        filas = lectura_del_importador(s, imp)
        assert filas is not None
        return [f for f in filas if f.valores["Waybill No."] != omitida]

    monkeypatch.setattr(servicio, "_filas_del_original", sin_una_fila)
    imp = importar(cuenta_imile, [(guia_unica(), DIA), (omitida, DIA), (guia_unica(), OTRO_DIA)])
    assert (imp.estado, imp.conteos.creadas) == ("COMPLETADA", 2)  # la importación no se entera

    cruzar(imp.id)

    assert diferencias(sesion_lucg, cuenta_imile) == [(DIA, omitida, "ENTREGAS", "ARCHIVO_SIN_PLATAFORMA")]
    assert mediciones(sesion_lucg, cuenta_imile) == [
        (DIA, 1, "POR_EXPLICAR", 1),
        (OTRO_DIA, 1, "SIN_DIFERENCIAS", 0),
    ]


def test_una_entrega_deshecha_despues_sale_en_su_propio_dia(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, importar: Importar, cruzar: Cruzar
) -> None:
    s = sesion_lucg
    guia = guia_unica()
    cruzar(importar(cuenta_imile, [(guia, DIA), (guia_unica(), DIA)]).id)
    antes = s.execute(_MEDICION, {"c": cuenta_imile, "d": DIA}).one()
    fijar_contexto(s, "lucg", None, ["coordinador"])
    envio = s.execute(
        text("select envio_id from app.referencias_externas where cuenta_id = :c and valor = :v"),
        {"c": cuenta_imile, "v": guia},
    ).scalar_one()
    registrar_evento(
        s,
        nuevo_evento(
            TipoEvento.CORRECCION,
            ActorTipo.USUARIO,
            actor_id=crear_actor(s, "coordinador"),
            envio_id=envio,
            payload={"estado_destino": EstadoOperativo.RECIBIDO_BODEGA.value, "motivo": "Prueba"},
        ),
    )

    assert medicion.medir_dia(s, cuenta_imile, DIA, motivo="MANUAL") is True

    assert mediciones(s, cuenta_imile) == [(DIA, 1, "SIN_DIFERENCIAS", 0), (DIA, 2, "POR_EXPLICAR", 1)]
    assert diferencias(s, cuenta_imile) == [(DIA, guia, "ENTREGAS", "IMILE_ENTREGADA_PLATAFORMA_NO")]
    assert s.execute(_MEDICION, {"c": cuenta_imile, "d": DIA}).one() == antes
    # Sin más cambios, medir otra vez no agrega nada.
    assert medicion.medir_dia(s, cuenta_imile, DIA, motivo="MANUAL") is False


# --- llegadas -------------------------------------------------------------------------------------------


@pytest.fixture
def importar_llegadas(sesion_lucg: Session, storage_falso: StorageFalso) -> Importar:
    """Importa un libro de llegadas con el importador real, sin cruzar; con entregas cubiertas sin filas."""

    def _importar(cuenta: uuid.UUID, filas: list[tuple[str, date]]) -> ImportacionOut:
        base = valores_fila("llegada.xlsx")
        libro = libro_de(
            "llegada.xlsx",
            [
                {**base, "Waybill Number": guia, "Scan Time": f"{dia.isoformat()} 08:00:00"}
                for guia, dia in filas
            ],
        )
        archivo_vacio(sesion_lucg, cuenta, TipoArchivoCruce.ENTREGAS, DIAS[0], DIAS[-1])
        return importar_bytes(sesion_lucg, cuenta, libro)

    return _importar


@pytest.mark.parametrize("omitir", [False, True])
def test_una_llegada_que_el_importador_omite_en_silencio_sale_en_el_cruce(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    importar_llegadas: Importar,
    cruzar: Cruzar,
    monkeypatch: pytest.MonkeyPatch,
    omitir: bool,
) -> None:
    omitida = guia_unica()
    lectura_del_importador = servicio._filas_del_original

    def sin_una_fila(s: Session, imp: Any) -> Any:
        filas = lectura_del_importador(s, imp)
        assert filas is not None
        return [f for f in filas if not omitir or f.valores["Waybill Number"] != omitida]

    monkeypatch.setattr(servicio, "_filas_del_original", sin_una_fila)
    imp = importar_llegadas(cuenta_imile, [(guia_unica(), DIA), (omitida, DIA), (guia_unica(), OTRO_DIA)])
    assert (imp.estado, imp.conteos.creadas) == ("COMPLETADA", 2 if omitir else 3)

    cruzar(imp.id)

    esperadas = [(DIA, omitida, "LLEGADAS", "ARCHIVO_SIN_PLATAFORMA")] if omitir else []
    assert diferencias(sesion_lucg, cuenta_imile) == esperadas
