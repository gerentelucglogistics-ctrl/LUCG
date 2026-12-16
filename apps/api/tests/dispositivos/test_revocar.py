"""Revocación del teléfono por el coordinador, lista de la consola y dependencias de teléfono activo
(fase 3.2, D-01, D-02; T-3.2-22, T-3.2-25, T-3.2-26, T-3.2-27).

HTTP con `api` (la sesión de la prueba se revierte). Las dependencias se llaman directamente: su uso sobre
`/hojas-ruta/mia*` y `/sync/eventos` se prueba en los planes 07 y 08.
"""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.dispositivos.dependencias import telefono_activo, telefono_para_sync
from app.modules.dispositivos.errores import DispositivoNoRegistrado, DispositivoRevocado
from tests.dispositivos.conftest import Cabeceras
from tests.fabricas_rutas import ActoresRutas

MOTIVO = "Teléfono perdido en ruta"
Registrado = Callable[[str], dict[str, str]]
PrincipalDe = Callable[..., Principal]


def _url(repartidor_id: uuid.UUID | str) -> str:
    return f"/api/v1/repartidores/{repartidor_id}/telefono/revocar"


def _revocar(api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas, **kw: Any) -> Any:
    h = cabeceras(kw.pop("rol", "coordinador"), clave=kw.pop("clave", ""))
    cuerpo = {"motivo": kw.pop("motivo", MOTIVO)}
    return api.post(_url(kw.pop("repartidor_id", actores.repartidor_a.repartidor_id)), json=cuerpo, headers=h)


def _fila_activa_o_ultima(s: Session, usuario_id: uuid.UUID) -> Any:
    return (
        s.execute(
            text(
                "select * from app.dispositivos_repartidor where usuario_id = :u"
                " order by registrado_en desc, id limit 1"
            ),
            {"u": usuario_id},
        )
        .mappings()
        .one()
    )


# --- revocar ----------------------------------------------------------------------------------------------


def test_coordinador_revoca_con_auditoria(
    api: TestClient,
    cabeceras: Cabeceras,
    actores: ActoresRutas,
    telefono_registrado: Registrado,
    sesion_lucg: Session,
) -> None:
    telefono_registrado("repartidor")
    r = _revocar(api, cabeceras, actores)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["estado"], cuerpo["motivo_revocacion"]) == ("REVOCADO", "COORDINADOR")
    assert cuerpo["repartidor_id"] == str(actores.repartidor_a.repartidor_id)
    fila = _fila_activa_o_ultima(sesion_lucg, actores["repartidor"])
    assert (fila["estado"], fila["motivo_revocacion"]) == ("REVOCADO", "COORDINADOR")
    assert fila["revocado_por"] == actores.coordinador and fila["revocado_en"] is not None
    aud = (
        sesion_lucg.execute(text("select * from app.auditoria where objeto_id = :i"), {"i": fila["id"]})
        .mappings()
        .one()
    )
    assert aud["accion"] == "DISPOSITIVO_REVOCADO" and aud["actor_id"] == actores.coordinador
    assert aud["motivo"] == MOTIVO
    assert aud["valor_nuevo"] == {"estado": "REVOCADO", "motivo_revocacion": "COORDINADOR"}


def test_sin_telefono_activo_y_reenvio(
    api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas, telefono_registrado: Registrado
) -> None:
    telefono_registrado("repartidor")
    clave = str(uuid.uuid4())
    primera = _revocar(api, cabeceras, actores, clave=clave)
    assert primera.status_code == 200
    reenvio = _revocar(api, cabeceras, actores, clave=clave)
    assert (reenvio.status_code, reenvio.json()) == (200, primera.json())
    otra = _revocar(api, cabeceras, actores)
    assert (otra.status_code, otra.json()["title"]) == (409, "SIN_TELEFONO_ACTIVO")


def test_repartidor_sin_telefono_nunca_registrado(
    api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas
) -> None:
    r = _revocar(api, cabeceras, actores, repartidor_id=actores.repartidor_b.repartidor_id)
    assert (r.status_code, r.json()["title"]) == (409, "SIN_TELEFONO_ACTIVO")


def test_ficha_sin_usuario(
    api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas, sesion_lucg: Session
) -> None:
    ficha = sesion_lucg.execute(
        text("insert into app.repartidores (nombre) values ('Sin usuario de prueba') returning id")
    ).scalar_one()
    r = _revocar(api, cabeceras, actores, repartidor_id=ficha)
    assert (r.status_code, r.json()["title"]) == (409, "SIN_TELEFONO_ACTIVO")


def test_repartidor_inexistente_404(api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas) -> None:
    r = _revocar(api, cabeceras, actores, repartidor_id=uuid.uuid4())
    assert (r.status_code, r.json()["title"]) == (404, "REPARTIDOR_NO_ENCONTRADO")


@pytest.mark.parametrize("motivo", ["123456789", "   corto   ", "x" * 501])
def test_motivo_fuera_de_rango_422(
    api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas, motivo: str
) -> None:
    assert _revocar(api, cabeceras, actores, motivo=motivo).status_code == 422


