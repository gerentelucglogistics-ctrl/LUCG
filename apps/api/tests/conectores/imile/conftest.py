"""Funciones auxiliares del conector IMILE.

Las fixtures (`sesion_lucg`, `engine_lucg`, `clave_servicio`, `engine_admin`, `cuenta_imile`,
`cuenta_confirmada` y `storage_falso`) viven en tests/conftest.py para que tests/envios y tests/conectores las
vean sin importar fixtures entre carpetas. Aquí hay funciones normales, que sí se importan, y los datos de
calidad compartidos por módulo (`datos_calidad`, `con_hallazgos`). Las pruebas con `sesion_lucg` terminan en
rollback; las que confirman de verdad (worker, CLI, API real) usan cuentas y guías únicas porque
`app.eventos` no admite DELETE y lo confirmado se queda en la base local.
"""

import uuid
from dataclasses import dataclass
from datetime import date
from functools import cache
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook
from sqlalchemy import Connection, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.modules.conectores.imile import lectura, servicio
from app.modules.conectores.imile.calidad_servicio import dias_con_entregas, recalcular_dia
from app.modules.conectores.imile.esquemas import ImportacionOut
from tests.fabricas import crear_cuenta_imile, fijar_contexto, sesion_en

FIXTURES = Path(__file__).parents[2] / "fixtures" / "imile"


def fixture_bytes(nombre: str) -> bytes:
    """Bytes de una fixture anonimizada de tests/fixtures/imile (p. ej. `llegada.xlsx`)."""
    return (FIXTURES / nombre).read_bytes()


def hacer_libro(cabecera: list[str], filas: list[list[Any]]) -> bytes:
    """Libro xlsx en memoria con una hoja `sheet1`: la cabecera en la fila 1 y los datos desde la fila 2."""
    libro = Workbook()
    hoja = libro.active
    assert hoja is not None
    hoja.title = "sheet1"
    hoja.append(cabecera)
    for fila in filas:
        hoja.append(fila)
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()


def importar_bytes(s: Session, cuenta: uuid.UUID, datos: bytes) -> ImportacionOut:
    """Crea la importación (origen CLI, sin principal ni clave) y la procesa en la misma sesión.

    Requiere la fixture `storage_falso` activa: el original se sube a Storage antes de procesar.
    """
    imp = servicio.crear_importacion(
        s,
        cuenta_id=cuenta,
        datos=datos,
        nombre_archivo="archivo.xlsx",
        origen="CLI",
        principal=None,
        clave=None,
    ).importacion
    return servicio.procesar_importacion(s, imp.id)


def importar_fixture(s: Session, cuenta: uuid.UUID, nombre: str) -> ImportacionOut:
    """Importa una fixture anonimizada de tests/fixtures/imile (requiere `storage_falso`)."""
    return importar_bytes(s, cuenta, fixture_bytes(nombre))


def importar_todas(s: Session, cuenta: uuid.UUID, *nombres: str) -> list[ImportacionOut]:
    """Importa varias fixtures en orden (requiere `storage_falso` o `storage_compartido`)."""
    return [importar_fixture(s, cuenta, nombre) for nombre in nombres]


@cache
def _leida(nombre: str) -> tuple[tuple[str, ...], tuple[dict[str, Any], ...]]:
    _, filas = lectura.leer(fixture_bytes(nombre))
    return tuple(filas[0].valores), tuple(dict(f.valores) for f in filas)


def valores_fila(nombre: str, i: int = 0) -> dict[str, Any]:
    """Copia de los valores (por nombre de columna) de la fila `i` de datos de la fixture `nombre`."""
    return dict(_leida(nombre)[1][i])


def libro_de(nombre: str, filas: list[dict[str, Any]]) -> bytes:
    """Libro con la cabecera de la fixture `nombre` y las filas dadas (valores por nombre de columna)."""
    cabecera = list(_leida(nombre)[0])
    return hacer_libro(cabecera, [[f.get(c) for c in cabecera] for f in filas])


DATO_PERSONAL = "Juan Perez 3001234567"


def error_de_base(*_: object, **__: object) -> None:
    """OperationalError de SQLAlchemy con parámetros ligados: su str() los incluye."""
    raise OperationalError("select :firmante", {"firmante": DATO_PERSONAL}, Exception("conexión perdida"))


