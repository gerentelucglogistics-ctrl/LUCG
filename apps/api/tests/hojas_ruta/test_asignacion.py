"""Asignación por escaneo desde la consola (fase 3.1, R40, R34; D-07, D-09..D-13; ADR-029 §3).

Servicio directo (`leer_para_asignar`, `asignar`, `desasignar`, `mover`) con los usuarios reales de
`actores` (coordinador y bodega) y, por HTTP, los permisos y la idempotencia. La lectura nunca escribe; las
escrituras registran ASIGNADO / DESASIGNADO por `registrar_evento` con la hoja, su vehículo y su repartidor.
Los envíos se crean con las fábricas de bodega (eventos reales, nunca INSERT de eventos).
"""

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.modules.bodega.bloqueos import retener
from app.modules.bodega.esquemas import RetencionIn
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from app.modules.etiquetas.codigo import codigo_etiqueta
from app.modules.hojas_ruta.asignacion import asignar, desasignar, leer_para_asignar, mover
from app.modules.hojas_ruta.comun import NAMESPACE_RUTAS, hoja_sin_candado
from app.modules.hojas_ruta.esquemas import AsignacionIn, DesasignacionIn, MovimientoIn
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.envios.conftest import (
    UBICACION,
    Actores,
    bultos_detalle,
    comparar_con_derivacion,
    crear_actores,
    de_usuario,
    envio_dos_bultos,
    envio_imile_legado,
    hoja_de,
    llevar_a_novedad,
    nuevo_evento,
    payload_bodega,
    payload_rutas,
    registrar_salida_prueba,
    retornar_bulto,
    zona_de_catalogo,
)
from tests.fabricas import CONTEXTO_COORDINADOR, crear_contrato, crear_cuenta
from tests.fabricas_bodega import (
    EnvioBultos,
    crear_conteo,
    crear_envio_bultos,
    crear_rotulo_repetido,
    renglon_conteo,
)
from tests.fabricas_devoluciones import cancelar_por_devolver, sembrar_por_devolver
from tests.fabricas_rutas import (
    ActoresRutas,
    crear_hoja,
    crear_repartidor_con_usuario,
    vehiculo_apto,
)
from tests.hojas_ruta.conftest import Cabeceras
from tests.recepcion.conftest import crear_cuenta_relacion

E = EstadoOperativo
T = TipoEvento
AHORA = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)
URL = "/api/v1/hojas-ruta"


# --- fixtures y ayudas ----------------------------------------------------------------------------------


@pytest.fixture
def operacion(sesion_lucg: Session) -> Actores:
    """Actores de los envíos (bodega, repartidor, coordinador, superadministrador): los de las fábricas."""
    return crear_actores(sesion_lucg)


@pytest.fixture
def cuenta_directo(sesion_lucg: Session) -> uuid.UUID:
    """Cuenta DIRECTO (sin conector) ACTIVA con contrato vigente."""
    return crear_cuenta_relacion(sesion_lucg, "DIRECTO")


def _principal(actores: ActoresRutas, rol: str) -> Principal:
    return Principal(user_id=str(actores[rol]), org_tipo="lucg", org_id=None, roles=[rol])


@pytest.fixture
def coordinador(actores: ActoresRutas) -> Principal:
    return _principal(actores, "coordinador")


@pytest.fixture
def bodega(actores: ActoresRutas) -> Principal:
    return _principal(actores, "bodega")


@pytest.fixture
def hoja_a(sesion_lucg: Session, actores: ActoresRutas) -> uuid.UUID:
    """Hoja ABIERTA de hoy del repartidor A (sin municipios) con su vehículo por defecto (capacidad 30)."""
    return crear_hoja(
        sesion_lucg, repartidor_id=actores.repartidor_a.repartidor_id, vehiculo_id=actores.vehiculo_a
    )


@pytest.fixture
def hoja_b(sesion_lucg: Session, actores: ActoresRutas) -> uuid.UUID:
    """Hoja ABIERTA de hoy del repartidor B."""
    return crear_hoja(
        sesion_lucg, repartidor_id=actores.repartidor_b.repartidor_id, vehiculo_id=actores.vehiculo_b
    )


def _hoja_de_repartidor(
    s: Session, *, municipios: list[str] | None = None, capacidad: int = 30, estado: str = "ABIERTA"
) -> uuid.UUID:
    """Hoja de hoy de un repartidor nuevo con esos municipios y un vehículo apto de esa capacidad."""
    r = crear_repartidor_con_usuario(s, municipios=municipios or [])
    vehiculo = vehiculo_apto(s, capacidad=capacidad, por_defecto=r.repartidor_id)
    return crear_hoja(s, repartidor_id=r.repartidor_id, vehiculo_id=vehiculo, estado=estado)


def _disponible(s: Session, cuenta: uuid.UUID, operacion: Actores, *, n: int = 1, **kw: Any) -> EnvioBultos:
    return crear_envio_bultos(s, cuenta, n=n, estado=E.DISPONIBLE_ASIGNACION, actores=operacion, **kw)


def _guia(s: Session, envio_id: uuid.UUID) -> str:
    guia: str = s.execute(
        text("select guia_lucg from app.envios where id = :e"), {"e": envio_id}
    ).scalar_one()
    return guia


def _contexto_coordinador(s: Session) -> None:
    s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)


def _asignar_por_servicio(
    s: Session, operacion: Actores, envio_id: uuid.UUID, bulto_id: uuid.UUID, hoja_id: uuid.UUID
) -> None:
    """ASIGNADO directo por `registrar_evento` (preparación), con el payload de la hoja (ADR-029 §3). Vuelve
    antes al contexto de coordinador de la sesión (el servicio fija el del principal)."""
    _contexto_coordinador(s)
    h = hoja_sin_candado(s, hoja_id)
    payload = {
        "hoja_ruta_id": str(h.id),
        "vehiculo_id": str(h.vehiculo_id),
        "repartidor_id": str(h.repartidor_id),
    }
    registrar_evento(
        s, de_usuario(operacion, T.ASIGNADO, envio_id=envio_id, bulto_id=bulto_id, payload=payload)
    )


def _corregir(s: Session, operacion: Actores, envio_id: uuid.UUID, estado: E) -> None:
    """CORRECCION del coordinador al estado, con custodia BODEGA y sin zona (legado, D-10)."""
    payload = {
        "motivo": "Preparación de prueba de rutas",
        "estado_destino": estado.value,
        "custodia": {"tipo": "BODEGA", "id": str(UBICACION)},
    }
    registrar_evento(s, de_usuario(operacion, T.CORRECCION, envio_id=envio_id, payload=payload))


def _contar(s: Session, envio_id: uuid.UUID) -> tuple[int, int]:
    """(eventos del envío, filas de app.idempotencia)."""
    fila = s.execute(
        text(
            "select (select count(*) from app.eventos where envio_id = :e),"
            " (select count(*) from app.idempotencia)"
        ),
        {"e": envio_id},
    ).one()
    return int(fila[0]), int(fila[1])


def _fecha_limite(s: Session, envio_id: uuid.UUID) -> datetime:
    limite: datetime | None = s.execute(
        text("select fecha_limite from app.envios where id = :e"), {"e": envio_id}
    ).scalar_one()
    assert limite is not None, "el envío de prueba debe tener fecha límite"
    return limite


# --- lectura (D-09, D-12, D-13) --------------------------------------------------------------------------


def test_lectura_guia_de_un_bulto_asignable(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=f" {_guia(s, e.envio_id)} ")
    assert r.resultado == "ASIGNABLE"
    assert (r.bulto_id, r.envio_id, r.cuenta_id) == (e.bultos[0], e.envio_id, cuenta_directo)
    assert r.posicion == "1 de 1" and r.en_esta_hoja == "1 de 1" and r.ocupacion == "1 de 30"
    assert r.estado_bulto is E.DISPONIBLE_ASIGNACION
    assert r.municipio_codigo == "05045" and r.municipio and r.cuenta and r.codigo_mostrado
    assert r.movible is False and r.otra_hoja is None and r.candidatos == []
    assert not {"ZONA_FUERA", "SIN_ZONA", "CAPACIDAD_SUPERADA", "OTRA_HOJA"} & set(r.avisos)


def test_lectura_segundo_bulto_cuenta_los_del_envio_en_la_hoja(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion, n=3)
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[0], hoja_a)
    r = leer_para_asignar(s, bodega, hoja_a, codigo=e.codigos[1])
    assert r.resultado == "ASIGNABLE" and r.bulto_id == e.bultos[1]
    assert r.posicion == "2 de 3" and r.en_esta_hoja == "2 de 3" and r.ocupacion == "2 de 30"


