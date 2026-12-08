"""CLI del importador IMILE (D-02): mismo servicio que el endpoint y salida solo con id, estado y conteos.

Las pruebas que importan de verdad confirman datos (app.eventos no admite DELETE): cuentas y guías únicas.
"""

import uuid
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.modules.conectores.imile import cli, lectura, servicio
from app.modules.conectores.imile.columnas import LL_GUIA, LL_HORA
from app.modules.conectores.imile.errores import StorageNoDisponible
from app.modules.conectores.imile.esquemas import ConteosOut, ImportacionOut
from tests.conectores.imile.conftest import DATO_PERSONAL, error_de_base, fixture_bytes, hacer_libro
from tests.fabricas import versionar_reglas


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
    assert (k["origen"], k["principal"]) == ("CLI", None)
    assert k["clave"] == cli.clave_idempotencia(b"contenido", cuenta)
    assert "FALLIDA" in salida.out
    assert "SHA256_NO_COINCIDE" in salida.err


def test_clave_igual_a_la_de_importar_dev() -> None:
    """sha256(«sha256(archivo)\\n» + cuenta): el mismo valor que calcula scripts/importar-dev.sh."""
    cuenta = uuid.UUID("11111111-2222-3333-4444-555555555555")
    assert cli.clave_idempotencia(b"hola", cuenta) == (
        "58602b0eded3e77e9d3c02757a84db4317e7ef3605e706f24747d1f329c7deed"
    )
    assert cli.clave_idempotencia(b"hola", uuid.uuid4()) != cli.clave_idempotencia(b"hola", cuenta)


def _importaciones(engine: Engine, cuenta: uuid.UUID) -> list[dict[str, Any]]:
    with engine.connect() as con:
        sql = "select id, estado, error from app.importaciones where cuenta_id = :c"
        return [dict(f) for f in con.execute(text(sql), {"c": cuenta}).mappings()]


def test_reejecutar_el_mismo_archivo_devuelve_la_misma_importacion(
    tmp_path: Path,
    cuenta_confirmada: uuid.UUID,
    engine_admin: Engine,
    storage_falso: dict[str, bytes],
    capsys: pytest.CaptureFixture[str],
) -> None:
    cabecera, valores = _filas_llegada_unicas(1)
    ruta = _escribir(tmp_path, cabecera, valores)

    assert cli.main([str(ruta), "--cuenta", str(cuenta_confirmada)]) == 0
    primera = capsys.readouterr().out.split()[1]
    assert cli.main([str(ruta), "--cuenta", str(cuenta_confirmada)]) == 0
    segunda = capsys.readouterr().out.split()[1]

    assert primera == segunda
    assert len(_importaciones(engine_admin, cuenta_confirmada)) == 1


