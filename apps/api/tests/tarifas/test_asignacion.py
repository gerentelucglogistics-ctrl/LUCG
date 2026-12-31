"""Asignar una tarifa a un envío sin precio o a todos los de una cuenta (D-05, D-07, D-12, D-16, D-22 de 5.1;
ADR-040 §5 a §8). Montos ficticios.
"""

import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.modules.envios.estados import TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.tarifas import asignacion, lotes, precios
from app.modules.tarifas.calculo import Valores
from app.modules.tarifas.esquemas_asignacion import AlcanceCuentaIn, AlcanceEnvioIn
from tests.bodega.conftest import Cabeceras
from tests.envios.conftest import Actores, de_usuario
from tests.fabricas import crear_tarifa_cuenta
from tests.fabricas_bodega import APARTADO
from tests.inventario.conftest import error_dominio
from tests.tarifas.test_precios import anunciado, en_lista, recibir
from tests.tarifas.test_recorrido import _crear as crear_envio
from tests.tarifas.test_recorrido import _fila as precio_guardado
from tests.tarifas.test_recorrido import _historial as historial
from tests.tarifas.test_recorrido import _sentencias as sentencias

RUTA = "/api/v1/tarifas/asignacion"
TURBO = "05837"
MOTIVO = "Acordado con la cuenta en enero"
VALORES = {
    "base": 8000,
    "kilos_incluidos": 5,
    "kilo_adicional": 500,
    "bulto_adicional": 2000,
    "devolucion": 3000,
}
A_TURBO = VALORES | {"municipio_codigo": TURBO, "base": 9000}


class Caso:
    """Una cuenta DIRECTO con envíos aceptados antes de su primera tarifa."""

    def __init__(self, s: Session, actores: Actores, cuenta: uuid.UUID) -> None:
        self.s, self.actores, self.cuenta = s, actores, cuenta
        self.actor = actores["coordinador"]

    def envio(self, **datos: Any) -> uuid.UUID:
        envio: uuid.UUID = crear_envio(self.s, self.actores, self.cuenta, **datos).envio_id
        return envio

    def tarifa(self, *excepciones: dict[str, Any], general: bool = False, **valores: Any) -> uuid.UUID:
        cuenta = None if general else self.cuenta
        return crear_tarifa_cuenta(self.s, cuenta, hoy_bogota(), VALORES | valores, excepciones)

    @property
    def todos(self) -> AlcanceCuentaIn:
        return AlcanceCuentaIn(cuenta_id=self.cuenta, aviso="SIN_TARIFA")

    def efecto(self, alcance: AlcanceEnvioIn | AlcanceCuentaIn, tarifa: uuid.UUID) -> Any:
        return asignacion.ver_efecto(self.s, alcance, tarifa, hoy=hoy_bogota())

    def asignar(
        self, alcance: AlcanceEnvioIn | AlcanceCuentaIn, tarifa: uuid.UUID, huella: str | None = None
    ) -> Any:
        """Sin `huella`, quien asigna vio el efecto de ahora."""
        return asignacion.asignar(
            self.s,
            alcance,
            tarifa,
            motivo=MOTIVO,
            huella_vista=huella or self.efecto(alcance, tarifa).huella,
            hoy=hoy_bogota(),
            actor_id=self.actor,
        )

    def foto(self) -> list[Any]:
        """Todo lo que una asignación escribe en la cuenta."""
        consultas = (
            "select to_jsonb(p) from app.precios_envio p where p.cuenta_id = :c order by p.envio_id",
            "select to_jsonb(h) from app.precios_envio_historial h where h.cuenta_id = :c order by h.id",
            "select to_jsonb(a) from app.auditoria a where a.accion = 'TARIFA_ASIGNADA'"
            " and a.valor_nuevo ->> 'cuenta_id' = cast(:c as text) order by a.id",
        )
        return [self.s.execute(text(c), {"c": self.cuenta}).scalars().all() for c in consultas]


@pytest.fixture
def caso(sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID) -> Caso:
    return Caso(sesion_lucg, actores, cuenta_directo)


@pytest.fixture
def aliado(sesion_lucg: Session, actores: Actores, cuenta_imile: uuid.UUID) -> Caso:
    return Caso(sesion_lucg, actores, cuenta_imile)


def uno(envio: uuid.UUID) -> AlcanceEnvioIn:
    return AlcanceEnvioIn(envio_id=envio)


