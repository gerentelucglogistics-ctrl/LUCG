"""El recibo de la devolución: acta firmada, bultos recibidos y diferencias (fase 4.1, D-11, D-12; ADR-035 §7;
T-4.1-35..38). Todo por HTTP, con Storage en memoria."""

import hashlib
import uuid
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.devoluciones.recibos import MAX_BYTES_FOTO, MAX_BYTES_PDF
from app.modules.envios.plazos import BOGOTA
from tests.conftest import StorageFalso
from tests.devoluciones.ayudas_recibo import (
    JPEG,
    NOMBRE,
    PDF,
    Consola,
    crear_consola,
    crear_lote,
    estados,
    eventos,
    ficha,
    hoy,
    rechazo,
    recibo,
    subir,
)
from tests.envios.conftest import Actores
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador
from tests.inventario.conftest import Cabeceras

DEVUELTO = ("DEVUELTO_REMITENTE", "REMITENTE")
EN_CAMINO = ("EN_DEVOLUCION", "BODEGA")


@pytest.fixture
def consola(api: TestClient, cabeceras: Cabeceras, storage_falso: StorageFalso) -> Consola:
    return crear_consola(api, cabeceras)


def _confirmar(consola: Consola, lote: uuid.UUID, cuerpo: dict[str, Any], **kw: Any) -> Any:
    return consola("POST", f"/lotes/{lote}/recibos", cuerpo, **kw)


def _contar(s: Session, tabla: str, lote: uuid.UUID) -> int:
    contexto_coordinador(s)
    sql = f"select count(*) from app.{tabla} where lote_id = :l"  # noqa: S608 (constante)
    return int(s.execute(text(sql), {"l": lote}).scalar_one())


# --- el archivo -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("datos", "mime", "bucket", "extension"),
    [(JPEG, "image/jpeg", "evidencias", "jpg"), (PDF, "application/pdf", "actas", "pdf")],
    ids=["foto", "pdf"],
)
def test_el_acta_firmada_queda_en_la_ruta_de_la_cuenta_del_lote(
    sesion_lucg: Session,
    actores: Actores,
    consola: Consola,
    storage_falso: StorageFalso,
    datos: bytes,
    mime: str,
    bucket: str,
    extension: str,
) -> None:
    lote = crear_lote(sesion_lucg, actores)
    sha = hashlib.sha256(datos).hexdigest()
    # Dos veces: los mismos bytes son el mismo objeto. El tipo sale del contenido, no del declarado.
    for _ in range(2):
        assert subir(consola, lote.id, datos) == {"archivo_sha256": sha, "archivo_mime": mime}
    assert dict(storage_falso) == {(bucket, f"devoluciones/firmadas/{lote.cuenta}/{sha}.{extension}"): datos}


@pytest.mark.parametrize(
    "archivo",
    [
        ("acta.png", b"\x89PNG\r\n\x1a\n", "image/png"),
        ("acta.heic", b"\x00\x00\x00\x18ftypheic", "image/heic"),
        ("acta.pdf", b"MZ esto no es un pdf", "application/pdf"),
        ("acta.jpg", b"<html>%PDF-1.7</html>", "image/jpeg"),
        ("acta.pdf", b"", "application/pdf"),
    ],
    ids=["png", "heic", "pdf-disfrazado", "jpeg-disfrazado", "vacio"],
)
def test_archivo_que_no_es_foto_ni_pdf(
    sesion_lucg: Session,
    actores: Actores,
    consola: Consola,
    storage_falso: StorageFalso,
    archivo: tuple[str, bytes, str],
) -> None:
    lote = crear_lote(sesion_lucg, actores)
    r = consola("POST", f"/lotes/{lote.id}/acta-firmada", archivo=archivo)
    assert rechazo(r) == (422, "ARCHIVO_INVALIDO")
    assert not storage_falso


@pytest.mark.parametrize(
    ("inicio", "tope"), [(JPEG, MAX_BYTES_FOTO), (PDF, MAX_BYTES_PDF)], ids=["foto", "pdf"]
)
def test_tope_del_archivo(
    sesion_lucg: Session, actores: Actores, consola: Consola, inicio: bytes, tope: int
) -> None:
    lote = crear_lote(sesion_lucg, actores)
    subir(consola, lote.id, inicio.ljust(tope, b"0"))
    for tamano in (tope + 1, 11 * 1024 * 1024):  # el segundo ni se lee: lo corta `RutaConTope`
        r = consola(
            "POST", f"/lotes/{lote.id}/acta-firmada", archivo=("a", inicio.ljust(tamano, b"0"), "x/y")
        )
        assert rechazo(r) == (413, "ARCHIVO_DEMASIADO_GRANDE")


# --- el recibo por bulto ----------------------------------------------------------------------------------