def test_error_de_dominio_al_procesar_deja_fallida(
    tmp_path: Path,
    cuenta_confirmada: uuid.UUID,
    engine_admin: Engine,
    storage_falso: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def caido(_s: Session, _id: uuid.UUID) -> ImportacionOut:
        raise StorageNoDisponible()

    monkeypatch.setattr(servicio, "procesar_importacion", caido)
    cabecera, valores = _filas_llegada_unicas(1)
    ruta = _escribir(tmp_path, cabecera, valores)

    assert cli.main([str(ruta), "--cuenta", str(cuenta_confirmada)]) == 1

    assert "STORAGE_NO_DISPONIBLE" in capsys.readouterr().err
    [imp] = _importaciones(engine_admin, cuenta_confirmada)
    assert (imp["estado"], imp["error"]) == ("FALLIDA", "STORAGE_NO_DISPONIBLE")


# --- recalculo de calidad en el acto (D-11) ----------------------------------------------------------------

DIA_ENTREGAS = date(2026, 11, 4)


def _calculos(engine: Engine, cuenta: uuid.UUID) -> dict[date, int]:
    with engine.connect() as con:
        sql = "select dia, hallazgos from app.calculos_calidad where cuenta_id = :c"
        return {d: int(h) for d, h in con.execute(text(sql), {"c": cuenta})}


def _entregas_dia(tmp_path: Path) -> Path:
    ruta = tmp_path / "entregas.xlsx"
    ruta.write_bytes(fixture_bytes("entregas_dia.xlsx"))
    return ruta


def test_cli_calidad_encadenado_recalcula_en_el_acto(
    tmp_path: Path,
    cuenta_confirmada: uuid.UUID,
    engine_admin: Engine,
    storage_falso: dict[str, bytes],
    capsys: pytest.CaptureFixture[str],
) -> None:
    codigo = cli.main([str(_entregas_dia(tmp_path)), "--cuenta", str(cuenta_confirmada)])

    salida = capsys.readouterr()
    assert codigo == 0
    calculos = _calculos(engine_admin, cuenta_confirmada)
    assert set(calculos) == {DIA_ENTREGAS}
    lineas = salida.out.splitlines()
    assert lineas[0].startswith("importación ")
    assert lineas[1] == f"calidad: dias=1 hallazgos={calculos[DIA_ENTREGAS]}"
    assert lineas[2].startswith("cargos: ")
    with engine_admin.connect() as con:
        encolados = con.execute(
            text("select count(*) from procrastinate_jobs where lock = :l"),
            {"l": f"calidad:{cuenta_confirmada}:{DIA_ENTREGAS.isoformat()}"},
        ).scalar_one()
    assert encolados == 0  # en el acto, sin encolar
    _, filas = lectura.leer(fixture_bytes("entregas_dia.xlsx"))
    for texto in _textos_de_celdas([dict(f.valores) for f in filas]):
        assert texto not in salida.out + salida.err


def test_cli_calidad_reglas_invalidas_no_cambian_el_codigo_de_salida(
    tmp_path: Path,
    cuenta_confirmada: uuid.UUID,
    engine_admin: Engine,
    storage_falso: dict[str, bytes],
    capsys: pytest.CaptureFixture[str],
) -> None:
    reglas = {"controles_calidad": {"MISMO_PUNTO": {"radio_m": -5}}}
    with Session(engine_admin) as s:
        versionar_reglas(s, cuenta_confirmada, reglas)
        s.commit()

    codigo = cli.main([str(_entregas_dia(tmp_path)), "--cuenta", str(cuenta_confirmada)])

    salida = capsys.readouterr()
    assert codigo == 0
    assert "COMPLETADA" in salida.out
    assert "calidad:" not in salida.out
    assert salida.err.strip() == "imile: REGLAS_CONTRATO_INVALIDAS"
    assert _calculos(engine_admin, cuenta_confirmada) == {}


@pytest.mark.parametrize(("hora_invalida", "esperado"), [(False, 0), (True, 2)])
def test_cli_calidad_error_de_base_no_cambia_el_codigo_ni_filtra_parametros(
    tmp_path: Path,
    cuenta_confirmada: uuid.UUID,
    storage_falso: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    hora_invalida: bool,
    esperado: int,
) -> None:
    cabecera, valores = _filas_llegada_unicas(2)
    if hora_invalida:
        valores[1][LL_HORA] = "ayer por la tarde"
    monkeypatch.setattr(cli, "dias_afectados", lambda _s, _i: (cuenta_confirmada, [DIA_ENTREGAS]))
    monkeypatch.setattr(cli, "recalcular_dia", error_de_base)

    codigo = cli.main([str(_escribir(tmp_path, cabecera, valores)), "--cuenta", str(cuenta_confirmada)])

    salida = capsys.readouterr()
    assert codigo == esperado
    assert "calidad:" not in salida.out
    assert salida.err.strip().splitlines()[-1] == "imile: calidad sin recalcular (OperationalError)"
    assert DATO_PERSONAL not in salida.out + salida.err
    assert "Traceback" not in salida.err


# --- cargos en el acto (D-03 de 1.4) -----------------------------------------------------------------------


def _textos_de_entregas() -> set[str]:
    _, filas = lectura.leer(fixture_bytes("entregas_dia.xlsx"))
    return _textos_de_celdas([dict(f.valores) for f in filas])


def test_cli_cargos_genera_en_el_acto_tras_la_calidad(
    tmp_path: Path,
    cuenta_confirmada: uuid.UUID,
    engine_admin: Engine,
    storage_falso: dict[str, bytes],
    capsys: pytest.CaptureFixture[str],
) -> None:
    codigo = cli.main([str(_entregas_dia(tmp_path)), "--cuenta", str(cuenta_confirmada)])

    salida = capsys.readouterr()
    assert codigo == 0
    lineas = salida.out.splitlines()
    assert lineas[1].startswith("calidad: ")
    # Cuenta sin repartidores: todo queda PENDIENTE (DA sin confirmar), nada se genera.
    assert lineas[2:] == ["cargos: generados=0 sin_tarifa=0 pendientes=13"]
    with engine_admin.connect() as con:
        sql = "select count(*) from app.equivalencias_repartidor where cuenta_id = :c and not confirmado"
        pendientes = con.execute(text(sql), {"c": cuenta_confirmada}).scalar_one()
        sql = "select count(*) from procrastinate_jobs where lock = :l"
        encolados = con.execute(text(sql), {"l": f"cargos:{cuenta_confirmada}"}).scalar_one()
    assert pendientes > 0
    assert encolados == 0  # en el acto, sin encolar
    for texto in _textos_de_entregas():
        assert texto not in salida.out + salida.err


def test_cli_cargos_error_de_base_no_cambia_el_codigo_ni_filtra_parametros(
    tmp_path: Path,
    cuenta_confirmada: uuid.UUID,
    storage_falso: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli, "generar_cargos_cuenta", error_de_base)

    codigo = cli.main([str(_entregas_dia(tmp_path)), "--cuenta", str(cuenta_confirmada)])

    salida = capsys.readouterr()
    assert codigo == 0
    assert "cargos:" not in salida.out
    assert salida.err.strip().splitlines()[-1] == "imile: cargos sin generar (OperationalError)"
    assert DATO_PERSONAL not in salida.out + salida.err
    assert "Traceback" not in salida.err
    for texto in _textos_de_entregas():
        assert texto not in salida.out + salida.err


def test_cli_cargos_error_de_dominio_sale_con_su_codigo(
    tmp_path: Path,
    cuenta_confirmada: uuid.UUID,
    storage_falso: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def falla(_s: Session, _c: uuid.UUID) -> None:
        raise StorageNoDisponible()

    monkeypatch.setattr(cli, "generar_cargos_cuenta", falla)

    codigo = cli.main([str(_entregas_dia(tmp_path)), "--cuenta", str(cuenta_confirmada)])

    salida = capsys.readouterr()
    assert codigo == 0
    assert "cargos:" not in salida.out
    assert salida.err.strip().splitlines()[-1] == "imile: STORAGE_NO_DISPONIBLE"
