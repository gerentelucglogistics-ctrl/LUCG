"""Registro del teléfono con reemplazo automático (fase 3.2, D-01; T-3.2-23, T-3.2-24, T-3.2-27).

Las pruebas de servicio llaman a `servicio.registrar` y `servicio.mio` con `sesion_lucg` (se revierte); la de
concurrencia hace COMMIT con usuarios nuevos INACTIVOS (molde de `tests/hojas_ruta/test_concurrencia.py`; el
principal no se vuelve a leer en el servicio). Las pruebas HTTP van al final.
"""

import os
import threading
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.modules.dispositivos import servicio
from app.modules.dispositivos.errores import (
    DispositivoIdRequerido,
    RegistroSimultaneo,
    SesionRevocada,
    SesionSinId,
)
from app.modules.dispositivos.esquemas import DispositivoIn
from tests.dispositivos.conftest import Cabeceras
from tests.fabricas import crear_usuario, fijar_contexto

DATOS = DispositivoIn(modelo="Moto G", sistema="Android 15", navegador="Chrome 140", instalada=True)
PrincipalDe = Callable[..., Principal]


def _fila(s: Session, dispositivo_id: uuid.UUID) -> Any:
    return (
        s.execute(text("select * from app.dispositivos_repartidor where id = :i"), {"i": dispositivo_id})
        .mappings()
        .one()
    )


def _auditoria(s: Session, objeto_id: uuid.UUID) -> list[Any]:
    return list(
        s.execute(
            text("select * from app.auditoria where objeto_id = :i order by id"), {"i": objeto_id}
        ).mappings()
    )


def _registrar(s: Session, p: Principal, dispositivo: str = "tel-1", clave: str | None = None) -> Any:
    return servicio.registrar(s, p, dispositivo, DATOS, clave or str(uuid.uuid4()))


# --- servicio ----------------------------------------------------------------------------------------------


def test_primer_registro_activo_sin_auditoria(sesion_lucg: Session, principal_de: PrincipalDe) -> None:
    out = _registrar(sesion_lucg, principal_de())
    assert out.estado == "ACTIVO"
    fila = _fila(sesion_lucg, out.id)
    assert (fila["modelo"], fila["sistema"], fila["navegador"]) == ("Moto G", "Android 15", "Chrome 140")
    assert fila["instalada"] is True and fila["almacenamiento_persistente"] is None
    assert fila["dispositivo_id"] == "tel-1" and str(fila["sesion_id"]) == principal_de().sesion_id
    assert _auditoria(sesion_lucg, out.id) == []


def test_segundo_registro_reemplaza_al_anterior(sesion_lucg: Session, principal_de: PrincipalDe) -> None:
    primero = _registrar(sesion_lucg, principal_de())
    segundo = _registrar(sesion_lucg, principal_de(sesion=str(uuid.uuid4())), dispositivo="tel-2")
    assert segundo.id != primero.id and segundo.estado == "ACTIVO"
    viejo = _fila(sesion_lucg, primero.id)
    assert (viejo["estado"], viejo["motivo_revocacion"]) == ("REVOCADO", "REEMPLAZADO")
    assert str(viejo["revocado_por"]) == principal_de().user_id and viejo["revocado_en"] is not None
    (aud,) = _auditoria(sesion_lucg, primero.id)
    assert aud["accion"] == "DISPOSITIVO_REEMPLAZADO" and str(aud["actor_id"]) == principal_de().user_id
    assert aud["valor_anterior"] == {"estado": "ACTIVO", "motivo_revocacion": None}
    assert aud["valor_nuevo"] == {"estado": "REVOCADO", "motivo_revocacion": "REEMPLAZADO"}
    assert aud["motivo"] is None


def test_misma_sesion_devuelve_la_misma_fila(sesion_lucg: Session, principal_de: PrincipalDe) -> None:
    clave = str(uuid.uuid4())
    primero = _registrar(sesion_lucg, principal_de(), clave=clave)
    assert _registrar(sesion_lucg, principal_de(), clave=clave) == primero
    assert _registrar(sesion_lucg, principal_de()) == primero
    activos = sesion_lucg.execute(
        text("select count(*) from app.dispositivos_repartidor where usuario_id = :u"),
        {"u": principal_de().user_id},
    ).scalar_one()
    assert activos == 1


def test_misma_clave_con_otro_cuerpo_es_422(sesion_lucg: Session, principal_de: PrincipalDe) -> None:
    clave = str(uuid.uuid4())
    _registrar(sesion_lucg, principal_de(), clave=clave)
    with pytest.raises(ErrorDominio) as e:
        servicio.registrar(
            sesion_lucg, principal_de(), "tel-1", DATOS.model_copy(update={"instalada": False}), clave
        )
    assert e.value.codigo == "IDEMPOTENCY_KEY_REUTILIZADA"


