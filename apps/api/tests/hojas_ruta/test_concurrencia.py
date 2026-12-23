"""Dos asignaciones simultáneas del mismo bulto a hojas distintas (fase 3.1, Pitfall 8, T-3.1-39) y el regreso
del vehículo contra un lote de sincronización sobre la misma hoja (fase 3.4, D-12, Pitfall 3, T-3.4-38).

Molde de `tests/envios/test_concurrencia.py`: estas pruebas hacen COMMIT, porque solo así dos transacciones
compiten por el mismo candado. Los eventos son inmutables y lo sembrado queda en la base local (se limpia con
`supabase db reset`); para no chocar con otras pruebas, cada ejecución crea su cuenta, su envío y sus
repartidores, y las fichas de los repartidores quedan **inactivas** (las pruebas de liquidación cuentan los
repartidores activos; la ficha inactiva no impide asignar a su hoja). Las placas las elige `placa_libre`,
que salta las ya confirmadas.

Orden de candados hoja (share) → envío (update): la segunda asignación espera el `FOR UPDATE` del envío
(`lock_timeout` la convierte en error observable); tras el commit de la primera, re-lee el bulto y responde
YA_ASIGNADO. Nunca quedan dos ASIGNADO seguidos del mismo bulto.

Regreso contra sincronización (fase 3.4): el lote toma la hoja FOR SHARE y el regreso FOR UPDATE, así que se
serializan. La que espera corre en un hilo con `lock_timeout` largo; la prueba confirma la otra solo cuando ve
la espera (`pg_blocking_pids`), así el orden es determinista: (a) la ENTREGA del último bulto primero y el
regreso ve el bulto resuelto; (b) el regreso primero y la NOVEDAD tardía del FALTANTE ve la hoja CERRADA.
"""

import os
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core import db as core_db
from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.asignacion import asignar
from app.modules.hojas_ruta.cierre import confirmar_faltante, registrar_regreso
from app.modules.hojas_ruta.comun import hoja_sin_candado
from app.modules.hojas_ruta.esquemas import AsignacionIn
from app.modules.hojas_ruta.esquemas_cierre import FaltanteIn, RegresoIn
from app.modules.hojas_ruta.repartidor import hoja_de_hoy
from app.modules.sync.esquemas import ItemSyncIn
from app.modules.sync.servicio import _procesar
from app.modules.sync.tipos import ContextoLote, custodia_repartidor
from tests.entregas.conftest import REGLAS_ENTREGA, EntregaLista
from tests.entregas.conftest import asignar as asignar_evento
from tests.envios.conftest import Actores, registrar_salida_prueba
from tests.fabricas import crear_actor, crear_contrato, crear_cuenta, fijar_contexto
from tests.fabricas_bodega import crear_envio_bultos
from tests.fabricas_rutas import crear_hoja, crear_repartidor_con_usuario, vehiculo_apto
from tests.novedades.conftest import item_novedad
from tests.recepcion.conftest import crear_cuenta_relacion
from tests.sync.conftest import item

ESPERA = "300ms"
AHORA = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    e = create_engine(os.environ["DATABASE_URL"])  # rol lucg_api, sin BYPASSRLS
    yield e
    e.dispose()


def _sesion(engine: Engine, *, espera: bool = False) -> Session:
    """Sesión con transacción abierta y contexto interno coordinador; `espera` fija lock_timeout."""
    s = Session(engine)
    s.begin()
    fijar_contexto(s, "lucg", None, ["coordinador"])
    if espera:
        s.execute(text(f"set local lock_timeout = '{ESPERA}'"))
    return s


def _actores(s: Session) -> Actores:
    """Los roles de `ROLES_ACTOR` para las fábricas, con la ficha del repartidor inactiva."""
    actores = {rol: crear_actor(s, rol) for rol in ("bodega", "coordinador", "superadministrador")}
    return actores | {"repartidor": crear_actor(s, "repartidor", ficha_activa=False)}


def _hoja(s: Session) -> uuid.UUID:
    """Hoja de hoy de un repartidor nuevo con ficha inactiva (ver el docstring del módulo)."""
    r = crear_repartidor_con_usuario(s)
    vehiculo = vehiculo_apto(s, por_defecto=r.repartidor_id)
    hoja = crear_hoja(s, repartidor_id=r.repartidor_id, vehiculo_id=vehiculo)
    s.execute(text("update app.repartidores set activo = false where id = :r"), {"r": r.repartidor_id})
    return hoja


def _asignaciones(engine: Engine, bulto_id: uuid.UUID) -> list[str]:
    with _sesion(engine) as s:
        return list(
            s.execute(
                text(
                    "select tipo::text from app.eventos where bulto_id = :b"
                    " and tipo in ('ASIGNADO', 'DESASIGNADO') order by hora_servidor, id"
                ),
                {"b": bulto_id},
            ).scalars()
        )


