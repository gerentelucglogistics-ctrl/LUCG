"""Fixtures del módulo recepcion (fase 2.3): cuentas sin conector y usuarios internos.

Todo vive en la transacción de `sesion_lucg` (rollback al terminar). `storage_falso` y `correo_memoria` vienen
del conftest raíz y se piden directamente en cada prueba. Las fixtures de la plantilla (`FIXTURES`,
`fixture_bytes`) son funciones normales para importar desde las pruebas.
"""

import hashlib
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.recepcion import relaciones
from app.modules.recepcion.esquemas import RelacionOut
from tests.fabricas import crear_actor, crear_contrato, crear_cuenta

FIXTURES = Path(__file__).parents[1] / "fixtures" / "relaciones"
#: Reglas del contrato de las cuentas de relación: plazo en días con corte a fin de día y recaudo permitido.
REGLAS_RELACION: dict[str, Any] = {"plazo_dias": 2, "plazo_corte": "fin_de_dia", "recaudo_permitido": True}


def fixture_bytes(nombre: str) -> bytes:
    """Bytes de una fixture sintética de tests/fixtures/relaciones (p. ej. `valida.xlsx`)."""
    return (FIXTURES / nombre).read_bytes()


def crear_cuenta_relacion(s: Session, tipo: str = "DIRECTO") -> uuid.UUID:
    """Cuenta ACTIVA sin conector (DIRECTO u OCASIONAL) con contrato vigente `REGLAS_RELACION`.

    No confirma."""
    cuenta = crear_cuenta(s, f"Cuenta {tipo.lower()} {uuid.uuid4().hex[:8]}", tipo=tipo)
    crear_contrato(s, cuenta, REGLAS_RELACION)
    return cuenta


@pytest.fixture
def cuenta_directo(sesion_lucg: Session) -> uuid.UUID:
    """Cuenta DIRECTO ACTIVA con contrato vigente (plazo en días, recaudo permitido)."""
    return crear_cuenta_relacion(sesion_lucg, "DIRECTO")


@pytest.fixture
def cuenta_ocasional(sesion_lucg: Session) -> uuid.UUID:
    """Cuenta OCASIONAL ACTIVA con contrato vigente (plazo en días, recaudo permitido)."""
    return crear_cuenta_relacion(sesion_lucg, "OCASIONAL")


#: Cabecera mínima del CSV de relaciones (las columnas opcionales se omiten).
CABECERA_CSV = "referencia;bultos;codigos_bulto;destinatario;telefono;direccion;municipio"


def fila_csv(referencia: str, bultos: int = 1, codigos: str = "") -> str:
    """Una fila válida del CSV mínimo (destinatario sintético)."""
    return f"{referencia};{bultos};{codigos};Destinatario Prueba;3000000000;Calle 1;Apartadó"


def importar_relacion(
    s: Session, usuario: uuid.UUID, cuenta: uuid.UUID, *filas: str, ahora: datetime | None = None
) -> RelacionOut:
    """Crea y procesa una relación CSV con las filas dadas (requiere `storage_falso`); queda ABIERTA."""
    datos = ("\r\n".join([CABECERA_CSV, *filas]) + "\r\n").encode()
    creada = relaciones.crear_relacion(
        s,
        principal=principal(usuario, "coordinador"),
        cuenta_id=cuenta,
        datos=datos,
        nombre_archivo="relacion.csv",
        formato="CSV",
        fecha_anunciada=date(2026, 12, 10),
        clave=None,
        ahora=ahora or datetime.now(UTC),
    )
    return relaciones.procesar_relacion(s, creada.relacion.id)


def principal(usuario: uuid.UUID, rol: str = "bodega") -> Principal:
    """Principal interno con un rol (el usuario debe existir con ese rol para registrar eventos)."""
    return Principal(user_id=str(usuario), org_tipo="lucg", org_id=None, roles=[rol])


def poner_foto(storage_falso: Any, cuenta: uuid.UUID, datos: bytes | None = None) -> str:
    """Deja una foto JPEG en el bucket evidencias de la cuenta y devuelve su id (sha256)."""
    datos = datos or JPEG + uuid.uuid4().bytes
    sha = hashlib.sha256(datos).hexdigest()
    storage_falso["evidencias", f"recepcion/{cuenta}/{sha}.jpg"] = datos
    return sha


#: Inicio de un JPEG (firma FF D8 FF) seguido de relleno: basta para las validaciones de la API.
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 60


@pytest.fixture
def usuario_bodega(sesion_lucg: Session) -> uuid.UUID:
    return crear_actor(sesion_lucg, "bodega")


@pytest.fixture
def usuario_coordinador(sesion_lucg: Session) -> uuid.UUID:
    return crear_actor(sesion_lucg, "coordinador")


@pytest.fixture
def usuario_superadmin(sesion_lucg: Session) -> uuid.UUID:
    return crear_actor(sesion_lucg, "superadministrador")
