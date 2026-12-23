"""API de cuentas: selector por conector (1.5), alta, edición, estado y cláusula (2.1, plan 07).

Corren sobre `sesion_lucg` (transacción revertida). «Hoy» es el de Bogotá.
"""

import json
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.permisos import EXTERNOS
from app.modules.cuentas.reglas import ReglasContrato
from app.modules.envios.plazos import BOGOTA
from tests.fabricas import (
    crear_contrato,
    crear_cuenta,
    crear_cuenta_imile,
    fijar_contexto,
    poner_estado_cuenta,
)

URL = "/api/v1/cuentas"
Cabeceras = Callable[..., dict[str, str]]


def test_cuentas_imile_con_y_sin_contrato(
    api_lectura: TestClient, sesion_lucg: Session, cabeceras_lectura: Cabeceras
) -> None:
    con = crear_cuenta_imile(sesion_lucg, "IMILE con contrato")
    sin = crear_cuenta(sesion_lucg, f"IMILE sin contrato {uuid.uuid4().hex[:8]}")
    otra = crear_cuenta(sesion_lucg, f"Otro aliado {uuid.uuid4().hex[:8]}")
    directo = crear_cuenta(sesion_lucg, f"IMILE directo {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    r = api_lectura.get(URL, params={"conector": "IMILE"}, headers=cabeceras_lectura())
    assert r.status_code == 200, r.text
    por_id = {c["id"]: c for c in r.json()}
    assert por_id[str(con)]["contrato_vigente"] is True
    assert por_id[str(sin)]["contrato_vigente"] is False
    assert {"id", "nombre", "tipo", "contrato_vigente"} <= set(por_id[str(con)])
    assert str(otra) not in por_id
    assert str(directo) not in por_id
    orden = [c["contrato_vigente"] for c in r.json()]
    assert orden == sorted(orden, reverse=True)  # con contrato primero


def test_cuentas_imile_incluye_la_que_ya_importo(
    api_lectura: TestClient, sesion_lucg: Session, cabeceras_lectura: Cabeceras
) -> None:
    cuenta = crear_cuenta(sesion_lucg, f"Nombre distinto {uuid.uuid4().hex[:8]}")
    crear_contrato(sesion_lucg, cuenta)
    sesion_lucg.execute(
        text(
            "insert into app.importaciones (cuenta_id, tipo, sha256, ruta_storage, origen)"
            " values (:c, 'LLEGADA', repeat('a', 64), 'x/y.xlsx', 'CLI')"
        ),
        {"c": cuenta},
    )
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])

    r = api_lectura.get(URL, params={"conector": "IMILE"}, headers=cabeceras_lectura())
    assert str(cuenta) in {c["id"] for c in r.json()}


def test_cuentas_conector_desconocido_422(api_lectura: TestClient, cabeceras_lectura: Cabeceras) -> None:
    assert api_lectura.get(URL, params={"conector": "OTRO"}, headers=cabeceras_lectura()).status_code == 422
    # desde 2.1 el conector es opcional: sin él se listan todas las cuentas
    assert api_lectura.get(URL, headers=cabeceras_lectura()).status_code == 200


def test_cuentas_matriz_de_permisos(
    api_lectura: TestClient, sesion_lucg: Session, cabeceras_lectura: Cabeceras
) -> None:
    cuenta = crear_cuenta_imile(sesion_lucg)
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    params = {"conector": "IMILE"}
    assert api_lectura.get(URL, params=params).status_code == 401
    de_cuenta = cabeceras_lectura(roles=["consulta"], org_tipo="cuenta", org_id=cuenta)
    assert api_lectura.get(URL, params=params, headers=de_cuenta).status_code == 403
    assert (
        api_lectura.get(URL, params=params, headers=cabeceras_lectura(roles=["repartidor"])).status_code
        == 403
    )
    assert api_lectura.get(URL, params=params, headers=cabeceras_lectura()).status_code == 200
    assert (
        api_lectura.get(
            URL, params=params, headers=cabeceras_lectura(roles=["superadministrador"])
        ).status_code
        == 200
    )


