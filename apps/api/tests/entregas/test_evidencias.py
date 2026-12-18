"""Subida de evidencias de entrega: `POST /api/v1/evidencias/{id}` (fase 3.3; D-20; ADR-031 §8; regla 6;
T-3.3-36, T-3.3-37, T-3.3-40, T-3.3-41).

La evidencia la declara un ítem ENTREGA aceptado (`entregar`, por el manejador de la cola); después el
teléfono sube sus bytes por HTTP con `storage_falso` (Storage en memoria).
"""

import hashlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import get_settings
from app.modules.entregas import evidencias
from app.modules.entregas.esquemas import MAX_BYTES_EVIDENCIA, EvidenciaDeclarada
from app.modules.sync.errores import ITEM_REUTILIZADO, RechazoSync
from tests.conftest import StorageFalso
from tests.entregas.conftest import (  # noqa: F401 (fixtures de pytest)
    Entregada,
    EntregaLista,
    FabricaEntrega,
    en_poder,
    entrega_lista,
    entregar,
    jpeg,
    registrar_salida,
)
from tests.fabricas_rutas import ActoresRutas
from tests.sync.conftest import Cabeceras, Contexto, contexto_coordinador

Registrado = Callable[[str], dict[str, str]]

_FILA = text("select subida_en, subida_por from app.evidencias_entrega where id = :id")


@pytest.fixture
def entregada(sesion_lucg: Session, entrega_lista: FabricaEntrega, contexto: Contexto) -> Entregada:  # noqa: F811
    """Entrega de A con una foto declarada (pendiente de subir)."""
    lista = entrega_lista(bultos=1)
    return entregar(sesion_lucg, contexto(hoja=None), lista)


@pytest.fixture
def tel_a(telefono_registrado: Registrado) -> dict[str, str]:
    return telefono_registrado("repartidor_a")


def _foto(e: Entregada) -> tuple[uuid.UUID, bytes]:
    (i,) = e.de_clase("FOTO")
    return i, e.archivos[i][1]


def _subir(
    api: TestClient, h: dict[str, str], evidencia_id: uuid.UUID, datos: bytes, clave: str | None = None
) -> httpx.Response:
    return api.post(
        f"/api/v1/evidencias/{evidencia_id}",
        files={"archivo": ("foto.jpg", datos, "image/jpeg")},
        headers={**h, "Idempotency-Key": clave or str(evidencia_id)},
    )


def _fila(s: Session, evidencia_id: uuid.UUID) -> tuple[object, object]:
    f = s.execute(_FILA, {"id": evidencia_id}).one()
    return f[0], f[1]


def test_sube_la_evidencia_declarada(
    api: TestClient,
    sesion_lucg: Session,
    entregada: Entregada,
    tel_a: dict[str, str],
    storage_falso: StorageFalso,
    actores: ActoresRutas,
) -> None:
    i, datos = _foto(entregada)
    r = _subir(api, tel_a, i, datos)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["evidencia_id"] == str(i) and cuerpo["subida_en"]
    cuenta, envio = sesion_lucg.execute(
        text("select cuenta_id, envio_id from app.evidencias_entrega where id = :id"), {"id": i}
    ).one()
    ruta = f"entregas/{cuenta}/{envio}/{hashlib.sha256(datos).hexdigest()}.jpg"
    assert storage_falso[get_settings().storage_bucket_evidencias, ruta] == datos
    subida_en, subida_por = _fila(sesion_lucg, i)
    assert subida_en is not None and subida_por == actores.repartidor_a.usuario_id


def test_repetir_la_subida_devuelve_la_misma_hora(
    api: TestClient,
    sesion_lucg: Session,
    entregada: Entregada,
    tel_a: dict[str, str],
    storage_falso: StorageFalso,
) -> None:
    i, datos = _foto(entregada)
    primera = _subir(api, tel_a, i, datos)
    segunda = _subir(api, tel_a, i, datos)
    assert (primera.status_code, segunda.status_code) == (200, 200)
    assert primera.json() == segunda.json()


def test_id_no_declarado_404(api: TestClient, tel_a: dict[str, str], storage_falso: StorageFalso) -> None:
    r = _subir(api, tel_a, uuid.uuid4(), jpeg())
    assert (r.status_code, r.json()["title"]) == (404, "EVIDENCIA_NO_DECLARADA")


