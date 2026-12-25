"""La salida del lote de devolución y su correo (fase 4.1, D-09, D-13; ADR-035 §6 y §8; T-4.1-32..34).

El correo usa la cola del acta de recepción: aquí se comprueba que el del lote no arranca ningún plazo. Nunca
sale un correo real: `TransporteMemoria` y `storage_falso`.
"""

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import sentry_sdk
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.core.correo import (
    CorreoRechazado,
    CorreoSinConfirmar,
    Mensaje,
    ProveedorCorreoNoDisponible,
    TransporteMemoria,
)
from app.modules.devoluciones import router as router_devoluciones
from app.modules.envios.estados import EstadoOperativo
from app.modules.recepcion import notificaciones
from tests.conftest import StorageFalso
from tests.envios.conftest import Actores
from tests.fabricas_bodega import crear_envio_bultos
from tests.fabricas_devoluciones import llevar_bulto, sembrar_lote, sembrar_por_devolver
from tests.hojas_ruta.ayudas_ruta import contexto_coordinador
from tests.inventario.conftest import Cabeceras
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
        "La devolución n.º {n} de {c}, con 2 bultos de 2 envíos, quedó lista para recoger en la bodega de"
        " LUCG. El acta va adjunta en PDF. Si ya la recogió, este correo es solo para enviarle el acta."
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


def test_reenviado_despues_de_la_recogida_no_dice_que_sigue_por_recoger(
    sesion_lucg: Session, lote: Lote
) -> None:
    """IN-02: la cuenta no tenía correos, recogió y después se reenvía el aviso."""
    s = sesion_lucg
    lote_id = lote("LISTO_PARA_RECOGER")
    contexto_coordinador(s)
    s.execute(
        text("update app.lotes_devolucion set estado = 'CON_SALIDA', salida_en = now() where id = :l"),
        {"l": lote_id},
    )
    transporte = TransporteMemoria()
    assert _enviar(s, _crear(s, lote_id), transporte) == "ENVIADA"
    texto = transporte.enviados[0][1].texto
    assert "está lista para recoger" not in texto
    assert "Si ya la recogió, este correo es solo para enviarle el acta." in texto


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


# --- registrar la salida ----------------------------------------------------------------------------------

URL = "/api/v1/devoluciones/lotes"
_EVENTOS = text(
    "select v.id, v.tipo, b.estado::text, e.custodia_tipo::text from app.lote_devolucion_bultos x"
    " join app.bultos b on b.id = x.bulto_id join app.envios e on e.id = x.envio_id"
    " join app.eventos v on v.envio_id = x.envio_id where x.lote_id = :l order by v.id"
)
RECOGE = {"modalidad": "CUENTA_RECOGE"}

Post = Callable[..., httpx.Response]


