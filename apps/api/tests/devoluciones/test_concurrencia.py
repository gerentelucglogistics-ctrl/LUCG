"""Cerrar un lote de devolución con otras personas trabajando a la vez (fase 4.1, D-06, D-08; ADR-035 §4;
T-4.1-23, T-4.1-24).

Dos sesiones reales de `lucg_api` en hilos sobre datos confirmados de verdad: cuenta, envíos y usuarios nuevos
en cada vuelta, porque `app.eventos` no admite DELETE. Las fichas de repartidor quedan inactivas: la
liquidación cuenta las activas (no impide asignar a su hoja).

Cada carrera se repite con salidas distintas (a la vez, o una con ventaja), para pasar por los dos órdenes.
Una espera de más de 10 s o un interbloqueo no es un `ErrorDominio`: se propaga y la prueba falla.
"""

import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.errors import ErrorDominio
from app.modules.devoluciones import decisiones, lecturas, lotes
from app.modules.devoluciones.esquemas import DevolverIn
from app.modules.envios.estados import EstadoOperativo
from app.modules.hojas_ruta.asignacion import asignar
from app.modules.hojas_ruta.esquemas import AsignacionIn
from tests.envios.conftest import Actores
from tests.fabricas import CONTEXTO_COORDINADOR, crear_actor
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos
from tests.fabricas_devoluciones import sembrar_lote, sembrar_por_devolver
from tests.fabricas_rutas import crear_hoja, crear_repartidor_con_usuario, vehiculo_apto
from tests.inventario.conftest import principal
from tests.novedades.ayudas_consola import cuenta

Accion = Callable[[Session], str]
#: Ventaja en segundos de cada acción en las cinco vueltas de una carrera.
SALIDAS = [(0.0, 0.0), (0.0, 0.02), (0.02, 0.0), (0.0, 0.005), (0.005, 0.0)]


@dataclass(frozen=True)
class Escena:
    actores: Actores
    envios: list[EnvioBultos]
    lote: uuid.UUID
    hoja: uuid.UUID


def _hoja(s: Session) -> uuid.UUID:
    r = crear_repartidor_con_usuario(s)
    hoja = crear_hoja(
        s, repartidor_id=r.repartidor_id, vehiculo_id=vehiculo_apto(s, por_defecto=r.repartidor_id)
    )
    s.execute(text("update app.repartidores set activo = false where id = :r"), {"r": r.repartidor_id})
    return hoja


def preparar(engine_admin: Engine, *, envios: int, leidos: int, por_devolver: bool = True) -> Escena:
    """Una cuenta con `envios` envíos de un bulto clasificados, por devolver o no, y un lote abierto con los
    primeros `leidos`. Confirmado."""
    with Session(engine_admin) as s:
        s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
        actores = {rol: crear_actor(s, rol) for rol in ("bodega", "coordinador", "superadministrador")}
        c = cuenta(s)
        creados = [
            crear_envio_bultos(s, c, n=1, estado=EstadoOperativo.DISPONIBLE_ASIGNACION, actores=actores)
            for _ in range(envios)
        ]
        if por_devolver:
            for e in creados:
                sembrar_por_devolver(s, e.envio_id, actores["coordinador"])
        bultos = [e.bultos[0] for e in creados[:leidos]]
        lote = sembrar_lote(s, c, bultos, actor=actores["coordinador"])
        escena = Escena(actores, creados, lote, _hoja(s))
        s.commit()
    return escena


def correr(ventajas: tuple[float, float], *acciones: Accion) -> list[str]:
    """Las acciones a la vez, cada una en su transacción. Lo que devuelve cada una o el código de su
    `ErrorDominio`."""
    salida = threading.Barrier(2)

    def una(accion: Accion, espera: float) -> str:
        try:
            with SessionLocal() as s, s.begin():
                s.execute(text("set local lock_timeout = '10s'"))
                salida.wait(timeout=10)
                time.sleep(espera)
                return accion(s)
        except ErrorDominio as e:
            assert e.status == 409
            return e.codigo

    with ThreadPoolExecutor(max_workers=2) as hilos:
        return list(hilos.map(una, acciones, ventajas))


