"""El precio de los aliados y los cambios de zona (D-05, D-06, D-07, D-12, D-21, D-22; ADR-040 §4 a §7).

Montos ficticios. Una segunda tarifa con otro valor hace visible con qué día se buscó.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.esquemas import EventoRegistrado
from app.modules.envios.estados import MARCA_CONFLICTO, ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.tarifas import precios
from tests.envios.conftest import (
    UBICACION,
    Actores,
    datos_envio,
    de_usuario,
    entregar_bulto,
    llevar_a_ruta,
    nuevo_evento,
    zona_de_catalogo,
)
from tests.fabricas import crear_tarifa_cuenta, crear_usuario
from tests.fabricas_bodega import APARTADO, crear_zona
from tests.tarifas.test_recorrido import _fila as fila_de
from tests.tarifas.test_recorrido import _historial as historial_de

T, E = TipoEvento, EstadoOperativo
VALORES = {"base": 8000, "devolucion": 3000}
#: Lo que deja un evento que no toca el precio.
Foto = tuple[dict[str, Any], list[dict[str, Any]]]


def dia(n: int) -> date:
    return hoy_bogota() + timedelta(days=n)


def a_las(n: int, hora: int = 10) -> datetime:
    """Las `hora` de Bogotá de hoy más `n` días."""
    return datetime.combine(dia(n), time(hora), BOGOTA).astimezone(UTC)


def foto(s: Session, envio: uuid.UUID) -> Foto:
    return fila_de(s, envio), historial_de(s, envio)


def causas(s: Session, envio: uuid.UUID) -> list[str]:
    return [h["causa"] for h in historial_de(s, envio)]


def del_conector(
    s: Session, cuenta: uuid.UUID, guia: str, tipo: TipoEvento, hora: datetime | None = None, **datos: Any
) -> EventoRegistrado:
    """El evento del archivo de IMILE; crea el envío si la guía es nueva."""
    ubicacion = {"ubicacion_id": UBICACION} if tipo is T.IMILE_LLEGADA else {}
    ev = nuevo_evento(tipo, ActorTipo.CONECTOR, hora_dispositivo=hora or datetime.now(UTC), **ubicacion)
    nuevo = datos_envio(cuenta, guia, **({"municipio_codigo": APARTADO} | datos))
    return registrar_evento(s, ev, envio_nuevo=nuevo)


def guia_nueva() -> str:
    return f"GUIA{uuid.uuid4().hex[:10].upper()}"


def anunciado(s: Session, actores: Actores, cuenta: uuid.UUID, **datos: Any) -> uuid.UUID:
    nuevo = datos_envio(cuenta, guia_nueva(), **({"municipio_codigo": APARTADO} | datos))
    return registrar_evento(s, de_usuario(actores, T.ENVIO_CREADO), envio_nuevo=nuevo).envio_id


def recibir(s: Session, actores: Actores, envio: uuid.UUID, hora: datetime | None = None) -> None:
    ev = de_usuario(
        actores,
        T.RECEPCION_ESCANEO,
        envio_id=envio,
        ubicacion_id=UBICACION,
        hora_dispositivo=hora or datetime.now(UTC),
    )
    registrar_evento(s, ev)


def corregir(
    s: Session, actores: Actores, envio: uuid.UUID, hora: datetime | None = None, **payload: Any
) -> None:
    datos = {"motivo": "Prueba de precios"} | payload
    ev = de_usuario(
        actores, T.CORRECCION, envio_id=envio, payload=datos, hora_dispositivo=hora or datetime.now(UTC)
    )
    registrar_evento(s, ev)


_LISTA = text(
    "insert into app.listas_facturables (cuenta_id, periodo, evento_facturable, contenido, huella,"
    " confirmada_por) values (:c, '2026-09', 'ENTREGADO', cast('{}' as jsonb), :h, :u) returning id"
)
_RENGLON = text(
    "insert into app.lista_facturable_envios (lista_id, cuenta_id, envio_id, clase, hecho_en)"
    " values (:l, :c, :e, :k, now())"
)


def en_lista(
    s: Session, envio: uuid.UUID, cuenta: uuid.UUID, clase: str, lista: uuid.UUID | None = None
) -> uuid.UUID:
    """Una fila en una lista confirmada, nueva o la dada: FACTURABLE queda `cobrado`; DEVUELTO, no."""
    if lista is None:
        p = {"c": cuenta, "h": "0" * 64, "u": crear_usuario(s, ["coordinador"])}
        lista = uuid.UUID(str(s.execute(_LISTA, p).scalar_one()))
    s.execute(_RENGLON, {"l": lista, "c": cuenta, "e": envio, "k": clase})
    return lista


def asignar_a_mano(s: Session, envio: uuid.UUID) -> None:
    s.execute(text("update app.precios_envio set asignada_a_mano = true where envio_id = :e"), {"e": envio})


# --- la llegada decide (D-06) -------------------------------------------------------------------------


def test_un_aliado_anunciado_toma_precio_al_recibirse(
    sesion_lucg: Session, actores: Actores, cuenta_imile: uuid.UUID
) -> None:
    """El reloj de bodega no decide: la recepción vale el día del servidor."""
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_imile, dia(-5), {"base": 1000}, vigente_hasta=dia(-1))
    crear_tarifa_cuenta(s, cuenta_imile, dia(0), VALORES)
    envio = anunciado(s, actores, cuenta_imile)
    assert fila_de(s, envio)["situacion_precio"] == "PRECIO_AL_LLEGAR"
    assert causas(s, envio) == []

    recibir(s, actores, envio, a_las(-1))

    fila = fila_de(s, envio)
    assert (fila["situacion_precio"], fila["total"]) == ("CON_PRECIO", 8000)
    assert (fila["fecha_aceptacion"], fila["fecha_provisional"]) == (dia(0), False)
    (inicial,) = historial_de(s, envio)
    assert (inicial["causa"], inicial["antes"], inicial["actor_id"]) == ("INICIAL", None, actores["bodega"])


def test_una_segunda_recepcion_no_cambia_nada(
    sesion_lucg: Session, actores: Actores, cuenta_imile: uuid.UUID
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_imile, dia(0), VALORES)
    envio = anunciado(s, actores, cuenta_imile)
    recibir(s, actores, envio)
    antes = foto(s, envio)

    corregir(s, actores, envio, estado_destino="GUIA_CREADA")
    recibir(s, actores, envio)

    assert foto(s, envio) == antes


@pytest.mark.parametrize(
    ("llegada", "aceptado", "total"),
    [pytest.param(-1, -1, 1000, id="ayer"), pytest.param(1, 0, 8000, id="hora-futura")],
)
def test_la_llegada_del_archivo_usa_su_dia_sin_pasar_de_hoy(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, llegada: int, aceptado: int, total: int
) -> None:
    """T-5.1-12: una hora futura no elige la tarifa programada."""
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_imile, dia(-5), {"base": 1000}, vigente_hasta=dia(-1))
    crear_tarifa_cuenta(s, cuenta_imile, dia(0), VALORES, vigente_hasta=dia(0))
    crear_tarifa_cuenta(s, cuenta_imile, dia(1), {"base": 9000})

    envio = del_conector(s, cuenta_imile, guia_nueva(), T.IMILE_LLEGADA, a_las(llegada)).envio_id

    fila = fila_de(s, envio)
    assert (fila["fecha_aceptacion"], fila["total"]) == (dia(aceptado), total)
    assert (fila["fecha_provisional"], causas(s, envio)) == (False, ["INICIAL"])


def test_una_llegada_en_conflicto_no_toca_el_precio(sesion_lucg: Session, cuenta_imile: uuid.UUID) -> None:
    s, guia = sesion_lucg, guia_nueva()
    crear_tarifa_cuenta(s, cuenta_imile, dia(-5), VALORES)
    envio = del_conector(s, cuenta_imile, guia, T.IMILE_LLEGADA).envio_id
    antes = foto(s, envio)

    reingreso = del_conector(s, cuenta_imile, guia, T.IMILE_LLEGADA, a_las(-1))

    assert MARCA_CONFLICTO in reingreso.marcas
    assert foto(s, envio) == antes


# --- sin llegada: provisional (D-21) --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("entrega", "aceptado"), [pytest.param(-1, -1, id="ayer"), pytest.param(2, 0, id="hora-futura")]
)
def test_entregado_sin_llegada_usa_la_entrega_provisional(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, entrega: int, aceptado: int
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_imile, dia(-5), VALORES)

    envio = del_conector(s, cuenta_imile, guia_nueva(), T.IMILE_ENTREGA, a_las(entrega)).envio_id

    fila = fila_de(s, envio)
    assert (fila["situacion_precio"], fila["total"]) == ("CON_PRECIO", 8000)
    assert (fila["fecha_aceptacion"], fila["fecha_provisional"]) == (dia(aceptado), True)
    assert causas(s, envio) == ["INICIAL"]


@pytest.mark.parametrize("base_anterior", [1000, 8000], ids=["otro-total", "el-mismo-total"])
def test_la_llegada_tardia_reemplaza_la_fecha_provisional(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, base_anterior: int
) -> None:
    s, guia = sesion_lucg, guia_nueva()
    anterior = crear_tarifa_cuenta(s, cuenta_imile, dia(-9), {"base": base_anterior}, vigente_hasta=dia(-3))
    crear_tarifa_cuenta(s, cuenta_imile, dia(-2), VALORES)
    envio = del_conector(s, cuenta_imile, guia, T.IMILE_ENTREGA, a_las(-1)).envio_id
    assert fila_de(s, envio)["total"] == 8000

    del_conector(s, cuenta_imile, guia, T.IMILE_LLEGADA, a_las(-4))

    fila = fila_de(s, envio)
    assert (fila["tarifa_id"], fila["total"]) == (anterior, base_anterior)
    assert (fila["fecha_aceptacion"], fila["fecha_provisional"]) == (dia(-4), False)
    assert causas(s, envio) == ["INICIAL", "LLEGADA"]
    cambio = historial_de(s, envio)[-1]
    assert (cambio["antes"]["total"], cambio["antes"]["fecha_provisional"]) == (8000, True)
    assert (cambio["despues"]["total"], cambio["despues"]["fecha_provisional"]) == (base_anterior, False)


def test_una_llegada_anterior_a_la_primera_tarifa_deja_sin_tarifa(
    sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, guia = sesion_lucg, guia_nueva()
    crear_tarifa_cuenta(s, cuenta_imile, dia(-2), VALORES)
    envio = del_conector(s, cuenta_imile, guia, T.IMILE_ENTREGA, a_las(-1)).envio_id

    del_conector(s, cuenta_imile, guia, T.IMILE_LLEGADA, a_las(-4))

    fila = fila_de(s, envio)
    assert (fila["situacion_precio"], fila["tarifa_id"], fila["total"]) == ("SIN_TARIFA", None, None)
    assert (fila["fecha_aceptacion"], fila["fecha_provisional"]) == (dia(-4), False)
    assert historial_de(s, envio)[-1]["antes"]["total"] == 8000


@pytest.mark.parametrize("destino", [E.ENTREGADO, E.DEVUELTO_REMITENTE], ids=lambda e: e.value)
def test_un_estado_terminal_por_correccion_es_como_la_entrega_sin_llegada(
    sesion_lucg: Session, actores: Actores, cuenta_imile: uuid.UUID, destino: EstadoOperativo
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_imile, dia(-5), VALORES)
    envio = anunciado(s, actores, cuenta_imile)

    corregir(s, actores, envio, a_las(-1), estado_destino=destino.value)

    fila = fila_de(s, envio)
    assert (fila["total"], fila["fecha_aceptacion"], fila["fecha_provisional"]) == (8000, dia(-1), True)
    # Si se deshace y llega a bodega, la fecha es la de la recepción.
    corregir(s, actores, envio, estado_destino="GUIA_CREADA")
    recibir(s, actores, envio)
    fila = fila_de(s, envio)
    assert (fila["fecha_aceptacion"], fila["fecha_provisional"]) == (dia(0), False)
    assert causas(s, envio) == ["INICIAL", "LLEGADA"]


def test_un_aliado_anulado_sin_llegar_no_tiene_fecha(
    sesion_lucg: Session, actores: Actores, cuenta_imile: uuid.UUID
) -> None:
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_imile, dia(-5), VALORES)
    envio = anunciado(s, actores, cuenta_imile)

    corregir(s, actores, envio, estado_destino="ANULADO")

    fila = fila_de(s, envio)
    assert (fila["situacion_precio"], fila["fecha_aceptacion"]) == ("PRECIO_AL_LLEGAR", None)
    assert causas(s, envio) == []


# --- lo que una llegada tardía no toca (D-07, D-12) -----------------------------------------------------


@pytest.mark.parametrize("protegido", ["a-mano", "cobrado"])
def test_la_llegada_tardia_no_toca_lo_asignado_a_mano_ni_lo_cobrado(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, protegido: str
) -> None:
    s, guia = sesion_lucg, guia_nueva()
    crear_tarifa_cuenta(s, cuenta_imile, dia(-9), {"base": 1000}, vigente_hasta=dia(-3))
    crear_tarifa_cuenta(s, cuenta_imile, dia(-2), VALORES)
    envio = del_conector(s, cuenta_imile, guia, T.IMILE_ENTREGA, a_las(-1)).envio_id
    if protegido == "a-mano":
        asignar_a_mano(s, envio)
    else:
        en_lista(s, envio, cuenta_imile, "FACTURABLE")
    antes = foto(s, envio)

    llegada = del_conector(s, cuenta_imile, guia, T.IMILE_LLEGADA, a_las(-4))

    assert llegada.conflicto is None
    assert foto(s, envio) == antes


def test_un_devuelto_en_una_lista_no_cambia_mientras_siga_devuelto(
    sesion_lucg: Session, actores: Actores, cuenta_imile: uuid.UUID
) -> None:
    """Sin valor no es `cobrado`: la base no lo protege y ningún evento trae hoy una llegada a un devuelto,
    así que se llama al gancho."""
    s = sesion_lucg
    crear_tarifa_cuenta(s, cuenta_imile, dia(-9), {"base": 1000}, vigente_hasta=dia(-3))
    crear_tarifa_cuenta(s, cuenta_imile, dia(-2), {"base": 8000})
    envio = anunciado(s, actores, cuenta_imile)
    corregir(s, actores, envio, estado_destino="DEVUELTO_REMITENTE")
    en_lista(s, envio, cuenta_imile, "DEVUELTO")
    antes = foto(s, envio)

    def llega() -> None:
        precios.al_registrar(
            s,
            envio_id=envio,
            cuenta_id=cuenta_imile,
            creado=False,
            abierto=True,
            aceptado=dia(-4),
            provisional=False,
            zona_cambio=False,
            deja_devuelto=False,
            actor_id=None,
        )

    llega()
    assert foto(s, envio) == antes

    corregir(s, actores, envio, estado_destino="ENTREGADO")
    llega()
    assert fila_de(s, envio)["total"] == 1000


# --- cambio de zona (D-03, D-07, D-22) --------------------------------------------------------------------


def con_zona(
    s: Session, cuenta: uuid.UUID, zona: uuid.UUID, valores: dict[str, Any], desde: int = 0
) -> uuid.UUID:
    excepcion = {"municipio_codigo": APARTADO, "zona_id": zona} | valores
    return crear_tarifa_cuenta(s, cuenta, dia(desde), VALORES, [excepcion])


def clasificar(s: Session, actores: Actores, envio: uuid.UUID, zona: uuid.UUID) -> None:
    registrar_evento(s, de_usuario(actores, T.CLASIFICADO, envio_id=envio, payload={"zona_id": str(zona)}))


@pytest.mark.parametrize("a_mano", [False, True], ids=["por-fecha", "a-mano"])
def test_la_zona_cambia_el_destino_y_no_la_tarifa(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, zona_activa: uuid.UUID, a_mano: bool
) -> None:
    """El precio nació con la general; la propia que hay ahora no lo cambia (D-07)."""
    s = sesion_lucg
    excepcion = {"municipio_codigo": APARTADO, "zona_id": zona_activa, "base": 6000}
    general = crear_tarifa_cuenta(s, None, dia(0), {"base": 5000}, [excepcion])
    envio = anunciado(s, actores, cuenta_directo)
    if a_mano:
        asignar_a_mano(s, envio)
    crear_tarifa_cuenta(s, cuenta_directo, dia(0), VALORES)
    recibir(s, actores, envio)

    clasificar(s, actores, envio, zona_activa)

    fila = fila_de(s, envio)
    assert (fila["tarifa_id"], fila["total"], fila["asignada_a_mano"]) == (general, 6000, a_mano)
    assert (fila["fecha_aceptacion"], fila["fecha_provisional"]) == (dia(0), False)
    assert causas(s, envio) == ["INICIAL", "DESTINO"]
    cambio = historial_de(s, envio)[-1]
    assert (cambio["antes"]["total"], cambio["despues"]["total"]) == (5000, 6000)


def test_otra_zona_con_el_mismo_cobro_no_deja_historial(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, zona_activa: uuid.UUID
) -> None:
    s = sesion_lucg
    con_zona(s, cuenta_directo, zona_activa, VALORES)
    envio = anunciado(s, actores, cuenta_directo)
    recibir(s, actores, envio)
    general = fila_de(s, envio)["valores_id"]

    clasificar(s, actores, envio, zona_activa)

    fila = fila_de(s, envio)
    assert (fila["total"], fila["valores_id"] == general) == (8000, False)
    assert causas(s, envio) == ["INICIAL"]


def test_otra_zona_que_solo_cambia_la_devolucion_deja_historial(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, zona_activa: uuid.UUID
) -> None:
    """La devolución también se cobra (D-20): su cambio no puede quedar sin rastro (T-5.1-13)."""
    s = sesion_lucg
    con_zona(s, cuenta_directo, zona_activa, VALORES | {"devolucion": 8000})
    envio = anunciado(s, actores, cuenta_directo)
    recibir(s, actores, envio)

    clasificar(s, actores, envio, zona_activa)

    fila = fila_de(s, envio)
    assert (fila["total"], fila["devolucion"]) == (8000, 8000)
    assert causas(s, envio) == ["INICIAL", "DESTINO"]
    cambio = historial_de(s, envio)[-1]
    assert (cambio["antes"]["devolucion"], cambio["despues"]["devolucion"]) == (3000, 8000)


def test_una_zona_sin_excepcion_no_escribe_nada(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, zona_activa: uuid.UUID
) -> None:
    s = sesion_lucg
    con_zona(s, cuenta_directo, crear_zona(s), {"base": 6000})
    envio = anunciado(s, actores, cuenta_directo)
    recibir(s, actores, envio)
    antes = foto(s, envio)

    clasificar(s, actores, envio, zona_activa)

    assert foto(s, envio) == antes


def test_con_precio_y_sin_municipio_conserva_el_de_todos_los_destinos(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, zona_activa: uuid.UUID
) -> None:
    """Una corrección agregó excepciones después de dar el precio: clasificar no lo deja SIN_DESTINO."""
    s = sesion_lucg
    tarifa = crear_tarifa_cuenta(s, cuenta_directo, dia(0), VALORES)
    envio = anunciado(s, actores, cuenta_directo, municipio_codigo=None)
    recibir(s, actores, envio)
    p = {"t": tarifa, "c": cuenta_directo, "u": actores["superadministrador"], "m": APARTADO}
    p["r"] = s.execute(
        text(
            "insert into app.tarifa_revisiones (tarifa_id, cuenta_id, numero, tipo, motivo, creado_por)"
            " values (:t, :c, 2, 'CORREGIDA', 'Prueba de precios', :u) returning id"
        ),
        p,
    ).scalar_one()
    s.execute(
        text(
            "insert into app.tarifa_valores (revision_id, cuenta_id, municipio_codigo, base)"
            " values (:r, :c, null, 8000), (:r, :c, :m, 6000)"
        ),
        p,
    )
    s.execute(text("update app.tarifas_cuenta set revision_actual = 2 where id = :t"), p)

    clasificar(s, actores, envio, zona_activa)

    fila = fila_de(s, envio)
    assert (fila["situacion_precio"], fila["motivo"], fila["total"]) == ("CON_PRECIO", None, 8000)


def test_un_devuelto_en_una_lista_tampoco_cambia_por_la_zona(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, zona_activa: uuid.UUID
) -> None:
    s = sesion_lucg
    excepcion = {"municipio_codigo": APARTADO, "zona_id": zona_activa, "base": 6000}
    crear_tarifa_cuenta(s, cuenta_directo, dia(0), {"base": 8000}, [excepcion])
    envio = anunciado(s, actores, cuenta_directo)
    corregir(s, actores, envio, estado_destino="DEVUELTO_REMITENTE")
    en_lista(s, envio, cuenta_directo, "DEVUELTO")
    antes = foto(s, envio)

    corregir(s, actores, envio, zona_id=str(zona_activa))

    assert foto(s, envio) == antes


# --- sin tarifa (D-05, D-12) ------------------------------------------------------------------------------


def test_un_aliado_sin_tarifa_propia_nunca_usa_la_general(
    sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    """P-5.1-01."""
    s = sesion_lucg
    crear_tarifa_cuenta(s, None, dia(-5), {"base": 5000})

    envio = del_conector(s, cuenta_imile, guia_nueva(), T.IMILE_LLEGADA).envio_id

    fila = fila_de(s, envio)
    assert (fila["situacion_precio"], fila["tarifa_id"], fila["total"]) == ("SIN_TARIFA", None, None)
    assert (fila["fecha_aceptacion"], fila["motivo"]) == (dia(0), None)


def _aliado(s: Session, actores: Actores, cuenta: uuid.UUID) -> uuid.UUID:
    envio = anunciado(s, actores, cuenta)
    recibir(s, actores, envio)
    return envio


def _importado(s: Session, _actores: Actores, cuenta: uuid.UUID) -> uuid.UUID:
    return del_conector(s, cuenta, guia_nueva(), T.IMILE_LLEGADA).envio_id


@pytest.mark.parametrize("entrada", [_aliado, _importado], ids=["escaneado", "importado"])
def test_un_envio_sin_tarifa_se_opera_igual(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_imile: uuid.UUID,
    entrada: Callable[[Session, Actores, uuid.UUID], uuid.UUID],
) -> None:
    s = sesion_lucg
    envio = entrada(s, actores, cuenta_imile)

    llevar_a_ruta(s, actores, envio)  # clasifica, asigna, entrega al repartidor e inicia la ruta
    entregado = entregar_bulto(s, actores, envio)

    assert entregado.estado_operativo is E.ENTREGADO
    zona = s.execute(text("select zona_id from app.envios where id = :e"), {"e": envio}).scalar_one()
    assert zona == zona_de_catalogo(s)
    assert fila_de(s, envio)["situacion_precio"] == "SIN_TARIFA"
    assert causas(s, envio) == ["INICIAL"]