def test_sin_idempotency_key_400(api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas) -> None:
    assert _revocar(api, cabeceras, actores, clave=None).status_code == 400


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_roles_sin_permiso_403(
    api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas, rol: str
) -> None:
    assert _revocar(api, cabeceras, actores, rol=rol).status_code == 403


def test_administrador_de_cuenta_403(
    api: TestClient, cabeceras_lectura: Callable[..., dict[str, str]], actores: ActoresRutas
) -> None:
    h = cabeceras_lectura(roles=["administrador"], org_tipo="cuenta") | {"Idempotency-Key": str(uuid.uuid4())}
    r = api.post(_url(actores.repartidor_a.repartidor_id), json={"motivo": MOTIVO}, headers=h)
    assert r.status_code == 403


def test_superadministrador_revoca(
    api: TestClient, cabeceras: Cabeceras, actores: ActoresRutas, telefono_registrado: Registrado
) -> None:
    telefono_registrado("repartidor")
    assert _revocar(api, cabeceras, actores, rol="superadministrador").status_code == 200


def test_mio_tras_revocar(
    api: TestClient,
    cabeceras: Cabeceras,
    cabeceras_telefono: Cabeceras,
    actores: ActoresRutas,
    telefono_registrado: Registrado,
) -> None:
    telefono_registrado("repartidor")
    _revocar(api, cabeceras, actores)
    r = api.get("/api/v1/dispositivos/mio", headers=cabeceras_telefono("repartidor", clave=None))
    assert r.status_code == 200
    assert (r.json()["estado"], r.json()["motivo_revocacion"]) == ("REVOCADO", "COORDINADOR")


# --- teléfonos de la consola ------------------------------------------------------------------------------


def test_telefonos_lista_solo_activos(
    api: TestClient,
    cabeceras: Cabeceras,
    cabeceras_telefono: Cabeceras,
    actores: ActoresRutas,
    telefono_registrado: Registrado,
) -> None:
    telefono_registrado("repartidor_a")
    telefono_registrado("repartidor_b")
    _revocar(api, cabeceras, actores, repartidor_id=actores.repartidor_b.repartidor_id)
    r = api.get("/api/v1/dispositivos/telefonos", headers=cabeceras("coordinador", clave=None))
    assert r.status_code == 200
    propios = [
        t
        for t in r.json()
        if t["repartidor_id"]
        in {str(actores.repartidor_a.repartidor_id), str(actores.repartidor_b.repartidor_id)}
    ]
    assert [t["repartidor_id"] for t in propios] == [str(actores.repartidor_a.repartidor_id)]
    (telefono,) = propios
    assert telefono["instalada"] is True and telefono["ultima_sincronizacion_en"] is None
    assert set(telefono) == {
        "id",
        "repartidor_id",
        "modelo",
        "sistema",
        "navegador",
        "instalada",
        "almacenamiento_persistente",
        "registrado_en",
        "ultima_sincronizacion_en",
    }


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_telefonos_403(api: TestClient, cabeceras: Cabeceras, rol: str) -> None:
    assert api.get("/api/v1/dispositivos/telefonos", headers=cabeceras(rol, clave=None)).status_code == 403


# --- dependencias de teléfono activo ----------------------------------------------------------------------


def test_telefono_activo_sin_cabecera_o_de_otra_sesion(
    sesion_lucg: Session, principal_de: PrincipalDe, telefono_registrado: Registrado
) -> None:
    telefono_registrado("repartidor")
    p = principal_de()
    with pytest.raises(DispositivoNoRegistrado):
        telefono_activo(telefono_para_sync(p, sesion_lucg, None))
    with pytest.raises(DispositivoNoRegistrado):
        telefono_para_sync(principal_de(sesion=str(uuid.uuid4())), sesion_lucg, "tel-repartidor_a")
    with pytest.raises(DispositivoNoRegistrado):
        telefono_para_sync(principal_de(sesion_id=None), sesion_lucg, "tel-repartidor_a")
    with pytest.raises(DispositivoNoRegistrado):
        telefono_para_sync(p, sesion_lucg, "tel-otro")


def test_telefono_activo_pasa_y_revocado_no(
    api: TestClient,
    cabeceras: Cabeceras,
    actores: ActoresRutas,
    sesion_lucg: Session,
    principal_de: PrincipalDe,
    telefono_registrado: Registrado,
) -> None:
    telefono_registrado("repartidor")
    p = principal_de()
    activo = telefono_activo(telefono_para_sync(p, sesion_lucg, "tel-repartidor_a"))
    assert (activo.estado, activo.dispositivo_id, activo.revocado_en) == ("ACTIVO", "tel-repartidor_a", None)
    assert activo.usuario_id == actores["repartidor"]
    _revocar(api, cabeceras, actores)
    revocado = telefono_para_sync(p, sesion_lucg, "tel-repartidor_a")
    assert revocado.estado == "REVOCADO" and revocado.revocado_en is not None and revocado.id == activo.id
    with pytest.raises(DispositivoRevocado):
        telefono_activo(revocado)
