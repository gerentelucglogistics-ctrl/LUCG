"""Cierre del conteo: contenido congelado con huella, idempotencia, integridad y concurrencia (fase 2.5;
D-08, D-10, D-13; T-2.5-42, T-2.5-43).

Servicio directo con los usuarios reales de bodega y coordinador sobre la bodega principal. La prueba de
concurrencia usa dos sesiones reales de `lucg_api` en hilos, sobre una bodega propia confirmada de verdad, y
borra su conteo al final (como `postgres`, saltando los triggers con `session_replication_role`).
"""

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import SessionLocal
from app.core.errors import ErrorDominio
from app.modules.bodega.bloqueos import retener
from app.modules.bodega.clasificacion import clasificar
from app.modules.bodega.esquemas import ClasificacionIn, RetencionIn
from app.modules.envios.estados import EstadoOperativo
from app.modules.inventario import conteos
from app.modules.inventario.conteos import abrir_conteo, anular_conteo, cerrar_conteo, detalle_conteo
from app.modules.inventario.esquemas import AbrirConteoIn
from app.modules.inventario.lecturas import leer_en_conteo
from app.modules.recepcion.contenido import huella
from tests.envios.conftest import Actores
from tests.fabricas import crear_bodega, crear_usuario
from tests.fabricas_bodega import crear_envio_bultos
from tests.inventario.conftest import BODEGA_PRINCIPAL, error_dominio, foto_operativa

E = EstadoOperativo
HORA = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)


def _clave() -> str:
    return str(uuid.uuid4())


def _abrir(s: Session, p: Principal) -> uuid.UUID:
    return abrir_conteo(s, p, datos=AbrirConteoIn(bodega_id=BODEGA_PRINCIPAL), clave=_clave()).id


def _leer(s: Session, p: Principal, conteo_id: uuid.UUID, codigo: str) -> None:
    leer_en_conteo(s, p, conteo_id=conteo_id, codigo=codigo, hora_dispositivo=HORA, clave=_clave())


def _auditoria(s: Session, conteo_id: uuid.UUID) -> list[tuple[str, Any]]:
    filas = s.execute(
        text(
            "select accion, valor_nuevo from app.auditoria"
            " where objeto = 'conteo_inventario' and objeto_id = :c order by id"
        ),
        {"c": conteo_id},
    ).all()
    return [(f.accion, f.valor_nuevo) for f in filas]


def _grupo(contenido: dict[str, Any], bulto: uuid.UUID) -> str | None:
    return next((r["grupo"] for r in contenido["renglones"] if r["bulto_id"] == str(bulto)), None)


# --- cerrar ---------------------------------------------------------------------------------------------


def test_cerrar_congela_contenido_con_huella_audita_y_sin_eventos(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    coordinador: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, n=2, actores=actores)
    conteo = _abrir(s, bodega)
    _leer(s, bodega, conteo, e.codigos[0])
    antes = foto_operativa(s)

    detalle = cerrar_conteo(s, coordinador, conteo_id=conteo, clave=_clave())
    assert detalle.estado == "CERRADO" and detalle.cerrado_en is not None and detalle.contenido is not None
    assert _grupo(detalle.contenido, e.bultos[0]) == "PRESENTE"
    assert _grupo(detalle.contenido, e.bultos[1]) == "NO_ENCONTRADO"
    fila = s.execute(
        text("select contenido, huella, cerrado_por from app.conteos_inventario where id = :c"), {"c": conteo}
    ).one()
    assert fila.contenido == detalle.contenido and fila.huella == huella(fila.contenido)
    assert fila.cerrado_por == actores["coordinador"]
    accion, despues = _auditoria(s, conteo)[-1]
    assert accion == "CONTEO_CERRADO"
    assert despues == {"huella": fila.huella, "totales": detalle.contenido["totales"]}
    assert foto_operativa(s) == antes


def test_cerrar_misma_clave_misma_respuesta_otra_clave_409(
    sesion_lucg: Session, bodega: Principal, coordinador: Principal
) -> None:
    s = sesion_lucg
    conteo = _abrir(s, bodega)
    a = cerrar_conteo(s, coordinador, conteo_id=conteo, clave="cierre-1")
    b = cerrar_conteo(s, coordinador, conteo_id=conteo, clave="cierre-1")
    assert a == b
    with error_dominio("CONTEO_CERRADO", 409):
        cerrar_conteo(s, coordinador, conteo_id=conteo, clave="cierre-2")
    assert [a for a, _ in _auditoria(s, conteo)].count("CONTEO_CERRADO") == 1


