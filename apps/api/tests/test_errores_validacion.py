"""Errores 422 de validación en español, sin reflejar lo enviado (compuerta D-22 de la fase 2.1)."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.errors import mensaje_validacion, registrar_manejadores


class Datos(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plantilla: Literal["LUCG_ESTANDAR", "IMILE_CIERRE"]
    razon_social: Annotated[str, Field(min_length=1)]
    nit: Annotated[str, Field(pattern=r"^[0-9][0-9.\-]{4,19}$")]
    plazo_dias: Annotated[int, Field(ge=0)]
    desde: date
    flete: Decimal | None = None
    correo: str = ""

    @field_validator("correo")
    @classmethod
    def _correo(cls, v: str) -> str:
        if v and "@" not in v:
            raise ValueError("El correo no es válido.")
        return v


def _cliente() -> TestClient:
    app = FastAPI()
    registrar_manejadores(app)

    @app.post("/datos")
    def _datos(d: Datos) -> dict[str, str]:
        return {"ok": "si"}

    return TestClient(app)


def test_422_en_espanol_con_loc_y_sin_input() -> None:
    cuerpo = {
        "plantilla": "OTRA",
        "razon_social": "",
        "nit": "x",
        "plazo_dias": -1,
        "desde": "ayer",
        "correo": "persona.sin.arroba",
        "sobra": 1,
    }
    r = _cliente().post("/datos", json=cuerpo)
    assert r.status_code == 422
    errores = {".".join(map(str, e["loc"][1:])): e for e in r.json()["detail"]}
    assert errores["plantilla"]["msg"] == "Elige una de las opciones."
    assert errores["razon_social"]["msg"] == "Campo obligatorio."
    assert errores["nit"]["msg"] == "El formato no es válido."
    assert errores["plazo_dias"]["msg"] == "Debe ser mayor o igual que 0."
    assert errores["desde"]["msg"] == "La fecha no es válida (AAAA-MM-DD)."
    assert errores["correo"]["msg"] == "El correo no es válido."
    assert errores["sobra"]["msg"] == "Campo no permitido."
    # Nada de lo enviado vuelve en la respuesta (T-2.1-76: correos u otros datos personales).
    assert "persona.sin.arroba" not in r.text
    assert all(set(e) == {"type", "loc", "msg"} for e in r.json()["detail"])


def test_campo_faltante_y_json_invalido() -> None:
    c = _cliente()
    r = c.post("/datos", json={})
    assert {e["msg"] for e in r.json()["detail"]} == {"Campo obligatorio."}
    r = c.post("/datos", content=b"{", headers={"Content-Type": "application/json"})
    assert r.status_code == 422
    assert r.json()["detail"][0]["msg"] == "El cuerpo no es JSON válido."


@pytest.mark.parametrize(
    ("error", "esperado"),
    [
        ({"type": "string_too_short", "ctx": {"min_length": 3}}, "Debe tener al menos 3 caracteres."),
        ({"type": "too_short", "ctx": {"min_length": 2}}, "Debe tener al menos 2 elementos."),
        ({"type": "too_short", "ctx": {"min_length": 1}}, "Campo obligatorio."),
        ({"type": "too_long", "ctx": {"max_length": 5}}, "Debe tener como máximo 5 elementos."),
        ({"type": "string_too_long", "ctx": {"max_length": 9}}, "Debe tener como máximo 9 caracteres."),
        ({"type": "assertion_error", "msg": "Assertion failed, texto propio"}, "texto propio"),
        ({"type": "greater_than", "ctx": {}}, "El valor no es válido."),
        ({"type": "tipo_desconocido"}, "El valor no es válido."),
    ],
)
def test_mensajes(error: dict[str, object], esperado: str) -> None:
    assert mensaje_validacion(error) == esperado