def test_concurrencia_asignar_el_mismo_bulto_a_dos_hojas(engine: Engine) -> None:
    with _sesion(engine) as s:
        actores = _actores(s)
        cuenta = crear_cuenta_relacion(s, "DIRECTO")
        e = crear_envio_bultos(s, cuenta, n=1, estado=EstadoOperativo.DISPONIBLE_ASIGNACION, actores=actores)
        hoja_1, hoja_2 = _hoja(s), _hoja(s)
        s.commit()
    principal = Principal(user_id=str(actores["bodega"]), org_tipo="lucg", org_id=None, roles=["bodega"])
    datos = AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA)

    a = _sesion(engine)
    try:
        primero = asignar(a, principal, hoja_1, datos, str(uuid.uuid4()))
        # A tiene el envío bloqueado sin commit: B espera el FOR UPDATE hasta el lock_timeout.
        with _sesion(engine, espera=True) as b, pytest.raises(OperationalError, match="lock timeout"):
            asignar(b, principal, hoja_2, datos, str(uuid.uuid4()))
        a.commit()
    finally:
        a.close()
    assert primero.resultado == "ASIGNADO"

    with _sesion(engine, espera=True) as b, pytest.raises(ErrorDominio) as exc:
        asignar(b, principal, hoja_2, datos, str(uuid.uuid4()))
    assert (exc.value.codigo, exc.value.status) == ("YA_ASIGNADO", 409)
    assert exc.value.extra == {"hoja_ruta_id": str(hoja_1), "movible": True}
    assert _asignaciones(engine, e.bultos[0]) == ["ASIGNADO"]


# --- regreso contra sincronización (fase 3.4, D-12, Pitfall 3) --------------------------------------------

#: El que espera el candado: lo bastante largo para que la prueba confirme la otra transacción.
ESPERA_LARGA = "10s"
_DISPOSITIVO = "tel-prueba-regreso"


def _repartidor(usuario: uuid.UUID) -> Principal:
    return Principal(user_id=str(usuario), org_tipo="lucg", org_id=None, roles=["repartidor"])


def _en_ruta(engine: Engine) -> EntregaLista:
    """Confirmado: hoja de hoy EN_CURSO de un repartidor nuevo (ficha inactiva al final) con un envío de un
    bulto EN_RUTA en su poder, todo por los módulos (`registrar_evento`, custodia de la cola, salida)."""
    with _sesion(engine) as s:
        actores = _actores(s)
        r = crear_repartidor_con_usuario(s)
        vehiculo = vehiculo_apto(s, por_defecto=r.repartidor_id)
        hoja = crear_hoja(s, repartidor_id=r.repartidor_id, vehiculo_id=vehiculo)
        cuenta = crear_cuenta(s, tipo="DIRECTO")
        crear_contrato(s, cuenta, REGLAS_ENTREGA)
        e = crear_envio_bultos(s, cuenta, n=1, estado=EstadoOperativo.DISPONIBLE_ASIGNACION, actores=actores)
        asignar_evento(s, actores, hoja, e.envio_id, e.bultos)
        core_db.fijar_contexto(s, _repartidor(r.usuario_id))
        ctx = _contexto_lote(s, r.usuario_id)
        assert custodia_repartidor(s, ctx, item(e.bultos[0])).resultado == "aceptado"
        fijar_contexto(s, "lucg", None, ["coordinador"])
        registrar_salida_prueba(s, hoja)
        h = hoja_sin_candado(s, hoja)
        registrar_evento(
            s,
            EventoNuevo(
                id=uuid.uuid4(),
                envio_id=e.envio_id,
                bulto_id=e.bultos[0],
                tipo=TipoEvento.RUTA_INICIADA,
                actor_tipo=ActorTipo.USUARIO,
                actor_id=r.usuario_id,
                payload={"hoja_ruta_id": str(hoja), "vehiculo_id": str(h.vehiculo_id)},
            ),
        )
        s.execute(text("update app.repartidores set activo = false where id = :r"), {"r": r.repartidor_id})
        s.commit()
    return EntregaLista(cuenta, e.envio_id, list(e.bultos), hoja, r.usuario_id)


def _contexto_lote(s: Session, usuario: uuid.UUID) -> ContextoLote:
    """Como `registrar_lote`: la hoja de hoy del repartidor FOR SHARE (None si ya está CERRADA)."""
    return ContextoLote(
        actor=usuario,
        hoja=hoja_de_hoy(s, usuario, bloquear=True),
        dispositivo_id=_DISPOSITIVO,
        revocado_en=None,
        ahora=datetime.now(UTC),
        lote_id=uuid.uuid4(),
    )


def _lote(s: Session, lista: EntregaLista, i: ItemSyncIn) -> tuple[str, str | None]:
    """Un lote de un ítem en la sesión `s` (contexto del repartidor), sin confirmar."""
    core_db.fijar_contexto(s, _repartidor(lista.actor))
    out = _procesar(s, _contexto_lote(s, lista.actor), i)
    return out.resultado, out.motivo


def _entrega(lista: EntregaLista) -> ItemSyncIn:
    return ItemSyncIn(
        id=uuid.uuid4(),
        tipo="ENTREGA",
        hora_dispositivo=datetime.now(UTC),
        payload={
            "envio_id": str(lista.envio_id),
            "bultos": [str(b) for b in lista.bultos],
            "receptor": {
                "tipo": "DESTINATARIO",
                "nombre": "Ana Pérez",
                "documento_tipo": "CC",
                "documento": "123456",
            },
            "evidencias": [{"id": str(uuid.uuid4()), "clase": "FOTO", "sha256": "a" * 64, "bytes": 2048}],
            "ubicacion_falta": "SIN_PERMISO",
        },
    )


