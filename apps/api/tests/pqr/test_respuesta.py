"""Respuesta con adjunto y reapertura (D-04; ADR-037 §4; T-4.3-18 y T-4.3-19)."""

import uuid
from collections.abc import Callable
from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.adjuntos import MAX_BYTES_FOTO, MAX_BYTES_PDF
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.storage import StorageNoDisponible
from app.modules.pqr import adjuntos, consulta, movimientos
from app.modules.pqr.esquemas import PqrOut, ReaperturaIn, RespuestaIn
from tests.conftest import StorageFalso
from tests.inventario.conftest import error_dominio
from tests.pqr.conftest import HOY, Registrar

JPEG = b"\xff\xd8\xff\xe0 respuesta de prueba"
PDF = b"%PDF-1.7 respuesta de prueba"

Escribir = Callable[..., PqrOut]


@pytest.fixture
def responder(sesion_lucg: Session, coordinador: Principal) -> Escribir:
    def _responder(p: PqrOut, hoy: date = HOY, **campos: Any) -> PqrOut:
        datos = RespuestaIn.model_validate(
            {
                "version": p.version,
                "texto": "Se entregó la respuesta",
                "fecha": "2026-12-15",
                "canal": "CORREO",
                **campos,
            }
        )
        return movimientos.responder(sesion_lucg, coordinador, p.id, datos, str(uuid.uuid4()), hoy=hoy)

    return _responder


@pytest.fixture
def reabrir(sesion_lucg: Session, coordinador: Principal) -> Escribir:
    def _reabrir(p: PqrOut, fecha: str = "2026-12-16", hoy: date = HOY) -> PqrOut:
        datos = ReaperturaIn.model_validate(
            {"version": p.version, "fecha": fecha, "texto": "No está conforme"}
        )
        return movimientos.reabrir(sesion_lucg, coordinador, p.id, datos, str(uuid.uuid4()), hoy=hoy)

    return _reabrir


def test_responder_cierra(registrar: Registrar, responder: Escribir, sesion_lucg: Session) -> None:
    p = responder(registrar())
    assert (p.estado, p.version, p.acciones_permitidas) == ("CERRADA", 2, ["REABRIR"])
    assert (p.plazo.resultado, p.plazo.nivel, p.plazo.habiles) == ("A_TIEMPO", None, None)
    m = p.movimientos[-1]
    assert (m.tipo, m.texto, m.fecha, m.canal) == (
        "RESPUESTA",
        "Se entregó la respuesta",
        date(2026, 12, 15),
        "CORREO",
    )
    assert (m.vence_en, m.a_tiempo, m.tiene_adjunto) == (date(2026, 12, 30), True, False)
    cerrada = sesion_lucg.execute(text("select cerrada_en from app.pqr where id = :p"), {"p": p.id}).scalar()
    assert cerrada is not None


def test_responder_dos_veces(registrar: Registrar, responder: Escribir) -> None:
    p = responder(registrar())
    with error_dominio("PQR_CERRADA", 409):
        responder(p)


def test_con_una_version_vieja(registrar: Registrar, responder: Escribir) -> None:
    p = registrar()
    with error_dominio("PQR_CAMBIADA", 409):
        responder(p, version=7)


@pytest.mark.parametrize(
    ("fecha", "codigo"), [("2026-12-06", "FECHA_ANTERIOR"), ("2026-12-18", "FECHA_FUTURA")]
)
def test_fecha_de_la_respuesta_fuera_de_rango(
    registrar: Registrar, responder: Escribir, fecha: str, codigo: str
) -> None:
    with error_dominio(codigo, 422):
        responder(registrar(), fecha=fecha)


def test_en_reabierta_la_respuesta_no_es_anterior_al_recurso(
    registrar: Registrar, responder: Escribir, reabrir: Escribir
) -> None:
    p = reabrir(responder(registrar()))
    with error_dominio("FECHA_ANTERIOR", 422):
        responder(p, fecha="2026-12-15")


def test_reabrir_da_un_plazo_nuevo_desde_el_recurso(
    registrar: Registrar, responder: Escribir, reabrir: Escribir, sesion_lucg: Session
) -> None:
    p = reabrir(responder(registrar()))
    assert (p.estado, p.version, p.recibida_en, p.inicio_plazo) == (
        "REABIERTA",
        3,
        date(2026, 12, 7),
        date(2026, 12, 16),
    )
    # 15 días hábiles desde el 16 dic: saltan el 25 dic y el 1 ene.
    assert p.plazo.vence_en == date(2027, 1, 8)
    assert p.plazo.resultado is None
    m = p.movimientos[-1]
    assert (m.tipo, m.texto, m.fecha, m.vence_en, m.a_tiempo) == (
        "REAPERTURA",
        "No está conforme",
        date(2026, 12, 16),
        date(2027, 1, 8),
        None,
    )
    fila = sesion_lucg.execute(
        text("select cerrada_en, plazo_habiles from app.pqr where id = :p"), {"p": p.id}
    ).one()
    assert (fila.cerrada_en, fila.plazo_habiles) == (None, 15)


