"""Identificación por relación (D-03, ME-06; ADR-026): un código repetido entre relaciones de la cuenta.

La relación de la sesión primero, en cualquier estado del bulto; si no lo tiene, las otras relaciones
que reciben, eligiendo solo el único por recibir. Corre en `sesion_lucg` (rollback al terminar) con
`storage_falso`. Los códigos se repiten entre relaciones, así que los bultos se buscan por relación
(nunca `.one()` por cuenta y código).
"""

import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.recepcion import lecturas
from app.modules.recepcion.errores import CodigoEsperado
from app.modules.recepcion.esquemas import DanoIn, LecturaOut, RelacionOut
from tests.conftest import StorageFalso
from tests.recepcion.conftest import fila_csv, importar_relacion, poner_foto, principal

HORA = datetime(2026, 12, 9, 14, 30, tzinfo=UTC)


def _leer(
    s: Session, usuario: uuid.UUID, relacion: RelacionOut, codigo: str, *, danado: DanoIn | None = None
) -> LecturaOut:
    return lecturas.recibir(
        s,
        principal=principal(usuario),
        relacion_id=relacion.id,
        codigo=codigo,
        danado=danado,
        hora_dispositivo=HORA,
    )


def _bulto(s: Session, relacion: RelacionOut, codigo: str) -> tuple[uuid.UUID, str]:
    """(id, estado) del bulto `codigo` anunciado por `relacion`."""
    fila = s.execute(
        text(
            "select b.id, b.estado::text from app.relacion_bultos rb join app.bultos b on b.id = rb.bulto_id"
            " where rb.relacion_id = :r and b.codigo = :v"
        ),
        {"r": relacion.id, "v": codigo},
    ).one()
    return uuid.UUID(str(fila[0])), str(fila[1])


def _eventos(s: Session, bulto_id: uuid.UUID) -> list[str]:
    filas = s.execute(
        text("select tipo::text from app.eventos where bulto_id = :b order by hora_servidor, id"),
        {"b": bulto_id},
    )
    return [str(t) for (t,) in filas]


def _eventos_cuenta(s: Session, cuenta: uuid.UUID) -> int:
    return int(
        s.execute(
            text("select count(*) from app.eventos where cuenta_id = :c and tipo <> 'ENVIO_CREADO'"),
            {"c": cuenta},
        ).scalar_one()
    )


def _estado_relacion(s: Session, relacion: RelacionOut) -> str:
    return str(
        s.execute(text("select estado from app.relaciones where id = :id"), {"id": relacion.id}).scalar_one()
    )


def _poner_estado(s: Session, relacion: RelacionOut, estado: str) -> None:
    s.execute(text("update app.relaciones set estado = :e where id = :id"), {"e": estado, "id": relacion.id})


@pytest.fixture
def homonimas(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> tuple[RelacionOut, RelacionOut, RelacionOut]:
    """R1 (A1) y R2 (B1) anuncian cada una su CAJA-1; R3 (C1) no la tiene. Todas ABIERTAS, misma cuenta."""
    r1 = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("A1", 1, "CAJA-1"))
    r2 = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("B1", 1, "CAJA-1"))
    r3 = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("C1", 1))
    assert (r1.estado, r2.estado, r3.estado) == ("ABIERTA", "ABIERTA", "ABIERTA")
    return r1, r2, r3


def test_homonimo_se_recibe_en_la_relacion_de_la_sesion(
    sesion_lucg: Session, homonimas: tuple[RelacionOut, RelacionOut, RelacionOut], usuario_bodega: uuid.UUID
) -> None:
    r1, r2, _ = homonimas
    caja_r1, _ = _bulto(sesion_lucg, r1, "CAJA-1")
    caja_r2, _ = _bulto(sesion_lucg, r2, "CAJA-1")
    antes_r1 = _eventos(sesion_lucg, caja_r1)

    en_r2 = _leer(sesion_lucg, usuario_bodega, r2, "CAJA-1")
    assert (en_r2.resultado, en_r2.relacion_id, en_r2.bulto_id) == ("RECIBIDO", r2.id, caja_r2)
    assert _bulto(sesion_lucg, r1, "CAJA-1")[1] == "GUIA_CREADA"
    assert _eventos(sesion_lucg, caja_r1) == antes_r1

    en_r1 = _leer(sesion_lucg, usuario_bodega, r1, "CAJA-1")
    assert (en_r1.resultado, en_r1.relacion_id, en_r1.bulto_id) == ("RECIBIDO", r1.id, caja_r1)
    assert "RECEPCION_ESCANEO" in _eventos(sesion_lucg, caja_r1)