def _sembrar(caso: Caso, n: int) -> None:
    """Envíos SIN_TARIFA de Apartadó, por conjuntos: solo interesa el lote."""
    caso.s.execute(
        text(
            "with e as (insert into app.envios (cuenta_id, municipio_codigo, peso_kg)"
            "   select :c, :m, 6 from generate_series(1, :n) returning id)"
            " insert into app.precios_envio (envio_id, cuenta_id, situacion_precio, fecha_aceptacion)"
            " select id, :c, 'SIN_TARIFA', :d from e"
        ),
        {"c": caso.cuenta, "m": APARTADO, "n": n, "d": hoy_bogota() - timedelta(days=1)},
    )


# --- opciones (D-05) ------------------------------------------------------------------------------


def _opciones(caso: Caso) -> list[tuple[uuid.UUID, bool]]:
    return [(o.id, o.general) for o in asignacion.opciones(caso.s, caso.cuenta, hoy=hoy_bogota())]


def test_las_opciones_de_un_aliado_son_solo_las_suyas(caso: Caso, aliado: Caso) -> None:
    ayer = hoy_bogota() - timedelta(days=1)
    general = caso.tarifa(general=True)
    propia = caso.tarifa()
    cerrada = crear_tarifa_cuenta(aliado.s, aliado.cuenta, ayer, VALORES, vigente_hasta=ayer)
    vigente = aliado.tarifa()

    assert _opciones(aliado) == [(vigente, False), (cerrada, False)]
    assert _opciones(caso) == [(propia, False), (general, True)]


def test_una_programada_no_es_opcion(caso: Caso) -> None:
    crear_tarifa_cuenta(caso.s, caso.cuenta, hoy_bogota() + timedelta(days=1), VALORES)

    assert _opciones(caso) == []


def test_las_opciones_por_la_api(api: TestClient, cabeceras: Cabeceras, caso: Caso) -> None:
    tarifa = caso.tarifa(A_TURBO)
    caso.s.commit()
    h = cabeceras("coordinador", clave=None)

    r = api.get(f"{RUTA}/opciones", params={"cuenta_id": str(caso.cuenta)}, headers=h)
    otra = api.get(f"{RUTA}/opciones", params={"cuenta_id": str(uuid.uuid4())}, headers=h)

    assert r.status_code == 200, r.text
    assert r.json() == [
        {
            "id": str(tarifa),
            "general": False,
            "vigente_desde": hoy_bogota().isoformat(),
            "vigente_hasta": None,
            "base": 8000,
        }
    ]
    assert (otra.status_code, otra.json()["title"]) == (404, "CUENTA_NO_ENCONTRADA")


# --- uno ------------------------------------------------------------------------------------------


def test_asignar_a_uno_deja_precio_y_rastro(caso: Caso) -> None:
    envio, otro = caso.envio(peso_kg=Decimal("7.2"), bultos=2), caso.envio()
    tarifa = caso.tarifa(A_TURBO)
    antes = caso.foto()

    efecto = caso.efecto(uno(envio), tarifa)

    # 8.000 + 3 kilos empezados de 500 + 1 bulto de 2.000
    assert (efecto.envios, efecto.total) == (1, 11500)
    assert caso.foto() == antes

    with sentencias(caso.s.connection()) as hechas:
        salida = caso.asignar(uno(envio), tarifa)

    assert (salida.envios, salida.total) == (1, 11500)
    fila = precio_guardado(caso.s, envio)
    assert (fila["situacion_precio"], fila["total"], fila["tarifa_id"]) == ("CON_PRECIO", 11500, tarifa)
    assert (fila["asignada_a_mano"], fila["fecha_aceptacion"]) == (True, hoy_bogota())
    entrada = historial(caso.s, envio)[-1]
    assert (entrada["causa"], entrada["motivo"], entrada["actor_id"]) == ("ASIGNACION", MOTIVO, caso.actor)
    assert (entrada["antes"]["situacion_precio"], entrada["despues"]["total"]) == ("SIN_TARIFA", 11500)
    assert precio_guardado(caso.s, otro)["situacion_precio"] == "SIN_TARIFA"
    # De `app.envios` solo se lee, sin bloquear (ADR-040 §8).
    escrituras = [
        q for _, q in hechas if "update app.envios" in q or "into app.envios " in q or "for update" in q
    ]
    assert escrituras == []
    auditada = caso.s.execute(
        text(
            "select actor_id, motivo, valor_nuevo from app.auditoria"
            " where accion = 'TARIFA_ASIGNADA' and objeto_id = :t"
        ),
        {"t": tarifa},
    ).one()
    assert tuple(auditada[:2]) == (caso.actor, MOTIVO)
    assert auditada.valor_nuevo == {
        "cuenta_id": str(caso.cuenta),
        "envio_id": str(envio),
        "envios": 1,
        "total": 11500,
    }


