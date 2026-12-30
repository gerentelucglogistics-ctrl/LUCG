"""Las carreras de los candados de las tarifas (fase 5.1; ADR-040 §8; T-5.1-42 y T-5.1-43).

Conexiones reales de `lucg_api` en hilos distintos sobre datos confirmados de verdad. Tarifas, precios,
historial y eventos son de solo agregar y se quedan: cada prueba usa cuentas y usuarios nuevos, que al
terminar, también con error, quedan INACTIVOS. Nunca se confirma una tarifa general y ninguna aserción depende
de que la base tenga una.

Los cruces se fuerzan por condición, nunca por tiempo: `pg_stat_activity` dice quién espera un bloqueo y el
exclusivo, que no hace cola, avisa cuando se queda sin obtenerlo (`intento`). Un interbloqueo sale como
`DeadlockDetected` y una espera que no debería existir, al vencer el `lock_timeout`.
"""

import threading
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import SessionLocal
from app.modules.bodega.esquemas import PesoIn
from app.modules.bodega.peso import corregir_peso
from app.modules.cuentas.contratos import crear_contrato as nuevo_contrato
from app.modules.cuentas.esquemas import ContratoIn, OperadorResponsable
from app.modules.dispositivos.dependencias import Telefono
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.reportes.confirmacion import confirmar_lista, obtener_lista
from app.modules.reportes.errores import ListaCambio, ListaOcupada
from app.modules.sync.esquemas import LoteSyncIn
from app.modules.sync.servicio import registrar_lote
from app.modules.sync.tipos import MANEJADORES
from app.modules.tarifas import asignacion, correccion, precios, vigencia
from app.modules.tarifas.errores import EfectoCambio, TarifasOcupadas
from app.modules.tarifas.esquemas import TarifaCuentaIn
from app.modules.tarifas.esquemas_asignacion import AlcanceCuentaIn
from app.modules.tarifas.esquemas_correccion import EfectoCorreccionIn
from tests.envios.conftest import (
    Actores,
    crear_actores,
    datos_envio,
    de_usuario,
    hoja_de,
    payload_rutas,
)
from tests.fabricas import (
    CONTEXTO_COORDINADOR,
    crear_contrato,
    crear_cuenta,
    crear_cuenta_imile,
    crear_tarifa_cuenta,
)
from tests.fabricas_bodega import APARTADO, crear_envio_bultos
from tests.recepcion.conftest import REGLAS_RELACION
from tests.reportes.test_facturables import _en, _llegada
from tests.sync.conftest import item
from tests.tarifas.test_precios import del_conector, guia_nueva

T, E = TipoEvento, EstadoOperativo
#: El «ahora» de confirmar: el mes en curso, donde caen los hechos de la prueba, ya terminó.
AHORA = _en(1, 2, anio=2041)
_PID = text("select pg_backend_pid()")
_ESPERA = text("select wait_event_type from pg_stat_activity where pid = :pid")
_CANDADOS = text("select locktype, mode, granted from pg_locks where pid = :pid")
_EN_COLA = text(
    "select exists (select 1 from pg_locks where pid = :pid and locktype = 'advisory' and not granted)"
)
_GENERALES = text("select count(*) from app.tarifas_cuenta where cuenta_id is null")


@dataclass(frozen=True)
class Caso:
    cuenta: uuid.UUID
    actores: Actores
    tarifa: uuid.UUID | None


NuevoCaso = Callable[..., Caso]


