"""Autorización del repartidor antes de registrar el teléfono (fase 3.2, D-05, ADR-022; T-3.2-28).

Hoy el catálogo no tiene versión publicada de AUTORIZACION_REPARTIDOR: el registro no se bloquea y `mio` dice
BORRADOR. Con una versión publicada sin aceptar → 409 AUTORIZACION_REQUERIDA con `texto_codigo` y `version`.
"""

import uuid
from collections.abc import Callable

import pytest
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.dispositivos import servicio
from app.modules.dispositivos.errores import AutorizacionRequerida
from app.modules.dispositivos.esquemas import DispositivoIn
from app.modules.legal.esquemas import AceptacionIn
from app.modules.legal.servicio import registrar_aceptacion

DATOS = DispositivoIn(instalada=False)
PrincipalDe = Callable[..., Principal]
Publicar = Callable[..., None]


def _aceptar(s: Session, p: Principal, version: str) -> None:
    datos = AceptacionIn(texto_codigo="AUTORIZACION_REPARTIDOR", version=version)
    registrar_aceptacion(s, p, str(uuid.uuid4()), datos)


def test_sin_version_publicada_registra(sesion_lucg: Session, principal_de: PrincipalDe) -> None:
    p = principal_de()
    assert servicio.registrar(sesion_lucg, p, "tel-1", DATOS, str(uuid.uuid4())).estado == "ACTIVO"
    autorizacion = servicio.mio(sesion_lucg, p, "tel-1").autorizacion
    assert autorizacion.model_dump() == {
        "estado": "BORRADOR",
        "texto_codigo": "AUTORIZACION_REPARTIDOR",
        "version": None,
    }


def test_version_publicada_sin_aceptar_bloquea(
    sesion_lucg: Session, principal_de: PrincipalDe, publicar_autorizacion: Publicar
) -> None:
    publicar_autorizacion("v1")
    p = principal_de()
    with pytest.raises(AutorizacionRequerida) as e:
        servicio.registrar(sesion_lucg, p, "tel-1", DATOS, str(uuid.uuid4()))
    assert e.value.codigo == "AUTORIZACION_REQUERIDA" and e.value.status == 409
    assert e.value.extra == {"texto_codigo": "AUTORIZACION_REPARTIDOR", "version": "v1"}
    mio = servicio.mio(sesion_lucg, p, "tel-1")
    assert mio.estado == "NO_REGISTRADO"
    assert (mio.autorizacion.estado, mio.autorizacion.version) == ("PENDIENTE", "v1")


def test_tras_aceptar_registra(
    sesion_lucg: Session, principal_de: PrincipalDe, publicar_autorizacion: Publicar
) -> None:
    publicar_autorizacion("v1")
    p = principal_de()
    _aceptar(sesion_lucg, p, "v1")
    assert servicio.registrar(sesion_lucg, p, "tel-1", DATOS, str(uuid.uuid4())).estado == "ACTIVO"
    autorizacion = servicio.mio(sesion_lucg, p, "tel-1").autorizacion
    assert (autorizacion.estado, autorizacion.version) == ("ACEPTADA", "v1")


def test_version_nueva_vuelve_a_pedir_aceptacion(
    sesion_lucg: Session, principal_de: PrincipalDe, publicar_autorizacion: Publicar
) -> None:
    publicar_autorizacion("v1")
    p = principal_de()
    _aceptar(sesion_lucg, p, "v1")
    publicar_autorizacion("v2", segundos=1)
    with pytest.raises(AutorizacionRequerida) as e:
        servicio.registrar(sesion_lucg, p, "tel-1", DATOS, str(uuid.uuid4()))
    assert e.value.extra == {"texto_codigo": "AUTORIZACION_REPARTIDOR", "version": "v2"}


def test_aceptacion_de_otro_usuario_no_cuenta(
    sesion_lucg: Session, principal_de: PrincipalDe, publicar_autorizacion: Publicar
) -> None:
    publicar_autorizacion("v1")
    _aceptar(sesion_lucg, principal_de("repartidor_b"), "v1")
    with pytest.raises(AutorizacionRequerida):
        servicio.registrar(sesion_lucg, principal_de(), "tel-1", DATOS, str(uuid.uuid4()))