# --- alta y edición (fase 2.1, plan 07; D-05, D-12) --------------------------------------------------------

HOY = datetime.now(BOGOTA).date()
OPERADOR = {"razon_social": "Operador Postal SAS", "nit": "900123456-1"}
Llamar = Callable[..., Any]


def _contrato(**extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "vigente_desde": HOY.isoformat(),
        "modalidad_legal": "SUBCONTRATISTA",
        "operador_responsable": OPERADOR,
    }
    return {**base, **extra}


def _nombre(prefijo: str = "Cuenta") -> str:
    return f"{prefijo} {uuid.uuid4().hex[:8]}"


@pytest.fixture
def llamar(api_lectura: TestClient, cabeceras_lectura: Cabeceras) -> Llamar:
    """Atajo: método, ruta y cuerpo; coordinador por defecto y `Idempotency-Key` nueva por escritura."""

    def _llamar(
        metodo: str,
        ruta: str = "",
        cuerpo: Any = None,
        *,
        roles: list[str] | None = None,
        clave: str | None = None,
        **params: Any,
    ) -> Any:
        externo = bool(roles) and roles[0] in EXTERNOS
        h = cabeceras_lectura(roles=roles, org_tipo="cuenta" if externo else "lucg")
        if metodo != "GET":
            h = {**h, "Idempotency-Key": clave or uuid.uuid4().hex}
        return api_lectura.request(metodo, URL + ruta, json=cuerpo, headers=h, params=params or None)

    return _llamar


def _auditoria(s: Session, accion: str, cuenta: str) -> list[tuple[str | None, str]]:
    filas = s.execute(
        text(
            "select motivo, coalesce(valor_nuevo::text, '') || coalesce(valor_anterior::text, '')"
            " from app.auditoria where accion = :a and objeto_id = :c"
        ),
        {"a": accion, "c": cuenta},
    ).all()
    return [(f[0], f[1]) for f in filas]


@pytest.mark.parametrize("tipo", ["ALIADO", "DIRECTO"])
def test_alta_con_y_sin_contrato_inicial(llamar: Llamar, tipo: str) -> None:
    r = llamar("POST", "", {"tipo": tipo, "nombre": _nombre(), "contrato_inicial": _contrato()})
    assert r.status_code == 201, r.text
    ficha = r.json()
    assert ficha["tipo"] == tipo and ficha["estado"] == "ACTIVA" and ficha["contrato_vigente"] is True
    assert ficha["contrato"]["estado"] == "VIGENTE"
    assert ficha["clausula_pendiente"] is (tipo == "ALIADO")

    r = llamar("POST", "", {"tipo": tipo, "nombre": _nombre()})
    assert r.status_code == 201, r.text
    assert r.json()["contrato"] is None and r.json()["contrato_vigente"] is False


@pytest.mark.parametrize("tipo", ["OCASIONAL", "TIENDA"])
def test_defecto_ocasional_y_tienda(llamar: Llamar, tipo: str) -> None:
    r = llamar("POST", "", {"tipo": tipo, "nombre": _nombre()})
    assert r.status_code == 422
    assert r.json()["title"] == "CONTRATO_INICIAL_REQUERIDO"

    r = llamar("POST", "", {"tipo": tipo, "nombre": _nombre(), "contrato_inicial": _contrato()})
    assert r.status_code == 201, r.text
    assert r.json()["contrato"]["reglas"] == ReglasContrato().model_dump(mode="json")


def test_contrato_inicial_invalido_no_deja_la_cuenta(llamar: Llamar) -> None:
    nombre = _nombre("Huerfana")
    invalido = _contrato(modalidad_legal="SERVICIO_PROPIO", operador_responsable=None)
    r = llamar("POST", "", {"tipo": "DIRECTO", "nombre": nombre, "contrato_inicial": invalido})
    assert r.status_code == 422, r.text
    assert nombre not in {c["nombre"] for c in llamar("GET").json()}


