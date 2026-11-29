"""Pruebas del anonimizador IMILE con Excel sintético (nombres ficticios evidentes)."""

import csv
from datetime import datetime
from pathlib import Path

import imile_anonimizar as an
import pytest
from imile_comun import CREADOR, hash_contenido, normalizar
from openpyxl import Workbook, load_workbook

CLAVE = b"x" * 32
OTRA = b"y" * 32

CAB_LLEGADA = [
    "Scan Time",
    "Waybill Number",
    "UUID",
    "Scan Type",
    "Client Code",
    "Client Name",
    "Destination City",
    "Consignee ZipCode",
    "Operator",
]
CAB_ENTREGAS = [
    "Waybill No.",
    "Order No.",
    "Delivered time",
    "DA",
    "Recipient City",
    "Consignee",
    "Signer Name",
    "Signer Relationship",
    "Feedback coordinates",
    "POD Shoot Coordinate",
    "Data source",
    "Operate Device",
    "Offline Delivered time",
    "POD Source",
]
GUIAS = [1234567890123 + i for i in range(5)]


def _guardar(ruta: Path, titulo: str, filas: list[list[object]]) -> Path:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = titulo
    for fila in filas:
        ws.append(fila)
    wb.save(ruta)
    return ruta


def _llegada(ruta: Path) -> Path:
    filas: list[list[object]] = [CAB_LLEGADA]
    for i, g in enumerate(GUIAS):
        filas.append(
            [
                datetime(2026, 3, 1, 8, i),
                str(g),
                f"3F2504E0-4F89-11D3-9A0C-0305E82C33{i:02d}",
                "Arrive",
                "TEMU",
                "Temu Ficticio",
                "Apartadó",
                "057840",
                "Persona Ficticia Uno" if i % 2 == 0 else None,
            ]
        )
    return _guardar(ruta, "sheet1", filas)


def _entregas(ruta: Path, da: tuple[str, str] = ("Jhon Perez", "jhon  perez")) -> Path:
    filas: list[list[object]] = [CAB_ENTREGAS]
    for i, g in enumerate(GUIAS):
        firmante = "Persona Ficticia Dos"
        filas.append(
            [
                str(g),
                int(f"98765{i:05d}"),
                datetime(2026, 3, 2 + i % 2, 10, i),
                da[i % 2],
                "Apartadó",
                firmante,
                firmante,
                "En persona",
                "7.12345,-76.65432" if i else "0.00000,0.00000",
                "" if i == 2 else "7.12399,-76.65499",
                "REDeliveryApp",
                f"DISPOSITIVO{i:03d}",
                None,
                "APP",
            ]
        )
    return _guardar(ruta, "Delivered", filas)


def _correr(
    tmp_path: Path,
    original: Path,
    salida: Path,
    clave: bytes = CLAVE,
    extra: list[str] | None = None,
) -> int:
    ruta_clave = tmp_path / "priv" / "clave.bin"
    ruta_clave.parent.mkdir(exist_ok=True)
    ruta_clave.write_bytes(clave)
    argv = [
        "--clave",
        str(ruta_clave),
        "--alias",
        str(tmp_path / "priv" / "alias.csv"),
        *(extra or []),
        str(original),
        str(salida),
    ]
    return an.main(argv)


def _filas(ruta: Path) -> list[tuple[object, ...]]:
    wb = load_workbook(ruta)
    return [tuple(c for c in fila) for fila in wb.worksheets[0].iter_rows(values_only=True)]


def test_determinista_y_dependiente_de_la_clave(tmp_path: Path) -> None:
    orig = _llegada(tmp_path / "ll.xlsx")
    assert _correr(tmp_path, orig, tmp_path / "a.xlsx") == 0
    assert _correr(tmp_path, orig, tmp_path / "b.xlsx") == 0
    assert hash_contenido(tmp_path / "a.xlsx") == hash_contenido(tmp_path / "b.xlsx")
    assert _correr(tmp_path, orig, tmp_path / "c.xlsx", clave=OTRA) == 0
    guias_a = [f[1] for f in _filas(tmp_path / "a.xlsx")[1:]]
    guias_c = [f[1] for f in _filas(tmp_path / "c.xlsx")[1:]]
    assert guias_a != guias_c