def test_uno_que_ya_tiene_precio_409(caso: Caso) -> None:
    tarifa = caso.tarifa()
    envio = caso.envio()
    antes = caso.foto()

    with error_dominio("ENVIO_CON_PRECIO", 409):
        caso.efecto(uno(envio), tarifa)
    with error_dominio("ENVIO_CON_PRECIO", 409):
        caso.asignar(uno(envio), tarifa, huella="0" * 64)

    assert caso.foto() == antes


def test_sin_destino_aplica_los_valores_de_todos_los_destinos(caso: Caso) -> None:
    """Y también a uno sin municipio anterior a la tarifa (D-22). Un recálculo posterior los conserva."""
    anterior = caso.envio(municipio_codigo=None)
    tarifa = caso.tarifa(A_TURBO)
    sin_destino = caso.envio(municipio_codigo=None)
    assert precio_guardado(caso.s, sin_destino)["motivo"] == "SIN_DESTINO"

    for envio in (anterior, sin_destino):
        caso.asignar(uno(envio), tarifa)

        fila = precio_guardado(caso.s, envio)
        assert (fila["situacion_precio"], fila["motivo"], fila["total"]) == ("CON_PRECIO", None, 8000)
        assert fila["sin_peso"] is True
        caso.s.execute(text("update app.envios set peso_kg = 6 where id = :e"), {"e": envio})
        precios.recalcular(caso.s, envio, causa="PESO", actor_id=caso.actor)
        fila = precio_guardado(caso.s, envio)
        assert (fila["total"], fila["asignada_a_mano"]) == (8500, True)


def test_el_lote_no_cambia_la_tarifa_anotada_de_un_sin_destino(caso: Caso) -> None:
    """Ya tiene la de su fecha (ADR-040 §2 y §6): el lote solo lo toma con esa misma."""
    anterior = caso.envio()
    ayer = hoy_bogota() - timedelta(days=1)
    cerrada = crear_tarifa_cuenta(caso.s, caso.cuenta, ayer, VALORES | {"base": 5000}, vigente_hasta=ayer)
    vigente = caso.tarifa(A_TURBO)
    sin_destino = caso.envio(municipio_codigo=None)

    assert caso.efecto(caso.todos, vigente).envios == 2
    assert caso.asignar(caso.todos, cerrada).envios == 1

    assert precio_guardado(caso.s, anterior)["tarifa_id"] == cerrada
    fila = precio_guardado(caso.s, sin_destino)
    assert (fila["motivo"], fila["tarifa_id"]) == ("SIN_DESTINO", vigente)
    assert caso.asignar(caso.todos, vigente).envios == 1


def test_uno_que_no_admite_asignacion_409(caso: Caso, aliado: Caso) -> None:
    """Un aliado que no ha llegado, un anulado y uno que ya salió en una lista confirmada."""
    anulado, cobrado = caso.envio(), caso.envio()
    tarifa, del_aliado = caso.tarifa(), aliado.tarifa()
    registrar_evento(caso.s, de_usuario(caso.actores, TipoEvento.ANULADO, envio_id=anulado))
    en_lista(caso.s, cobrado, caso.cuenta, "FACTURABLE")
    sin_llegar = anunciado(aliado.s, aliado.actores, aliado.cuenta)

    for envio, una in ((anulado, tarifa), (cobrado, tarifa), (sin_llegar, del_aliado)):
        with error_dominio("ENVIO_NO_ASIGNABLE", 409):
            caso.efecto(uno(envio), una)


def test_un_envio_que_no_existe_404(caso: Caso) -> None:
    with error_dominio("ENVIO_NO_ENCONTRADO", 404):
        caso.efecto(uno(uuid.uuid4()), caso.tarifa())


# --- qué tarifa (T-5.1-31) ------------------------------------------------------------------------