def test_reabrir_solo_una_cerrada(registrar: Registrar, reabrir: Escribir) -> None:
    with error_dominio("PQR_NO_CERRADA", 409):
        reabrir(registrar())


@pytest.mark.parametrize(
    ("fecha", "codigo"), [("2026-12-14", "FECHA_ANTERIOR"), ("2026-12-18", "FECHA_FUTURA")]
)
def test_fecha_del_recurso_fuera_de_rango(
    registrar: Registrar, responder: Escribir, reabrir: Escribir, fecha: str, codigo: str
) -> None:
    p = responder(registrar())
    with error_dominio(codigo, 422):
        reabrir(p, fecha)


def test_cada_respuesta_conserva_el_plazo_que_regia(
    registrar: Registrar, responder: Escribir, reabrir: Escribir
) -> None:
    p = reabrir(responder(registrar()))
    p = responder(p, hoy=date(2027, 1, 20), fecha="2027-01-20")
    assert [(m.vence_en, m.a_tiempo) for m in p.movimientos if m.tipo == "RESPUESTA"] == [
        (date(2026, 12, 30), True),
        (date(2027, 1, 8), False),
    ]
    assert p.plazo.resultado == "FUERA_DE_PLAZO"


@pytest.mark.parametrize(
    ("datos", "mime", "extension", "bucket"),
    [
        (JPEG, "image/jpeg", "jpg", "storage_bucket_evidencias"),
        (PDF, "application/pdf", "pdf", "storage_bucket_actas"),
    ],
    ids=["foto", "pdf"],
)
def test_adjunto_de_la_respuesta(
    registrar: Registrar,
    responder: Escribir,
    sesion_lucg: Session,
    coordinador: Principal,
    storage_falso: StorageFalso,
    datos: bytes,
    mime: str,
    extension: str,
    bucket: str,
) -> None:
    p = registrar()
    subido = adjuntos.guardar(sesion_lucg, coordinador, p.id, datos)
    assert subido.mime == mime
    ruta = f"pqr/{p.id}/{subido.sha256}.{extension}"
    assert storage_falso[getattr(get_settings(), bucket), ruta] == datos

    p = responder(p, archivo_sha256=subido.sha256, archivo_mime=subido.mime)
    m = p.movimientos[-1]
    assert m.tiene_adjunto
    url = adjuntos.url(sesion_lucg, coordinador, p.id, m.id)
    assert url.segundos == 300 and ruta in url.url


@pytest.mark.parametrize(("inicio", "tope"), [(JPEG, MAX_BYTES_FOTO), (PDF, MAX_BYTES_PDF)])
def test_topes_del_adjunto(
    registrar: Registrar,
    sesion_lucg: Session,
    coordinador: Principal,
    storage_falso: StorageFalso,
    inicio: bytes,
    tope: int,
) -> None:
    p = registrar()
    justo = inicio + b"0" * (tope - len(inicio))
    adjuntos.guardar(sesion_lucg, coordinador, p.id, justo)
    with error_dominio("ARCHIVO_DEMASIADO_GRANDE", 413):
        adjuntos.guardar(sesion_lucg, coordinador, p.id, justo + b"0")


def test_el_tipo_sale_del_contenido(
    registrar: Registrar, sesion_lucg: Session, coordinador: Principal, storage_falso: StorageFalso
) -> None:
    p = registrar()
    with error_dominio("ARCHIVO_INVALIDO", 422):
        adjuntos.guardar(sesion_lucg, coordinador, p.id, b"MZ\x90\x00 un ejecutable llamado carta.pdf")
    assert not storage_falso


def test_adjunto_de_una_pqr_que_no_existe(
    sesion_lucg: Session, coordinador: Principal, storage_falso: StorageFalso
) -> None:
    with error_dominio("PQR_NO_ENCONTRADA", 404):
        adjuntos.guardar(sesion_lucg, coordinador, uuid.uuid4(), PDF)
    assert not storage_falso