def test_alta_idempotente(llamar: Llamar, sesion_lucg: Session) -> None:
    cuerpo = {"tipo": "DIRECTO", "nombre": _nombre("Idem")}
    clave = uuid.uuid4().hex
    a = llamar("POST", "", cuerpo, clave=clave)
    b = llamar("POST", "", cuerpo, clave=clave)
    assert a.status_code == b.status_code == 201
    assert a.json()["id"] == b.json()["id"]
    n = sesion_lucg.execute(
        text("select count(*) from app.cuentas where nombre = :n"), {"n": cuerpo["nombre"]}
    ).scalar_one()
    assert n == 1


def _respuesta_guardada(s: Session, clave: str) -> str:
    return str(
        s.execute(
            text("select respuesta::text from app.idempotencia where clave like :c"), {"c": f"%:{clave}"}
        ).scalar_one()
    )


def test_idempotencia_no_guarda_datos_personales_y_el_reenvio_relee(
    llamar: Llamar, sesion_lucg: Session
) -> None:
    """WR-05: `app.idempotencia` guarda solo el id; NIT, contacto y operador responsable no se copian ahí."""
    cuerpo = {
        "tipo": "ALIADO",
        "nombre": _nombre("Privada"),
        "nit": "900555444-1",
        "contacto": {"nombre": "Ana Reservada", "telefono": "3109998877", "correo": "ana@privada.co"},
        "contrato_inicial": _contrato(),
    }
    clave = uuid.uuid4().hex
    a = llamar("POST", "", cuerpo, clave=clave)
    assert a.status_code == 201, a.text
    guardada = _respuesta_guardada(sesion_lucg, clave)
    assert json.loads(guardada) == {"id": a.json()["id"]}
    for dato in (
        "900555444",
        "Reservada",
        "3109998877",
        "ana@privada.co",
        OPERADOR["nit"],
        "Operador Postal",
    ):
        assert dato not in guardada
    b = llamar("POST", "", cuerpo, clave=clave)
    assert b.status_code == 201
    assert b.json() == a.json()  # el reenvío relee la ficha completa, sin escribir otra vez

    cuenta = a.json()["id"]
    clave = uuid.uuid4().hex
    cambios = {"contacto": {"nombre": "Otra Reservada", "telefono": "3001112233", "correo": "o@privada.co"}}
    r = llamar("PATCH", f"/{cuenta}", cambios, clave=clave)
    assert r.status_code == 200, r.text
    assert "Otra Reservada" not in _respuesta_guardada(sesion_lucg, clave)
    assert llamar("PATCH", f"/{cuenta}", cambios, clave=clave).json() == r.json()

    clave = uuid.uuid4().hex
    contrato = _contrato(vigente_desde=(HOY + timedelta(days=3)).isoformat())
    r = llamar("POST", f"/{cuenta}/contratos", contrato, clave=clave)
    assert r.status_code == 201, r.text
    assert OPERADOR["nit"] not in _respuesta_guardada(sesion_lucg, clave)
    otra = llamar("POST", f"/{cuenta}/contratos", contrato, clave=clave)
    assert otra.status_code == 201
    assert otra.json() == r.json()


def test_alta_valida_datos(llamar: Llamar) -> None:
    assert llamar("POST", "", {"tipo": "OTRO", "nombre": "x"}).status_code == 422
    assert llamar("POST", "", {"tipo": "DIRECTO", "nombre": "  "}).status_code == 422
    assert llamar("POST", "", {"tipo": "DIRECTO", "nombre": "x", "nit": "abc"}).status_code == 422
    assert llamar("POST", "", {"tipo": "DIRECTO", "nombre": "x", "extra": 1}).status_code == 422


