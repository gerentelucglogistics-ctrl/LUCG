"""Regreso del vehículo: la hoja pasa a CERRADA (fase 3.4, D-12, D-14, R34; ADR-033 §9).

Espejo de la salida: quién recibe (la sesión), la hora del servidor y la del dispositivo y el kilometraje
opcional. Exige la hoja EN_CURSO y ningún bulto sin resolver; desasigna en la misma transacción lo asignado
que nunca se recogió (DESASIGNADO por `registrar_evento`). La legalización pendiente no lo impide y se hace
después, sobre la hoja CERRADA. Con la hoja CERRADA, lo que sube del teléfono se rechaza HOJA_CERRADA.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.modules.hojas_ruta import hojas
from app.modules.hojas_ruta.cierre import (
    confirmar_faltante,
    legalizar,
    registrar_regreso,
    resumen_cierre,
    retornar,
)
from app.modules.hojas_ruta.descarga import instantanea
from app.modules.hojas_ruta.esquemas import SalidaIn
from app.modules.hojas_ruta.esquemas_cierre import FaltanteIn, LegalizacionIn, RegresoIn, RetornoIn
from app.modules.sync.esquemas import ItemSyncIn
from app.modules.sync.servicio import _procesar
from tests.entregas.conftest import (  # noqa: F401 (fixtures de pytest)
    EnPoder,
    EntregaLista,
    FabricaEntrega,
    en_poder,
    entrega_lista,
    entregar,
    registrar_salida,
)
from tests.envios.conftest import Actores, comparar_con_derivacion
from tests.fabricas_rutas import ActoresRutas
from tests.hojas_ruta.conftest import Cabeceras
from tests.hojas_ruta.test_legalizacion import cobro_en_hoja
from tests.novedades.conftest import item_novedad, novedad
from tests.sync.conftest import (  # noqa: F401 (fixtures de pytest)
    Asignados,
    Contexto,
    asignados,
    contexto,
    contexto_coordinador,
    cuenta_directo,
    hoja_a,
    hoja_ayer_a,
    hoja_b,
    operacion,
    principal_de,
)

URL = "/api/v1/hojas-ruta"
AHORA = datetime.now(UTC)
_CON_RECAUDO = {"recaudo_permitido": True}


@pytest.fixture
def coordinador(principal_de: Callable[..., Principal]) -> Principal:  # noqa: F811
    return principal_de("coordinador")


@pytest.fixture
def bodega(principal_de: Callable[..., Principal]) -> Principal:  # noqa: F811
    return principal_de("bodega")


def _clave() -> str:
    return str(uuid.uuid4())


def _regreso(
    s: Session, p: Principal, hoja: uuid.UUID, km: int | None = None, clave: str | None = None
) -> Any:
    return registrar_regreso(s, p, hoja, RegresoIn(km=km, hora_dispositivo=AHORA), clave or _clave())


def _faltante(s: Session, p: Principal, hoja: uuid.UUID, bulto: uuid.UUID) -> None:
    confirmar_faltante(s, p, hoja, FaltanteIn(bulto_id=bulto, observacion="No volvió"), _clave())


def _bulto(s: Session, bulto: uuid.UUID) -> tuple[str, uuid.UUID | None]:
    f = s.execute(text("select estado::text, hoja_ruta_id from app.bultos where id = :b"), {"b": bulto}).one()
    return f[0], f[1]


def _hoja(s: Session, hoja: uuid.UUID) -> dict[str, Any]:
    fila = s.execute(text("select * from app.hojas_ruta where id = :h"), {"h": hoja}).mappings().one()
    return dict(fila)


def _tipos(s: Session, bulto: uuid.UUID) -> list[str]:
    filas = s.execute(
        text("select tipo::text from app.eventos where bulto_id = :b order by hora_servidor, id"),
        {"b": bulto},
    )
    return list(filas.scalars())


def _resuelta(
    s: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,  # noqa: F811
    coordinador: Principal,
) -> tuple[EntregaLista, EntregaLista]:
    """Hoja de hoy del repartidor A EN_CURSO con un envío entregado y otro FALTANTE (todo resuelto)."""
    entregado = entrega_lista(bultos=1)
    entregar(s, contexto(hoja=None), entregado)
    faltante = entrega_lista(bultos=1)
    _faltante(s, coordinador, faltante.hoja_id, faltante.bultos[0])
    return entregado, faltante


# --- el regreso -------------------------------------------------------------------------------------------


def test_regreso_cierra_la_hoja_y_desasigna_lo_no_recogido(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,  # noqa: F811
    asignados: Asignados,  # noqa: F811
    coordinador: Principal,
    bodega: Principal,
    actores: ActoresRutas,
) -> None:
    s = sesion_lucg
    _, faltante = _resuelta(s, entrega_lista, contexto, coordinador)
    hoja = faltante.hoja_id
    sin_recoger = asignados(hoja, n=1)
    assert resumen_cierre(s, coordinador, hoja).puede_cerrar is True

    out = _regreso(s, bodega, hoja, km=150)
    assert out.estado == "CERRADA"
    assert out.regreso_km == 150 and out.regreso_recibido_por == actores.bodega
    assert out.regreso_recibido_por_nombre
    assert out.regreso_en is not None and out.regreso_hora_dispositivo == AHORA
    assert out.asignados == []
    h = _hoja(s, hoja)
    assert (h["estado"], h["regreso_recibido_por"], h["regreso_km"]) == ("CERRADA", actores.bodega, 150)
    # Q4: el asignado que nunca se recogió queda disponible para otra hoja, por DESASIGNADO.
    b = sin_recoger.bultos[0]
    assert _bulto(s, b) == ("DISPONIBLE_ASIGNACION", None)
    assert _tipos(s, b)[-1] == "DESASIGNADO"
    desasignado = s.execute(
        text("select payload, actor_id from app.eventos where bulto_id = :b and tipo = 'DESASIGNADO'"),
        {"b": b},
    ).one()
    assert desasignado.payload["hoja_ruta_id"] == str(hoja) and desasignado.actor_id == actores.bodega
    comparar_con_derivacion(s, sin_recoger.envio_id)
    # La auditoría registra quién y el antes y después, sin nombres.
    auditoria = s.execute(
        text(
            "select actor_id, valor_anterior as antes, valor_nuevo as despues from app.auditoria"
            " where objeto = 'hojas_ruta' and objeto_id = :h and accion = 'HOJA_REGRESO'"
        ),
        {"h": hoja},
    ).one()
    assert auditoria.actor_id == actores.bodega
    assert auditoria.antes == {"estado": "EN_CURSO"}
    assert auditoria.despues["estado"] == "CERRADA" and auditoria.despues["km"] == 150
    # El detalle muestra el regreso junto a la salida (R34).
    detalle = hojas.detalle_hoja(s, coordinador, hoja)
    assert detalle.estado == "CERRADA" and detalle.regreso_en == out.regreso_en
    assert detalle.salida_en is not None


def test_regreso_con_un_bulto_sin_resolver_es_cierre_con_pendientes(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,  # noqa: F811
    coordinador: Principal,
) -> None:
    """Un bulto CON_NOVEDAD sin retornar: 409 con la cantidad y la hoja sigue EN_CURSO."""
    s = sesion_lucg
    _, faltante = _resuelta(s, entrega_lista, contexto, coordinador)
    con_novedad = entrega_lista(bultos=1)
    novedad(s, contexto(hoja=None), con_novedad)
    with pytest.raises(ErrorDominio) as exc:
        _regreso(s, coordinador, faltante.hoja_id)
    assert (exc.value.codigo, exc.value.status, exc.value.extra) == (
        "CIERRE_CON_PENDIENTES",
        409,
        {"pendientes": 1},
    )
    assert _hoja(s, faltante.hoja_id)["estado"] == "EN_CURSO"
    assert resumen_cierre(s, coordinador, faltante.hoja_id).puede_cerrar is False


def _hoja_con_salida_km(
    s: Session,
    asignados: Asignados,  # noqa: F811
    en_poder: EnPoder,  # noqa: F811
    coordinador: Principal,
    hoja: uuid.UUID,
    km: int,
) -> None:
    """Salida de la hoja con `km` y el único bulto confirmado FALTANTE (todo resuelto)."""
    e = asignados(hoja, n=1)
    en_poder(hoja, e.bultos)
    hojas.registrar_salida(s, coordinador, hoja, SalidaIn(km=km, hora_dispositivo=AHORA), _clave())
    _faltante(s, coordinador, hoja, e.bultos[0])


def test_regreso_km_menor_que_la_salida(
    sesion_lucg: Session,
    asignados: Asignados,  # noqa: F811
    en_poder: EnPoder,  # noqa: F811
    coordinador: Principal,
    hoja_a: uuid.UUID,  # noqa: F811
) -> None:
    s = sesion_lucg
    _hoja_con_salida_km(s, asignados, en_poder, coordinador, hoja_a, 120)
    with pytest.raises(ErrorDominio) as exc:
        _regreso(s, coordinador, hoja_a, km=100)
    assert (exc.value.codigo, exc.value.status) == ("KM_REGRESO_INVALIDO", 422)
    assert _hoja(s, hoja_a)["estado"] == "EN_CURSO"
    assert _regreso(s, coordinador, hoja_a, km=120).regreso_km == 120


def test_regreso_sin_km_es_valido(
    sesion_lucg: Session,
    asignados: Asignados,  # noqa: F811
    en_poder: EnPoder,  # noqa: F811
    coordinador: Principal,
    hoja_a: uuid.UUID,  # noqa: F811
) -> None:
    s = sesion_lucg
    _hoja_con_salida_km(s, asignados, en_poder, coordinador, hoja_a, 120)
    out = _regreso(s, coordinador, hoja_a)
    assert out.estado == "CERRADA" and out.regreso_km is None


def test_regreso_hoja_abierta_es_hoja_no_en_curso(
    sesion_lucg: Session,
    coordinador: Principal,
    hoja_b: uuid.UUID,  # noqa: F811
) -> None:
    with pytest.raises(ErrorDominio) as exc:
        _regreso(sesion_lucg, coordinador, hoja_b)
    assert (exc.value.codigo, exc.value.status) == ("HOJA_NO_EN_CURSO", 409)


def test_regreso_dos_veces(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,  # noqa: F811
    coordinador: Principal,
) -> None:
    """Otra clave → HOJA_CERRADA; la misma clave → la misma hoja, sin otra auditoría."""
    s = sesion_lucg
    _, faltante = _resuelta(s, entrega_lista, contexto, coordinador)
    clave = _clave()
    primera = _regreso(s, coordinador, faltante.hoja_id, km=10, clave=clave)
    with pytest.raises(ErrorDominio) as exc:
        _regreso(s, coordinador, faltante.hoja_id, km=10)
    assert (exc.value.codigo, exc.value.status) == ("HOJA_CERRADA", 409)
    reenvio = _regreso(s, coordinador, faltante.hoja_id, km=10, clave=clave)
    # `calculado_en` es la hora de cada lectura: el reenvío relee la hoja.
    assert reenvio.model_dump(exclude={"calculado_en"}) == primera.model_dump(exclude={"calculado_en"})
    cuantas = s.execute(
        text("select count(*) from app.auditoria where objeto_id = :h and accion = 'HOJA_REGRESO'"),
        {"h": faltante.hoja_id},
    ).scalar_one()
    assert cuantas == 1


# --- recaudo: no bloquea el regreso (D-14) ----------------------------------------------------------------


def test_legalizar_despues_del_regreso_con_la_hoja_cerrada(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,  # noqa: F811
    coordinador: Principal,
) -> None:
    """D-14: el regreso pasa con recaudo COBRADO sin legalizar; después se legaliza sobre la hoja CERRADA."""
    s = sesion_lucg
    cobrada = entrega_lista(bultos=1, reglas=_CON_RECAUDO, monto_recaudo=Decimal("10000"))
    entregar(s, contexto(hoja=None), cobrada, recaudo="10000")
    _regreso(s, coordinador, cobrada.hoja_id)
    assert resumen_cierre(s, coordinador, cobrada.hoja_id).recaudo_total == Decimal("10000")
    r = legalizar(s, coordinador, cobrada.hoja_id, LegalizacionIn(envios=[cobrada.envio_id]), _clave())
    assert [x.resultado for x in r.resultados] == ["LEGALIZADO"]
    assert r.en_poder_restante == Decimal(0)
    estado = s.execute(
        text("select estado_recaudo::text from app.envios where id = :e"), {"e": cobrada.envio_id}
    ).scalar_one()
    assert estado == "LEGALIZADO"


def test_detalle_con_recaudo_en_poder_del_repartidor(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,  # noqa: F811
    coordinador: Principal,
    bodega: Principal,
    operacion: Actores,  # noqa: F811
    hoja_ayer_a: uuid.UUID,  # noqa: F811
) -> None:
    """La hoja CERRADA con 10 000 por legalizar y 20 000 de otra hoja del mismo repartidor → 30 000."""
    s = sesion_lucg
    hoy = entrega_lista(bultos=1, reglas=_CON_RECAUDO, monto_recaudo=Decimal("10000"))
    entregar(s, contexto(hoja=None), hoy, recaudo="10000")
    de_ayer = entrega_lista(bultos=1, reglas=_CON_RECAUDO, monto_recaudo=Decimal("20000"))
    cobro_en_hoja(s, operacion, de_ayer, hoja_ayer_a, "20000")
    _faltante(s, coordinador, hoy.hoja_id, de_ayer.bultos[0])  # resuelto; su cobro es de la hoja de ayer
    _regreso(s, coordinador, hoy.hoja_id)
    detalle = hojas.detalle_hoja(s, coordinador, hoy.hoja_id)
    assert detalle.estado == "CERRADA"
    assert detalle.recaudo_en_poder == Decimal("10000")
    assert detalle.recaudo_en_poder_repartidor == Decimal("30000")
    sin_ver = hojas.detalle_hoja(s, bodega, hoy.hoja_id)
    assert sin_ver.recaudo_en_poder is None and sin_ver.recaudo_en_poder_repartidor is None


# --- después del regreso (D-12) ---------------------------------------------------------------------------


def test_tras_el_regreso_la_descarga_trae_la_hoja_cerrada_y_lo_tardio_se_rechaza(
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,  # noqa: F811
    coordinador: Principal,
    bodega: Principal,
    principal_de: Callable[..., Principal],  # noqa: F811
) -> None:
    s = sesion_lucg
    _, faltante = _resuelta(s, entrega_lista, contexto, coordinador)
    hoja = faltante.hoja_id
    _regreso(s, coordinador, hoja)

    ruta = instantanea(s, principal_de("repartidor_a"))
    assert ruta.hoja is not None and ruta.hoja.id == hoja and ruta.hoja.estado == "CERRADA"

    ctx = contexto(hoja=None)
    out = _procesar(s, ctx, item_novedad(faltante)[0])
    assert (out.resultado, out.motivo) == ("rechazado", "HOJA_CERRADA")
    entrega = ItemSyncIn(
        id=uuid.uuid4(),
        tipo="ENTREGA",
        hora_dispositivo=AHORA,
        payload={
            "envio_id": str(faltante.envio_id),
            "bultos": [str(faltante.bultos[0])],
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
    out = _procesar(s, ctx, entrega)
    assert (out.resultado, out.motivo) == ("rechazado", "HOJA_CERRADA")
    assert _bulto(s, faltante.bultos[0])[0] == "FALTANTE"

    # El FALTANTE que aparece sigue admitido en el retorno de la hoja cerrada (plan 09).
    codigo = s.execute(
        text("select codigo from app.bultos where id = :b"), {"b": faltante.bultos[0]}
    ).scalar_one()
    r = retornar(s, bodega, hoja, RetornoIn(codigo=codigo, hora_dispositivo=AHORA), _clave())
    assert r.resultado == "RETORNADO"


# --- HTTP -------------------------------------------------------------------------------------------------


def test_regreso_por_http_bodega(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    entrega_lista: FabricaEntrega,  # noqa: F811
    contexto: Contexto,  # noqa: F811
    coordinador: Principal,
) -> None:
    _, faltante = _resuelta(sesion_lucg, entrega_lista, contexto, coordinador)
    cuerpo = {"km": 50, "hora_dispositivo": AHORA.isoformat()}
    r = api.post(f"{URL}/{faltante.hoja_id}/regreso", json=cuerpo, headers=cabeceras("bodega"))
    assert r.status_code == 200, r.text
    hoja = r.json()
    assert hoja["estado"] == "CERRADA" and hoja["regreso_km"] == 50
    assert hoja["regreso_recibido_por_nombre"] and hoja["regreso_en"]
    assert hoja["recaudo_en_poder_repartidor"] is None  # bodega no ve el dinero


def test_regreso_por_http_repartidor_403(
    api: TestClient,
    cabeceras: Cabeceras,
    hoja_a: uuid.UUID,  # noqa: F811
) -> None:
    cuerpo = {"hora_dispositivo": AHORA.isoformat()}
    r = api.post(f"{URL}/{hoja_a}/regreso", json=cuerpo, headers=cabeceras("repartidor_a"))
    assert r.status_code == 403, r.text


def test_regreso_km_negativo_422(api: TestClient, cabeceras: Cabeceras, hoja_a: uuid.UUID) -> None:  # noqa: F811
    cuerpo = {"km": -1, "hora_dispositivo": AHORA.isoformat()}
    r = api.post(f"{URL}/{hoja_a}/regreso", json=cuerpo, headers=cabeceras())
    assert r.status_code == 422, r.text
