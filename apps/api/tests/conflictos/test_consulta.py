"""Bandeja de conflictos: lista, resumen y detalle (fase 3.5, plan 08; D-02, D-04, D-06, D-07, D-09;
Pitfalls 6 y 10).

Servicio directo (`consulta`) sobre conflictos creados con `registrar`. La base local es compartida: cada
prueba mira solo los conflictos que crea (por envío) o compara contra lo que había antes.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.conflictos import consulta
from app.modules.conflictos.consulta import EstadoBulto, avisos_y_acciones
from app.modules.conflictos.errores import ConflictoNoEncontrado
from app.modules.conflictos.esquemas import ConflictoOut
from app.modules.envios.estados import TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.conflictos.ayudas_consola import (
    Registrado,
    conflicto_entrega,
    conflicto_novedad,
    descartar,
    envio_en_bodega,
)
from tests.conflictos.conftest import DOCUMENTO, RECAUDO, EntregaLista
from tests.conftest import StorageFalso
from tests.entregas.conftest import FabricaEntrega
from tests.envios.conftest import UBICACION, Actores, de_usuario
from tests.fabricas_bodega import EnvioBultos
from tests.fabricas_devoluciones import sembrar_lote
from tests.sync.conftest import Contexto, contexto_coordinador


@dataclass(frozen=True)
class Bandeja:
    """Dos abiertos (ENTREGA en la hoja de A, NOVEDAD sin hoja) y un DESCARTADO; el coordinador."""

    entrega: Registrado
    lista: EntregaLista
    novedad: Registrado
    en_bodega: EnvioBultos
    descartado: Registrado
    coordinador: Principal
    abiertos_antes: int


@pytest.fixture
def bandeja(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,
    contexto: Contexto,
    operacion: Actores,
    principal_de: Callable[..., Principal],
) -> Bandeja:
    s = sesion_lucg
    coordinador = principal_de("coordinador")
    antes = consulta.resumen(s, coordinador).abiertos
    lista = entrega_lista(bultos=2, reglas={"recaudo_permitido": True}, monto_recaudo=RECAUDO)
    otra = entrega_lista(bultos=1)
    en_bodega = envio_en_bodega(s, operacion)
    ctx = contexto("repartidor_a", hoja=None)
    entrega = conflicto_entrega(s, ctx, lista)
    novedad = conflicto_novedad(s, ctx, en_bodega)
    descartado = conflicto_entrega(s, ctx, otra, motivo="YA_ENTREGADO", fotos=0)
    descartar(s, coordinador, descartado.id)
    return Bandeja(entrega, lista, novedad, en_bodega, descartado, coordinador, antes)


def _ids(conflictos: list[ConflictoOut]) -> list[uuid.UUID]:
    return [c.id for c in conflictos]


def test_listar_abiertos_por_hora_servidor(sesion_lucg: Session, bandeja: Bandeja) -> None:
    b = bandeja
    propios = {b.entrega.id, b.novedad.id, b.descartado.id}
    abiertos = [c for c in consulta.listar(sesion_lucg, b.coordinador) if c.id in propios]
    # Mismo instante de transacción (now()): a igual hora_servidor desempata el id.
    esperado = sorted([b.entrega.id, b.novedad.id])
    assert _ids(abiertos) == esperado
    todos = consulta.listar(sesion_lucg, b.coordinador)
    assert [c.hora_servidor for c in todos] == sorted((c.hora_servidor for c in todos), reverse=True)
    descartados = consulta.listar(sesion_lucg, b.coordinador, estado="DESCARTADO")
    assert b.descartado.id in _ids(descartados)
    assert not {b.entrega.id, b.novedad.id} & set(_ids(descartados))


def test_listar_filtra_por_hoja_y_envio(sesion_lucg: Session, bandeja: Bandeja) -> None:
    b = bandeja
    por_hoja = consulta.listar(sesion_lucg, b.coordinador, hoja_ruta_id=b.lista.hoja_id)
    assert b.entrega.id in _ids(por_hoja) and b.novedad.id not in _ids(por_hoja)
    por_envio = consulta.listar(sesion_lucg, b.coordinador, envio_id=b.en_bodega.envio_id)
    assert _ids(por_envio) == [b.novedad.id]


def test_fila_de_la_entrega(sesion_lucg: Session, bandeja: Bandeja) -> None:
    b = bandeja
    [c] = consulta.listar(sesion_lucg, b.coordinador, envio_id=b.lista.envio_id)
    assert (c.tipo, c.motivo, c.estado, c.veces) == ("ENTREGA", "HOJA_CERRADA", "ABIERTO", 1)
    assert c.hoja_ruta_id == b.lista.hoja_id and c.repartidor_nombre
    assert [x.bulto_id for x in c.bultos] == b.lista.bultos
    assert all(x.codigo_mostrado and x.estado == "EN_RUTA" for x in c.bultos)
    assert c.hora_dispositivo == b.entrega.item.hora_dispositivo and c.resuelto_en is None
    assert c.acciones_permitidas == ["APLICAR", "DESCARTAR"]


def test_acciones_de_la_novedad_y_del_resuelto(sesion_lucg: Session, bandeja: Bandeja) -> None:
    b = bandeja
    [n] = consulta.listar(sesion_lucg, b.coordinador, envio_id=b.en_bodega.envio_id)
    assert (n.tipo, n.hoja_ruta_id, n.acciones_permitidas) == ("NOVEDAD", None, ["DESCARTAR"])
    d = consulta.detalle(sesion_lucg, b.coordinador, b.descartado.id)
    assert (d.estado, d.acciones_permitidas, d.avisos) == ("DESCARTADO", [], [])
    assert d.resuelto_en is not None and d.resuelto_por_nombre and d.motivo_resolucion == "Duplicado"
    assert d.documento is None  # D-07: se borró al resolver


def test_resumen_cuenta_abiertos(sesion_lucg: Session, bandeja: Bandeja) -> None:
    b = bandeja
    assert consulta.resumen(sesion_lucg, b.coordinador).abiertos == b.abiertos_antes + 2
    assert consulta.resumen(sesion_lucg, b.coordinador, hoja_ruta_id=b.lista.hoja_id).abiertos >= 1
    assert consulta.resumen(sesion_lucg, b.coordinador, envio_id=b.lista.envio_id).abiertos == 1
    assert consulta.resumen(sesion_lucg, b.coordinador, envio_id=uuid.uuid4()).abiertos == 0


def test_resumen_por_hoja_solo_la_hoja(sesion_lucg: Session, bandeja: Bandeja) -> None:
    """El NOVEDAD sin hoja no cuenta en la hoja de la ENTREGA; el DESCARTADO tampoco (no está abierto)."""
    b = bandeja
    antes = consulta.resumen(sesion_lucg, b.coordinador, hoja_ruta_id=b.lista.hoja_id).abiertos
    descartar(sesion_lucg, b.coordinador, b.entrega.id)
    despues = consulta.resumen(sesion_lucg, b.coordinador, hoja_ruta_id=b.lista.hoja_id).abiertos
    assert antes - despues == 1


def test_detalle_de_la_entrega(
    api: TestClient,
    sesion_lucg: Session,
    bandeja: Bandeja,
    telefono_registrado: Callable[[str], dict[str, str]],
    storage_falso: StorageFalso,
) -> None:
    b = bandeja
    tel = telefono_registrado("repartidor_a")
    foto, datos = next(iter(b.entrega.archivos.items()))
    r = api.post(
        f"/api/v1/evidencias/{foto}",
        files={"archivo": ("foto.jpg", datos, "image/jpeg")},
        headers={**tel, "Idempotency-Key": str(foto)},
    )
    assert r.status_code == 200, r.text
    d = consulta.detalle(sesion_lucg, b.coordinador, b.entrega.id)
    assert d.documento == f"CC ••••{DOCUMENTO[-4:]}"
    assert DOCUMENTO not in d.model_dump_json()
    assert (d.receptor_tipo, d.receptor_nombre) == ("DESTINATARIO", "Ana Pérez")
    assert d.recaudo == Decimal(RECAUDO) and d.dispositivo_id
    assert d.mapa and d.marca_ubicacion is None and d.precision_m == 12
    por_id = {e.id: e for e in d.evidencias}
    assert set(por_id) == set(b.entrega.archivos)
    assert por_id[foto].subida and por_id[foto].url and por_id[foto].expira_en_segundos
    assert all(e.url is None for i, e in por_id.items() if i != foto)
    assert d.evidencias_pendientes == len(b.entrega.archivos) - 1
    assert d.avisos == [] and d.acciones_permitidas == ["APLICAR", "DESCARTAR"]


def test_detalle_de_la_novedad_avisa_en_bodega(sesion_lucg: Session, bandeja: Bandeja) -> None:
    b = bandeja
    d = consulta.detalle(sesion_lucg, b.coordinador, b.novedad.id)
    assert (d.causa, d.nota, d.documento, d.evidencias, d.evidencias_pendientes) == (
        "AUSENTE",
        "No abrió nadie",
        None,
        [],
        0,
    )
    assert d.causa_nombre
    # WR-05: el bulto nunca se asignó al repartidor A (sigue en bodega): aviso informativo SIN_RELACION.
    assert [(a.bulto_id, a.codigo, a.estado) for a in d.avisos] == [
        (b.en_bodega.bultos[0], "EN_BODEGA", "DISPONIBLE_ASIGNACION"),
        (b.en_bodega.bultos[0], "SIN_RELACION", "DISPONIBLE_ASIGNACION"),
    ]
    assert d.acciones_permitidas == ["DESCARTAR"]


def test_detalle_avisa_sin_relacion_si_el_bulto_nunca_fue_del_repartidor(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,
    contexto: Contexto,
    principal_de: Callable[..., Principal],
) -> None:
    """WR-05 (opción 1): B reporta la entrega de bultos asignados a A. El aviso es informativo: Aplicar sigue
    permitido (la decisión es del coordinador)."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    c = conflicto_entrega(s, contexto("repartidor_b", hoja=None), lista, motivo="LO_TIENE_OTRO", fotos=0)
    d = consulta.detalle(s, principal_de("coordinador"), c.id)
    sin_relacion = [a.bulto_id for a in d.avisos if a.codigo == "SIN_RELACION"]
    assert sin_relacion == lista.bultos
    assert d.acciones_permitidas == ["APLICAR", "DESCARTAR"]
    propio = conflicto_entrega(s, contexto("repartidor_a", hoja=None), lista, fotos=0)
    assert consulta.detalle(s, principal_de("coordinador"), propio.id).avisos == []


