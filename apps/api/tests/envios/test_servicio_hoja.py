"""Hoja vigente del bulto en la proyección (ADR-029 §2, regla 3; fase 3.1).

`registrar_evento` escribe `app.bultos.hoja_ruta_id` en el mismo UPDATE de la proyección, con
`app.evento_en_curso` (el trigger 0021 lo acepta), y la lee al bloquear el envío. Los payloads de ruta los
valida `_validar_rutas` (plan 07, `test_validar_rutas.py`).
"""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.errores import HojaInvalida
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from tests.envios.conftest import (
    UBICACION,
    Actores,
    HojaPrueba,
    bultos_detalle,
    comparar_con_derivacion,
    crear_hoja_ruta,
    datos_envio,
    de_usuario,
    envio_dos_bultos,
    nuevo_evento,
    payload_bodega,
    payload_rutas,
    zona_de_catalogo,
)
from tests.fabricas import crear_cuenta

_T = TipoEvento


@pytest.fixture
def hoja(sesion_lucg: Session, actores: Actores) -> HojaPrueba:
    return crear_hoja_ruta(sesion_lucg, actores["repartidor"])


def _hojas(s: Session, envio: uuid.UUID) -> list[uuid.UUID | None]:
    return [b["hoja_ruta_id"] for b in bultos_detalle(s, envio)]


def _registrar(s: Session, actores: Actores, tipo: TipoEvento, envio: uuid.UUID, **kw: object) -> None:
    registrar_evento(s, de_usuario(actores, tipo, envio_id=envio, **kw))


def _a_disponible(s: Session, actores: Actores) -> tuple[uuid.UUID, list[uuid.UUID]]:
    """Envío de dos bultos en DISPONIBLE_ASIGNACION (recibido por el conector y clasificado)."""
    envio, bultos = envio_dos_bultos(s, crear_cuenta(s))
    zona = zona_de_catalogo(s)
    _registrar(s, actores, _T.CLASIFICADO, envio, payload=payload_bodega(_T.CLASIFICADO, zona))
    return envio, bultos


def test_asignado_con_hoja_la_guarda_en_el_bulto(
    sesion_lucg: Session, actores: Actores, hoja: HojaPrueba
) -> None:
    envio, bultos = _a_disponible(sesion_lucg, actores)
    _registrar(
        sesion_lucg, actores, _T.ASIGNADO, envio, bulto_id=bultos[0], payload=payload_rutas(_T.ASIGNADO, hoja)
    )
    assert _hojas(sesion_lucg, envio) == [hoja.id, None]
    comparar_con_derivacion(sesion_lucg, envio)


def test_custodia_del_repartidor_conserva_la_hoja_y_desasignado_la_limpia(
    sesion_lucg: Session, actores: Actores, hoja: HojaPrueba
) -> None:
    envio, bultos = _a_disponible(sesion_lucg, actores)
    _registrar(sesion_lucg, actores, _T.ASIGNADO, envio, payload=payload_rutas(_T.ASIGNADO, hoja))
    assert _hojas(sesion_lucg, envio) == [hoja.id, hoja.id]

    recibe = nuevo_evento(
        _T.CUSTODIA_REPARTIDOR,
        ActorTipo.USUARIO,
        actor_id=actores["repartidor"],
        envio_id=envio,
        bulto_id=bultos[0],
        payload=payload_rutas(_T.CUSTODIA_REPARTIDOR, hoja),
    )
    registrar_evento(sesion_lucg, recibe)
    _registrar(
        sesion_lucg,
        actores,
        _T.DESASIGNADO,
        envio,
        bulto_id=bultos[1],
        payload=payload_rutas(_T.DESASIGNADO, hoja),
    )
    detalle = bultos_detalle(sesion_lucg, envio)
    assert [(b["estado"], b["hoja_ruta_id"]) for b in detalle] == [
        ("EN_PODER_REPARTIDOR", hoja.id),
        ("DISPONIBLE_ASIGNACION", None),
    ]
    comparar_con_derivacion(sesion_lucg, envio)


def test_asignado_sin_hoja_lo_rechaza_el_servicio(sesion_lucg: Session, actores: Actores) -> None:
    """ADR-029 §3: desde el plan 07 `registrar_evento` exige la hoja en ASIGNADO (HOJA_INVALIDA) y la hoja
    sigue nula. La tolerancia con lo sembrado en 2.2 sin payload (Pitfall 2) es de la derivación
    (`test_derivacion.py`), no del servicio."""
    envio, _ = _a_disponible(sesion_lucg, actores)
    with pytest.raises(HojaInvalida):
        _registrar(sesion_lucg, actores, _T.ASIGNADO, envio)
    assert _hojas(sesion_lucg, envio) == [None, None]
    comparar_con_derivacion(sesion_lucg, envio)


def test_envio_sin_eventos_de_ruta_no_cambia_la_hoja(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    guia = f"GUIA{uuid.uuid4().hex[:10].upper()}"
    r = registrar_evento(
        sesion_lucg,
        nuevo_evento(_T.IMILE_LLEGADA, ActorTipo.CONECTOR, ubicacion_id=UBICACION),
        envio_nuevo=datos_envio(cuenta, guia),
    )
    assert _hojas(sesion_lucg, r.envio_id) == [None]
    comparar_con_derivacion(sesion_lucg, r.envio_id)


def test_la_hoja_guardada_se_lee_al_bloquear(
    sesion_lucg: Session, actores: Actores, hoja: HojaPrueba
) -> None:
    """Un evento posterior que conserva la hoja (CORRECCION a EN_PODER_REPARTIDOR) parte de la hoja leída en
    `_bloquear`: si no la leyera, la proyección perdería la hoja al reescribir el bulto."""
    envio, bultos = _a_disponible(sesion_lucg, actores)
    _registrar(
        sesion_lucg, actores, _T.ASIGNADO, envio, bulto_id=bultos[0], payload=payload_rutas(_T.ASIGNADO, hoja)
    )
    correccion = {"estado_destino": "EN_PODER_REPARTIDOR", "motivo": "prueba de la hoja"}
    _registrar(sesion_lucg, actores, _T.CORRECCION, envio, bulto_id=bultos[0], payload=correccion)
    detalle = bultos_detalle(sesion_lucg, envio)
    assert (detalle[0]["estado"], detalle[0]["hoja_ruta_id"]) == ("EN_PODER_REPARTIDOR", hoja.id)
    comparar_con_derivacion(sesion_lucg, envio)


def test_cambiar_la_hoja_sin_evento_falla(sesion_lucg: Session, actores: Actores, hoja: HojaPrueba) -> None:
    """Regla 3: solo `registrar_evento` escribe la hoja (trigger 0021)."""
    envio, bultos = _a_disponible(sesion_lucg, actores)
    with pytest.raises(Exception, match="solo cambia con registrar_evento"):
        with sesion_lucg.begin_nested():
            sesion_lucg.execute(
                text("update app.bultos set hoja_ruta_id = :h where id = :b"), {"h": hoja.id, "b": bultos[0]}
            )
    assert _hojas(sesion_lucg, envio) == [None, None]
