"""Quién puede qué por ruta (D-04, T-2.1-18): la matriz de permisos gobierna TODA ruta de la API.

Tres pruebas:
- `test_permisos_de_hoy_no_cambian`: tabla explícita de lo que cada rol podía antes de 2.1 (`requiere_rol`).
- `test_toda_ruta_declara_permiso`: ninguna ruta, actual o futura, queda sin permiso en sus dependencias.
- `test_matriz_por_ruta_generica`: cada rol recibe 403 o pasa según la matriz, para todas las rutas.
"""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.dependencies.models import Dependant
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient

from app.core.auth import PermisoRequerido
from app.core.permisos import EXTERNOS, INTERNOS, PERMISOS, ambito_requerido

Cabeceras = Callable[..., dict[str, str]]

TODOS_LOS_ROLES = [
    "superadministrador",
    "coordinador",
    "bodega",
    "repartidor",
    "administrador",
    "operador",
    "consulta",
]
_ID = "00000000-0000-4000-8000-000000000001"
_PREFIJO = "/api/v1"

# Rutas bajo /api/v1 que no exigen permiso, con su justificación.
_SIN_PERMISO: dict[tuple[str, str], str] = {
    ("GET", "/api/v1/health"): "comprobación de vida: sin autenticación",
    ("GET", "/api/v1/yo"): "identidad propia: cualquier usuario activo ve sus propios permisos",
}

# (método, plantilla de ruta) -> justificación: rutas donde un rol con permiso recibe 403 por los datos
# (p. ej. el cuenta_id ficticio no es su cuenta). Se acepta 403 para los roles con permiso; a los demás se les
# sigue exigiendo 403. La amplía el plan que agregue una ruta así.
_USUARIOS_CUENTA = f"{_PREFIJO}/cuentas/{{cuenta_id}}/usuarios"
_ADMIN_EXTERNO = "administrador externo con permiso: 403 si el cuenta_id de la ruta no es su cuenta (D-14)"
_403_POR_DATOS: dict[tuple[str, str], str] = {
    ("GET", _USUARIOS_CUENTA): _ADMIN_EXTERNO,
    ("POST", _USUARIOS_CUENTA): _ADMIN_EXTERNO,
    ("POST", f"{_USUARIOS_CUENTA}/{{usuario_id}}/desactivar"): _ADMIN_EXTERNO,
    ("POST", f"{_USUARIOS_CUENTA}/{{usuario_id}}/reactivar"): _ADMIN_EXTERNO,
}
# Fase 3.2 (D-01, D-02; plan 07): las rutas del repartidor exigen además el teléfono activo de la sesión; esta
# prueba genérica no registra teléfonos, así que quien tiene `hojas_ruta.mia` recibe 403
# DISPOSITIVO_NO_REGISTRADO. El paso con teléfono se prueba en tests/dispositivos/test_dependencia.py.
_TELEFONO = "repartidor con permiso: 403 DISPOSITIVO_NO_REGISTRADO sin teléfono activo (D-01)"
_403_POR_DATOS.update(
    {
        ("GET", f"{_PREFIJO}/hojas-ruta/mia"): _TELEFONO,
        ("GET", f"{_PREFIJO}/hojas-ruta/mia/descarga"): _TELEFONO,
        ("POST", f"{_PREFIJO}/hojas-ruta/mia/recepciones"): _TELEFONO,
        ("POST", f"{_PREFIJO}/hojas-ruta/mia/transferencias"): _TELEFONO,
        # Plan 08 (D-02, D-13): la cola también exige el teléfono registrado de la sesión (el revocado pasa).
        ("POST", f"{_PREFIJO}/sync/eventos"): _TELEFONO,
        # Fase 3.3 (D-20): la subida de evidencias, como la cola, exige el teléfono registrado de la sesión.
        ("POST", f"{_PREFIJO}/evidencias/{{evidencia_id}}"): _TELEFONO,
    }
)