def test_detalle_avisa_telefono_revocado(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,
    contexto: Contexto,
    principal_de: Callable[..., Principal],
) -> None:
    """WR-05 (opción 1): el motivo TELEFONO_DESACTIVADO lleva el aviso TELEFONO_REVOCADO una sola vez."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    c = conflicto_entrega(
        s, contexto("repartidor_a", hoja=None), lista, motivo="TELEFONO_DESACTIVADO", fotos=0
    )
    d = consulta.detalle(s, principal_de("coordinador"), c.id)
    assert [(a.bulto_id, a.codigo) for a in d.avisos] == [(lista.bultos[0], "TELEFONO_REVOCADO")]
    assert d.acciones_permitidas == ["APLICAR", "DESCARTAR"]


def test_detalle_avisa_en_devolucion_y_deja_aplicar(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,
    contexto: Contexto,
    operacion: Actores,
    principal_de: Callable[..., Principal],
) -> None:
    """D-08 de 4.1: el teléfono reporta la entrega de un bulto que volvió y ya salió en un lote. Avisa, sin
    bloquear: si de verdad se entregó, aplicarla es lo correcto."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    c = conflicto_entrega(s, contexto("repartidor_a", hoja=None), lista, fotos=0)
    contexto_coordinador(s)
    uno = lista.bultos[0]
    hoja = {"hoja_ruta_id": str(lista.hoja_id)}
    registrar_evento(
        s,
        de_usuario(
            operacion,
            TipoEvento.RETORNO_BODEGA,
            envio_id=lista.envio_id,
            bulto_id=uno,
            ubicacion_id=UBICACION,
            payload=hoja,
        ),
    )
    cuenta = s.execute(
        text("select cuenta_id from app.envios where id = :e"), {"e": lista.envio_id}
    ).scalar_one()
    sembrar_lote(s, cuenta, [uno], "CERRADO", actor=operacion["coordinador"])
    d = consulta.detalle(s, principal_de("coordinador"), c.id)
    assert [(a.bulto_id, a.codigo, a.estado) for a in d.avisos] == [(uno, "EN_DEVOLUCION", "EN_DEVOLUCION")]
    assert d.acciones_permitidas == ["APLICAR", "DESCARTAR"]


