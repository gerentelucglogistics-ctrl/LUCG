"""Corregir una tarifa con su efecto a la vista (D-07, D-09, D-13, D-16, D-22; ADR-040 §3, §6 a §8).

Montos ficticios.
"""

import logging
import uuid
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.modules.envios.estados import TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.tarifas import correccion, precios, vigencia
from app.modules.tarifas.esquemas import TarifaCuentaIn
from app.modules.tarifas.esquemas_correccion import EfectoCorreccionIn, EfectoCorreccionOut
from tests.bodega.conftest import Cabeceras
from tests.envios.conftest import PAYLOAD_SINIESTRO, Actores, de_usuario
from tests.fabricas import CONTEXTO_COORDINADOR, crear_cuenta, crear_tarifa_cuenta, crear_usuario
from tests.fabricas_bodega import APARTADO, crear_zona
from tests.inventario.conftest import error_dominio
from tests.tarifas.test_precios import corregir as corregir_envio
from tests.tarifas.test_precios import en_lista
from tests.tarifas.test_recorrido import _crear as crear_envio
from tests.tarifas.test_recorrido import _fila as precio_guardado
from tests.tarifas.test_recorrido import _historial as historial
from tests.tarifas.test_recorrido import _sentencias as sentencias

TURBO = "05837"
MOTIVO = "Se digitó un cero de más"
Excepciones = tuple[dict[str, Any], ...]
A_TURBO: Excepciones = ({"municipio_codigo": TURBO, "base": 7000},)


def _valores(base: int = 30000, excepciones: Excepciones = (), **otros: Any) -> EfectoCorreccionIn:
    return EfectoCorreccionIn.model_validate({"valores": {"base": base} | otros, "excepciones": excepciones})


class Caso:
    """Una cuenta con su tarifa, que corrige un superadministrador."""

    def __init__(self, s: Session, actores: Actores, cuenta: uuid.UUID) -> None:
        self.s, self.actores, self.cuenta = s, actores, cuenta
        self.actor = actores["superadministrador"]
        self.tarifa = uuid.uuid4()

    def con_tarifa(
        self,
        base: int = 30000,
        excepciones: Excepciones = (),
        *,
        desde: int = 0,
        general: bool = False,
        **v: Any,
    ) -> "Caso":
        dia = hoy_bogota() + timedelta(days=desde)
        hasta = dia if desde < 0 else None
        cuenta = None if general else self.cuenta
        valores = {"base": base} | v
        self.tarifa = crear_tarifa_cuenta(self.s, cuenta, dia, valores, excepciones, vigente_hasta=hasta)
        return self

    def envios(self, n: int, municipio: str | None = APARTADO) -> list[uuid.UUID]:
        return [
            crear_envio(self.s, self.actores, self.cuenta, municipio_codigo=municipio).envio_id
            for _ in range(n)
        ]

    def efecto(self, valores: EfectoCorreccionIn) -> EfectoCorreccionOut:
        return correccion.ver_efecto(self.s, self.tarifa, valores, hoy=hoy_bogota())

    def corregir(
        self, valores: EfectoCorreccionIn, *, huella: str | None = None, vista: int = 1
    ) -> EfectoCorreccionOut:
        """Sin `huella`, quien corrige vio el efecto de ahora."""
        efecto = self.efecto(valores)
        correccion.corregir(
            self.s,
            self.tarifa,
            valores,
            motivo=MOTIVO,
            huella_vista=huella or efecto.huella,
            revision_vista=vista,
            hoy=hoy_bogota(),
            actor_id=self.actor,
        )
        return efecto

    def total(self, envio: uuid.UUID) -> int | None:
        total: int | None = precio_guardado(self.s, envio)["total"]
        return total

    def foto(self) -> list[Any]:
        """Todo lo que una corrección escribe, de esta tarifa y sus envíos."""
        consultas = (
            "select to_jsonb(t) from app.tarifas_cuenta t where t.id = :t",
            "select to_jsonb(r) from app.tarifa_revisiones r where r.tarifa_id = :t order by r.numero",
            "select to_jsonb(p) from app.precios_envio p where p.tarifa_id = :t order by p.envio_id",
            "select to_jsonb(h) from app.precios_envio_historial h join app.precios_envio p using (envio_id)"
            " where p.tarifa_id = :t order by h.id",
            "select to_jsonb(a) from app.auditoria a where a.objeto_id = :t order by a.id",
        )
        return [self.s.execute(text(c), {"t": self.tarifa}).scalars().all() for c in consultas]

    def revision(self) -> dict[str, Any]:
        ultima = text("select * from app.tarifa_revisiones where tarifa_id = :t order by numero desc limit 1")
        return dict(self.s.execute(ultima, {"t": self.tarifa}).mappings().one())


