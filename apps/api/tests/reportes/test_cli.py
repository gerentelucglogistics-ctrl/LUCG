"""CLI del reporte diario para ensayarlo fuera de prod (4.2, T-4.2-38, T-4.2-39).

`SessionLocal` y `sesion_de_foto` se sustituyen por `sesion_lucg`: nada queda en la base. El correo sale por
el transporte en memoria.
"""

import uuid
from collections.abc import Iterator
from contextlib import nullcontext
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.envios.plazos import BOGOTA
from app.modules.reportes import cli, diario
from app.modules.reportes.cli import main
from tests.conftest import StorageFalso
from tests.envios.conftest import Actores
from tests.fabricas import crear_cuenta, poner_estado_cuenta
from tests.reportes.conftest import CORREO_REPORTE, DIA, Tramo, ahora_de, contratos_en_tramos
from tests.reportes.test_calculo_diario import crear, hora
from tests.reportes.test_diario import INICIO

AHORA = ahora_de(DIA).isoformat()
ENTREGA = "delivered@resend.dev"
_CORREOS = text("update app.cuentas set correos_notificacion = :e where id = :c")
ORDENES = (
    ["emitir", "--cuenta", str(uuid.uuid4()), "--dia", DIA.isoformat()],
    ["estado", "--dia", DIA.isoformat()],
    ["encendidas"],
)


@pytest.fixture(autouse=True)
def _ambiente_test(monkeypatch: pytest.MonkeyPatch) -> None:
    """La guardia exige APP_ENV explícito en el entorno: estas pruebas corren como `test`."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setattr(get_settings(), "app_env", "test")


@pytest.fixture
def sin_base(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Aperturas de sesión que intentó el CLI; ninguna llega a la base."""
    aperturas: list[str] = []

    def abrir() -> Any:
        aperturas.append("sesion")
        raise AssertionError("no debía abrir conexión")

    monkeypatch.setattr(cli, "SessionLocal", abrir)
    monkeypatch.setattr(diario, "sesion_de_foto", abrir)
    return aperturas


@pytest.fixture
def en_prueba(monkeypatch: pytest.MonkeyPatch, sesion_lucg: Session) -> Iterator[Session]:
    monkeypatch.setattr(cli, "SessionLocal", lambda: nullcontext(sesion_lucg))
    monkeypatch.setattr(diario, "sesion_de_foto", lambda: nullcontext(sesion_lucg))
    yield sesion_lucg


def cuenta_(s: Session, *tramos: Tramo, nombre: str | None = None, correos: tuple[str, ...]) -> uuid.UUID:
    cuenta = crear_cuenta(s, nombre or f"E2E Reporte {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
    s.execute(_CORREOS, {"e": list(correos), "c": cuenta})
    contratos_en_tramos(s, cuenta, tramos or ((INICIO, None, True),))
    return cuenta


def lineas(capsys: pytest.CaptureFixture[str]) -> list[str]:
    return capsys.readouterr().out.splitlines()


# --- la guardia ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("orden", ORDENES, ids=lambda o: o[0])
@pytest.mark.parametrize("ambiente", ["prod", None])
def test_en_prod_o_sin_app_env_sale_con_3_sin_abrir_conexion(
    orden: list[str],
    ambiente: str | None,
    sin_base: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if ambiente is None:
        monkeypatch.delenv("APP_ENV")
    else:
        monkeypatch.setenv("APP_ENV", ambiente)
        monkeypatch.setattr(get_settings(), "app_env", ambiente)

    assert main(orden) == 3

    assert sin_base == [] and "regla 9" in capsys.readouterr().err


def test_un_argumento_que_menciona_prod_sale_con_3(sin_base: list[str]) -> None:
    assert main(["estado", "--dia", "prod"]) == 3
    assert sin_base == []


@pytest.mark.parametrize(
    "argumentos",
    [
        [],
        ["emitir", "--cuenta", "no-es-uuid", "--dia", DIA.isoformat()],
        ["emitir", "--cuenta", str(uuid.uuid4()), "--dia", "2040-13-01"],
        ["emitir", "--cuenta", str(uuid.uuid4()), "--dia", DIA.isoformat(), "--ahora", "2040-03-13T07:00"],
        ["emitir", "--cuenta", str(uuid.uuid4()), "--dia", DIA.isoformat(), "--ahora", "mañana"],
        ["estado", "--dia", "ayer"],
        ["estado", "--cuenta", "x", "--dia", DIA.isoformat()],
    ],
)
def test_argumentos_invalidos_salen_con_2(argumentos: list[str], sin_base: list[str]) -> None:
    assert main(argumentos) == 2
    assert sin_base == []


# --- emitir --------------------------------------------------------------------------------------------


def test_emitir_guarda_el_excel_envia_y_repetirlo_no_duplica(
    en_prueba: Session,
    actores: Actores,
    storage_falso: StorageFalso,
    correo_memoria: Any,
    capsys: pytest.CaptureFixture[str],
) -> None:
    s = en_prueba
    cuenta = cuenta_(s, correos=(CORREO_REPORTE,))
    envio = crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9))
    orden = ["emitir", "--cuenta", str(cuenta), "--dia", DIA.isoformat(), "--ahora", AHORA]

    assert main(orden) == 0
    primera = lineas(capsys)
    assert main(orden) == 0
    segunda = lineas(capsys)

    assert primera == ["reporte: nuevo", "contenido: si", "reconteo: COINCIDE", "correos: ENVIADA=1"]
    assert segunda == ["reporte: existente", "contenido: si", "reconteo: COINCIDE", "correos: 0"]
    assert len(correo_memoria.enviados) == 1
    assert len(storage_falso) == 1
    salida = "\n".join(primera + segunda)
    assert "@" not in salida and envio.guia not in salida and "E2E" not in salida


