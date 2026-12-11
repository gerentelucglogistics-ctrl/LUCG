"""Recepción por escaneo: cada lectura recibe un bulto o explica por qué no (D-05, D-07, D-09; R31).

Corre en `sesion_lucg` (rollback al terminar) con `storage_falso`. Las relaciones se importan con el servicio
real (CSV sintético) y los eventos solo los escribe `registrar_evento`.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import fijar_contexto
from app.core.errors import ErrorDominio
from app.modules.envios.esquemas import DatosEnvioNuevo, EventoNuevo
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.recepcion import actas, lecturas
from app.modules.recepcion.errores import (
    CausaInvalida,
    FotoNoEncontrada,
    FotoObligatoria,
    OrigenInvalido,
    RelacionNoAbierta,
    RelacionNoEncontrada,
)
from app.modules.recepcion.esquemas import DanoIn, LecturaOut, RelacionOut
from app.modules.recepcion.relaciones import avance
from tests.conftest import StorageFalso
from tests.fabricas import BODEGA_PRINCIPAL
from tests.recepcion.conftest import fila_csv, importar_relacion, poner_foto, principal

HORA = datetime(2026, 12, 9, 14, 30, tzinfo=UTC)


def _leer(
    s: Session,
    usuario: uuid.UUID,
    relacion: RelacionOut | uuid.UUID,
    codigo: str,
    *,
    danado: DanoIn | None = None,
    clave: str | None = None,
    hora: datetime = HORA,
) -> LecturaOut:
    relacion_id = relacion.id if isinstance(relacion, RelacionOut) else relacion
    return lecturas.recibir(
        s,
        principal=principal(usuario),
        relacion_id=relacion_id,
        codigo=codigo,
        danado=danado,
        hora_dispositivo=hora,
        clave=clave,
    )


def _bulto(s: Session, cuenta: uuid.UUID, codigo: str) -> dict[str, Any]:
    fila = (
        s.execute(
            text(
                "select id, estado::text as estado, custodia_tipo::text as custodia_tipo, custodia_id"
                " from app.bultos where cuenta_id = :c and codigo = :v"
            ),
            {"c": cuenta, "v": codigo},
        )
        .mappings()
        .one()
    )
    return dict(fila)


def _eventos(s: Session, cuenta: uuid.UUID, tipo: str) -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select e.*, b.codigo from app.eventos e left join app.bultos b on b.id = e.bulto_id"
            " where e.cuenta_id = :c and e.tipo::text = :t order by e.hora_servidor"
        ),
        {"c": cuenta, "t": tipo},
    ).mappings()
    return [dict(f) for f in filas]


def _estado_relacion(s: Session, relacion_id: uuid.UUID) -> str:
    return str(
        s.execute(text("select estado from app.relaciones where id = :id"), {"id": relacion_id}).scalar_one()
    )


def _dano(foto: str | None, causa: str = "DANO", origen: str = "EXTERNO") -> DanoIn:
    return DanoIn(causa=causa, origen=origen, foto_id=foto, observacion="Caja aplastada")


@pytest.fixture
def relacion(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> RelacionOut:
    """Relación ABIERTA: P1 con un bulto de código propio C-1 y R2 con tres bultos sin código."""
    return importar_relacion(
        sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("P1", 1, "C-1"), fila_csv("R2", 3)
    )


def test_recibir_por_codigo_de_bulto(
    sesion_lucg: Session, relacion: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    assert relacion.estado == "ABIERTA"
    r = _leer(sesion_lucg, usuario_bodega, relacion, "  C-1  ")

    assert r.resultado == "RECIBIDO"
    assert r.codigo_bulto == "C-1"
    assert r.posicion == "1 de 1"
    assert r.relacion_id == relacion.id
    assert r.guia_lucg is not None
    assert (r.avance.esperados, r.avance.recibidos, r.avance.faltantes) == (4, 1, 3)
    bulto = _bulto(sesion_lucg, cuenta_directo, "C-1")
    assert bulto["estado"] == "RECIBIDO_BODEGA"
    assert (bulto["custodia_tipo"], bulto["custodia_id"]) == ("BODEGA", BODEGA_PRINCIPAL)
    (ev,) = _eventos(sesion_lucg, cuenta_directo, "RECEPCION_ESCANEO")
    assert ev["actor_tipo"] == "USUARIO"
    assert ev["actor_id"] == usuario_bodega
    assert ev["hora_dispositivo"] == HORA
    assert ev["ubicacion_id"] == BODEGA_PRINCIPAL
    assert ev["bulto_id"] == r.bulto_id
    assert ev["payload"] == {"relacion_id": str(relacion.id)}
    assert _estado_relacion(sesion_lucg, relacion.id) == "EN_RECEPCION"


def test_referencia_recibe_los_bultos_en_orden_y_luego_ya_recibido(
    sesion_lucg: Session, relacion: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    recibidos = [_leer(sesion_lucg, usuario_bodega, relacion, "R2") for _ in range(3)]
    assert [r.resultado for r in recibidos] == ["RECIBIDO"] * 3
    assert [r.codigo_bulto for r in recibidos] == ["R2#1", "R2#2", "R2#3"]
    assert [r.posicion for r in recibidos] == ["1 de 3", "2 de 3", "3 de 3"]
    assert len({r.bulto_id for r in recibidos}) == 3

    cuarta = _leer(sesion_lucg, usuario_bodega, relacion, "R2")
    assert cuarta.resultado == "YA_RECIBIDO"
    assert cuarta.bulto_id is None
    assert cuarta.envio_id == recibidos[0].envio_id
    assert len(_eventos(sesion_lucg, cuenta_directo, "RECEPCION_ESCANEO")) == 3


def test_releer_un_codigo_de_bulto_es_ya_recibido_sin_evento(
    sesion_lucg: Session, relacion: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    _leer(sesion_lucg, usuario_bodega, relacion, "C-1")
    r = _leer(sesion_lucg, usuario_bodega, relacion, "C-1")
    assert r.resultado == "YA_RECIBIDO"
    assert r.codigo_bulto == "C-1"
    assert len(_eventos(sesion_lucg, cuenta_directo, "RECEPCION_ESCANEO")) == 1


def test_guia_lucg_recibe_el_primer_bulto_por_recibir(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    primera = _leer(sesion_lucg, usuario_bodega, relacion, "R2")
    assert primera.guia_lucg is not None
    r = _leer(sesion_lucg, usuario_bodega, relacion, primera.guia_lucg)
    assert (r.resultado, r.codigo_bulto) == ("RECIBIDO", "R2#2")


def test_danado_tras_leer_la_referencia_solo_marca_ese_bulto(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """T-2.3-85: la consola reenvía con el codigo_bulto de la respuesta; solo ese bulto queda dañado."""
    primera = _leer(sesion_lucg, usuario_bodega, relacion, "R2")
    assert primera.codigo_bulto == "R2#1"
    foto = poner_foto(storage_falso, cuenta_directo)

    r = _leer(sesion_lucg, usuario_bodega, relacion, primera.codigo_bulto, danado=_dano(foto))

    assert r.resultado == "DANO_REGISTRADO"
    assert r.bulto_id == primera.bulto_id
    assert _bulto(sesion_lucg, cuenta_directo, "R2#1")["estado"] == "CON_DIFERENCIA_RECEPCION"
    assert _bulto(sesion_lucg, cuenta_directo, "R2#2")["estado"] == "GUIA_CREADA"
    assert _bulto(sesion_lucg, cuenta_directo, "R2#3")["estado"] == "GUIA_CREADA"
    assert len(_eventos(sesion_lucg, cuenta_directo, "RECEPCION_ESCANEO")) == 1
    (dif,) = _eventos(sesion_lucg, cuenta_directo, "DIFERENCIA_RECEPCION")
    assert dif["codigo"] == "R2#1"
    assert r.avance.danados == 1


def test_danado_de_un_bulto_recibido_antes_de_otras_lecturas(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """Compuerta H2: «Marcar dañado» desde «Últimas lecturas» después de leer otros bultos."""
    primera = _leer(sesion_lucg, usuario_bodega, relacion, "C-1")
    _leer(sesion_lucg, usuario_bodega, relacion, "R2")
    foto = poner_foto(storage_falso, cuenta_directo)

    r = _leer(sesion_lucg, usuario_bodega, relacion, "C-1", danado=_dano(foto))

    assert (r.resultado, r.bulto_id) == ("DANO_REGISTRADO", primera.bulto_id)
    assert _bulto(sesion_lucg, cuenta_directo, "C-1")["estado"] == "CON_DIFERENCIA_RECEPCION"
    assert len(_eventos(sesion_lucg, cuenta_directo, "RECEPCION_ESCANEO")) == 2
    assert r.avance.danados == 1


def test_danado_valido_recibe_y_registra_la_diferencia(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    foto = poner_foto(storage_falso, cuenta_directo)
    r = _leer(sesion_lucg, usuario_bodega, relacion, "C-1", danado=_dano(foto, origen="REMITENTE"))

    assert r.resultado == "RECIBIDO"
    assert _bulto(sesion_lucg, cuenta_directo, "C-1")["estado"] == "CON_DIFERENCIA_RECEPCION"
    (rec,) = _eventos(sesion_lucg, cuenta_directo, "RECEPCION_ESCANEO")
    (dif,) = _eventos(sesion_lucg, cuenta_directo, "DIFERENCIA_RECEPCION")
    assert rec["bulto_id"] == dif["bulto_id"] == r.bulto_id
    assert dif["actor_id"] == usuario_bodega
    assert dif["payload"] == {
        "causa": "DANO",
        "origen": "REMITENTE",
        "foto_sha256": foto,
        "observacion": "Caja aplastada",
    }
    assert (r.avance.recibidos, r.avance.danados) == (1, 1)


@pytest.mark.parametrize(
    ("dano", "error"),
    [
        (DanoIn(causa="DANO", origen="EXTERNO"), FotoObligatoria),
        (DanoIn(causa="NO_EXISTE", origen="EXTERNO", foto_id="0" * 64), CausaInvalida),
        (DanoIn(causa="DANO", origen="ALIADO", foto_id="0" * 64), OrigenInvalido),
        (DanoIn(causa="DANO", origen="LUCG", foto_id="0" * 64), FotoNoEncontrada),
        (DanoIn(causa="DANO", origen="LUCG", foto_id="no-es-un-sha"), FotoNoEncontrada),
    ],
)
def test_danado_invalido_no_escribe_nada(
    sesion_lucg: Session,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
    dano: DanoIn,
    error: type[ErrorDominio],
) -> None:
    with pytest.raises(error):
        _leer(sesion_lucg, usuario_bodega, relacion, "C-1", danado=dano, clave=str(uuid.uuid4()))
    assert _eventos(sesion_lucg, cuenta_directo, "RECEPCION_ESCANEO") == []
    assert _bulto(sesion_lucg, cuenta_directo, "C-1")["estado"] == "GUIA_CREADA"


def test_danado_foto_de_otra_cuenta_no_sirve(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta_ocasional: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    foto = poner_foto(storage_falso, cuenta_ocasional)
    with pytest.raises(FotoNoEncontrada):
        _leer(sesion_lucg, usuario_bodega, relacion, "C-1", danado=_dano(foto))


def test_misma_clave_una_sola_recepcion_y_misma_respuesta(
    sesion_lucg: Session, relacion: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    clave = str(uuid.uuid4())
    primera = _leer(sesion_lucg, usuario_bodega, relacion, "R2", clave=clave)
    segunda = _leer(sesion_lucg, usuario_bodega, relacion, "R2", clave=clave)
    assert segunda == primera
    assert len(_eventos(sesion_lucg, cuenta_directo, "RECEPCION_ESCANEO")) == 1


def test_misma_clave_con_otra_hora_del_dispositivo_es_la_misma_lectura(
    sesion_lucg: Session, relacion: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    """HI-01: un reintento trae otra hora del navegador; con la misma clave es la misma lectura (regla 4)."""
    clave = str(uuid.uuid4())
    primera = _leer(sesion_lucg, usuario_bodega, relacion, "R2", clave=clave)
    otra_hora = datetime(2026, 12, 9, 14, 31, 5, tzinfo=UTC)
    segunda = _leer(sesion_lucg, usuario_bodega, relacion, "R2", clave=clave, hora=otra_hora)
    assert segunda == primera
    (ev,) = _eventos(sesion_lucg, cuenta_directo, "RECEPCION_ESCANEO")
    assert ev["hora_dispositivo"] == HORA


def test_misma_clave_con_otra_lectura_es_422(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    clave = str(uuid.uuid4())
    _leer(sesion_lucg, usuario_bodega, relacion, "R2", clave=clave)
    with pytest.raises(ErrorDominio) as e:
        _leer(sesion_lucg, usuario_bodega, relacion, "C-1", clave=clave)
    assert e.value.codigo == "IDEMPOTENCY_KEY_REUTILIZADA"


def test_bulto_de_otra_relacion_abierta_se_recibe_en_ella(
    sesion_lucg: Session,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    otra = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("OTRA-1", 2))

    r = _leer(sesion_lucg, usuario_bodega, relacion, "OTRA-1")

    assert r.resultado == "RECIBIDO_OTRA_RELACION"
    assert r.relacion_id == otra.id
    assert r.codigo_bulto == "OTRA-1#1"
    assert r.avance.recibidos == 0  # el avance es el de la relación de la sesión
    assert _estado_relacion(sesion_lucg, otra.id) == "EN_RECEPCION"
    assert _estado_relacion(sesion_lucg, relacion.id) == "ABIERTA"


def test_bulto_de_relacion_cerrada_la_vuelve_a_en_recepcion(
    sesion_lucg: Session,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    cerrada = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("TARDE-1"))
    sesion_lucg.execute(
        text("update app.relaciones set estado = 'CERRADA' where id = :id"), {"id": cerrada.id}
    )

    r = _leer(sesion_lucg, usuario_bodega, relacion, "TARDE-1")

    assert (r.resultado, r.relacion_id) == ("RECIBIDO_OTRA_RELACION", cerrada.id)
    assert _estado_relacion(sesion_lucg, cerrada.id) == "EN_RECEPCION"


def test_relacion_de_la_sesion_cerrada_recibe_y_se_reabre(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    sesion_lucg.execute(
        text("update app.relaciones set estado = 'CERRADA' where id = :id"), {"id": relacion.id}
    )
    assert _leer(sesion_lucg, usuario_bodega, relacion, "C-1").resultado == "RECIBIDO"
    assert _estado_relacion(sesion_lucg, relacion.id) == "EN_RECEPCION"


def test_otra_cuenta_o_inexistente_es_no_encontrado_sin_escribir(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    cuenta_ocasional: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    importar_relacion(sesion_lucg, usuario_coordinador, cuenta_ocasional, fila_csv("AJENO-1", 1, "AJ-1"))
    novedades = "select count(*) from app.recepcion_novedades"
    antes = sesion_lucg.execute(text(novedades)).scalar_one()

    for codigo in ("AJ-1", "AJENO-1", "NO-EXISTE", "X" * 150):
        r = _leer(sesion_lucg, usuario_bodega, relacion, codigo)
        assert r.resultado == "NO_ENCONTRADO"
        assert (r.envio_id, r.bulto_id, r.relacion_id, r.candidatos) == (None, None, None, [])

    assert _eventos(sesion_lucg, cuenta_directo, "RECEPCION_ESCANEO") == []
    assert _eventos(sesion_lucg, cuenta_ocasional, "RECEPCION_ESCANEO") == []
    assert sesion_lucg.execute(text(novedades)).scalar_one() == antes
    assert _estado_relacion(sesion_lucg, relacion.id) == "ABIERTA"


def test_ambiguo_devuelve_candidatos_de_la_cuenta(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    rel = importar_relacion(
        sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("AMB-1", 2), fila_csv("AMB-2", 2)
    )
    envio_1 = sesion_lucg.execute(
        text("select envio_id from app.referencias_externas where cuenta_id = :c and valor = 'AMB-1'"),
        {"c": cuenta_directo},
    ).scalar_one()
    # Otra referencia del envío 1 con el valor de la del envío 2: «AMB-2» señala a dos envíos.
    sesion_lucg.execute(
        text(
            "insert into app.referencias_externas (envio_id, cuenta_id, tipo, valor)"
            " values (:e, :c, 'guia_aliado', 'AMB-2')"
        ),
        {"e": envio_1, "c": cuenta_directo},
    )

    r = _leer(sesion_lucg, usuario_bodega, rel, "AMB-2")

    assert r.resultado == "AMBIGUO"
    assert len(r.candidatos) == 2
    assert envio_1 in {c.envio_id for c in r.candidatos}
    assert _eventos(sesion_lucg, cuenta_directo, "RECEPCION_ESCANEO") == []


def test_envio_de_la_cuenta_fuera_de_toda_relacion_es_no_encontrado(
    sesion_lucg: Session,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    # Un envío creado en consola (ENVIO_CREADO), sin relación de llegada.
    fijar_contexto(sesion_lucg, principal(usuario_coordinador, "coordinador"))
    registrar_evento(
        sesion_lucg,
        EventoNuevo(
            id=uuid.uuid4(),
            tipo=TipoEvento.ENVIO_CREADO,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=usuario_coordinador,
        ),
        envio_nuevo=DatosEnvioNuevo(
            cuenta_id=cuenta_directo, referencias=[("consola", "SUELTO-1")], bultos=["SUELTO-B1"]
        ),
    )
    for codigo in ("SUELTO-1", "SUELTO-B1"):
        assert _leer(sesion_lucg, usuario_bodega, relacion, codigo).resultado == "NO_ENCONTRADO"
    assert _eventos(sesion_lucg, cuenta_directo, "RECEPCION_ESCANEO") == []


@pytest.mark.parametrize("estado", ["IMPORTANDO", "FALLIDA"])
def test_relacion_que_no_esta_lista_no_recibe(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID, estado: str
) -> None:
    sesion_lucg.execute(
        text("update app.relaciones set estado = :e where id = :id"), {"e": estado, "id": relacion.id}
    )
    with pytest.raises(RelacionNoAbierta) as e:
        _leer(sesion_lucg, usuario_bodega, relacion, "C-1")
    assert e.value.status == 409


def test_bulto_de_otra_relacion_que_aun_se_importa_es_no_encontrado(
    sesion_lucg: Session,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    otra = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("LENTA-1"))
    sesion_lucg.execute(text("update app.relaciones set estado = 'FALLIDA' where id = :id"), {"id": otra.id})
    assert _leer(sesion_lucg, usuario_bodega, relacion, "LENTA-1").resultado == "NO_ENCONTRADO"


def test_relacion_inexistente(sesion_lucg: Session, usuario_bodega: uuid.UUID) -> None:
    with pytest.raises(RelacionNoEncontrada):
        _leer(sesion_lucg, usuario_bodega, uuid.uuid4(), "C-1")


# --- LEER_CODIGO_BULTO (D-05, ME-01; ADR-026) ------------------------------------------------------


def _sin_recepciones(s: Session, cuenta: uuid.UUID) -> bool:
    tipos = ("RECEPCION_ESCANEO", "DIFERENCIA_RECEPCION")
    return all(_eventos(s, cuenta, t) == [] for t in tipos)


def test_leer_codigo_la_referencia_de_un_envio_con_codigo_propio_no_recibe(
    sesion_lucg: Session, relacion: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    antes = avance(sesion_lucg, relacion.id)

    r = _leer(sesion_lucg, usuario_bodega, relacion, "P1")

    assert r.resultado == "LEER_CODIGO_BULTO"
    assert (r.relacion_id, r.bulto_id, r.codigo_bulto, r.posicion) == (relacion.id, None, None, None)
    assert r.envio_id is not None and r.guia_lucg is not None
    assert r.admite_sobrante is False
    assert r.avance == antes
    assert _sin_recepciones(sesion_lucg, cuenta_directo)
    assert _bulto(sesion_lucg, cuenta_directo, "C-1")["estado"] == "GUIA_CREADA"
    assert _estado_relacion(sesion_lucg, relacion.id) == "ABIERTA"

    rotulo = _leer(sesion_lucg, usuario_bodega, relacion, "C-1")
    assert (rotulo.resultado, rotulo.envio_id) == ("RECIBIDO", r.envio_id)


def test_leer_codigo_la_guia_lucg_de_un_envio_con_codigo_propio(
    sesion_lucg: Session, relacion: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    guia = _leer(sesion_lucg, usuario_bodega, relacion, "P1").guia_lucg
    assert guia is not None

    r = _leer(sesion_lucg, usuario_bodega, relacion, guia)

    assert (r.resultado, r.guia_lucg, r.bulto_id) == ("LEER_CODIGO_BULTO", guia, None)
    assert _sin_recepciones(sesion_lucg, cuenta_directo)


def test_leer_codigo_con_danado_no_registra_nada(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    foto = poner_foto(storage_falso, cuenta_directo)

    r = _leer(sesion_lucg, usuario_bodega, relacion, "P1", danado=_dano(foto))

    assert (r.resultado, r.bulto_id) == ("LEER_CODIGO_BULTO", None)
    assert _sin_recepciones(sesion_lucg, cuenta_directo)
    assert _bulto(sesion_lucg, cuenta_directo, "C-1")["estado"] == "GUIA_CREADA"


def test_leer_codigo_misma_clave_repite_la_respuesta_sin_eventos(
    sesion_lucg: Session, relacion: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    clave = str(uuid.uuid4())
    primera = _leer(sesion_lucg, usuario_bodega, relacion, "P1", clave=clave)
    segunda = _leer(sesion_lucg, usuario_bodega, relacion, "P1", clave=clave)

    assert primera.resultado == "LEER_CODIGO_BULTO"
    assert segunda == primera
    assert _sin_recepciones(sesion_lucg, cuenta_directo)


def test_leer_codigo_dos_cajas_rotuladas_solo_recibe_la_leida_y_la_otra_falta(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """ME-01: leer la referencia no recibe ninguna caja; al cerrar, la que no se leyó queda como faltante."""
    rel = importar_relacion(
        sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("R", 2, '"CAJA-1;CAJA-2"')
    )

    ref = _leer(sesion_lucg, usuario_bodega, rel, "R")
    assert ref.resultado == "LEER_CODIGO_BULTO"
    assert (ref.avance.esperados, ref.avance.recibidos) == (2, 0)

    caja = _leer(sesion_lucg, usuario_bodega, rel, "CAJA-2")
    assert (caja.resultado, caja.codigo_bulto, caja.posicion) == ("RECIBIDO", "CAJA-2", "2 de 2")
    assert (caja.avance.recibidos, caja.avance.faltantes) == (1, 1)
    assert _bulto(sesion_lucg, cuenta_directo, "CAJA-1")["estado"] == "GUIA_CREADA"

    acta = actas.cerrar(sesion_lucg, principal=principal(usuario_bodega), relacion_id=rel.id, ahora=HORA)
    renglones = sesion_lucg.execute(
        text("select tipo, codigo_bulto from app.acta_renglones where acta_id = :a"), {"a": acta.id}
    ).all()
    assert {(t, c) for t, c in renglones} == {("RECIBIDO", "CAJA-2"), ("FALTANTE", "CAJA-1")}


def test_leer_codigo_envio_de_otra_relacion_con_codigo_propio(
    sesion_lucg: Session,
    relacion: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    otra = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("OTRA-P", 1, "OP-1"))

    r = _leer(sesion_lucg, usuario_bodega, relacion, "OTRA-P")

    assert (r.resultado, r.relacion_id, r.bulto_id) == ("LEER_CODIGO_BULTO", otra.id, None)
    assert _sin_recepciones(sesion_lucg, cuenta_directo)
    assert _estado_relacion(sesion_lucg, otra.id) == "ABIERTA"
