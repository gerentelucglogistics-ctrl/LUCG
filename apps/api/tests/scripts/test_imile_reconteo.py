"""Pruebas de imile_reconteo.py con Excel sintéticos."""

import json
import uuid
from pathlib import Path
from typing import Any

import imile_reconteo as rc
import pytest

from tests.scripts.conftest import guardar

CAB_LLEGADA = ["Scan Time", "Waybill Number", "Scan Type", "Destination City"]
CAB_ENTREGAS = ["Waybill No.", "Delivered time", "DA", "Recipient City"]


def _entregas(ruta: Path, filas: list[list[object]]) -> Path:
    return guardar(ruta, "sheet1", [CAB_ENTREGAS, *filas])


def _llegadas(ruta: Path, filas: list[tuple[str, str]]) -> Path:
    return guardar(ruta, "sheet1", [CAB_LLEGADA, *[[h, g, "Llegar", "Apartadó"] for g, h in filas]])


def _equiv(ruta: Path) -> Path:
    ruta.write_text(
        "nombre,tipo_documento,numero_documento,da,no_liquidable_motivo\n"
        "Ana Ruiz,,,ana r,\n"
        ",,,x,NO_REPARTIDOR\n",
        encoding="utf-8",
    )
    return ruta


def _contar(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    entregas: list[list[object]],
    llegadas: list[tuple[str, str]] | None = None,
    periodo: str = "2026-11",
) -> tuple[int, str, dict[str, Any]]:
    priv = tmp_path / "priv"
    priv.mkdir(exist_ok=True)
    argv = ["contar", "--entregas", str(_entregas(tmp_path / "en.xlsx", entregas)), "--periodo", periodo]
    if llegadas is not None:
        argv += ["--llegada", str(_llegadas(tmp_path / "ll.xlsx", llegadas))]
    argv += ["--equivalencias", str(_equiv(priv / "eq.csv")), "--salida", str(priv / "r.json")]
    codigo = rc.main(argv)
    salida = capsys.readouterr().out
    detalle = json.loads((priv / "r.json").read_text(encoding="utf-8")) if (priv / "r.json").exists() else {}
    return codigo, salida, detalle


ENTREGAS_BASE: list[list[object]] = [
    ["G1", "2026-11-03 10:00:00", "Ana R", "Apartadó"],
    ["G2", "2026-11-10 11:00:00", "ana  r", "Turbo"],
    ["G3", "2026-11-30 23:00:00", "X", "Turbo"],
    ["G4", "2026-12-01 00:30:00", "Ana R", "Turbo"],
    ["G5", "2026-11-12 09:00:00", "Desconocido", "Turbo"],
]


