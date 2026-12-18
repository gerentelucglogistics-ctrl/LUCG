"""Ítem ENTREGA de la cola del teléfono (fase 3.3; D-03..D-16, D-19..D-22; ADR-031 §2, §5-§9; ADR-032;
T-3.3-30..35).

Se llama al manejador directo con un `ContextoLote` (un rechazo es un `ErrorDominio` cuyo `codigo` es el
motivo); la atomicidad (D-08) se prueba por `sync.servicio._procesar`, que abre el SAVEPOINT del ítem.
"""

import secrets
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, tzinfo
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.conectores.imile import cierre_mes
from app.modules.entregas import evidencias
from app.modules.entregas import servicio as entregas
from app.modules.entregas.esquemas import EvidenciaDeclarada
from app.modules.entregas.servicio import iniciar_ruta, registrar_entrega
from app.modules.envios import servicio as envios
from app.modules.envios.consulta import entregas_para_cargos
from app.modules.envios.errores import EventoIdReutilizado
from app.modules.envios.esquemas import EventoRegistrado
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta.comun import NAMESPACE_SYNC
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.sync import comun
from app.modules.sync.comun import ContextoLote
from app.modules.sync.esquemas import ItemSyncIn
from app.modules.sync.servicio import _procesar
from tests.entregas.conftest import (  # noqa: F401 (fixtures de pytest)
    REGLAS_ENTREGA,
    EnPoder,
    EntregaLista,
    FabricaEntrega,
    Salida,
    asignar,
    en_poder,
    entrega_lista,
    registrar_salida,
)
from tests.envios.conftest import Actores, nuevo_evento
from tests.fabricas import crear_contrato, crear_cuenta_imile
from tests.fabricas_bodega import APARTADO, crear_envio_bultos
from tests.fabricas_rutas import ActoresRutas, crear_hoja
from tests.novedades.conftest import novedad
from tests.sync.conftest import (
    DISPOSITIVO,
    Asignados,
    Contexto,
    contexto_coordinador,
    enviar,
    estado_bulto,
    item,
    lote,
)

DOCUMENTO = "1020304050"


def _evidencia(clase: str = "FOTO") -> dict[str, Any]:
    return {"id": str(uuid.uuid4()), "clase": clase, "sha256": secrets.token_hex(32), "bytes": 2048}


def _payload(lista: EntregaLista, bultos: list[uuid.UUID] | None = None, **kw: Any) -> dict[str, Any]:
    """Entrega al destinatario con una foto y el punto GPS; `kw` reemplaza claves (None las quita)."""
    p: dict[str, Any] = {
        "envio_id": str(lista.envio_id),
        "bultos": [str(b) for b in (lista.bultos if bultos is None else bultos)],
        "receptor": {
            "tipo": "DESTINATARIO",
            "nombre": "Ana Pérez",
            "documento_tipo": "CC",
            "documento": DOCUMENTO,
        },
        "evidencias": [_evidencia()],
        "ubicacion": {
            "lat": 7.8833,
            "lon": -76.6333,
            "precision_m": 12.5,
            "hora": datetime.now(UTC).isoformat(),
        },
    }
    p.update(kw)
    return {k: v for k, v in p.items() if v is not None}


def _item(lista: EntregaLista, bultos: list[uuid.UUID] | None = None, **kw: Any) -> ItemSyncIn:
    i_kw = {k: kw.pop(k) for k in ("id", "hora") if k in kw}
    return item(tipo="ENTREGA", payload=_payload(lista, bultos, **kw), **i_kw)


def _codigo(s: Session, ctx: ContextoLote, i: ItemSyncIn) -> str:
    with pytest.raises(ErrorDominio) as exc:
        registrar_entrega(s, ctx, i)
    return exc.value.codigo


def _eventos(s: Session, envio_id: uuid.UUID, tipo: str = "INTENTO_EXITOSO") -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select id, bulto_id, actor_id, dispositivo_id, hora_dispositivo, payload,"
            " coordenadas[0] as lat, coordenadas[1] as lon"
            " from app.eventos where envio_id = :e and tipo = cast(:t as app.tipo_evento)"
            " order by hora_servidor, id"
        ),
        {"e": envio_id, "t": tipo},
    )
    return [dict(f) for f in filas.mappings()]


def _filas_evidencia(s: Session, envio_id: uuid.UUID) -> list[dict[str, Any]]:
    """Evidencias de entregas; las de un rechazo quedan en su conflicto (3.5, D-09) y no se cuentan."""
    filas = s.execute(
        text(
            "select id, cuenta_id, envio_id, entrega_id, evento_id, clase, sha256, bytes, declarada_por,"
            " subida_en from app.evidencias_entrega where envio_id = :e and conflicto_id is null"
            " order by clase, id"
        ),
        {"e": envio_id},
    )
    return [dict(f) for f in filas.mappings()]


def _envio(s: Session, envio_id: uuid.UUID) -> tuple[str, str]:
    consulta = text("select estado_operativo::text, estado_recaudo::text from app.envios where id = :e")
    f = s.execute(consulta, {"e": envio_id}).one()
    return f[0], f[1]


def _id_bulto(actor: uuid.UUID, item_id: uuid.UUID, sufijo: object) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE_SYNC, f"{actor}:{item_id}:{sufijo}")


def _id_base(actor: uuid.UUID, item_id: uuid.UUID) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE_SYNC, f"{actor}:{item_id}")


# --- entrega completa y parcial (D-05, D-07) ---------------------------------------------------------------