def test_declarada_por_otro_403(
    api: TestClient,
    sesion_lucg: Session,
    entregada: Entregada,
    telefono_registrado: Registrado,
    storage_falso: StorageFalso,
) -> None:
    i, datos = _foto(entregada)
    r = _subir(api, telefono_registrado("repartidor_b"), i, datos)
    assert (r.status_code, r.json()["title"]) == (403, "EVIDENCIA_DE_OTRO")
    assert _fila(sesion_lucg, i) == (None, None)


def test_png_422(
    api: TestClient, entregada: Entregada, tel_a: dict[str, str], storage_falso: StorageFalso
) -> None:
    i, _ = _foto(entregada)
    r = _subir(api, tel_a, i, b"\x89PNG\r\n\x1a\n" + b"0" * 64)
    assert (r.status_code, r.json()["title"]) == (422, "EVIDENCIA_INVALIDA")


def test_otro_jpeg_422(
    api: TestClient,
    sesion_lucg: Session,
    entregada: Entregada,
    tel_a: dict[str, str],
    storage_falso: StorageFalso,
) -> None:
    i, _ = _foto(entregada)
    r = _subir(api, tel_a, i, jpeg())
    assert (r.status_code, r.json()["title"]) == (422, "EVIDENCIA_DISTINTA")
    assert _fila(sesion_lucg, i) == (None, None)
    assert not storage_falso


def test_mas_de_512_kb_413(
    api: TestClient, entregada: Entregada, tel_a: dict[str, str], storage_falso: StorageFalso
) -> None:
    i, _ = _foto(entregada)
    r = _subir(api, tel_a, i, jpeg(MAX_BYTES_EVIDENCIA + 1))
    assert r.status_code == 413


def test_clave_distinta_del_id_422(
    api: TestClient, entregada: Entregada, tel_a: dict[str, str], storage_falso: StorageFalso
) -> None:
    i, datos = _foto(entregada)
    r = _subir(api, tel_a, i, datos, clave=str(uuid.uuid4()))
    assert (r.status_code, r.json()["title"]) == (422, "IDEMPOTENCY_KEY_DISTINTA_DE_EVIDENCIA")


def test_storage_caido_503_y_sigue_pendiente(
    api: TestClient,
    sesion_lucg: Session,
    entregada: Entregada,
    tel_a: dict[str, str],
    storage_falso: StorageFalso,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caido = httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(503)))
    monkeypatch.setattr(storage, "_cliente", caido)
    i, datos = _foto(entregada)
    r = _subir(api, tel_a, i, datos)
    assert (r.status_code, r.json()["title"]) == (503, "STORAGE_NO_DISPONIBLE")
    assert _fila(sesion_lucg, i) == (None, None)


def test_telefono_revocado_sube_lo_ya_declarado(
    api: TestClient,
    sesion_lucg: Session,
    entregada: Entregada,
    tel_a: dict[str, str],
    cabeceras: Cabeceras,
    actores: ActoresRutas,
    storage_falso: StorageFalso,
) -> None:
    r = api.post(
        f"/api/v1/repartidores/{actores.repartidor_a.repartidor_id}/telefono/revocar",
        json={"motivo": "Teléfono perdido en ruta"},
        headers=cabeceras("coordinador"),
    )
    assert r.status_code == 200, r.text
    i, datos = _foto(entregada)
    r = _subir(api, tel_a, i, datos)
    assert r.status_code == 200, r.text
    assert _fila(sesion_lucg, i)[0] is not None


def test_sin_telefono_registrado_403(
    api: TestClient, entregada: Entregada, cabeceras_telefono: Cabeceras, storage_falso: StorageFalso
) -> None:
    i, datos = _foto(entregada)
    r = _subir(api, cabeceras_telefono("repartidor_a", clave=None), i, datos)
    assert (r.status_code, r.json()["title"]) == (403, "DISPOSITIVO_NO_REGISTRADO")


def test_coordinador_sin_sync_eventos_403(
    api: TestClient, entregada: Entregada, cabeceras: Cabeceras, storage_falso: StorageFalso
) -> None:
    i, datos = _foto(entregada)
    r = _subir(api, cabeceras("coordinador", clave=None), i, datos)
    assert r.status_code == 403
    assert "DISPOSITIVO_NO_REGISTRADO" not in r.text  # el permiso responde antes que el teléfono


# --- evidencias de un ítem rechazado, declaradas contra su conflicto (fase 3.5; D-09, ADR-034 §5) -----------