def test_entregas_del_mes_y_borde(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    codigo, out, det = _contar(tmp_path, capsys, ENTREGAS_BASE)
    assert codigo == 0
    assert "reconteo: entregas=4 " in out
    assert det["entregas"] == 4  # G4 (2026-12-01 00:30 Bogotá) queda fuera


def test_horas_distintas_cuenta_una_vez(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    filas = [*ENTREGAS_BASE, ["G1", "2026-11-04 10:00:00", "Ana R", "Apartadó"]]
    _, out, det = _contar(tmp_path, capsys, filas)
    assert "entregas=4 " in out
    assert det["guias_con_horas_distintas"] == 1


def test_clases_por_repartidor(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _, out, det = _contar(tmp_path, capsys, ENTREGAS_BASE)
    assert det["por_repartidor"] == {"ana ruiz": {"nombre": "Ana Ruiz", "liquidables": 2}}
    assert det["no_liquidables"] == {"das": 1, "entregas": 1}
    assert det["pendientes"] == {"das": 1, "entregas": 1}
    assert "repartidores=1 das_sin_equivalencia=1" in out
    assert det["por_municipio"] == {"apartado": 1, "turbo": 3}
    assert det["municipio_disponible"] is True


def test_stdout_sin_nombres(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _, out, _ = _contar(tmp_path, capsys, ENTREGAS_BASE, [("G1", "2026-11-01 10:00:00")])
    for prohibido in ("Ana", "ana", "Desconocido", "G1", "G2", "Turbo", "Apartad"):
        assert prohibido not in out


def test_salida_dentro_del_repo(tmp_path: Path) -> None:
    aqui = Path(__file__).resolve().parent / "no_debe_existir.json"
    en = _entregas(tmp_path / "en.xlsx", ENTREGAS_BASE)
    assert rc.main(["contar", "--entregas", str(en), "--periodo", "2026-11", "--salida", str(aqui)]) == 1
    assert not aqui.exists()


def test_equivalencias_dentro_del_repo(tmp_path: Path) -> None:
    eq = Path(__file__).resolve().parent / "eq.csv"
    en = _entregas(tmp_path / "en.xlsx", ENTREGAS_BASE)
    assert rc.main(["contar", "--entregas", str(en), "--periodo", "2026-11", "--equivalencias", str(eq)]) == 1


def test_periodo_invalido_y_uso(tmp_path: Path) -> None:
    en = _entregas(tmp_path / "en.xlsx", ENTREGAS_BASE)
    assert rc.main(["contar", "--entregas", str(en), "--periodo", "2026-13"]) == 1
    assert rc.main(["contar"]) == 2


def test_sin_equivalencias_todo_pendiente(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    en = _entregas(tmp_path / "en.xlsx", ENTREGAS_BASE)
    assert rc.main(["contar", "--entregas", str(en), "--periodo", "2026-11"]) == 0
    assert "repartidores=0 das_sin_equivalencia=3" in capsys.readouterr().out


def _corte(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    llegadas: list[tuple[str, str]],
    entregas: list[list[object]],
) -> dict[str, Any]:
    return _contar(tmp_path, capsys, entregas, llegadas)[2]


def test_llegada_sin_entrega_vence_el_ultimo_dia(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    det = _corte(tmp_path, capsys, [("A", "2026-11-28 10:00:00")], [])
    assert (det["pendientes_al_corte"], det["vencidos"]) == (1, 1)


def test_entrega_despues_del_corte_es_pendiente_y_vencida(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    det = _corte(
        tmp_path, capsys, [("A", "2026-11-28 10:00:00")], [["A", "2026-12-02 10:00:00", "ana r", "T"]]
    )
    assert (det["pendientes_al_corte"], det["vencidos"], det["tarde"], det["entregas"]) == (1, 1, 0, 0)


def test_entrega_tarde_del_mes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    det = _corte(
        tmp_path, capsys, [("A", "2026-11-01 10:00:00")], [["A", "2026-11-04 10:00:00", "ana r", "T"]]
    )
    assert (det["tarde"], det["pendientes_al_corte"]) == (1, 0)


def test_entrega_en_plazo_no_es_tarde(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    det = _corte(
        tmp_path, capsys, [("A", "2026-11-01 10:00:00")], [["A", "2026-11-03 23:58:00", "ana r", "T"]]
    )
    assert det["tarde"] == 0


def test_llegada_posterior_al_corte_queda_fuera(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    det = _corte(tmp_path, capsys, [("A", "2026-12-01 08:00:00")], [])
    assert (det["pendientes_al_corte"], det["vencidos"]) == (0, 0)


def test_pendiente_dentro_de_plazo_no_vencido(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    det = _corte(tmp_path, capsys, [("A", "2026-11-29 10:00:00")], [])
    assert (det["pendientes_al_corte"], det["vencidos"]) == (1, 0)


def test_entrega_sin_llegada_no_es_tarde(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    det = _corte(tmp_path, capsys, [], [["A", "2026-11-04 10:00:00", "ana r", "T"]])
    assert (det["tarde"], det["vencidos"], det["entregas"]) == (0, 0, 1)


# ---- comparar ----


def _recuento(tmp_path: Path, liquidables: int = 5) -> str:
    ruta = tmp_path / "priv" / "rec.json"
    ruta.parent.mkdir(exist_ok=True)
    ruta.write_text(
        json.dumps(
            {
                "entregas": 9,
                "vencidos": 2,
                "tarde": 1,
                "pendientes_al_corte": 3,
                "por_repartidor": {"ana ruiz": {"nombre": "Ana Ruiz", "liquidables": liquidables}},
                "no_liquidables": {"das": 1, "entregas": 3},
                "pendientes": {"das": 0, "entregas": 0},
            }
        ),
        encoding="utf-8",
    )
    return str(ruta)


def _liq(
    tmp_path: Path,
    liquidadas: int,
    sin_tarifa: int,
    por_generar: int,
    anterior: int = 0,
    pend: tuple[int, int] = (0, 0),
) -> str:
    ruta = tmp_path / "priv" / "liq.json"
    ruta.parent.mkdir(exist_ok=True)
    ruta.write_text(
        json.dumps(
            {
                "por_repartidor": [
                    {
                        "nombre": "ANA  Ruiz",
                        "entregas_liquidadas": liquidadas,
                        "entregas_sin_tarifa": sin_tarifa,
                        "entregas_por_generar": por_generar,
                        "de_periodo_anterior": anterior,
                    }
                ],
                "no_liquidables": {"das": 1, "entregas": 3},
                "pendientes": {"das": pend[0], "entregas": pend[1]},
            }
        ),
        encoding="utf-8",
    )
    return str(ruta)


@pytest.mark.parametrize(
    ("clases", "esperado"), [((0, 5, 0), 0), ((3, 2, 0), 0), ((2, 1, 2), 0), ((0, 4, 0), 1)]
)
def test_comparar_contrato_por_repartidor(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], clases: tuple[int, int, int], esperado: int
) -> None:
    codigo = rc.main(
        ["comparar", "--reconteo", _recuento(tmp_path), "--liquidacion-api", _liq(tmp_path, *clases)]
    )
    out = capsys.readouterr().out
    assert f"diferencias={esperado}" in out
    assert codigo == (1 if esperado else 0)
    assert "Ana" not in out
    assert "ana" not in out


def test_comparar_global_pendientes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    codigo = rc.main(
        [
            "comparar",
            "--reconteo",
            _recuento(tmp_path),
            "--liquidacion-api",
            _liq(tmp_path, 0, 5, 0, pend=(1, 2)),
        ]
    )
    out = capsys.readouterr().out
    assert codigo == 1
    assert "diferencias=2" in out
    assert "campo=pendientes.das" in out
    assert "campo=pendientes.entregas" in out


def test_comparar_arrastre(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    codigo = rc.main(
        [
            "comparar",
            "--reconteo",
            _recuento(tmp_path),
            "--liquidacion-api",
            _liq(tmp_path, 0, 5, 0, anterior=1),
        ]
    )
    assert codigo == 1
    assert "diferencia: campo=de_periodo_anterior conteo=1" in capsys.readouterr().out


def test_comparar_repartidor_solo_en_un_lado(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rec = _recuento(tmp_path, liquidables=0)
    codigo = rc.main(["comparar", "--reconteo", rec, "--liquidacion-api", _liq(tmp_path, 0, 5, 0)])
    assert codigo == 1
    assert "diferencias=1" in capsys.readouterr().out


def test_comparar_repartidor_ausente_de_un_lado_es_diferencia_aunque_sea_cero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rec = json.loads(Path(_recuento(tmp_path)).read_text(encoding="utf-8"))
    rec["por_repartidor"] = {}
    ruta = tmp_path / "priv" / "rec.json"
    ruta.write_text(json.dumps(rec), encoding="utf-8")
    codigo = rc.main(["comparar", "--reconteo", str(ruta), "--liquidacion-api", _liq(tmp_path, 0, 0, 0)])
    out = capsys.readouterr().out
    assert codigo == 1
    assert "diferencias=1" in out
    assert "diferencia: campo=repartidor.solo_un_lado conteo=0" in out
    assert "ana" not in out.lower()


def _reporte_api(tmp_path: Path, *, entregas: int = 9, vencidos: int = 2, tarde: int = 1) -> Path:
    """JSON con la forma real de GET /api/v1/cierres/imile/{periodo}, armado con el modelo de la API."""
    from app.modules.conectores.imile.cierre_mes import corte_del_periodo
    from app.modules.conectores.imile.esquemas_cierre import (
        AvisoCierreImile,
        EntregasMesImile,
        FilaCorteImile,
        ReporteCierreImileOut,
        ReporteImile,
    )
    from app.modules.envios.esquemas_seguimiento import MultaOut

    corte = corte_del_periodo("2026-11")
    fila = FilaCorteImile(
        guia="G1",
        guia_lucg="LUCG000000001",
        municipio_codigo=None,
        llegada=corte,
        fecha_limite=corte,
        entregado_en=None,
        retraso_dias=1,
        multa_estado="POR_CONFIRMAR",
        multa_monto=None,
    )
    salida = ReporteCierreImileOut(
        periodo="2026-11",
        cuenta_id=uuid.uuid4(),
        estado="BORRADOR",
        mes_terminado=True,
        corte=corte,
        huella=None,
        congelado_en=None,
        cerrado_por=None,
        reporte=ReporteImile(
            periodo="2026-11",
            corte=corte,
            entregas=EntregasMesImile(total=entregas, por_municipio=[], por_repartidor=[]),
            pendientes_al_corte=3,
            vencidos=[fila] * vencidos,
            tarde=[fila] * tarde,
            multa=MultaOut(estado="POR_CONFIRMAR", tipo=None, total=None, leyenda="por confirmar: gerencia"),
            aviso=AvisoCierreImile(
                calculado_en=corte, ultima_entrega_importada=None, ultima_importacion_entregas=None
            ),
        ),
    )
    ruta = tmp_path / "priv" / "rep.json"
    ruta.parent.mkdir(exist_ok=True)
    ruta.write_text(salida.model_dump_json(), encoding="utf-8")
    return ruta


def _con_periodo(ruta: str, periodo: str) -> str:
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    Path(ruta).write_text(json.dumps({**datos, "periodo": periodo}), encoding="utf-8")
    return ruta


def test_comparar_reporte_con_la_forma_real(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rec = _con_periodo(_recuento(tmp_path), "2026-11")
    assert rc.main(["comparar", "--reconteo", rec, "--reporte-api", str(_reporte_api(tmp_path))]) == 0
    assert "diferencias=0" in capsys.readouterr().out
    # El reporte interno congelado (`reporte`) también sirve.
    interno = tmp_path / "priv" / "interno.json"
    interno.write_text(
        json.dumps(json.loads(_reporte_api(tmp_path).read_text(encoding="utf-8"))["reporte"]),
        encoding="utf-8",
    )
    assert rc.main(["comparar", "--reconteo", rec, "--reporte-api", str(interno)]) == 0
    capsys.readouterr()

    rep = _reporte_api(tmp_path, entregas=8, vencidos=3)
    assert rc.main(["comparar", "--reconteo", rec, "--reporte-api", str(rep)]) == 1
    out = capsys.readouterr().out
    assert "diferencias=2" in out
    assert "campo=entregas conteo=1" in out and "campo=vencidos conteo=1" in out


def test_comparar_reporte_sin_las_claves_falla_fuerte(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """La forma vieja, un JSON ajeno o uno parcial no comparan «nada» (o una parte) con diferencias=0."""
    rep = tmp_path / "priv" / "rep.json"
    rep.parent.mkdir(exist_ok=True)
    for datos in (
        {"entregas": 9, "vencidos": 2, "tarde": 1, "pendientes": 3},  # forma vieja: enteros en la raíz
        {"reporte": {"otra": 1}},
        {"reporte": {"entregas": {"total": 9}, "vencidos": [], "tarde": []}},  # parcial
    ):
        rep.write_text(json.dumps(datos), encoding="utf-8")
        assert rc.main(["comparar", "--reconteo", _recuento(tmp_path), "--reporte-api", str(rep)]) == 1
        captura = capsys.readouterr()
        assert "diferencias=" not in captura.out
        assert "pendientes_al_corte" in captura.err


def test_comparar_reporte_de_otro_periodo_falla(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rec = _con_periodo(_recuento(tmp_path), "2026-10")
    assert rc.main(["comparar", "--reconteo", rec, "--reporte-api", str(_reporte_api(tmp_path))]) == 1
    assert "diferencias=" not in capsys.readouterr().out


def test_comparar_liquidacion_sin_la_forma_falla(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    liq = tmp_path / "priv" / "liq.json"
    liq.parent.mkdir(exist_ok=True)
    liq.write_text(json.dumps({"periodo": "2026-11"}), encoding="utf-8")
    assert rc.main(["comparar", "--reconteo", _recuento(tmp_path), "--liquidacion-api", str(liq)]) == 1
    assert "diferencias=" not in capsys.readouterr().out


def test_comparar_rutas_dentro_del_repo(tmp_path: Path) -> None:
    aqui = Path(__file__).resolve().parent / "x.json"
    assert rc.main(["comparar", "--reconteo", str(aqui), "--liquidacion-api", str(aqui)]) == 1


def test_comparar_sin_api(tmp_path: Path) -> None:
    assert rc.main(["comparar", "--reconteo", _recuento(tmp_path)]) == 1
