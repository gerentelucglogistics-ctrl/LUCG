"""La consulta de indicadores sobre la base (R53; D-10 a D-13 de 4.3; ADR-037 §10, §11).

Todo corre en la transacción externa de `sesion_lucg` y se revierte. La base local es compartida: las cifras
exactas se miran siempre por cuenta.
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import MagicMock

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.modules.operacion import reporte_indicadores
from app.modules.operacion.esquemas import FilaIndicadoresOut, IndicadoresOut
from app.modules.operacion.lectura import MAX_DIAS_INDICADORES
from app.modules.operacion.reporte_indicadores import indicadores
from tests.fabricas import crear_cuenta
from tests.fabricas_rutas import crear_hoja, crear_repartidor_con_usuario, vehiculo_apto
from tests.operacion.conftest import (
    DIA,
    MUNICIPIO,
    A,
    Ev,
    T,
    en,
    imile_entrega,
    llegada,
    mas,
    recepcion,
    sembrar,
    transferencia,
)

AHORA = en(mas(10))
COORDINADOR = Principal(user_id=str(uuid.uuid4()), org_tipo="lucg", org_id=None, roles=["coordinador"])


def _consultar(
    s: Session,
    cuenta_id: uuid.UUID | None,
    *,
    desde: date = DIA,
    hasta: date | None = None,
    ahora: datetime = AHORA,
) -> IndicadoresOut:
    return indicadores(s, COORDINADOR, desde=desde, hasta=hasta or mas(2), cuenta_id=cuenta_id, ahora=ahora)


def _pct(numerador: int, divisor: int, porcentaje: str | None) -> dict[str, Any]:
    return {
        "numerador": numerador,
        "divisor": divisor,
        "porcentaje": None if porcentaje is None else Decimal(porcentaje),
    }


def _fila(
    nombre: str,
    *,
    recibidos: int,
    entrega: dict[str, Any],
    cumplimiento: dict[str, Any],
    novedades: dict[str, Any],
    destinatario: int = 0,
    intentos: int = 0,
    entregados: int = 0,
    sin_hoja: int = 0,
) -> dict[str, Any]:
    return {
        "nombre": nombre,
        "recibidos": recibidos,
        "envios_recibidos": recibidos,
        "entrega_sobre_recibidos": entrega,
        "cumplimiento": cumplimiento,
        "tasa_novedades": novedades,
        "novedades_por_origen": {
            "destinatario": destinatario,
            "remitente": 0,
            "lucg": 0,
            "externo": 0,
            "otro": 0,
        },
        "intentos": intentos,
        "pendientes_cierre": 0,
        "entregados": entregados,
        "entregas_sin_hoja": sin_hoja,
    }


@dataclass(frozen=True)
class Historia:
    """Tres envíos de una cuenta: A entrega el suyo a tiempo; A transfiere otro a B, que lo intenta sin éxito
    y ya estaba tarde; IMILE entrega un tercero sin hoja y con un DA sin equivalencia."""

    cuenta: uuid.UUID
    cuenta_nombre: str
    nombre_a: str
    nombre_b: str


def _repartidor(s: Session) -> tuple[uuid.UUID, uuid.UUID, str]:
    """(usuario, hoja, nombre)."""
    persona = crear_repartidor_con_usuario(s, con_licencia=False)
    hoja = crear_hoja(s, repartidor_id=persona.repartidor_id, vehiculo_id=vehiculo_apto(s))
    nombre = s.execute(
        text("select nombre from app.repartidores where id = :r"), {"r": persona.repartidor_id}
    ).scalar_one()
    return persona.usuario_id, hoja, nombre


def _historia(s: Session) -> Historia:
    cuenta = crear_cuenta(s)
    ua, hoja_a, nombre_a = _repartidor(s)
    ub, hoja_b, nombre_b = _repartidor(s)
    causa = s.execute(
        text("select codigo from app.causas_novedad where origen = 'DESTINATARIO' order by codigo limit 1")
    ).scalar_one()
    sembrar(
        s,
        cuenta,
        [
            *llegada(),
            *recepcion(DIA, ua, hoja_a),
            Ev(T.RUTA_INICIADA, en(DIA, 9), actor_id=ua),
            Ev(T.INTENTO_EXITOSO, en(DIA, 14), actor_id=ua, payload={"hoja_ruta_id": str(hoja_a)}),
        ],
        fecha_limite=en(mas(1), 23, 59),
    )
    sembrar(
        s,
        cuenta,
        [
            *llegada(),
            *recepcion(DIA, ua, hoja_a),
            *transferencia(DIA, ub, hoja_b),
            Ev(T.RUTA_INICIADA, en(DIA, 11), actor_id=ub),
            Ev(T.INTENTO_FALLIDO, en(DIA, 17), A.USUARIO, ub, payload={"causa": causa}),
            Ev(T.RETORNO_BODEGA, en(DIA, 18), actor_id=ub),
        ],
        fecha_limite=en(DIA, 16),
    )
    sembrar(
        s,
        cuenta,
        llegada() + imile_entrega(DIA, "nadie conocido"),
        fecha_limite=en(mas(1), 23, 59),
    )
    nombre = s.execute(text("select nombre from app.cuentas where id = :c"), {"c": cuenta}).scalar_one()
    return Historia(cuenta, nombre, nombre_a, nombre_b)


def _volcar(filas: list[FilaIndicadoresOut]) -> list[dict[str, Any]]:
    return [f.model_dump() for f in filas]


def _totales_de(nombre: str) -> dict[str, Any]:
    """La fila del municipio y la de la cuenta: los tres envíos."""
    return _fila(
        nombre,
        recibidos=2,
        entrega=_pct(1, 2, "50.0"),
        cumplimiento=_pct(2, 3, "66.7"),
        novedades=_pct(1, 2, "50.0"),
        destinatario=1,
        intentos=2,
        entregados=2,
        sin_hoja=1,
    )


def test_las_tres_tablas_de_una_historia_real(sesion_lucg: Session) -> None:
    s = sesion_lucg
    h = _historia(s)

    r = _consultar(s, h.cuenta)

    de_a = _fila(
        h.nombre_a,
        recibidos=1,
        entrega=_pct(1, 1, "100"),
        cumplimiento=_pct(1, 1, "100"),
        novedades=_pct(0, 1, "0"),
        intentos=1,
        entregados=1,
    )
    de_b = _fila(
        h.nombre_b,
        recibidos=1,
        entrega=_pct(0, 1, "0"),
        cumplimiento=_pct(0, 1, "0"),
        novedades=_pct(1, 1, "100"),
        destinatario=1,
        intentos=1,
    )
    sin_identificar = _fila(
        "Sin repartidor identificado",
        recibidos=0,
        entrega=_pct(0, 0, None),
        cumplimiento=_pct(1, 1, "100"),
        novedades=_pct(0, 0, None),
        entregados=1,
        sin_hoja=1,
    )
    municipio = s.execute(
        text("select nombre from app.municipios where codigo = :m"), {"m": MUNICIPIO}
    ).scalar_one()
    assert _volcar(r.por_repartidor) == [
        *sorted([de_a, de_b], key=lambda f: f["nombre"].lower()),
        sin_identificar,
    ]
    assert _volcar(r.por_municipio) == [_totales_de(municipio)]
    assert _volcar(r.por_cuenta) == [_totales_de(h.cuenta_nombre)]
    assert (r.desde, r.hasta, r.cuenta_id, r.cuenta_nombre) == (DIA, mas(2), h.cuenta, h.cuenta_nombre)
    assert (r.calculado_en, r.maximo_dias, r.no_derivables) == (AHORA, MAX_DIAS_INDICADORES, 0)


def test_sin_filtro_salen_todas_las_cuentas(sesion_lucg: Session) -> None:
    s = sesion_lucg
    h = _historia(s)
    otra = crear_cuenta(s, f"Otra {uuid.uuid4().hex[:8]}")
    sembrar(s, otra, llegada() + imile_entrega(DIA))
    nombre_otra = s.execute(text("select nombre from app.cuentas where id = :c"), {"c": otra}).scalar_one()

    todas = _consultar(s, None)
    una = _consultar(s, h.cuenta)

    assert {h.cuenta_nombre, nombre_otra} <= {f.nombre for f in todas.por_cuenta}
    assert (todas.cuenta_id, todas.cuenta_nombre) == (None, None)
    assert [f.nombre for f in una.por_cuenta] == [h.cuenta_nombre]
    assert [f.entregados for f in una.por_municipio] == [2]


def test_un_envio_ilegible_se_cuenta_y_el_resto_queda_completo(
    sesion_lucg: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = sesion_lucg
    h = _historia(s)
    antes = _consultar(s, h.cuenta)
    # Un intento exitoso como primer evento no está en la matriz.
    sembrar(s, h.cuenta, [Ev(T.INTENTO_EXITOSO, en(DIA))])
    aviso = MagicMock()
    monkeypatch.setattr(reporte_indicadores.sentry_sdk, "capture_message", aviso)

    r = _consultar(s, h.cuenta)

    assert r.no_derivables == 1
    assert r.model_dump(exclude={"no_derivables"}) == antes.model_dump(exclude={"no_derivables"})
    aviso.assert_called_once()
    tags = aviso.call_args.kwargs["tags"]
    assert tags["envios"] == "1"
    assert tags["tipos"]


def test_sin_movimientos_las_tres_tablas_van_vacias(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)

    r = _consultar(sesion_lucg, cuenta)

    assert (r.por_repartidor, r.por_municipio, r.por_cuenta, r.no_derivables) == ([], [], [], 0)
    assert r.cuenta_nombre


@pytest.mark.parametrize(
    ("desde", "hasta", "codigo", "campo"),
    [
        (mas(1), DIA, "RANGO_INVALIDO", "desde"),
        (mas(-MAX_DIAS_INDICADORES), DIA, "RANGO_MUY_LARGO", "hasta"),
        (mas(9), mas(11), "FECHA_FUTURA", "hasta"),
        (date(2019, 12, 31), date(2020, 1, 2), "RANGO_INVALIDO", "desde"),
        (date.min, date.max, "FECHA_FUTURA", "hasta"),
    ],
)
def test_rango_que_no_se_consulta(
    sesion_lucg: Session, desde: date, hasta: date, codigo: str, campo: str
) -> None:
    with pytest.raises(ErrorDominio) as error:
        _consultar(sesion_lucg, None, desde=desde, hasta=hasta, ahora=AHORA)

    assert (error.value.codigo, error.value.status) == (codigo, 422)
    assert error.value.extra is not None
    assert error.value.extra["campo"] == campo
    if codigo == "RANGO_MUY_LARGO":
        assert error.value.extra["maximo"] == MAX_DIAS_INDICADORES


def test_el_maximo_de_dias_y_hoy_si_se_consultan(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    hasta = DIA + timedelta(days=MAX_DIAS_INDICADORES - 1)

    r = _consultar(sesion_lucg, cuenta, hasta=hasta, ahora=en(hasta, 0, 1))

    assert r.hasta == hasta


def test_la_respuesta_no_trae_totales_ni_datos_del_repartidor() -> None:
    assert set(IndicadoresOut.model_fields) == {
        "desde",
        "hasta",
        "cuenta_id",
        "cuenta_nombre",
        "calculado_en",
        "maximo_dias",
        "no_derivables",
        "por_repartidor",
        "por_municipio",
        "por_cuenta",
    }
    assert set(FilaIndicadoresOut.model_fields) == set(_totales_de(""))