# Qué roles pasaban cada ruta antes de 2.1 (requiere_rol: lucg y coordinador o superadministrador, salvo
# diagnóstico solo superadministrador y envíos cualquiera). Las rutas de la prueba de campo de 0.3 salieron
# con su módulo en 3.2 (D-21).
_COORDINADOR = {"superadministrador", "coordinador"}
_SOLO_SUPER = {"superadministrador"}
_TODOS = set(TODOS_LOS_ROLES)
_LIQ = f"{_PREFIJO}/liquidacion/periodos"
_RUTAS_ANTES_DE_2_1: list[tuple[str, str, set[str]]] = [
    ("POST", f"{_PREFIJO}/diagnostico/ping", _SOLO_SUPER),
    ("GET", f"{_PREFIJO}/diagnostico/jobs/{{job_id}}", _SOLO_SUPER),
    ("POST", f"{_PREFIJO}/diagnostico/error", _SOLO_SUPER),
    ("GET", f"{_PREFIJO}/envios/resolver", _TODOS),
    ("GET", f"{_PREFIJO}/envios/{{envio_id}}", _TODOS),
    ("GET", f"{_PREFIJO}/cuentas", _COORDINADOR),
    ("GET", f"{_PREFIJO}/catalogos/municipios", _COORDINADOR),
    ("POST", f"{_PREFIJO}/importaciones/imile", _COORDINADOR),
    ("GET", f"{_PREFIJO}/importaciones", _COORDINADOR),
    ("GET", f"{_PREFIJO}/importaciones/{{importacion_id}}", _COORDINADOR),
    ("GET", f"{_PREFIJO}/seguimiento/resumen", _COORDINADOR),
    ("GET", f"{_PREFIJO}/seguimiento/pendientes", _COORDINADOR),
    ("GET", f"{_PREFIJO}/seguimiento/vencimientos.xlsx", _COORDINADOR),
    ("GET", f"{_PREFIJO}/seguimiento/vencimientos", _COORDINADOR),
    ("GET", f"{_PREFIJO}/calidad/hallazgos", _COORDINADOR),
    ("GET", f"{_PREFIJO}/cierres/imile/{{periodo}}/verificacion", _COORDINADOR),
    ("GET", f"{_PREFIJO}/cierres/imile/{{periodo}}/reporte.xlsx", _COORDINADOR),
    ("GET", f"{_PREFIJO}/cierres/imile/{{periodo}}", _COORDINADOR),
    ("POST", f"{_PREFIJO}/cierres/imile/{{periodo}}/cerrar", _COORDINADOR),
    ("GET", f"{_PREFIJO}/equivalencias", _COORDINADOR),
    ("POST", f"{_PREFIJO}/equivalencias/{{equivalencia_id}}/confirmar", _COORDINADOR),
    ("POST", f"{_PREFIJO}/equivalencias/{{equivalencia_id}}/no-liquidable", _COORDINADOR),
    ("POST", f"{_PREFIJO}/equivalencias/{{equivalencia_id}}/reasignar", _COORDINADOR),
    ("GET", f"{_PREFIJO}/repartidores", _COORDINADOR),
    ("POST", f"{_PREFIJO}/repartidores", _COORDINADOR),
    ("PATCH", f"{_PREFIJO}/repartidores/{{repartidor_id}}", _COORDINADOR),
    ("GET", f"{_PREFIJO}/repartidores/{{repartidor_id}}/tarifas", _COORDINADOR),
    ("POST", f"{_PREFIJO}/repartidores/{{repartidor_id}}/tarifas", _COORDINADOR),
    ("PATCH", f"{_PREFIJO}/repartidores/{{repartidor_id}}/tarifas/{{tarifa_id}}", _COORDINADOR),
    ("GET", _LIQ, _COORDINADOR),
    ("GET", f"{_LIQ}/{{periodo}}/resumen", _COORDINADOR),
    ("GET", f"{_LIQ}/{{periodo}}/cargos", _COORDINADOR),
    ("GET", f"{_LIQ}/{{periodo}}/exportable.xlsx", _COORDINADOR),
    ("GET", f"{_LIQ}/{{periodo}}/exportable.csv", _COORDINADOR),
    ("POST", f"{_LIQ}/{{periodo}}/cerrar", _COORDINADOR),
]