@pytest.fixture
def caso(sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID) -> Caso:
    return Caso(sesion_lucg, actores, cuenta_directo)


def _cifras(e: EfectoCorreccionOut) -> tuple[int, int, int, int]:
    return e.envios, e.total_antes, e.total_despues, e.congelados


def _causas(s: Session, envio: uuid.UUID) -> list[str]:
    return [h["causa"] for h in historial(s, envio)]


def _terminar(caso: Caso, envio: uuid.UUID, *estados: str) -> None:
    """Deja cada bulto del envío en ese estado; el del envío es el agregado."""
    bultos = caso.s.execute(
        text("select id from app.bultos where envio_id = :e order by id"), {"e": envio}
    ).scalars()
    for bulto, estado in zip(bultos.all(), estados, strict=True):
        if estado == "SINIESTRADO":
            tipo, payload = TipoEvento.SINIESTRO, PAYLOAD_SINIESTRO
        else:
            tipo, payload = TipoEvento.CORRECCION, {"motivo": "Prueba", "estado_destino": estado}
        ev = de_usuario(caso.actores, tipo, envio_id=envio, bulto_id=bulto, payload=payload)
        registrar_evento(caso.s, ev)


# --- ver y aplicar --------------------------------------------------------------------------------------


def test_el_efecto_dice_cuanto_cambia_sin_escribir_nada(caso: Caso) -> None:
    caso.con_tarifa().envios(42)
    antes = caso.foto()

    efecto = caso.efecto(_valores(3000))

    assert _cifras(efecto) == (42, 1_260_000, 126_000, 0)
    assert [c.model_dump() for c in efecto.cambios] == [
        {
            "municipio": None,
            "zona": None,
            "tipo": "CAMBIADO",
            "valores": [{"campo": "BASE", "antes": 30000, "despues": 3000}],
        }
    ]
    assert caso.foto() == antes


def test_corregir_cambia_los_envios_y_deja_rastro(caso: Caso) -> None:
    envios = caso.con_tarifa().envios(42)
    vigencia_antes = caso.foto()[0][0]

    with sentencias(caso.s.connection()) as hechas:
        caso.corregir(_valores(3000))

    revision = caso.revision()
    assert (revision["numero"], revision["tipo"], revision["envios_cambiados"]) == (2, "CORREGIDA", 42)
    assert (revision["motivo"], revision["creado_por"]) == (MOTIVO, caso.actor)
    # Solo avanza la revisión: ni la fecha de la tarifa ni su cierre se mueven (S-3).
    assert caso.foto()[0][0] == vigencia_antes | {"revision_actual": 2}
    for envio in envios:
        fila = precio_guardado(caso.s, envio)
        assert (fila["total"], fila["base"], fila["tarifa_id"]) == (3000, 3000, caso.tarifa)
        _, entrada = historial(caso.s, envio)
        assert (entrada["causa"], entrada["motivo"], entrada["actor_id"]) == (
            "CORRECCION",
            MOTIVO,
            caso.actor,
        )
        assert (entrada["antes"]["total"], entrada["despues"]["total"]) == (30000, 3000)
        assert entrada["revision_id"] == revision["id"]
    auditada = caso.s.execute(
        text(
            "select accion, actor_id, motivo, valor_anterior, valor_nuevo from app.auditoria"
            " where objeto_id = :t"
        ),
        {"t": caso.tarifa},
    ).one()
    assert tuple(auditada[:3]) == ("TARIFA_CORREGIDA", caso.actor, MOTIVO)
    assert (auditada.valor_anterior["revision"], auditada.valor_nuevo["revision"]) == (1, 2)
    assert auditada.valor_nuevo["envios"] == 42
    assert [c["valores"] for c in auditada.valor_nuevo["cambios"]] == [
        [{"campo": "BASE", "antes": 30000, "despues": 3000}]
    ]
    # Ni escribe ni bloquea envíos (ADR-040 §8).
    escrituras = [
        q for _, q in hechas if "update app.envios" in q or "into app.envios " in q or "for update" in q
    ]
    assert escrituras == []

    [nuevo] = caso.envios(1)
    assert caso.total(nuevo) == 3000


