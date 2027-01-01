"""El precio no se escapa (D-16 de 5.1; T-5.1-39): se busca en el texto crudo de cada respuesta.

Un envío con un precio reconocible y otro de la misma cuenta sin tarifa (aceptado antes de la primera), los
dos con un peso reconocible. Bodega, repartidor y los tres roles de la cuenta piden todo lo que habla de un
envío, y ninguno recibe el total, la marca «sin tarifa», el id de la tarifa ni un recálculo; la cuenta tampoco
recibe el peso ni el servicio. El control positivo es el coordinador, que sí ve el total. Montos ficticios.

No hay seguimiento público todavía (llega con su fase): no hay ruta que probar.
"""

import uuid
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.estados import EstadoOperativo
from app.modules.liquidacion.calculo import periodo_de
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.reportes.correo_diario import mensaje_diario
from app.modules.reportes.diario import emitir
from app.modules.reportes.exportacion_diario import exportar_diario
from tests.dispositivos.conftest import actores, cabeceras_telefono, telefono_registrado
from tests.entregas.conftest import asignar
from tests.envios.conftest import Actores
from tests.fabricas import apartar_tarifa_general, crear_tarifa_cuenta
from tests.fabricas_bodega import EnvioBultos, crear_envio_bultos, zona_de_municipio
from tests.hojas_ruta.ayudas_ruta import guia
from tests.recepcion.conftest import fila_csv, importar_relacion
from tests.reportes.conftest import TRAMOS_ENCENDIDO, _crear_cuenta_con_reporte, ahora_de
from tests.sync.conftest import contexto_coordinador, hoja_a, operacion
from tests.vehiculos.conftest import api, cabeceras, sesion_lucg, sesiones_por_rol, vehiculo_a, vehiculo_b

__all__ = [
    "actores",
    "api",
    "cabeceras",
    "cabeceras_telefono",
    "hoja_a",
    "operacion",
    "sesion_lucg",
    "sesiones_por_rol",
    "telefono_registrado",
    "vehiculo_a",
    "vehiculo_b",
]

Cabeceras = Callable[..., dict[str, str]]

BASE = 7_654_321
#: El mismo total con los 2 kg de más que resultan de corregir el peso a 7 kg.
CON_PESO_CORREGIDO = BASE + 2 * 500
VALORES = {"base": BASE, "kilos_incluidos": 5, "kilo_adicional": 500, "devolucion": BASE}
PESO = "3.217"

DE_LA_CUENTA = ("administrador", "operador", "consulta")
SIN_PRECIO = ("bodega", "repartidor", *DE_LA_CUENTA)

_PRECIO = (
    str(BASE),
    f"{BASE:,}".replace(",", "."),
    str(CON_PESO_CORREGIDO),
    f"{CON_PESO_CORREGIDO:,}".replace(",", "."),
    "SIN_TARIFA",
    "sin_tarifa",
    "Sin tarifa",
    "ANTERIOR_A_LA_TARIFA",
    "tarifa_id",
    "recalculad",
)
#: Con comillas: «3.217» suelto puede salir en los microsegundos de una hora.
_PESO_Y_SERVICIO = (f'"{PESO}"', "ULTIMA_MILLA", "Última milla")


@dataclass
class Mundo:
    cuenta: uuid.UUID
    tarifa: uuid.UUID
    #: Con precio y asignado a la hoja de hoy del repartidor A.
    asignado: EnvioBultos
    #: Con precio, en bodega.
    recibido: EnvioBultos
    #: Aceptado antes de la primera tarifa.
    sin_tarifa: EnvioBultos
    hoja: uuid.UUID
    relacion: uuid.UUID
    reporte: uuid.UUID
    zona: uuid.UUID

    @property
    def envios(self) -> tuple[EnvioBultos, ...]:
        return (self.asignado, self.recibido, self.sin_tarifa)