def test_salen_20_y_llegan_19_y_despues_aparece_el_que_faltaba(
    sesion_lucg: Session, actores: Actores, consola: Consola
) -> None:
    s = sesion_lucg
    lote = crear_lote(s, actores, 20)
    assert ficha(consola, lote.id)["acciones_permitidas"] == ["CONFIRMAR_RECIBO", "EDITAR_REFERENCIA"]
    por_confirmar = consola("GET", f"/lotes/{lote.id}/por-confirmar").json()
    assert {b["bulto_id"] for b in por_confirmar} == {str(b) for b in lote.bultos}
    llegan, falta = lote.bultos[:19], lote.bultos[19]
    huella = ficha(consola, lote.id)["acta"]["huella"]

    r = _confirmar(consola, lote.id, recibo(consola, lote.id, llegan))
    assert r.status_code == 201, r.text
    primero = r.json()
    assert primero == {"id": primero["id"], "lote_id": str(lote.id), "fecha_recibo": hoy(), "bultos": 19}
    assert estados(s, llegan) == [DEVUELTO] * 19 and estados(s, [falta]) == [EN_CAMINO]

    devueltos = eventos(s, lote.envios, "DEVUELTO")
    assert {e.bulto_id for e in devueltos} == set(llegan) and len(devueltos) == 19
    cabecera = ficha(consola, lote.id)
    assert all(
        e.payload
        == {
            "lote_id": str(lote.id),
            "lote_numero": cabecera["numero"],
            "recibo_id": primero["id"],
            "fecha_recibo": hoy(),
        }
        and e.actor_id == actores["coordinador"]
        for e in devueltos
    )
    assert cabecera["estado"] == "CON_DIFERENCIAS" and cabecera["acta"]["huella"] == huella
    [diferencia] = cabecera["diferencias"]
    assert (diferencia["bulto_id"], diferencia["marcas"]) == (str(falta), ["DIFERENCIA"])
    [guardado] = cabecera["recibos"]
    assert (guardado["recibio_nombre"], guardado["fecha_recibo"], guardado["bultos"]) == (NOMBRE, hoy(), 19)
    assert diferencia["desde"] == guardado["registrado_en"]
    assert [b["bulto_id"] for b in consola("GET", f"/lotes/{lote.id}/por-confirmar").json()] == [str(falta)]

    segundo = {**recibo(consola, lote.id, [falta]), **subir(consola, lote.id, PDF)}
    r = _confirmar(consola, lote.id, segundo)
    assert r.status_code == 201, r.text
    assert estados(s, [falta]) == [DEVUELTO]
    final = ficha(consola, lote.id)
    assert (final["estado"], final["diferencias"], final["acciones_permitidas"]) == ("RECIBIDO", [], [])
    assert [x["bultos"] for x in final["recibos"]] == [19, 1]
    assert consola("GET", f"/lotes/{lote.id}/por-confirmar").json() == []

    for recibo_id, bucket, mime in (
        (primero["id"], "evidencias", "image/jpeg"),
        (r.json()["id"], "actas", "application/pdf"),
    ):
        url = consola("GET", f"/recibos/{recibo_id}/acta-firmada").json()
        assert (url["expira_en_segundos"], url["archivo_mime"]) == (300, mime)
        assert f"/{bucket}/devoluciones/firmadas/{lote.cuenta}/" in url["url"]


def test_sin_recibo_ningun_bulto_queda_devuelto(
    sesion_lucg: Session, actores: Actores, consola: Consola
) -> None:
    """D-11: subir el acta firmada no basta y no hay aceptación tácita."""
    lote = crear_lote(sesion_lucg, actores, 2)
    subir(consola, lote.id)
    assert estados(sesion_lucg, lote.bultos) == [EN_CAMINO] * 2
    assert ficha(consola, lote.id)["estado"] == "CON_SALIDA"


def test_el_archivo_tiene_que_estar_subido_para_esa_cuenta(
    sesion_lucg: Session, actores: Actores, consola: Consola
) -> None:
    s = sesion_lucg
    lote, otro = crear_lote(s, actores), crear_lote(s, actores)
    de_otra = recibo(consola, otro.id, lote.bultos)  # el archivo es de otra cuenta
    inexistente = {**recibo(consola, lote.id, lote.bultos), "archivo_sha256": "a" * 64}
    otro_tipo = {**recibo(consola, lote.id, lote.bultos), "archivo_mime": "application/pdf"}
    lote_nuevo = crear_lote(s, actores)
    for lote_id, cuerpo in ((lote_nuevo.id, de_otra), (lote.id, inexistente), (lote.id, otro_tipo)):
        r = _confirmar(consola, lote_id, cuerpo)
        assert rechazo(r) == (422, "ACTA_FIRMADA_NO_ENCONTRADA")
    assert _contar(s, "recibos_devolucion", lote.id) == 0
    assert estados(s, lote.bultos) == [EN_CAMINO]


