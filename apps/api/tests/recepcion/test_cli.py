"""CLI de aceptación con reloj inyectado (D-12, D-15 de 2.3; T-2.3-56).

`SessionLocal` del CLI se sustituye por `sesion_lucg` (el commit libera un savepoint; nada queda en la base).
"""

import uuid
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.recepcion import actas, cli
from app.modules.recepcion.cli import main
from tests.conftest import StorageFalso
from tests.recepcion.conftest import fila_csv, importar_relacion, principal

CIERRE = datetime(2026, 12, 9, 18, 0, tzinfo=UTC)
VENCE = datetime(2026, 12, 10, 19, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _ambiente_test(monkeypatch: pytest.MonkeyPatch) -> None:
    """La guardia exige APP_ENV explícito en el entorno: estas pruebas corren como `test`."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setattr(get_settings(), "app_env", "test")


@pytest.fixture
def llamadas(monkeypatch: pytest.MonkeyPatch) -> list[datetime]:
    """Horas con las que el CLI llamó a `aceptar_vencidas` (sin tocar la base)."""
    registro: list[datetime] = []

    def _aceptar(_s: Session, *, ahora: datetime) -> int:
        registro.append(ahora)
        return 0

    monkeypatch.setattr(actas, "aceptar_vencidas", _aceptar)
    monkeypatch.setattr(cli, "SessionLocal", lambda: nullcontext(None))
    return registro


def _estado(s: Session, acta_id: uuid.UUID) -> str:
    return str(
        s.execute(text("select estado from app.actas_recepcion where id = :a"), {"a": acta_id}).scalar_one()
    )


def test_aceptar_con_ahora_vencido_acepta_y_solo_imprime_el_conteo(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    relacion = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("C1", 1, "C-1"))
    acta = actas.cerrar(
        sesion_lucg, principal=principal(usuario_bodega), relacion_id=relacion.id, ahora=CIERRE
    )
    # Un plazo vencido en el pasado lejano: ninguna otra acta de la base vence antes.
    vence = datetime(2001, 1, 2, tzinfo=UTC)
    sesion_lucg.execute(
        text("update app.actas_recepcion set vence_en = :v where id = :a"), {"v": vence, "a": acta.id}
    )
    monkeypatch.setattr(cli, "SessionLocal", lambda: nullcontext(sesion_lucg))

    assert main(["aceptar", "--ahora", (vence - timedelta(seconds=1)).isoformat()]) == 0
    assert capsys.readouterr().out == "actas aceptadas: 0\n"
    assert _estado(sesion_lucg, acta.id) == "EMITIDA"

    assert main(["aceptar", "--ahora", "2001-01-01T19:00:00-05:00"]) == 0  # = vence en Bogotá
    assert capsys.readouterr().out == "actas aceptadas: 1\n"
    assert _estado(sesion_lucg, acta.id) == "ACEPTADA_TACITA"


def test_sin_ahora_usa_la_hora_real(llamadas: list[datetime], capsys: pytest.CaptureFixture[str]) -> None:
    antes = datetime.now(UTC)
    assert main(["aceptar"]) == 0
    assert len(llamadas) == 1 and antes <= llamadas[0] <= datetime.now(UTC)
    assert capsys.readouterr().out == "actas aceptadas: 0\n"


def test_ahora_se_pasa_tal_cual(llamadas: list[datetime]) -> None:
    assert main(["aceptar", "--ahora", VENCE.isoformat()]) == 0
    assert llamadas == [VENCE]


@pytest.mark.parametrize("valor", ["2026-12-10T19:00:00", "mañana", "2026-13-40T00:00:00Z"])
def test_ahora_sin_zona_o_invalida_es_2(
    valor: str, llamadas: list[datetime], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["aceptar", "--ahora", valor]) == 2
    assert llamadas == []
    assert capsys.readouterr().err == f"recepcion: {cli._AHORA_INVALIDA}\n"


def test_sin_orden_es_2(llamadas: list[datetime]) -> None:
    assert main([]) == 2
    assert llamadas == []


def test_en_prod_sale_con_3_sin_tocar_la_base(
    monkeypatch: pytest.MonkeyPatch, llamadas: list[datetime], capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setattr(get_settings(), "app_env", "prod")
    assert main(["aceptar", "--ahora", VENCE.isoformat()]) == 3
    assert llamadas == []
    assert "regla 9" in capsys.readouterr().err


def test_url_de_base_con_prod_sale_con_3(monkeypatch: pytest.MonkeyPatch, llamadas: list[datetime]) -> None:
    monkeypatch.setattr(
        get_settings(), "database_url", "postgresql+psycopg://u:p@db.lucg-prod.example/postgres"
    )
    assert main(["aceptar"]) == 3
    assert llamadas == []


def test_argumento_con_prod_sale_con_3(llamadas: list[datetime]) -> None:
    assert main(["aceptar", "--ahora", "prod"]) == 3
    assert llamadas == []


def test_sin_app_env_explicito_sale_con_3(monkeypatch: pytest.MonkeyPatch, llamadas: list[datetime]) -> None:
    monkeypatch.delenv("APP_ENV")
    assert main(["aceptar"]) == 3
    assert llamadas == []


def test_error_sale_con_1_solo_con_el_tipo(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def falla(_s: Session, *, ahora: datetime) -> int:
        raise RuntimeError("actas@cuenta.example.test")

    monkeypatch.setattr(actas, "aceptar_vencidas", falla)
    monkeypatch.setattr(cli, "SessionLocal", lambda: nullcontext(None))
    assert main(["aceptar"]) == 1
    salida = capsys.readouterr()
    assert salida.err == "recepcion: operación interrumpida (RuntimeError)\n"
    assert "@" not in salida.out + salida.err