def test_editar_cuenta_audita_marcas_sin_datos_personales(llamar: Llamar, sesion_lucg: Session) -> None:
    creada = llamar("POST", "", {"tipo": "DIRECTO", "nombre": _nombre("Vieja")}).json()
    cambios = {
        "nombre": _nombre("Nueva"),
        "nit": "900111222-3",
        "contacto": {"nombre": "Maria Secreta", "telefono": "3001234567", "correo": "m@ejemplo.co"},
    }
    r = llamar("PATCH", f"/{creada['id']}", cambios)
    assert r.status_code == 200, r.text
    assert r.json()["nombre"] == cambios["nombre"] and r.json()["nit"] == "900111222-3"
    assert r.json()["contacto"]["nombre"] == "Maria Secreta"
    ((_, texto),) = _auditoria(sesion_lucg, "CUENTA_ACTUALIZADA", creada["id"])
    assert all(m in texto for m in ("nit_cambiado", "contacto_cambiado", "nombre_cambiado"))
    assert "900111222" not in texto and "Secreta" not in texto and "3001234567" not in texto
    creacion = _auditoria(sesion_lucg, "CUENTA_CREADA", creada["id"])
    assert len(creacion) == 1

    # lo que no viene no se toca
    r = llamar("PATCH", f"/{creada['id']}", {"nombre": cambios["nombre"]})
    assert r.json()["nit"] == "900111222-3" and r.json()["contacto"]["nombre"] == "Maria Secreta"


def test_editar_cuenta_no_cambia_el_tipo(llamar: Llamar) -> None:
    creada = llamar("POST", "", {"tipo": "DIRECTO", "nombre": _nombre()}).json()
    assert llamar("PATCH", f"/{creada['id']}", {"tipo": "ALIADO"}).status_code == 422
    assert llamar("PATCH", f"/{uuid.uuid4()}", {"nombre": "x"}).status_code == 404


def test_listar_filtra_por_tipo_y_estado_y_ficha(llamar: Llamar, sesion_lucg: Session) -> None:
    directo = crear_cuenta(sesion_lucg, _nombre("Directo"), tipo="DIRECTO")
    aliado = crear_cuenta(sesion_lucg, _nombre("Aliado"), tipo="ALIADO")
    sesion_lucg.execute(text("update app.cuentas set estado = 'INACTIVA' where id = :c"), {"c": directo})

    por_tipo = {c["id"] for c in llamar("GET", tipo="DIRECTO").json()}
    assert str(directo) in por_tipo and str(aliado) not in por_tipo
    inactivas = {c["id"] for c in llamar("GET", estado="INACTIVA").json()}
    assert str(directo) in inactivas and str(aliado) not in inactivas
    activas = {c["id"] for c in llamar("GET", tipo="DIRECTO", estado="ACTIVA").json()}
    assert str(directo) not in activas
    assert llamar("GET", tipo="OTRO").status_code == 422

    ficha = llamar("GET", f"/{aliado}")
    assert ficha.status_code == 200 and ficha.json()["id"] == str(aliado)
    assert ficha.json()["clausula_pendiente"] is True
    r = llamar("GET", f"/{uuid.uuid4()}")
    assert r.status_code == 404 and r.json()["title"] == "CUENTA_NO_ENCONTRADA"


# --- conector IMILE en el listado y la ficha (fase 3.5.1; D-02, D-07, D-12) -------------------------------


def _aliadas_activas(llamar: Llamar) -> list[dict[str, Any]]:
    r = llamar("GET", tipo="ALIADO", estado="ACTIVA")
    assert r.status_code == 200, r.text
    return list(r.json())


def test_listado_de_aliadas_activas_dice_si_usan_el_conector(llamar: Llamar, sesion_lucg: Session) -> None:
    con = str(crear_cuenta_imile(sesion_lucg))
    sin = str(crear_cuenta(sesion_lucg, _nombre("Otro aliado")))
    inactiva = str(crear_cuenta(sesion_lucg, _nombre("IMILE inactiva")))
    directo = str(crear_cuenta(sesion_lucg, _nombre("IMILE directo"), tipo="DIRECTO"))
    poner_estado_cuenta(sesion_lucg, uuid.UUID(inactiva), "INACTIVA")

    lista = _aliadas_activas(llamar)
    por_id = {c["id"]: c for c in lista}
    assert por_id[con]["usa_conector"] is True and por_id[sin]["usa_conector"] is False
    assert inactiva not in por_id and directo not in por_id
    orden = [c["contrato_vigente"] for c in lista]
    assert orden == sorted(orden, reverse=True)
    directos = {c["id"]: c for c in llamar("GET", tipo="DIRECTO").json()}
    assert directos[directo]["usa_conector"] is False