def test_misma_guia_entre_archivos_e_inyectiva(tmp_path: Path) -> None:
    assert _correr(tmp_path, _llegada(tmp_path / "ll.xlsx"), tmp_path / "ll_a.xlsx") == 0
    assert _correr(tmp_path, _entregas(tmp_path / "en.xlsx"), tmp_path / "en_a.xlsx") == 0
    guias_ll = [f[1] for f in _filas(tmp_path / "ll_a.xlsx")[1:]]
    guias_en = [f[0] for f in _filas(tmp_path / "en_a.xlsx")[1:]]
    assert guias_ll == guias_en
    assert len(set(guias_ll)) == len(GUIAS)
    assert not set(guias_ll) & {str(g) for g in GUIAS}


def test_cabecera_desconocida_falla_cerrado(tmp_path: Path) -> None:
    orig = _guardar(tmp_path / "x.xlsx", "sheet1", [[*CAB_LLEGADA, "Columna Nueva"], ["a"] * 10])
    salida = tmp_path / "salida.xlsx"
    assert _correr(tmp_path, orig, salida) == 1
    assert not salida.exists()


def test_rutas_privadas_o_de_salida_dentro_del_repo(tmp_path: Path) -> None:
    aqui = Path(__file__).resolve().parent
    orig = _llegada(tmp_path / "ll.xlsx")
    # original dentro del repo
    assert _correr(tmp_path, aqui / "orig_no.xlsx", tmp_path / "s.xlsx") == 1
    # salida dentro del repo y fuera de fixtures/imile
    salida = aqui / "salida_no.xlsx"
    assert _correr(tmp_path, orig, salida) == 1
    assert not salida.exists()
    # clave dentro del repo
    assert (
        an.main(
            [
                "--clave",
                str(aqui / "k.bin"),
                "--alias",
                str(tmp_path / "a.csv"),
                str(orig),
                str(tmp_path / "s.xlsx"),
            ]
        )
        == 1
    )
    # alias dentro del repo
    ruta_clave = tmp_path / "k.bin"
    ruta_clave.write_bytes(CLAVE)
    assert (
        an.main(
            ["--clave", str(ruta_clave), "--alias", str(aqui / "a.csv"), str(orig), str(tmp_path / "s.xlsx")]
        )
        == 1
    )
    assert not (aqui / "a.csv").exists()


def test_salida_permitida_en_fixtures() -> None:
    fixtures = Path(__file__).resolve().parents[1] / "fixtures" / "imile"
    assert an.salida_permitida(fixtures / "llegada.xlsx")
    assert not an.salida_permitida(fixtures.parent / "llegada.xlsx")


def test_conserva_vacios_centinelas_horas_y_tipos(tmp_path: Path) -> None:
    orig = _entregas(tmp_path / "en.xlsx")
    assert _correr(tmp_path, orig, tmp_path / "en_a.xlsx") == 0
    antes = _filas(orig)
    despues = _filas(tmp_path / "en_a.xlsx")
    assert despues[0] == antes[0]
    for a, d in zip(antes[1:], despues[1:], strict=True):
        assert d[2] == a[2]  # Delivered time intacto (datetime)
        assert isinstance(d[2], datetime)
        assert d[4] == a[4]  # ciudad
        assert d[7] == a[7]  # Signer Relationship
        assert isinstance(d[1], int)  # Order No. conserva el tipo entero
        assert d[1] != a[1]
        assert d[12] is None  # Offline Delivered time vacío
        assert d[5] == d[6]  # Consignee == Signer Name
        assert d[5] != a[5]
    assert despues[1][8] == "0.00000,0.00000"
    assert despues[3][9] in (None, "")  # coordenada vacía sigue vacía
    assert despues[2][8] != antes[2][8]


def test_columna_vaciar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(an, "COLUMNAS_VACIAR", {"Consignee Phone"})
    orig = _guardar(
        tmp_path / "x.xlsx",
        "Delivered",
        [
            [*CAB_ENTREGAS, "Consignee Phone"],
            *[[str(i)] + [None] * 13 + ["Telefono Ficticio"] for i in range(3)],
        ],
    )
    assert _correr(tmp_path, orig, tmp_path / "s.xlsx") == 0
    assert all(f[-1] is None for f in _filas(tmp_path / "s.xlsx")[1:])


