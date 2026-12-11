"""Pitfall 4 (T-2.3-44): dos lecturas concurrentes de la misma referencia reciben bultos distintos.

Dos sesiones reales de `lucg_api` en hilos distintos sobre datos confirmados de verdad (cada sesión debe ver
la relación): cuentas y referencias únicas por ejecución, porque app.eventos no admite DELETE. Cada sesión
fija `lock_timeout` para que la prueba nunca se cuelgue.
"""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Connection, Engine, event, text
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.modules.recepcion import captura, lecturas
from app.modules.recepcion.esquemas import CapturaIn, LecturaOut
from tests.conftest import StorageFalso
from tests.fabricas import crear_contrato, crear_cuenta, crear_usuario
from tests.recepcion.conftest import REGLAS_RELACION, fila_csv, importar_relacion, principal


def test_dos_lecturas_concurrentes_de_la_misma_referencia_reciben_bultos_distintos(
    storage_falso: StorageFalso, engine_admin: Engine
) -> None:
    with Session(engine_admin) as s:
        cuenta = crear_cuenta(s, f"Cuenta concurrencia {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
        crear_contrato(s, cuenta, REGLAS_RELACION)
        coordinador = crear_usuario(s, ["coordinador"])
        operadores = [crear_usuario(s, ["bodega"]), crear_usuario(s, ["bodega"])]
        s.commit()
    referencia = f"CONC-{uuid.uuid4().hex[:10].upper()}"
    with SessionLocal() as s:
        rel = importar_relacion(s, coordinador, cuenta, fila_csv(referencia, 2))
    assert rel.estado == "ABIERTA"

    salida = threading.Barrier(2)

    def leer(operador: uuid.UUID) -> LecturaOut:
        with SessionLocal() as s, s.begin():
            s.execute(text("set local lock_timeout = '10s'"))
            salida.wait(timeout=10)
            return lecturas.recibir(
                s,
                principal=principal(operador),
                relacion_id=rel.id,
                codigo=referencia,
                danado=None,
                hora_dispositivo=datetime.now(UTC),
                clave=str(uuid.uuid4()),
            )

    with ThreadPoolExecutor(max_workers=2) as hilos:
        resultados = list(hilos.map(leer, operadores))

    assert [r.resultado for r in resultados] == ["RECIBIDO", "RECIBIDO"]
    assert {r.codigo_bulto for r in resultados} == {f"{referencia}#1", f"{referencia}#2"}
    with engine_admin.connect() as con:
        eventos = con.execute(
            text(
                "select count(*), count(distinct bulto_id) from app.eventos"
                " where cuenta_id = :c and tipo = 'RECEPCION_ESCANEO'"
            ),
            {"c": cuenta},
        ).one()
    assert tuple(eventos) == (2, 2)


def test_dos_lecturas_concurrentes_de_un_codigo_homonimo_reciben_cada_una_el_de_su_relacion(
    storage_falso: StorageFalso, engine_admin: Engine
) -> None:
    """D-03 y Pitfall 1: el mismo código en R1 y R2, leído a la vez en cada sesión; un evento por bulto."""
    with Session(engine_admin) as s:
        cuenta = crear_cuenta(s, f"Cuenta homonimos {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
        crear_contrato(s, cuenta, REGLAS_RELACION)
        coordinador = crear_usuario(s, ["coordinador"])
        operadores = [crear_usuario(s, ["bodega"]), crear_usuario(s, ["bodega"])]
        s.commit()
    codigo = f"CAJA-{uuid.uuid4().hex[:10].upper()}"
    with SessionLocal() as s:
        r1 = importar_relacion(s, coordinador, cuenta, fila_csv(f"{codigo}-A", 1, codigo))
    with SessionLocal() as s:
        r2 = importar_relacion(s, coordinador, cuenta, fila_csv(f"{codigo}-B", 1, codigo))
    assert (r1.estado, r2.estado) == ("ABIERTA", "ABIERTA")

    salida = threading.Barrier(2)

    def leer(par: tuple[uuid.UUID, uuid.UUID]) -> LecturaOut:
        operador, relacion_id = par
        with SessionLocal() as s, s.begin():
            s.execute(text("set local lock_timeout = '10s'"))
            salida.wait(timeout=10)
            return lecturas.recibir(
                s,
                principal=principal(operador),
                relacion_id=relacion_id,
                codigo=codigo,
                danado=None,
                hora_dispositivo=datetime.now(UTC),
                clave=str(uuid.uuid4()),
            )

    with ThreadPoolExecutor(max_workers=2) as hilos:
        resultados = list(hilos.map(leer, zip(operadores, (r1.id, r2.id), strict=True)))

    assert [(r.resultado, r.relacion_id) for r in resultados] == [("RECIBIDO", r1.id), ("RECIBIDO", r2.id)]
    with engine_admin.connect() as con:
        bultos = con.execute(
            text(
                "select rb.relacion_id, rb.bulto_id, count(e.id) from app.relacion_bultos rb"
                " left join app.eventos e on e.bulto_id = rb.bulto_id and e.tipo = 'RECEPCION_ESCANEO'"
                " where rb.cuenta_id = :c group by rb.relacion_id, rb.bulto_id"
            ),
            {"c": cuenta},
        ).all()
    assert {(f[0], f[1], f[2]) for f in bultos} == {(r.relacion_id, r.bulto_id, 1) for r in resultados}


def test_dos_lecturas_concurrentes_del_unico_homonimo_de_otra_relacion_reciben_una_vez(
    storage_falso: StorageFalso, engine_admin: Engine
) -> None:
    """IN-06: R0 no tiene el código y R1 tiene el único por recibir; dos lecturas a la vez desde R0.

    Las dos eligen sin candado el mismo bulto de R1; el candado de las relaciones y la relectura del bulto
    con el envío bloqueado hacen que solo una lo reciba (RECIBIDO_OTRA_RELACION) y la otra dé YA_RECIBIDO.
    """
    with Session(engine_admin) as s:
        cuenta = crear_cuenta(s, f"Cuenta homonimo unico {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
        crear_contrato(s, cuenta, REGLAS_RELACION)
        coordinador = crear_usuario(s, ["coordinador"])
        operadores = [crear_usuario(s, ["bodega"]), crear_usuario(s, ["bodega"])]
        s.commit()
    codigo = f"CAJA-{uuid.uuid4().hex[:10].upper()}"
    with SessionLocal() as s:
        r0 = importar_relacion(s, coordinador, cuenta, fila_csv(f"{codigo}-0", 1))
    with SessionLocal() as s:
        r1 = importar_relacion(s, coordinador, cuenta, fila_csv(f"{codigo}-1", 1, codigo))
    assert (r0.estado, r1.estado) == ("ABIERTA", "ABIERTA")

    salida = threading.Barrier(2)

    def leer(operador: uuid.UUID) -> LecturaOut:
        with SessionLocal() as s, s.begin():
            s.execute(text("set local lock_timeout = '10s'"))
            salida.wait(timeout=10)
            return lecturas.recibir(
                s,
                principal=principal(operador),
                relacion_id=r0.id,
                codigo=codigo,
                danado=None,
                hora_dispositivo=datetime.now(UTC),
                clave=str(uuid.uuid4()),
            )

    with ThreadPoolExecutor(max_workers=2) as hilos:
        resultados = list(hilos.map(leer, operadores))

    assert sorted(r.resultado for r in resultados) == ["RECIBIDO_OTRA_RELACION", "YA_RECIBIDO"]
    assert all(r.relacion_id == r1.id for r in resultados)
    with engine_admin.connect() as con:
        eventos = con.execute(
            text(
                "select count(*), count(distinct bulto_id) from app.eventos"
                " where cuenta_id = :c and tipo = 'RECEPCION_ESCANEO'"
            ),
            {"c": cuenta},
        ).one()
        estado_r1 = con.execute(
            text("select estado from app.relaciones where id = :r"), {"r": r1.id}
        ).scalar_one()
    assert tuple(eventos) == (1, 1)
    assert estado_r1 == "EN_RECEPCION"


def test_capturar_mientras_se_cierra_la_relacion_de_captura_crea_otra(engine_admin: Engine) -> None:
    """ME-02: el insert no inserta (la relación de captura sigue abierta) y, antes del `select … for update`,
    otra transacción la deja CERRADA y confirma (acta sin faltantes o `cerrar_relacion`). Antes daba 500
    (`NoResultFound`); ahora la captura entra en una relación de captura nueva.
    """
    with Session(engine_admin) as s:
        cuenta = crear_cuenta(s, f"Cuenta captura {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
        crear_contrato(s, cuenta, REGLAS_RELACION)
        coordinador = crear_usuario(s, ["coordinador"])
        s.commit()
    datos = CapturaIn.model_validate(
        {
            "cuenta_id": cuenta,
            "caja_aqui": True,
            "bultos": 1,
            "destinatario": "Destinatario Prueba",
            "telefono": "3000000000",
            "direccion": "Calle 1",
            "municipio": "Apartadó",
            "hora_dispositivo": datetime.now(UTC),
        }
    )
    with SessionLocal() as s, s.begin():
        primera = captura.capturar(
            s,
            principal=principal(coordinador, "coordinador"),
            datos=datos,
            ahora=datetime.now(UTC),
            clave=str(uuid.uuid4()),
        )

    cerrada = False

    def cerrar_antes_del_candado(conn: Connection, cursor: Any, statement: str, *args: Any) -> None:
        nonlocal cerrada
        if not cerrada and "origen = 'CAPTURA'" in statement and "for update" in statement:
            cerrada = True
            with engine_admin.begin() as otra:
                otra.execute(
                    text("update app.relaciones set estado = 'CERRADA' where id = :r"),
                    {"r": primera.relacion_id},
                )

    with SessionLocal() as s, s.begin():
        s.execute(text("set local lock_timeout = '10s'"))
        event.listen(s.connection(), "before_cursor_execute", cerrar_antes_del_candado)
        segunda = captura.capturar(
            s,
            principal=principal(coordinador, "coordinador"),
            datos=datos,
            ahora=datetime.now(UTC),
            clave=str(uuid.uuid4()),
        )

    assert cerrada
    assert segunda.relacion_id != primera.relacion_id
    with engine_admin.connect() as con:
        estados = dict(
            con.execute(
                text("select id, estado from app.relaciones where cuenta_id = :c and origen = 'CAPTURA'"),
                {"c": cuenta},
            ).all()
        )
    assert estados == {primera.relacion_id: "CERRADA", segunda.relacion_id: "EN_RECEPCION"}
