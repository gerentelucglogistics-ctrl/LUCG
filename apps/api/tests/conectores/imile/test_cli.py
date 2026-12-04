"""CLI del importador IMILE (D-02): mismo servicio que el endpoint y salida solo con id, estado y conteos.

Las pruebas que importan de verdad confirman datos (app.eventos no admite DELETE): cuentas y guías únicas.
"""

import os
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.modules.conectores.imile import cli, lectura, servicio
from app.modules.conectores.imile.columnas import LL_GUIA, LL_HORA
from app.modules.conectores.imile.esquemas import ConteosOut, ImportacionOut
from tests.conectores.imile.conftest import fixture_bytes, hacer_libro
from tests.envios.conftest import crear_contrato, crear_cuenta


@pytest.fixture(scope="module")
def engine_admin() -> Iterator[Engine]:
    engine = create_engine(os.environ["DATABASE_URL_ADMIN"])
    yield engine
    engine.dispose()


@pytest.fixture
def cuenta_confirmada(engine_admin: Engine) -> uuid.UUID:
    """Cuenta ALIADO con contrato vigente, confirmada de verdad (el CLI abre su propia sesión)."""
    with Session(engine_admin) as s:
        cuenta = crear_cuenta(s, f"IMILE cli {uuid.uuid4().hex[:8]}")
        crear_contrato(s, cuenta, {"plazo_dias": 2, "plazo_corte": "fin_de_dia"})
        s.commit()
    return cuenta


def _filas_llegada_unicas(n: int) -> tuple[list[str], list[dict[str, Any]]]:
    _, filas = lectura.leer(fixture_bytes("llegada.xlsx"))
    cabecera = list(filas[0].valores)
    valores = []
    for fila in filas[:n]:
        v = dict(fila.valores)
        v[LL_GUIA] = f"CLI{uuid.uuid4().hex[:12].upper()}"
        valores.append(v)
    return cabecera, valores


def _escribir(tmp_path: Path, cabecera: list[str], valores: list[dict[str, Any]]) -> Path:
    ruta = tmp_path / "llegada.xlsx"
    ruta.write_bytes(hacer_libro(cabecera, [[v.get(c) for c in cabecera] for v in valores]))
    return ruta


def _textos_de_celdas(valores: list[dict[str, Any]]) -> set[str]:
    return {str(x) for v in valores for x in v.values() if isinstance(x, str) and len(x) >= 4}


def test_importa_y_reporta_solo_conteos(
    tmp_path: Path,
    cuenta_confirmada: uuid.UUID,
    storage_falso: dict[str, bytes],
    capsys: pytest.CaptureFixture[str],
) -> None:
    cabecera, valores = _filas_llegada_unicas(2)
    ruta = _escribir(tmp_path, cabecera, valores)

    codigo = cli.main([str(ruta), "--cuenta", str(cuenta_confirmada)])

    salida = capsys.readouterr()
    assert codigo == 0
    assert "COMPLETADA" in salida.out
    assert "creadas=2" in salida.out
    assert "total=2" in salida.out
    linea = salida.out.strip()
    assert linea.startswith("importación ")
    uuid.UUID(linea.split()[1].rstrip(":"))
    for texto in _textos_de_celdas(valores):
        assert texto not in salida.out
        assert texto not in salida.err


def test_fila_con_hora_invalida_sale_con_2(
    tmp_path: Path,
    cuenta_confirmada: uuid.UUID,
    storage_falso: dict[str, bytes],
    capsys: pytest.CaptureFixture[str],
) -> None:
    cabecera, valores = _filas_llegada_unicas(2)
    valores[1][LL_HORA] = "ayer por la tarde"
    ruta = _escribir(tmp_path, cabecera, valores)

    codigo = cli.main([str(ruta), "--cuenta", str(cuenta_confirmada)])

    salida = capsys.readouterr()
    assert codigo == 2
    assert "COMPLETADA_CON_ERRORES" in salida.out
    assert "errores=1" in salida.out
    assert "ayer" not in salida.out + salida.err


