"""CLI de leer_etiquetas.py (D-10): códigos por página y comparación con los esperados."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import leer_etiquetas as le
import pytest

from app.modules.etiquetas.codigo import codigo_etiqueta
from app.modules.etiquetas.pdf import DatosEtiqueta, renderizar_etiquetas

GUIA = "LUCG000000777"
CODIGOS = [codigo_etiqueta(GUIA, n) for n in (1, 2)]


def _datos(n: int) -> DatosEtiqueta:
    return DatosEtiqueta(
        codigo=CODIGOS[n - 1],
        posicion=n,
        total=2,
        guia_lucg=GUIA,
        cuenta="Cuenta",
        destinatario="Destinatario",
        telefono="3109876543",
        direccion="Dirección",
        municipio="Turbo",
        operador_razon_social="LUCG LOGISTICS S.A.S.",
        operador_nit=None,
    )


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    ruta = tmp_path / "etiquetas.pdf"
    ruta.write_bytes(
        renderizar_etiquetas(
            [_datos(1), _datos(2)],
            modalidad_legal="SUBCONTRATISTA",
            creado_en=datetime(2026, 12, 11, tzinfo=UTC),
        )
    )
    return ruta


def _esperados(tmp_path: Path, codigos: list[str]) -> Path:
    ruta = tmp_path / "esperados.txt"
    ruta.write_text("\n".join(codigos) + "\n", encoding="utf-8")
    return ruta


def test_lista_los_codigos_por_pagina(pdf: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert le.main([str(pdf)]) == 0
    lineas = capsys.readouterr().out.splitlines()
    assert lineas == [
        f"1\tCode128\t{CODIGOS[0]}",
        f"1\tQRCode\t{CODIGOS[0]}",
        f"2\tCode128\t{CODIGOS[1]}",
        f"2\tQRCode\t{CODIGOS[1]}",
    ]


def test_esperados_completos_sale_0(pdf: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert le.main([str(pdf), "--dpi", "300", "--esperados", str(_esperados(tmp_path, CODIGOS))]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 4


def test_codigo_esperado_de_mas_sale_1(pdf: Path, tmp_path: Path) -> None:
    esperados = _esperados(tmp_path, [*CODIGOS, codigo_etiqueta(GUIA, 3)])
    assert le.main([str(pdf), "--esperados", str(esperados)]) == 1


def test_codigo_leido_que_sobra_sale_1(pdf: Path, tmp_path: Path) -> None:
    assert le.main([str(pdf), "--esperados", str(_esperados(tmp_path, CODIGOS[:1]))]) == 1


def test_pagina_sin_los_dos_codigos_iguales_sale_1(
    pdf: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(le, "leer_etiquetas", lambda _d, _dpi: [{("Code128", CODIGOS[0])}])
    assert le.main([str(pdf), "--esperados", str(_esperados(tmp_path, CODIGOS[:1]))]) == 1


def test_sin_argumentos_sale_2() -> None:
    assert le.main([]) == 2


def test_pdf_inexistente_sale_2(tmp_path: Path) -> None:
    assert le.main([str(tmp_path / "no-existe.pdf")]) == 2
