"""Aptitud legal del vehículo y del conductor en la fecha de la hoja (D-15, D-16; ADR-029 §4).

Función pura: todo inyectado (fecha, aviso, autorizados, mapa `incluye` de app.categorias_licencia).
"""

import uuid
from datetime import date, timedelta
from typing import Any

import pytest

from app.modules.vehiculos.aptitud import (
    Licencia,
    VehiculoDocs,
    aptitud,
    estado_vencimiento,
    licencia_de,
)

FECHA = date(2026, 12, 15)
AVISO = 30
LEJOS = FECHA + timedelta(days=365)
REPARTIDOR = uuid.UUID("00000000-0000-4000-8000-000000000001")
OTRO = uuid.UUID("00000000-0000-4000-8000-000000000002")
INCLUYE: dict[str, frozenset[str]] = {
    "A1": frozenset({"A1"}),
    "A2": frozenset({"A2", "A1"}),
    "B1": frozenset({"B1"}),
    "C1": frozenset({"C1", "B1"}),
}


def _vehiculo(**cambios: Any) -> VehiculoDocs:
    base: dict[str, Any] = {
        "soat_vence": LEJOS,
        "rtm_vence": LEJOS,
        "activo": True,
        "categoria_requerida": "A1",
    }
    return VehiculoDocs(**{**base, **cambios})


def _licencia(vence: date | None = LEJOS, categoria: str | None = "A2") -> Licencia:
    return Licencia(vence=vence, categoria=categoria)


def _evaluar(
    v: VehiculoDocs | None = None,
    licencia: Licencia | None = None,
    *,
    sin_licencia: bool = False,
    autorizados: frozenset[uuid.UUID] = frozenset({REPARTIDOR}),
) -> Any:
    return aptitud(
        v or _vehiculo(),
        None if sin_licencia else (licencia or _licencia()),
        autorizados,
        REPARTIDOR,
        FECHA,
        AVISO,
        INCLUYE,
    )


def test_apta_sin_avisos() -> None:
    r = _evaluar()
    assert r.apta is True
    assert r.bloqueos == ()
    assert r.avisos == ()


@pytest.mark.parametrize("doc", ["soat", "rtm"])
def test_dia_del_vencimiento_todavia_sirve(doc: str) -> None:
    r = _evaluar(_vehiculo(**{f"{doc}_vence": FECHA}))
    assert r.apta is True
    assert r.avisos == (f"{doc.upper()}_POR_VENCER",)


@pytest.mark.parametrize("doc", ["soat", "rtm"])
def test_vencido_el_dia_anterior_bloquea(doc: str) -> None:
    r = _evaluar(_vehiculo(**{f"{doc}_vence": FECHA - timedelta(days=1)}))
    assert r.apta is False
    assert r.bloqueos == (f"{doc.upper()}_VENCIDO",)


@pytest.mark.parametrize("doc", ["soat", "rtm"])
def test_sin_fecha_bloquea(doc: str) -> None:
    r = _evaluar(_vehiculo(**{f"{doc}_vence": None}))
    assert r.apta is False
    assert r.bloqueos == (f"{doc.upper()}_SIN_FECHA",)


@pytest.mark.parametrize("doc", ["soat", "rtm"])
def test_por_vencer_avisa_sin_bloquear(doc: str) -> None:
    r = _evaluar(_vehiculo(**{f"{doc}_vence": FECHA + timedelta(days=10)}))
    assert r.apta is True
    assert r.bloqueos == ()
    assert r.avisos == (f"{doc.upper()}_POR_VENCER",)


def test_borde_del_aviso() -> None:
    justo = _evaluar(_vehiculo(soat_vence=FECHA + timedelta(days=AVISO)))
    despues = _evaluar(_vehiculo(soat_vence=FECHA + timedelta(days=AVISO + 1)))
    assert justo.avisos == ("SOAT_POR_VENCER",)
    assert despues.avisos == ()


def test_vehiculo_inactivo_bloquea() -> None:
    r = _evaluar(_vehiculo(activo=False))
    assert r.apta is False
    assert r.bloqueos == ("VEHICULO_INACTIVO",)


def test_conductor_no_autorizado_bloquea() -> None:
    r = _evaluar(autorizados=frozenset({OTRO}))
    assert r.apta is False
    assert r.bloqueos == ("CONDUCTOR_NO_AUTORIZADO",)


def test_licencia_por_vencer_avisa() -> None:
    r = _evaluar(licencia=_licencia(vence=FECHA + timedelta(days=10)))
    assert r.apta is True
    assert r.avisos == ("LICENCIA_POR_VENCER",)


def test_licencia_el_dia_del_vencimiento_sirve_y_avisa() -> None:
    r = _evaluar(licencia=_licencia(vence=FECHA))
    assert r.apta is True
    assert r.avisos == ("LICENCIA_POR_VENCER",)


def test_licencia_ausente_bloquea() -> None:
    r = _evaluar(sin_licencia=True)
    assert r.apta is False
    assert r.bloqueos == ("LICENCIA_AUSENTE",)


@pytest.mark.parametrize("vence", [None, FECHA - timedelta(days=1)])
def test_licencia_vencida_o_sin_fecha_bloquea(vence: date | None) -> None:
    r = _evaluar(licencia=_licencia(vence=vence))
    assert r.apta is False
    assert r.bloqueos == ("LICENCIA_VENCIDA",)
    assert r.avisos == ()