def _cerrar(e: Escena, rol: str = "bodega", clave: str | None = None) -> Accion:
    clave = clave or str(uuid.uuid4())
    return lambda s: lotes.cerrar_lote(s, principal(e.actores, rol), lote_id=e.lote, clave=clave).estado


def _asignar(e: Escena, i: int) -> Accion:
    datos = AsignacionIn(bulto_id=e.envios[i].bultos[0], hora_dispositivo=datetime.now(UTC))
    p = principal(e.actores, "coordinador")
    return lambda s: asignar(s, p, e.hoja, datos, str(uuid.uuid4())).resultado


def _filas(engine_admin: Engine, consulta: str, **p: Any) -> list[Any]:
    with engine_admin.connect() as con:
        return list(con.execute(text(consulta), p).all())


def _comprobar(engine_admin: Engine, e: Escena, *, cerrado: bool) -> set[uuid.UUID]:
    """Lo que siempre se cumple: los eventos, el acta, los bultos del lote y las decisiones dicen lo mismo,
    con un evento por bulto. Devuelve los envíos que se fueron en el lote."""
    [lote] = _filas(engine_admin, "select * from app.lotes_devolucion where id = :l", l=e.lote)
    eventos = _filas(
        engine_admin,
        "select envio_id, bulto_id from app.eventos where tipo = 'LOTE_DEVOLUCION' and envio_id = any(:e)",
        e=[x.envio_id for x in e.envios],
    )
    en_lote = _filas(
        engine_admin, "select bulto_id from app.lote_devolucion_bultos where lote_id = :l", l=e.lote
    )
    decididos = _filas(
        engine_admin,
        "select envio_id from app.devoluciones where estado = 'EN_LOTE' and envio_id = any(:e)",
        e=[x.envio_id for x in e.envios],
    )
    assert lote.estado == ("CERRADO" if cerrado else "ABIERTO")
    if not cerrado:
        assert (eventos, decididos) == ([], [])
        return set()
    assert len(eventos) == len({v.bulto_id for v in eventos}) == len(lote.contenido["renglones"])
    assert {v.bulto_id for v in eventos} == {b.bulto_id for b in en_lote}
    envios = {v.envio_id for v in eventos}
    assert envios == {d.envio_id for d in decididos}
    return envios


@pytest.mark.parametrize("envios", [1, 2])
def test_cerrar_y_cancelar_a_la_vez(engine_admin: Engine, envios: int) -> None:
    for ventajas in SALIDAS:
        e = preparar(engine_admin, envios=envios, leidos=envios)
        cancelado = e.envios[0].envio_id
        coordinador = principal(e.actores, "coordinador")

        def cancelar(s: Session, p: Any = coordinador, envio: uuid.UUID = cancelado) -> str:
            motivo = "El destinatario volvió a pedir la entrega"
            return decisiones.cancelar(s, p, envio_id=envio, motivo=motivo, clave=str(uuid.uuid4())).estado

        resultado = correr(ventajas, _cerrar(e), cancelar)
        todos = {x.envio_id for x in e.envios}
        if resultado == ["CERRADO", "NO_POR_DEVOLVER"]:  # ganó cerrar
            assert _comprobar(engine_admin, e, cerrado=True) == todos
        elif envios == 1:  # ganó cancelar y no quedó nada
            assert resultado == ["LOTE_VACIO", "CANCELADA"]
            _comprobar(engine_admin, e, cerrado=False)
        else:  # ganó cancelar y el lote se cierra sin ese envío
            assert resultado == ["CERRADO", "CANCELADA"]
            assert _comprobar(engine_admin, e, cerrado=True) == todos - {cancelado}