def test_emitir_sin_ahora_usa_la_hora_de_la_base(
    en_prueba: Session, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    cuenta = cuenta_(en_prueba, correos=(ENTREGA,))
    monkeypatch.setattr(diario, "hora_de_la_base", lambda _s: ahora_de(DIA))

    assert main(["emitir", "--cuenta", str(cuenta), "--dia", DIA.isoformat()]) == 0

    assert lineas(capsys) == ["reporte: nuevo", "contenido: no", "reconteo: COINCIDE", "correos: 0"]


def test_emitir_una_cuenta_sin_reporte_ese_dia(
    en_prueba: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    cuenta = cuenta_(en_prueba, (INICIO, None, False), correos=(ENTREGA,))

    assert main(["emitir", "--cuenta", str(cuenta), "--dia", DIA.isoformat(), "--ahora", AHORA]) == 0

    assert lineas(capsys) == ["reporte: ninguno (la cuenta no lo tiene ese día)"]


def test_un_error_de_dominio_sale_con_su_codigo(
    en_prueba: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    orden = ["emitir", "--cuenta", str(uuid.uuid4()), "--dia", DIA.isoformat()]

    assert main([*orden, "--ahora", hora(0, 23).isoformat()]) == 1

    assert capsys.readouterr().err == "reportes: DIA_NO_TERMINADO\n"


def test_otro_error_sale_solo_con_su_tipo(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def falla() -> Any:
        raise RuntimeError(CORREO_REPORTE)

    monkeypatch.setattr(cli, "SessionLocal", falla)

    assert main(["estado", "--dia", DIA.isoformat()]) == 1

    salida = capsys.readouterr()
    assert salida.err == "reportes: operación interrumpida (RuntimeError)\n"
    assert "@" not in salida.out


# --- estado --------------------------------------------------------------------------------------------


def test_estado_da_una_linea_por_reporte_sin_datos_de_nadie(
    en_prueba: Session,
    actores: Actores,
    storage_falso: StorageFalso,
    correo_memoria: Any,
    capsys: pytest.CaptureFixture[str],
) -> None:
    s = en_prueba
    con = cuenta_(s, correos=(CORREO_REPORTE,))
    envio = crear(s, actores, con, hora(0, 8)).recibir(hora(0, 9))
    sin = cuenta_(s, correos=(ENTREGA,))
    for cuenta in (con, sin):
        assert main(["emitir", "--cuenta", str(cuenta), "--dia", DIA.isoformat(), "--ahora", AHORA]) == 0
    capsys.readouterr()
    emitido = ahora_de(DIA).astimezone(BOGOTA).isoformat(timespec="minutes")

    def estado(*args: str) -> list[str]:
        assert main(["estado", *args, "--dia", DIA.isoformat()]) == 0
        return lineas(capsys)

    una = f"cuenta={con} correo=ENVIADA reconteo=COINCIDE emitido={emitido} enviadas=1"
    otra = f"cuenta={sin} correo=ninguno reconteo=COINCIDE emitido={emitido} enviadas=0"
    assert estado("--cuenta", str(con)) == [una]
    assert estado("--cuenta", str(sin)) == [otra]
    todas = estado()
    assert una in todas and otra in todas
    assert "@" not in "\n".join(todas) and envio.guia not in "\n".join(todas)
    assert estado("--cuenta", str(uuid.uuid4())) == ["reportes: 0"]


# --- encendidas ----------------------------------------------------------------------------------------


@pytest.fixture
def solo_las_mias(en_prueba: Session) -> Session:
    """Apaga, solo en esta transacción, las cuentas encendidas que otra prueba haya dejado en la base."""
    en_prueba.execute(
        text(
            "update app.cuentas set estado = 'INACTIVA' where estado = 'ACTIVA' and id in"
            " (select cuenta_id from app.contratos where formato_reporte @> '{\"envio_diario\": true}')"
        )
    )
    return en_prueba


def hoy() -> date:
    return datetime.now(BOGOTA).date()


def test_encendidas_sin_ninguna(solo_las_mias: Session, capsys: pytest.CaptureFixture[str]) -> None:
    cuenta_(solo_las_mias, (INICIO, None, False), correos=(ENTREGA,))

    assert main(["encendidas"]) == 0

    assert lineas(capsys) == ["encendidas: 0"]


def test_encendidas_vigente_futuro_y_cerrado_hace_poco(
    solo_las_mias: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    s, d = solo_las_mias, hoy()

    def cerrado_hace(dias: int) -> tuple[Tramo, Tramo]:
        fin = d - timedelta(days=dias)
        return ((INICIO, fin, True), (fin + timedelta(days=1), None, False))

    vigente = cuenta_(s, (INICIO, None, True), correos=(ENTREGA,))
    futuro = cuenta_(s, (INICIO, d, False), (d + timedelta(days=1), None, True), correos=(ENTREGA,))
    cerrado = cuenta_(s, *cerrado_hace(7), correos=(ENTREGA,))
    cuenta_(s, *cerrado_hace(8), correos=(ENTREGA,))
    inactiva = cuenta_(s, correos=(ENTREGA,))
    poner_estado_cuenta(s, inactiva, "INACTIVA")

    assert main(["encendidas"]) == 0

    assert sorted(lineas(capsys)) == sorted(
        [
            f"cuenta={vigente} contrato=vigente prueba=si",
            f"cuenta={futuro} contrato=futuro prueba=si",
            f"cuenta={cerrado} contrato=cerrado prueba=si",
        ]
    )


@pytest.mark.parametrize(
    ("nombre", "correos"),
    [
        ("Tienda real", (ENTREGA,)),
        (None, (ENTREGA, CORREO_REPORTE)),
        (None, (CORREO_REPORTE,)),
        (None, ()),
    ],
    ids=["nombre", "un destinatario de mas", "otro destinatario", "sin destinatarios"],
)
def test_una_cuenta_que_no_es_de_prueba_sale_con_4(
    nombre: str | None,
    correos: tuple[str, ...],
    solo_las_mias: Session,
    capsys: pytest.CaptureFixture[str],
) -> None:
    s = solo_las_mias
    prueba = cuenta_(s, correos=(ENTREGA,))
    otra = cuenta_(s, nombre=nombre, correos=correos)

    assert main(["encendidas"]) == 4

    salida = capsys.readouterr().out
    assert f"cuenta={prueba} contrato=vigente prueba=si\n" in salida
    assert f"cuenta={otra} contrato=vigente prueba=no\n" in salida
    assert "@" not in salida and "Tienda" not in salida and "E2E" not in salida