def test_a_un_aliado_ni_la_general_ni_la_de_otra_cuenta_422(caso: Caso, aliado: Caso) -> None:
    envio = anunciado(aliado.s, aliado.actores, aliado.cuenta)
    recibir(aliado.s, aliado.actores, envio)
    ajenas = [caso.tarifa(general=True), caso.tarifa()]
    antes = aliado.foto()

    for tarifa in ajenas:
        for alcance in (uno(envio), aliado.todos):
            with error_dominio("TARIFA_NO_ASIGNABLE", 422):
                aliado.efecto(alcance, tarifa)
            with error_dominio("TARIFA_NO_ASIGNABLE", 422):
                aliado.asignar(alcance, tarifa, huella="0" * 64)
        # La base también lo impide, aunque la API fallara.
        valores = aliado.s.execute(
            text(
                "select v.id, v.revision_id from app.tarifa_valores v"
                " join app.tarifa_revisiones r on r.id = v.revision_id where r.tarifa_id = :t"
            ),
            {"t": tarifa},
        ).one()
        fila = lotes.Fila(envio, APARTADO, None, None, 1, None, None)
        destino = lotes.Destino(valores.id, None, None, Valores(8000, 5, 500, 2000, 3000))
        with pytest.raises(DBAPIError, match="la tarifa no es de la cuenta"), aliado.s.begin_nested():
            lotes.escribir(
                aliado.s,
                lotes.calcular_filas([fila], [destino]),
                causa="ASIGNACION",
                motivo=MOTIVO,
                revision_id=valores.revision_id,
                actor_id=aliado.actor,
            )

    assert aliado.foto() == antes


def test_una_programada_o_inexistente_422(caso: Caso) -> None:
    envio = caso.envio()
    programada = crear_tarifa_cuenta(caso.s, caso.cuenta, hoy_bogota() + timedelta(days=1), VALORES)

    for tarifa in (programada, uuid.uuid4()):
        with error_dominio("TARIFA_NO_ASIGNABLE", 422):
            caso.efecto(uno(envio), tarifa)


def test_a_una_cuenta_directo_se_le_asigna_la_general(caso: Caso) -> None:
    envio = caso.envio()
    general = caso.tarifa(general=True, base=5000)
    caso.tarifa()

    caso.asignar(uno(envio), general)

    fila = precio_guardado(caso.s, envio)
    assert (fila["total"], fila["tarifa_id"]) == (5000, general)


# --- todos los de una cuenta (T-5.1-32) -----------------------------------------------------------


def test_seiscientos_en_una_vez(caso: Caso) -> None:
    _sembrar(caso, 600)
    tarifa = caso.tarifa()
    con_precio = caso.envio()
    previo = precio_guardado(caso.s, con_precio)

    efecto = caso.efecto(caso.todos, tarifa)
    assert (efecto.envios, efecto.total) == (600, 600 * 8500)
    salida = caso.asignar(caso.todos, tarifa, efecto.huella)

    assert (salida.envios, salida.total) == (600, 600 * 8500)
    filas, entradas, auditadas = caso.foto()
    asignadas = [f for f in filas if f["asignada_a_mano"]]
    assert len(asignadas) == 600
    assert {(f["situacion_precio"], f["total"], f["tarifa_id"]) for f in asignadas} == {
        ("CON_PRECIO", 8500, str(tarifa))
    }
    asignaciones = [h for h in entradas if h["causa"] == "ASIGNACION"]
    assert len({h["envio_id"] for h in asignaciones}) == len(asignaciones) == 600
    assert {h["motivo"] for h in asignaciones} == {MOTIVO}
    assert len(auditadas) == 1
    # El que ya tenía precio no cambia.
    assert precio_guardado(caso.s, con_precio) == previo


def test_uno_toma_precio_entre_ver_y_aplicar_409(caso: Caso) -> None:
    primero, _ = caso.envio(), caso.envio()
    tarifa = caso.tarifa()
    huella = caso.efecto(caso.todos, tarifa).huella
    caso.asignar(uno(primero), tarifa)
    antes = caso.foto()

    with error_dominio("EFECTO_CAMBIO", 409):
        caso.asignar(caso.todos, tarifa, huella)

    assert caso.foto() == antes


def test_un_peso_o_una_revision_nueva_cambian_la_huella(caso: Caso) -> None:
    envio = caso.envio()
    tarifa = caso.tarifa()
    vista = caso.efecto(caso.todos, tarifa).huella
    assert caso.efecto(caso.todos, tarifa).huella == vista
    caso.s.execute(text("update app.envios set peso_kg = 6 where id = :e"), {"e": envio})

    with error_dominio("EFECTO_CAMBIO", 409):
        caso.asignar(caso.todos, tarifa, vista)