def test_entrega_completa_un_evento_por_bulto(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=3)
    ctx = contexto(hoja=None)
    i = _item(lista)
    out = registrar_entrega(s, ctx, i)
    assert (out.id, out.resultado, out.motivo) == (i.id, "aceptado", None)
    assert out.hora_servidor is not None
    ordenados = sorted(lista.bultos)
    evs = _eventos(s, lista.envio_id)
    assert [e["bulto_id"] for e in evs] == ordenados
    assert [e["id"] for e in evs] == [_id_base(ctx.actor, i.id)] + [
        _id_bulto(ctx.actor, i.id, b) for b in ordenados[1:]
    ]
    for e in evs:
        assert e["actor_id"] == ctx.actor and e["dispositivo_id"] == DISPOSITIVO
        assert e["hora_dispositivo"] == i.hora_dispositivo
        p = e["payload"]
        assert p["hoja_ruta_id"] == str(lista.hoja_id) and p["entrega_id"] == str(i.id)
        assert (p["receptor_tipo"], p["receptor_nombre"]) == ("DESTINATARIO", "Ana Pérez")
        assert (p["receptor_documento_tipo"], p["receptor_documento"]) == ("CC", DOCUMENTO)
        assert "observaciones" not in p
    assert _envio(s, lista.envio_id) == ("ENTREGADO", "NO_APLICA")
    assert {estado_bulto(s, b)[0] for b in lista.bultos} == {"ENTREGADO"}


