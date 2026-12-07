"""Esquema de la migración 0009 (fase 1.5, D-06): reporte IMILE congelado con el cierre del periodo.

Se conectan como `postgres` con la fixture `conexion` de conftest (transacción con rollback al final).
Cada intento que debe fallar va en un SAVEPOINT (`begin_nested`) para que la transacción siga usable.
"""

import json
import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app.modules.conectores.imile.cierre_mes import huella_reporte, obtener_reporte
from app.modules.conectores.imile.errores import IntegridadReporte
from tests.conectores.imile.test_cierre_mes import reporte_minimo
from tests.test_migracion_0008 import _cuenta, _debe_fallar, _periodo

HUELLA = "a" * 64
PERIODO = "2026-10"


def _cerrar(con: Connection, periodo: str = PERIODO) -> None:
    con.execute(
        text(
            "update app.periodos_liquidacion set estado = 'CERRADO', cerrado_en = now(), huella = 'h',"
            " totales = '{}'::jsonb where periodo = :p"
        ),
        {"p": periodo},
    )


_INSERTAR = (
    "insert into app.reportes_cierre_imile"
    " (cuenta_id, periodo, corte, reporte, huella, cerrado_por, cerrado_en)"
    " values (:c, :p, now(), cast(:r as jsonb), :h, :a, now()) returning id"
)


def _params(cuenta: uuid.UUID, **extra: Any) -> dict[str, Any]:
    return {
        "c": cuenta,
        "p": PERIODO,
        "r": json.dumps({"entregas": {"total": 0}}),
        "h": HUELLA,
        "a": uuid.uuid4(),
        **extra,
    }


def _reporte(con: Connection) -> tuple[uuid.UUID, uuid.UUID]:
    """Cuenta nueva con su reporte del periodo CERRADO; devuelve (cuenta, id del reporte)."""
    cuenta = _cuenta(con)
    _periodo(con)
    _cerrar(con)
    reporte = con.execute(text(_INSERTAR), _params(cuenta)).scalar_one()
    return cuenta, uuid.UUID(str(reporte))


def test_rls_habilitada_con_politicas_de_solo_lectura_e_insercion(conexion: Connection) -> None:
    habilitada = conexion.execute(
        text(
            "select c.relrowsecurity from pg_class c join pg_namespace n on n.oid = c.relnamespace"
            " where n.nspname = 'app' and c.relname = 'reportes_cierre_imile'"
        )
    ).scalar_one()
    assert habilitada is True
    politicas = conexion.execute(
        text(
            "select policyname, cmd from pg_policies where schemaname = 'app'"
            " and tablename = 'reportes_cierre_imile' order by 1"
        )
    ).all()
    assert [tuple(p) for p in politicas] == [
        ("cuenta_lee", "SELECT"),
        ("interno_inserta", "INSERT"),
        ("interno_lee", "SELECT"),
    ]


@pytest.mark.parametrize(
    "sentencia",
    [
        "update app.reportes_cierre_imile set huella = repeat('b', 64) where id = :id",
        "delete from app.reportes_cierre_imile where id = :id",
    ],
)
def test_reporte_inmutable_como_postgres_y_lucg_api(conexion: Connection, sentencia: str) -> None:
    _, reporte = _reporte(conexion)
    _debe_fallar(conexion, sentencia, {"id": reporte}, "inmutable")  # postgres: trigger
    conexion.execute(text("set local role lucg_api"))
    conexion.execute(text("select app.set_contexto('lucg', null, '{coordinador}')"))
    _debe_fallar(conexion, sentencia, {"id": reporte}, "permission denied")  # lucg_api: revoke