@pytest.fixture
def mundo(
    sesion_lucg: Session,
    operacion: Actores,
    hoja_a: uuid.UUID,
    storage_falso: Any,
) -> Mundo:
    s = sesion_lucg
    apartar_tarifa_general(s)
    cuenta = _crear_cuenta_con_reporte(s, TRAMOS_ENCENDIDO)
    contexto_coordinador(s)

    def _envio(n: int, estado: EstadoOperativo) -> EnvioBultos:
        datos = {"peso_kg": Decimal(PESO)}
        return crear_envio_bultos(s, cuenta, n=n, estado=estado, actores=operacion, datos=datos)

    sin_tarifa = _envio(1, EstadoOperativo.RECIBIDO_BODEGA)
    tarifa = crear_tarifa_cuenta(s, cuenta, hoy_bogota(), VALORES)
    asignado = _envio(2, EstadoOperativo.DISPONIBLE_ASIGNACION)
    recibido = _envio(1, EstadoOperativo.RECIBIDO_BODEGA)
    asignar(s, operacion, hoja_a, asignado.envio_id, asignado.bultos)
    contexto_coordinador(s)
    relacion = importar_relacion(s, operacion["coordinador"], cuenta, fila_csv("A1"))
    emision = emitir(s, cuenta, hoy_bogota(), ahora=ahora_de(hoy_bogota()))
    assert emision is not None
    s.commit()
    return Mundo(
        cuenta=cuenta,
        tarifa=tarifa,
        asignado=asignado,
        recibido=recibido,
        sin_tarifa=sin_tarifa,
        hoja=hoja_a,
        relacion=relacion.id,
        reporte=emision.reporte_id,
        zona=zona_de_municipio(s),
    )


@pytest.fixture
def de(
    cabeceras: Cabeceras,
    cabeceras_lectura: Cabeceras,
    mundo: Mundo,
) -> Cabeceras:
    """Cabeceras del rol con una Idempotency-Key nueva; los de la cuenta, de la cuenta del mundo."""

    def _de(rol: str) -> dict[str, str]:
        if rol not in DE_LA_CUENTA:
            return cabeceras(rol)
        h = cabeceras_lectura([rol], org_tipo="cuenta", org_id=mundo.cuenta)
        return {**h, "Idempotency-Key": str(uuid.uuid4())}

    return _de


def _sin_precio(r: httpx.Response, rol: str, m: Mundo) -> None:
    prohibido = (*_PRECIO, str(m.tarifa), *(_PESO_Y_SERVICIO if rol in DE_LA_CUENTA else ()))
    hallados = [p for p in prohibido if p in r.text]
    assert not hallados, f"{rol} {r.request.method} {r.request.url.path}: {hallados}\n{r.text[:1500]}"


# --- control positivo ----------------------------------------------------------------------------------


def test_el_coordinador_si_ve_el_precio(api: TestClient, de: Cabeceras, mundo: Mundo) -> None:
    """Sin esto, lo de abajo pasaría aunque el envío no tuviera precio."""
    con = api.get(f"/api/v1/envios/{mundo.asignado.envio_id}", headers=de("coordinador"))
    sin = api.get(f"/api/v1/envios/{mundo.sin_tarifa.envio_id}", headers=de("coordinador"))

    assert (con.json()["precio"]["total"], con.json()["precio"]["tarifa"]["id"]) == (BASE, str(mundo.tarifa))
    assert sin.json()["precio"]["situacion"] == "SIN_TARIFA"
    assert f'"{PESO}"' in con.text and "Última milla" in con.text


# --- lo que se lee ---------------------------------------------------------------------------------------

#: Lo que cada rol sí abre: si alguna dejara de responder 200, su búsqueda no probaría nada.
_DETALLE = {"/api/v1/envios/{envio_id}", "/api/v1/envios/{envio_id}/custodia", "/api/v1/envios/resolver"}
_LEE = {
    "bodega": _DETALLE
    | {
        "/api/v1/hojas-ruta/{hoja_id}",
        "/api/v1/hojas-ruta/{hoja_id}/cierre",
        "/api/v1/relaciones/{relacion_id}",
        "/api/v1/relaciones/{relacion_id}/recepcion",
        "/api/v1/bodega/envios/{envio_id}/zona",
    },
    "repartidor": _DETALLE | {"/api/v1/hojas-ruta/mia", "/api/v1/hojas-ruta/mia/descarga"},
    **dict.fromkeys(DE_LA_CUENTA, _DETALLE),
}