def test_parcial_un_bulto_y_despues_el_otro(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """D-05, D-07: la entrega parcial es INTENTO_EXITOSO por bulto; el envío queda ENTREGADO_PARCIAL por A2."""  # noqa: E501
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    b1, b2 = lista.bultos
    assert registrar_entrega(s, ctx, _item(lista, [b1], observaciones="Portón azul")).resultado == "aceptado"
    assert estado_bulto(s, b1)[0] == "ENTREGADO" and estado_bulto(s, b2)[0] == "EN_RUTA"
    assert _envio(s, lista.envio_id)[0] == "ENTREGADO_PARCIAL"
    assert _eventos(s, lista.envio_id)[0]["payload"]["observaciones"] == "Portón azul"
    assert registrar_entrega(s, ctx, _item(lista, [b2])).resultado == "aceptado"
    assert _envio(s, lista.envio_id)[0] == "ENTREGADO"


# --- atomicidad (D-08) -------------------------------------------------------------------------------------


def test_atomica_bulto_ya_entregado_rechaza_todo(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    b1, b2 = lista.bultos
    registrar_entrega(s, ctx, _item(lista, [b1]))
    antes = len(_eventos(s, lista.envio_id))
    out = _procesar(s, ctx, _item(lista, [b1, b2]))
    assert (out.resultado, out.motivo) == ("rechazado", "YA_ENTREGADO")
    assert len(_eventos(s, lista.envio_id)) == antes
    assert estado_bulto(s, b2)[0] == "EN_RUTA"
    assert len(_filas_evidencia(s, lista.envio_id)) == 1  # solo la de la primera entrega


def test_atomica_bulto_sin_ruta_deshace_el_evento_del_primero(
    sesion_lucg: Session,
    hoja_a: uuid.UUID,
    asignados: Asignados,
    en_poder: EnPoder,  # noqa: F811
    registrar_salida: Salida,  # noqa: F811
    contexto: Contexto,
) -> None:
    """El primer bulto (EN_RUTA) se registra y el segundo (sin ruta iniciada) lo rechaza la matriz: el SAVEPOINT
    del ítem deshace también el primero y las evidencias."""  # noqa: E501
    s = sesion_lucg
    e = asignados(hoja_a, n=2)
    en_poder(hoja_a, e.bultos)
    registrar_salida(hoja_a)
    primero, segundo = sorted(e.bultos)
    ctx = contexto(hoja=None)
    assert iniciar_ruta(s, ctx, item(tipo="RUTA_INICIADA", payload={"bulto_id": str(primero)})).resultado == (
        "aceptado"
    )
    lista = EntregaLista(uuid.uuid4(), e.envio_id, [primero, segundo], hoja_a, ctx.actor)
    out = _procesar(s, ctx, _item(lista))
    assert (out.resultado, out.motivo) == ("rechazado", "TRANSICION_INVALIDA")
    assert _eventos(s, e.envio_id) == [] and _filas_evidencia(s, e.envio_id) == []
    assert estado_bulto(s, primero)[0] == "EN_RUTA" and estado_bulto(s, segundo)[0] == "EN_PODER_REPARTIDOR"


def test_atomica_recaudo_distinto_sin_rastro(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(reglas={"recaudo_permitido": True}, monto_recaudo=Decimal("50000"))
    ctx = contexto(hoja=None)
    out = _procesar(s, ctx, _item(lista, recaudo="40000"))
    assert (out.resultado, out.motivo) == ("rechazado", "RECAUDO_DISTINTO")
    assert _eventos(s, lista.envio_id) == [] and _filas_evidencia(s, lista.envio_id) == []
    assert _envio(s, lista.envio_id) == ("EN_RUTA", "PENDIENTE")


def test_atomica_evidencia_de_otra_entrega_deshace_los_eventos(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """D-20: el id de la evidencia ya lo declaró otra entrega → ITEM_REUTILIZADO, después de los eventos."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    b1, b2 = lista.bultos
    foto = _evidencia()
    registrar_entrega(s, ctx, _item(lista, [b1], evidencias=[foto]))
    out = _procesar(s, ctx, _item(lista, [b2], evidencias=[foto]))
    assert (out.resultado, out.motivo) == ("rechazado", "ITEM_REUTILIZADO")
    assert [e["bulto_id"] for e in _eventos(s, lista.envio_id)] == [b1]
    assert estado_bulto(s, b2)[0] == "EN_RUTA"
    assert len(_filas_evidencia(s, lista.envio_id)) == 1


# --- receptor (D-09, D-12) ---------------------------------------------------------------------------------


def _receptor(tipo: str) -> dict[str, str]:
    return {"tipo": tipo, "nombre": "Luis Gómez", "documento_tipo": "CE", "documento": "AB12345"}


def test_receptor_fuera_del_contrato(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    lista = entrega_lista(bultos=1)
    assert _codigo(sesion_lucg, contexto(hoja=None), _item(lista, receptor=_receptor("PORTERIA"))) == (
        "RECEPTOR_NO_PERMITIDO"
    )


def test_receptor_permitido_que_no_esta_en_el_catalogo(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    lista = entrega_lista(
        bultos=1,
        reglas={"receptores_permitidos": ["DESTINATARIO", "NO_EXISTE"], "firma_delegada_permitida": True},
    )
    assert _codigo(sesion_lucg, contexto(hoja=None), _item(lista, receptor=_receptor("NO_EXISTE"))) == (
        "RECEPTOR_NO_PERMITIDO"
    )


def test_receptor_inactivo_en_el_catalogo(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    codigo = f"XI{secrets.token_hex(4).upper()}"
    lista = entrega_lista(
        bultos=1, reglas={"receptores_permitidos": ["DESTINATARIO", codigo], "firma_delegada_permitida": True}
    )
    contexto_coordinador(s)
    s.execute(
        text("insert into app.tipos_receptor (codigo, nombre, activo) values (:c, 'Inactivo', false)"),
        {"c": codigo},
    )
    assert (
        _codigo(s, contexto(hoja=None), _item(lista, receptor=_receptor(codigo))) == "RECEPTOR_NO_PERMITIDO"
    )


def test_receptor_familiar_sin_firma_delegada(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    lista = entrega_lista(bultos=1, reglas={"receptores_permitidos": ["DESTINATARIO", "FAMILIAR"]})
    assert _codigo(sesion_lucg, contexto(hoja=None), _item(lista, receptor=_receptor("FAMILIAR"))) == (
        "FIRMA_DELEGADA_NO_PERMITIDA"
    )


def test_receptor_familiar_con_firma_delegada_aceptado(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(
        bultos=1,
        reglas={"receptores_permitidos": ["DESTINATARIO", "FAMILIAR"], "firma_delegada_permitida": True},
    )
    assert registrar_entrega(
        s, contexto(hoja=None), _item(lista, receptor=_receptor("FAMILIAR"))
    ).resultado == ("aceptado")
    [ev] = _eventos(s, lista.envio_id)
    assert ev["payload"]["receptor_tipo"] == "FAMILIAR"
    assert ev["payload"]["receptor_documento_tipo"] == "CE"


# --- evidencias (D-09, D-11, D-20) -------------------------------------------------------------------------


def test_evidencia_foto_exigida_y_no_declarada(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    lista = entrega_lista(bultos=1)
    i = _item(lista, evidencias=[_evidencia("FIRMA")])
    assert _codigo(sesion_lucg, contexto(hoja=None), i) == "EVIDENCIA_REQUERIDA"


def test_evidencia_firma_exigida_y_no_declarada(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    lista = entrega_lista(bultos=1, reglas={"evidencias_requeridas": ["foto", "firma"]})
    i = _item(lista, evidencias=[_evidencia(), _evidencia()])
    assert _codigo(sesion_lucg, contexto(hoja=None), i) == "EVIDENCIA_REQUERIDA"


def test_evidencia_tres_fotos_y_firma_declaradas(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=2, reglas={"evidencias_requeridas": ["foto", "firma"]})
    ctx = contexto(hoja=None)
    declaradas = [_evidencia(), _evidencia(), _evidencia(), _evidencia("FIRMA")]
    i = _item(lista, evidencias=declaradas)
    assert registrar_entrega(s, ctx, i).resultado == "aceptado"
    filas = _filas_evidencia(s, lista.envio_id)
    assert len(filas) == 4
    primero = _id_base(ctx.actor, i.id)
    for f in filas:
        assert (f["cuenta_id"], f["envio_id"], f["entrega_id"]) == (lista.cuenta_id, lista.envio_id, i.id)
        assert (f["evento_id"], f["declarada_por"], f["subida_en"]) == (primero, ctx.actor, None)
    assert {(str(f["id"]), f["clase"], f["sha256"], f["bytes"]) for f in filas} == {
        (d["id"], d["clase"], d["sha256"], d["bytes"]) for d in declaradas
    }
    esperadas = [{k: d[k] for k in ("id", "clase", "sha256")} for d in declaradas]
    for ev in _eventos(s, lista.envio_id):  # una sola evidencia, referida por cada INTENTO_EXITOSO
        assert ev["payload"]["evidencias"] == esperadas


def test_evidencia_contrato_sin_exigencias_acepta_sin_evidencias(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1, reglas={"evidencias_requeridas": []})
    assert registrar_entrega(s, contexto(hoja=None), _item(lista, evidencias=[])).resultado == "aceptado"
    assert _filas_evidencia(s, lista.envio_id) == []
    assert _eventos(s, lista.envio_id)[0]["payload"]["evidencias"] == []


def test_evidencia_declarar_otra_vez_la_misma_no_falla(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """`on conflict (id) do nothing`: la misma evidencia de la misma entrega pasa; con otro contenido no."""
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    ctx = contexto(hoja=None)
    foto = _evidencia()
    i = _item(lista, evidencias=[foto])
    registrar_entrega(s, ctx, i)
    declarada = EvidenciaDeclarada.model_validate(foto)
    datos = {
        "entrega_id": i.id,
        "envio_id": lista.envio_id,
        "cuenta_id": lista.cuenta_id,
        "evento_id": _id_base(ctx.actor, i.id),
        "usuario": ctx.actor,
    }
    evidencias.declarar(s, declaradas=[declarada], **datos)
    otra = declarada.model_copy(update={"sha256": secrets.token_hex(32)})
    with pytest.raises(ErrorDominio) as exc:
        evidencias.declarar(s, declaradas=[otra], **datos)
    assert exc.value.codigo == "ITEM_REUTILIZADO"
    assert len(_filas_evidencia(s, lista.envio_id)) == 1


# --- recaudo (D-13..D-16) ----------------------------------------------------------------------------------

_CON_RECAUDO = {"recaudo_permitido": True}
_MONTO = Decimal("50000")


def test_recaudo_requerido(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    lista = entrega_lista(reglas=_CON_RECAUDO, monto_recaudo=_MONTO)
    assert _codigo(sesion_lucg, contexto(hoja=None), _item(lista)) == "RECAUDO_REQUERIDO"


def test_recaudo_distinto(sesion_lucg: Session, entrega_lista: FabricaEntrega, contexto: Contexto) -> None:  # noqa: F811
    lista = entrega_lista(reglas=_CON_RECAUDO, monto_recaudo=_MONTO)
    assert _codigo(sesion_lucg, contexto(hoja=None), _item(lista, recaudo="50000.01")) == "RECAUDO_DISTINTO"


def test_recaudo_cobrado_con_la_primera_entrega_parcial(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """D-15: RECAUDO_COBRADO va con la primera entrega, después de los INTENTO_EXITOSO; las siguientes no
    cobran y si traen recaudo se rechazan."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2, reglas=_CON_RECAUDO, monto_recaudo=_MONTO)
    ctx = contexto(hoja=None)
    b1, b2 = sorted(lista.bultos)
    i = _item(lista, [b1], recaudo="50000")
    assert registrar_entrega(s, ctx, i).resultado == "aceptado"
    [cobro] = _eventos(s, lista.envio_id, "RECAUDO_COBRADO")
    assert cobro["id"] == _id_bulto(ctx.actor, i.id, "RECAUDO_COBRADO")
    assert cobro["bulto_id"] is None and cobro["hora_dispositivo"] == i.hora_dispositivo
    assert cobro["payload"] == {
        "hoja_ruta_id": str(lista.hoja_id),
        "entrega_id": str(i.id),
        "valor": "50000.00",
        "medio": "EFECTIVO",
    }
    orden = (
        s.execute(
            text(
                "select tipo::text from app.eventos where envio_id = :e order by hora_servidor desc limit 2"
            ),
            {"e": lista.envio_id},
        )
        .scalars()
        .all()
    )
    assert orden == ["RECAUDO_COBRADO", "INTENTO_EXITOSO"]
    assert _envio(s, lista.envio_id) == ("ENTREGADO_PARCIAL", "COBRADO")

    assert _codigo(s, ctx, _item(lista, [b2], recaudo="50000")) == "RECAUDO_YA_COBRADO"
    assert registrar_entrega(s, ctx, _item(lista, [b2])).resultado == "aceptado"
    assert _envio(s, lista.envio_id) == ("ENTREGADO", "COBRADO")
    assert len(_eventos(s, lista.envio_id, "RECAUDO_COBRADO")) == 1


@pytest.mark.parametrize(
    ("reglas", "monto"),
    [({}, _MONTO), (_CON_RECAUDO, None)],
    ids=["contrato-sin-recaudo", "envio-sin-monto"],
)
def test_recaudo_no_permitido(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    reglas: dict[str, Any],
    monto: Decimal | None,
) -> None:
    lista = entrega_lista(bultos=1, reglas=reglas, monto_recaudo=monto)
    assert _codigo(sesion_lucg, contexto(hoja=None), _item(lista, recaudo="50000")) == "RECAUDO_NO_PERMITIDO"
    assert registrar_entrega(sesion_lucg, contexto(hoja=None), _item(lista)).resultado == "aceptado"
    assert _eventos(sesion_lucg, lista.envio_id, "RECAUDO_COBRADO") == []


# --- ubicación (D-03, D-04) --------------------------------------------------------------------------------


def test_ubicacion_en_la_columna_y_precision_en_el_payload(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    hora = datetime(2026, 12, 17, 15, 0, tzinfo=UTC)
    gps = {"lat": 7.8833, "lon": -76.6333, "precision_m": 140.0, "hora": hora.isoformat()}
    registrar_entrega(s, contexto(hoja=None), _item(lista, ubicacion=gps))
    [ev] = _eventos(s, lista.envio_id)
    assert (ev["lat"], ev["lon"]) == (7.8833, -76.6333)  # (lat, lon), ADR-031 §7
    assert ev["payload"]["gps"] == {"precision_m": 140.0, "hora": hora.isoformat()}
    assert "ubicacion_falta" not in ev["payload"]


def test_ubicacion_falta_no_bloquea(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    out = registrar_entrega(
        s, contexto(hoja=None), _item(lista, ubicacion=None, ubicacion_falta="SIN_PERMISO")
    )
    assert out.resultado == "aceptado"
    [ev] = _eventos(s, lista.envio_id)
    assert (ev["lat"], ev["lon"]) == (None, None)
    assert ev["payload"]["ubicacion_falta"] == "SIN_PERMISO" and "gps" not in ev["payload"]


@pytest.mark.parametrize(
    "gps",
    [
        {"precision_m": 250_000.0},  # posición por red o IP con GPS apagado (WR-01)
        {"lat": 91},
        {"hora": "58931-01-01T00:00:00Z"},
        {"precision_m": -1},
    ],
    ids=["precision-absurda", "lat-fuera-de-rango", "hora-ilegible", "precision-negativa"],
)
def test_ubicacion_invalida_no_rechaza_la_entrega(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    gps: dict[str, Any],
) -> None:
    """D-04 (WR-01): una lectura de GPS inválida no tumba una entrega hecha; queda SIN_POSICION."""
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    punto = {"lat": 7.8833, "lon": -76.6333, "precision_m": 12.5, "hora": datetime.now(UTC).isoformat()} | gps
    out = registrar_entrega(s, contexto(hoja=None), _item(lista, ubicacion=punto))
    assert out.resultado == "aceptado"
    [ev] = _eventos(s, lista.envio_id)
    assert (ev["lat"], ev["lon"]) == (None, None)
    assert ev["payload"]["ubicacion_falta"] == "SIN_POSICION" and "gps" not in ev["payload"]


def test_ubicacion_invalida_con_otro_error_sigue_siendo_payload_invalido(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    lista = entrega_lista(bultos=1)
    punto = {"lat": 7.8833, "lon": -76.6333, "precision_m": 250_000.0, "hora": datetime.now(UTC).isoformat()}
    receptor = {"tipo": "DESTINATARIO", "nombre": "A", "documento_tipo": "CC", "documento": DOCUMENTO}
    i = _item(lista, ubicacion=punto, receptor=receptor)
    assert _codigo(sesion_lucg, contexto(hoja=None), i) == "PAYLOAD_INVALIDO"


# --- reenvío, ítem reutilizado y teléfono revocado (D-19, D-02) --------------------------------------------


def test_reenvio_es_duplicado_tras_entregado_y_con_otras_reglas(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """El evento previo se busca antes de rearmar nada: el bulto ya ENTREGADO, el recaudo ya cobrado o un
    contrato nuevo no convierten el reenvío en un rechazo."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2, reglas=_CON_RECAUDO, monto_recaudo=_MONTO)
    ctx = contexto(hoja=None)
    i = _item(lista, recaudo="50000")
    primero = registrar_entrega(s, ctx, i)
    antes = s.execute(text("select count(*) from app.eventos where envio_id = :e"), {"e": lista.envio_id})
    otra_vez = registrar_entrega(s, ctx, i)
    assert (otra_vez.resultado, otra_vez.hora_servidor) == ("duplicado", primero.hora_servidor)
    por_lote = _procesar(s, ctx, i)
    assert (por_lote.resultado, por_lote.motivo) == ("duplicado", None)
    despues = s.execute(text("select count(*) from app.eventos where envio_id = :e"), {"e": lista.envio_id})
    assert antes.scalar_one() == despues.scalar_one()
    assert len(_filas_evidencia(s, lista.envio_id)) == 1


def test_reenvio_con_la_hoja_vigente_cambiada(
    sesion_lucg: Session,
    hoja_b: uuid.UUID,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Aunque la hoja que el servidor resolvería ya no sea la misma, el reenvío es duplicado (Pitfall 6)."""
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    ctx = contexto(hoja=None)
    i = _item(lista)
    registrar_entrega(s, ctx, i)
    otra = text("select id, cast(:h as uuid) as hoja_ruta_id from app.bultos where envio_id = :e").bindparams(
        h=hoja_b
    )
    monkeypatch.setattr(entregas, "_HOJAS_DE_BULTOS", otra)
    assert registrar_entrega(s, ctx, i).resultado == "duplicado"


def test_reutilizado_mismo_id_con_otro_bulto_u_otra_hora(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    b1, b2 = sorted(lista.bultos)
    i = _item(lista, [b1])
    registrar_entrega(s, ctx, i)
    assert _codigo(s, ctx, _item(lista, [b2], id=i.id, hora=i.hora_dispositivo)) == "ITEM_REUTILIZADO"
    otra_hora = datetime(2026, 1, 1, tzinfo=UTC)
    assert _codigo(s, ctx, _item(lista, [b1], id=i.id, hora=otra_hora)) == "ITEM_REUTILIZADO"
    assert estado_bulto(s, b2)[0] == "EN_RUTA"


def test_reutilizado_carrera_evento_id_reutilizado(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lista = entrega_lista(bultos=1)

    def _reutilizado(*_a: object, **_k: object) -> None:
        raise EventoIdReutilizado(uuid.uuid4())

    monkeypatch.setattr(entregas, "registrar_evento", _reutilizado)
    assert _codigo(sesion_lucg, contexto(hoja=None), _item(lista)) == "ITEM_REUTILIZADO"


def test_revocado_bulto_asignado_despues(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """WR-01 por bulto: el ASIGNADO (hora del servidor) es posterior a `revocado_en`."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None, revocado_en=datetime.now(UTC) - timedelta(hours=1))
    hora = ctx.revocado_en - timedelta(minutes=5)  # type: ignore[operator]
    assert _codigo(s, ctx, _item(lista, hora=hora)) == "TELEFONO_DESACTIVADO"
    assert _eventos(s, lista.envio_id) == []


def test_revocado_despues_del_asignado_anota_cada_evento(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=2, reglas=_CON_RECAUDO, monto_recaudo=_MONTO)
    ctx = contexto(hoja=None, revocado_en=datetime.now(UTC) + timedelta(minutes=1))
    assert registrar_entrega(s, ctx, _item(lista, recaudo="50000")).resultado == "aceptado"
    evs = _eventos(s, lista.envio_id) + _eventos(s, lista.envio_id, "RECAUDO_COBRADO")
    assert len(evs) == 3
    assert all(e["payload"]["_servidor"] == {"dispositivo_revocado": True} for e in evs)


def test_hora_futura_anotada_en_cada_evento(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    i = _item(lista, hora=ctx.ahora + timedelta(hours=1))
    assert registrar_entrega(s, ctx, i).resultado == "aceptado"
    evs = _eventos(s, lista.envio_id)
    assert len(evs) == 2
    assert all(e["payload"]["_servidor"] == {"hora_dispositivo_descartada": "FUTURA"} for e in evs)
    assert all(e["hora_dispositivo"] == i.hora_dispositivo for e in evs)


# --- bultos y hojas (D-22, T-3.3-30) -----------------------------------------------------------------------


def test_bulto_de_otro_envio_no_encontrado(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    lista = entrega_lista(bultos=1)
    otra = entrega_lista(bultos=1)
    ctx = contexto(hoja=None)
    assert _codigo(sesion_lucg, ctx, _item(lista, [lista.bultos[0], otra.bultos[0]])) == "BULTO_NO_ENCONTRADO"
    vacia = EntregaLista(lista.cuenta_id, uuid.uuid4(), lista.bultos, lista.hoja_id, lista.actor)
    assert _codigo(sesion_lucg, ctx, _item(vacia)) == "BULTO_NO_ENCONTRADO"


@pytest.mark.parametrize(
    "cambio",
    [
        {"bultos": []},
        {"ubicacion_falta": "SIN_POSICION"},  # con ubicacion también
        {"receptor": {"tipo": "DESTINATARIO", "nombre": "A", "documento_tipo": "TI", "documento": "123"}},
        {"recaudo": "-1"},
        {"otra": 1},
    ],
    ids=["sin-bultos", "dos-ubicaciones", "documento-ti", "recaudo-negativo", "clave-extra"],
)
def test_payload_invalido(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    cambio: dict[str, Any],
) -> None:
    lista = entrega_lista(bultos=1)
    i = item(tipo="ENTREGA", payload={**_payload(lista), **cambio})
    assert _codigo(sesion_lucg, contexto(hoja=None), i) == "PAYLOAD_INVALIDO"


def test_bulto_en_ruta_de_otro_repartidor(
    sesion_lucg: Session,
    hoja_b: uuid.UUID,
    asignados: Asignados,
    en_poder: EnPoder,  # noqa: F811
    registrar_salida: Salida,  # noqa: F811
    contexto: Contexto,
) -> None:
    """T-3.3-30: A no entrega el bulto que B tiene EN_RUTA; tampoco uno de una hoja ajena sin custodia."""
    s = sesion_lucg
    e = asignados(hoja_b, n=2)
    en_poder(hoja_b, [e.bultos[0]], "repartidor_b")
    registrar_salida(hoja_b)
    ctx_b = contexto("repartidor_b", hoja=None)
    iniciar_ruta(s, ctx_b, item(tipo="RUTA_INICIADA", payload={"bulto_id": str(e.bultos[0])}))
    ctx_a = contexto(hoja=None)
    de_b = EntregaLista(uuid.uuid4(), e.envio_id, [e.bultos[0]], hoja_b, ctx_a.actor)
    assert _codigo(s, ctx_a, _item(de_b)) == "LO_TIENE_OTRO"
    sin_custodia = EntregaLista(uuid.uuid4(), e.envio_id, [e.bultos[1]], hoja_b, ctx_a.actor)
    assert _codigo(s, ctx_a, _item(sin_custodia)) == "NO_EN_TU_HOJA"


class _Ayer(datetime):
    """Reloj del servicio de eventos un día atrás: la asignación y la recepción ocurrieron «ayer»."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> "_Ayer":
        hora = datetime.now(tz) - timedelta(days=1)
        return cls.fromtimestamp(hora.timestamp(), tz)


def test_hoja_en_curso_de_ayer_se_acepta(
    sesion_lucg: Session,
    actores: ActoresRutas,
    operacion: Actores,
    asignados: Asignados,
    en_poder: EnPoder,  # noqa: F811
    contexto: Contexto,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-22: la entrega se valida contra la hoja vigente del bulto, aunque no sea la de hoy."""
    s = sesion_lucg
    hoja = crear_hoja(
        s,
        repartidor_id=actores.repartidor_a.repartidor_id,
        vehiculo_id=actores.vehiculo_a,
        fecha=hoy_bogota() - timedelta(days=1),
        estado="EN_CURSO",
    )
    e = asignados(None, n=1)
    with monkeypatch.context() as m:
        m.setattr(envios, "datetime", _Ayer)
        asignar(s, operacion, hoja, e.envio_id, e.bultos)
        en_poder(hoja, e.bultos)
    ctx = contexto()
    assert ctx.hoja is None
    iniciar_ruta(s, ctx, item(tipo="RUTA_INICIADA", payload={"bulto_id": str(e.bultos[0])}))
    lista = EntregaLista(uuid.uuid4(), e.envio_id, e.bultos, hoja, ctx.actor)
    assert registrar_entrega(s, ctx, _item(lista)).resultado == "aceptado"
    [ev] = _eventos(s, e.envio_id)
    assert ev["payload"]["hoja_ruta_id"] == str(hoja)


def _contrato_nuevo_desde_hoy(s: Session, cuenta_id: uuid.UUID) -> None:
    """El contrato que regía hasta ayer exige solo foto; uno nuevo desde hoy exige además firma (WR-02)."""
    contexto_coordinador(s)
    hoy = hoy_bogota()
    s.execute(
        text("update app.contratos set vigente_hasta = :h where cuenta_id = :c and vigente_hasta is null"),
        {"h": hoy - timedelta(days=1), "c": cuenta_id},
    )
    crear_contrato(
        s, cuenta_id, {**REGLAS_ENTREGA, "evidencias_requeridas": ["foto", "firma"]}, vigente_desde=hoy
    )


def test_contrato_de_la_fecha_de_la_entrega_no_del_dia_en_que_sube(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WR-02 (D-22): una entrega hecha ayer sin señal que sube hoy se juzga con el contrato de ayer (solo
    foto), no con el que empezó hoy (foto y firma)."""
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    _contrato_nuevo_desde_hoy(s, lista.cuenta_id)
    # El bulto se asignó antes de ayer: la hora de ayer del teléfono es creíble (la `hora_servidor` del
    # ASIGNADO la pone el reloj de la base y no se puede llevar al pasado en la prueba).
    monkeypatch.setattr(comun, "ultimo_asignado", lambda _s, _b, **_k: datetime.now(UTC) - timedelta(days=2))
    ayer = datetime.now(UTC) - timedelta(days=1)
    assert registrar_entrega(s, contexto(hoja=None), _item(lista, hora=ayer)).resultado == "aceptado"


def test_contrato_de_hoy_si_la_hora_del_telefono_se_descarta(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """WR-02: una hora del teléfono anterior a la asignación no elige un contrato más viejo: vale la del
    servidor (hoy: foto y firma)."""
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    _contrato_nuevo_desde_hoy(s, lista.cuenta_id)
    ayer = datetime.now(UTC) - timedelta(days=1)
    assert _codigo(s, contexto(hoja=None), _item(lista, hora=ayer)) == "EVIDENCIA_REQUERIDA"


def test_contrato_de_hoy_para_una_entrega_de_hoy(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    s = sesion_lucg
    lista = entrega_lista(bultos=1)
    _contrato_nuevo_desde_hoy(s, lista.cuenta_id)
    assert _codigo(s, contexto(hoja=None), _item(lista)) == "EVIDENCIA_REQUERIDA"
    assert registrar_entrega(
        s, contexto(hoja=None), _item(lista, evidencias=[_evidencia(), _evidencia("FIRMA")])
    )


# --- documento del receptor (D-10, D-23; T-3.3-33) ---------------------------------------------------------


def test_documento_no_sale_en_la_respuesta_ni_en_la_guardada(
    api: TestClient,
    telefono_registrado: Any,
    sesion_lucg: Session,
    actores: ActoresRutas,
    entrega_lista: FabricaEntrega,  # noqa: F811
) -> None:
    s = sesion_lucg
    tel = telefono_registrado("repartidor_a")
    lista = entrega_lista(bultos=1)
    i = _item(lista)
    cuerpo = lote([i.model_dump(mode="json")])
    r = enviar(api, tel, cuerpo)
    assert r.status_code == 200, r.text
    assert [(x["resultado"], x["motivo"]) for x in r.json()["items"]] == [("aceptado", None)]
    assert DOCUMENTO not in r.text and "Ana Pérez" not in r.text
    clave = f"sync.eventos:{actores.repartidor_a.usuario_id}:{cuerpo['lote_id']}"
    guardada = s.execute(
        text("select respuesta from app.idempotencia where clave = :c"), {"c": clave}
    ).scalar_one()
    assert DOCUMENTO not in str(guardada)
    assert all(
        set(x) == {"id", "resultado", "motivo", "hora_servidor", "conflicto"} for x in guardada["items"]
    )
    ctx = ContextoLote(lista.actor, None, DISPOSITIVO, None, datetime.now(UTC), uuid.uuid4())
    out = registrar_entrega(s, ctx, i)
    assert DOCUMENTO not in out.model_dump_json()


# --- entrega propia confirmada por IMILE (D-21, ADR-032) ---------------------------------------------------


def _imile_en_ruta(
    s: Session,
    operacion: Actores,
    hoja: uuid.UUID,
    en_poder: EnPoder,  # noqa: F811
    registrar_salida: Salida,  # noqa: F811
    contexto: Contexto,
) -> EntregaLista:
    """Envío de un bulto de una cuenta IMILE (aliado con conector) EN_RUTA del repartidor A en `hoja`."""
    contexto_coordinador(s)
    cuenta = crear_cuenta_imile(s)
    e = crear_envio_bultos(s, cuenta, n=1, estado=EstadoOperativo.DISPONIBLE_ASIGNACION, actores=operacion)
    asignar(s, operacion, hoja, e.envio_id, e.bultos)
    en_poder(hoja, e.bultos)
    registrar_salida(hoja)
    ctx = contexto(hoja=None)
    assert iniciar_ruta(
        s, ctx, item(tipo="RUTA_INICIADA", payload={"bulto_id": str(e.bultos[0])})
    ).resultado == ("aceptado")
    return EntregaLista(cuenta, e.envio_id, list(e.bultos), hoja, ctx.actor)


def _imile_entrega(s: Session, envio_id: uuid.UUID, hora: datetime) -> EventoRegistrado:
    """IMILE_ENTREGA del archivo de entregas, como la registra el conector (actor CONECTOR)."""
    contexto_coordinador(s)
    ev = nuevo_evento(
        TipoEvento.IMILE_ENTREGA,
        ActorTipo.CONECTOR,
        envio_id=envio_id,
        hora_dispositivo=hora,
        payload={"da_normalizado": "DA PRUEBA", "municipio_codigo": APARTADO},
    )
    return registrar_evento(s, ev)


def _facturacion(s: Session, envio_id: uuid.UUID) -> str:
    consulta = text("select estado_facturacion::text from app.envios where id = :e")
    estado: str = s.execute(consulta, {"e": envio_id}).scalar_one()
    return estado


def test_imile_confirma_la_entrega_propia_y_cuenta_una_vez(
    sesion_lucg: Session,
    operacion: Actores,
    hoja_a: uuid.UUID,
    en_poder: EnPoder,  # noqa: F811
    registrar_salida: Salida,  # noqa: F811
    contexto: Contexto,
) -> None:
    """D-21: la IMILE_ENTREGA posterior a una ENTREGA de la app no marca conflicto ni cambia nada; cargos y
    cierre de mes la cuentan una sola vez."""
    s = sesion_lucg
    lista = _imile_en_ruta(s, operacion, hoja_a, en_poder, registrar_salida, contexto)
    assert registrar_entrega(s, contexto(hoja=None), _item(lista)).resultado == "aceptado"
    assert _envio(s, lista.envio_id)[0] == "ENTREGADO"
    marcas = s.execute(
        text("select marcas from app.envios where id = :e"), {"e": lista.envio_id}
    ).scalar_one()
    assert "entregado_por_lucg" in marcas
    facturacion = _facturacion(s, lista.envio_id)

    hora = datetime.now(UTC) - timedelta(minutes=5)
    r = _imile_entrega(s, lista.envio_id, hora)
    assert r.conflicto is None and not r.duplicado
    [ev] = _eventos(s, lista.envio_id, "IMILE_ENTREGA")
    assert "_servidor" not in ev["payload"]
    assert _envio(s, lista.envio_id)[0] == "ENTREGADO"
    assert _facturacion(s, lista.envio_id) == facturacion

    cargos = [c for c in entregas_para_cargos(s, lista.cuenta_id) if c.envio_id == lista.envio_id]
    assert [(c.evento_id, c.ultima) for c in cargos] == [(r.evento_id, True)]
    periodo = hora.astimezone(BOGOTA).strftime("%Y-%m")
    assert cierre_mes._entregas_del_mes(s, lista.cuenta_id, periodo).total == 1
    assert lista.cuenta_id in cierre_mes._cuentas_del_cierre(s, cierre_mes.corte_del_periodo(periodo))


def test_imile_entrega_primero_y_la_app_despues_ya_entregado(
    sesion_lucg: Session,
    operacion: Actores,
    hoja_a: uuid.UUID,
    en_poder: EnPoder,  # noqa: F811
    registrar_salida: Salida,  # noqa: F811
    contexto: Contexto,
) -> None:
    """Orden inverso (ADR-032): el archivo de IMILE ya entregó el envío; la ENTREGA de la app se rechaza."""
    s = sesion_lucg
    lista = _imile_en_ruta(s, operacion, hoja_a, en_poder, registrar_salida, contexto)
    assert _imile_entrega(s, lista.envio_id, datetime.now(UTC) - timedelta(minutes=5)).conflicto is None
    assert estado_bulto(s, lista.bultos[0])[0] == "ENTREGADO"
    out = _procesar(s, contexto(hoja=None), _item(lista))
    assert (out.resultado, out.motivo) == ("rechazado", "YA_ENTREGADO")
    assert _eventos(s, lista.envio_id) == [] and _filas_evidencia(s, lista.envio_id) == []


# --- reintento del mismo día (D-03 de 3.4) -----------------------------------------------------------------


def test_reintento_mismo_dia_tras_la_novedad_entrega(
    api: TestClient,
    cabeceras_lectura: Callable[..., dict[str, str]],
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,
) -> None:
    """D-03: con la hoja EN_CURSO, la ENTREGA del mismo envío después de una novedad lleva CON_NOVEDAD →
    ENTREGADO, y el INTENTO_FALLIDO queda en el historial de `/envios/{id}`."""
    s = sesion_lucg
    lista = entrega_lista(bultos=2)
    ctx = contexto(hoja=None)
    novedad(s, ctx, lista)
    assert {estado_bulto(s, b)[0] for b in lista.bultos} == {"CON_NOVEDAD"}
    assert registrar_entrega(s, ctx, _item(lista)).resultado == "aceptado"
    assert {estado_bulto(s, b)[0] for b in lista.bultos} == {"ENTREGADO"}
    assert _envio(s, lista.envio_id)[0] == "ENTREGADO"
    r = api.get(f"/api/v1/envios/{lista.envio_id}", headers=cabeceras_lectura(["coordinador"]))
    assert r.status_code == 200, r.text
    tipos = [ev["tipo"] for ev in r.json()["eventos"]]
    assert tipos.count("INTENTO_FALLIDO") == 2 and tipos.count("INTENTO_EXITOSO") == 2
