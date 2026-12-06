"""Normalización pura e identidad determinista de las filas IMILE (plan 01.2-03, D-11)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from imile_comun import normalizar
from openpyxl.utils.datetime import to_excel

from app.modules.conectores.imile import lectura
from app.modules.conectores.imile.columnas import EN_DA
from app.modules.conectores.imile.errores import ErrorFila
from app.modules.conectores.imile.normalizacion import (
    NAMESPACE_EVENTOS_IMILE,
    Catalogos,
    clave_catalogo,
    coordenadas,
    guia,
    hora_bogota_a_utc,
    hora_opcional,
    id_evento,
    municipio,
    normalizar_texto,
    texto_opcional,
    tipo_receptor,
)
from app.modules.envios.estados import TipoEvento

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "imile"
CUENTA = uuid.UUID("00000000-0000-0000-0000-000000000001")
HORA_UTC = datetime(2026, 11, 1, 14, 33, 29, tzinfo=UTC)
LOCAL = datetime(2026, 11, 1, 9, 33, 29)

CAT = Catalogos(
    municipios={clave_catalogo("APARTADÓ"): "05045", clave_catalogo("APARTADO"): "05045"},
    receptores={clave_catalogo("En persona"): "DESTINATARIO", clave_catalogo("otros"): "OTRO"},
)


# --- guía ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("valor", [" 7369978886086 ", 7369978886086, 7369978886086.0, "7369978886086"])
def test_guia_misma_forma_canonica_para_texto_int_y_float(valor: object) -> None:
    assert guia(valor) == "7369978886086"


def test_guia_texto_en_mayusculas() -> None:
    assert guia("ab12") == "AB12"


@pytest.mark.parametrize("valor", [1.5, None, "", "   ", True, False, "x" * 101, float("nan"), [1]])
def test_guia_invalida_es_error_de_fila_sin_valor(valor: object) -> None:
    with pytest.raises(ErrorFila) as e:
        guia(valor)
    assert e.value.motivo == "guía ausente o con formato no reconocido"


def test_guia_de_100_caracteres_se_admite() -> None:
    assert guia("a" * 100) == "A" * 100


# --- horas -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "valor",
    [
        "2026-11-01 09:33:29",
        " 2026-11-01 09:33:29 ",
        LOCAL,
        LOCAL.replace(microsecond=500_000),
        to_excel(LOCAL),
        HORA_UTC.astimezone(timezone(timedelta(hours=3))),
    ],
    ids=["texto", "texto_con_espacios", "naive", "naive_500ms", "serial", "aware_otra_zona"],
)
def test_hora_bogota_a_utc_converge(valor: object) -> None:
    assert hora_bogota_a_utc(valor) == HORA_UTC


def test_hora_serial_con_error_de_coma_flotante_redondea_al_segundo() -> None:
    # 1e-6 días ≈ 86 ms: openpyxl da 09:33:28.914 o 09:33:29.086; ambos son 09:33:29.
    assert hora_bogota_a_utc(to_excel(LOCAL) - 1e-6) == HORA_UTC
    assert hora_bogota_a_utc(to_excel(LOCAL) + 1e-6) == HORA_UTC


def test_hora_serial_entero() -> None:
    assert hora_bogota_a_utc(to_excel(datetime(2026, 11, 1))) == datetime(2026, 11, 1, 5, tzinfo=UTC)


@pytest.mark.parametrize(
    "valor",
    ["01/11/2026 09:33", "2026-11-01T09:33:29", "", None, True, float("nan"), 1e12, object()],
)
def test_hora_invalida_es_error_de_fila(valor: object) -> None:
    with pytest.raises(ErrorFila) as e:
        hora_bogota_a_utc(valor)
    assert e.value.motivo == "hora ausente o con formato no reconocido"


def test_hora_opcional() -> None:
    assert hora_opcional(None) is None
    assert hora_opcional("") is None
    assert hora_opcional("  ") is None
    assert hora_opcional("2026-11-01 09:33:29") == HORA_UTC
    assert hora_opcional("mañana") is None
    assert hora_opcional(object()) is None


# --- coordenadas y textos --------------------------------------------------------------------------


def test_coordenadas_validas() -> None:
    assert coordenadas("6.12345,-76.54321") == [6.12345, -76.54321]
    assert coordenadas(" 6.1 , -76.5 ") == [6.1, -76.5]


@pytest.mark.parametrize("valor", ["0.00000,0.00000", "", None, "6.1", "a,b", "1,2,3", "nan,1", "inf,2"])
def test_coordenadas_ausentes_o_mal_formadas(valor: object) -> None:
    assert coordenadas(valor) is None


def test_texto_opcional() -> None:
    assert texto_opcional(None) is None
    assert texto_opcional("   ") is None
    assert texto_opcional(" TEMU ") == "TEMU"
    assert texto_opcional(50001) == "50001"


# --- paridad con scripts/imile_comun.normalizar (regla 5 de la skill) ------------------------------


@pytest.mark.parametrize(
    "texto",
    ["Apartadó", "  JUAN   PÉREZ ", "Juan\tPérez\n", "Peña Ñoño", "ÁÉÍÓÚ áéíóú ü", "", "   ", "a  b\u00a0c"],
)
def test_paridad_normalizar_texto(texto: str) -> None:
    assert normalizar_texto(texto) == normalizar(texto)


@pytest.mark.parametrize("archivo", ["entregas_dia.xlsx", "entregas_mes.xlsx"])
def test_paridad_normalizar_da_de_fixtures(archivo: str) -> None:
    _, filas = lectura.leer((FIXTURES / archivo).read_bytes())
    das = [f.valores[EN_DA] for f in filas if isinstance(f.valores.get(EN_DA), str)]
    assert das
    assert all(normalizar_texto(da) == normalizar(da) for da in das)


def test_clave_catalogo() -> None:
    assert clave_catalogo(" San  Pedro de Urabá ") == "SAN PEDRO DE URABA"


# --- catálogos -------------------------------------------------------------------------------------


def test_municipio_por_alias() -> None:
    assert municipio("Apartadó ", CAT) == "05045"
    assert municipio("APARTADO", CAT) == "05045"
    assert municipio("MEDELLIN", CAT) is None
    assert municipio(None, CAT) is None
    assert municipio("  ", CAT) is None


def test_tipo_receptor_por_alias() -> None:
    assert tipo_receptor("En persona", CAT) == "DESTINATARIO"
    assert tipo_receptor(" en  PERSONA", CAT) == "DESTINATARIO"
    assert tipo_receptor("Primo lejano", CAT) is None
    assert tipo_receptor("", CAT) is None
    assert tipo_receptor(None, CAT) is None


# --- identidad UUID v5 (D-11) ----------------------------------------------------------------------


def test_uuid_namespace_fijo() -> None:
    assert NAMESPACE_EVENTOS_IMILE == uuid.UUID("f88ff01d-40ae-44c4-a8b8-5da3aa227528")


def test_uuid_vector_fijo() -> None:
    # Literal calculado una vez con la fórmula de D-11.
    # Cambiarlo rompe la idempotencia de todo lo ya importado.
    esperado = uuid.UUID("432bfc91-27df-5358-81ca-83ea3540a084")
    assert id_evento(CUENTA, TipoEvento.IMILE_LLEGADA, "7369978886086", HORA_UTC) == esperado
    assert esperado == uuid.uuid5(
        NAMESPACE_EVENTOS_IMILE, f"{CUENTA}|IMILE_LLEGADA|7369978886086|2026-11-01T14:33:29Z"
    )


def test_uuid_cambia_con_cada_componente() -> None:
    base = id_evento(CUENTA, TipoEvento.IMILE_LLEGADA, "7369978886086", HORA_UTC)
    variantes = [
        id_evento(uuid.uuid4(), TipoEvento.IMILE_LLEGADA, "7369978886086", HORA_UTC),
        id_evento(CUENTA, TipoEvento.IMILE_ENTREGA, "7369978886086", HORA_UTC),
        id_evento(CUENTA, TipoEvento.IMILE_LLEGADA, "7369978886087", HORA_UTC),
        id_evento(CUENTA, TipoEvento.IMILE_LLEGADA, "7369978886086", HORA_UTC + timedelta(seconds=1)),
    ]
    assert base not in variantes
    assert len(set(variantes)) == len(variantes)


def test_uuid_igual_en_hora_equivalente_y_con_microsegundos() -> None:
    base = id_evento(CUENTA, TipoEvento.IMILE_LLEGADA, "7369978886086", HORA_UTC)
    otra_zona = HORA_UTC.astimezone(timezone(timedelta(hours=-5)))
    assert id_evento(CUENTA, TipoEvento.IMILE_LLEGADA, "7369978886086", otra_zona) == base
    con_ms = HORA_UTC.replace(microsecond=999_999)
    assert id_evento(CUENTA, TipoEvento.IMILE_LLEGADA, "7369978886086", con_ms) == base


@pytest.mark.parametrize("hora", ["2026-11-01 09:33:29", LOCAL, to_excel(LOCAL)])
@pytest.mark.parametrize("valor_guia", ["7369978886086", 7369978886086, 7369978886086.0])
def test_uuid_igual_entre_tipos_de_celda(valor_guia: object, hora: object) -> None:
    esperado = uuid.UUID("432bfc91-27df-5358-81ca-83ea3540a084")
    assert id_evento(CUENTA, TipoEvento.IMILE_LLEGADA, guia(valor_guia), hora_bogota_a_utc(hora)) == esperado
