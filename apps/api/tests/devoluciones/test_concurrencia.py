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
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.auth import principal_actual
from app.core.db import SessionLocal, fijar_contexto
from app.core.errors import ErrorDominio
from app.modules.devoluciones import candados, decisiones, lecturas, lotes
from app.modules.devoluciones.esquemas import AbrirLoteIn, DevolverIn
from app.modules.envios.estados import EstadoOperativo
from app.modules.hojas_ruta.asignacion import asignar
from app.modules.hojas_ruta.esquemas import AsignacionIn
from tests.conftest import StorageFalso
from tests.devoluciones.ayudas_recibo import JPEG, hoy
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


def _ocupado(accion: Accion) -> str:
    """El código de la acción, en su transacción, mientras otra tiene el lote."""
    with pytest.raises(ErrorDominio) as error, SessionLocal() as s, s.begin():
        accion(s)
    assert error.value.status == 409
    return error.value.codigo


def test_con_el_lote_ocupado_no_se_espera_sin_limite(
    engine_admin: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """WR-03: cada espera ocupa una conexión del proceso. No escribe nada y la misma clave sirve después."""
    monkeypatch.setattr(candados, "ESPERA_LOTE", "200ms")
    e = preparar(engine_admin, envios=2, leidos=2)
    clave = str(uuid.uuid4())

    def cancelar(s: Session) -> str:
        p = principal(e.actores, "coordinador")
        envio = e.envios[0].envio_id
        return decisiones.cancelar(s, p, envio_id=envio, motivo="Ya no se devuelve", clave=clave).estado

    with Session(engine_admin) as otra:
        otra.execute(text("select 1 from app.lotes_devolucion where id = :l for update"), {"l": e.lote})
        inicio = time.monotonic()
        assert [_ocupado(a) for a in (_cerrar(e, clave=clave), cancelar)] == ["LOTE_OCUPADO"] * 2
        assert time.monotonic() - inicio < 5
    _comprobar(engine_admin, e, cerrado=False)
    with SessionLocal() as s, s.begin():
        assert _cerrar(e, clave=clave)(s) == "CERRADO"
    _comprobar(engine_admin, e, cerrado=True)


def test_el_limite_de_espera_vale_solo_para_el_lote(engine_admin: Engine) -> None:
    e = preparar(engine_admin, envios=1, leidos=1)
    with SessionLocal() as s, s.begin():
        fijar_contexto(s, principal(e.actores, "bodega"))
        s.execute(text("set local lock_timeout = '7s'"))
        lotes.bloquear_lote(s, e.lote)
        assert s.execute(text("show lock_timeout")).scalar_one() == "7s"


def test_storage_no_ocupa_una_conexion(
    engine_admin: Engine, client: TestClient, storage_falso: StorageFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    """WR-03: Storage puede tardar 30 s. Al subir el acta firmada y al registrar el recibo, la petición no
    tiene ninguna conexión tomada mientras habla con él. Con las dependencias de verdad."""
    e = preparar(engine_admin, envios=1, leidos=1)
    with SessionLocal() as s, s.begin():
        _cerrar(e)(s)
        s.execute(
            text(
                "update app.lotes_devolucion set estado = 'CON_SALIDA', modalidad = 'LUCG_ENVIA',"
                " salida_en = clock_timestamp(), salida_registrada_por = :u where id = :l"
            ),
            {"l": e.lote, "u": e.actores["bodega"]},
        )
    tomadas: list[tuple[str, int]] = []

    def vigilar(nombre: str) -> None:
        real = getattr(storage, nombre)

        def _operacion(*args: Any) -> Any:
            tomadas.append((nombre, SessionLocal.kw["bind"].pool.checkedout()))
            return real(*args)

        monkeypatch.setattr(storage, nombre, _operacion)

    vigilar("subir")
    vigilar("existe")
    monkeypatch.setitem(
        client.app.dependency_overrides,  # type: ignore[attr-defined]
        principal_actual,
        lambda: principal(e.actores, "coordinador"),
    )
    url = f"/api/v1/devoluciones/lotes/{e.lote}"
    subida = client.post(f"{url}/acta-firmada", files={"archivo": ("acta", JPEG, "image/jpeg")})
    assert subida.status_code == 201, subida.text
    cuerpo = {
        **subida.json(),
        "recibio_nombre": "Quien Recibe Ficticio",
        "fecha_recibo": hoy(),
        "bultos": [str(e.envios[0].bultos[0])],
    }
    r = client.post(f"{url}/recibos", json=cuerpo, headers={"Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 201, r.text
    assert tomadas == [("subir", 0), ("existe", 0)]
    [bulto] = _filas(
        engine_admin, "select estado::text from app.bultos where id = :b", b=e.envios[0].bultos[0]
    )
    assert bulto.estado == "DEVUELTO_REMITENTE"  # la ruta confirmó


Escritura = Callable[[Session, Escena, str], Any]


def _abrir_lote(s: Session, e: Escena, clave: str) -> Any:
    p = principal(e.actores, "bodega")
    fijar_contexto(s, p)
    cuenta_id = s.execute(
        text("select cuenta_id from app.lotes_devolucion where id = :l"), {"l": e.lote}
    ).scalar_one()
    return lotes.abrir_lote(s, p, datos=AbrirLoteIn(cuenta_id=cuenta_id), clave=clave)


def _anular_lote(s: Session, e: Escena, clave: str) -> Any:
    return lotes.anular_lote(
        s, principal(e.actores, "bodega"), lote_id=e.lote, motivo="Se abrió por error", clave=clave
    )


def _quitar_bulto(s: Session, e: Escena, clave: str) -> Any:
    bulto = e.envios[0].bultos[0]
    return lecturas.quitar_del_lote(
        s, principal(e.actores, "bodega"), lote_id=e.lote, bulto_id=bulto, clave=clave
    )


def _decidir_devolver(s: Session, e: Escena, clave: str) -> Any:
    datos = DevolverIn(motivo_codigo="SOLICITADO_POR_CUENTA")
    return decisiones.decidir(
        s, principal(e.actores, "coordinador"), envio_id=e.envios[0].envio_id, datos=datos, clave=clave
    )


def _cancelar_decision(s: Session, e: Escena, clave: str) -> Any:
    p, envio = principal(e.actores, "coordinador"), e.envios[0].envio_id
    return decisiones.cancelar(s, p, envio_id=envio, motivo="Se va a entregar", clave=clave)


@pytest.mark.parametrize(
    "escribir", [_abrir_lote, _anular_lote, _quitar_bulto, _decidir_devolver, _cancelar_decision]
)
def test_un_reenvio_con_la_primera_peticion_en_curso_recibe_su_respuesta(
    engine_admin: Engine, escribir: Escritura
) -> None:
    """IN-01: la red se cortó y la consola reenvía con la misma clave antes de que la primera confirme."""
    leidos = 0 if escribir in (_abrir_lote, _decidir_devolver) else 1
    e = preparar(engine_admin, envios=1, leidos=leidos, por_devolver=escribir is not _decidir_devolver)
    if escribir is _abrir_lote:  # sin el lote abierto de la escena
        with SessionLocal() as s, s.begin():
            _anular_lote(s, e, str(uuid.uuid4()))
    clave = str(uuid.uuid4())
    empezo = threading.Event()

    def reenviar() -> Any:
        with SessionLocal() as s, s.begin():
            empezo.set()
            return escribir(s, e, clave)

    with ThreadPoolExecutor(max_workers=1) as hilo:
        with SessionLocal() as s, s.begin():
            primera = escribir(s, e, clave)
            segunda = hilo.submit(reenviar)
            empezo.wait(timeout=10)
            time.sleep(0.3)  # llega hasta el candado, que tiene la primera
            assert not segunda.done()
        assert segunda.result(timeout=10) == primera


def test_un_reenvio_que_llega_con_el_cierre_en_curso_recibe_la_misma_respuesta(engine_admin: Engine) -> None:
    for ventajas in SALIDAS:
        e = preparar(engine_admin, envios=2, leidos=2)
        clave = str(uuid.uuid4())
        assert correr(ventajas, _cerrar(e, clave=clave), _cerrar(e, clave=clave)) == ["CERRADO", "CERRADO"]
        assert _comprobar(engine_admin, e, cerrado=True) == {x.envio_id for x in e.envios}