@pytest.fixture
def encoladas(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    """Lo que las rutas mandan a la cola (la API de las pruebas no la abre)."""
    vistas: list[uuid.UUID] = []

    async def _encolar(nid: uuid.UUID) -> bool:
        vistas.append(nid)
        return True

    monkeypatch.setattr(router_devoluciones, "encolar_notificacion_async", _encolar)
    return vistas


@pytest.fixture
def pedir(
    api: TestClient, cabeceras: Cabeceras, sesion_lucg: Session, encoladas: list[uuid.UUID]
) -> Iterator[Post]:
    """POST a `.../lotes/{id}/{ruta}`; con `ruta` vacía, GET de la ficha."""
    from app.main import app

    app.dependency_overrides[router_devoluciones.sesion_sin_transaccion] = lambda: sesion_lucg

    def _pedir(
        lote_id: uuid.UUID,
        ruta: str = "salida",
        datos: dict[str, Any] | None = None,
        *,
        rol: str = "bodega",
        clave: str = "",
    ) -> httpx.Response:
        if not ruta:
            r: httpx.Response = api.get(f"{URL}/{lote_id}", headers=cabeceras(rol, None))
        else:
            r = api.post(f"{URL}/{lote_id}/{ruta}", json=datos, headers=cabeceras(rol, clave))
        return r

    try:
        yield _pedir
    finally:
        app.dependency_overrides.pop(router_devoluciones.sesion_sin_transaccion, None)


def _ahora(despues: timedelta = timedelta()) -> str:
    return (datetime.now(UTC) + despues).isoformat()


def _envia(**campos: Any) -> dict[str, Any]:
    return {"modalidad": "LUCG_ENVIA", "salida_en": _ahora(), **campos}


def _notificaciones(s: Session, lote_id: uuid.UUID) -> list[Any]:
    contexto_coordinador(s)
    sql = "select * from app.notificaciones where lote_devolucion_id = :l"
    return list(s.execute(text(sql), {"l": lote_id}).all())


def _lote_guardado(s: Session, lote_id: uuid.UUID) -> Any:
    contexto_coordinador(s)
    return s.execute(text("select * from app.lotes_devolucion where id = :l"), {"l": lote_id}).one()


def _eventos(s: Session, lote_id: uuid.UUID) -> list[Any]:
    contexto_coordinador(s)
    return list(s.execute(_EVENTOS, {"l": lote_id}).all())


def _ficha(pedir: Post, lote_id: uuid.UUID) -> dict[str, Any]:
    r = pedir(lote_id, "")
    assert r.status_code == 200, r.text
    cuerpo: dict[str, Any] = r.json()
    return cuerpo


def test_lucg_envia_deja_el_lote_con_salida_y_una_notificacion(
    sesion_lucg: Session, lote: Lote, pedir: Post, encoladas: list[uuid.UUID]
) -> None:
    s = sesion_lucg
    lote_id = lote("CERRADO")
    antes = _eventos(s, lote_id)
    datos = _envia(transportador=" Carga Rápida ", placa="ABC123", guia_transportador="G-9")
    clave = str(uuid.uuid4())

    r = pedir(lote_id, datos=datos, clave=clave)

    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "CON_SALIDA"
    fila = _lote_guardado(s, lote_id)
    assert (fila.modalidad, fila.transportador, fila.placa, fila.guia_transportador) == (
        "LUCG_ENVIA",
        "Carga Rápida",
        "ABC123",
        "G-9",
    )
    assert fila.salida_en == datetime.fromisoformat(datos["salida_en"])
    assert fila.salida_registrada_por is not None
    [n] = _notificaciones(s, lote_id)
    assert (n.estado, encoladas) == ("PENDIENTE", [n.id])
    # D-09: ni evento nuevo ni cambio de custodia.
    assert antes and _eventos(s, lote_id) == antes

    # La misma clave: la misma respuesta, sin otra notificación ni otro encolado.
    repetida = pedir(lote_id, datos=datos, clave=clave)
    assert (repetida.status_code, repetida.json()) == (200, r.json())
    assert len(_notificaciones(s, lote_id)) == 1 and encoladas == [n.id]

    contexto_coordinador(s)
    [auditado] = s.execute(
        text(
            "select valor_nuevo from app.auditoria where accion = 'LOTE_DEVOLUCION_SALIDA' and objeto_id = :l"
        ),
        {"l": lote_id},
    ).scalars()
    assert set(auditado) == {"estado", "modalidad", "hora"}  # el transportador puede ser una persona


def test_la_cuenta_recoge_primero_queda_listo_y_la_salida_no_avisa_otra_vez(
    sesion_lucg: Session, lote: Lote, pedir: Post, encoladas: list[uuid.UUID]
) -> None:
    s = sesion_lucg
    lote_id = lote("CERRADO")
    antes = _eventos(s, lote_id)

    r = pedir(lote_id, datos=RECOGE)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "LISTO_PARA_RECOGER"
    fila = _lote_guardado(s, lote_id)
    assert fila.listo_en is not None and fila.salida_en is None
    assert len(_notificaciones(s, lote_id)) == 1 and len(encoladas) == 1

    r = pedir(lote_id, datos={**RECOGE, "salida_en": _ahora()})
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "CON_SALIDA"
    fila = _lote_guardado(s, lote_id)
    assert fila.modalidad == "CUENTA_RECOGE" and fila.salida_en is not None
    assert len(_notificaciones(s, lote_id)) == 1 and len(encoladas) == 1
    assert _eventos(s, lote_id) == antes


@pytest.mark.parametrize(
    "datos",
    [
        {"modalidad": "LUCG_ENVIA"},
        {**RECOGE, "transportador": "Alguien"},
        {**RECOGE, "placa": "ABC123"},
        {**RECOGE, "guia_transportador": "G-1"},
        {},
        {"modalidad": "LUCG_ENVIA", "salida_en": "2026-12-24T10:00:00"},
        {**RECOGE, "otro": 1},
        {"modalidad": "LUCG_ENVIA", "salida_en": "2026-12-24T10:00:00Z", "transportador": "x" * 121},
        {"modalidad": "LUCG_ENVIA", "salida_en": "2026-12-24T10:00:00Z", "placa": "x" * 11},
        {"modalidad": "LUCG_ENVIA", "salida_en": "2026-12-24T10:00:00Z", "guia_transportador": "x" * 61},
    ],
)
def test_datos_de_salida_invalidos(
    sesion_lucg: Session, lote: Lote, pedir: Post, datos: dict[str, Any]
) -> None:
    lote_id = lote("CERRADO")
    assert pedir(lote_id, datos=datos).status_code == 422
    assert _notificaciones(sesion_lucg, lote_id) == []


@pytest.mark.parametrize(
    ("estado", "modalidad", "despues"),
    [
        ("CERRADO", "CUENTA_RECOGE", timedelta()),  # primero se deja listo, sin hora
        ("LISTO_PARA_RECOGER", "CUENTA_RECOGE", None),
        ("CERRADO", "LUCG_ENVIA", timedelta(minutes=6)),
        ("CERRADO", "LUCG_ENVIA", timedelta(days=-1)),
    ],
)
def test_hora_de_salida_invalida(
    sesion_lucg: Session, lote: Lote, pedir: Post, estado: str, modalidad: str, despues: timedelta | None
) -> None:
    lote_id = lote(estado)
    hora = {} if despues is None else {"salida_en": _ahora(despues)}
    r = pedir(lote_id, datos={"modalidad": modalidad, **hora})
    assert (r.status_code, r.json()["title"]) == (422, "HORA_SALIDA_INVALIDA"), r.text
    assert r.json()["extra"] == {"campo": "salida_en"}
    assert _lote_guardado(sesion_lucg, lote_id).estado == estado


@pytest.mark.parametrize(
    ("minutos", "status"),
    [(-1, 422), (0, 200)],
    ids=["el minuto anterior al cierre", "el mismo minuto del cierre"],
)
def test_la_hora_se_compara_al_minuto_con_el_cierre(
    sesion_lucg: Session, lote: Lote, pedir: Post, minutos: int, status: int
) -> None:
    lote_id = lote("CERRADO")
    cerrado = _lote_guardado(sesion_lucg, lote_id).cerrado_en
    hora = cerrado.replace(second=0, microsecond=0) + timedelta(minutes=minutos)
    r = pedir(lote_id, datos={"modalidad": "LUCG_ENVIA", "salida_en": hora.isoformat()})
    assert r.status_code == status, r.text


@pytest.mark.parametrize(("minutos", "status"), [(-1, 422), (0, 200)], ids=["antes", "el mismo minuto"])
def test_la_recogida_no_es_anterior_a_que_quedara_listo(
    sesion_lucg: Session, lote: Lote, pedir: Post, minutos: int, status: int
) -> None:
    """IN-03: la hora de la recogida ya no se puede corregir. «Listo» va 3 minutos adelante, dentro del margen
    del reloj, porque el cierre de la fábrica es de ahora."""
    s = sesion_lucg
    lote_id = lote("CERRADO")
    listo = datetime.now(UTC) + timedelta(minutes=3)
    contexto_coordinador(s)
    s.execute(
        text(
            "update app.lotes_devolucion set estado = 'LISTO_PARA_RECOGER', modalidad = 'CUENTA_RECOGE',"
            " listo_en = :en where id = :l"
        ),
        {"l": lote_id, "en": listo},
    )
    hora = listo.replace(second=0, microsecond=0) + timedelta(minutes=minutos)
    r = pedir(lote_id, datos={**RECOGE, "salida_en": hora.isoformat()})
    assert r.status_code == status, r.text


def test_una_hora_apenas_adelantada_se_acepta(lote: Lote, pedir: Post) -> None:
    r = pedir(lote("CERRADO"), datos=_envia(salida_en=_ahora(timedelta(minutes=4))))
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("caso", ["ABIERTO", "ANULADO", "CON_SALIDA", "sin nada pendiente", "ya listo"])
def test_salida_no_permitida(
    sesion_lucg: Session, actores: Actores, lote: Lote, pedir: Post, caso: str
) -> None:
    s = sesion_lucg
    if caso == "sin nada pendiente":
        lote_id = lote("CERRADO")
        contexto_coordinador(s)
        fila = s.execute(
            text("select envio_id, bulto_id from app.lote_devolucion_bultos where lote_id = :l"),
            {"l": lote_id},
        ).one()
        llevar_bulto(s, actores, fila.envio_id, fila.bulto_id, EstadoOperativo.ENTREGADO)
    else:
        # «ya listo»: la modalidad no cambia a envío con transportador.
        lote_id = lote("LISTO_PARA_RECOGER" if caso == "ya listo" else caso)

    r = pedir(lote_id, datos=_envia())

    assert (r.status_code, r.json()["title"]) == (409, "SALIDA_NO_PERMITIDA"), r.text
    assert _notificaciones(s, lote_id) == []


def test_salida_de_un_lote_inexistente_y_sin_permiso(lote: Lote, pedir: Post) -> None:
    r = pedir(uuid.uuid4(), datos=RECOGE)
    assert (r.status_code, r.json()["title"]) == (404, "LOTE_NO_ENCONTRADO")
    assert pedir(lote("CERRADO"), datos=RECOGE, rol="repartidor").status_code == 403


# --- la ficha ---------------------------------------------------------------------------------------------


def test_la_ficha_muestra_la_salida_y_el_correo_sin_direcciones(lote: Lote, pedir: Post) -> None:
    lote_id = lote("CERRADO")
    ficha = _ficha(pedir, lote_id)
    assert (ficha["salida"], ficha["correo"]) == (None, None)
    assert ficha["acciones_permitidas"] == ["REGISTRAR_SALIDA", "EDITAR_REFERENCIA"]

    assert pedir(lote_id, datos=RECOGE).status_code == 200
    r = pedir(lote_id, "")
    ficha = r.json()
    assert ficha["acciones_permitidas"] == ["REGISTRAR_SALIDA", "EDITAR_REFERENCIA"]
    assert ficha["salida"]["modalidad"] == "CUENTA_RECOGE"
    assert ficha["salida"]["listo_en"] and ficha["salida"]["salida_en"] is None
    assert ficha["salida"]["registrada_por_nombre"] is None
    assert ficha["correo"] == {
        "estado": "PENDIENTE",
        "enviada_en": None,
        "codigo_error": None,
        "destinatarios": 2,
        "sin_correos": False,
    }
    assert "example.test" not in r.text

    assert pedir(lote_id, datos={**RECOGE, "salida_en": _ahora()}).status_code == 200
    ficha = _ficha(pedir, lote_id)
    assert ficha["acciones_permitidas"] == ["CONFIRMAR_RECIBO", "EDITAR_REFERENCIA"]
    assert ficha["salida"]["salida_en"] and ficha["salida"]["registrada_por_nombre"]


# --- reenviar el correo -----------------------------------------------------------------------------------


def test_reenviar_crea_una_notificacion_solo_si_todas_fallaron(
    sesion_lucg: Session, lote: Lote, pedir: Post, encoladas: list[uuid.UUID]
) -> None:
    s = sesion_lucg
    lote_id = lote("CERRADO")
    assert pedir(lote_id, datos=_envia()).status_code == 200
    [primera] = _notificaciones(s, lote_id)

    # Con una en curso, la devuelve sin crear otra.
    r = pedir(lote_id, "notificacion", rol="coordinador")
    assert (r.status_code, r.json()) == (201, {"id": str(primera.id), "lote_id": str(lote_id)})
    assert len(_notificaciones(s, lote_id)) == 1

    assert _enviar(s, primera.id, _Falla(CorreoRechazado())) == "FALLIDA"
    ficha = _ficha(pedir, lote_id)
    assert ficha["correo"]["estado"] == "FALLIDA" and ficha["correo"]["sin_correos"] is False
    assert ficha["acciones_permitidas"] == ["CONFIRMAR_RECIBO", "REENVIAR_CORREO", "EDITAR_REFERENCIA"]

    assert pedir(lote_id, "notificacion", rol="bodega").status_code == 403

    encoladas.clear()
    clave = str(uuid.uuid4())
    r = pedir(lote_id, "notificacion", rol="coordinador", clave=clave)
    assert r.status_code == 201, r.text
    nueva = uuid.UUID(r.json()["id"])
    assert nueva != primera.id and encoladas == [nueva]
    repetida = pedir(lote_id, "notificacion", rol="coordinador", clave=clave)
    assert (repetida.json(), encoladas) == (r.json(), [nueva])
    assert len(_notificaciones(s, lote_id)) == 2
    ficha = _ficha(pedir, lote_id)
    assert ficha["correo"]["estado"] == "PENDIENTE"
    assert ficha["acciones_permitidas"] == ["CONFIRMAR_RECIBO", "EDITAR_REFERENCIA"]

    assert _enviar(s, nueva, TransporteMemoria()) == "ENVIADA"
    r = pedir(lote_id, "notificacion", rol="coordinador")
    assert (r.status_code, r.json()["title"]) == (409, "NOTIFICACION_YA_ENVIADA")


def test_reenviar_sin_correos_en_la_cuenta(lote: Lote, pedir: Post) -> None:
    lote_id = lote("CERRADO", correos=())
    assert pedir(lote_id, datos=RECOGE).status_code == 200
    assert _ficha(pedir, lote_id)["correo"] == {
        "estado": "FALLIDA",
        "enviada_en": None,
        "codigo_error": "SIN_DESTINATARIOS",
        "destinatarios": 0,
        "sin_correos": True,
    }
    r = pedir(lote_id, "notificacion", rol="coordinador")
    assert (r.status_code, r.json()["title"]) == (409, "SIN_DESTINATARIOS")


@pytest.mark.parametrize("estado", ["ABIERTO", "CERRADO", "ANULADO"])
def test_reenviar_antes_de_la_salida(sesion_lucg: Session, lote: Lote, pedir: Post, estado: str) -> None:
    lote_id = lote(estado)
    r = pedir(lote_id, "notificacion", rol="coordinador")
    assert (r.status_code, r.json()["title"]) == (409, "LOTE_SIN_SALIDA")
    assert _notificaciones(sesion_lucg, lote_id) == []


def test_reenviar_de_un_lote_inexistente(pedir: Post) -> None:
    r = pedir(uuid.uuid4(), "notificacion", rol="coordinador")
    assert (r.status_code, r.json()["title"]) == (404, "LOTE_NO_ENCONTRADO")