def test_la_huella_de_una_tarifa_no_sirve_para_otra(caso: Caso) -> None:
    """Aunque den el mismo precio."""
    caso.envio()
    general, propia = caso.tarifa(general=True), caso.tarifa()
    huella = caso.efecto(caso.todos, general).huella

    with error_dominio("EFECTO_CAMBIO", 409):
        caso.asignar(caso.todos, propia, huella)


def test_sin_nada_que_asignar(caso: Caso) -> None:
    """El efecto es cero y aplicar no deja una auditoría vacía."""
    tarifa = caso.tarifa()

    efecto = caso.efecto(caso.todos, tarifa)

    assert (efecto.envios, efecto.total) == (0, 0)
    with error_dominio("EFECTO_CAMBIO", 409):
        caso.asignar(caso.todos, tarifa, efecto.huella)


def _candado_antes_de(hechas: list[tuple[str, str]], tabla: str) -> bool:
    inicios = [q for momento, q in hechas if momento == "empieza"]
    candado = next((i for i, q in enumerate(inicios) if "pg_try_advisory_xact_lock" in q), len(inicios))
    return candado < next(i for i, q in enumerate(inicios) if tabla in q)


def test_el_candado_va_antes_de_leer_lo_que_decide(caso: Caso) -> None:
    """ADR-040 §8: con el candado después, un precio dado mientras se espera no se vería."""
    caso.envio()
    tarifa = caso.tarifa()
    huella = caso.efecto(caso.todos, tarifa).huella

    with sentencias(caso.s.connection()) as hechas:
        caso.asignar(caso.todos, tarifa, huella)

    assert _candado_antes_de(hechas, "app.precios_envio")
    assert _candado_antes_de(hechas, "app.tarifas_cuenta")


def test_un_lote_que_falla_a_la_mitad_no_deja_nada(caso: Caso, monkeypatch: pytest.MonkeyPatch) -> None:
    """Uno del medio queda cobrado después de calcular: la base rechaza el lote entero."""
    envios = sorted((caso.envio() for _ in range(5)), key=str)
    tarifa = caso.tarifa()
    antes = caso.foto()
    escribir = lotes.escribir

    def _con_uno_cobrado(s: Session, *args: Any, **kw: Any) -> None:
        en_lista(s, envios[2], caso.cuenta, "FACTURABLE")
        escribir(s, *args, **kw)

    monkeypatch.setattr(lotes, "escribir", _con_uno_cobrado)
    with pytest.raises(DBAPIError, match="ya se cobró"), caso.s.begin_nested():
        caso.asignar(caso.todos, tarifa)

    assert caso.foto() == antes


def test_un_fallo_despues_de_escribir_tampoco_deja_nada(caso: Caso, monkeypatch: pytest.MonkeyPatch) -> None:
    for _ in range(3):
        caso.envio()
    tarifa = caso.tarifa()
    antes = caso.foto()

    def _falla(*args: Any, **kw: Any) -> None:
        assert caso.foto() != antes, "la prueba debe fallar con los precios ya escritos"
        raise RuntimeError("fallo provocado")

    monkeypatch.setattr(asignacion, "auditar", _falla)
    with pytest.raises(RuntimeError, match="fallo provocado"), caso.s.begin_nested():
        caso.asignar(caso.todos, tarifa)

    assert caso.foto() == antes


# --- por la API -----------------------------------------------------------------------------------


def test_ver_y_asignar_por_la_api(api: TestClient, cabeceras: Cabeceras, caso: Caso) -> None:
    envios = [caso.envio() for _ in range(3)]
    tarifa = caso.tarifa()
    caso.s.commit()
    cuerpo: dict[str, Any] = {
        "alcance": {"cuenta_id": str(caso.cuenta), "aviso": "SIN_TARIFA"},
        "tarifa_id": str(tarifa),
    }

    visto = api.post(f"{RUTA}/efecto", headers=cabeceras("coordinador", clave=None), json=cuerpo)
    assert visto.status_code == 200, visto.text
    efecto = visto.json()
    assert (efecto["envios"], efecto["total"], len(efecto["huella"])) == (3, 24000, 64)
    assert efecto.keys() == {"envios", "total", "huella"}

    cuerpo |= {"motivo": f"  {MOTIVO}  ", "huella": efecto["huella"]}
    assert api.post(RUTA, headers=cabeceras("coordinador", clave=None), json=cuerpo).status_code == 400
    h = cabeceras("coordinador")
    with sentencias(caso.s.connection()) as hechas:
        primera, reenvio = (api.post(RUTA, headers=h, json=cuerpo) for _ in range(2))

    assert (primera.status_code, reenvio.status_code) == (200, 200), primera.text + reenvio.text
    assert primera.json() == reenvio.json() == {"envios": 3, "total": 24000}
    # Un reenvío simultáneo espera en el candado y encuentra la respuesta del primero.
    assert _candado_antes_de(hechas, "app.idempotencia")
    for envio in envios:
        assert [x["causa"] for x in historial(caso.s, envio)] == ["INICIAL", "ASIGNACION"]
        assert historial(caso.s, envio)[-1]["motivo"] == MOTIVO


