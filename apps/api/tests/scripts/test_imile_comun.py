"""Pruebas de las funciones comunes de las herramientas IMILE (solo datos sintéticos)."""

import re
import subprocess
import uuid
from datetime import datetime
from pathlib import Path

import imile_comun
import pytest
from imile_comun import (
    Fallo,
    dentro_del_repo,
    desplazar,
    ejecutar,
    hash_contenido,
    normalizar,
    seudonimo_digitos,
    seudonimo_uuid,
)

from tests.scripts.conftest import guardar

CLAVE = b"x" * 32
OTRA = b"y" * 32


def test_normalizar_regla_5() -> None:
    assert normalizar("  Jhón   PÉREZ ") == "jhon perez"


def test_seudonimo_digitos_determinista_y_con_clave() -> None:
    a = seudonimo_digitos(CLAVE, "guia", "1234567890123")
    assert a == seudonimo_digitos(CLAVE, "guia", "1234567890123")
    assert a != seudonimo_digitos(OTRA, "guia", "1234567890123")
    assert a != seudonimo_digitos(CLAVE, "pedido", "1234567890123")


def test_seudonimo_digitos_conserva_formato() -> None:
    r = seudonimo_digitos(CLAVE, "guia", "CO-123")
    assert re.fullmatch(r"CO-\d{3}", r)
    assert len(seudonimo_digitos(CLAVE, "guia", "98765")) == 5


def test_seudonimo_digitos_10_digitos_nunca_empieza_por_3() -> None:
    valores = [str(3000000000 + i) for i in range(250)] + [str(1000000000 + i) for i in range(250)]
    for v in valores:
        r = seudonimo_digitos(CLAVE, "x", v)
        assert len(r) == 10
        assert r.isdigit()
        assert not r.startswith("3")


def test_seudonimo_digitos_13_digitos_puede_empezar_por_cualquiera() -> None:
    iniciales = {seudonimo_digitos(CLAVE, "guia", str(1000000000000 + i))[0] for i in range(300)}
    assert "3" in iniciales


def test_seudonimo_uuid_formato_y_determinismo() -> None:
    original = "3F2504E0-4F89-11D3-9A0C-0305E82C3301"
    r = seudonimo_uuid(CLAVE, original)
    assert r == seudonimo_uuid(CLAVE, original)
    assert r != original
    assert r.isupper()
    assert str(uuid.UUID(r)).upper() == r
    minus = seudonimo_uuid(CLAVE, original.lower())
    assert minus.islower()
    assert len(minus) == 36


def test_desplazar_centinelas_intactos() -> None:
    assert desplazar(CLAVE, "") == ""
    assert desplazar(CLAVE, None) is None
    assert desplazar(CLAVE, "0.00000,0.00000") == "0.00000,0.00000"


def test_desplazar_acotado_y_estable() -> None:
    r1 = desplazar(CLAVE, "6.12345,-76.12345")
    r2 = desplazar(CLAVE, "6.123450,-76.123450")
    assert r1 is not None
    assert r2 is not None
    lat, lng = (float(p) for p in r1.split(","))
    assert abs(lat - 6.12345) < 0.003 + 1e-9
    assert abs(lng + 76.12345) < 0.003 + 1e-9
    # mismo desplazamiento relativo (los decimales distintos solo cambian el redondeo)
    lat2, lng2 = (float(p) for p in r2.split(","))
    assert abs(lat - lat2) < 1e-5
    assert abs(lng - lng2) < 1e-5


def test_desplazar_coordenadas_distintas_desplazamientos_distintos() -> None:
    a = desplazar(CLAVE, "6.12345,-76.12345")
    b = desplazar(CLAVE, "6.22345,-76.22345")
    assert a is not None
    assert b is not None
    da = (float(a.split(",")[0]) - 6.12345, float(a.split(",")[1]) + 76.12345)
    db = (float(b.split(",")[0]) - 6.22345, float(b.split(",")[1]) + 76.22345)
    assert da != db


def test_hash_contenido_estable_y_sensible_al_tipo(tmp_path: Path) -> None:
    filas: list[list[object]] = [["a", "b"], [1, datetime(2026, 1, 2, 3, 4, 5)]]
    h1 = hash_contenido(guardar(tmp_path / "1.xlsx", "sheet1", filas))
    h2 = hash_contenido(guardar(tmp_path / "2.xlsx", "sheet1", filas))
    assert h1 == h2
    cambiado: list[list[object]] = [["a", "b"], ["1", datetime(2026, 1, 2, 3, 4, 5)]]
    assert hash_contenido(guardar(tmp_path / "3.xlsx", "sheet1", cambiado)) != h1


def test_dentro_del_repo(tmp_path: Path) -> None:
    aqui = Path(__file__).resolve()
    assert dentro_del_repo(aqui)
    assert dentro_del_repo(aqui.parents[2])
    assert not dentro_del_repo(tmp_path / "x.xlsx")


@pytest.mark.parametrize(
    "error",
    [subprocess.CalledProcessError(128, ["git"]), FileNotFoundError("git")],
)
def test_dentro_del_repo_sin_git_falla_cerrado(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def falla(*_a: object, **_k: object) -> None:
        raise error

    monkeypatch.setattr(imile_comun.subprocess, "run", falla)
    with pytest.raises(Fallo):
        dentro_del_repo(tmp_path / "x.xlsx")
    assert ejecutar(lambda: int(dentro_del_repo(tmp_path / "x.xlsx"))) == 1
