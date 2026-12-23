"""Lecturas tipadas de entregas IMILE para otros módulos (ADR-006; R25, D-11 de 1.3).

Las pruebas de solo lectura usan las cuentas del módulo `cuenta_todo` y `cuenta_dos` (importadas una vez);
cada prueba corre en un savepoint que se revierte.
"""

import json
import uuid
from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.modules.envios.consulta import (
    ES_ENTREGA_DE_CONFLICTO_SQL,
    MarcaEventos,
    cuentas_con_entregas_imile,
    dias_de_entrega,
    dias_imile_desde,
    entregas_imile_del_dia,
    entregas_para_cargos,
    entregas_por_da,
    entregas_por_dia,
    guias_aliado,
    marca_de,
    marcas_por_dia,
    sin_prueba,
)
from app.modules.envios.derivacion import es_entrega_de_conflicto
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from tests.conectores.imile.conftest import importar_bytes, importar_fixture, libro_de, valores_fila
from tests.envios.conftest import EventoSembrado, sembrar_envio
from tests.fabricas import crear_cuenta, fijar_contexto

DIA = date(2026, 11, 4)
FORMATO = "%Y-%m-%d %H:%M:%S"


@pytest.fixture
def sesion_lucg(sesion_compartida: Session) -> Session:
    """Savepoint sobre la transacción del módulo, donde viven `cuenta_todo` y `cuenta_dos`."""
    return sesion_compartida


def _contexto(s: Session) -> None:
    fijar_contexto(s, "lucg", None, ["coordinador"])


def _eventos_entrega(s: Session, cuenta: uuid.UUID) -> int:
    _contexto(s)
    sql = "select count(*) from app.eventos where cuenta_id = :c and tipo = 'IMILE_ENTREGA'"
    return int(s.execute(text(sql), {"c": cuenta}).scalar_one())