@pytest.mark.parametrize("rol", SIN_PRECIO)
def test_ninguna_lectura_de_la_api_lleva_el_precio(
    api: TestClient,
    de: Cabeceras,
    mundo: Mundo,
    telefono_registrado: Callable[[str], dict[str, str]],
    sesion_lucg: Session,
    rol: str,
) -> None:
    """Todas las rutas GET de la API, también las que vengan después, con los ids sembrados."""
    from app.main import app

    if rol == "repartidor":
        telefono_registrado(rol)
    contexto_coordinador(sesion_lucg)
    guias = {e.envio_id: guia(sesion_lucg, e.envio_id) for e in mundo.envios}
    ids = {
        "hoja_id": mundo.hoja,
        "relacion_id": mundo.relacion,
        "cuenta_id": mundo.cuenta,
        "tarifa_id": mundo.tarifa,
        "reporte_id": mundo.reporte,
        "periodo": periodo_de(hoy_bogota()),
    }
    h = de(rol)
    respondieron: set[str] = set()
    for plantilla, operaciones in app.openapi()["paths"].items():
        if "get" not in operaciones:
            continue
        for envio in mundo.envios if "{envio_id}" in plantilla or "resolver" in plantilla else (None,):
            valores = {**ids, **({"envio_id": envio.envio_id} if envio else {})}
            url = plantilla.format_map(defaultdict(lambda: uuid.UUID(int=1), valores))
            consulta: dict[str, str] = {"cuenta_id": str(mundo.cuenta)}
            if envio:
                consulta["ref"] = guias[envio.envio_id]

            r = api.get(url, params=consulta, headers=h)

            assert r.status_code < 500, f"{url}: {r.text}"
            _sin_precio(r, rol, mundo)
            if r.status_code == 200:
                respondieron.add(plantilla)
    assert _LEE[rol] <= respondieron, _LEE[rol] - respondieron


# --- lo que se escribe -----------------------------------------------------------------------------------

Pedir = Callable[[TestClient, Mundo, Cabeceras, str], httpx.Response]


def _leer_para_clasificar(envio: str) -> Pedir:
    def _pedir(api: TestClient, m: Mundo, de: Cabeceras, rol: str) -> httpx.Response:
        codigo = getattr(m, envio).codigos[0]
        cuerpo = {"codigo": codigo, "hora_dispositivo": _ahora()}
        r: httpx.Response = api.post("/api/v1/bodega/clasificacion/lecturas", json=cuerpo, headers=de(rol))
        return r

    return _pedir


def _clasificar(envio: str) -> Pedir:
    def _pedir(api: TestClient, m: Mundo, de: Cabeceras, rol: str) -> httpx.Response:
        cuerpo = {
            "bulto_id": str(getattr(m, envio).bultos[0]),
            "zona_id": str(m.zona),
            "hora_dispositivo": _ahora(),
        }
        r: httpx.Response = api.post("/api/v1/bodega/clasificaciones", json=cuerpo, headers=de(rol))
        return r

    return _pedir


def _corregir_peso(envio: str) -> Pedir:
    def _pedir(api: TestClient, m: Mundo, de: Cabeceras, rol: str) -> httpx.Response:
        cuerpo = {"envio_id": str(getattr(m, envio).envio_id), "peso": "7"}
        r: httpx.Response = api.post("/api/v1/bodega/pesos", json=cuerpo, headers=de(rol))
        return r

    return _pedir


def _sobrante(api: TestClient, m: Mundo, de: Cabeceras, rol: str) -> httpx.Response:
    """El sobrante lo anota bodega; `rol` intenta crear su envío."""
    url = f"/api/v1/relaciones/{m.relacion}/sobrantes"
    anotado = api.post(url, json={"codigo": "AJENO-PRECIO"}, headers=de("bodega"))
    assert anotado.status_code == 201, anotado.text
    r: httpx.Response = api.post(f"{url}/{anotado.json()['id']}/envio", json=_datos(), headers=de(rol))
    return r


def _captura(api: TestClient, m: Mundo, de: Cabeceras, rol: str) -> httpx.Response:
    cuerpo = {"cuenta_id": str(m.cuenta), "caja_aqui": True, **_datos()}
    r: httpx.Response = api.post("/api/v1/capturas", json=cuerpo, headers=de(rol))
    return r


def _lectura_de_ruta(api: TestClient, m: Mundo, de: Cabeceras, rol: str) -> httpx.Response:
    cuerpo = {"codigo": m.asignado.codigos[0], "hora_dispositivo": _ahora()}
    r: httpx.Response = api.post(f"/api/v1/hojas-ruta/{m.hoja}/lecturas", json=cuerpo, headers=de(rol))
    return r


def _ahora() -> str:
    return f"{hoy_bogota().isoformat()}T08:00:00-05:00"


def _datos() -> dict[str, Any]:
    return {
        "bultos": 1,
        "destinatario": "Destinatario Prueba",
        "telefono": "3000000000",
        "direccion": "Calle 1",
        "municipio": "Apartadó",
        "peso": PESO.replace(".", ","),  # con punto y tres cifras sería ambiguo
        "hora_dispositivo": _ahora(),
    }


