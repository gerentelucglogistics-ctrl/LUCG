"""CLI de verificación de la custodia por bulto (D-20 de 2.2): sembrar con el servicio y comparar en solo
lectura.

El CLI abre su propia conexión y confirma (app.eventos no admite DELETE): cada prueba que escribe usa una
cuenta nueva (`cuenta_confirmada`) y actores nuevos confirmados con `engine_admin`, como
tests/conectores/imile/test_cli.
"""

import uuid
from collections.abc import Iterator
from dataclasses import replace

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.envios import cli_custodia
from app.modules.envios.cli_custodia import BultoGuardado, EnvioGuardado, Guardado, difiere, main
from app.modules.envios.derivacion import EstadoBulto, ProyeccionEnvio
from app.modules.envios.estados import (
    ActorTipo,
    EstadoFacturacion,
    EstadoOperativo,
    EstadoRecaudo,
    TipoCustodia,
    TipoEvento,
)
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import nuevo_evento
from tests.fabricas import BODEGA_PRINCIPAL, crear_actor, fijar_contexto

Actores = tuple[uuid.UUID, uuid.UUID]


@pytest.fixture(autouse=True)
def _ambiente_test(monkeypatch: pytest.MonkeyPatch) -> None:
    """La guardia exige APP_ENV explícito en el entorno (WR-01): estas pruebas corren como `test`."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setattr(get_settings(), "app_env", "test")


@pytest.fixture
def actores_confirmados(engine_admin: Engine) -> Iterator[Actores]:
    """(superadministrador, repartidor con ficha activa), confirmados.

    Al terminar se desactiva la ficha: otras pruebas exigen que la base local no tenga repartidores activos
    confirmados (p. ej. tests/liquidacion/test_generacion.py::test_pendientes_sin_repartidores).
    """
    with Session(engine_admin) as s:
        actores = crear_actor(s, "superadministrador"), crear_actor(s, "repartidor")
        s.commit()
    yield actores
    with engine_admin.begin() as c:
        c.execute(text("update app.repartidores set activo = false where usuario_id = :u"), {"u": actores[1]})


def _sembrar(cuenta: uuid.UUID, actores: Actores) -> int:
    interno, repartidor = actores
    return main(
        [
            "sembrar",
            "--cuenta",
            str(cuenta),
            "--actor-interno",
            str(interno),
            "--actor-repartidor",
            str(repartidor),
        ]
    )


def _envio_impreso(salida: str) -> uuid.UUID:
    linea = salida.strip().splitlines()[-1]
    assert linea.startswith("envío ")
    return uuid.UUID(linea.split()[1].rstrip(":"))


def test_sembrar_deja_el_bulto_1_con_el_repartidor_y_el_2_asignado_en_bodega(
    cuenta_confirmada: uuid.UUID,
    actores_confirmados: Actores,
    engine_admin: Engine,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert _sembrar(cuenta_confirmada, actores_confirmados) == 0
    salida = capsys.readouterr()
    assert "6 registrados, 0 duplicados" in salida.out
    envio = _envio_impreso(salida.out)

    with engine_admin.connect() as c:
        bultos = c.execute(
            text(
                "select codigo, estado::text, custodia_tipo::text, custodia_id from app.bultos"
                " where envio_id = :e order by codigo"
            ),
            {"e": envio},
        ).all()
        fila = c.execute(
            text("select cuenta_id, estado_operativo::text from app.envios where id = :e"), {"e": envio}
        ).one()
        tipos = c.execute(
            text(
                "select tipo::text, bulto_id is not null from app.eventos"
                " where envio_id = :e order by hora_servidor"
            ),
            {"e": envio},
        ).all()
    _, repartidor = actores_confirmados
    assert [tuple(b) for b in bultos] == [
        ("E2E-CUSTODIA-2-2-1", "EN_PODER_REPARTIDOR", "REPARTIDOR", repartidor),
        ("E2E-CUSTODIA-2-2-2", "ASIGNADO", "BODEGA", BODEGA_PRINCIPAL),
    ]
    assert fila.cuenta_id == cuenta_confirmada
    assert [tuple(t) for t in tipos] == [
        ("ENVIO_CREADO", False),
        ("RECEPCION_ESCANEO", True),
        ("RECEPCION_ESCANEO", True),
        ("CLASIFICADO", False),
        ("ASIGNADO", False),
        ("CUSTODIA_REPARTIDOR", True),
    ]
    # Solo id y conteos: ningún dato del actor ni payload.
    assert str(actores_confirmados[0]) not in salida.out and str(repartidor) not in salida.out
    assert salida.err == ""


def test_sembrar_usa_la_hoja_de_hoy_del_repartidor(
    cuenta_confirmada: uuid.UUID,
    actores_confirmados: Actores,
    engine_admin: Engine,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """ADR-029 §3: la siembra crea un vehículo apto y la hoja ABIERTA de hoy del repartidor; ASIGNADO lleva
    {hoja, vehículo, ficha} y CUSTODIA_REPARTIDOR {hoja, vehículo}; los dos bultos quedan en esa hoja.
    Reejecutar reusa la misma hoja (duplicados) y `comparar` da 0 distintos."""
    _, repartidor = actores_confirmados
    assert _sembrar(cuenta_confirmada, actores_confirmados) == 0
    envio = _envio_impreso(capsys.readouterr().out)
    with engine_admin.connect() as c:
        hoja = c.execute(
            text(
                "select h.id, h.vehiculo_id, h.repartidor_id, h.estado, v.activo, v.soat_vence, v.rtm_vence,"
                " exists (select 1 from app.vehiculo_conductores vc"
                "   where vc.vehiculo_id = v.id and vc.repartidor_id = h.repartidor_id) as autorizado"
                " from app.hojas_ruta h join app.repartidores r on r.id = h.repartidor_id"
                " join app.vehiculos v on v.id = h.vehiculo_id"
                " where r.usuario_id = :u and h.fecha = (now() at time zone 'America/Bogota')::date"
            ),
            {"u": repartidor},
        ).one()
        hojas = c.execute(
            text("select hoja_ruta_id from app.bultos where envio_id = :e order by codigo"), {"e": envio}
        ).scalars()
        payloads = dict(
            c.execute(
                text(
                    "select tipo::text, payload - '_servidor' from app.eventos where envio_id = :e"
                    " and tipo in ('ASIGNADO', 'CUSTODIA_REPARTIDOR')"
                ),
                {"e": envio},
            ).all()
        )
    assert hoja.estado == "ABIERTA" and hoja.activo and hoja.autorizado
    assert hoja.soat_vence is not None and hoja.rtm_vence is not None
    assert list(hojas) == [hoja.id, hoja.id]
    en_hoja = {"hoja_ruta_id": str(hoja.id), "vehiculo_id": str(hoja.vehiculo_id)}
    assert payloads == {
        "ASIGNADO": en_hoja | {"repartidor_id": str(hoja.repartidor_id)},
        "CUSTODIA_REPARTIDOR": en_hoja,
    }

    assert _sembrar(cuenta_confirmada, actores_confirmados) == 0
    assert "0 registrados, 6 duplicados" in capsys.readouterr().out
    assert main(["comparar", "--cuenta", str(cuenta_confirmada)]) == 0
    assert "distintos: 0" in capsys.readouterr().out


def test_sembrar_sin_ficha_activa_sale_1(
    cuenta_confirmada: uuid.UUID,
    actores_confirmados: Actores,
    engine_admin: Engine,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Sin ficha activa no hay hoja del repartidor: avisa sin registrar nada."""
    interno, _ = actores_confirmados
    assert _sembrar(cuenta_confirmada, (interno, interno)) == 1
    salida = capsys.readouterr()
    assert salida.out == ""
    assert "ficha activa" in salida.err
    with engine_admin.connect() as c:
        eventos = c.execute(
            text("select count(*) from app.eventos where cuenta_id = :c"), {"c": cuenta_confirmada}
        ).scalar_one()
    assert eventos == 0


