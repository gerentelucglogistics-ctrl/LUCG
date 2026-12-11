"""Sobrantes, fotos, anulación de lecturas y estado de la sesión de recepción (D-08, D-09, D-10, D-14).

Corre en `sesion_lucg` (rollback al terminar) con `storage_falso`.
"""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.errores import CorreccionSinPermiso
from app.modules.envios.plazos import calcular_fecha_limite
from app.modules.recepcion import actas, lecturas
from app.modules.recepcion.errores import (
    BultoFueraDeRelacion,
    CodigoEsperado,
    FotoDemasiadoGrande,
    FotoInvalida,
    FotoNoEncontrada,
    LecturaEnActa,
    LecturaNoAnulable,
    RelacionNoAbierta,
    RelacionNoEncontrada,
)
from app.modules.recepcion.esquemas import DanoIn, LecturaOut, RelacionOut, SobranteCreadoOut
from tests.conftest import StorageFalso
from tests.fabricas import crear_contrato, crear_cuenta
from tests.recepcion.conftest import (
    JPEG,
    REGLAS_RELACION,
    fila_csv,
    importar_relacion,
    poner_foto,
    principal,
)

AHORA = datetime(2026, 12, 9, 16, 0, tzinfo=UTC)
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 60


@pytest.fixture
def relacion(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> RelacionOut:
    """Relación ABIERTA: N1 con un bulto y N2 con dos bultos."""
    return importar_relacion(
        sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("N1"), fila_csv("N2", 2)
    )


def _leer(s: Session, usuario: uuid.UUID, relacion_id: uuid.UUID, codigo: str, **kw: Any) -> LecturaOut:
    return lecturas.recibir(
        s,
        principal=principal(usuario),
        relacion_id=relacion_id,
        codigo=codigo,
        danado=kw.get("danado"),
        hora_dispositivo=kw.get("hora", AHORA),
    )


def _anular(
    s: Session, usuario: uuid.UUID, relacion_id: uuid.UUID, bulto_id: uuid.UUID | None, **kw: Any
) -> uuid.UUID:
    assert bulto_id is not None
    return lecturas.anular_lectura(
        s,
        principal=principal(usuario, kw.get("rol", "coordinador")),
        relacion_id=relacion_id,
        bulto_id=bulto_id,
        motivo="Lectura repetida por error",
        clave=kw.get("clave"),
    )


def _sobrante(s: Session, usuario: uuid.UUID, relacion_id: uuid.UUID, **kw: Any) -> SobranteCreadoOut:
    return lecturas.registrar_sobrante(
        s,
        principal=principal(usuario),
        relacion_id=relacion_id,
        codigo=kw.get("codigo", "SIN-RELACION-1"),
        observacion=kw.get("observacion", "Caja sin rótulo de la cuenta"),
        foto_id=kw.get("foto_id"),
        ahora=AHORA,
        clave=kw.get("clave"),
    )


def _contar(s: Session, sql: str, **params: Any) -> int:
    return int(s.execute(text(sql), params).scalar_one())


def _bulto(s: Session, bulto_id: uuid.UUID | None) -> dict[str, Any]:
    fila = s.execute(
        text(
            "select estado::text as estado, custodia_tipo::text as custodia_tipo, custodia_id"
            " from app.bultos where id = :b"
        ),
        {"b": bulto_id},
    ).mappings()
    return dict(fila.one())


# --- sobrantes ---------------------------------------------------------------------------------------


def test_sobrante_crea_novedad_sin_envio_ni_evento(
    sesion_lucg: Session, relacion: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    envios = "select count(*) from app.envios where cuenta_id = :c"
    eventos = "select count(*) from app.eventos where cuenta_id = :c"
    antes = (_contar(sesion_lucg, envios, c=cuenta_directo), _contar(sesion_lucg, eventos, c=cuenta_directo))

    s = _sobrante(sesion_lucg, usuario_bodega, relacion.id)

    assert s.codigo_leido == "SIN-RELACION-1"
    assert s.acta_id is None
    assert s.foto_id is None
    assert s.registrado_por == usuario_bodega
    assert s.registrado_en == AHORA
    assert s.avance.sobrantes == 1
    despues = (
        _contar(sesion_lucg, envios, c=cuenta_directo),
        _contar(sesion_lucg, eventos, c=cuenta_directo),
    )
    assert despues == antes
    estado = "select estado from app.relaciones where id = :r"
    assert sesion_lucg.execute(text(estado), {"r": relacion.id}).scalar_one() == "EN_RECEPCION"


def test_codigo_de_un_bulto_esperado_no_es_sobrante(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    """ME-05 (D-08): un sobrante es un código fuera de toda relación abierta de la cuenta."""
    primera = _leer(sesion_lucg, usuario_bodega, relacion.id, "N2#1")
    otra_vez = _leer(sesion_lucg, usuario_bodega, relacion.id, "N2#1")
    assert (otra_vez.resultado, otra_vez.admite_sobrante) == ("YA_RECIBIDO", False)
    assert primera.admite_sobrante is False
    for codigo in ("N2#1", "N2", "N1", primera.guia_lucg):
        assert codigo is not None
        with pytest.raises(CodigoEsperado):
            _sobrante(sesion_lucg, usuario_bodega, relacion.id, codigo=codigo)
    assert _leer(sesion_lucg, usuario_bodega, relacion.id, "N2").avance.sobrantes == 0


def test_lectura_de_mas_de_una_referencia_ya_recibida_admite_sobrante(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    """D-05: N lecturas reciben N bultos; la N+1 es una caja de más con la misma referencia."""
    for _ in range(2):
        _leer(sesion_lucg, usuario_bodega, relacion.id, "N2")
    de_mas = _leer(sesion_lucg, usuario_bodega, relacion.id, "N2")
    assert (de_mas.resultado, de_mas.admite_sobrante) == ("YA_RECIBIDO", True)
    assert _sobrante(sesion_lucg, usuario_bodega, relacion.id, codigo="N2").codigo_leido == "N2"


def test_codigo_desconocido_admite_sobrante(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    r = _leer(sesion_lucg, usuario_bodega, relacion.id, "NADA-QUE-VER")
    assert (r.resultado, r.admite_sobrante) == ("NO_ENCONTRADO", True)


def test_sobrante_con_foto_y_misma_clave_una_sola_novedad(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    foto = poner_foto(storage_falso, cuenta_directo)
    clave = str(uuid.uuid4())
    primero = _sobrante(sesion_lucg, usuario_bodega, relacion.id, foto_id=foto, clave=clave)
    segundo = _sobrante(sesion_lucg, usuario_bodega, relacion.id, foto_id=foto, clave=clave)
    assert segundo == primero
    assert primero.foto_id == foto
    novedades = "select count(*) from app.recepcion_novedades where relacion_id = :r"
    assert _contar(sesion_lucg, novedades, r=relacion.id) == 1


def test_mismo_codigo_con_otra_clave_devuelve_el_sobrante_pendiente(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    """Compuerta H2: cuatro toques (cuatro claves) sobre la misma caja dejaban cuatro SOBRANTE."""
    primero = _sobrante(sesion_lucg, usuario_bodega, relacion.id, clave=str(uuid.uuid4()))
    segundo = _sobrante(
        sesion_lucg, usuario_bodega, relacion.id, clave=str(uuid.uuid4()), observacion="Otra vez"
    )
    otro = _sobrante(
        sesion_lucg, usuario_bodega, relacion.id, codigo="SIN-RELACION-2", clave=str(uuid.uuid4())
    )

    assert primero.ya_registrado is False
    assert segundo.ya_registrado is True
    assert segundo.id == primero.id
    assert segundo.observacion == primero.observacion  # se devuelve el registrado, no se reescribe
    assert segundo.avance.sobrantes == 1
    assert otro.ya_registrado is False
    assert otro.avance.sobrantes == 2
    novedades = "select count(*) from app.recepcion_novedades where relacion_id = :r"
    assert _contar(sesion_lucg, novedades, r=relacion.id) == 2


def test_mismo_codigo_ya_en_acta_cuenta_otra_vez(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    """Un sobrante que ya quedó en un acta no bloquea registrar el mismo código para la complementaria."""
    primero = _sobrante(sesion_lucg, usuario_bodega, relacion.id)
    acta = actas.cerrar(
        sesion_lucg, principal=principal(usuario_bodega), relacion_id=relacion.id, ahora=AHORA
    )
    incluido = "select acta_id from app.recepcion_novedades where id = :i"
    assert sesion_lucg.execute(text(incluido), {"i": primero.id}).scalar_one() == acta.id

    segundo = _sobrante(sesion_lucg, usuario_bodega, relacion.id)
    assert segundo.ya_registrado is False
    assert segundo.id != primero.id
    assert segundo.acta_id is None


def test_sobrante_con_foto_inexistente_o_relacion_no_lista(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    with pytest.raises(FotoNoEncontrada):
        _sobrante(sesion_lucg, usuario_bodega, relacion.id, foto_id="a" * 64)
    sesion_lucg.execute(
        text("update app.relaciones set estado = 'IMPORTANDO' where id = :r"), {"r": relacion.id}
    )
    with pytest.raises(RelacionNoAbierta):
        _sobrante(sesion_lucg, usuario_bodega, relacion.id)


# --- fotos -------------------------------------------------------------------------------------------


def test_subir_foto_es_idempotente_por_contenido(
    sesion_lucg: Session, storage_falso: StorageFalso, relacion: RelacionOut, cuenta_directo: uuid.UUID
) -> None:
    datos = JPEG + b"foto"
    foto_id = lecturas.subir_foto(sesion_lucg, relacion_id=relacion.id, datos=datos)
    assert foto_id == hashlib.sha256(datos).hexdigest()
    assert storage_falso["evidencias", f"recepcion/{cuenta_directo}/{foto_id}.jpg"] == datos

    antes = len(storage_falso)
    assert lecturas.subir_foto(sesion_lucg, relacion_id=relacion.id, datos=datos) == foto_id
    assert len(storage_falso) == antes


def test_subir_foto_rechaza_png_y_demasiado_grande(
    sesion_lucg: Session, storage_falso: StorageFalso, relacion: RelacionOut
) -> None:
    antes = len(storage_falso)
    with pytest.raises(FotoInvalida) as e:
        lecturas.subir_foto(sesion_lucg, relacion_id=relacion.id, datos=PNG)
    assert e.value.status == 422
    with pytest.raises(FotoDemasiadoGrande) as e2:
        lecturas.subir_foto(sesion_lucg, relacion_id=relacion.id, datos=JPEG + b"\x00" * 600 * 1024)
    assert e2.value.status == 413
    assert len(storage_falso) == antes


def test_url_foto_solo_si_la_relacion_la_referencia(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    de_dano = poner_foto(storage_falso, cuenta_directo)
    de_sobrante = poner_foto(storage_falso, cuenta_directo)
    suelta = poner_foto(storage_falso, cuenta_directo)
    _leer(
        sesion_lucg,
        usuario_bodega,
        relacion.id,
        "N1",
        danado=DanoIn(causa="DANO", origen="EXTERNO", foto_id=de_dano),
    )
    _sobrante(sesion_lucg, usuario_bodega, relacion.id, foto_id=de_sobrante)

    for foto in (de_dano, de_sobrante):
        url = lecturas.url_foto(sesion_lucg, relacion_id=relacion.id, sha256=foto)
        assert f"/object/sign/evidencias/recepcion/{cuenta_directo}/{foto}.jpg" in url
    for foto in (suelta, "no-es-un-sha"):
        with pytest.raises(FotoNoEncontrada):
            lecturas.url_foto(sesion_lucg, relacion_id=relacion.id, sha256=foto)
    with pytest.raises(RelacionNoEncontrada):
        lecturas.url_foto(sesion_lucg, relacion_id=uuid.uuid4(), sha256=de_dano)


# --- anular ------------------------------------------------------------------------------------------


def test_anular_devuelve_el_bulto_a_por_recibir(
    sesion_lucg: Session,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    r = _leer(sesion_lucg, usuario_bodega, relacion.id, "N2")
    evento_id = _anular(sesion_lucg, usuario_coordinador, relacion.id, r.bulto_id)

    assert _bulto(sesion_lucg, r.bulto_id) == {
        "estado": "GUIA_CREADA",
        "custodia_tipo": "ALIADO",
        "custodia_id": None,
    }
    ev = (
        sesion_lucg.execute(text("select * from app.eventos where id = :id"), {"id": evento_id})
        .mappings()
        .one()
    )
    recepcion = sesion_lucg.execute(
        text("select id from app.eventos where bulto_id = :b and tipo = 'RECEPCION_ESCANEO'"),
        {"b": r.bulto_id},
    ).scalar_one()
    assert ev["tipo"] == "CORRECCION"
    assert ev["actor_id"] == usuario_coordinador
    assert ev["bulto_id"] == r.bulto_id
    assert ev["corrige_evento_id"] == recepcion
    assert ev["payload"]["estado_destino"] == "GUIA_CREADA"
    assert lecturas.estado_recepcion(sesion_lucg, relacion.id).avance.recibidos == 0
    # La siguiente lectura de la referencia vuelve a recibir ese mismo bulto (el primero por recibir).
    assert _leer(sesion_lucg, usuario_bodega, relacion.id, "N2").bulto_id == r.bulto_id


def test_anular_con_usuario_bodega_no_tiene_permiso(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    r = _leer(sesion_lucg, usuario_bodega, relacion.id, "N1")
    with pytest.raises(CorreccionSinPermiso) as e:
        _anular(sesion_lucg, usuario_bodega, relacion.id, r.bulto_id, rol="bodega")
    assert e.value.status == 403
    assert _bulto(sesion_lucg, r.bulto_id)["estado"] == "RECIBIDO_BODEGA"


def test_anular_lectura_en_acta_es_409(
    sesion_lucg: Session,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    r = _leer(sesion_lucg, usuario_bodega, relacion.id, "N1")
    acta = sesion_lucg.execute(
        text(
            "insert into app.actas_recepcion (cuenta_id, relacion_id, numero, tipo, contenido, huella,"
            " cerrada_por, cerrada_en) values (:c, :r, 1, 'PRINCIPAL', '{}', :h, :u, :ahora) returning id"
        ),
        {"c": cuenta_directo, "r": relacion.id, "h": "0" * 64, "u": usuario_coordinador, "ahora": AHORA},
    ).scalar_one()
    sesion_lucg.execute(
        text(
            "insert into app.acta_renglones (acta_id, cuenta_id, orden, tipo, bulto_id)"
            " values (:a, :c, 1, 'RECIBIDO', :b)"
        ),
        {"a": acta, "c": cuenta_directo, "b": r.bulto_id},
    )
    with pytest.raises(LecturaEnActa) as e:
        _anular(sesion_lucg, usuario_coordinador, relacion.id, r.bulto_id)
    assert e.value.status == 409


def test_anular_bulto_por_recibir_o_de_otra_relacion(
    sesion_lucg: Session,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    por_recibir = sesion_lucg.execute(
        text("select bulto_id from app.relacion_bultos where relacion_id = :r limit 1"), {"r": relacion.id}
    ).scalar_one()
    with pytest.raises(LecturaNoAnulable):
        _anular(sesion_lucg, usuario_coordinador, relacion.id, por_recibir)
    with pytest.raises(BultoFueraDeRelacion):
        _anular(sesion_lucg, usuario_coordinador, relacion.id, uuid.uuid4())
    sesion_lucg.execute(
        text("update app.relaciones set estado = 'FALLIDA' where id = :r"), {"r": relacion.id}
    )
    with pytest.raises(RelacionNoAbierta):
        _anular(sesion_lucg, usuario_coordinador, relacion.id, por_recibir)


def test_anular_misma_clave_una_sola_correccion(
    sesion_lucg: Session,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    r = _leer(sesion_lucg, usuario_bodega, relacion.id, "N1")
    clave = str(uuid.uuid4())
    primero = _anular(sesion_lucg, usuario_coordinador, relacion.id, r.bulto_id, clave=clave)
    segundo = _anular(sesion_lucg, usuario_coordinador, relacion.id, r.bulto_id, clave=clave)
    assert primero == segundo
    correcciones = "select count(*) from app.eventos where cuenta_id = :c and tipo = 'CORRECCION'"
    assert _contar(sesion_lucg, correcciones, c=cuenta_directo) == 1


def test_anular_todas_las_lecturas_y_recibir_otro_dia_fija_un_nuevo_plazo(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    usuario_bodega: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    """Nueva primera llegada (ADR-024 punto 11, transiciones.md): comportamiento documentado y fijado aquí.

    El plazo sale de la `hora_servidor` de cada primera llegada (D-06 de 2.3.1), nunca de la hora del
    dispositivo. Dentro de la transacción de prueba `clock_timestamp()` solo avanza microsegundos, así que la
    cuenta tiene un contrato con `plazo_corte: "horas"` (Pitfall 3 de 2.3.1): con corte a fin de día las dos
    llegadas darían el mismo plazo y la prueba no distinguiría «se recalculó» de «no se movió».
    """
    reglas = {**REGLAS_RELACION, "plazo_corte": "horas"}
    cuenta = crear_cuenta(sesion_lucg, f"Cuenta horas {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
    crear_contrato(sesion_lucg, cuenta, reglas)
    relacion = importar_relacion(sesion_lucg, usuario_coordinador, cuenta, fila_csv("N1"))
    dia_1 = datetime.now(UTC).replace(hour=15, minute=0, second=0, microsecond=0) - timedelta(days=5)
    dia_3 = dia_1 + timedelta(days=2)
    plazo = "select fecha_limite from app.envios where id = :e"
    recepciones = (
        "select hora_servidor from app.eventos where envio_id = :e and tipo = 'RECEPCION_ESCANEO'"
        " order by hora_servidor, id"
    )

    r = _leer(sesion_lucg, usuario_bodega, relacion.id, "N1", hora=dia_1)
    (primera,) = sesion_lucg.execute(text(recepciones), {"e": r.envio_id}).scalars()
    primer_plazo = calcular_fecha_limite(primera, reglas)
    assert sesion_lucg.execute(text(plazo), {"e": r.envio_id}).scalar_one() == primer_plazo
    _anular(sesion_lucg, usuario_coordinador, relacion.id, r.bulto_id)
    _leer(sesion_lucg, usuario_bodega, relacion.id, "N1", hora=dia_3)

    anterior, segunda = sesion_lucg.execute(text(recepciones), {"e": r.envio_id}).scalars()
    assert anterior == primera  # la lectura anulada sigue en app.eventos (regla 2)
    esperado = calcular_fecha_limite(segunda, reglas)
    assert esperado is not None and primer_plazo is not None
    assert esperado > primer_plazo
    assert esperado != calcular_fecha_limite(dia_3, reglas)
    assert sesion_lucg.execute(text(plazo), {"e": r.envio_id}).scalar_one() == esperado


# --- estado de la recepción --------------------------------------------------------------------------


def test_estado_recepcion_trae_avance_ultimas_20_y_sobrantes(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    rel = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("MUCHOS", 22))
    for _ in range(22):
        _leer(sesion_lucg, usuario_bodega, rel.id, "MUCHOS")
    _sobrante(sesion_lucg, usuario_bodega, rel.id)

    estado = lecturas.estado_recepcion(sesion_lucg, rel.id)

    assert estado.relacion.id == rel.id
    assert estado.relacion.estado == "EN_RECEPCION"
    assert (estado.avance.esperados, estado.avance.recibidos, estado.avance.sobrantes) == (22, 22, 1)
    assert len(estado.lecturas) == lecturas.ULTIMAS_LECTURAS
    # La más reciente primero; los bultos se reciben por (codigo, id) en orden de texto: el último es #9.
    assert estado.lecturas[0].codigo_bulto == "MUCHOS#9"
    assert estado.lecturas[0].posicion == "9 de 22"
    assert estado.lecturas[-1].codigo_bulto == "MUCHOS#11"
    assert estado.lecturas[0].estado_bulto == "RECIBIDO_BODEGA"
    assert estado.lecturas[0].actor_id == usuario_bodega
    assert estado.lecturas[0].hora_dispositivo == AHORA
    assert [s.codigo_leido for s in estado.sobrantes] == ["SIN-RELACION-1"]
    serializado = estado.model_dump_json()
    assert "Destinatario" not in serializado and "Calle" not in serializado


def test_estado_recepcion_de_relacion_inexistente(sesion_lucg: Session) -> None:
    with pytest.raises(RelacionNoEncontrada):
        lecturas.estado_recepcion(sesion_lucg, uuid.uuid4())
