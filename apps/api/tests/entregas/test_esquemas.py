"""Contratos del módulo `entregas` (fase 3.3; ADR-031 §2, §6, §7; D-23)."""

import re
import uuid
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from app.modules.entregas import errores
from app.modules.entregas.errores import RechazoEntrega
from app.modules.entregas.esquemas import PayloadEntrega, PayloadRutaIniciada


def _evidencia(clase: str = "FOTO") -> dict[str, Any]:
    return {"id": str(uuid.uuid4()), "clase": clase, "sha256": "a" * 64, "bytes": 1024}


def _entrega(**cambios: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "envio_id": str(uuid.uuid4()),
        "bultos": [str(uuid.uuid4())],
        "receptor": {
            "tipo": "DESTINATARIO",
            "nombre": "Ana Pérez",
            "documento_tipo": "CC",
            "documento": "1045678901",
        },
        "evidencias": [_evidencia()],
        "ubicacion": {"lat": 7.88, "lon": -76.63, "precision_m": 12.5, "hora": "2026-12-17T15:00:00-05:00"},
    }
    return base | cambios


def _receptor(**cambios: Any) -> dict[str, Any]:
    r: dict[str, Any] = _entrega()["receptor"]
    return r | cambios


def _ubicacion(**cambios: Any) -> dict[str, Any]:
    u: dict[str, Any] = _entrega()["ubicacion"]
    return u | cambios


def test_caso_comun_se_acepta() -> None:
    p = PayloadEntrega.model_validate(_entrega())
    assert p.receptor.tipo == "DESTINATARIO"
    assert p.ubicacion is not None and p.ubicacion.hora.utcoffset() is not None
    assert p.ubicacion_falta is None and p.recaudo is None and p.observaciones is None


def test_sin_ubicacion_con_motivo_y_recaudo_se_acepta() -> None:
    p = PayloadEntrega.model_validate(
        _entrega(ubicacion=None, ubicacion_falta="SIN_PERMISO", recaudo="45000.00")
    )
    assert p.ubicacion_falta == "SIN_PERMISO" and p.recaudo == Decimal("45000.00")


def test_tres_fotos_y_una_firma_se_aceptan() -> None:
    evidencias = [_evidencia(), _evidencia(), _evidencia(), _evidencia("FIRMA")]
    assert len(PayloadEntrega.model_validate(_entrega(evidencias=evidencias)).evidencias) == 4


@pytest.mark.parametrize(
    "cambios",
    [
        {"bultos": [str(uuid.UUID(int=1))] * 2},
        {"bultos": []},
        {"evidencias": [_evidencia() for _ in range(4)]},
        {"evidencias": [_evidencia("FIRMA"), _evidencia("FIRMA")]},
        {"evidencias": [_evidencia("VIDEO")]},
        {"evidencias": [_evidencia() | {"sha256": "A" * 64}]},
        {"evidencias": [_evidencia() | {"bytes": 524_289}]},
        {"evidencias": [_evidencia() | {"id": str(uuid.UUID(int=7))}] * 2},
        {"ubicacion_falta": "SIN_PERMISO"},
        {"ubicacion": None},
        {"ubicacion_falta": "OTRA", "ubicacion": None},
        {"receptor": _receptor(documento="10 456 789")},
        {"receptor": _receptor(documento="12")},
        {"receptor": _receptor(documento_tipo="TI")},
        {"receptor": _receptor(nombre="A")},
        {"receptor": _receptor(extra="x")},
        {"hoja_ruta_id": str(uuid.uuid4())},
        {"ubicacion": _ubicacion(lat=91)},
        {"ubicacion": _ubicacion(lon=-181)},
        {"ubicacion": _ubicacion(precision_m=-1)},
        {"ubicacion": _ubicacion(hora="2026-12-17T15:00:00")},
        {"recaudo": "-1"},
        {"recaudo": "10.001"},
        {"observaciones": "x" * 501},
    ],
    ids=[
        "bultos-repetidos",
        "sin-bultos",
        "cuatro-fotos",
        "dos-firmas",
        "clase-desconocida",
        "sha-mayusculas",
        "evidencia-grande",
        "evidencia-repetida",
        "ubicacion-y-falta",
        "ni-ubicacion-ni-falta",
        "falta-desconocida",
        "documento-con-espacios",
        "documento-corto",
        "documento-ti",
        "nombre-corto",
        "receptor-clave-extra",
        "clave-extra",
        "lat-91",
        "lon-181",
        "precision-negativa",
        "hora-sin-zona",
        "recaudo-negativo",
        "recaudo-tres-decimales",
        "observaciones-largas",
    ],
)
def test_payload_entrega_invalido(cambios: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        PayloadEntrega.model_validate(_entrega(**cambios))


def test_payload_ruta_iniciada() -> None:
    b = uuid.uuid4()
    assert PayloadRutaIniciada.model_validate({"bulto_id": str(b)}).bulto_id == b
    for malo in ({}, {"bulto_id": "x"}, {"bulto_id": str(b), "hoja_ruta_id": str(b)}):
        with pytest.raises(ValidationError):
            PayloadRutaIniciada.model_validate(malo)


_CODIGOS = (
    "RECEPTOR_NO_PERMITIDO",
    "FIRMA_DELEGADA_NO_PERMITIDA",
    "EVIDENCIA_REQUERIDA",
    "RECAUDO_REQUERIDO",
    "RECAUDO_DISTINTO",
    "RECAUDO_YA_COBRADO",
    "RECAUDO_NO_PERMITIDO",
    "YA_ENTREGADO",
)


@pytest.mark.parametrize("codigo", _CODIGOS)
def test_rechazo_entrega_codigo_estable_y_mensaje_sin_valores(codigo: str) -> None:
    e = RechazoEntrega(codigo)
    assert e.codigo == codigo == getattr(errores, codigo)
    assert e.status == 422
    assert not re.search(r"\d", e.detalle)


@pytest.mark.parametrize(
    ("clase", "codigo", "status"),
    [
        (errores.EvidenciaNoDeclarada, "EVIDENCIA_NO_DECLARADA", 404),
        (errores.EvidenciaDeOtro, "EVIDENCIA_DE_OTRO", 403),
        (errores.EvidenciaDistinta, "EVIDENCIA_DISTINTA", 422),
        (errores.EvidenciaInvalida, "EVIDENCIA_INVALIDA", 422),
        (errores.EvidenciaDemasiadoGrande, "EVIDENCIA_DEMASIADO_GRANDE", 413),
    ],
)
def test_errores_http_de_evidencias(clase: type, codigo: str, status: int) -> None:
    e = clase()
    assert (e.codigo, e.status) == (codigo, status)
    assert not re.search(r"\d", e.detalle)