def test_un_envio_nuevo_entre_ver_y_aplicar_409(caso: Caso) -> None:
    caso.con_tarifa().envios(2)
    huella = caso.efecto(_valores(3000)).huella
    caso.envios(1)
    antes = caso.foto()

    with error_dominio("EFECTO_CAMBIO", 409):
        caso.corregir(_valores(3000), huella=huella)

    assert caso.foto() == antes


def test_un_envio_devuelto_entre_ver_y_aplicar_409(caso: Caso) -> None:
    [envio] = caso.con_tarifa().envios(1)
    huella = caso.efecto(_valores(3000)).huella
    corregir_envio(caso.s, caso.actores, envio, estado_destino="DEVUELTO_REMITENTE")

    with error_dominio("EFECTO_CAMBIO", 409):
        caso.corregir(_valores(3000), huella=huella)

    assert caso.total(envio) == 30000


def test_aplicar_otros_valores_que_los_revisados_409(caso: Caso) -> None:
    caso.con_tarifa()
    huella = caso.efecto(_valores(3000)).huella

    with error_dominio("EFECTO_CAMBIO", 409):
        caso.corregir(_valores(3001), huella=huella)

    assert caso.revision()["numero"] == 1


def test_sin_haber_visto_la_ultima_revision_409(caso: Caso) -> None:
    [envio] = caso.con_tarifa().envios(1)
    caso.corregir(_valores(3000))

    with error_dominio("TARIFA_CAMBIO", 409):
        caso.corregir(_valores(4000), vista=1)

    assert (caso.revision()["numero"], caso.total(envio)) == (2, 3000)
    caso.corregir(_valores(4000), vista=2)
    assert (caso.revision()["numero"], caso.total(envio)) == (3, 4000)