@pytest.mark.parametrize(
    "campos",
    [
        {"bultos": []},
        {"recibio_nombre": "   "},
        {"recibio_nombre": "x" * 121},
        {"fecha_recibo": None},
        {"archivo_sha256": "../otra"},
        {"archivo_mime": "image/png"},
        {"documento": "123"},
    ],
    ids=["cero-bultos", "sin-nombre", "nombre-largo", "sin-fecha", "sha", "mime", "campo-de-mas"],
)
def test_datos_del_recibo_invalidos(
    sesion_lucg: Session, actores: Actores, consola: Consola, campos: dict[str, Any]
) -> None:
    lote = crear_lote(sesion_lucg, actores)
    r = _confirmar(consola, lote.id, {**recibo(consola, lote.id, lote.bultos), **campos})
    assert r.status_code == 422, r.text
    assert estados(sesion_lucg, lote.bultos) == [EN_CAMINO]


def test_un_bulto_que_cambio_no_deja_registrar_nada(
    sesion_lucg: Session, actores: Actores, consola: Consola
) -> None:
    s = sesion_lucg
    lote = crear_lote(s, actores, 3)
    assert _confirmar(consola, lote.id, recibo(consola, lote.id, lote.bultos[:1])).status_code == 201

    r = _confirmar(consola, lote.id, recibo(consola, lote.id, lote.bultos))
    assert rechazo(r) == (409, "BULTOS_CAMBIARON")
    [cambio] = r.json()["extra"]["bultos"]
    assert (cambio["bulto_id"], cambio["razon"]) == (str(lote.bultos[0]), "CAMBIO")
    assert cambio["guia"] and cambio["codigo_mostrado"]
    assert estados(s, lote.bultos) == [DEVUELTO, EN_CAMINO, EN_CAMINO]
    assert len(eventos(s, lote.envios, "DEVUELTO")) == 1
    assert _contar(s, "recibos_devolucion", lote.id) == 1


def test_un_bulto_de_otro_lote_no_entra(sesion_lucg: Session, actores: Actores, consola: Consola) -> None:
    lote, otro = crear_lote(sesion_lucg, actores), crear_lote(sesion_lucg, actores)
    r = _confirmar(consola, lote.id, recibo(consola, lote.id, lote.bultos + otro.bultos))
    assert rechazo(r) == (404, "BULTO_NO_ESTA_EN_LOTE")
    assert estados(sesion_lucg, lote.bultos + otro.bultos) == [EN_CAMINO] * 2


def test_un_bulto_repetido_cuenta_una_vez(sesion_lucg: Session, actores: Actores, consola: Consola) -> None:
    lote = crear_lote(sesion_lucg, actores)
    r = _confirmar(consola, lote.id, recibo(consola, lote.id, lote.bultos * 2))
    assert (r.status_code, r.json()["bultos"]) == (201, 1)


def test_fecha_del_recibo_entre_la_salida_y_hoy(
    sesion_lucg: Session, actores: Actores, consola: Consola
) -> None:
    """En días de Bogotá: el lote salió hace dos."""
    s = sesion_lucg
    lote = crear_lote(s, actores, estado="CERRADO")
    hoy_bogota = datetime.now(BOGOTA)
    # 23:30 en Bogotá ya es el día siguiente en UTC.
    salida = (hoy_bogota - timedelta(days=2)).replace(hour=23, minute=30)
    s.execute(
        text(
            "update app.lotes_devolucion set estado = 'CON_SALIDA', modalidad = 'LUCG_ENVIA', salida_en = :en"
            " where id = :l"
        ),
        {"l": lote.id, "en": salida},
    )
    cuerpo = recibo(consola, lote.id, lote.bultos)

    def _con(fecha: date) -> Any:
        return _confirmar(consola, lote.id, {**cuerpo, "fecha_recibo": fecha.isoformat()})

    for fecha in (salida.date() - timedelta(days=1), hoy_bogota.date() + timedelta(days=1)):
        assert rechazo(_con(fecha)) == (422, "FECHA_RECIBO_INVALIDA")
    assert estados(s, lote.bultos) == [EN_CAMINO]
    assert _con(salida.date()).status_code == 201


@pytest.mark.parametrize("estado", ["ABIERTO", "CERRADO", "LISTO_PARA_RECOGER", "ANULADO"])
def test_sin_salida_no_hay_recibo(
    sesion_lucg: Session, actores: Actores, consola: Consola, estado: str
) -> None:
    lote = crear_lote(sesion_lucg, actores, estado=estado)
    assert consola("GET", f"/lotes/{lote.id}/por-confirmar").json() == []
    assert "CONFIRMAR_RECIBO" not in ficha(consola, lote.id)["acciones_permitidas"]
    r = _confirmar(consola, lote.id, recibo(consola, lote.id, lote.bultos))
    assert rechazo(r) == (409, "RECIBO_NO_PERMITIDO")
    assert eventos(sesion_lucg, lote.envios, "DEVUELTO") == []