def test_entregas_del_dia_con_llegada(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    _contexto(sesion_lucg)
    entregas = entregas_imile_del_dia(sesion_lucg, cuenta_dos, DIA)
    assert len(entregas) == 13
    assert all(e.hora.utcoffset() is not None for e in entregas)
    assert all(e.hora.astimezone(BOGOTA).date() == DIA for e in entregas)
    assert all(e.municipio_llegada is not None for e in entregas)
    assert all("_servidor" not in e.payload for e in entregas)
    assert entregas == sorted(entregas, key=lambda e: (e.hora, e.evento_id))
    assert entregas_imile_del_dia(sesion_lucg, cuenta_dos, date(2026, 11, 3)) == []


def test_entregas_del_dia_usa_el_dia_de_bogota(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    fila = valores_fila("entregas_dia.xlsx")
    fila["Delivered time"] = "2026-11-04 23:30:00"  # 04:30 UTC del 5 de noviembre
    importar_bytes(sesion_lucg, cuenta_imile, libro_de("entregas_dia.xlsx", [fila]))
    _contexto(sesion_lucg)
    (entrega,) = entregas_imile_del_dia(sesion_lucg, cuenta_imile, DIA)
    assert entrega.hora.astimezone(BOGOTA) == datetime(2026, 11, 4, 23, 30, tzinfo=BOGOTA)
    assert entregas_imile_del_dia(sesion_lucg, cuenta_imile, date(2026, 11, 5)) == []
    assert entregas_por_dia(sesion_lucg, cuenta_imile) == {DIA: 1}


def test_conflicto_no_aparece_ni_se_cuenta(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    fila = valores_fila("entregas_dia.xlsx")
    hora = datetime.strptime(fila["Delivered time"], FORMATO) + timedelta(minutes=1)
    fila["Delivered time"] = hora.strftime(FORMATO)
    imp = importar_bytes(sesion_lucg, cuenta_dos, libro_de("entregas_dia.xlsx", [fila]))
    assert imp.conteos.conflictos == 1
    assert _eventos_entrega(sesion_lucg, cuenta_dos) == 14  # el conflicto sí es un evento
    assert len(entregas_imile_del_dia(sesion_lucg, cuenta_dos, DIA)) == 13
    assert entregas_por_dia(sesion_lucg, cuenta_dos) == {DIA: 13}


def test_sin_llegada_municipio_null(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    importar_fixture(sesion_lucg, cuenta_imile, "entregas_mes.xlsx")
    _contexto(sesion_lucg)
    dias = entregas_por_dia(sesion_lucg, cuenta_imile)
    entregas = [e for d in dias for e in entregas_imile_del_dia(sesion_lucg, cuenta_imile, d)]
    assert entregas
    assert all(e.municipio_llegada is None for e in entregas)


def test_dias_de_entrega(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    _contexto(sesion_lucg)
    envios = [e.envio_id for e in entregas_imile_del_dia(sesion_lucg, cuenta_dos, DIA)]
    assert dias_de_entrega(sesion_lucg, envios) == [DIA]
    assert dias_de_entrega(sesion_lucg, []) == []
    assert dias_de_entrega(sesion_lucg, [uuid.uuid4()]) == []


def test_entregas_por_dia_suma_y_rango(sesion_lucg: Session, cuenta_todo: uuid.UUID) -> None:
    total = _eventos_entrega(sesion_lucg, cuenta_todo)
    por_dia = entregas_por_dia(sesion_lucg, cuenta_todo)
    assert sum(por_dia.values()) == total
    assert list(por_dia) == sorted(por_dia)
    dias = list(por_dia)
    desde, hasta = dias[1], dias[-2]
    acotado = entregas_por_dia(sesion_lucg, cuenta_todo, desde=desde, hasta=hasta)
    assert acotado == {d: n for d, n in por_dia.items() if desde <= d <= hasta}
    assert entregas_por_dia(sesion_lucg, cuenta_todo, desde=dias[-1]) == {dias[-1]: por_dia[dias[-1]]}
    assert entregas_por_dia(sesion_lucg, cuenta_todo, hasta=dias[0]) == {dias[0]: por_dia[dias[0]]}


def test_cuentas_y_guias(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    _contexto(sesion_lucg)
    entregas = entregas_imile_del_dia(sesion_lucg, cuenta_dos, DIA)
    guias = guias_aliado(sesion_lucg, [e.envio_id for e in entregas])
    assert guias == {e.envio_id: e.payload["guia"] for e in entregas}
    assert guias_aliado(sesion_lucg, []) == {}


def test_guias_aliado_varias_referencias_toma_la_menor(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    """Con varias `guia_aliado` gana la menor por valor, la misma regla de `seguimiento._HECHOS`."""
    _contexto(sesion_lucg)
    entrega = entregas_imile_del_dia(sesion_lucg, cuenta_dos, DIA)[0]
    guia = entrega.payload["guia"]
    menor, mayor = f"{guia[:-1]}0-A", f"{guia}-Z"
    for valor in (menor, mayor):  # la mayor se inserta al final: el orden físico no decide
        sesion_lucg.execute(
            text(
                "insert into app.referencias_externas (cuenta_id, envio_id, tipo, valor)"
                " values (:c, :e, 'guia_aliado', :v)"
            ),
            {"c": cuenta_dos, "e": entrega.envio_id, "v": valor},
        )
    assert guias_aliado(sesion_lucg, [entrega.envio_id]) == {entrega.envio_id: min(guia, menor)}


def test_rls_cuenta_ajena_no_ve_entregas(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    fijar_contexto(sesion_lucg, "cuenta", uuid.uuid4(), [])
    assert entregas_imile_del_dia(sesion_lucg, cuenta_dos, DIA) == []
    assert entregas_por_dia(sesion_lucg, cuenta_dos) == {}
    assert cuenta_dos not in dias_imile_desde(sesion_lucg, {})
    assert marcas_por_dia(sesion_lucg, cuenta_dos, [DIA]) == {}


# --- marca de agua del recalculo de calidad (ADR-015) -------------------------------------------------


def test_marcas_por_dia_igual_a_marca_de_las_entregas(sesion_lucg: Session, cuenta_todo: uuid.UUID) -> None:
    _contexto(sesion_lucg)
    dias = list(entregas_por_dia(sesion_lucg, cuenta_todo))
    marcas = marcas_por_dia(sesion_lucg, cuenta_todo, [*dias, date(2000, 1, 1)])
    assert marcas == {d: marca_de(entregas_imile_del_dia(sesion_lucg, cuenta_todo, d)) for d in dias}
    assert marcas[DIA].entregas == 13 and marcas[DIA].llegadas == 13  # entregas_dia trae llegada
    assert all(m.llegadas == 0 and m.marca is not None for d, m in marcas.items() if d != DIA)
    assert marcas_por_dia(sesion_lucg, cuenta_todo, []) == {}
    assert marca_de([]) == MarcaEventos(0, 0, None)


def test_dias_imile_desde(sesion_lucg: Session, cuenta_todo: uuid.UUID, cuenta_dos: uuid.UUID) -> None:
    _contexto(sesion_lucg)
    marca = marcas_por_dia(sesion_lucg, cuenta_dos, [DIA])[DIA].marca
    assert marca is not None
    completo = dias_imile_desde(sesion_lucg, {})
    assert completo[cuenta_todo] == list(entregas_por_dia(sesion_lucg, cuenta_todo))
    assert completo[cuenta_dos] == [DIA]
    acotado = dias_imile_desde(sesion_lucg, {cuenta_dos: marca + timedelta(seconds=1)})
    assert cuenta_dos not in acotado and cuenta_todo in acotado
    assert dias_imile_desde(sesion_lucg, {cuenta_dos: marca})[cuenta_dos] == [DIA]


def test_dias_imile_desde_por_llegada_reciente(
    cuenta_confirmada: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    """Una llegada posterior a `desde` trae el día de la entrega de su envío aunque la entrega sea anterior.

    Dos transacciones confirmadas (hora_servidor = inicio de cada una): datos que se quedan en la base local,
    en una cuenta propia.
    """
    cuenta = cuenta_confirmada
    with SessionLocal() as s:
        importar_fixture(s, cuenta, "entregas_dia.xlsx")
    with SessionLocal() as s:
        _contexto(s)
        marca = marcas_por_dia(s, cuenta, [DIA])[DIA].marca
    assert marca is not None
    with SessionLocal() as s:
        importar_fixture(s, cuenta, "llegada.xlsx")
    with SessionLocal() as s:
        _contexto(s)
        despues = marcas_por_dia(s, cuenta, [DIA])[DIA]
        assert despues.llegadas == 13 and despues.marca is not None and despues.marca > marca
        # Las entregas quedan antes de `desde`: el día solo puede venir del lado de las llegadas.
        assert dias_imile_desde(s, {cuenta: marca + timedelta(microseconds=1)})[cuenta] == [DIA]
        assert cuenta not in dias_imile_desde(s, {cuenta: despues.marca + timedelta(microseconds=1)})


# --- liquidación (fase 1.4, ADR-006) --------------------------------------------------------------------
# `cuenta_todo` trae entregas_mes.xlsx y entregas_dia.xlsx (más la llegada): escenario de cuadre de RESEARCH.

ENTREGAS_CUADRE = 516


def test_entregas_para_cargos_cuadre(sesion_lucg: Session, cuenta_todo: uuid.UUID) -> None:
    _contexto(sesion_lucg)
    entregas = entregas_para_cargos(sesion_lucg, cuenta_todo)
    assert len(entregas) == ENTREGAS_CUADRE == sum(entregas_por_dia(sesion_lucg, cuenta_todo).values())
    assert entregas == sorted(entregas, key=lambda e: (e.hora, e.evento_id))
    assert all(e.cuenta_id == cuenta_todo and e.hora.utcoffset() is not None for e in entregas)
    assert all(e.da_normalizado for e in entregas)
    assert {e.estado_operativo for e in entregas} == {"ENTREGADO"}
    assert sum(e.municipio_codigo is None for e in entregas) == 2  # fuera de cobertura


def test_entregas_por_da_cuadre(sesion_lucg: Session, cuenta_todo: uuid.UUID) -> None:
    _contexto(sesion_lucg)
    por_da = entregas_por_da(sesion_lucg, cuenta_todo)
    assert len(por_da) == 21 and sum(por_da.values()) == ENTREGAS_CUADRE
    # Medido: el día trae 12 de DA 02 y 1 de DA 01 (RESEARCH los anotó al revés).
    assert (por_da["repartidor 01"], por_da["repartidor 02"]) == (15, 80)  # 14 + 1 y 68 + 12
    assert "" not in por_da


def _para_cargos_y_por_da(s: Session, cuenta: uuid.UUID) -> tuple[object, ...]:
    _contexto(s)
    return entregas_para_cargos(s, cuenta), entregas_por_da(s, cuenta)


def test_para_cargos_y_por_da_no_cambian_al_reimportar(sesion_lucg: Session, cuenta_todo: uuid.UUID) -> None:
    antes = _para_cargos_y_por_da(sesion_lucg, cuenta_todo)
    importar_fixture(sesion_lucg, cuenta_todo, "entregas_dia.xlsx")
    assert _para_cargos_y_por_da(sesion_lucg, cuenta_todo) == antes


def test_para_cargos_y_por_da_sin_conflicto(sesion_lucg: Session, cuenta_dos: uuid.UUID) -> None:
    antes = _para_cargos_y_por_da(sesion_lucg, cuenta_dos)
    fila = valores_fila("entregas_dia.xlsx")
    hora = datetime.strptime(fila["Delivered time"], FORMATO) + timedelta(minutes=1)
    fila["Delivered time"] = hora.strftime(FORMATO)
    imp = importar_bytes(sesion_lucg, cuenta_dos, libro_de("entregas_dia.xlsx", [fila]))
    assert imp.conteos.conflictos == 1
    assert _eventos_entrega(sesion_lucg, cuenta_dos) == 14  # el conflicto sí es un evento
    assert _para_cargos_y_por_da(sesion_lucg, cuenta_dos) == antes
    assert len(entregas_para_cargos(sesion_lucg, cuenta_dos)) == 13


def test_cuentas_con_entregas_imile(
    sesion_lucg: Session, cuenta_todo: uuid.UUID, cuenta_dos: uuid.UUID, cuenta_imile: uuid.UUID
) -> None:
    _contexto(sesion_lucg)
    cuentas = cuentas_con_entregas_imile(sesion_lucg)
    assert {cuenta_todo, cuenta_dos} <= set(cuentas)
    assert cuenta_imile not in cuentas
    assert cuentas == sorted(cuentas)


def test_para_cargos_rls_cuenta_ajena(sesion_lucg: Session, cuenta_todo: uuid.UUID) -> None:
    fijar_contexto(sesion_lucg, "cuenta", uuid.uuid4(), [])
    assert entregas_para_cargos(sesion_lucg, cuenta_todo) == []
    assert entregas_por_da(sesion_lucg, cuenta_todo) == {}
    assert cuenta_todo not in cuentas_con_entregas_imile(sesion_lucg)


# --- fase 3.3: hora efectiva (D-17) ------------------------------------------------------------------------


@pytest.mark.parametrize("marca", [True, False])
def test_hora_efectiva_entregas_del_dia_por_dia_y_cargos(sesion_lucg: Session, marca: bool) -> None:
    """Con `hora_dispositivo_descartada` la entrega cae en el día de la hora del servidor; sin la marca, en
    el de la hora del teléfono (resultado de siempre)."""
    s = sesion_lucg
    _contexto(s)
    cuenta = crear_cuenta(s)
    telefono = datetime(2026, 12, 9, 15, 0, tzinfo=BOGOTA)
    servidor = datetime(2026, 12, 2, 10, 0, tzinfo=BOGOTA)
    evento = EventoSembrado(
        TipoEvento.IMILE_ENTREGA,
        telefono,
        servidor={"hora_dispositivo_descartada": "FUTURA"} if marca else None,
        hora_servidor=servidor,
    )
    sembrar_envio(s, cuenta, [evento], estado=EstadoOperativo.ENTREGADO)
    hora = servidor if marca else telefono
    dia, otro = hora.date(), (telefono if marca else servidor).date()

    assert [e.hora for e in entregas_imile_del_dia(s, cuenta, dia)] == [hora]
    assert entregas_imile_del_dia(s, cuenta, otro) == []
    assert entregas_por_dia(s, cuenta) == {dia: 1}
    assert set(marcas_por_dia(s, cuenta, [dia, otro])) == {dia}
    ventana = entregas_para_cargos(
        s,
        cuenta,
        desde=datetime.combine(dia, time(0), BOGOTA),
        hasta=datetime.combine(dia, time(23, 59), BOGOTA),
    )
    assert [(e.hora, e.ultima) for e in ventana] == [(hora, True)]


# --- fase 3.5: la CORRECCION de conflicto lleva la prueba de entrega (D-07, Pitfall 3; ADR-034 §7, §8) -----

_PRUEBA_APLICADA = {
    "receptor_tipo": "DESTINATARIO",
    "receptor_nombre": "Luis Mora",
    "receptor_documento_tipo": "CC",
    "receptor_documento": "12345678",
    "observaciones": "Casa esquinera",
    "evidencias": [],
    "gps": {"lat": 7.88},
    "ubicacion_falta": None,
}


def test_correccion_de_conflicto_sin_prueba() -> None:
    payload = {
        "estado_destino": "ENTREGADO",
        "motivo": "Aplicada",
        "conflicto_id": "c",
        "entrega_id": "e",
        **_PRUEBA_APLICADA,
    }
    assert sin_prueba("CORRECCION", payload) == {
        "estado_destino": "ENTREGADO",
        "motivo": "Aplicada",
        "conflicto_id": "c",
        "entrega_id": "e",
    }


def test_correccion_sin_entrega_id_sigue_igual() -> None:
    """Una corrección de 1.1 (sin `entrega_id`) se muestra como antes: solo se quita el documento."""
    payload = {
        "estado_destino": "RECIBIDO_BODEGA",
        "motivo": "x",
        "observaciones": "ok",
        "receptor_documento": "1",
    }
    assert sin_prueba("CORRECCION", payload) == {
        "estado_destino": "RECIBIDO_BODEGA",
        "motivo": "x",
        "observaciones": "ok",
    }


def test_correccion_de_conflicto_predicado_sql(sesion_lucg: Session) -> None:
    """`ES_ENTREGA_DE_CONFLICTO_SQL` coincide con `derivacion.es_entrega_de_conflicto` (null no cuenta)."""
    casos = [
        ({"estado_destino": "ENTREGADO", "conflicto_id": "c"}, "CORRECCION"),
        ({"estado_destino": "ENTREGADO", "conflicto_id": None}, "CORRECCION"),
        ({"estado_destino": "ENTREGADO"}, "CORRECCION"),
        ({"estado_destino": "FALTANTE", "conflicto_id": "c"}, "CORRECCION"),
        ({"estado_destino": "ENTREGADO", "conflicto_id": "c"}, "INTENTO_EXITOSO"),
    ]
    for payload, tipo in casos:
        sql = text(
            f"select {ES_ENTREGA_DE_CONFLICTO_SQL} from"  # noqa: S608 (constante del módulo)
            " (select cast(:t as app.tipo_evento) as tipo, cast(:p as jsonb) as payload) v"
        )
        en_sql = sesion_lucg.execute(sql, {"t": tipo, "p": json.dumps(payload)}).scalar_one()
        assert en_sql is es_entrega_de_conflicto(TipoEvento(tipo), payload), (tipo, payload)
