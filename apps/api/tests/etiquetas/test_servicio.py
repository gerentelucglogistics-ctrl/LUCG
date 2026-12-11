"""Servicio de impresión de etiquetas: selección D-08, auditoría D-07, idempotencia (regla 4) y PDF
legible (D-09).

Corre en `sesion_lucg` (rollback al terminar) con `storage_falso`; las relaciones se importan con el servicio
real.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.etiquetas import servicio
from app.modules.etiquetas.codigo import codigo_etiqueta
from app.modules.etiquetas.esquemas import EtiquetasIn
from app.modules.recepcion.esquemas import RelacionOut
from tests.conftest import StorageFalso
from tests.etiquetas.conftest import crear_cuenta_etiquetas, leer_etiquetas
from tests.recepcion.conftest import fila_csv, importar_relacion, principal


@pytest.fixture
def relacion(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_etiquetas: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> RelacionOut:
    """Relación ABIERTA: S1 con dos bultos sin código y P1 con un bulto de código propio «GEN-1»."""
    return importar_relacion(
        sesion_lucg, usuario_coordinador, cuenta_etiquetas, fila_csv("S1", 2), fila_csv("P1", 1, "GEN-1")
    )


def _imprimir(s: Session, usuario: uuid.UUID, clave: str | None = None, **datos: Any) -> bytes:
    return servicio.imprimir_etiquetas(
        s,
        principal=principal(usuario),
        datos=EtiquetasIn(**datos),
        clave=clave or str(uuid.uuid4()),
    )


def _auditoria(s: Session, cuenta: uuid.UUID) -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select envio_id, bulto_ids, motivo, lote, impreso_por, impreso_en from app.impresiones_etiqueta"
            " where cuenta_id = :c order by impreso_en, motivo"
        ),
        {"c": cuenta},
    ).mappings()
    return [dict(f) for f in filas]


def _bultos(s: Session, relacion_id: uuid.UUID) -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select rb.envio_id, rb.bulto_id, rb.posicion, rb.codigo_propio, e.guia_lucg, b.codigo"
            " from app.relacion_bultos rb join app.envios e on e.id = rb.envio_id"
            " join app.bultos b on b.id = rb.bulto_id"
            " where rb.relacion_id = :r order by e.guia_lucg, rb.posicion"
        ),
        {"r": relacion_id},
    ).mappings()
    return [dict(f) for f in filas]


def _codigos(pdf: bytes) -> list[str]:
    """Código de cada página; exige Code128 y QR con el mismo texto."""
    salida = []
    for leidos in leer_etiquetas(pdf, 203):
        code128 = {t for f, t in leidos if f == "Code128"}
        qr = {t for f, t in leidos if f == "QRCode"}
        assert len(code128) == 1 and code128 == qr, leidos
        salida.append(code128.pop())
    return salida


@contextmanager
def _error(codigo: str) -> Iterator[None]:
    with pytest.raises(ErrorDominio) as e:
        yield
    assert e.value.codigo == codigo


def _envio_sin_relacion(s: Session, cuenta: uuid.UUID) -> uuid.UUID:
    return uuid.UUID(
        str(
            s.execute(
                text("insert into app.envios (cuenta_id) values (:c) returning id"), {"c": cuenta}
            ).scalar()
        )
    )


def test_relacion_imprime_los_sin_codigo_y_audita_primera(
    sesion_lucg: Session, relacion: RelacionOut, cuenta_etiquetas: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    sin_codigo = [b for b in _bultos(sesion_lucg, relacion.id) if not b["codigo_propio"]]
    pdf = _imprimir(sesion_lucg, usuario_bodega, relacion_id=relacion.id)

    esperados = [codigo_etiqueta(b["guia_lucg"], b["posicion"]) for b in sin_codigo]
    assert _codigos(pdf) == esperados
    [fila] = _auditoria(sesion_lucg, cuenta_etiquetas)
    assert fila["motivo"] == "PRIMERA"
    assert fila["envio_id"] == sin_codigo[0]["envio_id"]
    assert sorted(fila["bulto_ids"]) == sorted(b["bulto_id"] for b in sin_codigo)
    assert fila["impreso_por"] == usuario_bodega


def test_reimpresion_con_otra_clave(
    sesion_lucg: Session, relacion: RelacionOut, cuenta_etiquetas: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    primero = _imprimir(sesion_lucg, usuario_bodega, relacion_id=relacion.id)
    segundo = _imprimir(sesion_lucg, usuario_bodega, relacion_id=relacion.id)

    assert _codigos(segundo) == _codigos(primero)
    motivos = [f["motivo"] for f in _auditoria(sesion_lucg, cuenta_etiquetas)]
    assert sorted(motivos) == ["PRIMERA", "REIMPRESION"]


def test_codigo_propio_sin_a_pedido_es_409(
    sesion_lucg: Session, relacion: RelacionOut, cuenta_etiquetas: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    generico = next(b for b in _bultos(sesion_lucg, relacion.id) if b["codigo_propio"])
    with _error("BULTO_CON_CODIGO_PROPIO"):
        _imprimir(
            sesion_lucg, usuario_bodega, envio_id=generico["envio_id"], bulto_ids=[generico["bulto_id"]]
        )
    assert _auditoria(sesion_lucg, cuenta_etiquetas) == []


def test_a_pedido_imprime_el_bulto_con_codigo_propio(
    sesion_lucg: Session, relacion: RelacionOut, cuenta_etiquetas: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    generico = next(b for b in _bultos(sesion_lucg, relacion.id) if b["codigo_propio"])
    pdf = _imprimir(
        sesion_lucg,
        usuario_bodega,
        envio_id=generico["envio_id"],
        bulto_ids=[generico["bulto_id"]],
        a_pedido=True,
    )

    assert _codigos(pdf) == [codigo_etiqueta(generico["guia_lucg"], 1)]
    [fila] = _auditoria(sesion_lucg, cuenta_etiquetas)
    assert fila["motivo"] == "A_PEDIDO"
    assert fila["bulto_ids"] == [generico["bulto_id"]]


def test_a_pedido_sin_bultos_es_invalido() -> None:
    with pytest.raises(ValidationError):
        EtiquetasIn(envio_id=uuid.uuid4(), a_pedido=True)
    with pytest.raises(ValidationError):
        EtiquetasIn(envio_id=uuid.uuid4(), relacion_id=uuid.uuid4())
    with pytest.raises(ValidationError):
        EtiquetasIn()


def test_bulto_de_otro_envio_no_se_encuentra(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    bultos = _bultos(sesion_lucg, relacion.id)
    generico = next(b for b in bultos if b["codigo_propio"])
    otro = next(b for b in bultos if not b["codigo_propio"])
    with _error("BULTO_NO_ENCONTRADO"):
        _imprimir(sesion_lucg, usuario_bodega, envio_id=generico["envio_id"], bulto_ids=[otro["bulto_id"]])


def test_cuenta_imile_es_409_sin_auditoria(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    envio = _envio_sin_relacion(sesion_lucg, cuenta_imile)
    with _error("CUENTA_CON_CONECTOR"):
        _imprimir(sesion_lucg, usuario_bodega, envio_id=envio)
    assert _auditoria(sesion_lucg, cuenta_imile) == []


def test_envio_sin_relacion_bultos_es_409(
    sesion_lucg: Session, cuenta_etiquetas: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    envio = _envio_sin_relacion(sesion_lucg, cuenta_etiquetas)
    with _error("SIN_BULTOS_POR_ETIQUETAR"):
        _imprimir(sesion_lucg, usuario_bodega, envio_id=envio)


def test_seleccion_vacia_es_409(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    generico = next(b for b in _bultos(sesion_lucg, relacion.id) if b["codigo_propio"])
    with _error("SIN_BULTOS_POR_ETIQUETAR"):
        _imprimir(sesion_lucg, usuario_bodega, envio_id=generico["envio_id"])


def test_envio_o_relacion_inexistente_es_404(sesion_lucg: Session, usuario_bodega: uuid.UUID) -> None:
    with _error("ENVIO_NO_ENCONTRADO"):
        _imprimir(sesion_lucg, usuario_bodega, envio_id=uuid.uuid4())
    with _error("RELACION_NO_ENCONTRADA"):
        _imprimir(sesion_lucg, usuario_bodega, relacion_id=uuid.uuid4())


@pytest.mark.parametrize(
    ("modalidad", "operador", "codigo"),
    [
        ("SERVICIO_PROPIO", None, "ETIQUETA_CRC_NO_DISPONIBLE"),
        ("SUBCONTRATISTA", None, "OPERADOR_RESPONSABLE_REQUERIDO"),
    ],
)
def test_contrato_sin_etiqueta_posible_no_escribe(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
    modalidad: str,
    operador: dict[str, Any] | None,
    codigo: str,
) -> None:
    cuenta = crear_cuenta_etiquetas(sesion_lucg, modalidad=modalidad, operador=operador)
    rel = importar_relacion(sesion_lucg, usuario_coordinador, cuenta, fila_csv("C1", 1))
    with _error(codigo):
        _imprimir(sesion_lucg, usuario_bodega, relacion_id=rel.id)
    assert _auditoria(sesion_lucg, cuenta) == []


def test_misma_clave_idempotente_mismos_bytes(
    sesion_lucg: Session, relacion: RelacionOut, cuenta_etiquetas: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    clave = str(uuid.uuid4())
    primero = _imprimir(sesion_lucg, usuario_bodega, clave, relacion_id=relacion.id)
    segundo = _imprimir(sesion_lucg, usuario_bodega, clave, relacion_id=relacion.id)

    assert segundo == primero
    filas = _auditoria(sesion_lucg, cuenta_etiquetas)
    assert len(filas) == 1


def test_lote_agrupa_envios_en_orden_de_guia(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_etiquetas: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    rel = importar_relacion(
        sesion_lucg, usuario_coordinador, cuenta_etiquetas, fila_csv("L1", 1), fila_csv("L2", 2)
    )
    bultos = _bultos(sesion_lucg, rel.id)
    pdf = _imprimir(sesion_lucg, usuario_bodega, relacion_id=rel.id)

    assert _codigos(pdf) == [codigo_etiqueta(b["guia_lucg"], b["posicion"]) for b in bultos]
    filas = _auditoria(sesion_lucg, cuenta_etiquetas)
    assert len(filas) == 2
    assert len({f["lote"] for f in filas}) == 1


def test_demasiadas_etiquetas(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(servicio, "MAX_ETIQUETAS_POR_PDF", 1)
    with _error("DEMASIADAS_ETIQUETAS"):
        _imprimir(sesion_lucg, usuario_bodega, relacion_id=relacion.id)