# --- datos de calidad compartidos por módulo ---------------------------------------------------------

ARCHIVOS_FIXTURES = ("llegada.xlsx", "entregas_dia.xlsx", "entregas_mes.xlsx")


def recalcular_todo(s: Session, cuenta: uuid.UUID) -> list[date]:
    """Recalcula cada día con entregas de la cuenta y devuelve esos días."""
    dias = dias_con_entregas(s, cuenta)
    for dia in dias:
        recalcular_dia(s, cuenta, dia)
    return dias


def foto_eventos_y_marcas(s: Session, cuenta: uuid.UUID) -> tuple[Any, ...]:
    """Huella de los eventos (id y payload) y de las marcas de los envíos de la cuenta."""
    fijar_contexto(s, "lucg", None, ["coordinador"])
    eventos = s.execute(
        text(
            "select count(*), md5(string_agg(id::text || payload::text, ',' order by id))"
            " from app.eventos where cuenta_id = :c"
        ),
        {"c": cuenta},
    ).one()
    marcas = s.execute(
        text("select array_agg(marcas::text order by id) from app.envios where cuenta_id = :c"),
        {"c": cuenta},
    ).scalar_one()
    return (*eventos, marcas)


@dataclass(frozen=True)
class DatosCalidad:
    """Cuenta con las tres fixtures importadas y todos sus días recalculados (transacción del módulo)."""

    cuenta: uuid.UUID
    dias: list[date]
    foto_antes_de_recalcular: tuple[Any, ...]


@pytest.fixture(scope="module")
def datos_calidad(conexion_compartida: Connection, storage_compartido: dict[str, bytes]) -> DatosCalidad:
    """Importa y recalcula una vez por módulo; las pruebas lo leen con `sesion_compartida` (savepoint)."""
    with sesion_en(conexion_compartida) as s:
        cuenta = crear_cuenta_imile(s)
        importar_todas(s, cuenta, *ARCHIVOS_FIXTURES)
        foto = foto_eventos_y_marcas(s, cuenta)
        dias = recalcular_todo(s, cuenta)
    return DatosCalidad(cuenta, dias, foto)


@pytest.fixture(scope="module")
def con_hallazgos(datos_calidad: DatosCalidad) -> uuid.UUID:
    """Cuenta de `datos_calidad` (con hallazgos); el contexto de cada prueba es el de coordinador."""
    return datos_calidad.cuenta


# --- cierre de mes sin bloqueos ------------------------------------------------------------------------

MOTIVO_SIN_BLOQUEOS = "Prueba: DA resuelto para cerrar el mes"


def despejar_bloqueos_cierre(s: Session) -> None:
    """Quita los bloqueos de D-09 de TODAS las cuentas visibles, dentro de la transacción de la prueba.

    El cierre es global y la base local guarda cuentas confirmadas por otras pruebas (worker, CLI) con DA
    sin confirmar o importaciones a medias. Aquí, solo en el savepoint de la prueba (se revierte): cada DA con
    entregas sin equivalencia confirmada queda NO_LIQUIDABLE y cada importación en curso, FALLIDA. Las
    equivalencias ya confirmadas no cambian.
    """
    s.execute(
        text(
            "insert into app.equivalencias_repartidor (cuenta_id, nombre_externo_normalizado, repartidor_id,"
            " confirmado, motivo, confirmado_en)"
            " select distinct v.cuenta_id, v.payload ->> 'da_normalizado', null::uuid, true, :m, now()"
            " from app.eventos v where v.tipo = 'IMILE_ENTREGA'"
            " and coalesce(v.payload ->> 'da_normalizado', '') <> ''"
            " on conflict (cuenta_id, nombre_externo_normalizado) do update"
            " set confirmado = true, repartidor_id = null, motivo = excluded.motivo, confirmado_en = now()"
            " where not app.equivalencias_repartidor.confirmado"
        ),
        {"m": MOTIVO_SIN_BLOQUEOS},
    )
    s.execute(
        text(
            "update app.importaciones set estado = 'FALLIDA', error = 'prueba'"
            " where estado in ('PENDIENTE', 'PROCESANDO')"
        )
    )
