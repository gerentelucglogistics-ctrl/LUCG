"""ReglasContrato y FormatoReporte (fase 2.1, D-10, R02)."""

import json
import re
from pathlib import Path
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from app.modules.cuentas.reglas import FormatoReporte, Multa, ReglasContrato
from app.modules.envios.estados import EstadoOperativo
from app.modules.envios.vencimientos import TipoMulta

RAIZ = Path(__file__).resolve().parents[4]


def _ok(**kw: Any) -> ReglasContrato:
    return ReglasContrato.model_validate(kw)


def test_defaults() -> None:
    r = ReglasContrato()
    assert (r.intentos_max, r.intentos_ventana_dias, r.plazo_dias) == (3, 3, 3)
    assert (r.pqr_plazo_habiles, r.pqr_recurso_plazo_habiles) == (15, 15)
    assert r.evidencias_requeridas == ["foto"]
    assert r.receptores_permitidos == ["DESTINATARIO"]
    assert r.evento_facturable == "ENTREGADO"


@pytest.mark.parametrize(
    "malo",
    [
        {"clave_rara": 1},
        {"intentos_max": "3"},
        {"intentos_max": 0},
        {"intentos_max": 11},
        {"ventana_horaria": {"desde": "10:00", "hasta": "09:00"}},
        {"ventana_horaria": {"desde": "10:00", "hasta": "10:00"}},
        {"evidencias_requeridas": ["video"]},
        {"evento_facturable": "NO_EXISTE"},
        {"plazo_habiles": True, "plazo_corte": "horas"},
        {"multa": {"tipo": "OTRA", "valor": 1}},
        {"controles_calidad": {"RAFAGA": {"clave_rara": 1}}},
    ],
)
def test_invalidos(malo: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ReglasContrato.model_validate(malo)


@pytest.mark.parametrize("monto", ["0.01", "4500", "1234.56", "12345678901.2345", "999999999999999"])
def test_montos_exactos_ida_y_vuelta(monto: str) -> None:
    """Lo que se guarda en jsonb (`_reglas_json`) y lee `vencimientos` es el mismo decimal."""
    from decimal import Decimal

    from app.modules.cuentas.contratos import _reglas_json
    from app.modules.envios.vencimientos import leer_config_multa

    r = _ok(multa={"tipo": "FIJO_POR_ENVIO", "valor": monto}, flete_por_envio=monto)
    guardado = json.loads(json.dumps(_reglas_json(r)))
    config = leer_config_multa(guardado)
    assert config.flete == Decimal(monto)
    assert config.valor == Decimal(monto)


def test_montos_de_mas_de_15_digitos_se_rechazan() -> None:
    with pytest.raises(ValidationError):
        _ok(flete_por_envio="1234567890123456.7")


def test_nulos_permitidos() -> None:
    r = _ok(multa={"tipo": None, "valor": None}, flete_por_envio=None, plazo_dias=None)
    assert r.multa == Multa()
    assert r.flete_por_envio is None


def test_controles_calidad_valido_e_invalido_con_loc() -> None:
    _ok(controles_calidad={"RAFAGA": {"activo": True, "min_segundos": 30}})
    with pytest.raises(ValidationError) as e:
        _ok(controles_calidad={"RAFAGA": {"min_segundos": 0}})
    assert "RAFAGA" in str(e.value)


def test_ventana_valida() -> None:
    assert _ok(ventana_horaria={"desde": "08:00", "hasta": "18:00"}).ventana_horaria is not None


def test_formato_reporte() -> None:
    assert FormatoReporte().model_dump() == {"plantilla": "LUCG_ESTANDAR", "envio_diario": False}
    assert FormatoReporte.model_validate({}) == FormatoReporte()
    with pytest.raises(ValidationError):
        FormatoReporte.model_validate({"otra": 1})


@pytest.mark.parametrize("valor", [True, False])
def test_envio_diario_booleano(valor: bool) -> None:
    assert FormatoReporte.model_validate({"envio_diario": valor}).envio_diario is valor


@pytest.mark.parametrize("valor", ["true", 1, None])
def test_envio_diario_estricto(valor: object) -> None:
    with pytest.raises(ValidationError):
        FormatoReporte.model_validate({"envio_diario": valor})


def test_json_schema_se_genera() -> None:
    assert "intentos_max" in ReglasContrato.model_json_schema()["properties"]


def test_literales_iguales_a_dominio() -> None:
    for tipo in get_args(TipoMulta):
        assert Multa(tipo=tipo).tipo == tipo
    with pytest.raises(ValidationError):
        Multa.model_validate({"tipo": "OTRA"})
    aceptados = [e for e in EstadoOperativo if e != EstadoOperativo.DEVUELTO_REMITENTE]
    assert len(aceptados) == 20
    for e in aceptados:
        assert _ok(evento_facturable=e.value).evento_facturable == e.value


def test_devolucion_no_es_evento_facturable() -> None:
    """D-12 de 4.2: las devoluciones se informan, no se facturan."""
    with pytest.raises(ValidationError) as e:
        _ok(evento_facturable="DEVUELTO_REMITENTE")
    error = e.value.errors()[0]
    assert error["loc"] == ("evento_facturable",)
    # La consola lo muestra tal cual junto al campo: sin códigos ni referencias internas.
    assert error["msg"].endswith("Las devoluciones se informan y no se facturan. Elige otro estado.")
    assert "DEVUELTO" not in error["msg"]
    with pytest.raises(ValidationError, match="evento_facturable no admitido: 'OTRO'"):
        _ok(evento_facturable="OTRO")


def _json_de(ruta: str, patron: str) -> dict[str, Any]:
    texto = (RAIZ / ruta).read_text()
    m = re.search(patron, texto, re.S)
    assert m, patron
    resultado: dict[str, Any] = json.loads(m.group(1))
    return resultado


_DEFAULT = (
    "supabase/migrations/20261105000000_0001_base.sql",
    r"reglas jsonb not null default '(\{.*?\})'::jsonb",
)
_SEED = ("supabase/seed.sql", r"\n  '(\{\"intentos_max.*?\})'\nwhere")
_SCRIPT = ("scripts/provisionar-cuenta-imile.sh", r"\nREGLAS='(\{.*?\})'\n")


@pytest.mark.parametrize(("ruta", "patron"), [_DEFAULT, _SEED, _SCRIPT], ids=["default", "seed", "script"])
def test_contratos_existentes_pasan_default_seed_script(ruta: str, patron: str) -> None:
    ReglasContrato.model_validate(_json_de(ruta, patron))


def test_seed_y_script_coinciden() -> None:
    assert _json_de(*_SEED) == _json_de(*_SCRIPT)
