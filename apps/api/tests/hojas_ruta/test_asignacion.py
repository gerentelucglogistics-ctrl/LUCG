"""Asignación por escaneo desde la consola (fase 3.1, R40, R34; D-07, D-09..D-13; ADR-029 §3).

Servicio directo (`leer_para_asignar`, `asignar`, `desasignar`, `mover`) con los usuarios reales de
`actores` (coordinador y bodega) y, por HTTP, los permisos y la idempotencia. La lectura nunca escribe; las
escrituras registran ASIGNADO / DESASIGNADO por `registrar_evento` con la hoja, su vehículo y su repartidor.
Los envíos se crean con las fábricas de bodega (eventos reales, nunca INSERT de eventos).
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.bodega.bloqueos import retener
from app.modules.bodega.esquemas import RetencionIn
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from app.modules.etiquetas.codigo import codigo_etiqueta
from app.modules.hojas_ruta.asignacion import leer_para_asignar
from app.modules.hojas_ruta.comun import hoja_sin_candado
from tests.envios.conftest import (
    UBICACION,
    Actores,
    crear_actores,
    de_usuario,
    envio_dos_bultos,
    envio_imile_legado,
    payload_bodega,
    zona_de_catalogo,
)
from tests.fabricas import CONTEXTO_COORDINADOR, crear_cuenta
from tests.fabricas_bodega import (
    EnvioBultos,
    crear_conteo,
    crear_envio_bultos,
    crear_rotulo_repetido,
    renglon_conteo,
)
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