def test_metadatos_de_la_salida(tmp_path: Path) -> None:
    assert _correr(tmp_path, _llegada(tmp_path / "ll.xlsx"), tmp_path / "s.xlsx") == 0
    wb = load_workbook(tmp_path / "s.xlsx")
    assert wb.sheetnames == ["sheet1"]
    assert wb.properties.creator == CREADOR
    assert not wb.properties.lastModifiedBy
    assert wb.properties.description == f"contenido:{hash_contenido(tmp_path / 's.xlsx')}"


def test_equivalencias_variantes_con_deformacion(tmp_path: Path) -> None:
    orig = _entregas(tmp_path / "en.xlsx")
    eq = tmp_path / "priv" / "equivalencias.csv"
    eq.parent.mkdir(exist_ok=True)
    eq.write_text("da_normalizado,repartidor,confirmado\njhon perez,Jhon Perez,si\n", encoding="utf-8")
    assert _correr(tmp_path, orig, tmp_path / "s.xlsx", extra=["--equivalencias", str(eq)]) == 0
    das = [f[3] for f in _filas(tmp_path / "s.xlsx")[1:]]
    assert len(set(das)) == 2
    assert len({normalizar(str(d)) for d in das}) == 1
    assert "Jhon" not in "".join(str(d) for d in das)


def test_verificar(tmp_path: Path) -> None:
    orig = _entregas(tmp_path / "en.xlsx")
    assert _correr(tmp_path, orig, tmp_path / "s.xlsx") == 0
    nombres = tmp_path / "priv" / "nombres.txt"
    assert nombres.exists()
    assert an.main(["--verificar", str(nombres), str(tmp_path / "s.xlsx")]) == 0
    assert an.main(["--verificar", str(nombres), str(orig)]) == 1


def test_colision_forzada(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(an, "seudonimo_digitos", lambda _c, _e, v: "9" * len(v))
    salida = tmp_path / "s.xlsx"
    assert _correr(tmp_path, _llegada(tmp_path / "ll.xlsx"), salida) == 1
    assert not salida.exists()


def test_no_imprime_valores_originales(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    orig = _entregas(tmp_path / "en.xlsx")
    assert _correr(tmp_path, orig, tmp_path / "s.xlsx") == 0
    assert an.main(["--verificar", str(tmp_path / "priv" / "nombres.txt"), str(orig)]) == 1
    capturado = capsys.readouterr()
    for prohibido in ("Persona Ficticia", "Jhon", "jhon", "1234567890123", "DISPOSITIVO"):
        assert prohibido not in capturado.out + capturado.err


def test_alias_secuenciales_y_reutilizados(tmp_path: Path) -> None:
    assert (
        _correr(
            tmp_path, _entregas(tmp_path / "en.xlsx", ("Ana Ficticia", "Beto Ficticio")), tmp_path / "s.xlsx"
        )
        == 0
    )
    das = {f[3] for f in _filas(tmp_path / "s.xlsx")[1:]}
    assert das == {"Repartidor 01", "Repartidor 02"}
    with (tmp_path / "priv" / "alias.csv").open(encoding="utf-8", newline="") as f:
        filas = list(csv.DictReader(f))
    assert {"espacio", "valor_normalizado", "alias"} == set(filas[0])
    assert (
        _correr(
            tmp_path, _entregas(tmp_path / "en.xlsx", ("Ana Ficticia", "Beto Ficticio")), tmp_path / "s2.xlsx"
        )
        == 0
    )
    assert {f[3] for f in _filas(tmp_path / "s2.xlsx")[1:]} == das


def test_generar_clave(tmp_path: Path) -> None:
    ruta = tmp_path / "priv" / "clave.bin"
    ruta.parent.mkdir()
    assert an.main(["--generar-clave", str(ruta)]) == 0
    assert len(ruta.read_bytes()) == 32
    assert an.main(["--generar-clave", str(ruta)]) == 1  # existe
    aqui = Path(__file__).resolve().parent
    assert an.main(["--generar-clave", str(aqui / "clave_no.bin")]) == 1
    assert not (aqui / "clave_no.bin").exists()


def test_uso_incorrecto(tmp_path: Path) -> None:
    assert an.main([]) == 2
    assert an.main([str(tmp_path / "solo_uno.xlsx")]) == 2