def test_cerrar_anulado_409_e_inexistente_404(
    sesion_lucg: Session, bodega: Principal, coordinador: Principal
) -> None:
    s = sesion_lucg
    conteo = _abrir(s, bodega)
    anular_conteo(s, coordinador, conteo_id=conteo, motivo="Se abrió por error", clave=_clave())
    with error_dominio("CONTEO_CERRADO", 409):
        cerrar_conteo(s, coordinador, conteo_id=conteo, clave=_clave())
    with error_dominio("CONTEO_NO_ENCONTRADO", 404):
        cerrar_conteo(s, coordinador, conteo_id=uuid.uuid4(), clave=_clave())


def test_detalle_abierto_sin_contenido(sesion_lucg: Session, bodega: Principal) -> None:
    conteo = _abrir(sesion_lucg, bodega)
    assert detalle_conteo(sesion_lucg, conteo).contenido is None


def test_huella_alterada_da_integridad_conteo(
    sesion_lucg: Session, bodega: Principal, coordinador: Principal, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Alguien con `postgres` cambia el contenido saltando el trigger: leer lo detecta y avisa sin valores."""
    s = sesion_lucg
    avisos: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(conteos.sentry_sdk, "capture_message", lambda m, **kw: avisos.append((m, kw)))
    conteo = _abrir(s, bodega)
    cerrar_conteo(s, coordinador, conteo_id=conteo, clave=_clave())
    assert detalle_conteo(s, conteo).estado == "CERRADO"

    s.execute(text("reset role"))
    try:
        s.execute(text("set local session_replication_role = replica"))
        s.execute(
            text(
                "update app.conteos_inventario"
                " set contenido = jsonb_set(contenido, '{totales,NO_ENCONTRADO}', '999') where id = :c"
            ),
            {"c": conteo},
        )
        s.execute(text("set local session_replication_role = origin"))
    finally:
        s.execute(text("set local role lucg_api"))
    with error_dominio("INTEGRIDAD_CONTEO", 500):
        detalle_conteo(s, conteo)
    assert avisos == [
        ("inventario: huella de conteo no coincide", {"level": "error", "tags": {"conteo_id": str(conteo)}})
    ]


# --- NO_UBICADO desde el reporte (D-10) -----------------------------------------------------------------


def _retener_no_ubicado(s: Session, p: Principal, bulto: uuid.UUID, conteo: uuid.UUID) -> int:
    datos = RetencionIn.model_validate(
        {"bulto_id": bulto, "conteo_id": conteo, "motivo": "NO_UBICADO", "hora_dispositivo": HORA}
    )
    return retener(s, p, datos=datos, clave=_clave()).retenidos


def test_no_ubicado_desde_conteo_cerrado_retiene_el_no_encontrado(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    coordinador: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, n=2, estado=E.DISPONIBLE_ASIGNACION, actores=actores)
    conteo = _abrir(s, bodega)
    _leer(s, bodega, conteo, e.codigos[0])
    contenido = cerrar_conteo(s, coordinador, conteo_id=conteo, clave=_clave()).contenido
    assert contenido is not None and _grupo(contenido, e.bultos[1]) == "NO_ENCONTRADO"
    assert _retener_no_ubicado(s, bodega, e.bultos[1], conteo) == 1
    estado = s.execute(text("select estado::text from app.bultos where id = :b"), {"b": e.bultos[1]})
    assert estado.scalar_one() == "BLOQUEADO_BODEGA"


def test_no_ubicado_de_un_presente_409(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    coordinador: Principal,
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, n=1, estado=E.DISPONIBLE_ASIGNACION, actores=actores)
    conteo = _abrir(s, bodega)
    _leer(s, bodega, conteo, e.codigos[0])
    cerrar_conteo(s, coordinador, conteo_id=conteo, clave=_clave())
    with error_dominio("NO_UBICADO_INVALIDO", 409):
        _retener_no_ubicado(s, bodega, e.bultos[0], conteo)


def test_detalle_trae_la_situacion_actual_de_los_no_encontrados(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    zona_activa: uuid.UUID,
    bodega: Principal,
    coordinador: Principal,
) -> None:
    """ME-02: el reporte congelado no cambia, pero el detalle dice qué no encontrado se puede retener hoy: el
    retenido ya no, y el que tuvo un movimiento después del cierre (se escaneó al clasificarlo) tampoco."""
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, n=3, actores=actores)
    datos = AbrirConteoIn(bodega_id=BODEGA_PRINCIPAL, filtro_cuenta_id=cuenta_directo)
    conteo = abrir_conteo(s, bodega, datos=datos, clave=_clave()).id
    cerrado = cerrar_conteo(s, coordinador, conteo_id=conteo, clave=_clave())
    assert cerrado.contenido is not None
    assert {_grupo(cerrado.contenido, b) for b in e.bultos} == {"NO_ENCONTRADO"}
    assert _retener_no_ubicado(s, bodega, e.bultos[1], conteo) == 1
    clasificar(
        s,
        bodega,
        datos=ClasificacionIn(bulto_id=e.bultos[2], zona_id=zona_activa, hora_dispositivo=HORA),
        clave=_clave(),
    )

    actuales = {a.bulto_id: a for a in detalle_conteo(s, conteo).no_encontrados_actuales}
    assert set(actuales) == set(e.bultos)
    assert (actuales[e.bultos[0]].estado, actuales[e.bultos[0]].retenible) == (E.RECIBIDO_BODEGA, True)
    assert actuales[e.bultos[0]].movimiento_posterior is False
    assert (actuales[e.bultos[1]].estado, actuales[e.bultos[1]].retenible) == (E.BLOQUEADO_BODEGA, False)
    assert actuales[e.bultos[1]].movimiento_posterior is False
    assert (actuales[e.bultos[2]].estado, actuales[e.bultos[2]].retenible) == (E.DISPONIBLE_ASIGNACION, False)
    assert actuales[e.bultos[2]].movimiento_posterior is True


# --- concurrencia (T-2.5-43) ----------------------------------------------------------------------------

_ESPERANDO_FOR_SHARE = text(
    "select count(*) from pg_stat_activity where wait_event_type = 'Lock' and query ilike '%for share%'"
)


def _borrar_conteos(engine_admin: Engine, bodega_id: uuid.UUID) -> None:
    with engine_admin.begin() as con:
        con.execute(text("set local session_replication_role = replica"))
        ids = {"b": bodega_id}
        con.execute(
            text(
                "delete from app.conteo_lecturas where conteo_id in"
                " (select id from app.conteos_inventario where bodega_id = :b)"
            ),
            ids,
        )
        con.execute(text("delete from app.conteos_inventario where bodega_id = :b"), ids)


def test_concurrencia_lectura_que_espera_al_cierre_da_409(engine_admin: Engine) -> None:
    """La lectura espera el FOR SHARE mientras el cierre tiene el FOR UPDATE y, al confirmarse el cierre,
    termina en 409 CONTEO_CERRADO: ninguna lectura entra después del cálculo del reporte."""
    with Session(engine_admin) as s:
        bodega_id = crear_bodega(s, codigo=f"CONC_{uuid.uuid4().hex[:8].upper()}")
        coordinador = Principal(
            user_id=str(crear_usuario(s, ["coordinador"])),
            org_tipo="lucg",
            org_id=None,
            roles=["coordinador"],
        )
        operador = Principal(
            user_id=str(crear_usuario(s, ["bodega"])), org_tipo="lucg", org_id=None, roles=["bodega"]
        )
        s.commit()
    try:
        with SessionLocal() as s, s.begin():
            datos = AbrirConteoIn(bodega_id=bodega_id)
            conteo = abrir_conteo(s, coordinador, datos=datos, clave=_clave()).id
        cerrado = threading.Event()

        def cerrar() -> tuple[str, bool]:
            with SessionLocal() as s, s.begin():
                s.execute(text("set local lock_timeout = '10s'"))
                estado = cerrar_conteo(s, coordinador, conteo_id=conteo, clave=_clave()).estado
                cerrado.set()
                # Confirma cuando la lectura ya espera el candado (o tras 5 s). Cada consulta en su propia
                # transacción: pg_stat_activity se congela dentro de una.
                with SessionLocal() as observador:
                    esperando = 0
                    for _ in range(50):
                        esperando = observador.execute(_ESPERANDO_FOR_SHARE).scalar_one()
                        observador.rollback()
                        if esperando:
                            break
                        time.sleep(0.1)
                return estado, esperando > 0

        def leer() -> str:
            assert cerrado.wait(timeout=10)
            with SessionLocal() as s, s.begin():
                s.execute(text("set local lock_timeout = '10s'"))
                try:
                    _leer(s, operador, conteo, "CUALQUIERA")
                except ErrorDominio as e:
                    return e.codigo
                return "LEIDO"

        with ThreadPoolExecutor(max_workers=2) as hilos:
            cierre, lectura = hilos.submit(cerrar), hilos.submit(leer)
            assert cierre.result(timeout=30) == ("CERRADO", True)  # la lectura sí esperó el candado
            assert lectura.result(timeout=30) == "CONTEO_CERRADO"
        with engine_admin.connect() as con:
            n = con.execute(
                text("select count(*) from app.conteo_lecturas where conteo_id = :c"), {"c": conteo}
            )
            assert n.scalar_one() == 0
    finally:
        _borrar_conteos(engine_admin, bodega_id)
