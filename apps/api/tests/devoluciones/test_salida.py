"""La salida del lote de devolución y su correo (fase 4.1, D-09, D-13; ADR-035 §6 y §8; T-4.1-32..34).

El correo usa la cola del acta de recepción: aquí se comprueba que el del lote no arranca ningún plazo. Nunca
sale un correo real: `TransporteMemoria` y `storage_falso`.
"""

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sentry_sdk
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.core.correo import CorreoSinConfirmar, Mensaje, ProveedorCorreoNoDisponible, TransporteMemoria
from app.modules.recepcion import notificaciones
from tests.conftest import StorageFalso
from tests.envios.conftest import Actores
from tests.fabricas_bodega import crear_envio_bultos
from tests.fabricas_devoluciones import sembrar_lote, sembrar_por_devolver
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador
from tests.novedades.ayudas_consola import cuenta

AHORA = datetime(2026, 12, 24, 15, 0, tzinfo=UTC)
PDF = b"%PDF-1.7 acta de devolucion de prueba"
CORREOS = ("logistica@cuenta.example.test", "bodega@cuenta.example.test")
_FILA = text("select * from app.notificaciones where id = :i")
_LOTE = text("select numero, cuenta_id from app.lotes_devolucion where id = :l")

Lote = Callable[..., uuid.UUID]


@pytest.fixture
def lote(sesion_lucg: Session, actores: Actores, storage_falso: StorageFalso) -> Lote:
    """Lote de una cuenta nueva con `n` envíos de un bulto, en `estado`, con correos y PDF."""

    def _lote(
        estado: str = "CON_SALIDA",
        *,
        n: int = 1,
        correos: tuple[str, ...] = CORREOS,
        con_pdf: bool = True,
        nombre: str | None = None,
    ) -> uuid.UUID:
        s = sesion_lucg
        contexto_coordinador(s)
        c = cuenta(s)
        s.execute(
            text(
                "update app.cuentas set correos_notificacion = :m, nombre = coalesce(:n, nombre)"
                " where id = :c"
            ),
            {"c": c, "m": list(correos), "n": nombre},
        )
        bultos = []
        for _ in range(n):
            e = crear_envio_bultos(s, c, n=1, actores=actores)
            sembrar_por_devolver(s, e.envio_id, actores["coordinador"])
            bultos += e.bultos
        lote_id = sembrar_lote(s, c, bultos, estado, actor=actores["coordinador"])
        if con_pdf and estado not in ("ABIERTO", "ANULADO"):
            _poner_pdf(s, storage_falso, lote_id)
        return lote_id

    return _lote


def _poner_pdf(s: Session, storage_falso: StorageFalso, lote_id: uuid.UUID) -> None:
    ruta = f"devoluciones/actas/{lote_id}.pdf"
    storage_falso["actas", ruta] = PDF
    s.execute(
        text("update app.lotes_devolucion set pdf_ruta = :r, pdf_sha256 = repeat('0', 64) where id = :l"),
        {"l": lote_id, "r": ruta},
    )


def _datos(s: Session, lote_id: uuid.UUID) -> Any:
    contexto_coordinador(s)
    return s.execute(_LOTE, {"l": lote_id}).one()


def _crear(s: Session, lote_id: uuid.UUID) -> uuid.UUID:
    cuenta_id = _datos(s, lote_id).cuenta_id
    return notificaciones.crear_notificacion_lote(s, lote_id=lote_id, cuenta_id=cuenta_id)


def _fila(s: Session, nid: uuid.UUID) -> Any:
    contexto_coordinador(s)
    return s.execute(_FILA, {"i": nid}).one()


def _enviar(s: Session, nid: uuid.UUID, transporte: Any, ahora: datetime = AHORA) -> str | None:
    return notificaciones.enviar(s, nid, transporte=transporte, ahora=ahora)


class _Falla:
    """Transporte que falla siempre con `error`, guardando lo que iba a enviar."""

    def __init__(self, error: Exception) -> None:
        self.error = error
        self.mensajes: list[Mensaje] = []

    def enviar(self, mensaje: Mensaje, *, clave: str) -> str:
        self.mensajes.append(mensaje)
        raise self.error


@contextmanager
def _sentencias(s: Session) -> Iterator[list[str]]:
    """El SQL que ejecuta la sesión dentro del bloque."""
    vistas: list[str] = []

    def anotar(_con: Any, _cursor: Any, sql: str, *_resto: Any) -> None:
        vistas.append(sql)

    motor = s.connection().engine
    event.listen(motor, "before_cursor_execute", anotar)
    try:
        yield vistas
    finally:
        event.remove(motor, "before_cursor_execute", anotar)


# --- el correo del lote -----------------------------------------------------------------------------------

_TEXTOS = {
    "CON_SALIDA": (
        "Le informamos que salió la devolución n.º {n} de {c}, con 2 bultos de 2 envíos. El acta va adjunta"
        " en PDF. Por favor devuélvanos el acta firmada al recibir."
    ),
    "LISTO_PARA_RECOGER": (
        "La devolución n.º {n} de {c}, con 2 bultos de 2 envíos, está lista para recoger en la bodega de"
        " LUCG. El acta va adjunta en PDF."
    ),
}


