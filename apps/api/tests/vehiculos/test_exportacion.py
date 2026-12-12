"""Relación de vehículos .xlsx (fase 3.1, D-18, HP-03; T-3.1-26). Sin archivos en el repo: todo en memoria."""

import uuid
from datetime import UTC, date, datetime
from io import BytesIO
from typing import Any

from openpyxl import load_workbook

from app.modules.vehiculos.esquemas import ConductorOut, VehiculoOut
from app.modules.vehiculos.exportacion import CABECERA, relacion_xlsx

GENERADO = datetime(2027, 3, 1, 15, 30, tzinfo=UTC)


def _vehiculo(**cambios: Any) -> VehiculoOut:
    base: dict[str, Any] = {
        "id": uuid.uuid4(),
        "placa": "ZZZ123",
        "tipo": "MOTO",
        "capacidad": 30,
        "propietario_tipo": "LUCG",
        "propietario_repartidor_id": None,
        "propietario_nombre": None,
        "categoria_licencia_requerida": "A1",
        "soat_vence": date(2027, 6, 1),
        "soat_estado": "VIGENTE",
        "rtm_vence": None,
        "rtm_estado": "SIN_FECHA",
        "activo": True,
        "conductores": [],
    }
    return VehiculoOut.model_validate({**base, **cambios})


def _filas(datos: bytes) -> list[tuple[Any, ...]]:
    libro = load_workbook(BytesIO(datos))
    assert libro.sheetnames == ["vehiculos"]
    return list(libro["vehiculos"].iter_rows(values_only=True))


def test_cabecera_y_fila_de_generacion() -> None:
    generacion, cabecera = _filas(relacion_xlsx([], GENERADO))
    assert generacion[:2] == ("Generado (hora de Bogotá)", datetime(2027, 3, 1, 10, 30))
    assert cabecera == CABECERA


def test_fila_del_vehiculo() -> None:
    r = uuid.uuid4()
    v = _vehiculo(
        conductores=[
            ConductorOut(repartidor_id=r, nombre="Ana de prueba", por_defecto=True),
            ConductorOut(repartidor_id=uuid.uuid4(), nombre="Luis de prueba", por_defecto=False),
        ]
    )
    *_, fila = _filas(relacion_xlsx([v], GENERADO))
    assert fila == (
        "ZZZ123",
        "MOTO",
        "LUCG",
        datetime(2027, 6, 1),  # openpyxl lee las fechas como datetime sin zona
        "VIGENTE",
        None,
        "SIN_FECHA",
        "A1",
        "Ana de prueba · Luis de prueba",
        "ACTIVO",
    )
    assert fila[3].tzinfo is None


def test_propietario_e_inactivo() -> None:
    proveedor = _vehiculo(
        propietario_tipo="PROVEEDOR", propietario_nombre="Proveedor de prueba", activo=False
    )
    repartidor = _vehiculo(
        propietario_tipo="REPARTIDOR", propietario_repartidor_id=uuid.uuid4(), propietario_nombre="Ana"
    )
    *_, f1, f2 = _filas(relacion_xlsx([proveedor, repartidor], GENERADO))
    assert (f1[2], f1[9]) == ("PROVEEDOR: Proveedor de prueba", "INACTIVO")
    assert f2[2] == "REPARTIDOR: Ana"


def test_nombre_con_formula_queda_como_texto() -> None:
    malicioso = '=HYPERLINK("http://ejemplo.invalid","x")'
    v = _vehiculo(conductores=[ConductorOut(repartidor_id=uuid.uuid4(), nombre=malicioso, por_defecto=False)])
    libro = load_workbook(BytesIO(relacion_xlsx([v], GENERADO)))
    celda = libro["vehiculos"].cell(row=3, column=9)
    assert celda.value == malicioso
    assert celda.data_type == "s"
