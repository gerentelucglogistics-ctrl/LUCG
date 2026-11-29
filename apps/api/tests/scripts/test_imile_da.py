"""Pruebas de imile_da.py con Excel sintético."""

import csv
from pathlib import Path

import imile_da as da
import pytest
from openpyxl import Workbook

CAB_LLEGADA = ["Scan Time", "Waybill Number", "Scan Type", "Operator"]
CAB_ENTREGAS = ["Waybill No.", "Delivered time", "DA", "Signer Relationship", "Data source", "Consignee"]


def _guardar(ruta: Path, titulo: str, filas: list[list[object]]) -> Path:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = titulo
    for fila in filas:
        ws.append(fila)
    wb.save(ruta)
    return ruta


def _entregas(ruta: Path) -> Path:
    das = ["Jhon Perez", "jhon  perez", "Desconocido Total", "Jhon Perez"]
    filas: list[list[object]] = [CAB_ENTREGAS]
    for i, d in enumerate(das):
        filas.append(
            [
                f"99900{i}",
                "2026-03-02 10:00:00",
                d,
                "En persona" if i < 3 else "Vecino",
                "Web",
                "Persona Ficticia",
            ]
        )
    return _guardar(ruta, "Delivered", filas)


def test_cabeceras_reconoce_y_cuenta_etiquetas(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ll = _guardar(
        tmp_path / "ll.xlsx", "sheet1", [CAB_LLEGADA, ["2026-03-01", "88800", "Arrive", "Persona Ficticia"]]
    )
    en = _entregas(tmp_path / "en.xlsx")
    assert da.main(["--cabeceras", str(ll), str(en)]) == 0
    salida = capsys.readouterr().out
    assert "sheet1" in salida
    assert "Delivered" in salida
    assert "llegada" in salida
    assert "entregas" in salida
    assert "Signer Relationship" in salida
    assert "En persona: 3" in salida
    assert "Web: 4" in salida
    for prohibido in ("Jhon", "Desconocido", "Persona Ficticia", "99900", "88800"):
        assert prohibido not in salida


def test_repartidores_propone_cruce(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    priv = tmp_path / "priv"
    priv.mkdir()
    lista = priv / "repartidores.csv"
    lista.write_text("nombre\nJohn Pérez\nAna Gómez\n", encoding="utf-8")
    salida = priv / "propuesta.csv"
    en = _entregas(tmp_path / "en.xlsx")
    assert da.main(["--repartidores", str(lista), "--salida", str(salida), str(en)]) == 0
    with salida.open(encoding="utf-8", newline="") as f:
        filas = {r["da_normalizado"]: r for r in csv.DictReader(f)}
    assert set(filas) == {"jhon perez", "desconocido total"}
    assert filas["jhon perez"]["repartidor"] == "John Pérez"
    assert int(filas["jhon perez"]["distancia"]) <= 2
    assert filas["jhon perez"]["variantes"] == "2"
    assert filas["jhon perez"]["filas"] == "3"
    assert filas["jhon perez"]["confirmado"] == ""
    assert filas["desconocido total"]["repartidor"] == ""
    assert filas["desconocido total"]["confirmado"] == ""
    out = capsys.readouterr().out
    assert "DA distintos: 2" in out
    assert "con candidato a distancia <= 2: 1" in out
    assert "sin candidato: 1" in out
    for prohibido in ("Jhon", "jhon", "John", "Desconocido", "desconocido"):
        assert prohibido not in out


def test_rutas_dentro_del_repo(tmp_path: Path) -> None:
    aqui = Path(__file__).resolve().parent
    lista = tmp_path / "rep.csv"
    lista.write_text("nombre\nAna\n", encoding="utf-8")
    en = _entregas(tmp_path / "en.xlsx")
    assert da.main(["--repartidores", str(lista), "--salida", str(aqui / "p_no.csv"), str(en)]) == 1
    assert not (aqui / "p_no.csv").exists()
    (aqui / "rep_no.csv").write_text("nombre\nAna\n", encoding="utf-8")
    try:
        assert (
            da.main(
                ["--repartidores", str(aqui / "rep_no.csv"), "--salida", str(tmp_path / "p.csv"), str(en)]
            )
            == 1
        )
    finally:
        (aqui / "rep_no.csv").unlink()


def test_uso_incorrecto(tmp_path: Path) -> None:
    assert da.main([]) == 2
    assert da.main(["--repartidores", str(tmp_path / "r.csv"), str(tmp_path / "e.xlsx")]) == 2