def test_licencia_sin_categoria_bloquea() -> None:
    r = _evaluar(licencia=_licencia(categoria=None))
    assert r.bloqueos == ("LICENCIA_CATEGORIA",)


def test_licencia_de_categoria_que_no_incluye_la_requerida() -> None:
    r = _evaluar(_vehiculo(categoria_requerida="A2"), _licencia(categoria="B1"))
    assert r.apta is False
    assert r.bloqueos == ("LICENCIA_CATEGORIA",)


def test_licencia_de_categoria_desconocida_bloquea() -> None:
    r = _evaluar(licencia=_licencia(categoria="ZZ"))
    assert r.bloqueos == ("LICENCIA_CATEGORIA",)


def test_categoria_superior_incluye_la_requerida() -> None:
    r = _evaluar(_vehiculo(categoria_requerida="B1"), _licencia(categoria="C1"))
    assert r.apta is True
    assert r.bloqueos == ()


def test_varios_problemas_se_acumulan_en_orden_estable() -> None:
    r = aptitud(
        _vehiculo(soat_vence=None, rtm_vence=FECHA - timedelta(days=3), activo=False),
        None,
        frozenset(),
        REPARTIDOR,
        FECHA,
        AVISO,
        INCLUYE,
    )
    assert r.apta is False
    assert r.bloqueos == (
        "SOAT_SIN_FECHA",
        "RTM_VENCIDO",
        "VEHICULO_INACTIVO",
        "CONDUCTOR_NO_AUTORIZADO",
        "LICENCIA_AUSENTE",
    )


def test_avisos_y_bloqueos_juntos() -> None:
    r = _evaluar(
        _vehiculo(soat_vence=FECHA + timedelta(days=5), rtm_vence=FECHA + timedelta(days=6)),
        _licencia(vence=FECHA + timedelta(days=7), categoria="B1"),
    )
    assert r.apta is False
    assert r.bloqueos == ("LICENCIA_CATEGORIA",)
    assert r.avisos == ("SOAT_POR_VENCER", "RTM_POR_VENCER", "LICENCIA_POR_VENCER")


# --- estado_vencimiento --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("vence", "esperado"),
    [
        (None, "SIN_FECHA"),
        (FECHA - timedelta(days=1), "VENCIDO"),
        (FECHA, "POR_VENCER"),
        (FECHA + timedelta(days=AVISO), "POR_VENCER"),
        (FECHA + timedelta(days=AVISO + 1), "VIGENTE"),
    ],
)
def test_estado_vencimiento_en_sus_bordes(vence: date | None, esperado: str) -> None:
    assert estado_vencimiento(vence, FECHA, AVISO) == esperado


def test_estado_vencimiento_con_aviso_cero() -> None:
    assert estado_vencimiento(FECHA, FECHA, 0) == "POR_VENCER"
    assert estado_vencimiento(FECHA + timedelta(days=1), FECHA, 0) == "VIGENTE"


# --- licencia_de ---------------------------------------------------------------------------------------


def test_licencia_de_sin_documentos() -> None:
    assert licencia_de([]) is None
    assert licencia_de([{"tipo": "SOAT", "numero": "X", "vence": "2027-01-01"}]) is None


def test_licencia_de_toma_la_licencia() -> None:
    docs = [
        {"tipo": "CEDULA", "numero": "1"},
        {"tipo": "LICENCIA", "numero": "L1", "vence": "2027-03-01", "categoria": "A2"},
    ]
    assert licencia_de(docs) == Licencia(vence=date(2027, 3, 1), categoria="A2")


def test_licencia_de_sin_vence_ni_categoria() -> None:
    assert licencia_de([{"tipo": "LICENCIA", "numero": "L1"}]) == Licencia(vence=None, categoria=None)


def test_licencia_de_varias_toma_la_de_vence_mas_tardio() -> None:
    docs = [
        {"tipo": "LICENCIA", "numero": "L1", "vence": "2027-03-01", "categoria": "A1"},
        {"tipo": "LICENCIA", "numero": "L2", "vence": None, "categoria": "B1"},
        {"tipo": "LICENCIA", "numero": "L3", "vence": "2028-01-01", "categoria": "A2"},
        {"tipo": "LICENCIA", "numero": "L4", "vence": "2027-06-01", "categoria": "C1"},
    ]
    assert licencia_de(docs) == Licencia(vence=date(2028, 1, 1), categoria="A2")


def test_licencia_de_acepta_fechas_ya_convertidas() -> None:
    docs = [{"tipo": "LICENCIA", "vence": date(2027, 3, 1), "categoria": "a2"}]
    assert licencia_de(docs) == Licencia(vence=date(2027, 3, 1), categoria="A2")


def test_licencia_de_ignora_entradas_mal_formadas() -> None:
    docs: list[Any] = [
        "no es un documento",
        None,
        {"tipo": "LICENCIA", "vence": "no-es-fecha", "categoria": "A2"},
        {"tipo": "LICENCIA", "vence": 20270101, "categoria": "A2"},
        {"tipo": "LICENCIA", "vence": "2027-03-01", "categoria": 7},
        {"sin_tipo": True},
    ]
    assert licencia_de(docs) is None


def test_licencia_de_mal_formada_no_tapa_la_buena() -> None:
    docs: list[Any] = [
        {"tipo": "LICENCIA", "vence": "basura"},
        {"tipo": "LICENCIA", "vence": "2027-03-01", "categoria": "B1"},
    ]
    assert licencia_de(docs) == Licencia(vence=date(2027, 3, 1), categoria="B1")