# Superficie exacta de vehículos y hojas de ruta (fase 3.1, D-04, D-13): sin rechazo ni asignación por lista,
# masiva o por zona. Una ruta nueva bajo estos prefijos hace fallar la prueba hasta agregarla a propósito.
_VEH = f"{_PREFIJO}/vehiculos"
_HOJAS = f"{_PREFIJO}/hojas-ruta"
_HOJA = f"{_HOJAS}/{{hoja_id}}"
RUTAS_FASE_3_1: set[tuple[str, str]] = {
    ("GET", _VEH),
    ("POST", _VEH),
    ("GET", f"{_VEH}/catalogos"),
    ("GET", f"{_VEH}/relacion.xlsx"),
    ("GET", f"{_VEH}/{{vehiculo_id}}"),
    ("PATCH", f"{_VEH}/{{vehiculo_id}}"),
    ("GET", _HOJAS),
    ("POST", _HOJAS),
    ("GET", _HOJA),
    ("PATCH", f"{_HOJA}/vehiculo"),
    ("POST", f"{_HOJA}/salida"),
    ("POST", f"{_HOJA}/lecturas"),
    ("POST", f"{_HOJA}/asignaciones"),
    ("POST", f"{_HOJA}/desasignaciones"),
    ("POST", f"{_HOJA}/movimientos"),
    ("GET", f"{_HOJA}/cierre"),  # fase 3.4 (D-11): resumen del cierre de ruta
    ("POST", f"{_HOJA}/retornos"),  # fase 3.4 (D-09, D-16): escaneo de retorno de bodega
    ("POST", f"{_HOJA}/faltantes"),  # fase 3.4 (D-11): el coordinador confirma el FALTANTE
    ("POST", f"{_HOJA}/regreso"),  # fase 3.4 (D-12, R34): regreso del vehículo, la hoja CERRADA
    ("POST", f"{_HOJA}/legalizaciones"),  # fase 3.4 (D-13): legalización del recaudo por envío
    ("GET", f"{_HOJAS}/mia"),
    ("GET", f"{_HOJAS}/mia/descarga"),  # fase 3.2 (D-07): ruta descargada al teléfono
    ("POST", f"{_HOJAS}/mia/recepciones"),
    ("POST", f"{_HOJAS}/mia/transferencias"),
}
_PREFIJOS_FASE_3_1 = (_VEH, _HOJAS)
_PROHIBIDO_FASE_3_1 = ("rechaz", "masiv", "lote", "zona")

# Teléfonos del repartidor (fase 3.2, plan 06): ruta → permiso exacto. Ninguna da 403 por datos a un rol con
# permiso: sin `session_id` en el token, `/dispositivos/mio` responde NO_REGISTRADO (200) y las escrituras sin
# Idempotency-Key responden 400; la revocación bajo /repartidores no hereda la dependencia de liquidación.
_DISP = f"{_PREFIJO}/dispositivos"
RUTAS_DISPOSITIVOS: dict[tuple[str, str], str] = {
    ("POST", _DISP): "dispositivos.registrar",
    ("GET", f"{_DISP}/mio"): "dispositivos.registrar",
    ("GET", f"{_DISP}/telefonos"): "repartidores.telefono_ver",
    ("POST", f"{_PREFIJO}/repartidores/{{repartidor_id}}/telefono/revocar"): "repartidores.telefono_revocar",
}


def _ruta_concreta(plantilla: str) -> str:
    """Rellena los parámetros de ruta con valores ficticios válidos."""
    url = plantilla
    while "{" in url:
        ini = url.index("{")
        fin = url.index("}", ini)
        nombre = url[ini + 1 : fin]
        if nombre == "periodo":
            valor = "2026-10"
        elif nombre == "job_id":
            valor = "1"
        else:
            valor = _ID
        url = url[:ini] + valor + url[fin + 1 :]
    return url


def _dependencias(d: Dependant) -> Iterator[Dependant]:
    yield d
    for hija in d.dependencies:
        yield from _dependencias(hija)


