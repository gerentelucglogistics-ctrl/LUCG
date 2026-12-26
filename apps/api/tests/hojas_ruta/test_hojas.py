"""Vida de la hoja de ruta en el servicio (fase 3.1, R34, R40; D-05, D-06, D-08, D-14..D-17; ADR-029).

Crear (vehículo por defecto, fechas, repartidor con usuario, unicidad, aptitud en la fecha de la hoja y el
orden de esas comprobaciones), cambiar el vehículo, registrar la salida (sin evento del envío), listar por
fecha y ver el detalle sin datos del destinatario. Todo corre en la transacción de `sesion_lucg` y se
revierte. Para la salida los bultos llegan a ASIGNADO y EN_PODER_REPARTIDOR con `registrar_evento` y los
payloads de ADR-029 §3 (los servicios de asignación y del repartidor son de planes siguientes).
"""

import json
import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta import hojas
from app.modules.hojas_ruta.esquemas import CambioVehiculoIn, HojaIn, SalidaIn
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.envios.conftest import nuevo_evento
from tests.fabricas import CONTEXTO_COORDINADOR, crear_cuenta
from tests.fabricas_bodega import crear_envio_bultos
from tests.fabricas_rutas import (
    ActoresRutas,
    crear_hoja,
    crear_repartidor_con_usuario,
    vehiculo_apto,
    vehiculo_rtm_sin_fecha,
    vehiculo_soat_vencido,
)

E = EstadoOperativo
T = TipoEvento


# --- ayudas --------------------------------------------------------------------------------------------


def _principal(usuario: uuid.UUID, rol: str) -> Principal:
    return Principal(user_id=str(usuario), org_tipo="lucg", org_id=None, roles=[rol])


def _coordinador(a: ActoresRutas) -> Principal:
    return _principal(a.coordinador, "coordinador")


def _bodega(a: ActoresRutas) -> Principal:
    return _principal(a.bodega, "bodega")


def _clave() -> str:
    return str(uuid.uuid4())


def _crear(s: Session, a: ActoresRutas, **datos: Any) -> Any:
    return hojas.crear_hoja(s, _coordinador(a), HojaIn(**datos), _clave())


def _error(info: pytest.ExceptionInfo[ErrorDominio], codigo: str, status: int = 409) -> ErrorDominio:
    assert (info.value.codigo, info.value.status) == (codigo, status)
    return info.value


def _auditoria(s: Session, hoja_id: uuid.UUID, accion: str) -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select actor_id, valor_anterior, valor_nuevo from app.auditoria"
            " where objeto = 'hojas_ruta' and objeto_id = :h and accion = :a"
        ),
        {"h": hoja_id, "a": accion},
    ).mappings()
    return [dict(f) for f in filas]


#: `calculado_en` es la hora de cada lectura y un reenvío relee la hoja: no se compara.
_HORA = {"calculado_en"}


def _hojas_de(s: Session, repartidor_id: uuid.UUID) -> int:
    return int(
        s.execute(
            text("select count(*) from app.hojas_ruta where repartidor_id = :r"), {"r": repartidor_id}
        ).scalar_one()
    )


def _con_bultos(
    s: Session, a: ActoresRutas, hoja_id: uuid.UUID, *, recibidos: int, asignados: int
) -> list[uuid.UUID]:
    """Envío de `recibidos + asignados` bultos asignados a la hoja (del repartidor A); los primeros
    `recibidos` pasan a EN_PODER_REPARTIDOR con el usuario del repartidor como actor (ADR-029 §3). Vuelve al
    contexto de la fixture (sin usuario): el servicio fijó el del coordinador y cada evento lleva su actor."""
    s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    h = s.execute(
        text("select vehiculo_id, repartidor_id from app.hojas_ruta where id = :h"), {"h": hoja_id}
    ).one()
    envio = crear_envio_bultos(s, crear_cuenta(s), n=recibidos + asignados, estado=E.DISPONIBLE_ASIGNACION)
    en_hoja = {"hoja_ruta_id": str(hoja_id), "vehiculo_id": str(h.vehiculo_id)}
    for b in envio.bultos:
        registrar_evento(
            s,
            nuevo_evento(
                T.ASIGNADO,
                ActorTipo.USUARIO,
                actor_id=a.coordinador,
                envio_id=envio.envio_id,
                bulto_id=b,
                payload=en_hoja | {"repartidor_id": str(h.repartidor_id)},
            ),
        )
    for b in envio.bultos[:recibidos]:
        registrar_evento(
            s,
            nuevo_evento(
                T.CUSTODIA_REPARTIDOR,
                ActorTipo.USUARIO,
                actor_id=a.repartidor_a.usuario_id,
                envio_id=envio.envio_id,
                bulto_id=b,
                payload=en_hoja,
            ),
        )
    return envio.bultos