def test_la_misma_clave_no_repite_el_recibo(sesion_lucg: Session, actores: Actores, consola: Consola) -> None:
    s = sesion_lucg
    lote = crear_lote(s, actores, 2)
    cuerpo, clave = recibo(consola, lote.id, lote.bultos[:1]), str(uuid.uuid4())
    primera = _confirmar(consola, lote.id, cuerpo, clave=clave)
    repetida = _confirmar(consola, lote.id, cuerpo, clave=clave)
    assert (repetida.status_code, repetida.json()) == (201, primera.json())
    assert len(eventos(s, lote.envios, "DEVUELTO")) == 1
    assert _contar(s, "recibos_devolucion", lote.id) == 1

    r = _confirmar(consola, lote.id, {**cuerpo, "bultos": [str(lote.bultos[1])]}, clave=clave)
    assert rechazo(r) == (422, "IDEMPOTENCY_KEY_REUTILIZADA")
    assert consola("POST", f"/lotes/{lote.id}/recibos", cuerpo, clave=None).status_code == 400


# --- permisos y datos personales --------------------------------------------------------------------------


def test_bodega_no_confirma_ni_ve_quien_recibio(
    sesion_lucg: Session, actores: Actores, consola: Consola
) -> None:
    s = sesion_lucg
    lote = crear_lote(s, actores, 2)
    cuerpo = recibo(consola, lote.id, lote.bultos[:1])
    archivo = ("acta.jpg", JPEG, "image/jpeg")
    assert consola("POST", f"/lotes/{lote.id}/acta-firmada", rol="bodega", archivo=archivo).status_code == 403
    assert consola("GET", f"/lotes/{lote.id}/por-confirmar", rol="bodega").status_code == 403
    assert _confirmar(consola, lote.id, cuerpo, rol="bodega").status_code == 403
    assert estados(s, lote.bultos) == [EN_CAMINO] * 2

    recibo_id = _confirmar(consola, lote.id, cuerpo).json()["id"]
    assert consola("GET", f"/recibos/{recibo_id}/acta-firmada", rol="bodega").status_code == 403
    vista = consola("GET", f"/lotes/{lote.id}", rol="bodega")
    assert NOMBRE not in vista.text
    [visto] = vista.json()["recibos"]
    assert (visto["recibio_nombre"], visto["fecha_recibo"], visto["bultos"]) == (None, None, 1)
    assert len(vista.json()["diferencias"]) == 1


def test_el_nombre_de_quien_recibio_solo_queda_en_el_recibo(
    sesion_lucg: Session, actores: Actores, consola: Consola
) -> None:
    s = sesion_lucg
    lote = crear_lote(s, actores, 2)
    clave = str(uuid.uuid4())
    r = _confirmar(consola, lote.id, recibo(consola, lote.id, lote.bultos[:1]), clave=clave)
    assert r.status_code == 201 and NOMBRE not in r.text

    contexto_coordinador(s)
    auditoria = s.execute(
        text(
            "select valor_anterior, valor_nuevo from app.auditoria"
            " where objeto_id = :l and accion = 'LOTE_DEVOLUCION_RECIBO'"
        ),
        {"l": lote.id},
    ).one()
    assert auditoria.valor_anterior == {"estado": "CON_SALIDA"}
    assert auditoria.valor_nuevo == {
        "estado": "CON_DIFERENCIAS",
        "recibo_id": r.json()["id"],
        "archivo_sha256": hashlib.sha256(JPEG).hexdigest(),
        "bultos_recibidos": 1,
        "bultos_pendientes": 1,
    }
    guardada = s.execute(
        text("select respuesta from app.idempotencia where clave = :c"),
        {"c": f"devoluciones.lote.recibo:{clave}"},
    ).scalar_one()
    assert guardada == {"id": r.json()["id"]}

    # Como `postgres`: sin que la RLS esconda una fila.
    s.execute(text("reset role"))
    for tabla in ("eventos", "auditoria", "idempotencia"):
        sql = f"select count(*) from app.{tabla} x where to_jsonb(x)::text ilike '%' || :n || '%'"  # noqa: S608
        assert s.execute(text(sql), {"n": NOMBRE.split()[0]}).scalar_one() == 0, tabla
    en_recibo = s.execute(
        text("select recibio_nombre from app.recibos_devolucion where lote_id = :l"), {"l": lote.id}
    ).scalar_one()
    assert en_recibo == NOMBRE
    s.execute(text("set local role lucg_api"))