def test_lectura_rotulo_repetido_es_ambiguo(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    codigo, envios = crear_rotulo_repetido(sesion_lucg, cuenta_directo, actores=operacion)
    r = leer_para_asignar(sesion_lucg, coordinador, hoja_a, codigo=codigo)
    assert r.resultado == "AMBIGUO" and r.bulto_id is None
    assert {c.envio_id for c in r.candidatos} == set(envios)
    assert all(c.admite_etiqueta for c in r.candidatos)


def test_lectura_imile_ambiguo_no_ofrece_etiqueta(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    codigo = f"IMI{uuid.uuid4().hex[:8].upper()}"
    for _ in range(2):
        envio_imile_legado(sesion_lucg, cuenta_imile, [codigo])
    r = leer_para_asignar(sesion_lucg, coordinador, hoja_a, codigo=codigo)
    assert r.resultado == "AMBIGUO" and len(r.candidatos) == 2
    assert not any(c.admite_etiqueta for c in r.candidatos)


def test_lectura_imile_por_su_guia_es_asignable(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_imile: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    codigo = f"IMI{uuid.uuid4().hex[:8].upper()}"
    envio = envio_imile_legado(s, cuenta_imile, [codigo])
    payload = payload_bodega(T.CLASIFICADO, zona_de_catalogo(s))
    registrar_evento(s, de_usuario(operacion, T.CLASIFICADO, envio_id=envio, payload=payload))
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=codigo)
    assert r.resultado == "ASIGNABLE" and r.envio_id == envio
    assert r.codigo_mostrado == codigo and r.posicion == "1 de 1"
    assert r.candidatos == []


def test_lectura_guia_de_varios_bultos_con_codigo_propio_pide_el_rotulo(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    e = _disponible(sesion_lucg, cuenta_directo, operacion, n=3)
    r = leer_para_asignar(sesion_lucg, coordinador, hoja_a, codigo=_guia(sesion_lucg, e.envio_id))
    assert r.resultado == "LEER_CODIGO_BULTO" and r.bulto_id is None


def test_lectura_etiqueta_lucg_da_el_bulto_de_esa_posicion(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion, n=3, codigo_propio=False)
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=codigo_etiqueta(_guia(s, e.envio_id), 2))
    assert r.resultado == "ASIGNABLE" and r.bulto_id == e.bultos[1] and r.posicion == "2 de 3"


def test_lectura_codigo_inexistente_no_encontrado(
    sesion_lucg: Session, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    r = leer_para_asignar(sesion_lucg, coordinador, hoja_a, codigo=f"NOEXISTE{uuid.uuid4().hex[:8]}")
    assert r.resultado == "NO_ENCONTRADO"


def test_lectura_guia_sin_bultos_por_asignar_agotado(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion, n=2, codigo_propio=False)
    for b in e.bultos:
        _asignar_por_servicio(s, operacion, e.envio_id, b, hoja_a)
    assert leer_para_asignar(s, coordinador, hoja_a, codigo=_guia(s, e.envio_id)).resultado == "AGOTADO"


def test_lectura_retenido_con_el_motivo(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, estado=E.BLOQUEADO_BODEGA, actores=operacion)
    r = leer_para_asignar(sesion_lucg, coordinador, hoja_a, codigo=e.codigos[0])
    assert r.resultado == "RETENIDO" and r.motivo_retenido == "OTRO"
    assert r.estado_bulto is E.BLOQUEADO_BODEGA and r.avisos == []


def test_lectura_retenido_no_ubicado(
    sesion_lucg: Session,
    operacion: Actores,
    actores: ActoresRutas,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion, n=3)
    conteo = crear_conteo(s, actores.coordinador, [renglon_conteo(e, 1)])
    datos = RetencionIn.model_validate(
        {"bulto_id": e.bultos[1], "motivo": "NO_UBICADO", "conteo_id": conteo, "hora_dispositivo": AHORA}
    )
    retener(s, bodega, datos=datos, clave=str(uuid.uuid4()))
    r = leer_para_asignar(s, bodega, hoja_a, codigo=e.codigos[1])
    assert r.resultado == "RETENIDO" and r.motivo_retenido == "NO_UBICADO"


def test_lectura_recibido_sin_clasificar_no_asignable(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=operacion)
    r = leer_para_asignar(sesion_lucg, coordinador, hoja_a, codigo=e.codigos[0])
    assert r.resultado == "NO_ASIGNABLE" and r.estado_bulto is E.RECIBIDO_BODEGA
    assert r.avisos == [] and r.movible is False


def test_lectura_ya_en_esta_hoja(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion, n=2)
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[0], hoja_a)
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=e.codigos[0])
    assert r.resultado == "EN_ESTA_HOJA" and r.estado_bulto is E.ASIGNADO
    assert r.en_esta_hoja == "1 de 2" and r.ocupacion == "1 de 30" and r.movible is False


def test_lectura_en_otra_hoja_es_movible(
    sesion_lucg: Session,
    operacion: Actores,
    actores: ActoresRutas,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[0], hoja_b)
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=e.codigos[0])
    b = hoja_sin_candado(s, hoja_b)
    assert r.resultado == "EN_OTRA_HOJA" and r.movible is True and r.estado_bulto is E.ASIGNADO
    assert r.otra_hoja is not None
    assert (r.otra_hoja.hoja_ruta_id, r.otra_hoja.numero, r.otra_hoja.fecha) == (b.id, b.numero, b.fecha)
    assert r.otra_hoja.repartidor_nombre == b.repartidor_nombre
    assert actores.repartidor_b.repartidor_id == b.repartidor_id


def test_lectura_no_escribe(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    antes = _contar(s, e.envio_id)
    leer_para_asignar(s, coordinador, hoja_a, codigo=e.codigos[0])
    assert _contar(s, e.envio_id) == antes


def test_lectura_hoja_inexistente_404(sesion_lucg: Session, coordinador: Principal) -> None:
    from app.modules.hojas_ruta.errores import HojaNoEncontrada

    with pytest.raises(HojaNoEncontrada):
        leer_para_asignar(sesion_lucg, coordinador, uuid.uuid4(), codigo="CUALQUIERA")


# --- avisos que no bloquean (D-10, D-11) -----------------------------------------------------------------


def test_avisos_zona_fuera_de_los_municipios_del_repartidor(
    sesion_lucg: Session, operacion: Actores, cuenta_directo: uuid.UUID, coordinador: Principal
) -> None:
    s = sesion_lucg
    hoja = _hoja_de_repartidor(s, municipios=["05837"])  # Turbo; el envío es de Apartadó
    e = _disponible(s, cuenta_directo, operacion)
    r = leer_para_asignar(s, coordinador, hoja, codigo=e.codigos[0])
    assert r.resultado == "ASIGNABLE" and "ZONA_FUERA" in r.avisos


def test_avisos_municipio_del_repartidor_sin_zona_fuera(
    sesion_lucg: Session, operacion: Actores, cuenta_directo: uuid.UUID, coordinador: Principal
) -> None:
    s = sesion_lucg
    hoja = _hoja_de_repartidor(s, municipios=["05837", "05045"])
    e = _disponible(s, cuenta_directo, operacion)
    assert "ZONA_FUERA" not in leer_para_asignar(s, coordinador, hoja, codigo=e.codigos[0]).avisos


def test_avisos_repartidor_sin_municipios_no_compara(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    e = _disponible(sesion_lucg, cuenta_directo, operacion, municipio="05837")
    assert "ZONA_FUERA" not in leer_para_asignar(sesion_lucg, coordinador, hoja_a, codigo=e.codigos[0]).avisos


def test_avisos_envio_sin_zona(
    sesion_lucg: Session, operacion: Actores, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    envio, bultos = envio_dos_bultos(s, crear_cuenta(s))
    _corregir(s, operacion, envio, E.DISPONIBLE_ASIGNACION)
    codigo = s.execute(text("select codigo from app.bultos where id = :b"), {"b": bultos[0]}).scalar_one()
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=codigo)
    assert r.resultado == "ASIGNABLE" and "SIN_ZONA" in r.avisos


def test_avisos_vencido(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    ahora = _fecha_limite(s, e.envio_id) + timedelta(minutes=1)
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=e.codigos[0], ahora=ahora)
    assert r.resultado == "ASIGNABLE" and "VENCIDO" in r.avisos and "VENCE_HOY" not in r.avisos


def test_avisos_vence_hoy(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    limite = _fecha_limite(s, e.envio_id)
    inicio_del_dia = datetime.combine(limite.astimezone(BOGOTA).date(), time(0), tzinfo=BOGOTA)
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=e.codigos[0], ahora=inicio_del_dia)
    assert "VENCE_HOY" in r.avisos and "VENCIDO" not in r.avisos
    antes = leer_para_asignar(s, coordinador, hoja_a, codigo=e.codigos[0], ahora=limite - timedelta(days=2))
    assert not {"VENCE_HOY", "VENCIDO"} & set(antes.avisos)


def test_avisos_capacidad_superada_con_las_cifras(
    sesion_lucg: Session, operacion: Actores, cuenta_directo: uuid.UUID, coordinador: Principal
) -> None:
    s = sesion_lucg
    hoja = _hoja_de_repartidor(s, capacidad=2)
    e = _disponible(s, cuenta_directo, operacion, n=3)
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[0], hoja)
    segundo = leer_para_asignar(s, coordinador, hoja, codigo=e.codigos[1])
    assert segundo.ocupacion == "2 de 2" and "CAPACIDAD_SUPERADA" not in segundo.avisos
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[1], hoja)
    r = leer_para_asignar(s, coordinador, hoja, codigo=e.codigos[2])
    assert r.resultado == "ASIGNABLE" and "CAPACIDAD_SUPERADA" in r.avisos and r.ocupacion == "3 de 2"