@pytest.fixture
def nuevo_caso(engine_admin: Engine) -> Iterator[NuevoCaso]:
    """`nuevo_caso(aliado=False, base=None, reglas=REGLAS_RELACION, **valores) -> Caso`, confirmado: cuenta
    con contrato, un usuario por rol interno y, con `base`, su tarifa desde hoy. Montos ficticios."""
    cuentas: list[uuid.UUID] = []
    usuarios: list[uuid.UUID] = []

    def _crear(
        *,
        aliado: bool = False,
        base: int | None = None,
        reglas: Mapping[str, Any] = REGLAS_RELACION,
        **valores: Any,
    ) -> Caso:
        with Session(engine_admin) as s:
            if aliado:
                cuenta = crear_cuenta_imile(s, "Carreras")
            else:
                cuenta = crear_cuenta(s, f"Carreras {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
                crear_contrato(s, cuenta, reglas)
            actores = crear_actores(s)
            tarifa = None
            if base is not None:
                tarifa = crear_tarifa_cuenta(s, cuenta, hoy_bogota(), {"base": base} | valores)
            cuentas.append(cuenta)
            usuarios.extend(actores.values())
            s.commit()
        return Caso(cuenta, actores, tarifa)

    with Session(engine_admin) as s:
        generales = s.execute(_GENERALES).scalar_one()
    try:
        yield _crear
    finally:
        with Session(engine_admin) as s:
            p = {"c": cuentas, "u": usuarios}
            # Los de `crear_tarifa_cuenta` no salen de `crear_actores`.
            p["u"] += s.execute(
                text("select creado_por from app.tarifas_cuenta where cuenta_id = any(:c)"), p
            ).scalars()
            s.execute(text("update app.cuentas set estado = 'INACTIVA' where id = any(:c)"), p)
            s.execute(text("update app.usuarios set estado = 'INACTIVO' where id = any(:u)"), p)
            s.execute(
                text(
                    "update app.vehiculos set activo = false where id in (select h.vehiculo_id"
                    " from app.hojas_ruta h join app.repartidores r on r.id = h.repartidor_id"
                    " where r.usuario_id = any(:u))"
                ),
                p,
            )
            s.execute(text("update app.repartidores set activo = false where usuario_id = any(:u)"), p)
            s.commit()
            activos = s.execute(
                text(
                    "select (select count(*) from app.cuentas where id = any(:c) and estado = 'ACTIVA')"
                    " + (select count(*) from app.usuarios where id = any(:u) and estado = 'ACTIVO')"
                ),
                p,
            ).scalar_one()
            assert activos == 0
            assert s.execute(_GENERALES).scalar_one() == generales


@pytest.fixture
def intento(monkeypatch: pytest.MonkeyPatch) -> threading.Event:
    """Se activa cuando alguien pide el exclusivo y no lo obtiene."""
    sin_obtener = threading.Event()

    def _dormir(segundos: float) -> None:
        sin_obtener.set()
        time.sleep(segundos)

    monkeypatch.setattr(precios, "time", SimpleNamespace(monotonic=time.monotonic, sleep=_dormir))
    return sin_obtener


# --- sesiones e hilos ---------------------------------------------------------------------------------


def _sesion() -> Session:
    s = SessionLocal()
    s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    s.execute(text("set local lock_timeout = '10s'"))
    return s


def _pid(s: Session) -> int:
    pid: int = s.execute(_PID).scalar_one()
    return pid


def _en_hilo[R](hilos: ThreadPoolExecutor, operacion: Callable[[Session], R]) -> tuple[Future[R], int]:
    """`operacion` en su propia transacción, que confirma al terminar; con su pid."""
    listo = threading.Event()
    pid: list[int] = []

    def correr() -> R:
        with _sesion() as s:
            pid.append(_pid(s))
            listo.set()
            salida = operacion(s)
            s.commit()
            return salida

    futuro = hilos.submit(correr)
    assert listo.wait(timeout=10)
    return futuro, pid[0]


def _esperar_bloqueo(engine: Engine, pid: int, otro: Callable[[], bool]) -> None:
    """Hasta que `pid` espere un bloqueo o `otro` diga que ya terminó."""
    limite = time.monotonic() + 10
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as con:
        while not otro() and con.execute(_ESPERA, {"pid": pid}).scalar_one_or_none() != "Lock":
            if time.monotonic() > limite:
                raise TimeoutError("la otra transacción no llegó a esperar")
            time.sleep(0.01)


def _hizo_cola(engine: Engine, pid: int, operacion: Future[None]) -> bool:
    """Si `pid` llegó a esperar un candado de tarifas antes de terminar `operacion`."""
    limite = time.monotonic() + 10
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as con:
        while not operacion.done():
            if con.execute(_EN_COLA, {"pid": pid}).scalar_one():
                return True
            if time.monotonic() > limite:
                raise TimeoutError("la operación no terminó ni hizo cola")
            time.sleep(0.01)
    return False


# --- operaciones --------------------------------------------------------------------------------------


def _envio(s: Session, caso: Caso) -> uuid.UUID:
    """ENVIO_CREADO de un solo evento, desde la consola."""
    nuevo = datos_envio(caso.cuenta, guia_nueva(), municipio_codigo=APARTADO)
    return registrar_evento(s, de_usuario(caso.actores, T.ENVIO_CREADO), envio_nuevo=nuevo).envio_id


def _envios(caso: Caso, n: int) -> list[uuid.UUID]:
    with _sesion() as s:
        envios = [_envio(s, caso) for _ in range(n)]
        s.commit()
    return envios


def _pesar(s: Session, caso: Caso, envio: uuid.UUID, kilos: str) -> None:
    principal = Principal(str(caso.actores["coordinador"]), "lucg", None, ["coordinador"])
    corregir_peso(s, principal, datos=PesoIn(envio_id=envio, peso=kilos), clave=str(uuid.uuid4()))


def _corregir(caso: Caso, base: int) -> Callable[[Session], None]:
    """La corrección de la tarifa del caso a `base`, con el efecto que se ve ahora."""
    assert caso.tarifa is not None
    tarifa = caso.tarifa
    valores = EfectoCorreccionIn.model_validate({"valores": {"base": base}, "excepciones": []})
    with _sesion() as s:
        huella = correccion.ver_efecto(s, tarifa, valores, hoy=hoy_bogota()).huella

    def _aplicar(s: Session) -> None:
        correccion.corregir(
            s,
            tarifa,
            valores,
            motivo="Valor mal digitado",
            huella_vista=huella,
            revision_vista=1,
            hoy=hoy_bogota(),
            actor_id=caso.actores["superadministrador"],
        )

    return _aplicar


def _alta(caso: Caso, base: int) -> Callable[[Session], uuid.UUID]:
    """La primera tarifa de la cuenta, desde hoy."""
    datos = TarifaCuentaIn.model_validate(
        {"vigente_desde": hoy_bogota(), "valores": {"base": base}, "excepciones": []}
    )

    def _crear(s: Session) -> uuid.UUID:
        actor = caso.actores["superadministrador"]
        return vigencia.crear(s, caso.cuenta, datos, hoy=hoy_bogota(), actor_id=actor)

    return _crear


def _mes_en_curso(s: Session) -> str:
    mes: str = s.execute(text("select to_char(now() at time zone 'America/Bogota', 'YYYY-MM')")).scalar_one()
    return mes


def _vista(caso: Caso) -> str:
    with _sesion() as s:
        return obtener_lista(s, caso.cuenta, _mes_en_curso(s), ahora=AHORA).huella


def _confirmar(s: Session, caso: Caso, vista: str) -> uuid.UUID:
    actor = caso.actores["coordinador"]
    return confirmar_lista(s, caso.cuenta, _mes_en_curso(s), huella_vista=vista, actor_id=actor, ahora=AHORA)


# --- lo que quedó guardado ----------------------------------------------------------------------------


def _precios(engine: Engine, caso: Caso) -> dict[uuid.UUID, dict[str, Any]]:
    """El precio de cada envío de la cuenta, después de comprobar que coincide con la última entrada de su
    historial y que, si no está cobrado, sale de la revisión actual de su tarifa."""
    consulta = text(
        "select p.envio_id, to_jsonb(p) as fila, (select h.despues from app.precios_envio_historial h"
        "   where h.envio_id = p.envio_id order by h.creado_en desc limit 1) as historial,"
        " p.valores_id is null or exists (select 1 from app.lista_facturable_envios l"
        "   where l.envio_id = p.envio_id and l.cobrado)"
        " or exists (select 1 from app.tarifas_cuenta t"
        "   join app.tarifa_revisiones r on r.tarifa_id = t.id and r.numero = t.revision_actual"
        "   join app.tarifa_valores v on v.revision_id = r.id"
        "   where t.id = p.tarifa_id and v.id = p.valores_id) as al_dia"
        " from app.precios_envio p where p.cuenta_id = :c"
    )
    with Session(engine) as s:
        filas = s.execute(consulta, {"c": caso.cuenta}).all()
    cobro = ("situacion_precio", "tarifa_id", "valores_id", "base", "devolucion", "total")
    for f in filas:
        if f.fila["situacion_precio"] == "PRECIO_AL_LLEGAR":
            assert f.historial is None
        else:
            assert {k: f.historial[k] for k in cobro} == {k: f.fila[k] for k in cobro}
        assert f.al_dia, "quedó un precio de una revisión anterior"
    return {f.envio_id: f.fila for f in filas}


def _totales(engine: Engine, caso: Caso) -> list[int | None]:
    return [p["total"] for p in _precios(engine, caso).values()]


def _uno(engine: Engine, consulta: str, **parametros: Any) -> Any:
    with Session(engine) as s:
        return s.execute(text(consulta), parametros).scalar_one()


def _renglones(engine: Engine, caso: Caso) -> dict[uuid.UUID, int | None]:
    with Session(engine) as s:
        filas = s.execute(
            text("select envio_id, valor from app.lista_facturable_envios where cuenta_id = :c"),
            {"c": caso.cuenta},
        ).all()
    return {f.envio_id: f.valor for f in filas}


def _revision(engine: Engine, caso: Caso) -> int:
    numero: int = _uno(engine, "select revision_actual from app.tarifas_cuenta where id = :t", t=caso.tarifa)
    return numero


# --- las siete carreras -------------------------------------------------------------------------------


def test_una_correccion_en_medio_de_dos_envios_en_orden_inverso_no_cierra_un_ciclo(
    nuevo_caso: NuevoCaso, engine_admin: Engine, intento: threading.Event
) -> None:
    """Uno va de A a B y el otro empieza por B. Con un exclusivo en cola, el segundo esperaría a la
    corrección, la corrección al primero y el primero al segundo (D-09)."""
    caso = nuevo_caso(base=10000)
    a, b = _envios(caso, 2)
    corregir = _corregir(caso, 12000)

    with ThreadPoolExecutor(max_workers=3) as hilos, _sesion() as uno, _sesion() as dos:
        _pesar(uno, caso, a, "2")
        corregida, pid_correccion = _en_hilo(hilos, corregir)
        _esperar_bloqueo(engine_admin, pid_correccion, intento.is_set)
        pid_uno, pid_dos = _pid(uno), _pid(dos)
        # PostgreSQL deshace ese ciclo reordenando la cola, sin error: se mira que `dos` no llegue a hacerla.
        tomado = hilos.submit(_pesar, dos, caso, b, "3")
        assert not _hizo_cola(engine_admin, pid_dos, tomado), "hizo cola detrás de la corrección"
        sigue = hilos.submit(_pesar, uno, caso, b, "4")
        _esperar_bloqueo(engine_admin, pid_uno, sigue.done)
        assert not sigue.done()
        tomado.result(timeout=10)
        dos.commit()
        sigue.result(timeout=10)
        uno.commit()
        error = corregida.exception(timeout=10)

    assert error is None or isinstance(error, TarifasOcupadas), error
    esperado = (1, 10000) if error else (2, 12000)
    assert (_revision(engine_admin, caso), *_totales(engine_admin, caso)) == (*esperado, esperado[1])
    pesos = "select array_agg(peso_kg order by peso_kg) from app.envios where cuenta_id = :c"
    assert _uno(engine_admin, pesos, c=caso.cuenta) == [2, 4]


def test_el_envio_que_espera_una_correccion_toma_la_revision_nueva(
    nuevo_caso: NuevoCaso, engine_admin: Engine
) -> None:
    caso = nuevo_caso(base=10000)
    corregir = _corregir(caso, 12000)

    with ThreadPoolExecutor(max_workers=1) as hilos, _sesion() as correccion_en_curso:
        corregir(correccion_en_curso)
        creado, pid = _en_hilo(hilos, lambda s: _envio(s, caso))
        _esperar_bloqueo(engine_admin, pid, creado.done)
        assert not creado.done()
        correccion_en_curso.commit()
        envio = creado.result(timeout=10)

    assert _precios(engine_admin, caso)[envio]["total"] == 12000
    revision = _uno(
        engine_admin,
        "select r.numero from app.precios_envio_historial h"
        " join app.tarifa_revisiones r on r.id = h.revision_id where h.envio_id = :e",
        e=envio,
    )
    assert revision == 2


def test_un_peso_que_cambia_mientras_se_confirma_queda_dentro_o_fuera(
    nuevo_caso: NuevoCaso, engine_admin: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-15, por los dos lados: primero el peso, la lista lleva el precio nuevo; primero confirmar, el precio
    ya está cobrado y no cambia."""

    def _entregado() -> tuple[Caso, uuid.UUID]:
        caso = nuevo_caso(base=10000, kilos_incluidos=1, kilo_adicional=1000)
        with _sesion() as s:
            envio, _ = _llegada(s, caso.cuenta)
            entrega = {"estado_destino": E.ENTREGADO.value, "motivo": "Prueba"}
            registrar_evento(s, de_usuario(caso.actores, T.CORRECCION, envio_id=envio, payload=entrega))
            s.commit()
        return caso, envio

    # El peso está sin confirmar cuando se calcula la lista y confirma mientras se reintenta.
    caso, envio = _entregado()
    vista = _vista(caso)
    with _sesion() as peso, _sesion() as s:
        _pesar(peso, caso, envio, "3")
        monkeypatch.setattr("app.modules.reportes.confirmacion._pausar", lambda _: peso.commit())
        with pytest.raises(ListaCambio):
            _confirmar(s, caso, vista)
    assert _renglones(engine_admin, caso) == {}
    with _sesion() as s:
        _confirmar(s, caso, _vista(caso))
        s.commit()
    assert _renglones(engine_admin, caso) == {envio: 12000}
    assert _precios(engine_admin, caso)[envio]["total"] == 12000

    # La confirmación tiene el envío: el peso la espera y encuentra el precio cobrado.
    caso, envio = _entregado()
    vista = _vista(caso)
    with ThreadPoolExecutor(max_workers=1) as hilos, _sesion() as confirmacion:
        _confirmar(confirmacion, caso, vista)
        pesado, pid = _en_hilo(hilos, lambda s: _pesar(s, caso, envio, "3"))
        _esperar_bloqueo(engine_admin, pid, pesado.done)
        assert not pesado.done()
        confirmacion.commit()
        pesado.result(timeout=10)
    assert _renglones(engine_admin, caso) == {envio: 10000}
    assert _precios(engine_admin, caso)[envio]["total"] == 10000
    assert _uno(engine_admin, "select peso_kg from app.envios where id = :e", e=envio) == 3


def test_un_lote_del_telefono_en_orden_inverso_nunca_se_cae_por_confirmar(
    nuevo_caso: NuevoCaso, engine_admin: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """El teléfono bloquea en su orden, no por id (ADR-040 §8). Se factura al asignar para que los envíos del
    lote estén en la lista."""

    def _asignados() -> tuple[Caso, list[uuid.UUID], Callable[[Session], list[str]]]:
        caso = nuevo_caso(base=10000, reglas=REGLAS_RELACION | {"evento_facturable": E.ASIGNADO.value})
        repartidor = caso.actores["repartidor"]
        with _sesion() as s:
            hoja = hoja_de(s, repartidor)
            creados = [
                crear_envio_bultos(s, caso.cuenta, n=1, estado=E.DISPONIBLE_ASIGNACION, actores=caso.actores)
                for _ in range(3)
            ]
            for e in creados:
                payload = payload_rutas(T.ASIGNADO, hoja)
                ev = de_usuario(caso.actores, T.ASIGNADO, envio_id=e.envio_id, payload=payload)
                registrar_evento(s, ev)
            s.commit()
        creados.sort(key=lambda e: e.envio_id, reverse=True)
        lote_id = uuid.uuid4()
        lote = LoteSyncIn(lote_id=lote_id, items=[item(e.bultos[0]) for e in creados])

        def _subir(s: Session) -> list[str]:
            principal = Principal(str(repartidor), "lucg", None, ["repartidor"])
            telefono = Telefono(uuid.uuid4(), repartidor, "tel-carreras", "ACTIVO", None)
            respuesta = registrar_lote(s, principal, telefono, str(lote_id), lote)
            return [i["resultado"] for i in respuesta["items"]]

        return caso, [e.envio_id for e in creados], _subir

    # El lote va por la mitad, con el envío de mayor id tomado.
    caso, envios, subir = _asignados()
    vista = _vista(caso)
    a_medias, seguir = threading.Event(), threading.Event()
    original = MANEJADORES[T.CUSTODIA_REPARTIDOR.value]

    def _con_pausa(*args: Any) -> Any:
        salida = original(*args)
        if not a_medias.is_set():
            a_medias.set()
            assert seguir.wait(timeout=10)
        return salida

    with monkeypatch.context() as m, ThreadPoolExecutor(max_workers=1) as hilos:
        m.setitem(MANEJADORES, T.CUSTODIA_REPARTIDOR.value, _con_pausa)
        subido, _ = _en_hilo(hilos, subir)
        assert a_medias.wait(timeout=10)
        try:
            with _sesion() as s, pytest.raises(ListaOcupada):
                _confirmar(s, caso, vista)
        finally:
            seguir.set()
        assert subido.result(timeout=10) == ["aceptado"] * 3
    assert _renglones(engine_admin, caso) == {}
    assert _totales(engine_admin, caso) == [10000] * 3

    # La confirmación ya tiene los tres: el lote la espera y termina.
    caso, envios, subir = _asignados()
    vista = _vista(caso)
    with ThreadPoolExecutor(max_workers=1) as hilos, _sesion() as confirmacion:
        _confirmar(confirmacion, caso, vista)
        subido, pid = _en_hilo(hilos, subir)
        _esperar_bloqueo(engine_admin, pid, subido.done)
        assert not subido.done()
        confirmacion.commit()
        assert subido.result(timeout=10) == ["aceptado"] * 3
    assert _renglones(engine_admin, caso) == dict.fromkeys(envios, 10000)
    assert _totales(engine_admin, caso) == [10000] * 3


def test_de_dos_asignaciones_en_lote_una_aplica_y_la_otra_recibe_409(
    nuevo_caso: NuevoCaso, engine_admin: Engine, intento: threading.Event
) -> None:
    """Los envíos son de un aliado que llegó ayer, antes de su primera tarifa: quedan sin precio (D-05)."""
    caso = nuevo_caso(aliado=True)
    ayer = datetime.now(UTC) - timedelta(days=1)
    with _sesion() as s:
        for _ in range(2):
            del_conector(s, caso.cuenta, guia_nueva(), T.IMILE_LLEGADA, ayer)
        s.commit()
    with Session(engine_admin) as s:
        tarifa = crear_tarifa_cuenta(s, caso.cuenta, hoy_bogota(), {"base": 9000})
        s.commit()
    assert _totales(engine_admin, caso) == [None, None]
    alcance = AlcanceCuentaIn(cuenta_id=caso.cuenta, aviso="SIN_TARIFA")
    with _sesion() as s:
        vista = asignacion.ver_efecto(s, alcance, tarifa, hoy=hoy_bogota()).huella

    def _asignar(s: Session) -> int:
        asignacion.excluir_de(s, alcance)
        return asignacion.asignar(
            s,
            alcance,
            tarifa,
            motivo="Primera tarifa de la cuenta",
            huella_vista=vista,
            hoy=hoy_bogota(),
            actor_id=caso.actores["coordinador"],
        ).envios

    with ThreadPoolExecutor(max_workers=1) as hilos, _sesion() as primera:
        assert _asignar(primera) == 2
        segunda, pid = _en_hilo(hilos, _asignar)
        _esperar_bloqueo(engine_admin, pid, intento.is_set)
        primera.commit()
        error = segunda.exception(timeout=10)

    assert isinstance(error, EfectoCambio | TarifasOcupadas), error
    assert error.status == 409
    assert _totales(engine_admin, caso) == [9000, 9000]
    asignadas = (
        "select count(*) from app.precios_envio_historial where cuenta_id = :c and causa = 'ASIGNACION'"
    )
    assert _uno(engine_admin, asignadas, c=caso.cuenta) == 2


def test_un_envio_que_llega_mientras_nace_la_primera_tarifa_termina_con_precio(
    nuevo_caso: NuevoCaso, engine_admin: Engine, intento: threading.Event
) -> None:
    """Un aliado nunca usa la general (D-05): el precio solo puede salir de la tarifa que nace."""

    def _llegar(caso: Caso) -> Callable[[Session], uuid.UUID]:
        return lambda s: del_conector(s, caso.cuenta, guia_nueva(), T.IMILE_LLEGADA).envio_id

    # La tarifa va adelante: el envío la espera y la encuentra.
    caso = nuevo_caso(aliado=True)
    with ThreadPoolExecutor(max_workers=1) as hilos, _sesion() as alta:
        _alta(caso, 9000)(alta)
        llegado, pid = _en_hilo(hilos, _llegar(caso))
        _esperar_bloqueo(engine_admin, pid, llegado.done)
        assert not llegado.done()
        alta.commit()
        envio = llegado.result(timeout=10)
    assert _precios(engine_admin, caso)[envio]["total"] == 9000

    # El envío va adelante, sin precio: el alta se lo da.
    caso = nuevo_caso(aliado=True)
    with ThreadPoolExecutor(max_workers=1) as hilos, _sesion() as llegada:
        envio = _llegar(caso)(llegada)
        creada, pid = _en_hilo(hilos, _alta(caso, 9000))
        _esperar_bloqueo(engine_admin, pid, intento.is_set)
        llegada.commit()
        creada.result(timeout=10)
    assert _precios(engine_admin, caso)[envio]["total"] == 9000


def test_crear_un_envio_dar_de_alta_la_tarifa_y_editar_el_contrato_no_se_interbloquean(
    nuevo_caso: NuevoCaso, engine_admin: Engine, intento: threading.Event
) -> None:
    """El contrato toma la cuenta `for update`; el alta la pide antes del exclusivo (ADR-040 §8, regla b)."""
    datos = ContratoIn(
        vigente_desde=hoy_bogota() + timedelta(days=1),
        modalidad_legal="SUBCONTRATISTA",
        operador_responsable=OperadorResponsable(razon_social="Operador de prueba", nit="900000000-1"),
    )

    def _contrato(caso: Caso) -> Callable[[Session], None]:
        def _editar(s: Session) -> None:
            actor = caso.actores["superadministrador"]
            nuevo_contrato(s, caso.cuenta, datos, hoy=hoy_bogota(), actor_id=actor)

        return _editar

    def _terminaron(engine: Engine, caso: Caso) -> None:
        assert len(_precios(engine, caso)) == 1
        contratos = "select count(*) from app.contratos where cuenta_id = :c"
        assert _uno(engine, contratos, c=caso.cuenta) == 2
        tarifas = "select count(*) from app.tarifas_cuenta where cuenta_id = :c"
        assert _uno(engine, tarifas, c=caso.cuenta) == 1

    # El envío va adelante: tiene la cuenta KEY SHARE y el compartido.
    caso = nuevo_caso()
    with ThreadPoolExecutor(max_workers=2) as hilos, _sesion() as creacion:
        _envio(creacion, caso)
        editado, pid_contrato = _en_hilo(hilos, _contrato(caso))
        _esperar_bloqueo(engine_admin, pid_contrato, editado.done)
        assert not editado.done()
        creada, pid_alta = _en_hilo(hilos, _alta(caso, 9000))
        _esperar_bloqueo(engine_admin, pid_alta, intento.is_set)
        creacion.commit()
        assert creada.exception(timeout=10) is None
        assert editado.exception(timeout=10) is None
    _terminaron(engine_admin, caso)

    # El contrato va adelante: el alta espera la fila sin tener el exclusivo.
    caso = nuevo_caso()
    with ThreadPoolExecutor(max_workers=2) as hilos, _sesion() as contrato:
        _contrato(caso)(contrato)
        creado, pid_envio = _en_hilo(hilos, lambda s: _envio(s, caso))
        _esperar_bloqueo(engine_admin, pid_envio, creado.done)
        creada, pid_alta = _en_hilo(hilos, _alta(caso, 9000))
        _esperar_bloqueo(engine_admin, pid_alta, creada.done)
        assert not creado.done() and not creada.done()
        with engine_admin.connect() as con:
            candados = con.execute(_CANDADOS, {"pid": pid_alta}).all()
        assert any(not c.granted for c in candados)
        assert [c for c in candados if c.locktype == "advisory"] == []
        contrato.commit()
        creado.result(timeout=10)
        creada.result(timeout=10)
    _terminaron(engine_admin, caso)
