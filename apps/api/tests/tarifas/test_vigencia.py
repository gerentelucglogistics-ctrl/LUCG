"""Cadena de vigencias de la tarifa y precio de lo aceptado desde que empieza (D-05, D-07, D-08, D-12, D-22;
ADR-040 §3, §5 y §6).

Montos ficticios. Las fechas se escriben en días desde hoy (Bogotá).
"""

import uuid
from collections.abc import Iterator
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.tarifas import lotes, precios, vigencia
from app.modules.tarifas.calculo import Destino, Valores
from app.modules.tarifas.errores import TarifaRetroactiva
from app.modules.tarifas.esquemas import TarifaCuentaIn
from tests.envios.conftest import Actores
from tests.fabricas import CONTEXTO_COORDINADOR, crear_cuenta, crear_tarifa_cuenta, crear_usuario
from tests.fabricas_bodega import APARTADO, crear_zona
from tests.inventario.conftest import error_dominio
from tests.tarifas.test_precios import corregir, en_lista
from tests.tarifas.test_recorrido import _crear as crear_envio
from tests.tarifas.test_recorrido import _fila as precio_guardado
from tests.tarifas.test_recorrido import _historial as historial

TURBO = "05837"
VALORES = {
    "base": 1000,
    "kilos_incluidos": 2,
    "kilo_adicional": 100,
    "bulto_adicional": 50,
    "devolucion": 300,
}
Cadena = list[tuple[int, int | None]]


def _datos(desde: int, base: int = 1000, excepciones: tuple[dict[str, Any], ...] = ()) -> TarifaCuentaIn:
    return TarifaCuentaIn.model_validate(
        {
            "vigente_desde": hoy_bogota() + timedelta(days=desde),
            "valores": VALORES | {"base": base},
            "excepciones": excepciones,
        }
    )


class Tarifas:
    """Alta y edición como superadministrador, con las fechas en días desde hoy."""

    def __init__(self, s: Session, actores: Actores, cuenta: uuid.UUID | None) -> None:
        self.s, self.cuenta, self.actor = s, cuenta, actores["superadministrador"]

    def crear(self, desde: int, **datos: Any) -> uuid.UUID:
        return vigencia.crear(
            self.s, self.cuenta, _datos(desde, **datos), hoy=hoy_bogota(), actor_id=self.actor
        )

    def editar(self, tarifa: uuid.UUID, desde: int, *, vista: int | None = None, **datos: Any) -> uuid.UUID:
        """Sin `vista`, quien edita vio la revisión actual."""
        if vista is None:
            actual = text("select revision_actual from app.tarifas_cuenta where id = :t")
            vista = self.s.execute(actual, {"t": tarifa}).scalar_one_or_none() or 1
        return vigencia.editar_programada(
            self.s,
            tarifa,
            _datos(desde, **datos),
            revision_vista=vista,
            hoy=hoy_bogota(),
            actor_id=self.actor,
        )

    def cadena(self) -> Cadena:
        filas = self.s.execute(
            text(
                "select vigente_desde - cast(:h as date), vigente_hasta - cast(:h as date)"
                " from app.tarifas_cuenta where cuenta_id is not distinct from cast(:c as uuid)"
                " order by vigente_desde"
            ),
            {"c": self.cuenta, "h": hoy_bogota()},
        )
        return [(desde, hasta) for desde, hasta in filas]

    def minima(self, tarifa: uuid.UUID | None = None) -> tuple[int, str]:
        m = vigencia.fecha_minima(self.s, self.cuenta, hoy=hoy_bogota(), excluir_tarifa=tarifa)
        return (m.fecha - hoy_bogota()).days, m.razon


@pytest.fixture
def tarifas(sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID) -> Tarifas:
    return Tarifas(sesion_lucg, actores, cuenta_directo)


def _revisiones(s: Session, tarifa: uuid.UUID) -> list[tuple[int, str, uuid.UUID, int]]:
    filas = s.execute(
        text(
            "select r.numero, r.tipo, r.creado_por, v.base from app.tarifa_revisiones r"
            " join app.tarifa_valores v on v.revision_id = r.id and v.municipio_codigo is null"
            " where r.tarifa_id = :t order by r.numero"
        ),
        {"t": tarifa},
    )
    return [tuple(f) for f in filas]