@pytest.mark.parametrize(
    "alcance",
    [
        {},
        {"cuenta_id": str(uuid.uuid4())},
        {"cuenta_id": str(uuid.uuid4()), "aviso": "SIN_PESO"},
        {"envio_id": str(uuid.uuid4()), "cuenta_id": str(uuid.uuid4()), "aviso": "SIN_TARIFA"},
        {"envios": [str(uuid.uuid4())]},
    ],
)
def test_un_alcance_que_no_es_uno_de_los_dos_422(
    api: TestClient, cabeceras: Cabeceras, alcance: dict[str, str]
) -> None:
    r = api.post(
        f"{RUTA}/efecto",
        headers=cabeceras("coordinador"),
        json={"alcance": alcance, "tarifa_id": str(uuid.uuid4())},
    )

    assert r.status_code == 422, r.text


@pytest.mark.parametrize("motivo", ["  nueve ch  ", "x" * 1001])
def test_el_motivo_lleva_de_diez_a_mil_caracteres(api: TestClient, cabeceras: Cabeceras, motivo: str) -> None:
    cuerpo = {
        "alcance": {"envio_id": str(uuid.uuid4())},
        "tarifa_id": str(uuid.uuid4()),
        "motivo": motivo,
        "huella": "0" * 64,
    }

    r = api.post(RUTA, headers=cabeceras("coordinador"), json=cuerpo)

    assert r.status_code == 422
    assert [e["loc"] for e in r.json()["detail"]] == [["body", "motivo"]]


def test_bodega_no_asigna(api: TestClient, cabeceras: Cabeceras, caso: Caso) -> None:
    h = cabeceras("bodega")
    cuerpo = {"alcance": {"envio_id": str(uuid.uuid4())}, "tarifa_id": str(uuid.uuid4())}
    aplicar = cuerpo | {"motivo": MOTIVO, "huella": "0" * 64}

    codigos = [
        api.get(f"{RUTA}/opciones", params={"cuenta_id": str(caso.cuenta)}, headers=h).status_code,
        api.post(f"{RUTA}/efecto", json=cuerpo, headers=h).status_code,
        api.post(RUTA, json=aplicar, headers=h).status_code,
    ]

    assert codigos == [403, 403, 403]


# --- el detalle del envío -------------------------------------------------------------------------


def test_el_detalle_dice_el_motivo_y_ofrece_asignar(
    api: TestClient, cabeceras: Cabeceras, caso: Caso, aliado: Caso
) -> None:
    def precio(envio: uuid.UUID) -> tuple[Any, Any]:
        caso.s.commit()
        r = api.get(f"/api/v1/envios/{envio}", headers=cabeceras("coordinador"))
        assert r.status_code == 200, r.text
        return r.json()["precio"]["motivo"], r.json()["precio"]["acciones_permitidas"]

    envio, anulado, sin_municipio = caso.envio(), caso.envio(), caso.envio(municipio_codigo=None)
    del_aliado = anunciado(aliado.s, aliado.actores, aliado.cuenta)
    assert precio(del_aliado) == (None, [])
    recibir(aliado.s, aliado.actores, del_aliado)

    assert precio(envio) == ("SIN_TARIFA_GENERAL", [])
    tarifa = caso.tarifa(A_TURBO)
    registrar_evento(caso.s, de_usuario(caso.actores, TipoEvento.ANULADO, envio_id=anulado))

    assert precio(envio) == ("ANTERIOR_A_LA_TARIFA", ["ASIGNAR"])
    assert precio(anulado) == ("ANTERIOR_A_LA_TARIFA", [])
    assert precio(sin_municipio) == ("ANTERIOR_A_LA_TARIFA", ["ASIGNAR"])
    assert precio(caso.envio(municipio_codigo=None)) == ("SIN_DESTINO", ["ASIGNAR"])
    assert precio(del_aliado) == ("CUENTA_SIN_TARIFA", [])
    caso.asignar(uno(envio), tarifa)
    assert precio(envio) == (None, [])