def test_sesion_revocada_no_se_reactiva(sesion_lucg: Session, principal_de: PrincipalDe) -> None:
    vieja = principal_de()
    _registrar(sesion_lucg, vieja)
    _registrar(sesion_lucg, principal_de(sesion=str(uuid.uuid4())), dispositivo="tel-2")
    with pytest.raises(SesionRevocada):
        _registrar(sesion_lucg, vieja)


def test_misma_sesion_en_otro_telefono_es_sesion_revocada(
    sesion_lucg: Session, principal_de: PrincipalDe
) -> None:
    _registrar(sesion_lucg, principal_de())
    with pytest.raises(SesionRevocada):
        _registrar(sesion_lucg, principal_de(), dispositivo="tel-otro")


def test_idempotencia_sin_datos_del_telefono(sesion_lucg: Session, principal_de: PrincipalDe) -> None:
    clave = str(uuid.uuid4())
    out = _registrar(sesion_lucg, principal_de(), clave=clave)
    respuesta = sesion_lucg.execute(
        text("select respuesta from app.idempotencia where clave = :c"),
        {"c": f"dispositivos.registro:{principal_de().user_id}:{clave}"},
    ).scalar_one()
    assert respuesta == {"id": str(out.id)}


@pytest.mark.parametrize("sesion", [None, "no-es-uuid"])
def test_sin_session_id(sesion_lucg: Session, principal_de: PrincipalDe, sesion: str | None) -> None:
    p = principal_de(sesion_id=sesion)
    with pytest.raises(SesionSinId):
        _registrar(sesion_lucg, p)


@pytest.mark.parametrize("dispositivo", [None, "", "x" * 101])
def test_sin_dispositivo_id(sesion_lucg: Session, principal_de: PrincipalDe, dispositivo: str | None) -> None:
    with pytest.raises(DispositivoIdRequerido):
        servicio.registrar(sesion_lucg, principal_de(), dispositivo, DATOS, str(uuid.uuid4()))


def test_mio_refleja_activo_y_reemplazado(sesion_lucg: Session, principal_de: PrincipalDe) -> None:
    vieja = principal_de()
    antes = servicio.mio(sesion_lucg, vieja, "tel-1")
    assert (antes.estado, antes.motivo_revocacion) == ("NO_REGISTRADO", None)
    _registrar(sesion_lucg, vieja)
    activo = servicio.mio(sesion_lucg, vieja, "tel-1")
    assert (activo.estado, activo.motivo_revocacion) == ("ACTIVO", None)
    assert servicio.mio(sesion_lucg, vieja, "tel-otro").estado == "NO_REGISTRADO"
    assert servicio.mio(sesion_lucg, principal_de(sesion_id=None), "tel-1").estado == "NO_REGISTRADO"
    assert servicio.mio(sesion_lucg, vieja, None).estado == "NO_REGISTRADO"
    _registrar(sesion_lucg, principal_de(sesion=str(uuid.uuid4())), dispositivo="tel-2")
    reemplazado = servicio.mio(sesion_lucg, vieja, "tel-1")
    assert (reemplazado.estado, reemplazado.motivo_revocacion) == ("REVOCADO", "REEMPLAZADO")


def test_restriccion_violada_es_registro_simultaneo(sesion_lucg: Session, principal_de: PrincipalDe) -> None:
    """Red de seguridad: si el candado fallara, `dispositivos_un_activo` se vuelve REGISTRO_SIMULTANEO."""
    p = principal_de()
    _registrar(sesion_lucg, p)
    with pytest.raises(RegistroSimultaneo):
        servicio._insertar(sesion_lucg, uuid.UUID(p.user_id), "tel-9", uuid.uuid4(), DATOS)


def test_otra_restriccion_se_propaga(sesion_lucg: Session) -> None:
    with pytest.raises(IntegrityError):
        servicio._insertar(sesion_lucg, uuid.uuid4(), "tel-9", uuid.uuid4(), DATOS)  # usuario inexistente


# --- concurrencia (COMMIT) ---------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    e = create_engine(os.environ["DATABASE_URL"])  # rol lucg_api, sin BYPASSRLS
    yield e
    e.dispose()


