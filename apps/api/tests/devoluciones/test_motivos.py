"""Motivo de una devolución y su motivo CRC (fase 4.1, D-04; ADR-035 §2; HP-07)."""

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.devoluciones.motivos import MOTIVOS_CRC, MotivoDescrito, describir_motivo, motivo_crc


def _causas(s: Session) -> dict[str, tuple[str, list[str]]]:
    filas = s.execute(text("select codigo, nombre, alias from app.causas_novedad where activo"))
    return {f.codigo: (f.nombre, list(f.alias)) for f in filas}


def test_los_seis_motivos_de_la_crc() -> None:
    assert set(MOTIVOS_CRC) == {
        "Desconocido",
        "Rehusado",
        "No reside",
        "No reclamado",
        "Dirección errada",
        "Otros",
    }


@pytest.mark.parametrize(
    ("codigo", "crc"),
    [
        ("RECHAZADO", "Rehusado"),
        ("AUSENTE", "No reclamado"),
        ("DIRECCION_INCORRECTA", "Dirección errada"),
        ("NO_CONTACTABLE", "Otros"),  # «Apagado» no es motivo CRC
        ("OTRO", "Otros"),
    ],
)
def test_motivo_crc_de_la_causa(sesion_lucg: Session, codigo: str, crc: str) -> None:
    assert motivo_crc(_causas(sesion_lucg)[codigo][1]) == crc


def test_toda_causa_activa_da_un_motivo_de_la_crc(sesion_lucg: Session) -> None:
    causas = _causas(sesion_lucg)
    assert len(causas) >= 11
    assert {motivo_crc(alias) for _, alias in causas.values()} <= set(MOTIVOS_CRC)


def test_motivo_derivado_de_un_intento(sesion_lucg: Session) -> None:
    nombre, alias = _causas(sesion_lucg)["RECHAZADO"]
    assert describir_motivo("INTENTO", "RECHAZADO", nombre, alias) == MotivoDescrito(
        "INTENTO", "RECHAZADO", "Rechazado", "Rehusado", "Rechazado · CRC: Rehusado"
    )
    nombre, alias = _causas(sesion_lucg)["OTRO"]
    otro = describir_motivo("INTENTO", "OTRO", nombre, alias)
    assert (otro.nombre, otro.crc) == ("Otras novedades", "Otros")


@pytest.mark.parametrize(("codigo", "nombre"), [("DANADO", "Bulto dañado"), ("OTRO", "Otro motivo")])
def test_motivo_del_catalogo_es_otros_ante_la_crc(codigo: str, nombre: str) -> None:
    """C10: con motivo del catálogo el CRC es «Otros», aunque el nombre coincida con un alias."""
    motivo = describir_motivo("CATALOGO", codigo, nombre, ["Rehusado"])
    assert (motivo.nombre, motivo.crc, motivo.texto) == (nombre, "Otros", f"{nombre} · CRC: Otros")