def test_avisos_otros_bultos_en_la_hoja_de_otro_repartidor(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion, n=2)
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[0], hoja_b)
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=e.codigos[1])
    assert r.resultado == "ASIGNABLE" and "OTRA_HOJA" in r.avisos
    assert r.otra_hoja is not None and r.otra_hoja.hoja_ruta_id == hoja_b
    assert r.otra_hoja.repartidor_nombre == hoja_sin_candado(s, hoja_b).repartidor_nombre
    assert r.en_esta_hoja == "1 de 2" and r.movible is False


def test_avisos_entregados_no_ocupan_la_hoja_ni_dan_otra_hoja(
    sesion_lucg: Session,
    operacion: Actores,
    actores: ActoresRutas,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    """WR-02 (revisión 3.1): un bulto entregado conserva su hoja (ADR-029 §2) pero ya no ocupa el vehículo ni
    está pendiente: no cuenta en la ocupación ni en «N de M» del envío y no da OTRA_HOJA. Uno REPROGRAMADO
    sigue con el repartidor (custodia REPARTIDOR) y sí cuenta."""
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion, n=2)
    _en_poder(s, operacion, actores, e, hoja_a)
    _contexto_coordinador(s)
    for tipo in (T.RUTA_INICIADA, T.INTENTO_EXITOSO):
        _del_repartidor_a(s, actores, e, hoja_a, tipo)
    assert _bulto(s, e.bultos[0]) == ("ENTREGADO", hoja_a)

    otro = _disponible(s, cuenta_directo, operacion)
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=otro.codigos[0])
    assert r.resultado == "ASIGNABLE" and r.ocupacion == "1 de 30"
    hermano = leer_para_asignar(s, coordinador, hoja_b, codigo=e.codigos[1])
    assert "OTRA_HOJA" not in hermano.avisos and hermano.otra_hoja is None
    assert hermano.en_esta_hoja == "1 de 2" and hermano.ocupacion == "1 de 30"
    datos = AsignacionIn(bulto_id=otro.bultos[0], hora_dispositivo=AHORA)
    a = asignar(s, coordinador, hoja_a, datos, _clave())
    assert a.en_esta_hoja == 1

    _contexto_coordinador(s)
    reprogramado = _disponible(s, cuenta_directo, operacion, n=2)
    _reprogramado(s, operacion, actores, reprogramado, hoja_a)
    r = leer_para_asignar(s, coordinador, hoja_b, codigo=reprogramado.codigos[1])
    assert "OTRA_HOJA" in r.avisos
    assert leer_para_asignar(s, coordinador, hoja_a, codigo=reprogramado.codigos[1]).ocupacion == "3 de 30"


def test_avisos_varios_a_la_vez_no_bloquean(
    sesion_lucg: Session, operacion: Actores, cuenta_directo: uuid.UUID, coordinador: Principal
) -> None:
    s = sesion_lucg
    hoja = _hoja_de_repartidor(s, municipios=["05837"], capacidad=1)
    otro = _disponible(s, cuenta_directo, operacion)
    _asignar_por_servicio(s, operacion, otro.envio_id, otro.bultos[0], hoja)
    e = _disponible(s, cuenta_directo, operacion)
    ahora = _fecha_limite(s, e.envio_id) + timedelta(days=1)
    r = leer_para_asignar(s, coordinador, hoja, codigo=e.codigos[0], ahora=ahora)
    assert r.resultado == "ASIGNABLE"
    assert {"ZONA_FUERA", "VENCIDO", "CAPACIDAD_SUPERADA"} <= set(r.avisos)


# --- HTTP de la lectura ----------------------------------------------------------------------------------


def test_lectura_por_http_sin_clave(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    hoja_a: uuid.UUID,
) -> None:
    e = _disponible(sesion_lucg, cuenta_directo, operacion)
    cuerpo = {"codigo": e.codigos[0], "hora_dispositivo": AHORA.isoformat()}
    r = api.post(f"{URL}/{hoja_a}/lecturas", json=cuerpo, headers=cabeceras("bodega", clave=None))
    assert r.status_code == 200, r.text
    assert r.json()["resultado"] == "ASIGNABLE" and r.json()["bulto_id"] == str(e.bultos[0])


def test_lectura_repartidor_y_cuenta_403(
    api: TestClient,
    cabeceras: Cabeceras,
    cabeceras_lectura: Callable[..., dict[str, str]],
    hoja_a: uuid.UUID,
) -> None:
    cuerpo = {"codigo": "X", "hora_dispositivo": AHORA.isoformat()}
    for h in [cabeceras("repartidor", clave=None), cabeceras_lectura(["administrador"], org_tipo="cuenta")]:
        assert api.post(f"{URL}/{hoja_a}/lecturas", json=cuerpo, headers=h).status_code == 403


# --- escrituras: ayudas ----------------------------------------------------------------------------------


def _clave() -> str:
    return str(uuid.uuid4())


def _eventos_de(s: Session, bulto_id: uuid.UUID) -> list[dict[str, Any]]:
    """Eventos ASIGNADO / DESASIGNADO del bulto en orden de la derivación."""
    filas = s.execute(
        text(
            "select id, tipo::text as tipo, actor_id, ubicacion_id, payload, hora_servidor from app.eventos"
            " where bulto_id = :b and tipo in ('ASIGNADO', 'DESASIGNADO') order by hora_servidor, id"
        ),
        {"b": bulto_id},
    ).mappings()
    return [dict(f) for f in filas]


def _bulto(s: Session, bulto_id: uuid.UUID) -> tuple[str, uuid.UUID | None]:
    fila = s.execute(
        text("select estado::text, hoja_ruta_id from app.bultos where id = :b"), {"b": bulto_id}
    ).one()
    return fila[0], fila[1]


def _payload_asignado(s: Session, hoja_id: uuid.UUID) -> dict[str, str]:
    h = hoja_sin_candado(s, hoja_id)
    return {
        "hoja_ruta_id": str(h.id),
        "vehiculo_id": str(h.vehiculo_id),
        "repartidor_id": str(h.repartidor_id),
    }


def _codigo_error(exc: pytest.ExceptionInfo[ErrorDominio]) -> tuple[str, int]:
    return exc.value.codigo, exc.value.status


def _en_poder(
    s: Session, operacion: Actores, actores: ActoresRutas, e: EnvioBultos, hoja_id: uuid.UUID
) -> None:
    """El bulto 0 del envío ASIGNADO a la hoja del repartidor A y recibido por él (EN_PODER_REPARTIDOR)."""
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[0], hoja_id)
    h = hoja_sin_candado(s, hoja_id)
    payload = {"hoja_ruta_id": str(h.id), "vehiculo_id": str(h.vehiculo_id)}
    ev = nuevo_evento(
        T.CUSTODIA_REPARTIDOR,
        ActorTipo.USUARIO,
        actor_id=actores.repartidor_a.usuario_id,
        envio_id=e.envio_id,
        bulto_id=e.bultos[0],
        payload=payload,
    )
    registrar_evento(s, ev)