def test_sembrar_dos_veces_es_duplicado_y_comparar_la_cuenta_da_cero(
    cuenta_confirmada: uuid.UUID, actores_confirmados: Actores, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _sembrar(cuenta_confirmada, actores_confirmados) == 0
    primero = _envio_impreso(capsys.readouterr().out)

    assert _sembrar(cuenta_confirmada, actores_confirmados) == 0
    salida = capsys.readouterr().out
    assert "0 registrados, 6 duplicados" in salida
    assert _envio_impreso(salida) == primero

    assert main(["comparar", "--cuenta", str(cuenta_confirmada)]) == 0
    assert capsys.readouterr().out.splitlines() == ["revisados: 1, iguales: 1, distintos: 0"]


def test_comparar_toda_la_base_local(
    cuenta_confirmada: uuid.UUID, actores_confirmados: Actores, capsys: pytest.CaptureFixture[str]
) -> None:
    """Corrida global: toda la base local (incluido lo que dejaron otras pruebas) coincide con su
    derivación."""
    assert _sembrar(cuenta_confirmada, actores_confirmados) == 0
    capsys.readouterr()
    codigo = main(["comparar"])
    salida = capsys.readouterr().out
    assert "distintos: 0" in salida, salida
    assert codigo == 0


def test_sembrar_con_actor_externo_o_inexistente_sale_1(
    cuenta_confirmada: uuid.UUID,
    actores_confirmados: Actores,
    engine_admin: Engine,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with Session(engine_admin) as s:
        externo = crear_actor(s, "consulta", cuenta_id=cuenta_confirmada)
        s.commit()
    _, repartidor = actores_confirmados
    assert _sembrar(cuenta_confirmada, (externo, repartidor)) == 1
    assert _sembrar(cuenta_confirmada, (uuid.uuid4(), repartidor)) == 1
    salida = capsys.readouterr()
    assert salida.out == ""
    assert "interno activo" in salida.err


def test_sembrar_sin_permiso_avisa_el_codigo(
    cuenta_confirmada: uuid.UUID,
    actores_confirmados: Actores,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """El repartidor como actor interno no tiene `envios.crear`: el servicio lo rechaza (D-06)."""
    _, repartidor = actores_confirmados
    assert _sembrar(cuenta_confirmada, (repartidor, repartidor)) == 1
    salida = capsys.readouterr()
    assert salida.out == ""
    assert salida.err.strip() == "custodia: EVENTO_SIN_PERMISO"


# --- comparación con proyecciones fabricadas -------------------------------------------------------

B1, B2 = uuid.uuid4(), uuid.uuid4()
REPARTIDOR = uuid.uuid4()


def _derivada() -> ProyeccionEnvio:
    return ProyeccionEnvio(
        (
            EstadoBulto(B1, "A-1", EstadoOperativo.EN_PODER_REPARTIDOR, TipoCustodia.REPARTIDOR, REPARTIDOR),
            EstadoBulto(B2, "A-2", EstadoOperativo.ASIGNADO, TipoCustodia.BODEGA, BODEGA_PRINCIPAL),
        ),
        EstadoRecaudo.NO_APLICA,
        EstadoFacturacion.NO_FACTURABLE,
        frozenset(),
    )


def _guardado(
    *,
    envio: EnvioGuardado | None = None,
    b1: BultoGuardado = ("EN_PODER_REPARTIDOR", "REPARTIDOR", REPARTIDOR, None),
    b2: BultoGuardado = ("ASIGNADO", "BODEGA", BODEGA_PRINCIPAL, None),
) -> Guardado:
    p = _derivada().como_proyeccion()
    assert p.estado is not None
    fila = envio or (p.estado.value, p.custodia_tipo.value, p.custodia_id)
    return Guardado(fila, {B1: b1, B2: b2})


def test_difiere_compara_envio_y_cada_bulto() -> None:
    derivada = _derivada()
    assert not difiere(_guardado(), derivada)
    assert difiere(_guardado(b2=("ASIGNADO", "BODEGA", None, None)), derivada)  # bodega nula ≠ principal
    assert difiere(_guardado(b1=("EN_RUTA", "REPARTIDOR", REPARTIDOR, None)), derivada)
    agregado = derivada.como_proyeccion()
    assert (agregado.estado, agregado.custodia_tipo) == (EstadoOperativo.ASIGNADO, TipoCustodia.BODEGA)
    assert difiere(_guardado(envio=("ASIGNADO", "BODEGA", None)), derivada)
    assert difiere(_guardado(envio=("EN_PODER_REPARTIDOR", "REPARTIDOR", REPARTIDOR)), derivada)


def test_comparar_con_diferencias_sale_1_y_lista_hasta_el_limite(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    distintos = [uuid.uuid4() for _ in range(3)]

    def _falso(cuenta: uuid.UUID | None) -> Iterator[tuple[uuid.UUID, bool]]:
        assert cuenta is None
        yield uuid.uuid4(), True
        for d in distintos:
            yield d, False

    monkeypatch.setattr(cli_custodia, "_iguales", _falso)
    assert main(["comparar", "--limite", "2"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "revisados: 4, iguales: 1, distintos: 3",
        f"distinto: {distintos[0]}",
        f"distinto: {distintos[1]}",
    ]


# --- guardia de ambiente (regla 9) -----------------------------------------------------------------


def _sin_conexion(monkeypatch: pytest.MonkeyPatch) -> None:
    def _prohibida() -> None:
        raise AssertionError("la guardia debe salir antes de abrir conexión")

    monkeypatch.setattr(cli_custodia, "SessionLocal", _prohibida)
    monkeypatch.setattr(cli_custodia, "cargar_usuario", _prohibida)


@pytest.mark.parametrize("ambiente", ["prod", "production", "staging", "PROD"])
def test_ambiente_no_permitido_sale_3_sin_conexion(
    ambiente: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _sin_conexion(monkeypatch)
    monkeypatch.setenv("APP_ENV", ambiente)
    monkeypatch.setattr(get_settings(), "app_env", ambiente)
    assert main(["comparar"]) == 3
    assert "regla 9" in capsys.readouterr().err


def test_sin_app_env_explicito_sale_3_sin_conexion(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """WR-01: sin APP_ENV en el entorno no corre, aunque la configuración diga `local` por defecto."""
    _sin_conexion(monkeypatch)
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setattr(get_settings(), "app_env", "local")
    assert main(["comparar"]) == 3
    assert "regla 9" in capsys.readouterr().err


@pytest.mark.parametrize("explicito", ["", "  ", "prod"])
def test_app_env_vacio_o_distinto_de_la_configuracion(
    explicito: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """APP_ENV vacío, o distinto del que lee la configuración (p. ej. un `.env` de dev con APP_ENV=prod en
    el entorno), se niega."""
    monkeypatch.setenv("APP_ENV", explicito)
    monkeypatch.setattr(get_settings(), "app_env", "dev")
    assert not cli_custodia.ambiente_permitido(["comparar"])


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://u:p@db.prod.example.com:5432/postgres",
        "postgresql://u:p@127.0.0.1:5432/lucg_PROD",
        "no es una url",
    ],
)
def test_database_url_de_prod_o_ilegible_se_niega(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "database_url", url)
    assert not cli_custodia.ambiente_permitido(["comparar"])


@pytest.mark.parametrize(
    "argv",
    [
        ["comparar", "--cuenta", "prod"],
        ["sembrar", "--cuenta", "x-Prod-y", "--actor-interno", "a", "--actor-repartidor", "b"],
    ],
)
def test_argumento_con_prod_sale_3(
    argv: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _sin_conexion(monkeypatch)
    assert main(argv) == 3
    assert "regla 9" in capsys.readouterr().err


@pytest.mark.parametrize("ambiente", ["local", "test", "dev", "DEV"])
def test_ambientes_permitidos(ambiente: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", ambiente)
    monkeypatch.setattr(get_settings(), "app_env", ambiente)
    assert cli_custodia.ambiente_permitido(["comparar"])


def test_argumentos_invalidos_salen_1(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["sembrar", "--cuenta", "no-es-uuid"]) == 1
    assert main([]) == 1
    capsys.readouterr()


def test_error_inesperado_avisa_solo_el_tipo(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def _falla(cuenta: uuid.UUID | None) -> Iterator[tuple[uuid.UUID, bool]]:
        raise RuntimeError("detalle con parámetros que no debe salir")
        yield  # pragma: no cover

    monkeypatch.setattr(cli_custodia, "_iguales", _falla)
    assert main(["comparar"]) == 1
    salida = capsys.readouterr()
    assert salida.err.strip() == "custodia: operación interrumpida (RuntimeError)"
    assert "parámetros" not in salida.err


def test_difiere_compara_la_zona_del_envio() -> None:
    zona = uuid.uuid4()
    con_zona = replace(_derivada(), zona_id=zona)
    assert not difiere(replace(_guardado(), zona_id=zona), con_zona)
    assert difiere(_guardado(), con_zona)  # guardada sin zona, derivada con zona
    assert difiere(replace(_guardado(), zona_id=uuid.uuid4()), con_zona)
    assert difiere(replace(_guardado(), zona_id=zona), _derivada())


def test_sembrar_clasifica_con_zona_y_comparar_da_cero(
    cuenta_confirmada: uuid.UUID,
    actores_confirmados: Actores,
    engine_admin: Engine,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert _sembrar(cuenta_confirmada, actores_confirmados) == 0
    envio = _envio_impreso(capsys.readouterr().out)
    with engine_admin.connect() as c:
        zona = c.execute(text("select zona_id from app.envios where id = :e"), {"e": envio}).scalar_one()
        activa = c.execute(text("select activo from app.zonas where id = :z"), {"z": zona}).scalar_one()
    assert zona is not None and activa
    assert main(["comparar", "--cuenta", str(cuenta_confirmada)]) == 0
    assert "distintos: 0" in capsys.readouterr().out


# --- hoja vigente del bulto (ADR-029 §2, fase 3.1) ---------------------------------------------------

HOJA = uuid.uuid4()


def test_difiere_compara_la_hoja_de_cada_bulto() -> None:
    derivada = _derivada()
    con_hoja = replace(derivada, bultos=(replace(derivada.bultos[0], hoja_ruta_id=HOJA), derivada.bultos[1]))
    en_hoja: BultoGuardado = ("EN_PODER_REPARTIDOR", "REPARTIDOR", REPARTIDOR, HOJA)
    assert not difiere(_guardado(b1=en_hoja), con_hoja)
    assert difiere(_guardado(), con_hoja)  # guardada sin hoja, derivada con hoja
    assert difiere(_guardado(b1=en_hoja), derivada)  # guardada con hoja, derivada sin hoja
    assert difiere(_guardado(b1=("EN_PODER_REPARTIDOR", "REPARTIDOR", REPARTIDOR, uuid.uuid4())), con_hoja)


def _hoja_sin_trigger(engine_admin: Engine, bulto: uuid.UUID, hoja: uuid.UUID | None) -> None:
    """Cambia la hoja del bulto saltando el trigger de la proyección (como postgres, confirmado)."""
    with engine_admin.begin() as c:
        c.execute(text("set local session_replication_role = replica"))
        c.execute(text("update app.bultos set hoja_ruta_id = :h where id = :b"), {"h": hoja, "b": bulto})


def test_comparar_con_hoja_guardada_da_cero_y_detecta_la_hoja_cambiada(
    cuenta_confirmada: uuid.UUID,
    actores_confirmados: Actores,
    engine_admin: Engine,
    engine_lucg: Engine,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Desasigna y re-asigna el bulto 2 del envío sembrado a la hoja real de la siembra: `comparar` da 0
    distintos; con la columna cambiada sin evento, 1. Al final se restaura la hoja: la base local queda igual
    a su derivación."""
    interno, _ = actores_confirmados
    assert _sembrar(cuenta_confirmada, actores_confirmados) == 0
    envio = _envio_impreso(capsys.readouterr().out)
    with Session(engine_lucg) as s:
        fijar_contexto(s, "lucg", None, ["superadministrador"], interno)
        _, bulto = s.execute(
            text("select id from app.bultos where envio_id = :e order by codigo"), {"e": envio}
        ).scalars()
        hoja = s.execute(
            text(
                "select h.id, h.vehiculo_id, h.repartidor_id from app.hojas_ruta h"
                " join app.bultos b on b.hoja_ruta_id = h.id where b.id = :b"
            ),
            {"b": bulto},
        ).one()
        payloads = {
            TipoEvento.DESASIGNADO: {"hoja_ruta_id": str(hoja.id)},
            TipoEvento.ASIGNADO: {
                "hoja_ruta_id": str(hoja.id),
                "vehiculo_id": str(hoja.vehiculo_id),
                "repartidor_id": str(hoja.repartidor_id),
            },
        }
        for tipo, payload in payloads.items():
            ev = nuevo_evento(
                tipo, ActorTipo.USUARIO, actor_id=interno, envio_id=envio, bulto_id=bulto, payload=payload
            )
            registrar_evento(s, ev)
        s.commit()
    with engine_admin.connect() as c:
        guardada = c.execute(text("select hoja_ruta_id from app.bultos where id = :b"), {"b": bulto})
        assert guardada.scalar_one() == hoja.id

    assert main(["comparar", "--cuenta", str(cuenta_confirmada)]) == 0
    assert capsys.readouterr().out.splitlines() == ["revisados: 1, iguales: 1, distintos: 0"]

    _hoja_sin_trigger(engine_admin, bulto, None)
    try:
        assert main(["comparar", "--cuenta", str(cuenta_confirmada)]) == 1
        assert capsys.readouterr().out.splitlines() == [
            "revisados: 1, iguales: 0, distintos: 1",
            f"distinto: {envio}",
        ]
    finally:
        _hoja_sin_trigger(engine_admin, bulto, hoja.id)
    assert main(["comparar", "--cuenta", str(cuenta_confirmada)]) == 0
    capsys.readouterr()