def test_detalle_inexistente(sesion_lucg: Session, principal_de: Callable[..., Principal]) -> None:
    with pytest.raises(ConflictoNoEncontrado):
        consulta.detalle(sesion_lucg, principal_de("coordinador"), uuid.uuid4())


_HOJA, _OTRA = uuid.uuid4(), uuid.uuid4()


def _b(estado: str, hoja: uuid.UUID | None = _HOJA, *, sin_relacion: bool = False) -> EstadoBulto:
    return EstadoBulto(uuid.uuid4(), estado, hoja, sin_relacion=sin_relacion)


@pytest.mark.parametrize(
    ("estado", "hoja", "codigo"),
    [
        ("ENTREGADO", _HOJA, "YA_ENTREGADO"),
        ("ANULADO", None, "TERMINAL"),
        ("SINIESTRADO", None, "TERMINAL"),
        ("DEVUELTO_REMITENTE", None, "TERMINAL"),
        ("ENTREGADO_TRANSPORTADOR_TERCERO", None, "TERMINAL"),
        ("DEVUELTO_BODEGA", None, "EN_BODEGA"),
        ("DISPONIBLE_ASIGNACION", None, "EN_BODEGA"),
        ("EN_DEVOLUCION", None, "EN_DEVOLUCION"),
        ("ASIGNADO", _OTRA, "OTRA_HOJA"),
        ("EN_RUTA", _OTRA, "OTRA_HOJA"),
        ("ASIGNADO", _HOJA, None),
        ("EN_RUTA", _HOJA, None),
        ("FALTANTE", _HOJA, None),
    ],
)
def test_avisos_por_estado(estado: str, hoja: uuid.UUID | None, codigo: str | None) -> None:
    bulto = _b(estado, hoja)
    avisos, _ = avisos_y_acciones("ENTREGA", "ABIERTO", [bulto], hoja_ruta_id=_HOJA, motivo="HOJA_CERRADA")
    assert [(a.bulto_id, a.codigo) for a in avisos] == ([(bulto.bulto_id, codigo)] if codigo else [])