def _eventos(s: Session) -> int:
    return int(s.execute(text("select count(*) from app.eventos")).scalar_one())


# --- crear ---------------------------------------------------------------------------------------------


def test_crear_sin_vehiculo_toma_el_por_defecto(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    hoja = _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id)
    assert hoja.estado == "ABIERTA"
    assert hoja.numero > 0
    assert hoja.fecha == hoy_bogota()
    assert hoja.vehiculo_id == a.vehiculo_a
    assert hoja.asignados == [] and hoja.recibidos == []
    (auditada,) = _auditoria(s, hoja.id, "HOJA_CREADA")
    assert auditada["actor_id"] == a.coordinador
    assert auditada["valor_nuevo"]["vehiculo_id"] == str(a.vehiculo_a)


def test_crear_con_vehiculo_y_fecha_futura(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    otro = vehiculo_apto(s, conductores=[a.repartidor_a.repartidor_id])
    fecha = hoy_bogota() + timedelta(days=7)
    hoja = _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id, vehiculo_id=otro, fecha=fecha)
    assert (hoja.vehiculo_id, hoja.fecha) == (otro, fecha)


@pytest.mark.parametrize("dias", [-1, 8])
def test_crear_con_fecha_fuera_de_rango(sesion_lucg: Session, actores: ActoresRutas, dias: int) -> None:
    s, a = sesion_lucg, actores
    with pytest.raises(ErrorDominio) as info:
        _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id, fecha=hoy_bogota() + timedelta(days=dias))
    _error(info, "FECHA_INVALIDA", 422)


def _ficha_sin_usuario(s: Session) -> uuid.UUID:
    ficha = s.execute(
        text(
            "insert into app.repartidores (nombre, nombre_normalizado, vinculacion, activo, documentos)"
            " values ('Repartidor de prueba sin usuario', :nn, 'POR_ENTREGA', true, '[]'::jsonb)"
            " returning id"
        ),
        {"nn": f"repartidor de prueba sin usuario {uuid.uuid4().hex[:8]}"},
    ).scalar_one()
    return uuid.UUID(str(ficha))


@pytest.mark.parametrize("caso", ["sin_usuario", "ficha_inactiva", "usuario_inactivo", "no_existe"])
def test_crear_para_repartidor_sin_usuario_activo(
    sesion_lucg: Session, actores: ActoresRutas, caso: str
) -> None:
    s, a = sesion_lucg, actores
    if caso == "sin_usuario":
        repartidor = _ficha_sin_usuario(s)
    elif caso == "no_existe":
        repartidor = uuid.uuid4()
    else:
        rep = crear_repartidor_con_usuario(s)
        repartidor = rep.repartidor_id
        if caso == "ficha_inactiva":
            s.execute(text("update app.repartidores set activo = false where id = :r"), {"r": repartidor})
        else:
            s.execute(
                text("update app.usuarios set estado = 'INACTIVO' where id = :u"), {"u": rep.usuario_id}
            )
    with pytest.raises(ErrorDominio) as info:
        _crear(s, a, repartidor_id=repartidor, vehiculo_id=a.vehiculo_a)
    _error(info, "REPARTIDOR_SIN_USUARIO")