@pytest.mark.parametrize("estado", list(_TEXTOS))
def test_correo_del_lote_segun_la_modalidad(sesion_lucg: Session, lote: Lote, estado: str) -> None:
    s = sesion_lucg
    lote_id = lote(estado, n=2, nombre=f"Aliado {uuid.uuid4().hex[:6]}")
    datos = _datos(s, lote_id)
    nombre = s.execute(
        text("select nombre from app.cuentas where id = :c"), {"c": datos.cuenta_id}
    ).scalar_one()
    nid = _crear(s, lote_id)
    transporte = TransporteMemoria()

    assert _enviar(s, nid, transporte) == "ENVIADA"

    [(clave, m)] = transporte.enviados
    assert clave == str(nid)
    assert m.para == CORREOS
    assert m.asunto == f"LUCG · Devolución n.º {datos.numero} · {nombre}"
    assert m.texto == _TEXTOS[estado].format(n=datos.numero, c=nombre) + "\n\nLUCG LOGISTICS\n"
    [adjunto] = m.adjuntos
    assert (adjunto.nombre, adjunto.datos) == (f"acta-devolucion-{datos.numero}.pdf", PDF)
    assert adjunto.mime == "application/pdf"
    for prohibido in ("24", "plazo", "objetar", "aceptad"):
        assert prohibido not in m.texto.replace(nombre, "").replace(str(datos.numero), "").lower()
    fila = _fila(s, nid)
    assert (fila.estado, fila.enviada_en, fila.acta_id) == ("ENVIADA", AHORA, None)


def test_correo_con_un_bulto_va_en_singular(sesion_lucg: Session, lote: Lote) -> None:
    nid = _crear(sesion_lucg, lote())
    transporte = TransporteMemoria()
    _enviar(sesion_lucg, nid, transporte)
    assert "con 1 bulto de 1 envío." in transporte.enviados[0][1].texto


@pytest.mark.parametrize("sin_confirmar", [False, True])
def test_enviar_uno_de_lote_no_toca_las_actas_de_recepcion(
    sesion_lucg: Session, lote: Lote, monkeypatch: pytest.MonkeyPatch, sin_confirmar: bool
) -> None:
    nid = _crear(sesion_lucg, lote())
    avisos: list[str] = []
    monkeypatch.setattr(sentry_sdk, "capture_message", lambda m, **_kw: avisos.append(m))
    transporte: Any = _Falla(CorreoSinConfirmar()) if sin_confirmar else TransporteMemoria()

    with _sentencias(sesion_lucg) as sql:
        assert _enviar(sesion_lucg, nid, transporte) == "ENVIADA"

    assert sql and not [q for q in sql if "actas_recepcion" in q]
    esperado = ["devoluciones: notificación del lote enviada sin confirmar (clave ya usada)"]
    assert avisos == (esperado if sin_confirmar else [])


def test_sin_pdf_sigue_pendiente_sin_contar_intento(sesion_lucg: Session, lote: Lote) -> None:
    nid = _crear(sesion_lucg, lote(con_pdf=False))
    transporte = TransporteMemoria()

    assert _enviar(sesion_lucg, nid, transporte) == "PENDIENTE"

    fila = _fila(sesion_lucg, nid)
    assert (fila.intentos, fila.siguiente_intento_en, transporte.enviados) == (0, None, [])


def test_proveedor_caido_reintenta_y_el_cuerpo_no_cambia(sesion_lucg: Session, lote: Lote) -> None:
    s = sesion_lucg
    lote_id = lote("LISTO_PARA_RECOGER")
    nid = _crear(s, lote_id)
    caido = _Falla(ProveedorCorreoNoDisponible())

    assert _enviar(s, nid, caido) == "PENDIENTE"
    fila = _fila(s, nid)
    espera = timedelta(minutes=notificaciones.ESPERAS[0])
    assert (fila.intentos, fila.siguiente_intento_en) == (1, AHORA + espera)

    # Entre un intento y otro el lote sale y la cuenta cambia de nombre: el correo sigue siendo el mismo.
    contexto_coordinador(s)
    s.execute(
        text("update app.lotes_devolucion set estado = 'CON_SALIDA', salida_en = now() where id = :l"),
        {"l": lote_id},
    )
    s.execute(
        text("update app.cuentas set nombre = :n where id = :c"),
        {"c": _datos(s, lote_id).cuenta_id, "n": f"Otro nombre {uuid.uuid4().hex[:6]}"},
    )
    transporte = TransporteMemoria()
    assert _enviar(s, nid, transporte, AHORA + espera) == "ENVIADA"
    assert transporte.enviados[0][1] == caido.mensajes[0]


def test_el_nombre_de_la_cuenta_no_inyecta_cabeceras_ni_html(sesion_lucg: Session, lote: Lote) -> None:
    nid = _crear(sesion_lucg, lote(nombre=f"Aliado\r\nBcc: x@y.test <b>{uuid.uuid4().hex[:6]}</b>"))
    transporte = TransporteMemoria()
    _enviar(sesion_lucg, nid, transporte)
    [(_, m)] = transporte.enviados
    assert "\r" not in m.asunto and "\n" not in m.asunto
    assert "<b>" not in m.html and "&lt;b&gt;" in m.html


def test_cuenta_sin_a_quien_avisar_nace_fallida(sesion_lucg: Session, lote: Lote) -> None:
    fila = _fila(sesion_lucg, _crear(sesion_lucg, lote(correos=())))
    assert (fila.estado, fila.codigo_error, fila.destinatarios) == ("FALLIDA", "SIN_DESTINATARIOS", [])