def test_concurrencia_dos_registros_dejan_un_activo(engine: Engine) -> None:
    with Session(engine) as s, s.begin():
        fijar_contexto(s, "lucg", None, ["coordinador"])
        usuario = crear_usuario(s, ["repartidor"], estado="INACTIVO")
    barrera = threading.Barrier(2)
    resultados: list[Any] = []

    def _uno(n: int) -> None:
        p = Principal(
            user_id=str(usuario),
            org_tipo="lucg",
            org_id=None,
            roles=["repartidor"],
            sesion_id=str(uuid.uuid4()),
        )
        with Session(engine) as s, s.begin():
            s.execute(text("set local lock_timeout = '10s'"))
            barrera.wait()
            try:
                resultados.append(servicio.registrar(s, p, f"tel-c{n}", DATOS, str(uuid.uuid4())))
            except Exception as e:  # la prueba informa cualquier fallo
                resultados.append(e)

    hilos = [threading.Thread(target=_uno, args=(n,)) for n in (1, 2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    assert all(not isinstance(r, Exception) for r in resultados), resultados
    with Session(engine) as s, s.begin():
        fijar_contexto(s, "lucg", None, ["coordinador"])
        estados = sorted(
            (r.estado, r.motivo_revocacion)
            for r in s.execute(
                text(
                    "select estado, motivo_revocacion from app.dispositivos_repartidor where usuario_id = :u"
                ),
                {"u": usuario},
            )
        )
    assert estados == [("ACTIVO", None), ("REVOCADO", "REEMPLAZADO")]


# --- HTTP ---------------------------------------------------------------------------------------------------

_URL = "/api/v1/dispositivos"
_CUERPO = {"modelo": "Moto G", "sistema": "Android 15", "navegador": "Chrome 140", "instalada": True}


def test_http_registra_201_y_mio(api: TestClient, cabeceras_telefono: Cabeceras) -> None:
    mio = api.get(f"{_URL}/mio", headers=cabeceras_telefono(clave=None))
    assert mio.status_code == 200 and mio.json()["estado"] == "NO_REGISTRADO"
    assert mio.json()["autorizacion"]["texto_codigo"] == "AUTORIZACION_REPARTIDOR"
    r = api.post(_URL, json=_CUERPO, headers=cabeceras_telefono())
    assert r.status_code == 201, r.text
    assert r.json()["estado"] == "ACTIVO" and set(r.json()) == {"id", "estado", "registrado_en"}
    mio = api.get(f"{_URL}/mio", headers=cabeceras_telefono(clave=None))
    assert (mio.json()["estado"], mio.json()["motivo_revocacion"]) == ("ACTIVO", None)


def test_http_sin_cabecera_de_dispositivo_400(api: TestClient, cabeceras_telefono: Cabeceras) -> None:
    h = cabeceras_telefono()
    del h["X-Dispositivo-Id"]
    r = api.post(_URL, json=_CUERPO, headers=h)
    assert (r.status_code, r.json()["title"]) == (400, "DISPOSITIVO_ID_REQUERIDO")


def test_http_token_sin_session_id_401(
    api: TestClient, emitir_token: Callable[..., str], actores: Any
) -> None:
    h = {
        "Authorization": f"Bearer {emitir_token(sub=str(actores['repartidor']))}",
        "Idempotency-Key": str(uuid.uuid4()),
        "X-Dispositivo-Id": "tel-1",
    }
    r = api.post(_URL, json=_CUERPO, headers=h)
    assert (r.status_code, r.json()["title"]) == (401, "SESION_SIN_ID")


def test_http_cuerpo_con_campo_extra_422(api: TestClient, cabeceras_telefono: Cabeceras) -> None:
    r = api.post(_URL, json=_CUERPO | {"imei": "123"}, headers=cabeceras_telefono())
    assert r.status_code == 422


@pytest.mark.parametrize("rol", ["coordinador", "bodega"])
def test_http_roles_sin_permiso_403(api: TestClient, cabeceras_telefono: Cabeceras, rol: str) -> None:
    assert api.post(_URL, json=_CUERPO, headers=cabeceras_telefono(rol)).status_code == 403
    assert api.get(f"{_URL}/mio", headers=cabeceras_telefono(rol, clave=None)).status_code == 403


def test_http_autorizacion_requerida_409(
    api: TestClient, cabeceras_telefono: Cabeceras, publicar_autorizacion: Callable[..., None]
) -> None:
    publicar_autorizacion("v1")
    r = api.post(_URL, json=_CUERPO, headers=cabeceras_telefono())
    assert (r.status_code, r.json()["title"]) == (409, "AUTORIZACION_REQUERIDA")
    assert r.json()["extra"] == {"texto_codigo": "AUTORIZACION_REPARTIDOR", "version": "v1"}
