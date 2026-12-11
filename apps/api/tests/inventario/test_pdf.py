"""PDF del conteo (fase 2.5; D-13; T-2.5-44): determinista, con los grupos y la huella, y servido
perezosamente desde el bucket privado de actas con URL firmada de 300 s.

La capa pura arma un `ContenidoConteo` a mano; la de servicio cierra un conteo real con Storage en memoria.
"""

import hashlib
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.config import get_settings
from app.modules.inventario.contenido import ContenidoConteo
from app.modules.inventario.conteos import (
    SEGUNDOS_URL_PDF,
    abrir_conteo,
    anular_conteo,
    cerrar_conteo,
    url_pdf_conteo,
)
from app.modules.inventario.esquemas import AbrirConteoIn
from app.modules.inventario.pdf import renderizar_conteo
from app.modules.recepcion.contenido import huella
from tests.conftest import StorageFalso
from tests.inventario.conftest import BODEGA_PRINCIPAL, error_dominio
from tests.recepcion.test_pdf import _contiene, _texto_pdf

CUENTA_UNICODE = "Cuenta Ñandú — “piloto”, año"


def _bulto(grupo: str, guia: str, **extra: Any) -> dict[str, Any]:
    return {
        "grupo": grupo,
        "bulto_id": str(uuid.uuid4()),
        "envio_id": str(uuid.uuid4()),
        "cuenta_id": "8f1d7c1e-3c55-4c55-9a3b-1b2b3c4d5e6f",
        "cuenta": CUENTA_UNICODE,
        "guia_lucg": guia,
        "codigo_mostrado": f"{guia}-1",
        "estado": "DISPONIBLE_ASIGNACION",
        "custodia_tipo": "BODEGA",
        "zona": "Apartadó",
        **extra,
    }


def _contenido() -> ContenidoConteo:
    renglones = [
        _bulto("PRESENTE", "LUCG0001"),
        _bulto("PRESENTE", "LUCG0002"),
        _bulto("NO_ENCONTRADO", "LUCG0003"),
        _bulto("FUERA_DE_INVENTARIO", "LUCG0004", estado="ASIGNADO"),
        _bulto("MOVIDO", "LUCG0005", estado="ASIGNADO"),
        {"grupo": "NO_IDENTIFICADO", "codigo_leido": "XYZ-ñ-999", "veces": 3},
    ]
    totales = {
        "PRESENTE": 2,
        "NO_ENCONTRADO": 1,
        "FUERA_DE_INVENTARIO": 1,
        "MOVIDO": 1,
        "NO_IDENTIFICADO": 1,
        "FUERA_DEL_FILTRO": 0,
    }
    return ContenidoConteo.model_validate(
        {
            "conteo": {
                "numero": 7,
                "bodega_id": str(BODEGA_PRINCIPAL),
                "bodega_nombre": "Bodega Apartadó",
                "abierto_en": "2026-12-11T13:00:00Z",
                "abierto_por": str(uuid.UUID(int=1)),
                "abierto_por_nombre": "Operaria de bodega",
                "cerrado_en": "2026-12-11T15:30:00Z",
                "cerrado_por": str(uuid.UUID(int=2)),
                "cerrado_por_nombre": "Coordinadora",
            },
            "totales": totales,
            "renglones": renglones,
        }
    )


# --- renderizar (pura) ----------------------------------------------------------------------------------


def test_pdf_determinista_con_grupos_y_huella() -> None:
    contenido = _contenido()
    sello = huella(contenido.model_dump(mode="json"))
    a = renderizar_conteo(contenido, sello)
    b = renderizar_conteo(contenido, sello)
    assert a.startswith(b"%PDF") and a == b
    textos = _texto_pdf(a)
    for buscado in (
        "Conteo de inventario n.º 7",
        "Presentes (2)",
        "No encontrados (1)",
        "Encontrados fuera de inventario (1)",
        "Se movieron durante el conteo (1)",
        "No identificados (1)",
        "Presentes fuera del filtro",
        "LUCG0003",
        "XYZ-ñ-999",
        "Ñandú",  # unicode en una celda (el nombre completo se parte en dos líneas)
        "Toda la bodega",
        # LO-07: el PDF dice qué no entra al lógico (D-07: solo el grupo «En inventario»).
        "No incluye",
        "Devueltos a bodega ni asignados",
        "11/12/2026 10:30",  # cerrado_en en hora de Colombia
        sello,
    ):
        assert _contiene(textos, buscado), buscado