def _aceptar(s: Session, envio: uuid.UUID, dia: int) -> None:
    """Deja el envío sin tarifa y aceptado ese día (la creación siempre es de hoy)."""
    s.execute(
        text(
            "update app.precios_envio set situacion_precio = 'SIN_TARIFA', fecha_aceptacion = :d"
            " where envio_id = :e"
        ),
        {"e": envio, "d": hoy_bogota() + timedelta(days=dia)},
    )


# --- alta -------------------------------------------------------------------------------------------


def test_la_siguiente_empieza_manana_y_cierra_la_vigente_hoy(sesion_lucg: Session, tarifas: Tarifas) -> None:
    primera = tarifas.crear(0)
    with pytest.raises(TarifaRetroactiva) as e:
        tarifas.crear(0)
    assert e.value.extra == {
        "campo": "vigente_desde",
        "fecha_minima": (hoy_bogota() + timedelta(days=1)).isoformat(),
        "razon": "SIGUIENTE",
    }

    tarifas.crear(1, base=2000)

    assert tarifas.cadena() == [(0, 0), (1, None)]
    antes, despues = sesion_lucg.execute(
        text(
            "select valor_anterior ->> 'vigente_hasta', valor_nuevo ->> 'vigente_hasta' from app.auditoria"
            " where accion = 'TARIFA_CERRADA' and objeto_id = :t"
        ),
        {"t": primera},
    ).one()
    assert (antes, despues) == (None, hoy_bogota().isoformat())


def test_con_una_programada_la_nueva_va_despues_y_la_vigente_no_cambia(tarifas: Tarifas) -> None:
    tarifas.crear(0)
    tarifas.crear(5)
    with error_dominio("TARIFA_RETROACTIVA", 422):
        tarifas.crear(5)

    tarifas.crear(6)

    assert tarifas.cadena() == [(0, 4), (5, 5), (6, None)]


def test_fecha_minima_del_alta(tarifas: Tarifas) -> None:
    assert tarifas.minima() == (0, "PRIMERA")
    tarifas.crear(0)
    assert tarifas.minima() == (1, "SIGUIENTE")
    tarifas.crear(5)
    assert tarifas.minima() == (6, "CON_PROGRAMADA")


def test_despues_de_una_tarifa_ya_cerrada_puede_empezar_hoy(tarifas: Tarifas) -> None:
    ayer = hoy_bogota() - timedelta(days=1)
    crear_tarifa_cuenta(tarifas.s, tarifas.cuenta, ayer, VALORES, vigente_hasta=ayer)

    assert tarifas.minima() == (0, "PRIMERA")
    tarifas.crear(0)

    assert tarifas.cadena() == [(-1, -1), (0, None)]


def test_la_cadena_de_la_general_es_aparte(sesion_lucg: Session, actores: Actores, tarifas: Tarifas) -> None:
    general = Tarifas(sesion_lucg, actores, None)
    general.crear(0)

    assert (general.minima(), tarifas.minima()) == ((1, "SIGUIENTE"), (0, "PRIMERA"))
    tarifas.crear(0)
    general.crear(3)

    assert general.cadena() == [(0, 2), (3, None)]
    assert tarifas.cadena() == [(0, None)]


# --- dos a la vez -------------------------------------------------------------------------------------


@pytest.fixture
def otra_alta(engine_lucg: Engine) -> Iterator[Session]:
    """Otra conexión con un alta sin terminar; se revierte."""
    with Session(engine_lucg) as s:
        s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
        actor = crear_usuario(s, ["superadministrador"])
        cuenta = crear_cuenta(s, tipo="DIRECTO")
        vigencia.crear(s, cuenta, _datos(0), hoy=hoy_bogota(), actor_id=actor)
        yield s
        s.rollback()


