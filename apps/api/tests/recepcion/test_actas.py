"""Acta de recepción congelada con huella, complementarias y cierre de la relación (D-10, D-11; R31).

Corre en `sesion_lucg` (rollback al terminar) con `storage_falso`; la relación se importa con el servicio real
y se recibe por escaneo con `lecturas.recibir`. La prueba de integridad corre como `postgres` (`conexion`)
para poder saltar el trigger del acta con `session_replication_role = replica`.
"""

import json
import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app.core.db import fijar_contexto
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.recepcion import actas, captura, lecturas
from app.modules.recepcion.contenido import huella
from app.modules.recepcion.errores import (
    ActaNoEncontrada,
    ActaPendiente,
    CapturaConPendientes,
    IntegridadActa,
    NadaQueCerrar,
    RelacionCerrada,
    RelacionNoAbierta,
    RelacionNoEncontrada,
)
from app.modules.recepcion.esquemas import (
    ActaOut,
    CapturaIn,
    CapturaOut,
    DanoIn,
    EnvioDeSobranteIn,
    RelacionOut,
)
from app.modules.recepcion.pdf import renderizar_acta
from tests.conftest import StorageFalso
from tests.fabricas import CONTEXTO_COORDINADOR, crear_actor
from tests.recepcion.conftest import (
    crear_cuenta_relacion,
    fila_csv,
    importar_relacion,
    poner_foto,
    principal,
)
from tests.recepcion.test_pdf import _texto_pdf

HORA = datetime(2026, 12, 9, 14, 30, tzinfo=UTC)
CIERRE = datetime(2026, 12, 9, 18, 0, tzinfo=UTC)
CORREO = "recepcion@cuenta.example.test"


@pytest.fixture
def cuenta(sesion_lucg: Session, cuenta_directo: uuid.UUID) -> uuid.UUID:
    """La cuenta DIRECTO con un correo de notificación (la notificación del acta queda PENDIENTE)."""
    sesion_lucg.execute(
        text("update app.cuentas set correos_notificacion = :c where id = :i"),
        {"c": [CORREO], "i": cuenta_directo},
    )
    return cuenta_directo


@pytest.fixture
def relacion(
    sesion_lucg: Session, storage_falso: StorageFalso, cuenta: uuid.UUID, usuario_coordinador: uuid.UUID
) -> RelacionOut:
    """A (1 bulto A-1), B (3 bultos B#1..B#3) y C (2 bultos C#1, C#2): 6 bultos esperados."""
    return importar_relacion(
        sesion_lucg, usuario_coordinador, cuenta, fila_csv("A", 1, "A-1"), fila_csv("B", 3), fila_csv("C", 2)
    )


def _leer(
    s: Session, usuario: uuid.UUID, relacion: RelacionOut, codigo: str, danado: DanoIn | None = None
) -> None:
    r = lecturas.recibir(
        s,
        principal=principal(usuario),
        relacion_id=relacion.id,
        codigo=codigo,
        danado=danado,
        hora_dispositivo=HORA,
    )
    assert r.resultado == "RECIBIDO", r.resultado


def _sobrante(s: Session, usuario: uuid.UUID, relacion: RelacionOut, codigo: str = "XYZ-9") -> None:
    lecturas.registrar_sobrante(
        s,
        principal=principal(usuario),
        relacion_id=relacion.id,
        codigo=codigo,
        observacion="Caja sin rótulo de la cuenta",
        foto_id=None,
        ahora=HORA,
    )


def _cerrar(s: Session, usuario: uuid.UUID, relacion: RelacionOut, ahora: datetime = CIERRE) -> ActaOut:
    return actas.cerrar(s, principal=principal(usuario), relacion_id=relacion.id, ahora=ahora)


def _primera_recepcion(
    s: Session, storage: StorageFalso, usuario: uuid.UUID, relacion: RelacionOut, cuenta: uuid.UUID
) -> None:
    """Recibe 4 de 6 (A-1, B#1, C#1 y C#2 dañado) y registra un sobrante: faltan B#2 y B#3."""
    for codigo in ("A-1", "B#1", "C#1"):
        _leer(s, usuario, relacion, codigo)
    dano = DanoIn(
        causa="DANO", origen="EXTERNO", foto_id=poner_foto(storage, cuenta), observacion="Aplastada"
    )
    _leer(s, usuario, relacion, "C#2", dano)
    _sobrante(s, usuario, relacion)


def _renglones(s: Session, acta_id: uuid.UUID) -> list[dict[str, Any]]:
    filas = s.execute(
        text("select * from app.acta_renglones where acta_id = :a order by orden"), {"a": acta_id}
    ).mappings()
    return [dict(f) for f in filas]


def _fila_acta(s: Session, acta_id: uuid.UUID) -> dict[str, Any]:
    fila = s.execute(text("select * from app.actas_recepcion where id = :a"), {"a": acta_id}).mappings().one()
    return dict(fila)