def test_crear_sin_vehiculo_ni_por_defecto(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    rep = crear_repartidor_con_usuario(s)
    with pytest.raises(ErrorDominio) as info:
        _crear(s, a, repartidor_id=rep.repartidor_id)
    _error(info, "SIN_VEHICULO_POR_DEFECTO")


def test_crear_sin_vehiculo_con_hoja_existente_gana_la_unicidad(
    sesion_lucg: Session, actores: ActoresRutas
) -> None:
    """Sin vehiculo_id la unicidad va antes del por defecto: SIN_VEHICULO_POR_DEFECTO no tapa la hoja."""
    s, a = sesion_lucg, actores
    rep = crear_repartidor_con_usuario(s)
    existente = crear_hoja(
        s, repartidor_id=rep.repartidor_id, vehiculo_id=vehiculo_apto(s, conductores=[rep.repartidor_id])
    )
    with pytest.raises(ErrorDominio) as info:
        _crear(s, a, repartidor_id=rep.repartidor_id)
    err = _error(info, "HOJA_YA_EXISTE")
    assert err.extra == {"hoja_ruta_id": str(existente)}


def test_crear_dos_veces_con_claves_distintas(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    primera = _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id)
    with pytest.raises(ErrorDominio) as info:
        _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id, vehiculo_id=a.vehiculo_a)
    err = _error(info, "HOJA_YA_EXISTE")
    assert err.extra == {"hoja_ruta_id": str(primera.id)}
    assert _hojas_de(s, a.repartidor_a.repartidor_id) == 1