def test_la_sesion_primero_aunque_su_bulto_ya_este_recibido(
    sesion_lucg: Session, homonimas: tuple[RelacionOut, RelacionOut, RelacionOut], usuario_bodega: uuid.UUID
) -> None:
    r1, r2, _ = homonimas
    caja_r1, _ = _bulto(sesion_lucg, r1, "CAJA-1")
    caja_r2, _ = _bulto(sesion_lucg, r2, "CAJA-1")
    antes_r2 = _eventos(sesion_lucg, caja_r2)
    _leer(sesion_lucg, usuario_bodega, r1, "CAJA-1")

    otra_vez = _leer(sesion_lucg, usuario_bodega, r1, "CAJA-1")

    assert (otra_vez.resultado, otra_vez.relacion_id, otra_vez.bulto_id) == ("YA_RECIBIDO", r1.id, caja_r1)
    assert otra_vez.admite_sobrante is False
    assert _eventos(sesion_lucg, caja_r1).count("RECEPCION_ESCANEO") == 1
    assert _eventos(sesion_lucg, caja_r2) == antes_r2
    assert _bulto(sesion_lucg, r2, "CAJA-1")[1] == "GUIA_CREADA"


def test_danado_de_un_homonimo_ya_recibido_cae_en_el_de_la_sesion(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    homonimas: tuple[RelacionOut, RelacionOut, RelacionOut],
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """Pitfall 2: «Marcar dañado» desde «Últimas lecturas» nunca recibe ni daña la caja de otra relación."""
    r1, r2, _ = homonimas
    caja_r1, _ = _bulto(sesion_lucg, r1, "CAJA-1")
    caja_r2, _ = _bulto(sesion_lucg, r2, "CAJA-1")
    antes_r2 = _eventos(sesion_lucg, caja_r2)
    _leer(sesion_lucg, usuario_bodega, r1, "CAJA-1")
    danado = DanoIn(causa="DANO", origen="EXTERNO", foto_id=poner_foto(storage_falso, cuenta_directo))

    r = _leer(sesion_lucg, usuario_bodega, r1, "CAJA-1", danado=danado)

    assert (r.resultado, r.relacion_id, r.bulto_id) == ("DANO_REGISTRADO", r1.id, caja_r1)
    assert _eventos(sesion_lucg, caja_r1)[-1] == "DIFERENCIA_RECEPCION"
    assert _bulto(sesion_lucg, r1, "CAJA-1")[1] == "CON_DIFERENCIA_RECEPCION"
    assert _eventos(sesion_lucg, caja_r2) == antes_r2
    assert _bulto(sesion_lucg, r2, "CAJA-1")[1] == "GUIA_CREADA"


def test_fuera_de_la_sesion_el_unico_por_recibir_se_recibe_en_su_relacion(
    sesion_lucg: Session, homonimas: tuple[RelacionOut, RelacionOut, RelacionOut], usuario_bodega: uuid.UUID
) -> None:
    r1, r2, r3 = homonimas
    _leer(sesion_lucg, usuario_bodega, r1, "CAJA-1")
    caja_r2, _ = _bulto(sesion_lucg, r2, "CAJA-1")

    r = _leer(sesion_lucg, usuario_bodega, r3, "CAJA-1")

    assert (r.resultado, r.relacion_id, r.bulto_id) == ("RECIBIDO_OTRA_RELACION", r2.id, caja_r2)
    assert r.avance.recibidos == 0  # el avance es el de la sesión
    assert _estado_relacion(sesion_lucg, r2) == "EN_RECEPCION"


def test_un_solo_homonimo_por_recibir_fuera_de_la_sesion_se_recibe_en_su_relacion(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """WR-03 (riesgo aceptado en ADR-026): D-03 elige el único por recibir aunque la caja física sea otra.

    R2 no anunció CAJA-1 y R1 tiene la única por recibir: se recibe la de R1. La caja real de R1, leída
    después en su sesión, da YA_RECIBIDO y no admite sobrante. Si se cambia D-03, esta prueba cambia con él.
    """
    r1 = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("A1", 1, "CAJA-1"))
    r2 = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("B1", 1))
    caja_r1, _ = _bulto(sesion_lucg, r1, "CAJA-1")

    desde_r2 = _leer(sesion_lucg, usuario_bodega, r2, "CAJA-1")

    assert (desde_r2.resultado, desde_r2.relacion_id, desde_r2.bulto_id) == (
        "RECIBIDO_OTRA_RELACION",
        r1.id,
        caja_r1,
    )
    assert _eventos(sesion_lucg, caja_r1).count("RECEPCION_ESCANEO") == 1
    assert _estado_relacion(sesion_lucg, r1) == "EN_RECEPCION"

    en_r1 = _leer(sesion_lucg, usuario_bodega, r1, "CAJA-1")

    assert (en_r1.resultado, en_r1.relacion_id, en_r1.bulto_id) == ("YA_RECIBIDO", r1.id, caja_r1)
    assert en_r1.admite_sobrante is False
    assert _eventos(sesion_lucg, caja_r1).count("RECEPCION_ESCANEO") == 1