def test_dos_correcciones_a_la_vez(engine_lucg: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    """Con transacciones reales: deja una cuenta y su tarifa ficticias en la base local."""
    monkeypatch.setattr(precios, "ESPERA_MAXIMA_S", 0.0)
    hoy = hoy_bogota()
    with Session(engine_lucg) as primera, Session(engine_lucg) as segunda:
        primera.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
        actor = crear_usuario(primera, ["superadministrador"])
        cuenta = crear_cuenta(primera, tipo="DIRECTO")
        alta = TarifaCuentaIn.model_validate({"vigente_desde": hoy, "valores": {"base": 30000}})
        tarifa = vigencia.crear(primera, cuenta, alta, hoy=hoy, actor_id=actor)
        huella = correccion.ver_efecto(primera, tarifa, _valores(3000), hoy=hoy).huella
        primera.commit()

        def corregir(s: Session) -> None:
            s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
            s.execute(text("set local lock_timeout = '2s'"))  # sin el candado, falla en vez de colgarse
            correccion.corregir(
                s,
                tarifa,
                _valores(3000),
                motivo=MOTIVO,
                huella_vista=huella,
                revision_vista=1,
                hoy=hoy,
                actor_id=actor,
            )

        corregir(primera)
        with error_dominio("TARIFAS_OCUPADAS", 409):
            corregir(segunda)
        segunda.rollback()
        primera.commit()
        with error_dominio("TARIFA_CAMBIO", 409):
            corregir(segunda)
        segunda.rollback()


# --- qué envíos cambian ----------------------------------------------------------------------------------


def test_los_congelados_no_cambian_y_se_cuentan(caso: Caso) -> None:
    """En sus dos formas: cobrado en una lista y devuelto que ya salió en una (ADR-040 §7)."""
    envios = caso.con_tarifa(devolucion=2000).envios(10)
    cobrados, devuelto, libres = envios[:7], envios[7], envios[8:]
    lista = None
    for envio in cobrados:
        lista = en_lista(caso.s, envio, caso.cuenta, "FACTURABLE", lista)
    en_lista(caso.s, devuelto, caso.cuenta, "DEVUELTO", lista)
    corregir_envio(caso.s, caso.actores, devuelto, estado_destino="DEVUELTO_REMITENTE")
    antes = [precio_guardado(caso.s, e) for e in (*cobrados, devuelto)]

    efecto = caso.corregir(_valores(3000, devolucion=200))

    assert _cifras(efecto) == (2, 60_000, 6_000, 8)
    assert [precio_guardado(caso.s, e) for e in (*cobrados, devuelto)] == antes
    assert [caso.total(e) for e in libres] == [3000, 3000]
    assert caso.revision()["envios_cambiados"] == 2


def test_un_devuelto_con_otro_bulto_siniestrado_tambien_se_congela(caso: Caso) -> None:
    """Su estado agregado es SINIESTRADO, pero la lista ya lo informó como devuelto y no lo vuelve a tomar."""
    caso.con_tarifa(devolucion=2000)
    envio = crear_envio(caso.s, caso.actores, caso.cuenta, bultos=2).envio_id
    _terminar(caso, envio, "DEVUELTO_REMITENTE", "SINIESTRADO")
    en_lista(caso.s, envio, caso.cuenta, "DEVUELTO")
    antes = precio_guardado(caso.s, envio)

    efecto = caso.corregir(_valores(3000, devolucion=200))

    assert _cifras(efecto) == (0, 0, 0, 1)
    assert precio_guardado(caso.s, envio) == antes


@pytest.mark.parametrize("destino", ["ENTREGADO", "RECIBIDO_BODEGA"])
def test_deshacer_una_devolucion_ya_listada_pone_el_precio_al_dia(caso: Caso, destino: str) -> None:
    """La tarifa se corrigió mientras el envío estaba congelado: sin esto se cobraría con el valor errado."""
    [envio] = caso.con_tarifa(80_000).envios(1)
    corregir_envio(caso.s, caso.actores, envio, estado_destino="DEVUELTO_REMITENTE")
    en_lista(caso.s, envio, caso.cuenta, "DEVUELTO")
    caso.corregir(_valores(8000))
    assert caso.total(envio) == 80_000

    corregir_envio(caso.s, caso.actores, envio, estado_destino=destino)

    assert caso.total(envio) == 8000
    assert _causas(caso.s, envio) == ["INICIAL", "CORRECCION"]


def test_deshacer_una_devolucion_no_toca_un_precio_cobrado_o_al_dia(caso: Caso) -> None:
    cobrado, al_dia = caso.con_tarifa(80_000).envios(2)
    for envio in (cobrado, al_dia):
        corregir_envio(caso.s, caso.actores, envio, estado_destino="DEVUELTO_REMITENTE")
    en_lista(caso.s, cobrado, caso.cuenta, "FACTURABLE")
    caso.corregir(_valores(8000))
    antes = [(precio_guardado(caso.s, e), _causas(caso.s, e)) for e in (cobrado, al_dia)]

    for envio in (cobrado, al_dia):
        corregir_envio(caso.s, caso.actores, envio, estado_destino="ENTREGADO")

    assert [(precio_guardado(caso.s, e), _causas(caso.s, e)) for e in (cobrado, al_dia)] == antes


def test_corregir_una_excepcion_no_toca_los_demas_destinos(caso: Caso) -> None:
    caso.con_tarifa(excepciones=A_TURBO)
    [de_turbo] = caso.envios(1, TURBO)
    otro, cobrado = caso.envios(2)
    en_lista(caso.s, cobrado, caso.cuenta, "FACTURABLE")

    efecto = caso.corregir(_valores(excepciones=({"municipio_codigo": TURBO, "base": 700},)))

    # El cobrado tampoco cambiaría: no cuenta como congelado.
    assert _cifras(efecto) == (1, 7000, 700, 0)
    assert [(c.municipio, c.tipo) for c in efecto.cambios] == [("TURBO", "CAMBIADO")]
    assert [caso.total(e) for e in (de_turbo, otro)] == [700, 30000]
    assert _causas(caso.s, otro) == ["INICIAL"]


def test_quitar_las_excepciones_da_precio_a_los_que_no_tienen_municipio(caso: Caso) -> None:
    [sin_municipio] = caso.con_tarifa(excepciones=A_TURBO).envios(1, None)
    assert precio_guardado(caso.s, sin_municipio)["motivo"] == "SIN_DESTINO"

    efecto = caso.corregir(_valores())

    assert _cifras(efecto) == (1, 0, 30000, 0)
    assert [(c.municipio, c.tipo) for c in efecto.cambios] == [("TURBO", "QUITADO")]
    fila = precio_guardado(caso.s, sin_municipio)
    assert (fila["situacion_precio"], fila["motivo"], fila["total"]) == ("CON_PRECIO", None, 30000)


def test_agregar_una_excepcion_no_quita_el_precio_a_uno_sin_municipio(caso: Caso) -> None:
    caso.con_tarifa()
    [sin_municipio] = caso.envios(1, None)
    [de_turbo] = caso.envios(1, TURBO)

    efecto = caso.corregir(_valores(excepciones=A_TURBO))

    assert _cifras(efecto) == (1, 30000, 7000, 0)
    assert [caso.total(e) for e in (sin_municipio, de_turbo)] == [30000, 7000]


def test_cambiar_solo_la_devolucion(caso: Caso) -> None:
    """Cambia el cobro de los devueltos; en los demás se actualiza el valor copiado, con su rastro."""
    devuelto, en_bodega = caso.con_tarifa(devolucion=2000).envios(2)
    corregir_envio(caso.s, caso.actores, devuelto, estado_destino="DEVUELTO_REMITENTE")

    efecto = caso.corregir(_valores(devolucion=200))

    assert _cifras(efecto) == (1, 2000, 200, 0)
    for envio in (devuelto, en_bodega):
        fila = precio_guardado(caso.s, envio)
        assert (fila["total"], fila["devolucion"]) == (30000, 200)
        assert _causas(caso.s, envio) == ["INICIAL", "CORRECCION"]
    assert caso.revision()["envios_cambiados"] == 1


def test_cambiar_la_base_no_cambia_lo_que_cobra_un_devuelto(caso: Caso) -> None:
    [devuelto] = caso.con_tarifa(devolucion=2000).envios(1)
    corregir_envio(caso.s, caso.actores, devuelto, estado_destino="DEVUELTO_REMITENTE")

    efecto = caso.corregir(_valores(3000, devolucion=2000))

    assert _cifras(efecto) == (0, 0, 0, 0)
    assert caso.total(devuelto) == 3000
    assert _causas(caso.s, devuelto) == ["INICIAL", "CORRECCION"]


def test_devuelto_y_siniestrado_cobra_la_devolucion(caso: Caso) -> None:
    """El envío queda SINIESTRADO, pero la lista cobra la devolución: el efecto usa la misma regla."""
    caso.con_tarifa(devolucion=2000)
    envio = crear_envio(caso.s, caso.actores, caso.cuenta, bultos=2).envio_id
    _terminar(caso, envio, "DEVUELTO_REMITENTE", "SINIESTRADO")

    assert _cifras(caso.efecto(_valores(3000, devolucion=2000))) == (0, 0, 0, 0)
    assert _cifras(caso.efecto(_valores(devolucion=200))) == (1, 2000, 200, 0)


def test_con_un_bulto_entregado_no_se_cuenta_la_devolucion(caso: Caso) -> None:
    caso.con_tarifa(devolucion=2000)
    envio = crear_envio(caso.s, caso.actores, caso.cuenta, bultos=2).envio_id
    _terminar(caso, envio, "DEVUELTO_REMITENTE", "ENTREGADO")

    assert _cifras(caso.efecto(_valores(devolucion=200))) == (0, 0, 0, 0)


def test_un_anulado_no_cuenta_en_el_efecto(caso: Caso) -> None:
    """Nunca se cobra: no suma, y su valor copiado se corrige con rastro como en los demás."""
    activo, anulado = caso.con_tarifa().envios(2)
    registrar_evento(caso.s, de_usuario(caso.actores, TipoEvento.ANULADO, envio_id=anulado))

    efecto = caso.corregir(_valores(3000))

    assert _cifras(efecto) == (1, 30000, 3000, 0)
    assert caso.revision()["envios_cambiados"] == 1
    assert (caso.total(activo), caso.total(anulado)) == (3000, 3000)
    assert _causas(caso.s, anulado) == ["INICIAL", "CORRECCION"]


def test_un_envio_con_la_general_la_conserva(caso: Caso) -> None:
    [envio] = caso.con_tarifa(general=True).envios(1)
    crear_tarifa_cuenta(caso.s, caso.cuenta, hoy_bogota(), {"base": 9000})

    efecto = caso.corregir(_valores(3000))

    assert _cifras(efecto) == (1, 30000, 3000, 0)
    fila = precio_guardado(caso.s, envio)
    assert (fila["total"], fila["tarifa_id"]) == (3000, caso.tarifa)


def test_sin_envios_se_corrige_igual(caso: Caso) -> None:
    efecto = caso.con_tarifa().corregir(_valores(3000))

    assert _cifras(efecto) == (0, 0, 0, 0)
    assert (caso.revision()["tipo"], caso.revision()["envios_cambiados"]) == ("CORREGIDA", 0)


# --- qué se puede corregir ----------------------------------------------------------------------------------


def test_sin_ningun_valor_distinto_422(caso: Caso) -> None:
    dos: Excepciones = (*A_TURBO, {"municipio_codigo": APARTADO, "base": 8000})
    caso.con_tarifa(excepciones=dos)

    with error_dominio("SIN_CAMBIOS", 422):
        caso.efecto(_valores(excepciones=dos[::-1]))
    with error_dominio("SIN_CAMBIOS", 422):
        correccion.corregir(
            caso.s,
            caso.tarifa,
            _valores(excepciones=dos),
            motivo=MOTIVO,
            huella_vista="0" * 64,
            revision_vista=1,
            hoy=hoy_bogota(),
            actor_id=caso.actor,
        )

    assert caso.revision()["numero"] == 1


def test_una_programada_se_edita_y_no_se_corrige(caso: Caso) -> None:
    caso.con_tarifa(desde=1)

    with error_dominio("TARIFA_PROGRAMADA", 409):
        caso.efecto(_valores(3000))


def test_una_cerrada_si_se_corrige(caso: Caso) -> None:
    caso.con_tarifa(desde=-1).corregir(_valores(3000))

    assert caso.revision()["tipo"] == "CORREGIDA"


def test_una_tarifa_que_no_existe_404(caso: Caso) -> None:
    with error_dominio("TARIFA_CUENTA_NO_ENCONTRADA", 404):
        caso.efecto(_valores(3000))


def test_solo_se_validan_los_destinos_que_se_agregan(caso: Caso) -> None:
    """Una zona que se desactivó después no impide corregir la tarifa que ya la tenía."""
    zona = crear_zona(caso.s, APARTADO)
    de_zona = {"municipio_codigo": APARTADO, "zona_id": zona, "base": 5000}
    caso.con_tarifa(excepciones=(de_zona,))
    caso.s.execute(text("reset role"))
    caso.s.execute(text("update app.zonas set activo = false where id = :z"), {"z": zona})
    caso.s.execute(text("set local role lucg_api"))

    with error_dominio("TARIFA_DESTINO_INVALIDO", 422):
        caso.efecto(_valores(excepciones=(de_zona, {"municipio_codigo": "99999", "base": 1})))
    caso.corregir(_valores(3000, excepciones=(de_zona,)))

    assert caso.revision()["numero"] == 2


# --- por la API ------------------------------------------------------------------------------------------


def _ruta(caso: Caso, efecto: bool = False) -> str:
    return f"/api/v1/tarifas/{caso.tarifa}/correccion{'/efecto' if efecto else ''}"


def _cuerpo(base: int = 3000, **otros: Any) -> dict[str, Any]:
    return {"valores": {"base": base}, "excepciones": []} | otros


def test_ver_y_corregir_por_la_api(
    api: TestClient, cabeceras: Cabeceras, caso: Caso, caplog: pytest.LogCaptureFixture
) -> None:
    envios = caso.con_tarifa().envios(3)
    antes = caso.foto()
    caso.s.commit()
    caplog.set_level(logging.DEBUG, logger="app")

    visto = api.post(
        _ruta(caso, efecto=True), headers=cabeceras("superadministrador", clave=None), json=_cuerpo()
    )
    assert visto.status_code == 200, visto.text
    efecto = visto.json()
    assert (efecto["envios"], efecto["total_antes"], efecto["total_despues"]) == (3, 90_000, 9_000)
    assert efecto["congelados"] == 0
    assert caso.foto() == antes

    cuerpo = _cuerpo(motivo=f"  {MOTIVO}  ", huella=efecto["huella"], revision_vista=1)
    sin_clave = api.post(_ruta(caso), headers=cabeceras("superadministrador", clave=None), json=cuerpo)
    assert sin_clave.status_code == 400, sin_clave.text
    h = cabeceras("superadministrador")
    primera = api.post(_ruta(caso), headers=h, json=cuerpo)
    reenvio = api.post(_ruta(caso), headers=h, json=cuerpo)

    assert (primera.status_code, reenvio.status_code) == (200, 200), primera.text + reenvio.text
    assert reenvio.json() == primera.json()
    assert (primera.json()["revision_actual"], primera.json()["valores"]["base"]) == (2, 3000)
    assert (caso.revision()["numero"], caso.revision()["motivo"]) == (2, MOTIVO)
    assert [_causas(caso.s, e) for e in envios] == [["INICIAL", "CORRECCION"]] * 3
    assert MOTIVO not in caplog.text


def test_por_la_api_un_efecto_viejo_no_aplica_nada(api: TestClient, cabeceras: Cabeceras, caso: Caso) -> None:
    caso.con_tarifa().envios(1)
    antes = caso.foto()
    caso.s.commit()

    r = api.post(
        _ruta(caso),
        headers=cabeceras("superadministrador"),
        json=_cuerpo(motivo=MOTIVO, huella="0" * 64, revision_vista=1),
    )

    assert (r.status_code, r.json()["title"]) == (409, "EFECTO_CAMBIO")
    assert MOTIVO not in r.text
    assert caso.foto() == antes


def test_el_motivo_lleva_al_menos_diez_caracteres(api: TestClient, cabeceras: Cabeceras, caso: Caso) -> None:
    caso.con_tarifa()
    caso.s.commit()

    r = api.post(
        _ruta(caso),
        headers=cabeceras("superadministrador"),
        json=_cuerpo(motivo="  nueve ch  ", huella="0" * 64, revision_vista=1),
    )

    assert r.status_code == 422
    assert [e["loc"] for e in r.json()["detail"]] == [["body", "motivo"]]
    assert "nueve" not in r.text


@pytest.mark.parametrize("efecto", [True, False], ids=["efecto", "correccion"])
def test_el_coordinador_no_corrige(api: TestClient, cabeceras: Cabeceras, caso: Caso, efecto: bool) -> None:
    caso.con_tarifa()
    caso.s.commit()
    extra = {} if efecto else {"motivo": MOTIVO, "huella": "0" * 64, "revision_vista": 1}

    r = api.post(_ruta(caso, efecto), headers=cabeceras("coordinador"), json=_cuerpo(**extra))

    assert r.status_code == 403, r.text


def test_dos_excepciones_para_el_mismo_destino_422(api: TestClient, cabeceras: Cabeceras, caso: Caso) -> None:
    caso.con_tarifa()
    caso.s.commit()

    r = api.post(
        _ruta(caso, efecto=True),
        headers=cabeceras("superadministrador"),
        json=_cuerpo(excepciones=[*A_TURBO, *A_TURBO]),
    )

    assert r.status_code == 422


def test_con_diez_mil_envios_el_efecto_solo_trae_cifras(
    api: TestClient, cabeceras: Cabeceras, caso: Caso
) -> None:
    caso.con_tarifa()
    caso.s.execute(
        text(
            "with e as (insert into app.envios (cuenta_id, municipio_codigo)"
            "   select :c, :m from generate_series(1, 10000) returning id)"
            " insert into app.precios_envio (envio_id, cuenta_id, situacion_precio, fecha_aceptacion,"
            "   tarifa_id, valores_id, base, kilo_adicional, bulto_adicional, total)"
            " select e.id, :c, 'CON_PRECIO', :d, r.tarifa_id, v.id, v.base, 0, 0, v.base from e"
            " cross join app.tarifa_revisiones r join app.tarifa_valores v on v.revision_id = r.id"
            " where r.tarifa_id = :t"
        ),
        {"c": caso.cuenta, "m": APARTADO, "d": hoy_bogota(), "t": caso.tarifa},
    )
    caso.s.commit()

    r = api.post(_ruta(caso, efecto=True), headers=cabeceras("superadministrador"), json=_cuerpo())

    assert r.status_code == 200, r.text
    assert (r.json()["envios"], r.json()["total_antes"]) == (10_000, 300_000_000)
    assert r.json().keys() == {
        "envios",
        "total_antes",
        "total_despues",
        "congelados",
        "cambios",
        "huella",
    }
    assert len(r.content) < 1000