def test_mientras_un_alta_no_termina_la_otra_recibe_409(
    otra_alta: Session, tarifas: Tarifas, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(precios, "ESPERA_MAXIMA_S", 0.0)

    with error_dominio("TARIFAS_OCUPADAS", 409):
        tarifas.crear(0)

    assert tarifas.cadena() == []
    otra_alta.rollback()
    tarifas.crear(0)
    assert tarifas.cadena() == [(0, None)]


def test_dos_altas_a_la_vez_de_la_misma_cuenta(engine_lucg: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    """Con transacciones reales: deja una cuenta y su tarifa ficticias en la base local."""
    monkeypatch.setattr(precios, "ESPERA_MAXIMA_S", 0.0)
    with Session(engine_lucg) as primera, Session(engine_lucg) as segunda:
        primera.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
        actor = crear_usuario(primera, ["superadministrador"])
        cuenta = crear_cuenta(primera, tipo="DIRECTO")
        primera.commit()

        def alta(s: Session) -> None:
            s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
            vigencia.crear(s, cuenta, _datos(0), hoy=hoy_bogota(), actor_id=actor)

        alta(primera)
        with error_dominio("TARIFAS_OCUPADAS", 409):
            alta(segunda)
        segunda.rollback()
        primera.commit()
        with error_dominio("TARIFA_RETROACTIVA", 422):
            alta(segunda)
        cadena = text("select count(*) from app.tarifas_cuenta where cuenta_id = :c")
        assert segunda.execute(cadena, {"c": cuenta}).scalar_one() == 1
        segunda.rollback()


def test_la_base_impide_el_traslape_aunque_no_se_vea_la_otra(
    tarifas: Tarifas, monkeypatch: pytest.MonkeyPatch
) -> None:
    tarifas.crear(0)
    monkeypatch.setattr(vigencia, "_anterior", lambda *a, **k: None)

    with error_dominio("TARIFA_TRASLAPADA", 409):
        tarifas.crear(0)

    assert tarifas.cadena() == [(0, None)]


# --- editar la programada -------------------------------------------------------------------------------


def test_editar_crea_la_revision_editada(sesion_lucg: Session, tarifas: Tarifas) -> None:
    programada = tarifas.crear(5, excepciones=({"municipio_codigo": TURBO, "base": 7000},))

    assert tarifas.editar(programada, 5, base=2000) == programada

    assert tarifas.cadena() == [(5, None)]
    assert _revisiones(sesion_lucg, programada) == [
        (1, "CREADA", tarifas.actor, 1000),
        (2, "EDITADA", tarifas.actor, 2000),
    ]
    antes, despues = sesion_lucg.execute(
        text(
            "select valor_anterior, valor_nuevo from app.auditoria"
            " where accion = 'TARIFA_EDITADA' and objeto_id = :t"
        ),
        {"t": programada},
    ).one()
    desde = (hoy_bogota() + timedelta(days=5)).isoformat()
    assert antes == {"vigente_desde": desde, "revision": 1}
    assert (despues["vigente_desde"], despues["revision"], despues["valores"]["base"]) == (desde, 2, 2000)


def test_editar_sin_haber_visto_el_ultimo_cambio_409(sesion_lucg: Session, tarifas: Tarifas) -> None:
    programada = tarifas.crear(5)
    tarifas.editar(programada, 5, vista=1, base=2000)

    with error_dominio("TARIFA_CAMBIO", 409):
        tarifas.editar(programada, 6, vista=1, base=3000)

    assert tarifas.cadena() == [(5, None)]
    assert [(n, base) for n, _, _, base in _revisiones(sesion_lucg, programada)] == [(1, 1000), (2, 2000)]


@pytest.mark.parametrize("dias", [0, -1])
def test_una_vigente_o_cerrada_no_se_edita(sesion_lucg: Session, tarifas: Tarifas, dias: int) -> None:
    hasta = hoy_bogota() - timedelta(days=1) if dias else None
    desde = hoy_bogota() + timedelta(days=dias)
    tarifa = crear_tarifa_cuenta(sesion_lucg, tarifas.cuenta, desde, VALORES, vigente_hasta=hasta)

    with error_dominio("TARIFA_NO_EDITABLE", 409):
        tarifas.editar(tarifa, 5)

    assert len(_revisiones(sesion_lucg, tarifa)) == 1


def test_editar_una_tarifa_que_no_existe_404(tarifas: Tarifas) -> None:
    with error_dominio("TARIFA_CUENTA_NO_ENCONTRADA", 404):
        tarifas.editar(uuid.uuid4(), 5)


@pytest.mark.parametrize("nuevo", [8, 2, 1])
def test_mover_la_programada_vuelve_a_cerrar_la_anterior(
    sesion_lucg: Session, tarifas: Tarifas, nuevo: int
) -> None:
    vigente = tarifas.crear(0)
    programada = tarifas.crear(5)

    tarifas.editar(programada, nuevo)

    assert tarifas.cadena() == [(0, nuevo - 1), (nuevo, None)]
    cierres = sesion_lucg.execute(
        text(
            "select valor_nuevo ->> 'vigente_hasta' from app.auditoria"
            " where accion = 'TARIFA_CERRADA' and objeto_id = :t order by id"
        ),
        {"t": vigente},
    ).scalars()
    esperados = [hoy_bogota() + timedelta(days=d) for d in (4, nuevo - 1)]
    assert list(cierres) == [d.isoformat() for d in esperados]


def test_editar_solo_los_valores_no_vuelve_a_cerrar_la_anterior(
    sesion_lucg: Session, tarifas: Tarifas
) -> None:
    tarifas.crear(0)
    programada = tarifas.crear(1)

    tarifas.editar(programada, 1, base=2000)

    assert tarifas.cadena() == [(0, 0), (1, None)]
    cierres = text(
        "select count(*) from app.auditoria where accion = 'TARIFA_CERRADA'"
        " and valor_nuevo ->> 'cuenta_id' = cast(:c as text)"
    )
    assert sesion_lucg.execute(cierres, {"c": tarifas.cuenta}).scalar_one() == 1


def test_fecha_minima_al_editar_y_una_menor_se_rechaza(tarifas: Tarifas) -> None:
    primera = tarifas.crear(3)
    segunda = tarifas.crear(6)
    tercera = tarifas.crear(9)

    assert tarifas.minima(primera) == (0, "PRIMERA")
    assert tarifas.minima(segunda) == (4, "CON_PROGRAMADA")
    assert tarifas.minima(tercera) == (7, "CON_PROGRAMADA")
    for tarifa, desde in ((primera, -1), (segunda, 3), (tercera, 6)):
        with error_dominio("TARIFA_RETROACTIVA", 422):
            tarifas.editar(tarifa, desde)
    assert tarifas.cadena() == [(3, 5), (6, 8), (9, None)]

    tarifas.editar(primera, 0)
    assert tarifas.minima(segunda) == (1, "SIGUIENTE")
    with error_dominio("TARIFA_RETROACTIVA", 422):
        tarifas.editar(segunda, 0)
    tarifas.editar(segunda, 1)
    assert tarifas.cadena() == [(0, 0), (1, 8), (9, None)]


def test_no_pasa_por_encima_de_la_siguiente(tarifas: Tarifas) -> None:
    primera = tarifas.crear(3)
    segunda = tarifas.crear(6)

    with error_dominio("TARIFA_TRASLAPADA", 409):
        tarifas.editar(primera, 6)

    tarifas.editar(primera, 5)  # hasta su propio cierre, sí
    tarifas.editar(segunda, 9)
    tarifas.editar(primera, 6)
    assert tarifas.cadena() == [(6, 8), (9, None)]


# --- precio de lo aceptado desde la fecha ------------------------------------------------------------------


def test_la_primera_tarifa_da_precio_a_lo_aceptado_desde_su_fecha(
    sesion_lucg: Session, actores: Actores, tarifas: Tarifas
) -> None:
    assert tarifas.cuenta is not None
    de_hoy = [
        crear_envio(sesion_lucg, actores, tarifas.cuenta, bultos=2, peso_kg=Decimal("3.5")).envio_id
        for _ in range(2)
    ]
    de_ayer = crear_envio(sesion_lucg, actores, tarifas.cuenta).envio_id
    _aceptar(sesion_lucg, de_ayer, -1)
    ayer_antes = precio_guardado(sesion_lucg, de_ayer)

    tarifa = tarifas.crear(0)

    for envio in de_hoy:
        fila = precio_guardado(sesion_lucg, envio)
        esperado = VALORES | {
            "situacion_precio": "CON_PRECIO",
            "motivo": None,
            "tarifa_id": tarifa,
            "fecha_aceptacion": hoy_bogota(),
            "bultos": 2,
            "bultos_adicionales": 1,
            "peso_kg": Decimal("3.500"),
            "kilos_adicionales": 2,
            "total": 1250,
            "sin_peso": False,
            "asignada_a_mano": False,
        }
        assert {k: fila[k] for k in esperado} == esperado
        sin_tarifa, inicial = historial(sesion_lucg, envio)
        assert (inicial["causa"], inicial["actor_id"], inicial["motivo"]) == ("INICIAL", tarifas.actor, None)
        assert inicial["antes"] == sin_tarifa["despues"]
        assert inicial["despues"]["total"] == 1250
        assert inicial["despues"].keys() == sin_tarifa["despues"].keys()
        revision = text("select id from app.tarifa_revisiones where tarifa_id = :t")
        assert inicial["revision_id"] == sesion_lucg.execute(revision, {"t": tarifa}).scalar_one()
    assert precio_guardado(sesion_lucg, de_ayer) == ayer_antes
    assert len(historial(sesion_lucg, de_ayer)) == 1


def test_el_alta_no_toca_un_envio_congelado(sesion_lucg: Session, actores: Actores, tarifas: Tarifas) -> None:
    """En sus dos formas: fila `cobrado`, que la base rechaza cambiar, y devuelto sin valor (ADR-040 §7)."""
    s, cuenta = sesion_lucg, tarifas.cuenta
    assert cuenta is not None
    cobrado, devuelto, libre = (crear_envio(s, actores, cuenta).envio_id for _ in range(3))
    en_lista(s, devuelto, cuenta, "DEVUELTO", en_lista(s, cobrado, cuenta, "FACTURABLE"))
    corregir(s, actores, devuelto, estado_destino="DEVUELTO_REMITENTE")
    antes = [precio_guardado(s, e) for e in (cobrado, devuelto)]

    tarifas.crear(0)

    assert [precio_guardado(s, e) for e in (cobrado, devuelto)] == antes
    assert precio_guardado(s, libre)["total"] == 1000


def test_una_programada_no_da_precio_hasta_que_empieza(
    sesion_lucg: Session, actores: Actores, tarifas: Tarifas
) -> None:
    assert tarifas.cuenta is not None
    envio = crear_envio(sesion_lucg, actores, tarifas.cuenta).envio_id

    tarifas.crear(1)

    assert precio_guardado(sesion_lucg, envio)["situacion_precio"] == "SIN_TARIFA"
    assert len(historial(sesion_lucg, envio)) == 1


def _comparable(fila: dict[str, Any]) -> dict[str, Any]:
    """Un precio sin lo que cambia de una corrida a otra."""
    ids = ("envio_id", "tarifa_id", "valores_id", "calculado_en")
    return {k: v for k, v in fila.items() if k not in ids}


@pytest.mark.parametrize("general", [False, True], ids=["propia", "general"])
def test_mover_la_primera_a_hoy_equivale_a_crearla_hoy(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, general: bool
) -> None:
    excepciones = ({"municipio_codigo": TURBO, "base": 7000},)

    def _resultado(mover: bool) -> list[Any]:
        punto = sesion_lucg.begin_nested()
        t = Tarifas(sesion_lucg, actores, None if general else cuenta_directo)
        envios = [
            crear_envio(sesion_lucg, actores, cuenta_directo, municipio_codigo=m).envio_id
            for m in (APARTADO, TURBO, None, APARTADO)
        ]
        _aceptar(sesion_lucg, envios[-1], -1)
        if mover:
            t.editar(t.crear(5, base=9999), 0, excepciones=excepciones)
        else:
            t.crear(0, excepciones=excepciones)
        assert t.cadena() == [(0, None)]
        salida = [
            (
                _comparable(precio_guardado(sesion_lucg, e)),
                [
                    (h["causa"], _comparable(h["antes"] or {}), _comparable(h["despues"]))
                    for h in historial(sesion_lucg, e)
                ],
            )
            for e in envios
        ]
        punto.rollback()
        return salida

    creada, movida = _resultado(mover=False), _resultado(mover=True)

    assert movida == creada
    assert [p["total"] for p, _ in creada] == [1000, 7000, None, None]
    assert [len(h) for _, h in creada] == [2, 2, 2, 1]


def test_con_excepciones_y_sin_municipio_queda_anotada_la_tarifa(
    sesion_lucg: Session, actores: Actores, tarifas: Tarifas
) -> None:
    assert tarifas.cuenta is not None
    zona = crear_zona(sesion_lucg, APARTADO)
    sin_municipio = crear_envio(sesion_lucg, actores, tarifas.cuenta, municipio_codigo=None).envio_id

    tarifa = tarifas.crear(0, excepciones=({"municipio_codigo": APARTADO, "zona_id": zona, "base": 7000},))

    fila = precio_guardado(sesion_lucg, sin_municipio)
    assert (fila["situacion_precio"], fila["motivo"], fila["tarifa_id"]) == (
        "SIN_TARIFA",
        "SIN_DESTINO",
        tarifa,
    )
    assert (fila["total"], fila["valores_id"], fila["base"], fila["bultos"]) == (None, None, None, 1)


def test_la_primera_propia_no_cambia_lo_cobrado_con_la_general(
    sesion_lucg: Session, actores: Actores, tarifas: Tarifas
) -> None:
    assert tarifas.cuenta is not None
    Tarifas(sesion_lucg, actores, None).crear(0, base=5000)
    antes = crear_envio(sesion_lucg, actores, tarifas.cuenta).envio_id
    guardado = precio_guardado(sesion_lucg, antes)

    propia = tarifas.crear(0)
    despues = crear_envio(sesion_lucg, actores, tarifas.cuenta).envio_id

    assert guardado["total"] == 5000
    assert precio_guardado(sesion_lucg, antes) == guardado
    assert len(historial(sesion_lucg, antes)) == 1
    nuevo = precio_guardado(sesion_lucg, despues)
    assert (nuevo["total"], nuevo["tarifa_id"]) == (1000, propia)


def test_con_una_propia_futura_sigue_la_general(
    sesion_lucg: Session, actores: Actores, tarifas: Tarifas
) -> None:
    assert tarifas.cuenta is not None
    tarifas.crear(1)
    sin_tarifa = crear_envio(sesion_lucg, actores, tarifas.cuenta).envio_id

    Tarifas(sesion_lucg, actores, None).crear(0, base=5000)

    assert precio_guardado(sesion_lucg, sin_tarifa)["total"] == 5000
    nuevo = crear_envio(sesion_lucg, actores, tarifas.cuenta).envio_id
    assert precio_guardado(sesion_lucg, nuevo)["total"] == 5000


def test_la_general_no_toca_aliados_ni_cuentas_con_la_suya(
    sesion_lucg: Session, actores: Actores, tarifas: Tarifas, cuenta_imile: uuid.UUID
) -> None:
    assert tarifas.cuenta is not None
    # Con tarifa propia, pero sin precio: le falta el destino.
    tarifas.crear(0, excepciones=({"municipio_codigo": TURBO, "base": 7000},))
    de_la_cuenta = crear_envio(sesion_lucg, actores, tarifas.cuenta, municipio_codigo=None).envio_id
    del_aliado = crear_envio(sesion_lucg, actores, cuenta_imile).envio_id
    _aceptar(sesion_lucg, del_aliado, 0)
    antes = [precio_guardado(sesion_lucg, e) for e in (de_la_cuenta, del_aliado)]

    Tarifas(sesion_lucg, actores, None).crear(0, base=5000)

    assert [precio_guardado(sesion_lucg, e) for e in (de_la_cuenta, del_aliado)] == antes
    Tarifas(sesion_lucg, actores, cuenta_imile).crear(0)
    assert precio_guardado(sesion_lucg, del_aliado)["total"] == 1000


def test_un_aliado_anunciado_sigue_esperando_su_llegada(
    sesion_lucg: Session, actores: Actores, cuenta_imile: uuid.UUID
) -> None:
    envio = crear_envio(sesion_lucg, actores, cuenta_imile).envio_id

    Tarifas(sesion_lucg, actores, cuenta_imile).crear(0)

    assert precio_guardado(sesion_lucg, envio)["situacion_precio"] == "PRECIO_AL_LLEGAR"
    assert historial(sesion_lucg, envio) == []


# --- lotes ------------------------------------------------------------------------------------------------


def _destino(municipio: str | None, base: int) -> Destino:
    return Destino(uuid.uuid4(), municipio, None, Valores(base, None, 0, 0, None))


def test_un_precio_sin_municipio_no_se_pierde_por_una_excepcion() -> None:
    """ADR-040 §6: el que ya tenía precio conserva el de todos los destinos."""
    destinos = [_destino(None, 1000), _destino(TURBO, 7000)]
    con_precio, sin_precio = (lotes.Fila(uuid.uuid4(), None, None, None, 1, t, None) for t in (900, None))

    cambios = lotes.calcular_filas([con_precio, sin_precio], destinos)

    assert [(c.fila, c.total) for c in cambios] == [(con_precio, 1000), (sin_precio, None)]


def test_escribir_falla_si_un_envio_no_tiene_fila_de_precio(sesion_lucg: Session, tarifas: Tarifas) -> None:
    tarifa = tarifas.crear(0)
    revision = sesion_lucg.execute(
        text("select id from app.tarifa_revisiones where tarifa_id = :t"), {"t": tarifa}
    ).scalar_one()
    cambios = lotes.calcular_filas([lotes.Fila(uuid.uuid4(), None, None, None, 1, None, None)], [])

    with pytest.raises(RuntimeError, match="fila de precio"):
        lotes.escribir(
            sesion_lucg, cambios, causa="INICIAL", motivo=None, revision_id=revision, actor_id=None
        )
