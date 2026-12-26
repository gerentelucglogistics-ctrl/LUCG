"""Plazo legal de la PQR (D-01, D-02; ADR-037 §6) y forma de la entrada."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.festivos import sumar_habiles
from app.modules.pqr import plazos
from app.modules.pqr.esquemas import PqrIn
from tests.envios.conftest import Actores
from tests.fabricas import crear_contrato, crear_cuenta
from tests.pqr.conftest import cuerpo_pqr

SERVICIO = ("PETICION", "QUEJA", "RECLAMO")


def _vence(s: Session, clase: str, recibida: date, cuenta: uuid.UUID | None = None) -> date:
    return sumar_habiles(recibida, plazos.dias_del_plazo(s, clase, cuenta, recibida))


@pytest.mark.parametrize(
    ("clase", "recibida", "vence"),
    [
        *((c, date(2026, 12, 7), date(2026, 12, 30)) for c in SERVICIO),
        ("CONSULTA_DATOS", date(2026, 12, 7), date(2026, 12, 22)),
        ("RECLAMO_DATOS", date(2026, 12, 7), date(2026, 12, 30)),
        ("PETICION", date(2026, 12, 14), date(2027, 1, 6)),
        ("CONSULTA_DATOS", date(2026, 12, 18), date(2027, 1, 5)),
    ],
)
def test_plazo_por_clase(sesion_lucg: Session, clase: str, recibida: date, vence: date) -> None:
    assert _vence(sesion_lucg, clase, recibida) == vence


def test_plazo_del_contrato_vigente_al_recibir(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    crear_contrato(
        s,
        cuenta,
        {"pqr_plazo_habiles": 5, "pqr_recurso_plazo_habiles": 4},
        date(2026, 1, 1),
        date(2026, 6, 30),
    )
    crear_contrato(s, cuenta, {"pqr_plazo_habiles": 8}, date(2026, 7, 1))
    assert plazos.dias_del_plazo(s, "PETICION", cuenta, date(2026, 3, 2)) == 5
    assert plazos.dias_del_plazo(s, "QUEJA", cuenta, date(2026, 8, 3)) == 8
    assert plazos.dias_del_recurso(s, cuenta, date(2026, 3, 2)) == 4
    assert plazos.dias_del_recurso(s, cuenta, date(2026, 8, 3)) == 15
    # Sin contrato en la fecha, y sin cuenta, 15.
    assert plazos.dias_del_plazo(s, "PETICION", cuenta, date(2025, 3, 3)) == 15
    assert plazos.dias_del_plazo(s, "PETICION", crear_cuenta(s), date(2026, 3, 2)) == 15
    assert plazos.dias_del_recurso(s, None, date(2026, 3, 2)) == 15
    # Los de datos personales los fija la ley, no el contrato.
    assert plazos.dias_del_plazo(s, "CONSULTA_DATOS", cuenta, date(2026, 3, 2)) == 10


@pytest.mark.parametrize("valor", [None, '"quince"', "0", "-3", "2.5", "true", "100000"])
def test_parametro_ausente_o_mal_escrito(sesion_lucg: Session, valor: str | None) -> None:
    s = sesion_lucg
    s.execute(text("reset role"))
    if valor is None:
        s.execute(text("delete from app.parametros where clave like 'datos\\_%\\_plazo_habiles'"))
    else:
        s.execute(
            text(
                "update app.parametros set valor = cast(:v as jsonb)"
                " where clave like 'datos\\_%\\_plazo_habiles'"
            ),
            {"v": valor},
        )
    s.execute(text("set local role lucg_api"))
    assert plazos.dias_del_plazo(s, "CONSULTA_DATOS", None, date(2026, 12, 7)) == 10
    assert plazos.dias_del_plazo(s, "RECLAMO_DATOS", None, date(2026, 12, 7)) == 15


@pytest.mark.parametrize(
    ("hoy", "vence", "nivel", "habiles"),
    [
        # Lunes 7 dic 2026: el tope de «por vencer» es el 11 (el 8 es festivo).
        (date(2026, 12, 7), date(2026, 12, 14), "ok", 4),
        (date(2026, 12, 7), date(2026, 12, 11), "alerta", 3),
        (date(2026, 12, 11), date(2026, 12, 11), "alerta", 0),
        (date(2026, 12, 14), date(2026, 12, 11), "error", -1),
        # Vencida el viernes y hoy sábado.
        (date(2026, 12, 12), date(2026, 12, 11), "error", 0),
    ],
)
def test_nivel_y_habiles_de_una_abierta(hoy: date, vence: date, nivel: str, habiles: int) -> None:
    p = plazos.plazo_de(vence, hoy)
    assert (p.vence_en, p.nivel, p.habiles, p.resultado) == (vence, nivel, habiles, None)


def test_tope_por_vencer() -> None:
    assert plazos.HABILES_POR_VENCER == 3
    assert plazos.tope_por_vencer(date(2026, 12, 7)) == date(2026, 12, 11)


@pytest.mark.parametrize(
    ("respondida", "resultado"),
    [(date(2026, 12, 30), "A_TIEMPO"), (date(2026, 12, 31), "FUERA_DE_PLAZO")],
)
def test_cerrada_no_tiene_nivel(respondida: date, resultado: str) -> None:
    p = plazos.plazo_de(date(2026, 12, 30), date(2027, 3, 1), respondida_en=respondida)
    assert (p.nivel, p.habiles, p.resultado) == (None, None, resultado)


def _actores_falsos() -> Actores:
    return {"coordinador": uuid.uuid4()}


@pytest.mark.parametrize("campo", ["vence_en", "plazo_habiles", "numero", "estado", "inicio_plazo"])
def test_la_entrada_no_admite_lo_que_decide_el_servidor(campo: str) -> None:
    assert campo not in PqrIn.model_fields
    with pytest.raises(ValidationError):
        PqrIn.model_validate(cuerpo_pqr(_actores_falsos(), **{campo: "2027-01-01"}))


@pytest.mark.parametrize(
    "campos",
    [
        {"telefono": None},
        {"telefono": "  "},
        {"telefono": "3" * 41},
        {"correo": "a" * 255},
        {"nombre": "a" * 161},
        {"nombre": "  "},
        {"descripcion": "a" * 4001},
        {"descripcion": ""},
        {"clase": "RECLAMO"},
        {"motivo_reclamo": "OTRO"},
        {"valor_declarado": "10"},
        {"clase": "RECLAMO", "motivo_reclamo": "OTRO", "valor_declarado": "10"},
        {"clase": "RECLAMO", "motivo_reclamo": "DANO", "valor_declarado": "-1"},
        {"clase": "RECLAMO", "motivo_reclamo": "DANO", "valor_declarado": "1.001"},
        {"clase": "RECLAMO", "motivo_reclamo": "DANO", "valor_declarado": "1000000000000"},
    ],
)
def test_entrada_invalida(campos: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        PqrIn.model_validate(cuerpo_pqr(_actores_falsos(), **campos))


def test_entrada_valida_en_los_topes() -> None:
    datos = PqrIn.model_validate(
        cuerpo_pqr(
            _actores_falsos(),
            clase="RECLAMO",
            motivo_reclamo="PERDIDA",
            valor_declarado="999999999999.99",
            descripcion="a" * 4000,
            nombre=f"  {'a' * 160}  ",
            telefono=" ",
            correo="a" * 254,
        )
    )
    assert datos.telefono is None
    assert datos.valor_declarado == Decimal("999999999999.99")
    assert len(datos.nombre) == 160