def _rutas_de_la_api() -> list[tuple[str, str, list[frozenset[str]]]]:
    """(método, plantilla, [permisos declarados por cada dependencia requiere_permiso del árbol])."""
    from app.main import app

    rutas = []
    for rc in iter_route_contexts(app.routes):
        if not (rc.path or "").startswith(_PREFIJO):
            continue
        dependant = getattr(rc, "dependant", None)
        declarados = []
        if dependant is not None:
            declarados = [
                d.call.permisos for d in _dependencias(dependant) if isinstance(d.call, PermisoRequerido)
            ]
        for metodo in sorted((rc.methods or set()) - {"HEAD", "OPTIONS"}):
            rutas.append((metodo, rc.path or "", declarados))
    return rutas


def _ambito(rol: str) -> str:
    return "lucg" if rol in INTERNOS else "cuenta"


def _pasa(rol: str, declarados: list[frozenset[str]]) -> bool:
    """Según la matriz: cada dependencia exige al menos uno de sus permisos, con ámbito válido (y entre
    dependencias, todas)."""
    return all(
        any(
            rol in PERMISOS[permiso] and ambito_requerido(permiso) in (None, _ambito(rol))
            for permiso in permisos
        )
        for permisos in declarados
    )


def _llamar(api: TestClient, metodo: str, plantilla: str, cabeceras: dict[str, str]) -> int:
    cuerpo: dict[str, Any] | None = {} if metodo in {"POST", "PATCH", "PUT"} else None
    try:
        respuesta = api.request(metodo, _ruta_concreta(plantilla), json=cuerpo, headers=cabeceras)
        return int(respuesta.status_code)
    except Exception:  # una ruta permitida puede fallar por dentro (p. ej. /diagnostico/error)
        return 500


def _cabeceras(cabeceras_lectura: Cabeceras, rol: str) -> dict[str, str]:
    return cabeceras_lectura(roles=[rol], org_tipo=_ambito(rol))


def test_roles_de_la_prueba_son_los_del_catalogo() -> None:
    assert set(TODOS_LOS_ROLES) == INTERNOS | EXTERNOS


@pytest.mark.parametrize(("metodo", "plantilla", "pasaban"), _RUTAS_ANTES_DE_2_1)
def test_permisos_de_hoy_no_cambian(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    metodo: str,
    plantilla: str,
    pasaban: set[str],
) -> None:
    assert _llamar(api_lectura, metodo, plantilla, {}) == 401
    for rol in TODOS_LOS_ROLES:
        estado = _llamar(api_lectura, metodo, plantilla, _cabeceras(cabeceras_lectura, rol))
        if rol in pasaban:
            assert estado not in (401, 403), f"{rol} perdió acceso a {metodo} {plantilla}"
        else:
            assert estado == 403, f"{rol} ganó acceso a {metodo} {plantilla} ({estado})"


def test_la_tabla_de_hoy_cubre_las_rutas_existentes_antes_de_2_1() -> None:
    """Toda ruta de la tabla existe en la API (la tabla no se desfasa si se renombra una ruta)."""
    existentes = {(m, p) for m, p, _ in _rutas_de_la_api()}
    assert {(m, p) for m, p, _ in _RUTAS_ANTES_DE_2_1} <= existentes


def test_prueba_campo_retirada(client: TestClient) -> None:
    """D-21 (T-3.2-64): el módulo desechable de 0.3 no se expone en ningún ambiente ni en el OpenAPI."""
    assert client.get(f"{_PREFIJO}/prueba-campo/ruta").status_code == 404
    assert client.post(f"{_PREFIJO}/prueba-campo/eventos", json={}).status_code == 404
    assert "prueba-campo" not in client.get("/openapi.json").text
    assert not any("prueba-campo" in p for _, p, _ in _rutas_de_la_api())


def test_toda_ruta_declara_permiso() -> None:
    rutas = _rutas_de_la_api()
    assert rutas, "no se encontró ninguna ruta bajo /api/v1"
    for metodo, plantilla, declarados in rutas:
        if (metodo, plantilla) in _SIN_PERMISO:
            assert not declarados, f"{metodo} {plantilla} ya declara permiso: quitarla de _SIN_PERMISO"
            continue
        assert declarados, f"{metodo} {plantilla} no declara requiere_permiso"
        assert all(permisos for permisos in declarados)