def test_aliada_reactivada_vuelve_al_listado(llamar: Llamar, sesion_lucg: Session) -> None:
    cuenta = str(crear_cuenta(sesion_lucg, _nombre("Otro aliado")))
    assert llamar("POST", f"/{cuenta}/desactivar", {"motivo": "baja"}).status_code == 200
    assert cuenta not in {c["id"] for c in _aliadas_activas(llamar)}
    assert llamar("POST", f"/{cuenta}/reactivar", {"motivo": "vuelve"}).status_code == 200
    assert cuenta in {c["id"] for c in _aliadas_activas(llamar)}


def test_ficha_y_listado_coinciden_en_usa_conector(llamar: Llamar, sesion_lucg: Session) -> None:
    cuenta = str(crear_cuenta(sesion_lucg, _nombre("IMILE ficha")))

    def _en_lista() -> bool:
        return bool({c["id"]: c for c in _aliadas_activas(llamar)}[cuenta]["usa_conector"])

    assert llamar("GET", f"/{cuenta}").json()["usa_conector"] is True and _en_lista() is True
    r = llamar("PATCH", f"/{cuenta}", {"nombre": _nombre("Renombrada")})
    assert r.status_code == 200, r.text
    assert r.json()["usa_conector"] is False and _en_lista() is False


@pytest.mark.parametrize("rol", ["bodega", "repartidor", "administrador", "operador", "consulta"])
def test_escrituras_de_cuentas_403_sin_permiso(llamar: Llamar, sesion_lucg: Session, rol: str) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    org = {"roles": [rol]}
    cuerpo = {"tipo": "DIRECTO", "nombre": "x"}
    assert llamar("POST", "", cuerpo, **org).status_code == 403
    assert llamar("PATCH", f"/{cuenta}", {"nombre": "y"}, **org).status_code == 403


def test_superadministrador_crea_y_no_hay_delete(llamar: Llamar, sesion_lucg: Session) -> None:
    r = llamar(
        "POST",
        "",
        {"tipo": "TIENDA", "nombre": _nombre(), "contrato_inicial": _contrato()},
        roles=["superadministrador"],
    )
    assert r.status_code == 201, r.text
    assert llamar("DELETE", f"/{r.json()['id']}").status_code == 405


# --- desactivar, reactivar y cláusula (D-11, D-21) ---------------------------------------------------------


@pytest.mark.parametrize("rol", ["bodega", "repartidor", "administrador", "operador", "consulta"])
def test_inactiva_y_clausula_403_sin_permiso(llamar: Llamar, sesion_lucg: Session, rol: str) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    org = {"roles": [rol]}
    assert llamar("POST", f"/{cuenta}/desactivar", {"motivo": "m"}, **org).status_code == 403
    assert llamar("POST", f"/{cuenta}/reactivar", {"motivo": "m"}, **org).status_code == 403
    cl = {"version": "1", "firmada_el": HOY.isoformat()}
    assert llamar("PUT", f"/{cuenta}/clausula-transmision", cl, **org).status_code == 403


def test_inactiva_desactivar_y_reactivar(llamar: Llamar, sesion_lucg: Session) -> None:
    cuenta = str(crear_cuenta(sesion_lucg, _nombre(), tipo="DIRECTO"))
    r = llamar("POST", f"/{cuenta}/desactivar", {"motivo": "Contrato terminado"})
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "INACTIVA"
    assert _auditoria(sesion_lucg, "CUENTA_DESACTIVADA", cuenta)[0][0] == "Contrato terminado"

    r = llamar("POST", f"/{cuenta}/desactivar", {"motivo": "otra vez"})
    assert r.status_code == 409 and r.json()["title"] == "CUENTA_YA_INACTIVA"

    r = llamar("POST", f"/{cuenta}/reactivar", {"motivo": "Retoma el servicio"})
    assert r.status_code == 200 and r.json()["estado"] == "ACTIVA"
    assert _auditoria(sesion_lucg, "CUENTA_REACTIVADA", cuenta)[0][0] == "Retoma el servicio"
    r = llamar("POST", f"/{cuenta}/reactivar", {"motivo": "otra vez"})
    assert r.status_code == 409 and r.json()["title"] == "CUENTA_YA_ACTIVA"