def test_archivo_inexistente_sale_con_1_sin_la_ruta(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ruta = tmp_path / "Juan Perez 3001234567.xlsx"
    codigo = cli.main([str(ruta), "--cuenta", str(uuid.uuid4())])
    salida = capsys.readouterr()
    assert codigo == 1
    assert "imile: no se pudo leer el archivo" in salida.err
    assert "Juan Perez" not in salida.err + salida.out


def test_cabecera_desconocida_sale_con_1(
    tmp_path: Path, storage_falso: dict[str, bytes], capsys: pytest.CaptureFixture[str]
) -> None:
    ruta = tmp_path / "otro.xlsx"
    ruta.write_bytes(hacer_libro(["Columna", "Otra"], [["dato privado", "x"]]))
    codigo = cli.main([str(ruta), "--cuenta", str(uuid.uuid4())])
    salida = capsys.readouterr()
    assert codigo == 1
    assert "ARCHIVO_NO_RECONOCIDO" in salida.err
    assert "dato privado" not in salida.err + salida.out


def test_cuenta_sin_contrato_sale_con_1(
    tmp_path: Path, storage_falso: dict[str, bytes], capsys: pytest.CaptureFixture[str]
) -> None:
    cabecera, valores = _filas_llegada_unicas(1)
    ruta = _escribir(tmp_path, cabecera, valores)
    codigo = cli.main([str(ruta), "--cuenta", str(uuid.uuid4())])
    salida = capsys.readouterr()
    assert codigo == 1
    assert "CUENTA_SIN_CONTRATO" in salida.err
    assert storage_falso == {}


def test_cuenta_invalida_sale_con_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([str(tmp_path / "x.xlsx"), "--cuenta", "no-es-uuid"]) == 1
    assert cli.main([]) == 1


def _out(estado: str, error: str | None = None) -> ImportacionOut:
    return ImportacionOut.model_validate(
        {
            "id": uuid.uuid4(),
            "cuenta_id": uuid.uuid4(),
            "conector": "IMILE",
            "tipo": "LLEGADA",
            "sha256": "0" * 64,
            "nombre_archivo": "llegada.xlsx",
            "origen": "CLI",
            "estado": estado,
            "filas_total": None,
            "conteos": ConteosOut(
                creadas=0,
                aplicadas=0,
                repetidas=0,
                conflictos=0,
                errores=0,
                sin_llegada_registrada=0,
                fuera_cobertura=0,
            ),
            "error": error,
            "creado_en": "2026-12-04T12:00:00Z",
            "iniciado_en": None,
            "terminado_en": None,
        }
    )


def test_usa_el_servicio_una_vez_y_fallida_sale_con_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    creada = servicio.ImportacionCreada(importacion=_out("PENDIENTE"), encolar=True)
    llamadas: list[tuple[str, Any]] = []

    def crear(_s: Session, **k: Any) -> servicio.ImportacionCreada:
        llamadas.append(("crear", k))
        return creada

    def procesar(_s: Session, importacion_id: uuid.UUID) -> ImportacionOut:
        llamadas.append(("procesar", importacion_id))
        return _out("FALLIDA", "SHA256_NO_COINCIDE")

    monkeypatch.setattr(servicio, "crear_importacion", crear)
    monkeypatch.setattr(servicio, "procesar_importacion", procesar)
    ruta = tmp_path / "llegada.xlsx"
    ruta.write_bytes(b"contenido")
    cuenta = uuid.uuid4()

    codigo = cli.main([str(ruta), "--cuenta", str(cuenta)])

    salida = capsys.readouterr()
    assert codigo == 1
    assert [n for n, _ in llamadas] == ["crear", "procesar"]
    assert llamadas[1][1] == creada.importacion.id
    k = llamadas[0][1]
    assert (k["cuenta_id"], k["datos"], k["nombre_archivo"]) == (cuenta, b"contenido", "llegada.xlsx")
    assert (k["origen"], k["principal"], k["clave"]) == ("CLI", None, None)
    assert "FALLIDA" in salida.out
    assert "SHA256_NO_COINCIDE" in salida.err