_CONFLICTO = text(
    "insert into app.conflictos_sync (id, item_id, cuenta_id, envio_id, bultos, tipo, motivo,"
    " repartidor_usuario_id, dispositivo_id, lote_id, hora_dispositivo, huella, payload)"
    " values (:id, :id, :c, :e, :b, 'ENTREGA', 'HOJA_CERRADA', :u, 'tel-prueba', gen_random_uuid(), now(),"
    " repeat('0', 64), cast('{}' as jsonb))"
)
_ORIGEN = text("select evento_id, conflicto_id from app.evidencias_entrega where entrega_id = :e")


@dataclass(frozen=True)
class EnConflicto:
    """Conflicto ABIERTO del repartidor A (id = id del ítem) con una foto declarada contra él."""

    conflicto_id: uuid.UUID
    evidencia: EvidenciaDeclarada
    datos: bytes
    lista: EntregaLista


def _declarar_en_conflicto(s: Session, c: EnConflicto, e: EvidenciaDeclarada | None = None) -> None:
    evidencias.declarar(
        s,
        entrega_id=c.conflicto_id,
        envio_id=c.lista.envio_id,
        cuenta_id=c.lista.cuenta_id,
        evento_id=None,
        declaradas=[e or c.evidencia],
        usuario=c.lista.actor,
        conflicto_id=c.conflicto_id,
    )


@pytest.fixture
def en_conflicto(sesion_lucg: Session, entrega_lista: FabricaEntrega) -> EnConflicto:  # noqa: F811
    lista = entrega_lista(bultos=1)
    conflicto_id = uuid.uuid4()
    contexto_coordinador(sesion_lucg)
    sesion_lucg.execute(
        _CONFLICTO,
        {"id": conflicto_id, "c": lista.cuenta_id, "e": lista.envio_id, "b": lista.bultos, "u": lista.actor},
    )
    datos = jpeg()
    e = EvidenciaDeclarada(
        id=uuid.uuid4(), clase="FOTO", sha256=hashlib.sha256(datos).hexdigest(), bytes=len(datos)
    )
    c = EnConflicto(conflicto_id, e, datos, lista)
    _declarar_en_conflicto(sesion_lucg, c)
    return c


def test_conflicto_declara_sin_evento_y_no_duplica(sesion_lucg: Session, en_conflicto: EnConflicto) -> None:
    _declarar_en_conflicto(sesion_lucg, en_conflicto)  # reenvío del mismo ítem
    filas = sesion_lucg.execute(_ORIGEN, {"e": en_conflicto.conflicto_id}).all()
    assert [tuple(f) for f in filas] == [(None, en_conflicto.conflicto_id)]


def test_conflicto_misma_evidencia_con_otro_sha256_item_reutilizado(
    sesion_lucg: Session, en_conflicto: EnConflicto
) -> None:
    otra = en_conflicto.evidencia.model_copy(update={"sha256": hashlib.sha256(b"otra").hexdigest()})
    with pytest.raises(RechazoSync) as e:
        _declarar_en_conflicto(sesion_lucg, en_conflicto, otra)
    assert e.value.codigo == ITEM_REUTILIZADO


def test_conflicto_sube_la_evidencia_declarada(
    api: TestClient,
    sesion_lucg: Session,
    en_conflicto: EnConflicto,
    tel_a: dict[str, str],
    storage_falso: StorageFalso,
) -> None:
    r = _subir(api, tel_a, en_conflicto.evidencia.id, en_conflicto.datos)
    assert r.status_code == 200, r.text
    assert _fila(sesion_lucg, en_conflicto.evidencia.id)[0] is not None


def test_conflicto_evidencia_de_otro_403(
    api: TestClient,
    sesion_lucg: Session,
    en_conflicto: EnConflicto,
    telefono_registrado: Registrado,
    storage_falso: StorageFalso,
) -> None:
    r = _subir(api, telefono_registrado("repartidor_b"), en_conflicto.evidencia.id, en_conflicto.datos)
    assert (r.status_code, r.json()["title"]) == (403, "EVIDENCIA_DE_OTRO")
    assert _fila(sesion_lucg, en_conflicto.evidencia.id) == (None, None)


def test_conflicto_otro_jpeg_422(
    api: TestClient, en_conflicto: EnConflicto, tel_a: dict[str, str], storage_falso: StorageFalso
) -> None:
    r = _subir(api, tel_a, en_conflicto.evidencia.id, jpeg())
    assert (r.status_code, r.json()["title"]) == (422, "EVIDENCIA_DISTINTA")