def _coordinador(engine: Engine) -> Principal:
    with _sesion(engine) as s:
        usuario = crear_actor(s, "coordinador")
        s.commit()
    return Principal(user_id=str(usuario), org_tipo="lucg", org_id=None, roles=["coordinador"])


def _regreso_datos() -> RegresoIn:
    return RegresoIn(km=None, hora_dispositivo=datetime.now(UTC))


def _en_hilo(
    engine: Engine, trabajo: Callable[[Session], Any]
) -> tuple[threading.Thread, dict[str, Any], int]:
    """Corre `trabajo` en otra sesión (lock_timeout largo) y confirma; devuelve el hilo, el resultado
    (`valor` o `error`) y el pid de su conexión para ver cuándo espera."""
    s = _sesion(engine)
    s.execute(text(f"set local lock_timeout = '{ESPERA_LARGA}'"))
    pid = int(s.execute(text("select pg_backend_pid()")).scalar_one())
    resultado: dict[str, Any] = {}

    def correr() -> None:
        try:
            resultado["valor"] = trabajo(s)
            s.commit()
        except BaseException as e:
            resultado["error"] = e
            s.rollback()
        finally:
            s.close()

    hilo = threading.Thread(target=correr)
    hilo.start()
    return hilo, resultado, pid


def _esperar_bloqueo(engine: Engine, pid: int) -> None:
    """Hasta que la conexión `pid` espere un candado (máximo ~5 s)."""
    with engine.connect() as c:
        for _ in range(100):
            if c.execute(text("select cardinality(pg_blocking_pids(:p)) > 0"), {"p": pid}).scalar_one():
                return
            c.rollback()
            time.sleep(0.05)
    raise AssertionError("la otra transacción no llegó a esperar el candado de la hoja")


def _estado_bulto(engine: Engine, bulto: uuid.UUID) -> str:
    with _sesion(engine) as s:
        estado: str = s.execute(
            text("select estado::text from app.bultos where id = :b"), {"b": bulto}
        ).scalar_one()
        return estado


def _estado_hoja(engine: Engine, hoja: uuid.UUID) -> str:
    with _sesion(engine) as s:
        estado: str = s.execute(
            text("select estado from app.hojas_ruta where id = :h"), {"h": hoja}
        ).scalar_one()
        return estado


def test_regreso_espera_entrega(engine: Engine) -> None:
    """(a) La ENTREGA del último bulto EN_RUTA retiene la hoja FOR SHARE; el regreso espera el FOR UPDATE y,
    al confirmarse la entrega, ve el bulto ENTREGADO y cierra."""
    lista = _en_ruta(engine)
    coordinador = _coordinador(engine)
    b = _sesion(engine)
    try:
        assert _lote(b, lista, _entrega(lista)) == ("aceptado", None)
        hilo, resultado, pid = _en_hilo(
            engine,
            lambda a: registrar_regreso(a, coordinador, lista.hoja_id, _regreso_datos(), str(uuid.uuid4())),
        )
        _esperar_bloqueo(engine, pid)
        b.commit()
    finally:
        b.close()
    hilo.join(timeout=15)
    assert "error" not in resultado, resultado.get("error")
    assert resultado["valor"].estado == "CERRADA"
    assert _estado_bulto(engine, lista.bultos[0]) == "ENTREGADO"
    assert _estado_hoja(engine, lista.hoja_id) == "CERRADA"


def test_entrega_tardia_tras_regreso(engine: Engine) -> None:
    """(b) El bulto ya es FALTANTE; el regreso toma la hoja FOR UPDATE y retiene; la NOVEDAD tardía de ese
    bulto espera y, al confirmarse el regreso, ve la hoja CERRADA: HOJA_CERRADA, no TRANSICION_INVALIDA."""
    lista = _en_ruta(engine)
    coordinador = _coordinador(engine)
    with _sesion(engine) as s:
        datos = FaltanteIn(bulto_id=lista.bultos[0], observacion="No volvió al cerrar la ruta")
        confirmar_faltante(s, coordinador, lista.hoja_id, datos, str(uuid.uuid4()))
        s.commit()
    tardia = item_novedad(lista)[0]
    a = _sesion(engine)
    try:
        assert registrar_regreso(
            a, coordinador, lista.hoja_id, _regreso_datos(), str(uuid.uuid4())
        ).estado == ("CERRADA")
        hilo, resultado, pid = _en_hilo(engine, lambda b: _lote(b, lista, tardia))
        _esperar_bloqueo(engine, pid)
        a.commit()
    finally:
        a.close()
    hilo.join(timeout=15)
    assert "error" not in resultado, resultado.get("error")
    assert resultado["valor"] == ("rechazado", "HOJA_CERRADA")
    assert _estado_bulto(engine, lista.bultos[0]) == "FALTANTE"
