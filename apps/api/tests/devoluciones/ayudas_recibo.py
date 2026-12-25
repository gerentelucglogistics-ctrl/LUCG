"""Ayudas del recibo y el siniestro (fase 4.1, D-11, D-12, D-15): un lote con salida y sus peticiones."""

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.devoluciones import router as router_devoluciones
from app.modules.envios.plazos import BOGOTA
from tests.envios.conftest import Actores
from tests.fabricas_bodega import crear_envio_bultos
from tests.fabricas_devoluciones import sembrar_lote
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador
from tests.inventario.conftest import Cabeceras
from tests.novedades.ayudas_consola import cuenta

URL = "/api/v1/devoluciones"
JPEG = b"\xff\xd8\xff\xe0 acta firmada de prueba"
PDF = b"%PDF-1.7 acta firmada de prueba"
#: Quien recibe en las pruebas: no puede aparecer fuera del recibo.
NOMBRE = "Zoraida Quintanamarca"

Consola = Callable[..., httpx.Response]


@dataclass(frozen=True)
class LoteListo:
    id: uuid.UUID
    cuenta: uuid.UUID
    #: Un envío por bulto, en el mismo orden.
    envios: list[uuid.UUID]
    bultos: list[uuid.UUID]


def hoy() -> str:
    return datetime.now(BOGOTA).date().isoformat()


def crear_lote(s: Session, actores: Actores, n: int = 1, estado: str = "CON_SALIDA") -> LoteListo:
    """Lote de una cuenta nueva con `n` envíos de un bulto."""
    contexto_coordinador(s)
    c = cuenta(s)
    creados = [crear_envio_bultos(s, c, n=1, actores=actores) for _ in range(n)]
    bultos = [e.bultos[0] for e in creados]
    lote = sembrar_lote(s, c, bultos, estado, actor=actores["coordinador"])
    return LoteListo(lote, c, [e.envio_id for e in creados], bultos)


@contextmanager
def consola_de(
    api: TestClient, cabeceras: Cabeceras, s: Session, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Consola]:
    """`(metodo, ruta, json, rol=, clave=)` bajo `/devoluciones`; `archivo` manda un multipart. El cierre y la
    salida usan la sesión de la prueba y no encolan el correo."""
    from app.main import app

    async def _sin_cola(_: uuid.UUID) -> bool:
        return True

    monkeypatch.setattr(router_devoluciones, "encolar_notificacion_async", _sin_cola)
    app.dependency_overrides[router_devoluciones.sesion_sin_transaccion] = lambda: s

    def _pedir(
        metodo: str,
        ruta: str,
        datos: Any = None,
        *,
        rol: str = "coordinador",
        clave: str = "",
        archivo: tuple[str, bytes, str] | None = None,
    ) -> httpx.Response:
        h = cabeceras(rol, clave)
        if archivo is not None:
            return api.request(metodo, URL + ruta, files={"archivo": archivo}, headers=h)
        return api.request(metodo, URL + ruta, json=datos, headers=h)

    try:
        yield _pedir
    finally:
        app.dependency_overrides.pop(router_devoluciones.sesion_sin_transaccion, None)


def subir(consola: Consola, lote: uuid.UUID, datos: bytes = JPEG) -> dict[str, Any]:
    """Sube el acta firmada y devuelve lo que viaja con el recibo."""
    r = consola("POST", f"/lotes/{lote}/acta-firmada", archivo=("acta", datos, "application/octet-stream"))
    assert r.status_code == 201, r.text
    cuerpo: dict[str, Any] = r.json()
    return cuerpo


def recibo(consola: Consola, lote: uuid.UUID, bultos: list[uuid.UUID], **campos: Any) -> dict[str, Any]:
    """Cuerpo de un recibo válido de hoy, con su acta firmada ya subida; `campos` lo pisa."""
    return {
        **subir(consola, lote),
        "recibio_nombre": NOMBRE,
        "fecha_recibo": hoy(),
        "bultos": [str(b) for b in bultos],
        **campos,
    }


def estados(s: Session, bultos: list[uuid.UUID]) -> list[tuple[str, str]]:
    """(estado, custodia) de cada bulto, en el orden pedido."""
    contexto_coordinador(s)
    filas = s.execute(
        text("select id, estado::text, custodia_tipo::text from app.bultos where id = any(:b)"),
        {"b": bultos},
    )
    por_id = {f[0]: (f[1], f[2]) for f in filas}
    return [por_id[b] for b in bultos]


def eventos(s: Session, envios: list[uuid.UUID], tipo: str) -> list[Any]:
    contexto_coordinador(s)
    sql = (
        "select id, bulto_id, actor_id, payload from app.eventos"
        " where envio_id = any(:e) and tipo = cast(:t as app.tipo_evento)"
    )
    return list(s.execute(text(sql), {"e": envios, "t": tipo}).all())


def ficha(consola: Consola, lote: uuid.UUID, rol: str = "coordinador") -> dict[str, Any]:
    r = consola("GET", f"/lotes/{lote}", rol=rol)
    assert r.status_code == 200, r.text
    cuerpo: dict[str, Any] = r.json()
    return cuerpo


def rechazo(r: httpx.Response) -> tuple[int, str]:
    return r.status_code, r.json()["title"]