@pytest.mark.parametrize("origen", ["sin subir", "de otra PQR"])
def test_responder_con_un_archivo_ajeno(
    registrar: Registrar,
    responder: Escribir,
    sesion_lucg: Session,
    coordinador: Principal,
    storage_falso: StorageFalso,
    origen: str,
) -> None:
    p = registrar()
    sha256 = "a" * 64
    if origen == "de otra PQR":
        sha256 = adjuntos.guardar(sesion_lucg, coordinador, registrar().id, PDF).sha256
    with error_dominio("ARCHIVO_NO_ENCONTRADO", 422):
        responder(p, archivo_sha256=sha256, archivo_mime="application/pdf")
    assert consulta.detalle(sesion_lucg, coordinador, p.id, hoy=HOY).estado == "ABIERTA"


def test_la_url_solo_sale_por_la_pqr_del_movimiento(
    registrar: Registrar,
    responder: Escribir,
    sesion_lucg: Session,
    coordinador: Principal,
    storage_falso: StorageFalso,
) -> None:
    p = registrar()
    subido = adjuntos.guardar(sesion_lucg, coordinador, p.id, PDF)
    p = responder(p, archivo_sha256=subido.sha256, archivo_mime=subido.mime)
    otra = registrar()
    registro, respuesta = p.movimientos
    for pqr_id, movimiento_id in ((otra.id, respuesta.id), (p.id, registro.id), (p.id, uuid.uuid4())):
        with error_dominio("ADJUNTO_NO_ENCONTRADO", 404):
            adjuntos.url(sesion_lucg, coordinador, pqr_id, movimiento_id)


@pytest.mark.parametrize(
    "campos",
    [{"archivo_sha256": "a" * 64}, {"archivo_mime": "image/jpeg"}, {"archivo_sha256": "../otra"}],
)
def test_respuesta_con_el_archivo_mal_nombrado(campos: dict[str, str]) -> None:
    cuerpo = {"version": 1, "texto": "Respuesta", "fecha": "2026-12-15", "canal": "CORREO"}
    with pytest.raises(ValidationError):
        RespuestaIn.model_validate({**cuerpo, **campos})


def test_la_auditoria_no_guarda_el_texto(
    registrar: Registrar, responder: Escribir, reabrir: Escribir, sesion_lucg: Session
) -> None:
    p = reabrir(responder(registrar()))
    s = sesion_lucg
    s.execute(text("reset role"))
    filas: dict[str, str] = {
        f.accion: f.fila
        for f in s.execute(
            text("select accion, to_jsonb(a)::text as fila from app.auditoria a where objeto_id = :p"),
            {"p": p.id},
        )
    }
    s.execute(text("set local role lucg_api"))
    assert set(filas) == {"PQR_REGISTRADA", "PQR_RESPONDIDA", "PQR_REABIERTA"}
    for fila in filas.values():
        assert "respuesta" not in fila and "conforme" not in fila


def _respuesta_con_adjunto(s: Session, coordinador: Principal, p: PqrOut) -> RespuestaIn:
    subido = adjuntos.guardar(s, coordinador, p.id, PDF)
    return RespuestaIn(
        version=p.version,
        texto="Se entregó la respuesta",
        fecha=date(2026, 12, 15),
        canal="CORREO",
        archivo_sha256=subido.sha256,
        archivo_mime=subido.mime,
    )


def test_storage_se_consulta_sin_transaccion_abierta(
    registrar: Registrar,
    sesion_lucg: Session,
    coordinador: Principal,
    storage_falso: StorageFalso,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Storage puede tardar 30 s: no puede tener ocupada una conexión del pool."""
    datos = _respuesta_con_adjunto(sesion_lucg, coordinador, registrar())
    existe = storage.existe
    abiertas: list[bool] = []

    def _existe(bucket: str, ruta: str) -> bool:
        abiertas.append(sesion_lucg.in_transaction())
        return existe(bucket, ruta)

    monkeypatch.setattr(storage, "existe", _existe)
    p = registrar(nombre="Otra persona")
    with error_dominio("ARCHIVO_NO_ENCONTRADO", 422):
        movimientos.responder(sesion_lucg, coordinador, p.id, datos, str(uuid.uuid4()), hoy=HOY)

    assert abiertas == [False]


def test_reenviar_una_respuesta_guardada_no_depende_de_storage(
    registrar: Registrar,
    sesion_lucg: Session,
    coordinador: Principal,
    storage_falso: StorageFalso,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    p = registrar()
    datos = _respuesta_con_adjunto(sesion_lucg, coordinador, p)
    clave = str(uuid.uuid4())
    primera = movimientos.responder(sesion_lucg, coordinador, p.id, datos, clave, hoy=HOY)

    def _caido(bucket: str, ruta: str) -> bool:
        raise StorageNoDisponible()

    monkeypatch.setattr(storage, "existe", _caido)
    assert movimientos.responder(sesion_lucg, coordinador, p.id, datos, clave, hoy=HOY) == primera