def _reprogramado(
    s: Session, operacion: Actores, actores: ActoresRutas, e: EnvioBultos, hoja_id: uuid.UUID
) -> None:
    """El bulto 0 recibido en la hoja por el repartidor A, en ruta, con un intento fallido y REPROGRAMADO: la
    hoja vigente se conserva (ADR-029 §2) y REPROGRAMADO admite un nuevo ASIGNADO. La novedad y la
    reprogramación las registra A con la hoja y su custodia (D-01, D-08 de 3.4), como la ruta."""
    _en_poder(s, operacion, actores, e, hoja_id)
    _contexto_coordinador(s)
    for tipo in (T.RUTA_INICIADA, T.INTENTO_FALLIDO, T.REPROGRAMADO):
        _del_repartidor_a(s, actores, e, hoja_id, tipo)
    assert _bulto(s, e.bultos[0]) == ("REPROGRAMADO", hoja_id)


def _del_repartidor_a(
    s: Session, actores: ActoresRutas, e: EnvioBultos, hoja_id: uuid.UUID, tipo: TipoEvento
) -> None:
    """RUTA_INICIADA o INTENTO_EXITOSO del bulto 0 por el repartidor A, que lo tiene, con la hoja y su
    vehículo (D-02 de 3.3); antes de iniciar la ruta, bodega registra la salida de la hoja."""
    if tipo is T.RUTA_INICIADA:
        registrar_salida_prueba(s, hoja_id)
    h = hoja_sin_candado(s, hoja_id)
    ev = nuevo_evento(
        tipo,
        ActorTipo.USUARIO,
        actor_id=actores.repartidor_a.usuario_id,
        envio_id=e.envio_id,
        bulto_id=e.bultos[0],
        payload={"hoja_ruta_id": str(h.id), "vehiculo_id": str(h.vehiculo_id)},
    )
    registrar_evento(s, ev)


# --- asignar (D-09, Pitfall 8) ---------------------------------------------------------------------------


def test_asignar_registra_asignado_con_hoja_vehiculo_y_repartidor(
    sesion_lucg: Session,
    operacion: Actores,
    actores: ActoresRutas,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion, n=2)
    clave = _clave()
    r = asignar(s, bodega, hoja_a, AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA), clave)
    assert r.resultado == "ASIGNADO"
    assert r.evento_id == uuid.uuid5(NAMESPACE_RUTAS, f"asignaciones:{clave}:{e.bultos[0]}")
    assert (r.bulto_id, r.envio_id, r.hoja_ruta_id) == (e.bultos[0], e.envio_id, hoja_a)
    assert r.estado_bulto is E.ASIGNADO and (r.en_esta_hoja, r.capacidad) == (1, 30)
    (ev,) = _eventos_de(s, e.bultos[0])
    assert ev["tipo"] == "ASIGNADO" and ev["id"] == r.evento_id
    assert ev["actor_id"] == actores.bodega and ev["ubicacion_id"] == UBICACION
    assert ev["payload"] == _payload_asignado(s, hoja_a)
    assert _bulto(s, e.bultos[0]) == ("ASIGNADO", hoja_a)
    assert _bulto(s, e.bultos[1]) == ("DISPONIBLE_ASIGNACION", None)
    _contexto_coordinador(s)
    comparar_con_derivacion(s, e.envio_id)


def test_asignar_con_hoja_en_curso_recarga(
    sesion_lucg: Session, operacion: Actores, cuenta_directo: uuid.UUID, coordinador: Principal
) -> None:
    s = sesion_lucg
    hoja = _hoja_de_repartidor(s, estado="EN_CURSO")
    e = _disponible(s, cuenta_directo, operacion)
    r = asignar(s, coordinador, hoja, AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA), _clave())
    assert r.resultado == "ASIGNADO" and _bulto(s, e.bultos[0]) == ("ASIGNADO", hoja)


def test_asignar_con_hoja_cerrada_409(
    sesion_lucg: Session, operacion: Actores, cuenta_directo: uuid.UUID, coordinador: Principal
) -> None:
    s = sesion_lucg
    hoja = _hoja_de_repartidor(s, estado="CERRADA")
    e = _disponible(s, cuenta_directo, operacion)
    with pytest.raises(ErrorDominio) as exc:
        asignar(s, coordinador, hoja, AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA), _clave())
    assert _codigo_error(exc) == ("HOJA_CERRADA", 409)
    assert _eventos_de(s, e.bultos[0]) == []


def test_asignar_y_mover_a_hoja_de_un_dia_pasado_422(
    sesion_lucg: Session,
    operacion: Actores,
    actores: ActoresRutas,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    """WR-04 (revisión 3.1; P6 de ADR-029): la hoja de ayer no admite bultos (el repartidor solo ve la de
    hoy); FECHA_INVALIDA y ningún evento."""
    s = sesion_lucg
    ayer = crear_hoja(
        s,
        repartidor_id=actores.repartidor_b.repartidor_id,
        vehiculo_id=actores.vehiculo_b,
        fecha=hoy_bogota() - timedelta(days=1),
    )
    e = _disponible(s, cuenta_directo, operacion, n=2)
    with pytest.raises(ErrorDominio) as exc:
        asignar(s, coordinador, ayer, AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA), _clave())
    assert _codigo_error(exc) == ("FECHA_INVALIDA", 422)
    assert _eventos_de(s, e.bultos[0]) == []
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[1], hoja_a)
    with pytest.raises(ErrorDominio) as exc:
        mover(s, coordinador, ayer, _mover(e.bultos[1]), _clave())
    assert _codigo_error(exc) == ("FECHA_INVALIDA", 422)
    assert _bulto(s, e.bultos[1]) == ("ASIGNADO", hoja_a)


def test_asignar_ya_en_esta_hoja_con_otra_clave_sin_evento(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    datos = AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA)
    primero = asignar(s, coordinador, hoja_a, datos, _clave())
    otra = asignar(s, coordinador, hoja_a, datos, _clave())
    assert primero.resultado == "ASIGNADO"
    assert otra.resultado == "EN_ESTA_HOJA" and otra.evento_id is None and otra.estado_bulto is E.ASIGNADO
    assert len(_eventos_de(s, e.bultos[0])) == 1


def test_asignar_reprogramado_en_la_misma_hoja_409_en_poder_del_repartidor(
    sesion_lucg: Session,
    operacion: Actores,
    actores: ActoresRutas,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    """CR-02 (revisión de 3.4; antes WR-01 de 3.1 lo dejaba reasignar): el REPROGRAMADO conserva la hoja y
    sigue con el repartidor. La lectura lo da EN_PODER_REPARTIDOR con su hoja y asignarlo es 409 sin evento:
    vuelve primero a bodega por el retorno del cierre."""
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _reprogramado(s, operacion, actores, e, hoja_a)
    lectura = leer_para_asignar(s, coordinador, hoja_a, codigo=e.codigos[0])
    assert (lectura.resultado, lectura.estado_bulto) == ("EN_PODER_REPARTIDOR", E.REPROGRAMADO)
    assert lectura.otra_hoja is not None and lectura.otra_hoja.hoja_ruta_id == hoja_a
    with pytest.raises(ErrorDominio) as exc:
        asignar(s, coordinador, hoja_a, AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA), _clave())
    assert _codigo_error(exc) == ("EN_PODER_REPARTIDOR", 409)
    assert [ev["tipo"] for ev in _eventos_de(s, e.bultos[0])] == ["ASIGNADO"]
    assert _bulto(s, e.bultos[0]) == ("REPROGRAMADO", hoja_a)


def test_asignar_en_otra_hoja_409_ya_asignado(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    datos = AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA)
    asignar(s, coordinador, hoja_b, datos, _clave())
    with pytest.raises(ErrorDominio) as exc:
        asignar(s, coordinador, hoja_a, datos, _clave())
    assert _codigo_error(exc) == ("YA_ASIGNADO", 409)
    assert exc.value.extra == {"hoja_ruta_id": str(hoja_b), "movible": True}
    assert _bulto(s, e.bultos[0]) == ("ASIGNADO", hoja_b)


def test_asignar_bulto_no_asignable_409(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    e = crear_envio_bultos(sesion_lucg, cuenta_directo, n=1, actores=operacion)  # RECIBIDO_BODEGA
    with pytest.raises(ErrorDominio) as exc:
        asignar(
            sesion_lucg,
            coordinador,
            hoja_a,
            AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA),
            _clave(),
        )
    assert _codigo_error(exc) == ("TRANSICION_INVALIDA", 409)