def test_fuera_de_la_sesion_varios_por_recibir_es_ambiguo_con_su_relacion(
    sesion_lucg: Session,
    homonimas: tuple[RelacionOut, RelacionOut, RelacionOut],
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    r1, r2, r3 = homonimas
    antes = _eventos_cuenta(sesion_lucg, cuenta_directo)

    r = _leer(sesion_lucg, usuario_bodega, r3, "CAJA-1")

    assert r.resultado == "AMBIGUO"
    assert (r.relacion_id, r.envio_id, r.bulto_id) == (None, None, None)
    assert {c.relacion_id for c in r.candidatos} == {r1.id, r2.id}
    assert all(c.fecha_anunciada == date(2026, 12, 10) and c.guia_lucg for c in r.candidatos)
    assert all(c.cuenta_id == cuenta_directo for c in r.candidatos)
    assert r.admite_sobrante is False
    assert _eventos_cuenta(sesion_lucg, cuenta_directo) == antes
    assert (_estado_relacion(sesion_lucg, r1), _estado_relacion(sesion_lucg, r2)) == ("ABIERTA", "ABIERTA")


def test_fuera_de_la_sesion_ninguno_por_recibir_es_ya_recibido(
    sesion_lucg: Session,
    homonimas: tuple[RelacionOut, RelacionOut, RelacionOut],
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    r1, r2, r3 = homonimas
    _leer(sesion_lucg, usuario_bodega, r1, "CAJA-1")
    _leer(sesion_lucg, usuario_bodega, r2, "CAJA-1")
    antes = _eventos_cuenta(sesion_lucg, cuenta_directo)

    r = _leer(sesion_lucg, usuario_bodega, r3, "CAJA-1")

    assert r.resultado == "YA_RECIBIDO"
    assert r.relacion_id in {r1.id, r2.id}
    assert r.bulto_id is None
    # R3 no anunció CAJA-1 y los homónimos de las otras relaciones ya llegaron: es una caja de más (WR-01).
    assert r.admite_sobrante is True
    assert _eventos_cuenta(sesion_lucg, cuenta_directo) == antes


def test_homonimo_por_recibir_en_una_relacion_cerrada_la_vuelve_a_en_recepcion(
    sesion_lucg: Session, homonimas: tuple[RelacionOut, RelacionOut, RelacionOut], usuario_bodega: uuid.UUID
) -> None:
    r1, r2, r3 = homonimas
    _leer(sesion_lucg, usuario_bodega, r2, "CAJA-1")
    _poner_estado(sesion_lucg, r1, "CERRADA")
    caja_r1, _ = _bulto(sesion_lucg, r1, "CAJA-1")

    r = _leer(sesion_lucg, usuario_bodega, r3, "CAJA-1")

    assert (r.resultado, r.relacion_id, r.bulto_id) == ("RECIBIDO_OTRA_RELACION", r1.id, caja_r1)
    assert _estado_relacion(sesion_lucg, r1) == "EN_RECEPCION"


def test_codigo_propio_igual_a_la_referencia_de_otra_relacion(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """Pitfall 4 entre relaciones: «MULTI» es una referencia en R1 y el rótulo de una caja en R2."""
    r1 = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("MULTI", 2))
    r2 = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("Z9", 1, "MULTI"))

    en_r2 = _leer(sesion_lucg, usuario_bodega, r2, "MULTI")
    assert (en_r2.resultado, en_r2.relacion_id, en_r2.codigo_bulto) == ("RECIBIDO", r2.id, "MULTI")
    assert en_r2.bulto_id == _bulto(sesion_lucg, r2, "MULTI")[0]

    en_r1 = _leer(sesion_lucg, usuario_bodega, r1, "MULTI")
    assert (en_r1.resultado, en_r1.relacion_id, en_r1.codigo_bulto) == ("RECIBIDO", r1.id, "MULTI#1")


def test_nivel_envio_que_senala_dos_envios_es_ambiguo(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """La guía LUCG de un envío es también la referencia de otro (unicidad por cuenta, tipo y valor)."""
    rel = importar_relacion(
        sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("G-1", 2), fila_csv("G-2", 1)
    )
    guias = dict(
        sesion_lucg.execute(
            text(
                "select x.valor, e.guia_lucg from app.referencias_externas x"
                " join app.envios e on e.id = x.envio_id"
                " where x.cuenta_id = :c and x.valor in ('G-1', 'G-2')"
            ),
            {"c": cuenta_directo},
        ).all()
    )
    envio_2 = sesion_lucg.execute(
        text("select envio_id from app.referencias_externas where cuenta_id = :c and valor = 'G-2'"),
        {"c": cuenta_directo},
    ).scalar_one()
    sesion_lucg.execute(
        text(
            "insert into app.referencias_externas (envio_id, cuenta_id, tipo, valor)"
            " values (:e, :c, 'guia_aliado', :v)"
        ),
        {"e": envio_2, "c": cuenta_directo, "v": guias["G-1"]},
    )
    antes = _eventos_cuenta(sesion_lucg, cuenta_directo)

    r = _leer(sesion_lucg, usuario_bodega, rel, guias["G-1"])

    assert r.resultado == "AMBIGUO"
    assert len(r.candidatos) == 2
    assert {c.guia_lucg for c in r.candidatos} == set(guias.values())
    assert {c.relacion_id for c in r.candidatos} == {rel.id}
    assert _eventos_cuenta(sesion_lucg, cuenta_directo) == antes


def test_homonimo_de_otra_cuenta_es_identico_al_inexistente(
    sesion_lucg: Session,
    homonimas: tuple[RelacionOut, RelacionOut, RelacionOut],
    cuenta_ocasional: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    _, _, r3 = homonimas
    importar_relacion(sesion_lucg, usuario_coordinador, cuenta_ocasional, fila_csv("AJ", 1, "AJENA-1"))

    ajena = _leer(sesion_lucg, usuario_bodega, r3, "AJENA-1")
    nadie = _leer(sesion_lucg, usuario_bodega, r3, "NADIE-1")

    assert ajena.resultado == "NO_ENCONTRADO"
    assert ajena == nadie
    assert nadie.admite_sobrante is True


@pytest.mark.parametrize("estado", ["IMPORTANDO", "FALLIDA"])
def test_homonimo_solo_en_relaciones_que_no_reciben_es_no_encontrado(
    sesion_lucg: Session,
    homonimas: tuple[RelacionOut, RelacionOut, RelacionOut],
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
    estado: str,
) -> None:
    r1, r2, r3 = homonimas
    _poner_estado(sesion_lucg, r1, estado)
    _poner_estado(sesion_lucg, r2, estado)
    antes = _eventos_cuenta(sesion_lucg, cuenta_directo)

    r = _leer(sesion_lucg, usuario_bodega, r3, "CAJA-1")

    assert r.resultado == "NO_ENCONTRADO"
    assert (r.relacion_id, r.envio_id, r.bulto_id, r.candidatos) == (None, None, None, [])
    assert _eventos_cuenta(sesion_lucg, cuenta_directo) == antes
    # Una relación que se importa anuncia sus bultos (no admiten sobrante); una FALLIDA no anuncia nada.
    assert r.admite_sobrante is (estado == "FALLIDA")


def test_codigo_esperado_sigue_a_los_homonimos(
    sesion_lucg: Session,
    homonimas: tuple[RelacionOut, RelacionOut, RelacionOut],
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """El sobrante usa los mismos candidatos que la lectura: lectura y sobrante nunca discrepan (ME-05)."""
    r1, r2, _ = homonimas
    assert lecturas.codigo_esperado(sesion_lucg, cuenta_directo, "CAJA-1")
    _leer(sesion_lucg, usuario_bodega, r1, "CAJA-1")
    _leer(sesion_lucg, usuario_bodega, r2, "CAJA-1")
    # Recibidos en relaciones que siguen recibiendo: siguen anunciados.
    assert lecturas.codigo_esperado(sesion_lucg, cuenta_directo, "CAJA-1")
    # En relaciones cerradas y ya recibidos: no se esperan más (una caja de más es sobrante).
    _poner_estado(sesion_lucg, r1, "CERRADA")
    _poner_estado(sesion_lucg, r2, "CERRADA")
    assert not lecturas.codigo_esperado(sesion_lucg, cuenta_directo, "CAJA-1")
    assert not lecturas.codigo_esperado(sesion_lucg, cuenta_directo, "NADIE-1")
    assert not lecturas.codigo_esperado(sesion_lucg, cuenta_directo, "  ")


def test_homonimo_recibido_en_otra_relacion_abierta_admite_sobrante_en_la_sesion(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """WR-01: CAJA-1 ya recibida en R1 (abierta) y una caja de más con ese rótulo en el camión de R2."""
    r1 = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("A1", 1, "CAJA-1"))
    r2 = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("B1", 1))
    _leer(sesion_lucg, usuario_bodega, r1, "CAJA-1")
    assert _estado_relacion(sesion_lucg, r1) == "EN_RECEPCION"
    antes = _eventos_cuenta(sesion_lucg, cuenta_directo)

    r = _leer(sesion_lucg, usuario_bodega, r2, "CAJA-1")

    assert (r.resultado, r.admite_sobrante) == ("YA_RECIBIDO", True)
    assert lecturas.codigo_esperado(sesion_lucg, cuenta_directo, "CAJA-1", r1.id)
    assert not lecturas.codigo_esperado(sesion_lucg, cuenta_directo, "CAJA-1", r2.id)
    sobrante = lecturas.registrar_sobrante(
        sesion_lucg,
        principal=principal(usuario_bodega),
        relacion_id=r2.id,
        codigo="CAJA-1",
        observacion="Caja de más con el rótulo de otra relación",
        foto_id=None,
        ahora=HORA,
    )
    assert (sobrante.codigo_leido, sobrante.avance.sobrantes) == ("CAJA-1", 1)
    relacion_del_sobrante = sesion_lucg.execute(
        text("select relacion_id from app.recepcion_novedades where id = :id"), {"id": sobrante.id}
    ).scalar_one()
    assert relacion_del_sobrante == r2.id
    assert _eventos_cuenta(sesion_lucg, cuenta_directo) == antes


def test_releer_en_su_relacion_cerrada_un_bulto_recibido_no_admite_sobrante(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """WR-02: la sesión de una relación CERRADA anuncia sus bultos aunque ya estén recibidos."""
    rel = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("A1", 1, "CAJA-1"))
    caja, _ = _bulto(sesion_lucg, rel, "CAJA-1")
    _leer(sesion_lucg, usuario_bodega, rel, "CAJA-1")
    _poner_estado(sesion_lucg, rel, "CERRADA")

    otra_vez = _leer(sesion_lucg, usuario_bodega, rel, "CAJA-1")

    assert (otra_vez.resultado, otra_vez.relacion_id, otra_vez.bulto_id) == ("YA_RECIBIDO", rel.id, caja)
    assert otra_vez.admite_sobrante is False
    with pytest.raises(CodigoEsperado) as e:
        lecturas.registrar_sobrante(
            sesion_lucg,
            principal=principal(usuario_bodega),
            relacion_id=rel.id,
            codigo="CAJA-1",
            observacion=None,
            foto_id=None,
            ahora=HORA,
        )
    assert (e.value.codigo, e.value.status) == ("CODIGO_ESPERADO", 409)
    assert _estado_relacion(sesion_lucg, rel) == "CERRADA"


# --- etiqueta LUCG primero (fase 2.4, D-07, D-08; ADR-027) -------------------------------------------


def _guia(s: Session, cuenta: uuid.UUID, referencia: str) -> str:
    return str(
        s.execute(
            text(
                "select e.guia_lucg from app.referencias_externas x join app.envios e on e.id = x.envio_id"
                " where x.cuenta_id = :c and x.valor = :v"
            ),
            {"c": cuenta, "v": referencia},
        ).scalar_one()
    )


def _bulto_en(s: Session, relacion: RelacionOut, guia: str, posicion: int) -> tuple[uuid.UUID, str]:
    """(id, estado) del bulto en `posicion` del envío `guia` dentro de `relacion`."""
    fila = s.execute(
        text(
            "select b.id, b.estado::text from app.relacion_bultos rb join app.bultos b on b.id = rb.bulto_id"
            " join app.envios e on e.id = rb.envio_id"
            " where rb.relacion_id = :r and e.guia_lucg = :g and rb.posicion = :p"
        ),
        {"r": relacion.id, "g": guia, "p": posicion},
    ).one()
    return uuid.UUID(str(fila[0])), str(fila[1])


def _referencia_extra(s: Session, cuenta: uuid.UUID, referencia: str, tipo: str, valor: str) -> None:
    """Agrega al envío de `referencia` otra referencia externa `valor` (la unicidad es por cuenta y tipo)."""
    s.execute(
        text(
            "insert into app.referencias_externas (envio_id, cuenta_id, tipo, valor)"
            " select envio_id, cuenta_id, :t, :v from app.referencias_externas"
            " where cuenta_id = :c and valor = :ref"
        ),
        {"c": cuenta, "ref": referencia, "t": tipo, "v": valor},
    )


def test_etiqueta_recibe_el_bulto_de_su_posicion_y_luego_ya_recibido(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    rel = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("E3", 3))
    guia = _guia(sesion_lucg, cuenta_directo, "E3")
    segundo, _ = _bulto_en(sesion_lucg, rel, guia, 2)

    r = _leer(sesion_lucg, usuario_bodega, rel, f"{guia}-02")

    assert (r.resultado, r.relacion_id, r.bulto_id, r.posicion) == ("RECIBIDO", rel.id, segundo, "2 de 3")
    assert _bulto_en(sesion_lucg, rel, guia, 1)[1] == "GUIA_CREADA"  # no el siguiente por recibir
    assert _bulto_en(sesion_lucg, rel, guia, 2)[1] == "RECIBIDO_BODEGA"

    otra_vez = _leer(sesion_lucg, usuario_bodega, rel, f"{guia}-02")

    assert (otra_vez.resultado, otra_vez.bulto_id) == ("YA_RECIBIDO", segundo)
    assert otra_vez.admite_sobrante is False
    assert _eventos(sesion_lucg, segundo).count("RECEPCION_ESCANEO") == 1


def test_etiqueta_con_apostrofo_y_minusculas_es_la_misma(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """Lector HID en distribución latinoamericana: «'» en lugar de «-» (Pitfall 6)."""
    rel = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("E2", 2))
    guia = _guia(sesion_lucg, cuenta_directo, "E2")
    segundo, _ = _bulto_en(sesion_lucg, rel, guia, 2)

    r = _leer(sesion_lucg, usuario_bodega, rel, f" {guia.lower()}'02 ")

    assert (r.resultado, r.bulto_id) == ("RECIBIDO", segundo)


def test_etiqueta_gana_al_ambiguo_de_rotulos_genericos(
    sesion_lucg: Session,
    homonimas: tuple[RelacionOut, RelacionOut, RelacionOut],
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """CAJA-1 en R1 y R2: leído en R3 es AMBIGUO (con bulto y posición); su etiqueta identifica uno solo."""
    r1, r2, r3 = homonimas
    caja_r1, _ = _bulto(sesion_lucg, r1, "CAJA-1")
    caja_r2, _ = _bulto(sesion_lucg, r2, "CAJA-1")

    ambiguo = _leer(sesion_lucg, usuario_bodega, r3, "CAJA-1")

    assert ambiguo.resultado == "AMBIGUO"
    assert {(c.relacion_id, c.bulto_id, c.posicion) for c in ambiguo.candidatos} == {
        (r1.id, caja_r1, 1),
        (r2.id, caja_r2, 1),
    }

    r = _leer(sesion_lucg, usuario_bodega, r3, f"{_guia(sesion_lucg, cuenta_directo, 'B1')}-01")

    assert (r.resultado, r.relacion_id, r.bulto_id) == ("RECIBIDO_OTRA_RELACION", r2.id, caja_r2)
    assert r.candidatos == []
    assert _bulto(sesion_lucg, r1, "CAJA-1")[1] == "GUIA_CREADA"


def test_etiqueta_no_va_en_candidatos_de_nivel_envio(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """D-08: solo los candidatos de nivel bulto llevan `bulto_id` y `posicion`."""
    rel = importar_relacion(
        sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("REF-X", 1), fila_csv("REF-Y", 1)
    )
    _referencia_extra(sesion_lucg, cuenta_directo, "REF-X", "pedido", "COMUN")
    _referencia_extra(sesion_lucg, cuenta_directo, "REF-Y", "guia_aliado", "COMUN")

    r = _leer(sesion_lucg, usuario_bodega, rel, "COMUN")

    assert r.resultado == "AMBIGUO"
    assert len(r.candidatos) == 2
    assert all(c.bulto_id is None and c.posicion is None for c in r.candidatos)


@pytest.mark.parametrize("estado", ["IMPORTANDO", "FALLIDA"])
def test_etiqueta_de_una_relacion_que_no_recibe_es_no_encontrado(
    sesion_lucg: Session,
    homonimas: tuple[RelacionOut, RelacionOut, RelacionOut],
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
    estado: str,
) -> None:
    r1, _, r3 = homonimas
    _poner_estado(sesion_lucg, r1, estado)
    antes = _eventos_cuenta(sesion_lucg, cuenta_directo)

    r = _leer(sesion_lucg, usuario_bodega, r3, f"{_guia(sesion_lucg, cuenta_directo, 'A1')}-01")

    assert r.resultado == "NO_ENCONTRADO"
    assert (r.relacion_id, r.envio_id, r.bulto_id, r.candidatos) == (None, None, None, [])
    assert r.admite_sobrante is False  # la etiqueta existe en la cuenta: nunca un sobrante falso
    assert _eventos_cuenta(sesion_lucg, cuenta_directo) == antes


def test_etiqueta_de_posicion_inexistente_o_de_otra_cuenta_no_se_encuentra(
    sesion_lucg: Session,
    homonimas: tuple[RelacionOut, RelacionOut, RelacionOut],
    cuenta_directo: uuid.UUID,
    cuenta_ocasional: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """T-2.4-18: la etiqueta de otra cuenta es idéntica a una inexistente."""
    _, _, r3 = homonimas
    importar_relacion(sesion_lucg, usuario_coordinador, cuenta_ocasional, fila_csv("AJ", 1))
    ajena = f"{_guia(sesion_lucg, cuenta_ocasional, 'AJ')}-01"
    sin_posicion = f"{_guia(sesion_lucg, cuenta_directo, 'A1')}-02"
    antes = _eventos_cuenta(sesion_lucg, cuenta_directo)

    r_ajena = _leer(sesion_lucg, usuario_bodega, r3, ajena)
    r_sin = _leer(sesion_lucg, usuario_bodega, r3, sin_posicion)
    nadie = _leer(sesion_lucg, usuario_bodega, r3, "LUCG999999999-01")

    assert r_ajena.resultado == "NO_ENCONTRADO"
    assert r_ajena == r_sin == nadie
    assert nadie.admite_sobrante is True
    assert not lecturas.codigo_esperado(sesion_lucg, cuenta_directo, ajena, r3.id)
    assert _eventos_cuenta(sesion_lucg, cuenta_directo) == antes


def test_etiqueta_existente_es_esperada_y_no_admite_sobrante(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """ME-05: una etiqueta de la cuenta nunca se ofrece como sobrante, ni en la sesión ni por cuenta."""
    rel = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("E2", 2))
    otra = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("O1", 1))
    etiqueta = f"{_guia(sesion_lucg, cuenta_directo, 'E2')}-02"
    _leer(sesion_lucg, usuario_bodega, rel, etiqueta)
    _poner_estado(sesion_lucg, rel, "CERRADA")

    assert lecturas.codigo_esperado(sesion_lucg, cuenta_directo, etiqueta, rel.id)
    assert lecturas.codigo_esperado(sesion_lucg, cuenta_directo, etiqueta, otra.id)
    assert lecturas.codigo_esperado(sesion_lucg, cuenta_directo, etiqueta)
    with pytest.raises(CodigoEsperado) as e:
        lecturas.registrar_sobrante(
            sesion_lucg,
            principal=principal(usuario_bodega),
            relacion_id=otra.id,
            codigo=etiqueta,
            observacion=None,
            foto_id=None,
            ahora=HORA,
        )
    assert (e.value.codigo, e.value.status) == ("CODIGO_ESPERADO", 409)


def test_etiqueta_no_cambia_la_lectura_de_la_guia_sola(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """D-06: la guía sin posición resuelve el envío (LEER_CODIGO_BULTO con rótulos propios)."""
    rel = importar_relacion(
        sesion_lucg,
        usuario_coordinador,
        cuenta_directo,
        fila_csv("PROPIOS", 1, "P-1"),
        fila_csv("SINTETICOS", 2),
    )
    propios = _guia(sesion_lucg, cuenta_directo, "PROPIOS")
    sinteticos = _guia(sesion_lucg, cuenta_directo, "SINTETICOS")

    r = _leer(sesion_lucg, usuario_bodega, rel, propios)
    assert (r.resultado, r.guia_lucg, r.bulto_id) == ("LEER_CODIGO_BULTO", propios, None)

    sin = _leer(sesion_lucg, usuario_bodega, rel, sinteticos)
    assert (sin.resultado, sin.codigo_bulto) == ("RECIBIDO", "SINTETICOS#1")

    # La etiqueta de un bulto con rótulo propio lo recibe directo (el rótulo se sigue mostrando).
    p = _leer(sesion_lucg, usuario_bodega, rel, f"{propios}-01")
    assert (p.resultado, p.codigo_bulto) == ("RECIBIDO", "P-1")


def test_etiqueta_mostrada_para_bultos_de_captura(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """Pregunta abierta 2: un bulto no anunciado por archivo se muestra con su etiqueta, no con `{ref}#i`."""
    rel = importar_relacion(
        sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("CAP", 2), fila_csv("ARCH", 2)
    )
    guia = _guia(sesion_lucg, cuenta_directo, "CAP")
    capturado, _ = _bulto_en(sesion_lucg, rel, guia, 1)
    sesion_lucg.execute(
        text("update app.relacion_bultos set anunciado = false where relacion_id = :r and bulto_id = :b"),
        {"r": rel.id, "b": capturado},
    )

    r = _leer(sesion_lucg, usuario_bodega, rel, f"{guia}-01")
    a = _leer(sesion_lucg, usuario_bodega, rel, "ARCH")

    assert (r.resultado, r.codigo_bulto) == ("RECIBIDO", f"{guia}-01")
    assert (a.resultado, a.codigo_bulto) == ("RECIBIDO", "ARCH#1")
    ultimas = {lr.bulto_id: lr for lr in lecturas.estado_recepcion(sesion_lucg, rel.id).lecturas}
    assert (ultimas[capturado].codigo_bulto, ultimas[capturado].posicion) == (f"{guia}-01", "1 de 2")
    assert a.bulto_id is not None
    assert ultimas[a.bulto_id].codigo_bulto == "ARCH#1"