def test_insert_con_periodo_abierto_falla(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    _periodo(conexion)
    _debe_fallar(conexion, _INSERTAR, _params(cuenta), "no está cerrado")


@pytest.mark.parametrize("huella", ["x" * 64, "A" * 64, "a" * 63, ""])
def test_huella_invalida_falla(conexion: Connection, huella: str) -> None:
    cuenta = _cuenta(conexion)
    _periodo(conexion)
    _cerrar(conexion)
    _debe_fallar(conexion, _INSERTAR, _params(cuenta, h=huella), "check")


def test_cuenta_y_periodo_unicos(conexion: Connection) -> None:
    cuenta, _ = _reporte(conexion)
    _debe_fallar(conexion, _INSERTAR, _params(cuenta), "reportes_cierre_imile_cuenta_id_periodo_key")


def test_indices_sin_redundancia(conexion: Connection) -> None:
    """El unique (cuenta_id, periodo) cubre el filtro por cuenta; hay índice por periodo y uno parcial para
    las importaciones en curso de la verificación previa (EF-12)."""
    indices: dict[str, str] = dict(
        conexion.execute(
            text(
                "select indexname, indexdef from pg_indexes where schemaname = 'app'"
                " and tablename in ('reportes_cierre_imile', 'importaciones')"
            )
        ).all()
    )
    del_reporte = [d for d in indices.values() if "reportes_cierre_imile" in d]
    assert not any(d.endswith("USING btree (cuenta_id)") for d in del_reporte)
    assert any(d.endswith("USING btree (periodo)") for d in del_reporte)
    en_curso = indices["importaciones_en_curso"]
    assert "WHERE" in en_curso and "PENDIENTE" in en_curso and "PROCESANDO" in en_curso


def test_rls_cuenta_ajena_cero_y_propia_una(conexion: Connection) -> None:
    cuenta, _ = _reporte(conexion)
    conexion.execute(text("set local role lucg_api"))
    contar = text("select count(*) from app.reportes_cierre_imile where cuenta_id = :c")
    conexion.execute(text("select app.set_contexto('cuenta', :o, '{}')"), {"o": uuid.uuid4()})
    assert conexion.execute(contar, {"c": cuenta}).scalar_one() == 0
    conexion.execute(text("select app.set_contexto('cuenta', :o, '{}')"), {"o": cuenta})
    assert conexion.execute(contar, {"c": cuenta}).scalar_one() == 1
    conexion.execute(text("select app.set_contexto('lucg', null, '{coordinador}')"))
    assert conexion.execute(contar, {"c": cuenta}).scalar_one() == 1


def test_cuenta_no_inserta(conexion: Connection) -> None:
    cuenta = _cuenta(conexion)
    _periodo(conexion)
    _cerrar(conexion)
    conexion.execute(text("set local role lucg_api"))
    conexion.execute(text("select app.set_contexto('cuenta', :o, '{}')"), {"o": cuenta})
    # El trigger corre antes que la política y, con la RLS, la cuenta tampoco ve el periodo: falla por
    # cualquiera de los dos.
    _debe_fallar(conexion, _INSERTAR, _params(cuenta), "row-level security|no está cerrado")


def test_huella_alterada_como_postgres_falla_la_lectura(
    conexion: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Alguien con `postgres` salta el trigger (replica) y cambia el JSON: la lectura lo detecta.

    T-01.5-08.
    """
    from app.modules.conectores.imile import cierre_mes

    avisos: list[dict[str, Any]] = []
    monkeypatch.setattr(cierre_mes.sentry_sdk, "capture_message", lambda m, **kw: avisos.append(kw))
    cuenta = _cuenta(conexion)
    periodo = "2026-07"
    reporte = reporte_minimo(periodo)
    huella = huella_reporte(reporte)
    conexion.execute(
        text(
            "insert into app.periodos_liquidacion (periodo, estado, totales, huella, cerrado_en)"
            " values (:p, 'CERRADO', cast(:t as jsonb), 'h', now())"
        ),
        {"p": periodo, "t": json.dumps({"reportes_imile": {str(cuenta): huella}})},
    )
    conexion.execute(
        text(_INSERTAR),
        {**_params(cuenta, h=huella, r=reporte.model_dump_json()), "p": periodo},
    )
    ahora = cierre_mes.corte_del_periodo("2026-08")
    s = Session(bind=conexion, join_transaction_mode="create_savepoint")
    assert obtener_reporte(s, periodo, cuenta, ahora=ahora).huella == huella

    conexion.execute(text("set local session_replication_role = replica"))
    conexion.execute(
        text(
            "update app.reportes_cierre_imile set reporte = jsonb_set(reporte, '{entregas,total}', '7')"
            " where cuenta_id = :c"
        ),
        {"c": cuenta},
    )
    conexion.execute(text("set local session_replication_role = origin"))
    with pytest.raises(IntegridadReporte):
        obtener_reporte(s, periodo, cuenta, ahora=ahora)
    assert avisos == [{"level": "error", "tags": {"periodo": periodo}}]