def test_asignar_bulto_inexistente_404(
    sesion_lucg: Session, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    with pytest.raises(ErrorDominio) as exc:
        asignar(
            sesion_lucg,
            coordinador,
            hoja_a,
            AsignacionIn(bulto_id=uuid.uuid4(), hora_dispositivo=AHORA),
            _clave(),
        )
    assert _codigo_error(exc) == ("BULTO_NO_ENCONTRADO", 404)


def test_asignar_hoja_inexistente_404(
    sesion_lucg: Session, operacion: Actores, cuenta_directo: uuid.UUID, coordinador: Principal
) -> None:
    e = _disponible(sesion_lucg, cuenta_directo, operacion)
    with pytest.raises(ErrorDominio) as exc:
        asignar(
            sesion_lucg,
            coordinador,
            uuid.uuid4(),
            AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA),
            _clave(),
        )
    assert _codigo_error(exc) == ("HOJA_NO_ENCONTRADA", 404)


# --- idempotencia (regla 4) ------------------------------------------------------------------------------


def test_idempot_asignar_misma_clave_misma_respuesta(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    clave = _clave()
    primero = asignar(
        s, coordinador, hoja_a, AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA), clave
    )
    tarde = AHORA + timedelta(minutes=5)  # la hora del dispositivo no entra en la comparación
    otra = asignar(s, coordinador, hoja_a, AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=tarde), clave)
    assert otra == primero
    assert len(_eventos_de(s, e.bultos[0])) == 1


def test_idempot_asignar_misma_clave_otro_cuerpo_422(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion, n=2)
    clave = _clave()
    asignar(s, coordinador, hoja_a, AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA), clave)
    with pytest.raises(ErrorDominio) as exc:
        asignar(s, coordinador, hoja_a, AsignacionIn(bulto_id=e.bultos[1], hora_dispositivo=AHORA), clave)
    assert _codigo_error(exc) == ("IDEMPOTENCY_KEY_REUTILIZADA", 422)
    assert _eventos_de(s, e.bultos[1]) == []


# --- desasignar (D-07) -----------------------------------------------------------------------------------


def test_desasignar_vuelve_a_disponible_sin_hoja(
    sesion_lucg: Session,
    operacion: Actores,
    actores: ActoresRutas,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion, n=2)
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[0], hoja_a)
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[1], hoja_a)
    clave = _clave()
    r = desasignar(s, bodega, hoja_a, DesasignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA), clave)
    assert r.evento_id == uuid.uuid5(NAMESPACE_RUTAS, f"desasignaciones:{clave}:{e.bultos[0]}")
    assert r.estado_bulto is E.DISPONIBLE_ASIGNACION and r.en_esta_hoja == 1
    assert _bulto(s, e.bultos[0]) == ("DISPONIBLE_ASIGNACION", None)
    ultimo = _eventos_de(s, e.bultos[0])[-1]
    assert ultimo["tipo"] == "DESASIGNADO" and ultimo["payload"] == {"hoja_ruta_id": str(hoja_a)}
    assert ultimo["actor_id"] == actores.bodega and ultimo["ubicacion_id"] == UBICACION
    _contexto_coordinador(s)
    comparar_con_derivacion(s, e.envio_id)


def test_desasignar_en_poder_del_repartidor_409(
    sesion_lucg: Session,
    operacion: Actores,
    actores: ActoresRutas,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _en_poder(s, operacion, actores, e, hoja_a)
    with pytest.raises(ErrorDominio) as exc:
        desasignar(
            s, coordinador, hoja_a, DesasignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA), _clave()
        )
    assert _codigo_error(exc) == ("TRANSICION_INVALIDA", 409)
    assert _bulto(s, e.bultos[0]) == ("EN_PODER_REPARTIDOR", hoja_a)


def test_desasignar_de_otra_hoja_422(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[0], hoja_b)
    with pytest.raises(ErrorDominio) as exc:
        desasignar(
            s, coordinador, hoja_a, DesasignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA), _clave()
        )
    assert _codigo_error(exc) == ("HOJA_INVALIDA", 422)
    assert _bulto(s, e.bultos[0]) == ("ASIGNADO", hoja_b)