def _es_de_la_fase_3_1(plantilla: str) -> bool:
    return any(plantilla == p or plantilla.startswith(f"{p}/") for p in _PREFIJOS_FASE_3_1)


def test_superficie_de_rutas_y_vehiculos() -> None:
    """D-04, D-13: las rutas de vehículos y hojas son exactamente las de los planes 08..11."""
    existentes = {(m, p) for m, p, _ in _rutas_de_la_api() if _es_de_la_fase_3_1(p)}
    assert existentes == RUTAS_FASE_3_1


def test_sin_rechazo_ni_asignacion_masiva() -> None:
    """D-04 (sin rechazo) y D-13 (sin asignación por lista, masiva ni por zona), en path y operation_id."""
    from app.main import app

    rutas = app.openapi()["paths"]
    revisadas = 0
    for path, operaciones in rutas.items():
        if not _es_de_la_fase_3_1(path):
            continue
        for operacion in operaciones.values():
            revisadas += 1
            texto = f"{path} {operacion.get('operationId', '')}".lower()
            assert not any(p in texto for p in _PROHIBIDO_FASE_3_1), texto
    assert revisadas == len(RUTAS_FASE_3_1)


def test_rutas_de_dispositivos_y_su_permiso() -> None:
    """D-01, D-02 (T-3.2-25): superficie exacta de teléfonos; un permiso por ruta, no el de liquidación."""
    rutas = {
        (m, p): declarados
        for m, p, declarados in _rutas_de_la_api()
        if p.startswith(_DISP) or p.endswith("/telefono/revocar")
    }
    assert set(rutas) == set(RUTAS_DISPOSITIVOS)
    for ruta, declarados in rutas.items():
        assert declarados == [frozenset({RUTAS_DISPOSITIVOS[ruta]})], ruta


def test_ruta_de_sync_y_su_permiso() -> None:
    """D-13 (ADR-030 §3): una sola ruta de sincronización, con el permiso `sync.eventos` y solo interno."""
    rutas = {
        (m, p): declarados for m, p, declarados in _rutas_de_la_api() if p.startswith(f"{_PREFIJO}/sync")
    }
    assert rutas == {("POST", f"{_PREFIJO}/sync/eventos"): [frozenset({"sync.eventos"})]}
    assert PERMISOS["sync.eventos"] == frozenset({"superadministrador", "repartidor"})
    assert ambito_requerido("sync.eventos") == "lucg"


def test_las_rutas_sin_permiso_existen() -> None:
    existentes = {(m, p) for m, p, _ in _rutas_de_la_api()}
    assert set(_SIN_PERMISO) <= existentes
    assert set(_403_POR_DATOS) <= existentes


# Una prueba por ruta: cada una usa su propia transacción de prueba. Todas en una sola dejaría bloqueos de
# escrituras (p. ej. crear un repartidor) esperando a las rutas que abren su propia sesión.
@pytest.mark.parametrize(
    ("metodo", "plantilla", "declarados"),
    [r for r in _rutas_de_la_api() if (r[0], r[1]) not in _SIN_PERMISO],
    ids=lambda v: v if isinstance(v, str) else "",
)
def test_matriz_por_ruta_generica(
    api_lectura: TestClient,
    cabeceras_lectura: Cabeceras,
    metodo: str,
    plantilla: str,
    declarados: list[frozenset[str]],
) -> None:
    assert _llamar(api_lectura, metodo, plantilla, {}) == 401
    for rol in TODOS_LOS_ROLES:
        estado = _llamar(api_lectura, metodo, plantilla, _cabeceras(cabeceras_lectura, rol))
        if not _pasa(rol, declarados):
            assert estado == 403, f"{rol} no debería pasar {metodo} {plantilla} ({estado})"
        elif (metodo, plantilla) in _403_POR_DATOS:
            assert estado != 401, f"{rol} {metodo} {plantilla}"
        else:
            assert estado not in (401, 403), f"{rol} debería pasar {metodo} {plantilla} ({estado})"