def test_crear_idempotente_con_la_misma_clave(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    clave, datos = _clave(), HojaIn(repartidor_id=a.repartidor_a.repartidor_id)
    primera = hojas.crear_hoja(s, _coordinador(a), datos, clave)
    segunda = hojas.crear_hoja(s, _coordinador(a), datos, clave)
    assert segunda.model_dump(exclude=_HORA) == primera.model_dump(exclude=_HORA)
    assert _hojas_de(s, a.repartidor_a.repartidor_id) == 1
    assert len(_auditoria(s, primera.id, "HOJA_CREADA")) == 1


# --- aptitud en la fecha de la hoja (D-15, D-16) ---------------------------------------------------------


def _caso_no_apto(s: Session, a: ActoresRutas, caso: str) -> tuple[uuid.UUID, uuid.UUID]:
    """(repartidor, vehículo) que falla solo por `caso`."""
    rep_a = a.repartidor_a.repartidor_id
    if caso == "SOAT_VENCIDO":
        return rep_a, vehiculo_soat_vencido(s, conductores=[rep_a])
    if caso == "RTM_SIN_FECHA":
        return rep_a, vehiculo_rtm_sin_fecha(s, conductores=[rep_a])
    if caso == "CONDUCTOR_NO_AUTORIZADO":
        return rep_a, vehiculo_apto(s)
    if caso == "LICENCIA_CATEGORIA":
        rep = crear_repartidor_con_usuario(s, categoria="B1")
        return rep.repartidor_id, vehiculo_apto(
            s, tipo="MOTO", categoria="A2", conductores=[rep.repartidor_id]
        )
    raise AssertionError(caso)


@pytest.mark.parametrize(
    "motivo", ["SOAT_VENCIDO", "RTM_SIN_FECHA", "LICENCIA_CATEGORIA", "CONDUCTOR_NO_AUTORIZADO"]
)
def test_crear_con_vehiculo_no_apto(sesion_lucg: Session, actores: ActoresRutas, motivo: str) -> None:
    s, a = sesion_lucg, actores
    repartidor, vehiculo = _caso_no_apto(s, a, motivo)
    with pytest.raises(ErrorDominio) as info:
        _crear(s, a, repartidor_id=repartidor, vehiculo_id=vehiculo)
    err = _error(info, "VEHICULO_NO_APTO")
    assert err.extra == {"motivos": [motivo]}
    assert _hojas_de(s, repartidor) == 0


def test_no_apto_se_evalua_en_la_fecha_de_la_hoja(sesion_lucg: Session, actores: ActoresRutas) -> None:
    """Un SOAT que vence mañana sirve hoy (el día del vencimiento todavía sirve) y no pasado mañana."""
    s, a = sesion_lucg, actores
    rep = a.repartidor_a.repartidor_id
    manana = hoy_bogota() + timedelta(days=1)
    vehiculo = vehiculo_apto(s, soat_vence=manana, conductores=[rep])
    hoja = _crear(s, a, repartidor_id=rep, vehiculo_id=vehiculo, fecha=manana)
    assert hoja.fecha == manana
    with pytest.raises(ErrorDominio) as info:
        _crear(s, a, repartidor_id=rep, vehiculo_id=vehiculo, fecha=manana + timedelta(days=1))
    assert _error(info, "VEHICULO_NO_APTO").extra == {"motivos": ["SOAT_VENCIDO"]}


def test_licencia_por_vencer_avisa_sin_bloquear(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    rep = crear_repartidor_con_usuario(s, vence=hoy_bogota() + timedelta(days=10))
    vehiculo = vehiculo_apto(s, por_defecto=rep.repartidor_id)
    hoja = _crear(s, a, repartidor_id=rep.repartidor_id)
    assert hoja.vehiculo_id == vehiculo
    assert "LICENCIA_POR_VENCER" in [av.codigo for av in hoja.avisos]


def test_vehiculo_no_apto_gana_a_la_hoja_existente(sesion_lucg: Session, actores: ActoresRutas) -> None:
    """Con vehiculo_id la aptitud va antes de la unicidad (la usan los e2e y la compuerta)."""
    s, a = sesion_lucg, actores
    rep = a.repartidor_a.repartidor_id
    crear_hoja(s, repartidor_id=rep, vehiculo_id=a.vehiculo_a)
    with pytest.raises(ErrorDominio) as info:
        _crear(s, a, repartidor_id=rep, vehiculo_id=vehiculo_soat_vencido(s, conductores=[rep]))
    assert _error(info, "VEHICULO_NO_APTO").extra == {"motivos": ["SOAT_VENCIDO"]}


def test_crear_con_vehiculo_inexistente(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    with pytest.raises(ErrorDominio) as info:
        _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id, vehiculo_id=uuid.uuid4())
    _error(info, "VEHICULO_NO_ENCONTRADO", 404)


# --- cambiar el vehículo (D-06) --------------------------------------------------------------------------


def test_cambiar_vehiculo_apto_queda_auditado(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    hoja = _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id)
    otro = vehiculo_apto(s, conductores=[a.repartidor_a.repartidor_id])
    cambiada = hojas.cambiar_vehiculo(
        s, _coordinador(a), hoja.id, CambioVehiculoIn(vehiculo_id=otro), _clave()
    )
    assert cambiada.vehiculo_id == otro
    (auditada,) = _auditoria(s, hoja.id, "HOJA_VEHICULO_CAMBIADO")
    assert auditada["valor_anterior"] == {"vehiculo_id": str(a.vehiculo_a)}
    assert auditada["valor_nuevo"] == {"vehiculo_id": str(otro)}


def test_cambiar_al_mismo_vehiculo_no_audita(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    hoja = _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id)
    igual = hojas.cambiar_vehiculo(
        s, _coordinador(a), hoja.id, CambioVehiculoIn(vehiculo_id=a.vehiculo_a), _clave()
    )
    assert igual.vehiculo_id == a.vehiculo_a
    assert _auditoria(s, hoja.id, "HOJA_VEHICULO_CAMBIADO") == []


def test_cambiar_a_vehiculo_no_apto(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    hoja = _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id)
    vencido = vehiculo_soat_vencido(s, conductores=[a.repartidor_a.repartidor_id])
    with pytest.raises(ErrorDominio) as info:
        hojas.cambiar_vehiculo(s, _coordinador(a), hoja.id, CambioVehiculoIn(vehiculo_id=vencido), _clave())
    assert _error(info, "VEHICULO_NO_APTO").extra == {"motivos": ["SOAT_VENCIDO"]}


def test_cambiar_vehiculo_en_curso(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    hoja = crear_hoja(
        s, repartidor_id=a.repartidor_a.repartidor_id, vehiculo_id=a.vehiculo_a, estado="EN_CURSO"
    )
    otro = vehiculo_apto(s, conductores=[a.repartidor_a.repartidor_id])
    with pytest.raises(ErrorDominio) as info:
        hojas.cambiar_vehiculo(s, _coordinador(a), hoja, CambioVehiculoIn(vehiculo_id=otro), _clave())
    _error(info, "HOJA_NO_ABIERTA")


def test_cambiar_vehiculo_de_hoja_inexistente(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    with pytest.raises(ErrorDominio) as info:
        hojas.cambiar_vehiculo(
            s, _coordinador(a), uuid.uuid4(), CambioVehiculoIn(vehiculo_id=a.vehiculo_a), _clave()
        )
    _error(info, "HOJA_NO_ENCONTRADA", 404)


# --- salida (D-17) ---------------------------------------------------------------------------------------


def test_salida_sin_bultos_recibidos(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    hoja = _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id)
    _con_bultos(s, a, hoja.id, recibidos=0, asignados=2)
    with pytest.raises(ErrorDominio) as info:
        hojas.registrar_salida(s, _bodega(a), hoja.id, SalidaIn(), _clave())
    _error(info, "SALIDA_SIN_BULTOS")


def test_salida_con_un_recibido_y_dos_asignados(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    hoja = _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id)
    _con_bultos(s, a, hoja.id, recibidos=1, asignados=2)
    eventos_antes = _eventos(s)
    salida = hojas.registrar_salida(
        s, _bodega(a), hoja.id, SalidaIn(km=12345, hora_dispositivo="2026-12-12T13:00:00Z"), _clave()
    )
    assert salida.estado == "EN_CURSO"
    assert salida.salida_autorizada_por == a.bodega
    assert salida.salida_en is not None
    assert salida.salida_km == 12345
    assert salida.salida_hora_dispositivo is not None
    assert (len(salida.asignados), len(salida.recibidos)) == (2, 1)
    avisos = {av.codigo: av.cantidad for av in salida.avisos}
    assert avisos["ASIGNADOS_SIN_RECIBIR"] == 2
    assert _eventos(s) == eventos_antes, "la salida no es evento del envío (D-17)"
    (auditada,) = _auditoria(s, hoja.id, "HOJA_SALIDA")
    assert auditada["actor_id"] == a.bodega
    assert auditada["valor_nuevo"]["asignados_sin_recibir"] == 2


def test_salida_dos_veces(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    hoja = _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id)
    _con_bultos(s, a, hoja.id, recibidos=1, asignados=0)
    hojas.registrar_salida(s, _bodega(a), hoja.id, SalidaIn(), _clave())
    with pytest.raises(ErrorDominio) as info:
        hojas.registrar_salida(s, _coordinador(a), hoja.id, SalidaIn(), _clave())
    _error(info, "SALIDA_YA_REGISTRADA")


def test_salida_idempotente_con_la_misma_clave(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    hoja = _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id)
    _con_bultos(s, a, hoja.id, recibidos=1, asignados=1)
    clave = _clave()
    primera = hojas.registrar_salida(s, _bodega(a), hoja.id, SalidaIn(km=5), clave)
    segunda = hojas.registrar_salida(s, _bodega(a), hoja.id, SalidaIn(km=5), clave)
    assert segunda.model_dump(exclude=_HORA) == primera.model_dump(exclude=_HORA)
    assert len(_auditoria(s, hoja.id, "HOJA_SALIDA")) == 1


def test_salida_de_hoja_de_un_dia_pasado(sesion_lucg: Session, actores: ActoresRutas) -> None:
    """WR-04 (revisión 3.1; P6 y §4 de ADR-029): una hoja de un día pasado no sale; si saliera, la aptitud se
    evaluaría en su fecha y no en la de la salida."""
    s, a = sesion_lucg, actores
    ayer = crear_hoja(
        s,
        repartidor_id=a.repartidor_a.repartidor_id,
        vehiculo_id=a.vehiculo_a,
        fecha=hoy_bogota() - timedelta(days=1),
    )
    with pytest.raises(ErrorDominio) as info:
        hojas.registrar_salida(s, _bodega(a), ayer, SalidaIn(), _clave())
    _error(info, "FECHA_INVALIDA", 422)


def test_salida_reevalua_la_aptitud(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    hoja = _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id)
    _con_bultos(s, a, hoja.id, recibidos=1, asignados=0)
    s.execute(
        text("update app.vehiculos set soat_vence = :d where id = :v"),
        {"d": hoy_bogota() - timedelta(days=1), "v": a.vehiculo_a},
    )
    with pytest.raises(ErrorDominio) as info:
        hojas.registrar_salida(s, _bodega(a), hoja.id, SalidaIn(), _clave())
    assert _error(info, "VEHICULO_NO_APTO").extra == {"motivos": ["SOAT_VENCIDO"]}


# --- lista y detalle -------------------------------------------------------------------------------------


def test_listar_hojas_del_dia_con_conteos(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    hoja_a = _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id)
    hoja_b = _crear(s, a, repartidor_id=a.repartidor_b.repartidor_id)
    _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id, fecha=hoy_bogota() + timedelta(days=1))
    _con_bultos(s, a, hoja_a.id, recibidos=1, asignados=2)
    lista = {h.id: h for h in hojas.listar_hojas(s, _bodega(a), None)}
    assert {hoja_a.id, hoja_b.id} <= set(lista)
    assert (lista[hoja_a.id].asignados, lista[hoja_a.id].recibidos) == (2, 1)
    assert (lista[hoja_b.id].asignados, lista[hoja_b.id].recibidos) == (0, 0)
    assert all(h.fecha == hoy_bogota() for h in lista.values())
    manana = hojas.listar_hojas(s, _bodega(a), hoy_bogota() + timedelta(days=1))
    assert [h.repartidor_id for h in manana if h.repartidor_id in {a.repartidor_a.repartidor_id}] == [
        a.repartidor_a.repartidor_id
    ]


def test_listar_hojas_sin_cerrar_de_dias_anteriores(sesion_lucg: Session, actores: ActoresRutas) -> None:
    """Pitfall 5: la hoja EN_CURSO de ayer (espera un FALTANTE) se ve; la de hoy, la ABIERTA de ayer y la
    CERRADA de antier no."""
    s, a = sesion_lucg, actores
    ayer = hoy_bogota() - timedelta(days=1)
    ra, rb = a.repartidor_a.repartidor_id, a.repartidor_b.repartidor_id
    pendiente = crear_hoja(s, repartidor_id=ra, vehiculo_id=a.vehiculo_a, fecha=ayer, estado="EN_CURSO")
    de_hoy = crear_hoja(s, repartidor_id=ra, vehiculo_id=a.vehiculo_a, estado="EN_CURSO")
    abierta_ayer = crear_hoja(s, repartidor_id=rb, vehiculo_id=a.vehiculo_b, fecha=ayer)
    cerrada = crear_hoja(
        s, repartidor_id=rb, vehiculo_id=a.vehiculo_b, fecha=ayer - timedelta(days=1), estado="CERRADA"
    )
    lista = hojas.listar_hojas(s, _bodega(a), None, sin_cerrar=True)
    ids = {h.id for h in lista}
    assert pendiente in ids
    assert not ids & {de_hoy, abierta_ayer, cerrada}
    assert all(h.estado == "EN_CURSO" and h.fecha < hoy_bogota() for h in lista)
    assert all(h.recaudo_en_poder is None for h in lista)  # bodega no tiene recaudo.ver (T-3.4-21)
    con_recaudo = hojas.listar_hojas(s, _coordinador(a), None, sin_cerrar=True)
    assert next(h for h in con_recaudo if h.id == pendiente).recaudo_en_poder is not None


def test_detalle_sin_datos_del_destinatario(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    hoja = _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id)
    bultos = _con_bultos(s, a, hoja.id, recibidos=1, asignados=2)
    detalle = hojas.detalle_hoja(s, _bodega(a), hoja.id)
    assert {b.bulto_id for b in detalle.asignados + detalle.recibidos} == set(bultos)
    recibido = detalle.recibidos[0]
    assert recibido.estado == E.EN_PODER_REPARTIDOR
    assert recibido.posicion == "1 de 3"
    assert recibido.guia.startswith("LUCG")
    assert recibido.codigo_mostrado
    assert recibido.cuenta
    texto = json.dumps(detalle.model_dump(mode="json")).lower()
    for prohibido in ("destinatario", "telefono", "direccion"):
        assert prohibido not in texto


def test_detalle_avisa_sin_municipios(sesion_lucg: Session, actores: ActoresRutas) -> None:
    s, a = sesion_lucg, actores
    sin = _crear(s, a, repartidor_id=a.repartidor_a.repartidor_id)
    assert "SIN_MUNICIPIOS" in [av.codigo for av in hojas.detalle_hoja(s, _bodega(a), sin.id).avisos]
    rep = crear_repartidor_con_usuario(s, municipios=["05045"])
    vehiculo_apto(s, por_defecto=rep.repartidor_id)
    con = _crear(s, a, repartidor_id=rep.repartidor_id)
    assert "SIN_MUNICIPIOS" not in [av.codigo for av in con.avisos]


def test_detalle_de_hoja_inexistente(sesion_lucg: Session, actores: ActoresRutas) -> None:
    with pytest.raises(ErrorDominio) as info:
        hojas.detalle_hoja(sesion_lucg, _bodega(actores), uuid.uuid4())
    _error(info, "HOJA_NO_ENCONTRADA", 404)