def test_pdf_cambia_con_la_huella() -> None:
    contenido = _contenido()
    assert renderizar_conteo(contenido, "a" * 64) != renderizar_conteo(contenido, "b" * 64)


# --- servicio: PDF perezoso ------------------------------------------------------------------------------


def _cerrado(s: Session, bodega: Principal, coordinador: Principal, bodega_id: uuid.UUID) -> uuid.UUID:
    """Conteo cerrado de una bodega propia de la prueba: no depende de lo que haya en la principal."""
    datos = AbrirConteoIn(bodega_id=bodega_id)
    conteo = abrir_conteo(s, bodega, datos=datos, clave=str(uuid.uuid4())).id
    cerrar_conteo(s, coordinador, conteo_id=conteo, clave=str(uuid.uuid4()))
    return conteo


def test_url_pdf_conteo_sube_una_vez_y_firma_300_s(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    bodega: Principal,
    coordinador: Principal,
    bodega_propia: uuid.UUID,
) -> None:
    s = sesion_lucg
    conteo = _cerrado(s, bodega, coordinador, bodega_propia)
    bucket, ruta = get_settings().storage_bucket_actas, f"conteos/{conteo}.pdf"

    primera = url_pdf_conteo(s, conteo)
    assert primera.expira_en_segundos == SEGUNDOS_URL_PDF == 300 and ruta in primera.url
    pdf = storage_falso[bucket, ruta]
    assert pdf.startswith(b"%PDF")
    fila = s.execute(
        text("select pdf_ruta, pdf_sha256 from app.conteos_inventario where id = :c"), {"c": conteo}
    ).one()
    assert (fila.pdf_ruta, fila.pdf_sha256) == (ruta, hashlib.sha256(pdf).hexdigest())

    storage_falso.clear()
    segunda = url_pdf_conteo(s, conteo)
    assert segunda == primera and (bucket, ruta) not in storage_falso  # no vuelve a subir


def test_url_pdf_conteo_abierto_o_anulado_409(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    bodega: Principal,
    coordinador: Principal,
    bodega_propia: uuid.UUID,
) -> None:
    s = sesion_lucg
    conteo = abrir_conteo(s, bodega, datos=AbrirConteoIn(bodega_id=bodega_propia), clave=str(uuid.uuid4())).id
    with error_dominio("CONTEO_NO_CERRADO", 409):
        url_pdf_conteo(s, conteo)
    anular_conteo(s, coordinador, conteo_id=conteo, motivo="Error", clave=str(uuid.uuid4()))
    with error_dominio("CONTEO_NO_CERRADO", 409):
        url_pdf_conteo(s, conteo)
    with error_dominio("CONTEO_NO_ENCONTRADO", 404):
        url_pdf_conteo(s, uuid.uuid4())
    assert not storage_falso


def test_pdf_del_conteo_cerrado_tiene_su_huella(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    bodega: Principal,
    coordinador: Principal,
    bodega_propia: uuid.UUID,
) -> None:
    s = sesion_lucg
    conteo = _cerrado(s, bodega, coordinador, bodega_propia)
    url_pdf_conteo(s, conteo)
    sello = s.execute(text("select huella from app.conteos_inventario where id = :c"), {"c": conteo})
    pdf = storage_falso[get_settings().storage_bucket_actas, f"conteos/{conteo}.pdf"]
    assert _contiene(_texto_pdf(pdf), sello.scalar_one())