def _estado_relacion(s: Session, relacion_id: uuid.UUID) -> str:
    return str(
        s.execute(text("select estado from app.relaciones where id = :i"), {"i": relacion_id}).scalar_one()
    )


def _bulto(s: Session, cuenta: uuid.UUID, codigo: str) -> tuple[str, str]:
    fila = s.execute(
        text("select estado::text, custodia_tipo::text from app.bultos where cuenta_id = :c and codigo = :v"),
        {"c": cuenta, "v": codigo},
    ).one()
    return (fila[0], fila[1])


def _estado_envio(s: Session, cuenta: uuid.UUID, referencia: str) -> str:
    return str(
        s.execute(
            text(
                "select e.estado_operativo::text from app.envios e join app.referencias_externas x"
                " on x.envio_id = e.id where x.cuenta_id = :c and x.valor = :v"
            ),
            {"c": cuenta, "v": referencia},
        ).scalar_one()
    )


# --- acta principal ------------------------------------------------------------------------------------


def test_acta_principal_con_faltantes_sobrante_y_danado(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    s = sesion_lucg
    _primera_recepcion(s, storage_falso, usuario_bodega, relacion, cuenta)

    acta = _cerrar(s, usuario_bodega, relacion)

    assert (acta.numero, acta.tipo, acta.estado) == (1, "PRINCIPAL", "EMITIDA")
    assert acta.totales.model_dump() == {
        "esperados": 6,
        "recibidos": 4,
        "faltantes": 2,
        "sobrantes": 1,
        "danados": 1,
    }
    assert (acta.cerrada_por, acta.cerrada_en, acta.vence_en, acta.pdf_listo) == (
        usuario_bodega,
        CIERRE,
        None,
        False,
    )
    fila = _fila_acta(s, acta.id)
    assert fila["huella"] == huella(fila["contenido"]) == acta.huella
    contenido = fila["contenido"]
    assert contenido["acta"] == {"numero": 1, "tipo": "PRINCIPAL", "cerrada_en": "2026-12-09T18:00:00Z"}
    assert contenido["relacion"]["id"] == str(relacion.id)

    renglones = [(r["tipo"], r["referencia"], r["codigo_bulto"]) for r in contenido["renglones"]]
    assert renglones == [
        ("DANADO", "C", "C#2"),
        ("FALTANTE", "B", "B#2"),
        ("FALTANTE", "B", "B#3"),
        ("RECIBIDO", "A", "A-1"),
        ("RECIBIDO", "B", "B#1"),
        ("RECIBIDO", "C", "C#1"),
        ("SOBRANTE", None, "XYZ-9"),
    ]
    danado = contenido["renglones"][0]
    assert danado["origen"] == "EXTERNO"
    assert danado["observacion"] == "Aplastada"
    assert danado["foto"] is True
    assert danado["causa"] != "" and danado["causa"] is not None

    tabla = _renglones(s, acta.id)
    assert [(r["orden"], r["tipo"], r["codigo_bulto"]) for r in tabla] == [
        (i, t, c) for i, (t, _, c) in enumerate(renglones, start=1)
    ]
    assert tabla[0]["causa"] == "DANO" and tabla[0]["foto_sha256"] is not None
    assert all(r["bulto_id"] is not None for r in tabla[:-1])
    assert tabla[-1]["novedad_id"] is not None and tabla[-1]["bulto_id"] is None
    assert (
        s.execute(
            text("select acta_id from app.recepcion_novedades where relacion_id = :r"), {"r": relacion.id}
        ).scalar_one()
        == acta.id
    )

    (notificacion,) = s.execute(
        text("select estado, destinatarios from app.notificaciones where acta_id = :a"), {"a": acta.id}
    ).all()
    assert (notificacion.estado, notificacion.destinatarios) == ("PENDIENTE", [CORREO])
    auditoria = s.execute(
        text(
            "select actor_id, valor_nuevo from app.auditoria where accion = 'ACTA_EMITIDA' and objeto_id = :a"
        ),
        {"a": acta.id},
    ).one()
    assert auditoria.actor_id == usuario_bodega
    assert auditoria.valor_nuevo["huella"] == acta.huella
    assert _estado_relacion(s, relacion.id) == "EN_RECEPCION"


def test_faltantes_siguen_por_recibir_sin_evento_faltante(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """D-10: los no escaneados siguen GUIA_CREADA con custodia ALIADO y no hay ningún evento FALTANTE."""
    s = sesion_lucg
    _primera_recepcion(s, storage_falso, usuario_bodega, relacion, cuenta)
    _cerrar(s, usuario_bodega, relacion)

    assert _bulto(s, cuenta, "B#2") == ("GUIA_CREADA", "ALIADO")
    assert _bulto(s, cuenta, "B#3") == ("GUIA_CREADA", "ALIADO")
    assert _estado_envio(s, cuenta, "B") == "CON_DIFERENCIA_RECEPCION"  # A3: faltan bultos
    faltantes = s.execute(
        text("select count(*) from app.eventos where cuenta_id = :c and tipo = 'FALTANTE'"), {"c": cuenta}
    ).scalar_one()
    assert faltantes == 0


def test_contenido_sin_datos_del_destinatario(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    s = sesion_lucg
    _primera_recepcion(s, storage_falso, usuario_bodega, relacion, cuenta)
    acta = _cerrar(s, usuario_bodega, relacion)

    guardado = json.dumps(_fila_acta(s, acta.id)["contenido"])
    for dato in ("Destinatario Prueba", "3000000000", "Calle 1", "destinatario", "telefono", "direccion"):
        assert dato not in guardado


def test_cerrar_sin_novedades_es_nada_que_cerrar(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    s = sesion_lucg
    _primera_recepcion(s, storage_falso, usuario_bodega, relacion, cuenta)
    _cerrar(s, usuario_bodega, relacion)

    with pytest.raises(NadaQueCerrar):
        _cerrar(s, usuario_bodega, relacion)


def test_primera_acta_sin_lecturas_lista_todo_como_faltante(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    """La primera acta siempre se puede emitir, aunque no se haya recibido nada."""
    acta = _cerrar(sesion_lucg, usuario_bodega, relacion)

    assert acta.totales.faltantes == 6 and acta.totales.recibidos == 0
    tipos = Counter(r["tipo"] for r in _renglones(sesion_lucg, acta.id))
    assert tipos == {"FALTANTE": 6}
    assert _estado_relacion(sesion_lucg, relacion.id) == "EN_RECEPCION"


# --- actas complementarias -----------------------------------------------------------------------------


def test_faltante_que_llega_despues_va_en_acta_complementaria(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    s = sesion_lucg
    _primera_recepcion(s, storage_falso, usuario_bodega, relacion, cuenta)
    _cerrar(s, usuario_bodega, relacion)

    _leer(s, usuario_bodega, relacion, "B#2")
    segunda = _cerrar(s, usuario_bodega, relacion)

    assert (segunda.numero, segunda.tipo) == (2, "COMPLEMENTARIA")
    tabla = _renglones(s, segunda.id)
    assert [(r["tipo"], r["codigo_bulto"]) for r in tabla] == [("FALTANTE", "B#3"), ("RECIBIDO", "B#2")]
    assert segunda.totales.recibidos == 5 and segunda.totales.faltantes == 1
    assert _estado_envio(s, cuenta, "B") == "CON_DIFERENCIA_RECEPCION"  # A3 mientras falte uno
    assert _estado_relacion(s, relacion.id) == "EN_RECEPCION"

    _leer(s, usuario_bodega, relacion, "B#3")
    tercera = _cerrar(s, usuario_bodega, relacion)

    assert (tercera.numero, tercera.tipo, tercera.totales.faltantes) == (3, "COMPLEMENTARIA", 0)
    assert [(r["tipo"], r["codigo_bulto"]) for r in _renglones(s, tercera.id)] == [("RECIBIDO", "B#3")]
    assert _estado_relacion(s, relacion.id) == "CERRADA"
    assert _estado_envio(s, cuenta, "B") == "RECIBIDO_BODEGA"
    # Cada acta tiene su notificación.
    assert (
        s.execute(
            text(
                "select count(*) from app.notificaciones n join app.actas_recepcion a on a.id = n.acta_id"
                " where a.relacion_id = :r"
            ),
            {"r": relacion.id},
        ).scalar_one()
        == 3
    )


def test_dano_de_un_bulto_ya_en_acta_va_en_la_siguiente(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """Un daño registrado sobre un bulto que ya salió RECIBIDO entra como DANADO en la siguiente acta."""
    s = sesion_lucg
    _leer(s, usuario_bodega, relacion, "A-1")
    _cerrar(s, usuario_bodega, relacion)
    lecturas.recibir(
        s,
        principal=principal(usuario_bodega),
        relacion_id=relacion.id,
        codigo="A-1",
        danado=DanoIn(causa="DANO", origen="LUCG", foto_id=poner_foto(storage_falso, cuenta)),
        hora_dispositivo=HORA,
    )
    segunda = _cerrar(s, usuario_bodega, relacion)

    tipos = [(r["tipo"], r["codigo_bulto"]) for r in _renglones(s, segunda.id) if r["tipo"] != "FALTANTE"]
    assert tipos == [("DANADO", "A-1")]


def _deshacer(
    s: Session, coordinador: uuid.UUID, relacion: RelacionOut, cuenta: uuid.UUID, codigo: str
) -> None:
    bulto = s.execute(
        text("select id from app.bultos where cuenta_id = :c and codigo = :v"), {"c": cuenta, "v": codigo}
    ).scalar_one()
    lecturas.anular_lectura(
        s, principal=principal(coordinador), relacion_id=relacion.id, bulto_id=bulto, motivo="Lectura errada"
    )


@pytest.mark.parametrize("dano_al_releer", [False, True])
def test_dano_deshecho_no_sale_en_el_acta(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta: uuid.UUID,
    usuario_bodega: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    dano_al_releer: bool,
) -> None:
    """HI-03: daño, deshacer la lectura y releer el bulto: solo cuenta el daño que sigue vigente."""
    s = sesion_lucg
    dano = DanoIn(causa="DANO", origen="EXTERNO", foto_id=poner_foto(storage_falso, cuenta))
    _leer(s, usuario_bodega, relacion, "A-1", dano)
    _deshacer(s, usuario_coordinador, relacion, cuenta, "A-1")
    _leer(s, usuario_bodega, relacion, "A-1", dano if dano_al_releer else None)

    acta = _cerrar(s, usuario_bodega, relacion)

    tipos = [(r["tipo"], r["codigo_bulto"]) for r in _renglones(s, acta.id) if r["tipo"] != "FALTANTE"]
    esperado = "DANADO" if dano_al_releer else "RECIBIDO"
    assert tipos == [(esperado, "A-1")]
    assert acta.totales.danados == int(dano_al_releer)


def test_dano_corregido_a_recibido_no_sale_en_el_acta(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta: uuid.UUID,
    usuario_bodega: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    """HI-03: una CORRECCION de CON_DIFERENCIA_RECEPCION a RECIBIDO_BODEGA anula el daño para el acta."""
    s = sesion_lucg
    dano = DanoIn(causa="DANO", origen="EXTERNO", foto_id=poner_foto(storage_falso, cuenta))
    _leer(s, usuario_bodega, relacion, "A-1", dano)
    bulto = s.execute(
        text("select id, envio_id from app.bultos where cuenta_id = :c and codigo = 'A-1'"), {"c": cuenta}
    ).one()
    fijar_contexto(s, principal(usuario_coordinador))
    registrar_evento(
        s,
        EventoNuevo(
            id=uuid.uuid4(),
            envio_id=bulto.envio_id,
            bulto_id=bulto.id,
            tipo=TipoEvento.CORRECCION,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=usuario_coordinador,
            payload={"motivo": "No estaba dañado", "estado_destino": "RECIBIDO_BODEGA"},
        ),
    )

    acta = _cerrar(s, usuario_bodega, relacion)

    tipos = [(r["tipo"], r["codigo_bulto"]) for r in _renglones(s, acta.id) if r["tipo"] != "FALTANTE"]
    assert tipos == [("RECIBIDO", "A-1")]
    assert acta.totales.danados == 0


def test_solo_un_sobrante_nuevo_basta_para_otra_acta(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    s = sesion_lucg
    _cerrar(s, usuario_bodega, relacion)
    _sobrante(s, usuario_bodega, relacion, "OTRO-1")
    segunda = _cerrar(s, usuario_bodega, relacion)

    sobrantes = [r["codigo_bulto"] for r in _renglones(s, segunda.id) if r["tipo"] == "SOBRANTE"]
    assert sobrantes == ["OTRO-1"]


# --- errores del cierre --------------------------------------------------------------------------------


def test_cerrar_relacion_inexistente_o_no_lista(
    sesion_lucg: Session, relacion: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    s = sesion_lucg
    with pytest.raises(RelacionNoEncontrada):
        actas.cerrar(s, principal=principal(usuario_bodega), relacion_id=uuid.uuid4(), ahora=CIERRE)
    s.execute(text("update app.relaciones set estado = 'FALLIDA' where id = :i"), {"i": relacion.id})
    with pytest.raises(RelacionNoAbierta):
        _cerrar(s, usuario_bodega, relacion)


# --- lectura -------------------------------------------------------------------------------------------


def test_leer_y_listar_actas(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    s = sesion_lucg
    _primera_recepcion(s, storage_falso, usuario_bodega, relacion, cuenta)
    primera = _cerrar(s, usuario_bodega, relacion)
    _leer(s, usuario_bodega, relacion, "B#2")
    segunda = _cerrar(s, usuario_bodega, relacion, ahora=datetime(2026, 12, 10, 9, 0, tzinfo=UTC))

    detalle = actas.leer_acta(s, primera.id)
    assert detalle.huella_verificada is True
    assert detalle.huella == primera.huella
    assert len(detalle.renglones) == 7
    assert detalle.notificacion is not None and detalle.notificacion.estado == "PENDIENTE"
    assert detalle.notificacion.enviada_en is None
    assert detalle.notificacion.codigo_error is None
    assert detalle.objecion_motivo is None
    # La foto del dañado viaja como `foto_id` (fuera de la huella), en el mismo orden que app.acta_renglones.
    fotos = [r["foto_sha256"] for r in _renglones(s, primera.id)]
    assert [r.foto_id for r in detalle.renglones] == fotos
    danado = next(r for r in detalle.renglones if r.tipo == "DANADO")
    assert danado.foto and danado.foto_id is not None and len(danado.foto_id) == 64
    assert all(r.foto_id is None for r in detalle.renglones if r.tipo != "DANADO")

    pagina = actas.listar_actas(s, cuenta_id=cuenta, relacion_id=None, estado=None, posicion=0, limite=10)
    assert pagina.total == 2
    assert [a.id for a in pagina.items] == [segunda.id, primera.id]
    solo_una = actas.listar_actas(
        s, cuenta_id=None, relacion_id=relacion.id, estado="EMITIDA", posicion=1, limite=1
    )
    assert solo_una.total == 2 and [a.id for a in solo_una.items] == [primera.id]
    ninguna = actas.listar_actas(
        s, cuenta_id=cuenta, relacion_id=None, estado="OBJETADA", posicion=0, limite=10
    )
    assert ninguna.total == 0 and ninguna.items == []

    with pytest.raises(ActaNoEncontrada):
        actas.leer_acta(s, uuid.uuid4())


def test_acta_alterada_saltando_el_trigger_da_integridad(
    conexion: Connection, storage_falso: StorageFalso, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-018 punto 4: alguien con `postgres` cambia el contenido (replica): leer lo detecta y avisa a Sentry
    solo con el id del acta."""
    avisos: list[dict[str, Any]] = []
    monkeypatch.setattr(actas.sentry_sdk, "capture_message", lambda m, **kw: avisos.append(kw))
    conexion.execute(text("set local role lucg_api"))
    conexion.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    s = Session(bind=conexion, join_transaction_mode="create_savepoint")
    cuenta = crear_cuenta_relacion(s)
    coordinador = crear_actor(s, "coordinador")
    bodega = crear_actor(s, "bodega")
    relacion = importar_relacion(s, coordinador, cuenta, fila_csv("P1", 1, "P-1"))
    acta = _cerrar(s, bodega, relacion)
    assert actas.leer_acta(s, acta.id).huella == acta.huella

    conexion.execute(text("reset role"))
    conexion.execute(text("set local session_replication_role = replica"))
    conexion.execute(
        text(
            "update app.actas_recepcion set contenido = jsonb_set(contenido, '{totales,faltantes}', '0')"
            " where id = :a"
        ),
        {"a": acta.id},
    )
    conexion.execute(text("set local session_replication_role = origin"))
    conexion.execute(text("set local role lucg_api"))

    with pytest.raises(IntegridadActa) as e:
        actas.leer_acta(s, acta.id)
    assert (e.value.codigo, e.value.status) == ("INTEGRIDAD_ACTA", 500)
    assert avisos == [{"level": "error", "tags": {"acta_id": str(acta.id)}}]
    s.close()


# --- cierre de la relación por el coordinador ----------------------------------------------------------


def test_cerrar_relacion_exige_acta_de_lo_recibido(
    sesion_lucg: Session,
    relacion: RelacionOut,
    cuenta: uuid.UUID,
    usuario_bodega: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    s = sesion_lucg
    _leer(s, usuario_bodega, relacion, "A-1")
    with pytest.raises(ActaPendiente):
        actas.cerrar_relacion(
            s, relacion_id=relacion.id, actor_id=usuario_coordinador, motivo="No llega más", ahora=CIERRE
        )

    _cerrar(s, usuario_bodega, relacion)
    cerrada = actas.cerrar_relacion(
        s,
        relacion_id=relacion.id,
        actor_id=usuario_coordinador,
        motivo="La cuenta no envía más",
        ahora=CIERRE,
    )

    assert cerrada.estado == "CERRADA" and cerrada.cerrada_en == CIERRE
    fila = s.execute(
        text("select cerrada_por, motivo_cierre from app.relaciones where id = :i"), {"i": relacion.id}
    ).one()
    assert (fila.cerrada_por, fila.motivo_cierre) == (usuario_coordinador, "La cuenta no envía más")
    auditoria = s.execute(
        text(
            "select actor_id, motivo, valor_nuevo from app.auditoria"
            " where accion = 'RELACION_CERRADA' and objeto_id = :r"
        ),
        {"r": relacion.id},
    ).one()
    assert auditoria.actor_id == usuario_coordinador
    assert auditoria.motivo == "La cuenta no envía más"
    assert auditoria.valor_nuevo["faltantes"] == 5
    assert _bulto(s, cuenta, "B#1") == ("GUIA_CREADA", "ALIADO")  # los faltantes siguen por recibir

    with pytest.raises(RelacionCerrada):
        actas.cerrar_relacion(
            s, relacion_id=relacion.id, actor_id=usuario_coordinador, motivo="Otra", ahora=CIERRE
        )
    with pytest.raises(RelacionCerrada):
        _cerrar(s, usuario_bodega, relacion)


def test_cerrar_relacion_con_sobrante_o_dano_fuera_de_acta(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion: RelacionOut,
    cuenta: uuid.UUID,
    usuario_bodega: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    s = sesion_lucg
    _sobrante(s, usuario_bodega, relacion)
    with pytest.raises(ActaPendiente):
        actas.cerrar_relacion(
            s, relacion_id=relacion.id, actor_id=usuario_coordinador, motivo="x", ahora=CIERRE
        )
    with pytest.raises(RelacionNoEncontrada):
        actas.cerrar_relacion(
            s, relacion_id=uuid.uuid4(), actor_id=usuario_coordinador, motivo="x", ahora=CIERRE
        )
    s.execute(text("update app.relaciones set estado = 'IMPORTANDO' where id = :i"), {"i": relacion.id})
    with pytest.raises(RelacionNoAbierta):
        actas.cerrar_relacion(
            s, relacion_id=relacion.id, actor_id=usuario_coordinador, motivo="x", ahora=CIERRE
        )


def test_relacion_cerrada_que_recibe_un_faltante_emite_complementaria(
    sesion_lucg: Session,
    relacion: RelacionOut,
    cuenta: uuid.UUID,
    usuario_bodega: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    """D-10: un faltante que llega después de cerrar la relación vuelve a abrirla y sale en otra acta."""
    s = sesion_lucg
    _cerrar(s, usuario_bodega, relacion)
    actas.cerrar_relacion(
        s, relacion_id=relacion.id, actor_id=usuario_coordinador, motivo="Cierre", ahora=CIERRE
    )
    _leer(s, usuario_bodega, relacion, "A-1")
    assert _estado_relacion(s, relacion.id) == "EN_RECEPCION"

    segunda = _cerrar(s, usuario_bodega, relacion)
    assert segunda.tipo == "COMPLEMENTARIA"
    assert [r["codigo_bulto"] for r in _renglones(s, segunda.id) if r["tipo"] == "RECIBIDO"] == ["A-1"]


# --- captura rápida en el acta (D-02, D-03 de 2.4; ADR-027 §4) -------------------------------------------


def _captura_in(**cambios: Any) -> dict[str, Any]:
    return {
        "bultos": 1,
        "destinatario": "Destinatario Prueba",
        "telefono": "3000000000",
        "direccion": "Calle 1",
        "municipio": "Apartadó",
        **cambios,
    }


def _capturar(s: Session, coordinador: uuid.UUID, cuenta: uuid.UUID, **cambios: Any) -> CapturaOut:
    datos = CapturaIn.model_validate({"cuenta_id": cuenta, "caja_aqui": True, **_captura_in(**cambios)})
    return captura.capturar(
        s, principal=principal(coordinador, "coordinador"), datos=datos, ahora=CIERRE, clave=None
    )


def _registrar_sobrante(s: Session, usuario: uuid.UUID, relacion_id: uuid.UUID, codigo: str) -> uuid.UUID:
    return lecturas.registrar_sobrante(
        s,
        principal=principal(usuario),
        relacion_id=relacion_id,
        codigo=codigo,
        observacion=None,
        foto_id=None,
        ahora=HORA,
    ).id


def _capturar_sobrante(
    s: Session, usuario: uuid.UUID, relacion_id: uuid.UUID, novedad: uuid.UUID, bultos: int
) -> CapturaOut:
    return captura.capturar_sobrante(
        s,
        principal=principal(usuario),
        relacion_id=relacion_id,
        novedad_id=novedad,
        datos=EnvioDeSobranteIn.model_validate(_captura_in(bultos=bultos)),
        ahora=CIERRE,
        clave=None,
    )


def _cerrar_id(s: Session, usuario: uuid.UUID, relacion_id: uuid.UUID) -> ActaOut:
    return actas.cerrar(s, principal=principal(usuario), relacion_id=relacion_id, ahora=CIERRE)


@pytest.fixture
def relacion_a(
    sesion_lucg: Session, storage_falso: StorageFalso, cuenta: uuid.UUID, usuario_coordinador: uuid.UUID
) -> RelacionOut:
    """A1 (A1-1) y A2 (A2-1) anunciados."""
    return importar_relacion(
        sesion_lucg, usuario_coordinador, cuenta, fila_csv("A1", 1, "A1-1"), fila_csv("A2", 1, "A2-1")
    )


def test_acta_sobrante_capturado_con_guia_y_fuera_de_esperados(
    sesion_lucg: Session, relacion_a: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    s = sesion_lucg
    _leer(s, usuario_bodega, relacion_a, "A1-1")
    novedad = _registrar_sobrante(s, usuario_bodega, relacion_a.id, "AJENO-1")
    capturado = _capturar_sobrante(s, usuario_bodega, relacion_a.id, novedad, 2)

    acta = _cerrar(s, usuario_bodega, relacion_a)

    assert acta.totales.model_dump() == {
        "esperados": 2,
        "recibidos": 1,
        "faltantes": 1,
        "sobrantes": 1,
        "danados": 0,
    }
    contenido = _fila_acta(s, acta.id)["contenido"]
    assert [(r["tipo"], r["codigo_bulto"], r["guia_lucg"]) for r in contenido["renglones"]] == [
        ("FALTANTE", "A2-1", None),
        ("RECIBIDO", "A1-1", None),
        ("SOBRANTE", "AJENO-1", capturado.guia_lucg),
    ]
    tabla = _renglones(s, acta.id)
    assert (tabla[-1]["envio_id"], tabla[-1]["novedad_id"], tabla[-1]["bulto_id"]) == (
        capturado.id,
        novedad,
        None,
    )
    assert capturado.id not in {r["envio_id"] for r in tabla[:-1]}
    assert actas.leer_acta(s, acta.id).renglones[-1].guia_lucg == capturado.guia_lucg


def test_acta_sobrante_capturado_danado_sale_como_danado(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    relacion_a: RelacionOut,
    cuenta: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    s = sesion_lucg
    novedad = _registrar_sobrante(s, usuario_bodega, relacion_a.id, "AJENO-1")
    capturado = _capturar_sobrante(s, usuario_bodega, relacion_a.id, novedad, 2)
    lecturas.recibir(
        s,
        principal=principal(usuario_bodega),
        relacion_id=relacion_a.id,
        codigo=f"{capturado.guia_lucg}-02",
        danado=DanoIn(causa="DANO", origen="EXTERNO", foto_id=poner_foto(storage_falso, cuenta)),
        hora_dispositivo=HORA,
    )

    acta = _cerrar(s, usuario_bodega, relacion_a)

    assert [(r["tipo"], r["codigo_bulto"]) for r in _renglones(s, acta.id)] == [
        ("DANADO", f"{capturado.guia_lucg}-02"),
        ("FALTANTE", "A1-1"),
        ("FALTANTE", "A2-1"),
        ("SOBRANTE", "AJENO-1"),
    ]
    assert (acta.totales.esperados, acta.totales.recibidos, acta.totales.danados) == (2, 0, 1)


def test_acta_sobrante_sin_envio_queda_sin_guia(
    sesion_lucg: Session, relacion_a: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    s = sesion_lucg
    _registrar_sobrante(s, usuario_bodega, relacion_a.id, "AJENO-2")
    acta = _cerrar(s, usuario_bodega, relacion_a)
    renglones = _fila_acta(s, acta.id)["contenido"]["renglones"]
    sobrante = next(r for r in renglones if r["tipo"] == "SOBRANTE")
    assert (sobrante["codigo_bulto"], sobrante["guia_lucg"]) == ("AJENO-2", None)
    assert _renglones(s, acta.id)[-1]["envio_id"] is None


def test_acta_pdf_muestra_la_guia_del_sobrante_capturado(
    sesion_lucg: Session, relacion_a: RelacionOut, usuario_bodega: uuid.UUID
) -> None:
    s = sesion_lucg
    novedad = _registrar_sobrante(s, usuario_bodega, relacion_a.id, "AJENO-1")
    capturado = _capturar_sobrante(s, usuario_bodega, relacion_a.id, novedad, 1)
    acta = _cerrar(s, usuario_bodega, relacion_a)
    fila = _fila_acta(s, acta.id)
    textos = _texto_pdf(renderizar_acta(fila["contenido"], fila["huella"]))
    assert any(f"Guía {capturado.guia_lucg}" in t for t in textos)


def test_acta_de_captura_con_pendientes_queda_en_recepcion_y_no_se_cierra(
    sesion_lucg: Session, cuenta: uuid.UUID, usuario_coordinador: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    s = sesion_lucg
    recibido = _capturar(s, usuario_coordinador, cuenta)
    pendiente = _capturar(s, usuario_coordinador, cuenta, caja_aqui=False)
    rel = recibido.relacion_id

    acta = _cerrar_id(s, usuario_bodega, rel)

    contenido = _fila_acta(s, acta.id)["contenido"]
    assert contenido["relacion"]["nombre_archivo"] == "Captura en consola"
    assert [(r["tipo"], r["codigo_bulto"]) for r in contenido["renglones"]] == [
        ("FALTANTE", f"{pendiente.guia_lucg}-01"),
        ("RECIBIDO", f"{recibido.guia_lucg}-01"),
    ]
    assert _estado_relacion(s, rel) == "EN_RECEPCION"
    assert _capturar(s, usuario_coordinador, cuenta).relacion_id == rel

    _cerrar_id(s, usuario_bodega, rel)  # complementaria de la siguiente; el pendiente sigue faltando
    with pytest.raises(CapturaConPendientes) as e:
        actas.cerrar_relacion(s, relacion_id=rel, actor_id=usuario_coordinador, motivo="x", ahora=CIERRE)
    assert (e.value.status, e.value.codigo) == (409, "CAPTURA_CON_PENDIENTES")
    assert _estado_relacion(s, rel) == "EN_RECEPCION"


def test_acta_de_captura_sin_pendientes_la_cierra_y_la_siguiente_crea_otra(
    sesion_lucg: Session, cuenta: uuid.UUID, usuario_coordinador: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    s = sesion_lucg
    rel = _capturar(s, usuario_coordinador, cuenta).relacion_id
    _registrar_sobrante(s, usuario_bodega, rel, "AJENO-C")
    with pytest.raises(ActaPendiente):
        actas.cerrar_relacion(s, relacion_id=rel, actor_id=usuario_coordinador, motivo="x", ahora=CIERRE)

    _cerrar_id(s, usuario_bodega, rel)

    assert _estado_relacion(s, rel) == "CERRADA"
    assert _capturar(s, usuario_coordinador, cuenta).relacion_id != rel


def test_captura_cerrada_por_su_acta_no_recibe_ni_se_reabre(
    sesion_lucg: Session, cuenta: uuid.UUID, usuario_coordinador: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    """De punta a punta: el acta sin faltantes deja CERRADA la captura X; Y se crea; X ya no recibe."""
    s = sesion_lucg
    x = _capturar(s, usuario_coordinador, cuenta).relacion_id
    novedad = _registrar_sobrante(s, usuario_bodega, x, "AJENO-X")
    _cerrar_id(s, usuario_bodega, x)
    assert _estado_relacion(s, x) == "CERRADA"
    y = _capturar(s, usuario_coordinador, cuenta, caja_aqui=False).relacion_id
    assert y != x

    with pytest.raises(RelacionNoAbierta):
        _registrar_sobrante(s, usuario_bodega, x, "AJENO-X2")
    with pytest.raises(RelacionNoAbierta):
        _capturar_sobrante(s, usuario_bodega, x, novedad, 1)

    fijar_contexto(s, None)
    assert (_estado_relacion(s, x), _estado_relacion(s, y)) == ("CERRADA", "ABIERTA")
    abiertas = s.execute(
        text(
            "select count(*) from app.relaciones"
            " where cuenta_id = :c and origen = 'CAPTURA' and estado <> 'CERRADA'"
        ),
        {"c": cuenta},
    ).scalar_one()
    assert abiertas == 1


def test_huella_de_acta_emitida_sin_guia_lucg_sigue_verificando(
    conexion: Connection, storage_falso: StorageFalso
) -> None:
    """Pitfall 3: un acta de 2.3 (renglones sin la clave `guia_lucg`) se lee sin INTEGRIDAD_ACTA."""
    conexion.execute(text("set local role lucg_api"))
    conexion.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    s = Session(bind=conexion, join_transaction_mode="create_savepoint")
    cuenta = crear_cuenta_relacion(s)
    coordinador = crear_actor(s, "coordinador")
    bodega = crear_actor(s, "bodega")
    relacion = importar_relacion(s, coordinador, cuenta, fila_csv("V1", 1, "V-1"))
    _sobrante(s, bodega, relacion, "VIEJO-1")
    acta = _cerrar(s, bodega, relacion)
    contenido = s.execute(
        text("select contenido from app.actas_recepcion where id = :a"), {"a": acta.id}
    ).scalar_one()
    for r in contenido["renglones"]:
        del r["guia_lucg"]  # así guardaba los renglones la fase 2.3
    sello = huella(contenido)

    conexion.execute(text("reset role"))
    conexion.execute(text("set local session_replication_role = replica"))
    conexion.execute(
        text("update app.actas_recepcion set contenido = cast(:c as jsonb), huella = :h where id = :a"),
        {"c": json.dumps(contenido), "h": sello, "a": acta.id},
    )
    conexion.execute(text("set local session_replication_role = origin"))
    conexion.execute(text("set local role lucg_api"))

    detalle = actas.leer_acta(s, acta.id)
    assert detalle.huella == sello
    assert all(r.guia_lucg is None for r in detalle.renglones)
    assert renderizar_acta(contenido, sello).startswith(b"%PDF")
    s.close()


def test_relacion_por_archivo_con_faltantes_se_cierra_sin_captura_con_pendientes(
    sesion_lucg: Session, relacion_a: RelacionOut, usuario_bodega: uuid.UUID, usuario_coordinador: uuid.UUID
) -> None:
    """Sin regresión de 2.3: la regla de pendientes es solo de las relaciones de captura."""
    s = sesion_lucg
    _cerrar(s, usuario_bodega, relacion_a)
    cerrada = actas.cerrar_relacion(
        s, relacion_id=relacion_a.id, actor_id=usuario_coordinador, motivo="No llega más", ahora=CIERRE
    )
    assert cerrada.estado == "CERRADA"