def test_desasignar_envio_sin_zona_422(
    sesion_lucg: Session, operacion: Actores, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    envio, bultos = envio_dos_bultos(s, crear_cuenta(s))
    _corregir(s, operacion, envio, E.ASIGNADO)
    with pytest.raises(ErrorDominio) as exc:
        desasignar(
            s, coordinador, hoja_a, DesasignacionIn(bulto_id=bultos[0], hora_dispositivo=AHORA), _clave()
        )
    assert _codigo_error(exc) == ("ZONA_REQUERIDA", 422)
    assert [b["estado"] for b in bultos_detalle(s, envio)] == ["ASIGNADO", "ASIGNADO"]


def test_desasignar_bulto_inexistente_404(
    sesion_lucg: Session, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    with pytest.raises(ErrorDominio) as exc:
        desasignar(
            sesion_lucg,
            coordinador,
            hoja_a,
            DesasignacionIn(bulto_id=uuid.uuid4(), hora_dispositivo=AHORA),
            _clave(),
        )
    assert _codigo_error(exc) == ("BULTO_NO_ENCONTRADO", 404)


# --- mover entre hojas (D-12) ----------------------------------------------------------------------------


def _mover(bulto_id: uuid.UUID) -> MovimientoIn:
    return MovimientoIn(bulto_id=bulto_id, confirma=True, hora_dispositivo=AHORA)


def test_mover_registra_desasignado_y_luego_asignado(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[0], hoja_a)
    clave = _clave()
    r = mover(s, coordinador, hoja_b, _mover(e.bultos[0]), clave)
    base = f"movimientos:{clave}:{e.bultos[0]}"
    assert r.desasignado_id == uuid.uuid5(NAMESPACE_RUTAS, f"{base}:desasignado")
    assert r.asignado_id == uuid.uuid5(NAMESPACE_RUTAS, f"{base}:asignado")
    assert (r.hoja_origen_id, r.hoja_ruta_id, r.en_esta_hoja, r.capacidad) == (hoja_a, hoja_b, 1, 30)
    _, desasignado, asignado = _eventos_de(s, e.bultos[0])
    assert (desasignado["id"], asignado["id"]) == (r.desasignado_id, r.asignado_id)
    assert desasignado["payload"] == {"hoja_ruta_id": str(hoja_a)}
    assert asignado["payload"] == _payload_asignado(s, hoja_b)
    assert desasignado["hora_servidor"] < asignado["hora_servidor"]
    assert _bulto(s, e.bultos[0]) == ("ASIGNADO", hoja_b)
    _contexto_coordinador(s)
    comparar_con_derivacion(s, e.envio_id)


def test_mover_a_hoja_cerrada_no_deja_el_desasignado(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    cerrada = _hoja_de_repartidor(s, estado="CERRADA")
    e = _disponible(s, cuenta_directo, operacion)
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[0], hoja_a)
    with pytest.raises(ErrorDominio) as exc:
        mover(s, coordinador, cerrada, _mover(e.bultos[0]), _clave())
    assert _codigo_error(exc) == ("HOJA_CERRADA", 409)
    assert [ev["tipo"] for ev in _eventos_de(s, e.bultos[0])] == ["ASIGNADO"]
    assert _bulto(s, e.bultos[0]) == ("ASIGNADO", hoja_a)


def test_mover_idempot_reenvio_sin_eventos_nuevos(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[0], hoja_a)
    clave = _clave()
    primero = mover(s, coordinador, hoja_b, _mover(e.bultos[0]), clave)
    assert mover(s, coordinador, hoja_b, _mover(e.bultos[0]), clave) == primero
    assert len(_eventos_de(s, e.bultos[0])) == 3


def test_mover_bulto_ya_en_esta_hoja_422(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[0], hoja_a)
    with pytest.raises(ErrorDominio) as exc:
        mover(s, coordinador, hoja_a, _mover(e.bultos[0]), _clave())
    assert _codigo_error(exc) == ("HOJA_INVALIDA", 422)
    assert len(_eventos_de(s, e.bultos[0])) == 1


def test_mover_bulto_no_asignado_409(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    e = _disponible(sesion_lucg, cuenta_directo, operacion)
    with pytest.raises(ErrorDominio) as exc:
        mover(sesion_lucg, coordinador, hoja_a, _mover(e.bultos[0]), _clave())
    assert _codigo_error(exc) == ("TRANSICION_INVALIDA", 409)


def test_mover_un_asignado_sin_hoja_vigente_422(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    """Un ASIGNADO alcanzado por CORRECCION no tiene hoja (ADR-029 §2): no hay hoja de origen de la que
    moverlo (HOJA_INVALIDA); se asigna o se desasigna (WR-03)."""
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _corregir(s, operacion, e.envio_id, E.ASIGNADO)
    with pytest.raises(ErrorDominio) as exc:
        mover(s, coordinador, hoja_a, _mover(e.bultos[0]), _clave())
    assert _codigo_error(exc) == ("HOJA_INVALIDA", 422)


def test_asignar_un_asignado_sin_hoja_vigente_lo_libera_y_lo_asigna(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    """WR-03 (revisión 3.1; ADR-029 §3 y A5): un ASIGNADO sin hoja no está en ninguna hoja; la lectura lo da
    ASIGNABLE y asignarlo registra DESASIGNADO sin hoja y ASIGNADO a esta, en el mismo savepoint."""
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _corregir(s, operacion, e.envio_id, E.ASIGNADO)
    assert _bulto(s, e.bultos[0]) == ("ASIGNADO", None)
    lectura = leer_para_asignar(s, coordinador, hoja_a, codigo=e.codigos[0])
    assert lectura.resultado == "ASIGNABLE" and lectura.estado_bulto is E.ASIGNADO
    clave = _clave()
    r = asignar(s, coordinador, hoja_a, AsignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA), clave)
    assert r.resultado == "ASIGNADO" and r.evento_id is not None
    desasignado, asignado = _eventos_de(s, e.bultos[0])
    assert desasignado["tipo"] == "DESASIGNADO" and desasignado["payload"] == {}
    assert desasignado["id"] == uuid.uuid5(NAMESPACE_RUTAS, f"asignaciones:{clave}:{e.bultos[0]}:desasignado")
    assert asignado["id"] == r.evento_id and asignado["payload"] == _payload_asignado(s, hoja_a)
    assert _bulto(s, e.bultos[0]) == ("ASIGNADO", hoja_a)
    _contexto_coordinador(s)
    comparar_con_derivacion(s, e.envio_id)


def test_desasignar_un_asignado_sin_hoja_vigente(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    """WR-03 (revisión 3.1; ADR-029 §3): el ASIGNADO sin hoja se libera con DESASIGNADO sin `hoja_ruta_id`."""
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    _corregir(s, operacion, e.envio_id, E.ASIGNADO)
    datos = DesasignacionIn(bulto_id=e.bultos[0], hora_dispositivo=AHORA)
    r = desasignar(s, coordinador, hoja_a, datos, _clave())
    assert r.estado_bulto is E.DISPONIBLE_ASIGNACION
    (ev,) = _eventos_de(s, e.bultos[0])
    assert ev["tipo"] == "DESASIGNADO" and ev["payload"] == {}
    assert _bulto(s, e.bultos[0]) == ("DISPONIBLE_ASIGNACION", None)


# --- permisos y HTTP (D-08, T-3.1-41)--------------------------------------------------------------------


def test_permisos_bodega_asigna_desasigna_y_mueve_por_http(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    e = _disponible(sesion_lucg, cuenta_directo, operacion, n=2)
    hora = AHORA.isoformat()
    uno, dos = str(e.bultos[0]), str(e.bultos[1])
    h = cabeceras("bodega")
    r = api.post(f"{URL}/{hoja_a}/asignaciones", json={"bulto_id": uno, "hora_dispositivo": hora}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["resultado"] == "ASIGNADO"
    r = api.post(
        f"{URL}/{hoja_b}/movimientos",
        json={"bulto_id": uno, "confirma": True, "hora_dispositivo": hora},
        headers=cabeceras("bodega"),
    )
    assert r.status_code == 200, r.text
    assert r.json()["hoja_origen_id"] == str(hoja_a)
    asignado = {"bulto_id": dos, "hora_dispositivo": hora}
    assert (
        api.post(f"{URL}/{hoja_a}/asignaciones", json=asignado, headers=cabeceras("bodega")).status_code
        == 200
    )
    r = api.post(f"{URL}/{hoja_a}/desasignaciones", json=asignado, headers=cabeceras("bodega"))
    assert r.status_code == 200, r.text
    assert r.json()["estado_bulto"] == "DISPONIBLE_ASIGNACION"


def test_permisos_repartidor_y_cuenta_403(
    api: TestClient,
    cabeceras: Cabeceras,
    cabeceras_lectura: Callable[..., dict[str, str]],
    hoja_a: uuid.UUID,
) -> None:
    bulto, hora = str(uuid.uuid4()), AHORA.isoformat()
    llamadas = [
        ("asignaciones", {"bulto_id": bulto, "hora_dispositivo": hora}),
        ("desasignaciones", {"bulto_id": bulto, "hora_dispositivo": hora}),
        ("movimientos", {"bulto_id": bulto, "confirma": True, "hora_dispositivo": hora}),
    ]
    externos = [cabeceras_lectura([rol], org_tipo="cuenta") for rol in ("administrador", "operador")]
    for ruta, cuerpo in llamadas:
        for h in [cabeceras("repartidor"), *externos]:
            h = {**h, "Idempotency-Key": _clave()}
            assert api.post(f"{URL}/{hoja_a}/{ruta}", json=cuerpo, headers=h).status_code == 403, ruta


def test_permisos_escrituras_exigen_clave_y_confirmacion(
    api: TestClient, cabeceras: Cabeceras, hoja_a: uuid.UUID
) -> None:
    cuerpo = {"bulto_id": str(uuid.uuid4()), "hora_dispositivo": AHORA.isoformat()}
    sin_clave = cabeceras("coordinador", clave=None)
    assert api.post(f"{URL}/{hoja_a}/asignaciones", json=cuerpo, headers=sin_clave).status_code == 400
    sin_confirmar = {**cuerpo, "confirma": False}
    r = api.post(f"{URL}/{hoja_a}/movimientos", json=sin_confirmar, headers=cabeceras("coordinador"))
    assert r.status_code == 422


def test_idempot_http_reenvio_misma_respuesta(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    hoja_a: uuid.UUID,
) -> None:
    e = _disponible(sesion_lucg, cuenta_directo, operacion)
    h = cabeceras("coordinador")
    cuerpo = {"bulto_id": str(e.bultos[0]), "hora_dispositivo": AHORA.isoformat()}
    primero = api.post(f"{URL}/{hoja_a}/asignaciones", json=cuerpo, headers=h)
    segundo = api.post(f"{URL}/{hoja_a}/asignaciones", json=cuerpo, headers=h)
    assert primero.status_code == segundo.status_code == 200
    assert primero.json() == segundo.json()
    r = api.post(f"{URL}/{hoja_a}/desasignaciones", json=cuerpo, headers=h)  # misma clave, otro ámbito
    assert r.status_code == 200, r.text


# --- intentos agotados y fecha acordada (fase 3.4; D-06..D-08, D-10, D-16; ADR-033 §6) -------------------

_EXTRA = {"decision": "INTENTO_EXTRA", "motivo": "La cuenta autoriza otra visita"}


def _hoy() -> date:
    return datetime.now(BOGOTA).date()


def _con_novedad(s: Session, operacion: Actores, **reglas: Any) -> tuple[uuid.UUID, list[dict[str, Any]]]:
    """Envío de dos bultos de una cuenta con esas reglas de contrato, llevado a CON_NOVEDAD por el
    repartidor de `operacion` con un INTENTO_FALLIDO hoy (plan 05). Devuelve el envío y sus bultos."""
    _contexto_coordinador(s)
    cuenta = crear_cuenta(s)
    crear_contrato(s, cuenta, reglas)
    envio, _ = envio_dos_bultos(s, cuenta)
    llevar_a_novedad(s, operacion, envio)
    return envio, bultos_detalle(s, envio)


def _retornado(s: Session, operacion: Actores, envio: uuid.UUID) -> None:
    """RETORNO_BODEGA del envío entero con la hoja de hoy del repartidor de `operacion`: DEVUELTO_BODEGA."""
    retornar_bulto(s, operacion, envio, None, hoja_de(s, operacion["repartidor"]))


def _decidir(s: Session, operacion: Actores, envio: uuid.UUID, payload: dict[str, Any]) -> None:
    _contexto_coordinador(s)
    registrar_evento(s, de_usuario(operacion, T.NOVEDAD_DECISION, envio_id=envio, payload=payload))


def _reprogramar(s: Session, operacion: Actores, envio: uuid.UUID, actor: uuid.UUID, **extra: Any) -> None:
    """REPROGRAMADO del envío con la hoja vigente (D-08): del repartidor o del coordinador."""
    payload = payload_rutas(T.REPROGRAMADO, hoja_de(s, operacion["repartidor"])) | extra
    ev = nuevo_evento(T.REPROGRAMADO, ActorTipo.USUARIO, actor_id=actor, envio_id=envio, payload=payload)
    registrar_evento(s, ev)


def test_lectura_intentos_agotados_devuelto_bodega(
    sesion_lucg: Session, operacion: Actores, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    """D-06, D-16: con `intentos_max = 1` el fallido de hoy agota; retornado, espera al coordinador."""
    s = sesion_lucg
    envio, bultos = _con_novedad(s, operacion, intentos_max=1)
    _retornado(s, operacion, envio)
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=bultos[0]["codigo"])
    assert r.resultado == "INTENTOS_AGOTADOS"
    assert (r.bulto_id, r.envio_id, r.estado_bulto) == (bultos[0]["id"], envio, E.DEVUELTO_BODEGA)
    assert (r.intentos_usados, r.intentos_maximo) == (1, 1)
    assert r.ventana_vence == _hoy() + timedelta(days=2)  # contrato con ventana de 3 días (A3)
    assert r.avisos == [] and r.fecha_acordada is None


def test_lectura_agotado_con_intento_extra_vuelve_a_asignable(
    sesion_lucg: Session, operacion: Actores, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    """D-06, A5: el intento extra del coordinador (DEVUELTO_BODEGA → DISPONIBLE_ASIGNACION) lo libera."""
    s = sesion_lucg
    envio, bultos = _con_novedad(s, operacion, intentos_max=1)
    _retornado(s, operacion, envio)
    _decidir(s, operacion, envio, _EXTRA)
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=bultos[0]["codigo"])
    assert r.resultado == "ASIGNABLE" and r.estado_bulto is E.DISPONIBLE_ASIGNACION
    assert r.intentos_usados is None and r.intentos_maximo is None


def test_lectura_devuelto_no_agotado_sigue_no_asignable(
    sesion_lucg: Session, operacion: Actores, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    """Un DEVUELTO_BODEGA con intentos disponibles no se asigna sin decisión (sin cambio de 3.1)."""
    s = sesion_lucg
    envio, bultos = _con_novedad(s, operacion)
    _retornado(s, operacion, envio)
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=bultos[0]["codigo"])
    assert r.resultado == "NO_ASIGNABLE" and r.estado_bulto is E.DEVUELTO_BODEGA


def test_lectura_agotado_por_ventana_vencida(
    sesion_lucg: Session, operacion: Actores, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    """D-07: con `intentos_ventana_dias = 1` el fallido de hoy deja la ventana hasta hoy; reintentado y
    DISPONIBLE_ASIGNACION, pasado mañana está agotado aunque lleve 1 de 3."""
    s = sesion_lucg
    envio, bultos = _con_novedad(s, operacion, intentos_ventana_dias=1)
    _retornado(s, operacion, envio)
    _decidir(s, operacion, envio, {"decision": "REINTENTAR"})
    codigo = bultos[0]["codigo"]
    ahora = datetime.now(UTC)
    hoy = leer_para_asignar(s, coordinador, hoja_a, codigo=codigo, ahora=ahora)
    assert hoy.resultado == "ASIGNABLE"
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=codigo, ahora=ahora + timedelta(days=2))
    assert r.resultado == "INTENTOS_AGOTADOS" and r.estado_bulto is E.DISPONIBLE_ASIGNACION
    assert (r.intentos_usados, r.intentos_maximo, r.ventana_vence) == (1, 3, _hoy())


def test_asignar_reprogramado_a_otra_hoja_409_por_http(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    operacion: Actores,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    """CR-02 (revisión de 3.4): el repartidor reprogramó en su hoja (H1) y bodega lo escanea directo en otra
    hoja (H2) sin el retorno. La lectura dice EN_PODER_REPARTIDOR (antes que INTENTOS_AGOTADOS, aunque lo
    esté) y el ASIGNADO es 409 sin eventos: la custodia y la hoja de origen no cambian."""
    s = sesion_lucg
    envio, bultos = _con_novedad(s, operacion, intentos_max=1)
    _reprogramar(s, operacion, envio, operacion["coordinador"])
    bulto = bultos[0]["id"]
    origen = hoja_de(s, operacion["repartidor"]).id
    lectura = leer_para_asignar(s, coordinador, hoja_a, codigo=bultos[0]["codigo"])
    assert lectura.resultado == "EN_PODER_REPARTIDOR"
    assert lectura.otra_hoja is not None and lectura.otra_hoja.hoja_ruta_id == origen
    _contexto_coordinador(s)
    antes = _contar(s, envio)[0]
    cuerpo = {"bulto_id": str(bulto), "hora_dispositivo": AHORA.isoformat()}
    r = api.post(f"{URL}/{hoja_a}/asignaciones", json=cuerpo, headers=cabeceras("bodega"))
    assert (r.status_code, r.json()["title"]) == (409, "EN_PODER_REPARTIDOR"), r.text
    _contexto_coordinador(s)
    assert _contar(s, envio)[0] == antes
    assert _bulto(s, bulto) == ("REPROGRAMADO", origen)
    custodia = s.execute(text("select custodia_tipo::text from app.bultos where id = :b"), {"b": bulto})
    assert custodia.scalar_one() == "REPARTIDOR"


def test_mover_agotado_409_por_http_sin_desasignar(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    operacion: Actores,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    """D-06: el bulto 2 quedó ASIGNADO en la hoja A antes de que el bulto 1 agotara el envío; moverlo a la
    hoja B se rechaza y no queda el DESASIGNADO (mismo savepoint)."""
    s = sesion_lucg
    _contexto_coordinador(s)
    cuenta = crear_cuenta(s)
    crear_contrato(s, cuenta, {"intentos_max": 1})
    envio, (uno, dos) = envio_dos_bultos(s, cuenta)
    clasificado = payload_bodega(T.CLASIFICADO, zona_de_catalogo(s))
    registrar_evento(
        s, de_usuario(operacion, T.CLASIFICADO, envio_id=envio, bulto_id=dos, payload=clasificado)
    )
    _asignar_por_servicio(s, operacion, envio, dos, hoja_a)
    llevar_a_novedad(s, operacion, envio, uno)
    antes = _contar(s, envio)[0]
    cuerpo = {"bulto_id": str(dos), "confirma": True, "hora_dispositivo": AHORA.isoformat()}
    r = api.post(f"{URL}/{hoja_b}/movimientos", json=cuerpo, headers=cabeceras("coordinador"))
    assert (r.status_code, r.json()["title"]) == (409, "INTENTOS_AGOTADOS"), r.text
    _contexto_coordinador(s)
    assert _contar(s, envio)[0] == antes
    assert _bulto(s, dos) == ("ASIGNADO", hoja_a)


def test_lectura_reprogramado_en_poder_con_fecha_acordada(
    sesion_lucg: Session, operacion: Actores, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    """D-08, D-10, CR-02: el REPROGRAMADO con fecha acordada se lee EN_PODER_REPARTIDOR con esa fecha de
    referencia (vuelve primero a bodega)."""
    s = sesion_lucg
    envio, bultos = _con_novedad(s, operacion)
    fecha = _hoy() + timedelta(days=2)
    _reprogramar(s, operacion, envio, operacion["repartidor"], fecha_acordada=fecha.isoformat())
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=bultos[0]["codigo"])
    assert (r.resultado, r.estado_bulto, r.fecha_acordada) == ("EN_PODER_REPARTIDOR", E.REPROGRAMADO, fecha)


def test_lectura_fecha_acordada_se_conserva_al_volver_a_disponible(
    sesion_lucg: Session, operacion: Actores, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    """D-10: retornado y reintentado (DISPONIBLE_ASIGNACION), la fecha acordada sigue de referencia."""
    s = sesion_lucg
    envio, bultos = _con_novedad(s, operacion)
    fecha = _hoy() + timedelta(days=2)  # el último día de la ventana por defecto (WR-03)
    _reprogramar(s, operacion, envio, operacion["repartidor"], fecha_acordada=fecha.isoformat())
    _retornado(s, operacion, envio)
    _decidir(s, operacion, envio, {"decision": "REINTENTAR"})
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=bultos[0]["codigo"])
    assert (r.resultado, r.estado_bulto, r.fecha_acordada) == ("ASIGNABLE", E.DISPONIBLE_ASIGNACION, fecha)


def test_lectura_sin_novedad_asignable_sin_fecha_acordada(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion)
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=_guia(s, e.envio_id))
    assert r.resultado == "ASIGNABLE" and r.fecha_acordada is None


def test_ventana_que_vence_hoy_no_entra_en_la_hoja_de_manana(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    operacion: Actores,
    actores: ActoresRutas,
    coordinador: Principal,
    hoja_a: uuid.UUID,
) -> None:
    """CR-01 (revisión de 3.4): con `intentos_ventana_dias = 1` el fallido de hoy deja la ventana hasta hoy.
    Reintentado, el envío se lee ASIGNABLE para la hoja de hoy, pero la hoja de mañana (que se llena la
    noche anterior) lo lee INTENTOS_AGOTADOS y el ASIGNADO a ella es 409 sin eventos (D-07)."""
    s = sesion_lucg
    envio, bultos = _con_novedad(s, operacion, intentos_ventana_dias=1)
    _retornado(s, operacion, envio)
    _decidir(s, operacion, envio, {"decision": "REINTENTAR"})
    manana = crear_hoja(
        s,
        repartidor_id=actores.repartidor_a.repartidor_id,
        vehiculo_id=actores.vehiculo_a,
        fecha=hoy_bogota() + timedelta(days=1),
    )
    codigo = bultos[0]["codigo"]
    assert leer_para_asignar(s, coordinador, hoja_a, codigo=codigo).resultado == "ASIGNABLE"
    r = leer_para_asignar(s, coordinador, manana, codigo=codigo)
    assert (r.resultado, r.intentos_usados, r.ventana_vence) == ("INTENTOS_AGOTADOS", 1, _hoy())
    _contexto_coordinador(s)
    antes = _contar(s, envio)[0]
    cuerpo = {"bulto_id": str(bultos[0]["id"]), "hora_dispositivo": AHORA.isoformat()}
    respuesta = api.post(f"{URL}/{manana}/asignaciones", json=cuerpo, headers=cabeceras("bodega"))
    assert (respuesta.status_code, respuesta.json()["title"]) == (409, "INTENTOS_AGOTADOS"), respuesta.text
    _contexto_coordinador(s)
    assert _contar(s, envio)[0] == antes
    assert _bulto(s, bultos[0]["id"]) == ("DISPONIBLE_ASIGNACION", None)


def test_lectura_asignado_en_otra_hoja_agotado_no_es_movible(
    sesion_lucg: Session,
    operacion: Actores,
    coordinador: Principal,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    """WR-01 (revisión de 3.4): el bulto 2 quedó ASIGNADO en la hoja A antes de que el bulto 1 agotara el
    envío. Leído desde la hoja B ya no es EN_OTRA_HOJA «movible» (mover daría 409): es INTENTOS_AGOTADOS con
    las cifras y la hoja A en `otra_hoja` (ADR-033 §6: toda puerta, también mover)."""
    s = sesion_lucg
    _contexto_coordinador(s)
    cuenta = crear_cuenta(s)
    crear_contrato(s, cuenta, {"intentos_max": 1})
    envio, (uno, dos) = envio_dos_bultos(s, cuenta)
    clasificado = payload_bodega(T.CLASIFICADO, zona_de_catalogo(s))
    registrar_evento(
        s, de_usuario(operacion, T.CLASIFICADO, envio_id=envio, bulto_id=dos, payload=clasificado)
    )
    _asignar_por_servicio(s, operacion, envio, dos, hoja_a)
    codigo = next(b["codigo"] for b in bultos_detalle(s, envio) if b["id"] == dos)
    antes = leer_para_asignar(s, coordinador, hoja_b, codigo=codigo)
    assert (antes.resultado, antes.movible) == ("EN_OTRA_HOJA", True)
    _contexto_coordinador(s)
    llevar_a_novedad(s, operacion, envio, uno)
    r = leer_para_asignar(s, coordinador, hoja_b, codigo=codigo)
    assert (r.resultado, r.movible) == ("INTENTOS_AGOTADOS", False)
    assert (r.intentos_usados, r.intentos_maximo) == (1, 1)
    assert r.otra_hoja is not None and r.otra_hoja.hoja_ruta_id == hoja_a


# --- envío por devolver (D-01 de 4.1, ADR-035 §3) --------------------------------------------------------


def test_lectura_por_devolver_antes_que_los_intentos(
    sesion_lucg: Session, operacion: Actores, coordinador: Principal, hoja_a: uuid.UUID
) -> None:
    """D-01: agotado y además por devolver se lee POR_DEVOLVER, sin cifras de intentos; con la decisión
    cancelada (D-06) vuelve a INTENTOS_AGOTADOS."""
    s = sesion_lucg
    envio, bultos = _con_novedad(s, operacion, intentos_max=1)
    _retornado(s, operacion, envio)
    decision = sembrar_por_devolver(s, envio, operacion["coordinador"])
    codigo = bultos[0]["codigo"]
    r = leer_para_asignar(s, coordinador, hoja_a, codigo=codigo)
    assert (r.resultado, r.estado_bulto, r.otra_hoja) == ("POR_DEVOLVER", E.DEVUELTO_BODEGA, None)
    assert r.intentos_usados is None and r.avisos == [] and r.movible is False
    _contexto_coordinador(s)
    cancelar_por_devolver(s, decision, operacion["coordinador"])
    assert leer_para_asignar(s, coordinador, hoja_a, codigo=codigo).resultado == "INTENTOS_AGOTADOS"


@pytest.mark.parametrize("estado", [E.RECIBIDO_BODEGA, E.DISPONIBLE_ASIGNACION, E.BLOQUEADO_BODEGA])
def test_lectura_por_devolver_segun_el_estado(
    sesion_lucg: Session,
    operacion: Actores,
    coordinador: Principal,
    cuenta_directo: uuid.UUID,
    hoja_a: uuid.UUID,
    estado: E,
) -> None:
    """Todo bulto devolvible del envío dice POR_DEVOLVER; el ya entregado sigue NO_ASIGNABLE."""
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, n=2, estado=estado, actores=operacion)
    entregado = {
        "motivo": "Preparación de prueba de rutas",
        "estado_destino": E.ENTREGADO.value,
        "custodia": {"tipo": "BODEGA", "id": str(UBICACION)},
    }
    corregir = de_usuario(
        operacion, T.CORRECCION, envio_id=e.envio_id, bulto_id=e.bultos[1], payload=entregado
    )
    registrar_evento(s, corregir)
    sembrar_por_devolver(s, e.envio_id, operacion["coordinador"])
    leidos = [leer_para_asignar(s, coordinador, hoja_a, codigo=c).resultado for c in e.codigos]
    assert leidos == ["POR_DEVOLVER", "NO_ASIGNABLE"]


def test_por_devolver_con_un_bulto_en_otra_hoja(
    api: TestClient,
    cabeceras: Cabeceras,
    sesion_lucg: Session,
    operacion: Actores,
    coordinador: Principal,
    cuenta_directo: uuid.UUID,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    """D-01: el bulto 1 está en la hoja A y el 2 en bodega. En A el 1 sigue EN_ESTA_HOJA; desde B se lee
    POR_DEVOLVER con la hoja A y no es movible. Moverlo da 409 sin dejar el DESASIGNADO; asignar el 2, 409."""
    s = sesion_lucg
    e = _disponible(s, cuenta_directo, operacion, n=2)
    _asignar_por_servicio(s, operacion, e.envio_id, e.bultos[0], hoja_a)
    sembrar_por_devolver(s, e.envio_id, operacion["coordinador"])
    assert leer_para_asignar(s, coordinador, hoja_a, codigo=e.codigos[0]).resultado == "EN_ESTA_HOJA"
    r = leer_para_asignar(s, coordinador, hoja_b, codigo=e.codigos[0])
    assert (r.resultado, r.movible) == ("POR_DEVOLVER", False)
    assert r.otra_hoja is not None and r.otra_hoja.hoja_ruta_id == hoja_a

    _contexto_coordinador(s)
    antes = _contar(s, e.envio_id)[0]
    hora = {"hora_dispositivo": AHORA.isoformat()}
    mover_ = api.post(
        f"{URL}/{hoja_b}/movimientos",
        json={"bulto_id": str(e.bultos[0]), "confirma": True, **hora},
        headers=cabeceras("coordinador"),
    )
    assert (mover_.status_code, mover_.json()["title"]) == (409, "POR_DEVOLVER"), mover_.text
    asignar_ = api.post(
        f"{URL}/{hoja_b}/asignaciones",
        json={"bulto_id": str(e.bultos[1]), **hora},
        headers=cabeceras("bodega"),
    )
    assert (asignar_.status_code, asignar_.json()["title"]) == (409, "POR_DEVOLVER"), asignar_.text
    _contexto_coordinador(s)
    assert _contar(s, e.envio_id)[0] == antes
    assert _bulto(s, e.bultos[0]) == ("ASIGNADO", hoja_a)
    assert _bulto(s, e.bultos[1]) == ("DISPONIBLE_ASIGNACION", None)