#: caso → (petición, roles sin precio a los que les responde; a los demás, 403)
_ESCRITURAS: dict[str, tuple[Pedir, tuple[str, ...]]] = {
    "leer-para-clasificar": (_leer_para_clasificar("recibido"), ("bodega",)),
    "leer-para-clasificar-sin-tarifa": (_leer_para_clasificar("sin_tarifa"), ("bodega",)),
    "clasificar": (_clasificar("recibido"), ("bodega",)),
    "clasificar-sin-tarifa": (_clasificar("sin_tarifa"), ("bodega",)),
    "corregir-peso": (_corregir_peso("recibido"), ("bodega",)),
    "corregir-peso-sin-tarifa": (_corregir_peso("sin_tarifa"), ("bodega",)),
    "sobrante": (_sobrante, ("bodega",)),
    "captura": (_captura, ()),
    "lectura-de-ruta": (_lectura_de_ruta, ("bodega",)),
}


@pytest.mark.parametrize(
    ("caso", "rol"), [(c, rol) for c, (_, pueden) in _ESCRITURAS.items() for rol in pueden]
)
def test_ninguna_escritura_responde_con_el_precio(
    api: TestClient, de: Cabeceras, mundo: Mundo, caso: str, rol: str
) -> None:
    r = _ESCRITURAS[caso][0](api, mundo, de, rol)

    assert r.status_code in (200, 201), r.text
    _sin_precio(r, rol, mundo)


@pytest.mark.parametrize("rol", SIN_PRECIO)
def test_la_escritura_que_no_le_toca_es_403_sin_precio(
    api: TestClient, de: Cabeceras, mundo: Mundo, rol: str
) -> None:
    for caso, (pedir, pueden) in _ESCRITURAS.items():
        if rol in pueden:
            continue
        r = pedir(api, mundo, de, rol)

        assert r.status_code == 403, f"{caso}: {r.text}"
        _sin_precio(r, rol, mundo)


def test_corregir_el_peso_si_cambia_el_precio(api: TestClient, de: Cabeceras, mundo: Mundo) -> None:
    """El de bodega no lo ve, pero el precio sí cambió: el caso de arriba tiene algo que esconder."""
    r = _corregir_peso("recibido")(api, mundo, de, "coordinador")

    assert r.json()["precio"]["nuevo"] == CON_PESO_CORREGIDO, r.text


# --- reporte diario: le llega a la cuenta por correo (ADR-036) -----------------------------------------


def test_el_reporte_diario_de_la_cuenta_no_lleva_precios(
    sesion_lucg: Session,
    mundo: Mundo,
) -> None:
    contexto_coordinador(sesion_lucg)
    contenido = sesion_lucg.execute(
        text("select contenido from app.reportes_diarios where id = :r"), {"r": mundo.reporte}
    ).scalar_one()
    excel = exportar_diario(contenido)
    correo = mensaje_diario(contenido, ["reporte-diario@example.com"], excel)
    libro = load_workbook(BytesIO(excel))
    celdas = " ".join(
        str(c) for hoja in libro for fila in hoja.iter_rows(values_only=True) for c in fila if c is not None
    )

    assert guia(sesion_lucg, mundo.recibido.envio_id) in celdas  # el reporte sí habla del envío
    for salida in (str(contenido), celdas, repr(correo)):
        assert not [p for p in (*_PRECIO, "Precio", "precio") if p in salida]


# --- las tarifas -----------------------------------------------------------------------------------------


def _rutas_de_tarifas() -> list[tuple[str, str]]:
    from app.main import app

    return sorted(
        (metodo.upper(), ruta)
        for ruta, operaciones in app.openapi()["paths"].items()
        if ruta.startswith(("/api/v1/tarifas", "/api/v1/cuentas/{cuenta_id}/tarifas"))
        for metodo in operaciones
    )


@pytest.mark.parametrize("rol", SIN_PRECIO)
def test_toda_ruta_de_tarifas_es_403(api: TestClient, de: Cabeceras, mundo: Mundo, rol: str) -> None:
    rutas = _rutas_de_tarifas()
    assert len(rutas) >= 13
    h = de(rol)
    for metodo, ruta in rutas:
        url = ruta.format(cuenta_id=mundo.cuenta, tarifa_id=mundo.tarifa)

        r = api.request(metodo, url, params={"cuenta_id": str(mundo.cuenta)}, json={}, headers=h)

        assert r.status_code == 403, f"{metodo} {ruta}: {r.status_code} {r.text}"
        _sin_precio(r, rol, mundo)
