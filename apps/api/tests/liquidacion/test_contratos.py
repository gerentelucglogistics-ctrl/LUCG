"""Contratos del módulo: errores con código estable, esquemas y auditoría (fase 1.4)."""

import inspect
import uuid
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.liquidacion import errores, esquemas
from app.modules.liquidacion.auditoria import auditar
from app.modules.liquidacion.cargos_servicio import cargos_activos

ESPERADOS = {
    "EquivalenciaNoEncontrada": (404, "EQUIVALENCIA_NO_ENCONTRADA"),
    "RepartidorNoEncontrado": (404, "REPARTIDOR_NO_ENCONTRADO"),
    "TarifaNoEncontrada": (404, "TARIFA_NO_ENCONTRADA"),
    "EquivalenciaYaConfirmada": (409, "EQUIVALENCIA_YA_CONFIRMADA"),
    "EquivalenciaNoConfirmada": (409, "EQUIVALENCIA_NO_CONFIRMADA"),
    "RepartidorInactivo": (409, "REPARTIDOR_INACTIVO"),
    "RepartidorDuplicado": (409, "REPARTIDOR_DUPLICADO"),
    "TarifaSolapada": (409, "TARIFA_SOLAPADA"),
    "TarifaVigenciaInvalida": (422, "TARIFA_VIGENCIA_INVALIDA"),
    "TarifaAfectaCargos": (409, "TARIFA_AFECTA_CARGOS"),
    "MotivoObligatorio": (422, "MOTIVO_OBLIGATORIO"),
    "PeriodoInvalido": (422, "PERIODO_INVALIDO"),
    "PeriodoCerrado": (409, "PERIODO_CERRADO"),
    "PeriodoNoTerminado": (409, "PERIODO_NO_TERMINADO"),
    "PeriodoAnteriorAbierto": (409, "PERIODO_ANTERIOR_ABIERTO"),
    "IntegridadPeriodo": (500, "INTEGRIDAD_PERIODO"),
    "ActorSinPermiso": (403, "ACTOR_SIN_PERMISO"),
    "VinculacionNoValida": (422, "VINCULACION_NO_VALIDA"),
    "DocumentoTipoNoValido": (422, "DOCUMENTO_TIPO_NO_VALIDO"),
    "DocumentoRepetido": (422, "DOCUMENTO_REPETIDO"),
    "VencimientoRequerido": (422, "VENCIMIENTO_REQUERIDO"),
    "CategoriaInvalida": (422, "CATEGORIA_INVALIDA"),
    "MunicipioInvalido": (422, "MUNICIPIO_INVALIDO"),
}


def test_errores_con_codigo_estable() -> None:
    clases: dict[str, Any] = {
        n: c
        for n, c in inspect.getmembers(errores, inspect.isclass)
        if issubclass(c, ErrorDominio) and c is not ErrorDominio
    }
    assert set(clases) == set(ESPERADOS)
    for nombre, (status, codigo) in ESPERADOS.items():
        e = clases[nombre]()
        assert (e.status, e.codigo) == (status, codigo)
        assert e.detalle


def test_esquemas_validan_motivo_y_montos() -> None:
    assert esquemas.NoLiquidableIn(motivo="  por error  ").motivo == "por error"
    for malo in ("", "   ", "x" * 501):
        with pytest.raises(ValidationError):
            esquemas.NoLiquidableIn(motivo=malo)
    with pytest.raises(ValidationError):
        esquemas.TarifaIn.model_validate({"valor": "-1", "vigente_desde": "2026-10-01"})
    with pytest.raises(ValidationError):
        esquemas.TarifaIn.model_validate({"valor": "1.234", "vigente_desde": "2026-10-01"})
    assert esquemas.TarifaIn.model_validate({"valor": "1000", "vigente_desde": "2026-10-01"}).valor == 1000
    with pytest.raises(ValidationError):
        esquemas.RepartidorIn.model_validate({"nombre": "x", "tipo_documento": "XX"})


def test_descuentos_por_defecto_en_cero_y_se_serializan_como_texto() -> None:
    d = esquemas.DescuentosOut().model_dump(mode="json")
    assert d["leyenda"] == "por aprobar: gerencia"
    assert Decimal(d["PERDIDO"]) == 0 and isinstance(d["PERDIDO"], str)


def test_auditar_guarda_jsonb(sesion_lucg: Session) -> None:
    objeto, actor = uuid.uuid4(), uuid.uuid4()
    auditar(
        sesion_lucg,
        actor_id=actor,
        accion="REPARTIDOR_ACTUALIZADO",
        objeto="repartidores",
        objeto_id=objeto,
        antes={"documento_cambiado": False},
        despues={"documento_cambiado": True},
        motivo="corrección",
    )
    auditar(
        sesion_lucg,
        actor_id=None,
        accion="PERIODO_CERRADO",
        objeto="periodos",
        objeto_id=None,
        antes=None,
        despues=None,
        motivo=None,
    )
    fila = (
        sesion_lucg.execute(text("select * from app.auditoria where objeto_id = :o"), {"o": objeto})
        .mappings()
        .one()
    )
    assert fila["valor_anterior"] == {"documento_cambiado": False}
    assert fila["valor_nuevo"] == {"documento_cambiado": True}
    assert (fila["actor_id"], fila["accion"], fila["motivo"]) == (
        actor,
        "REPARTIDOR_ACTUALIZADO",
        "corrección",
    )


def test_cargos_activos_filtra_por_repartidor_y_tarifa(sesion_lucg: Session) -> None:
    inexistente = uuid.uuid4()
    assert cargos_activos(sesion_lucg, inexistente) == []
    assert cargos_activos(sesion_lucg, inexistente, evento_ids=[inexistente], repartidor_id=inexistente) == []
    assert cargos_activos(sesion_lucg, inexistente, tarifa_id=inexistente) == []