def test_inactiva_exige_motivo_y_existencia(llamar: Llamar, sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    assert llamar("POST", f"/{cuenta}/desactivar", {"motivo": "  "}).status_code == 422
    assert llamar("POST", f"/{cuenta}/desactivar", {}).status_code == 422
    assert llamar("POST", f"/{cuenta}/desactivar", {"motivo": "m", "x": 1}).status_code == 422
    assert llamar("POST", f"/{uuid.uuid4()}/desactivar", {"motivo": "m"}).status_code == 404
    assert llamar("POST", f"/{uuid.uuid4()}/reactivar", {"motivo": "m"}).status_code == 404


def test_inactiva_usuario_externo_403(
    api_lectura: TestClient, sesion_lucg: Session, cabeceras_lectura: Cabeceras, llamar: Llamar
) -> None:
    cuenta = crear_cuenta(sesion_lucg, _nombre(), tipo="DIRECTO")
    externo = cabeceras_lectura(roles=["consulta"], org_tipo="cuenta", org_id=cuenta)
    assert api_lectura.get("/api/v1/yo", headers=externo).status_code == 200
    assert llamar("POST", f"/{cuenta}/desactivar", {"motivo": "baja"}).status_code == 200
    assert api_lectura.get("/api/v1/yo", headers=externo).status_code == 403
    assert llamar("POST", f"/{cuenta}/reactivar", {"motivo": "vuelve"}).status_code == 200
    assert api_lectura.get("/api/v1/yo", headers=externo).status_code == 200


def test_clausula_aliado(llamar: Llamar, sesion_lucg: Session) -> None:
    aliado = str(crear_cuenta(sesion_lucg, _nombre("Aliado"), tipo="ALIADO"))
    assert llamar("GET", f"/{aliado}").json()["clausula_pendiente"] is True
    en_lista = {c["id"]: c for c in llamar("GET", tipo="ALIADO").json()}
    assert en_lista[aliado]["clausula_pendiente"] is True and en_lista[aliado]["clausula_transmision"] is None

    cuerpo = {"version": "1", "firmada_el": HOY.isoformat()}
    r = llamar("PUT", f"/{aliado}/clausula-transmision", cuerpo)
    assert r.status_code == 200, r.text
    assert r.json()["clausula_pendiente"] is False
    assert r.json()["clausula_transmision"] == {"version": "1", "firmada_el": HOY.isoformat()}
    assert len(_auditoria(sesion_lucg, "CLAUSULA_TRANSMISION_REGISTRADA", aliado)) == 1
    en_lista = {c["id"]: c for c in llamar("GET", tipo="ALIADO").json()}
    assert en_lista[aliado]["clausula_pendiente"] is False


# --- correos de notificación (fase 2.3, D-13) --------------------------------------------------------------


def test_correos_ficha_vacia_por_defecto(llamar: Llamar, sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg, _nombre("Correos"))
    r = llamar("GET", f"/{cuenta}")
    assert r.status_code == 200, r.text
    assert r.json()["correos_notificacion"] == []


def test_correos_normaliza_y_audita_sin_direcciones(llamar: Llamar, sesion_lucg: Session) -> None:
    cuenta = str(crear_cuenta(sesion_lucg, _nombre("Correos")))
    cuerpo = {"correos_notificacion": [" Ops@Ejemplo.test", "ops@ejemplo.test", "Jefe@Ejemplo.test"]}
    clave = uuid.uuid4().hex
    r = llamar("PATCH", f"/{cuenta}", cuerpo, clave=clave)
    assert r.status_code == 200, r.text
    assert r.json()["correos_notificacion"] == ["ops@ejemplo.test", "jefe@ejemplo.test"]
    assert llamar("GET", f"/{cuenta}").json()["correos_notificacion"] == [
        "ops@ejemplo.test",
        "jefe@ejemplo.test",
    ]

    ((_, texto),) = _auditoria(sesion_lucg, "CUENTA_ACTUALIZADA", cuenta)
    assert json.loads(texto) == {"correos_notificacion_cambiados": True}
    assert "ejemplo.test" not in texto.lower()
    assert "ejemplo.test" not in _respuesta_guardada(sesion_lucg, clave)

    # reenviar la misma clave no duplica la auditoría
    otra = llamar("PATCH", f"/{cuenta}", cuerpo, clave=clave)
    assert otra.status_code == 200 and otra.json() == r.json()
    assert len(_auditoria(sesion_lucg, "CUENTA_ACTUALIZADA", cuenta)) == 1

    # lo que no viene no se toca; una lista vacía los quita
    r = llamar("PATCH", f"/{cuenta}", {"nombre": _nombre("Otra")})
    assert r.json()["correos_notificacion"] == ["ops@ejemplo.test", "jefe@ejemplo.test"]
    r = llamar("PATCH", f"/{cuenta}", {"correos_notificacion": []})
    assert r.status_code == 200 and r.json()["correos_notificacion"] == []


@pytest.mark.parametrize(
    "valor",
    [
        "no-es-correo",
        "a@b",
        "ops@ejemplo.test\r\nBcc: x@y.test",
        "ops@ejemplo.test, otro@ejemplo.test",
        "Nombre <ops@ejemplo.test>",
    ],
)
def test_correos_invalidos_422_sin_el_valor(llamar: Llamar, sesion_lucg: Session, valor: str) -> None:
    cuenta = crear_cuenta(sesion_lucg, _nombre("Correos"))
    r = llamar("PATCH", f"/{cuenta}", {"correos_notificacion": ["bien@ejemplo.test", valor]})
    assert r.status_code == 422, r.text
    assert valor not in r.text and "bien@ejemplo.test" not in r.text


def test_correos_maximo_diez(llamar: Llamar, sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg, _nombre("Correos"))
    once = [f"c{i}@ejemplo.test" for i in range(11)]
    assert llamar("PATCH", f"/{cuenta}", {"correos_notificacion": once}).status_code == 422
    assert llamar("PATCH", f"/{cuenta}", {"correos_notificacion": once[:10]}).status_code == 200
    assert llamar("PATCH", f"/{cuenta}", {"correos_notificacion": None}).status_code == 422


@pytest.mark.parametrize("rol", ["bodega", "repartidor", "operador", "consulta"])
def test_correos_403_sin_permiso(llamar: Llamar, sesion_lucg: Session, rol: str) -> None:
    cuenta = crear_cuenta(sesion_lucg, _nombre("Correos"))
    cuerpo = {"correos_notificacion": ["ops@ejemplo.test"]}
    assert llamar("PATCH", f"/{cuenta}", cuerpo, roles=[rol]).status_code == 403
    assert llamar("GET", f"/{cuenta}").json()["correos_notificacion"] == []


def test_clausula_solo_aliado_y_validacion(llamar: Llamar, sesion_lucg: Session) -> None:
    cuerpo = {"version": "1", "firmada_el": HOY.isoformat()}
    for tipo in ("DIRECTO", "OCASIONAL", "TIENDA"):
        cuenta = crear_cuenta(sesion_lucg, _nombre(), tipo=tipo)
        r = llamar("PUT", f"/{cuenta}/clausula-transmision", cuerpo)
        assert r.status_code == 422 and r.json()["title"] == "CLAUSULA_SOLO_ALIADO"
    directo = llamar("GET", tipo="DIRECTO").json()
    assert all(c["clausula_pendiente"] is False for c in directo)
    aliado = crear_cuenta(sesion_lucg, _nombre("Aliado"))
    mala = {"version": "", "firmada_el": "x"}
    assert llamar("PUT", f"/{aliado}/clausula-transmision", mala).status_code == 422
    assert llamar("PUT", f"/{uuid.uuid4()}/clausula-transmision", cuerpo).status_code == 404