def test_acciones_permitidas() -> None:
    def acciones(tipo: str, estado: str, *estados: str) -> list[str]:
        bultos = [_b(e) for e in estados]
        return list(avisos_y_acciones(tipo, estado, bultos, hoja_ruta_id=_HOJA, motivo="HOJA_CERRADA")[1])

    assert acciones("ENTREGA", "ABIERTO", "FALTANTE", "ENTREGADO") == ["APLICAR", "DESCARTAR"]
    assert acciones("ENTREGA", "ABIERTO", "ENTREGADO", "ENTREGADO") == ["DESCARTAR"]
    assert acciones("ENTREGA", "ABIERTO", "EN_DEVOLUCION") == ["APLICAR", "DESCARTAR"]
    assert acciones("NOVEDAD", "ABIERTO", "FALTANTE") == ["DESCARTAR"]
    assert acciones("REPROGRAMADO", "ABIERTO", "EN_RUTA") == ["DESCARTAR"]
    assert acciones("ENTREGA", "APLICADO", "ENTREGADO") == []
    assert acciones("ENTREGA", "DESCARTADO", "FALTANTE") == []


def test_avisos_sin_relacion_y_telefono_revocado() -> None:
    """WR-05 (opción 1): SIN_RELACION por bulto y TELEFONO_REVOCADO una vez (en el primer bulto); son
    informativos: no cambian las acciones. Resuelto, ninguno."""
    primero, otro = _b("EN_RUTA", sin_relacion=True), _b("ENTREGADO", sin_relacion=True)
    avisos, acciones = avisos_y_acciones(
        "ENTREGA", "ABIERTO", [primero, otro], hoja_ruta_id=_HOJA, motivo="TELEFONO_DESACTIVADO"
    )
    assert [(a.bulto_id, a.codigo) for a in avisos] == [
        (primero.bulto_id, "TELEFONO_REVOCADO"),
        (primero.bulto_id, "SIN_RELACION"),
        (otro.bulto_id, "YA_ENTREGADO"),
        (otro.bulto_id, "SIN_RELACION"),
    ]
    assert acciones == ["APLICAR", "DESCARTAR"]
    assert avisos_y_acciones("ENTREGA", "ABIERTO", [], hoja_ruta_id=_HOJA, motivo="TELEFONO_DESACTIVADO") == (
        [],
        ["DESCARTAR"],
    )
    resuelto = avisos_y_acciones(
        "ENTREGA", "APLICADO", [primero], hoja_ruta_id=_HOJA, motivo="TELEFONO_DESACTIVADO"
    )
    assert resuelto == ([], [])


def test_reportado_tolera_valores_que_no_validan() -> None:
    """El payload de un ítem rechazado puede no validar: fecha y recaudo ilegibles salen null, nunca 500; sin
    punto pero con `ubicacion_falta`, la marca SIN_COORDENADAS (plan 09: cobertura del módulo al 100 %)."""
    campos = consulta._reportado(
        {"fecha_acordada": "2026-13-40", "recaudo": "no-es-numero", "ubicacion_falta": "SIN_PERMISO"}
    )
    assert (campos["fecha_acordada"], campos["recaudo"]) == (None, None)
    assert campos["marca_ubicacion"] == "SIN_COORDENADAS" and "mapa" not in campos