def test_cerrar_y_asignar_a_la_vez_el_mismo_envio(engine_admin: Engine) -> None:
    for ventajas in SALIDAS:
        e = preparar(engine_admin, envios=2, leidos=2)
        cierre, asignacion = correr(ventajas, _cerrar(e), _asignar(e, 0))
        assert cierre == "CERRADO"
        # Antes del cierre está por devolver; después, EN_DEVOLUCION no se asigna.
        assert asignacion in {"POR_DEVOLVER", "TRANSICION_INVALIDA"}
        assert _comprobar(engine_admin, e, cerrado=True) == {x.envio_id for x in e.envios}


def test_decidir_y_asignar_a_la_vez(engine_admin: Engine) -> None:
    for ventajas in SALIDAS:
        e = preparar(engine_admin, envios=1, leidos=0, por_devolver=False)
        envio = e.envios[0].envio_id
        coordinador = principal(e.actores, "coordinador")

        def decidir(s: Session, p: Any = coordinador, envio: uuid.UUID = envio) -> str:
            datos = DevolverIn(motivo_codigo="SOLICITADO_POR_CUENTA")
            return decisiones.decidir(s, p, envio_id=envio, datos=datos, clave=str(uuid.uuid4())).estado

        resultado = correr(ventajas, decidir, _asignar(e, 0))
        assert resultado in (["POR_DEVOLVER", "POR_DEVOLVER"], ["NO_DEVOLVIBLE", "ASIGNADO"])
        [fila] = _filas(
            engine_admin,
            "select estado_operativo::text as estado, (select count(*) from app.devoluciones d"
            " where d.envio_id = e.id) as decisiones from app.envios e where id = :e",
            e=envio,
        )
        gano_asignar = resultado[1] == "ASIGNADO"
        esperado = ("ASIGNADO", 0) if gano_asignar else ("DISPONIBLE_ASIGNACION", 1)
        assert tuple(fila) == esperado


def test_leer_mientras_se_cierra(engine_admin: Engine) -> None:
    for ventajas in SALIDAS:
        e = preparar(engine_admin, envios=2, leidos=1)
        bodega = principal(e.actores, "bodega")

        def leer(s: Session, e: Escena = e, p: Any = bodega) -> str:
            return lecturas.leer_en_lote(
                s,
                p,
                lote_id=e.lote,
                codigo=e.envios[1].codigos[0],
                hora_dispositivo=datetime.now(UTC),
                clave=str(uuid.uuid4()),
            ).resultado

        cierre, lectura = correr(ventajas, _cerrar(e, "coordinador"), leer)
        assert cierre == "CERRADO"
        assert lectura in {"AGREGADO", "LOTE_NO_ABIERTO"}
        dentro = {x.envio_id for x in (e.envios if lectura == "AGREGADO" else e.envios[:1])}
        assert _comprobar(engine_admin, e, cerrado=True) == dentro


def test_dos_cierres_con_claves_distintas(engine_admin: Engine) -> None:
    for ventajas in SALIDAS:
        e = preparar(engine_admin, envios=2, leidos=2)
        resultado = correr(ventajas, _cerrar(e), _cerrar(e, "coordinador"))
        assert sorted(resultado) == ["CERRADO", "LOTE_NO_ABIERTO"]
        assert _comprobar(engine_admin, e, cerrado=True) == {x.envio_id for x in e.envios}


def test_un_reenvio_que_llega_con_el_cierre_en_curso_recibe_la_misma_respuesta(engine_admin: Engine) -> None:
    for ventajas in SALIDAS:
        e = preparar(engine_admin, envios=2, leidos=2)
        clave = str(uuid.uuid4())
        assert correr(ventajas, _cerrar(e, clave=clave), _cerrar(e, clave=clave)) == ["CERRADO", "CERRADO"]
        assert _comprobar(engine_admin, e, cerrado=True) == {x.envio_id for x in e.envios}
