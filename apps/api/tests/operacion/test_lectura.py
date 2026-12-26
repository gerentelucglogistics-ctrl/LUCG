"""Candidatos, historias e identidades de los indicadores (R53; D-10, D-12 de 4.3).

Todo corre en la transacción externa de `sesion_lucg` (coordinador) y se revierte. La base local puede tener
envíos de otras pruebas en 2040: sin filtro de cuenta se comprueba pertenencia, no igualdad.
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.operacion.lectura import (
    Lectura,
    candidatos,
    conflictos_sin_hoja_de,
    hojas_de,
    identidades,
    leer,
)
from tests.fabricas import crear_cuenta, crear_usuario
from tests.fabricas_rutas import crear_hoja, crear_repartidor_con_usuario, vehiculo_apto
from tests.operacion.conftest import (
    DIA,
    MUNICIPIO,
    Ev,
    T,
    conflicto,
    en,
    imile_entrega,
    llegada,
    mas,
    recepcion,
    sembrar,
    transferencia,
)

REPARTIDOR = uuid.uuid4()
HOJA = uuid.uuid4()
FIN = mas(2)


def _ids(s: Session, cuenta_id: uuid.UUID | None) -> list[uuid.UUID]:
    return [f.envio_id for f in candidatos(s, DIA, FIN, cuenta_id)]


def test_entra_por_recepcion_entrega_o_limite_por_separado(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    antes, despues = mas(-20), mas(20)
    por_recepcion = sembrar(s, cuenta, llegada(antes) + recepcion(DIA, REPARTIDOR, HOJA))
    por_transferencia = sembrar(
        s, cuenta, llegada(antes) + recepcion(antes, REPARTIDOR, HOJA) + transferencia(DIA, REPARTIDOR, HOJA)
    )
    por_entrega = sembrar(s, cuenta, llegada(antes) + imile_entrega(mas(1)))
    por_limite = sembrar(s, cuenta, llegada(antes), fecha_limite=en(mas(1), 23, 59))
    fuera = sembrar(s, cuenta, llegada(antes) + imile_entrega(despues), fecha_limite=en(despues))
    sin_nada = sembrar(s, cuenta, llegada(DIA))

    ids = _ids(s, cuenta)

    assert sorted(ids) == sorted([por_recepcion, por_transferencia, por_entrega, por_limite])
    assert fuera not in ids
    assert sin_nada not in ids


def test_con_las_tres_cosas_entra_una_vez(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    envio = sembrar(
        s,
        cuenta,
        llegada() + recepcion(DIA, REPARTIDOR, HOJA) + imile_entrega(mas(1)),
        fecha_limite=en(mas(1), 23, 59),
    )

    (fila,) = candidatos(s, DIA, FIN, cuenta)

    assert (fila.envio_id, fila.cuenta_id, fila.municipio_codigo) == (envio, cuenta, MUNICIPIO)
    assert fila.fecha_limite == en(mas(1), 23, 59)


def test_bordes_del_dia_de_bogota(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    siguiente = mas(3)

    def _entrega(hora: datetime) -> uuid.UUID:
        return sembrar(s, cuenta, [Ev(T.IMILE_ENTREGA, hora)])

    primera = _entrega(en(DIA, 0, 0))
    ultima = _entrega(en(FIN, 23, 59))
    _entrega(en(siguiente, 0, 0))
    _entrega(en(mas(-1), 23, 59))
    limite_dentro = sembrar(s, cuenta, fecha_limite=en(FIN, 23, 59))
    sembrar(s, cuenta, fecha_limite=en(siguiente, 0, 0))

    assert sorted(_ids(s, cuenta)) == sorted([primera, ultima, limite_dentro])


def test_sin_hora_del_dispositivo_vale_la_del_servidor(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    dentro = sembrar(s, cuenta, [Ev(T.CUSTODIA_REPARTIDOR, en(DIA), sin_hora=True)])
    sembrar(s, cuenta, [Ev(T.CUSTODIA_REPARTIDOR, en(mas(5)), sin_hora=True)])

    assert _ids(s, cuenta) == [dentro]


def test_por_cuenta_o_todas(sesion_lucg: Session) -> None:
    s = sesion_lucg
    una, otra = crear_cuenta(s), crear_cuenta(s)
    de_una = sembrar(s, una, imile_entrega(DIA))
    de_otra = sembrar(s, otra, imile_entrega(DIA))

    assert _ids(s, una) == [de_una]
    assert _ids(s, otra) == [de_otra]
    assert {de_una, de_otra} <= set(_ids(s, None))


def test_leer_entrega_los_pasos_y_cuenta_los_no_derivables(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    bueno = sembrar(s, cuenta, llegada() + recepcion(DIA, REPARTIDOR, HOJA), fecha_limite=en(mas(1), 23, 59))
    # Un intento exitoso como primer evento no está en la matriz.
    roto = sembrar(s, cuenta, [Ev(T.INTENTO_EXITOSO, en(DIA))])
    filas = candidatos(s, DIA, FIN, cuenta)
    assert sorted(f.envio_id for f in filas) == sorted([bueno, roto])

    lectura = leer(s, filas)
    leidos = list(lectura)

    assert isinstance(lectura, Lectura)
    assert lectura.no_derivables == 1
    (envio,) = leidos
    assert (envio.envio_id, envio.cuenta_id, envio.municipio_codigo) == (bueno, cuenta, MUNICIPIO)
    assert envio.fecha_limite == en(mas(1), 23, 59)
    assert [p.evento.tipo for p in envio.pasos] == [
        T.IMILE_LLEGADA,
        T.CLASIFICADO,
        T.ASIGNADO,
        T.CUSTODIA_REPARTIDOR,
    ]
    assert envio.pasos[-1].hecho_en - envio.pasos[0].hecho_en == timedelta(hours=2)
    # Volver a recorrer la lectura no acumula el conteo.
    assert len(list(lectura)) == 1
    assert lectura.no_derivables == 1


def test_leer_sin_filas(sesion_lucg: Session) -> None:
    lectura = leer(sesion_lucg, [])
    assert list(lectura) == []
    assert lectura.no_derivables == 0


# --- identidades (D-12) -------------------------------------------------------------------------------


def _equivalencia(
    s: Session, cuenta_id: uuid.UUID, da: str, repartidor: uuid.UUID | None, *, confirmado: bool = True
) -> None:
    s.execute(
        text(
            "insert into app.equivalencias_repartidor (cuenta_id, nombre_externo_normalizado, repartidor_id,"
            " confirmado, motivo) values (:c, :da, :r, :ok, :m)"
        ),
        {
            "c": cuenta_id,
            "da": da,
            "r": repartidor,
            "ok": confirmado,
            "m": "no es de LUCG" if confirmado and repartidor is None else None,
        },
    )


def test_la_misma_persona_por_evento_propio_y_por_da(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    persona = crear_repartidor_con_usuario(s, con_licencia=False)
    _equivalencia(s, cuenta, "juan perez", persona.repartidor_id)

    ident = identidades(s, [cuenta], set())

    propio = ident.repartidor_de_usuario[persona.usuario_id]
    de_imile = ident.repartidor_de_da[(cuenta, "juan perez")]
    assert propio == de_imile == persona.repartidor_id
    assert ident.repartidores[persona.repartidor_id].startswith("Repartidor de prueba")
    assert ident.municipios[MUNICIPIO]
    assert set(ident.cuentas) == {cuenta}


def test_da_sin_identificar_y_usuario_sin_repartidor(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    persona = crear_repartidor_con_usuario(s, con_licencia=False)
    _equivalencia(s, cuenta, "sin confirmar", None, confirmado=False)
    _equivalencia(s, cuenta, "de otra empresa", None)
    coordinador = crear_usuario(s, ["coordinador"])

    ident = identidades(s, [cuenta], set())

    for da in ("sin equivalencia", "sin confirmar", "de otra empresa"):
        assert ident.repartidor_de_da.get((cuenta, da)) is None
    assert ident.repartidor_de_usuario.get(coordinador) is None
    assert ident.repartidor_de_usuario[persona.usuario_id] == persona.repartidor_id


def test_la_equivalencia_es_por_cuenta(sesion_lucg: Session) -> None:
    s = sesion_lucg
    una, otra = crear_cuenta(s), crear_cuenta(s)
    a = crear_repartidor_con_usuario(s, con_licencia=False).repartidor_id
    b = crear_repartidor_con_usuario(s, con_licencia=False).repartidor_id
    _equivalencia(s, una, "juan perez", a)
    _equivalencia(s, otra, "juan perez", b)

    ident = identidades(s, [una, otra], set())

    assert ident.repartidor_de_da[(una, "juan perez")] == a
    assert ident.repartidor_de_da[(otra, "juan perez")] == b


def test_entrega_de_conflicto_es_del_repartidor_de_la_hoja(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    persona = crear_repartidor_con_usuario(s, con_licencia=False)
    hoja = crear_hoja(s, repartidor_id=persona.repartidor_id, vehiculo_id=vehiculo_apto(s))
    coordinador = crear_usuario(s, ["coordinador"])
    sembrar(
        s,
        cuenta,
        llegada() + recepcion(DIA, persona.usuario_id, hoja) + conflicto(DIA, coordinador, hoja),
    )

    hojas = hojas_de(leer(s, candidatos(s, DIA, FIN, cuenta)))
    ident = identidades(s, [cuenta], hojas)

    assert hojas == {hoja}
    assert ident.repartidor_de_hoja[hoja] == persona.repartidor_id
    assert ident.repartidor_de_usuario.get(coordinador) is None


def test_conflicto_sin_hoja_es_de_quien_lo_reporto(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    persona = crear_repartidor_con_usuario(s, con_licencia=False)
    coordinador = crear_usuario(s, ["coordinador"])
    conflicto_id = uuid.uuid4()
    envio = sembrar(s, cuenta, [*llegada(), *conflicto(DIA, coordinador, None, conflicto_id=conflicto_id)])
    s.execute(
        text(
            "insert into app.conflictos_sync (id, item_id, cuenta_id, envio_id, bultos, tipo, motivo,"
            " repartidor_usuario_id, dispositivo_id, lote_id, hora_dispositivo, huella, payload)"
            " select :id, :id, cuenta_id, envio_id, array[id], 'ENTREGA', 'LO_TIENE_OTRO', :u, 'disp',"
            " gen_random_uuid(), now(), repeat('0', 64), cast('{}' as jsonb) from app.bultos"
            " where envio_id = :e"
        ),
        {"id": conflicto_id, "u": persona.usuario_id, "e": envio},
    )

    conflictos = conflictos_sin_hoja_de(leer(s, candidatos(s, DIA, FIN, cuenta)))
    ident = identidades(s, [cuenta], set(), conflictos)

    assert conflictos == {conflicto_id}
    assert ident.repartidor_de_conflicto == {conflicto_id: persona.repartidor_id}


def test_hojas_de_ignora_las_demas_correcciones(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta(s)
    correccion = {"estado_destino": "DISPONIBLE_ASIGNACION", "motivo": "prueba", "hoja_ruta_id": str(HOJA)}
    sin_hoja = conflicto(DIA, uuid.uuid4(), HOJA)[0]
    payload = {**sin_hoja.payload, "hoja_ruta_id": None}
    sembrar(s, cuenta, [*llegada(), Ev(T.CORRECCION, en(DIA), payload=correccion)])
    sembrar(s, cuenta, [*llegada(), Ev(T.CORRECCION, sin_hoja.hora, payload=payload)])

    assert hojas_de(leer(s, candidatos(s, DIA, FIN, cuenta))) == set()


def test_origen_de_causa_sale_de_la_tabla_tambien_de_una_inactiva(sesion_lucg: Session) -> None:
    s = sesion_lucg
    causas = list(s.execute(text("select codigo, origen from app.causas_novedad order by codigo")))
    codigo, origen = causas[0]
    assert identidades(s, [], set()).origen_de_causa == dict(tuple(c) for c in causas)

    nuevo = "OTRO" if origen != "OTRO" else "LUCG"
    s.execute(
        text("update app.causas_novedad set origen = :o, activo = false where codigo = :c"),
        {"o": nuevo, "c": codigo},
    )

    assert identidades(s, [], set()).origen_de_causa[codigo] == nuevo
