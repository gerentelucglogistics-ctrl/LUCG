"""Tramos y entregas por bulto (R53; D-10, D-11, D-12 de 4.3; ADR-037 §10). Pruebas puras, sin base.

Una prueba por fila de la tabla de tramos y por cada caso borde. Las historias salen de `conftest.historia` y
pasan por la derivación real (`pasos`).
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import datetime

from app.modules.envios.pasos import Historia, pasos
from app.modules.operacion.lectura import EnvioIndicadores, Identidades
from app.modules.operacion.tramos import (
    Cierre,
    Entrega,
    Tramo,
    quien_lo_tenia,
    tramos_y_entregas,
)
from tests.operacion.conftest import (
    DIA,
    MUNICIPIO,
    A,
    Ev,
    T,
    conflicto,
    en,
    historia,
    imile_entrega,
    llegada,
    mas,
    recepcion,
    retorno,
    transferencia,
)

ANA, BETO, COORDINADOR = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
R_ANA, R_BETO = uuid.uuid4(), uuid.uuid4()
HOJA, HOJA_B = uuid.uuid4(), uuid.uuid4()
CUENTA = uuid.uuid4()
CONFLICTO = uuid.uuid4()
DA = "carlos perez"
RETIRO = {"motivo": "prueba"}


def _identidades(
    da: Mapping[tuple[uuid.UUID, str], uuid.UUID | None] | None = None,
    origenes: Mapping[str, str] | None = None,
) -> Identidades:
    return Identidades(
        repartidor_de_usuario={ANA: R_ANA, BETO: R_BETO},
        repartidor_de_da={(CUENTA, DA): R_BETO} if da is None else da,
        repartidor_de_hoja={HOJA: R_ANA, HOJA_B: R_BETO},
        repartidor_de_conflicto={CONFLICTO: R_ANA},
        repartidores={R_ANA: "Ana", R_BETO: "Beto"},
        municipios={},
        cuentas={},
        origen_de_causa={"AUSENTE": "DESTINATARIO", "DANO": "LUCG"} if origenes is None else origenes,
    )


def _envio(h: Historia) -> EnvioIndicadores:
    return EnvioIndicadores(h.envio_id, h.cuenta_id, MUNICIPIO, None, pasos(h, lambda _: "ENTREGADO"))


def _correr(
    eventos: Sequence[Ev], *, bultos: int = 1, identidades: Identidades | None = None
) -> tuple[tuple[Tramo, ...], tuple[Entrega, ...]]:
    h = historia(eventos, bultos=bultos, cuenta_id=CUENTA)
    return tramos_y_entregas(_envio(h), identidades or _identidades())


def _salida(dia_hora: datetime, usuario: uuid.UUID = ANA) -> Ev:
    return Ev(T.RUTA_INICIADA, dia_hora, actor_id=usuario)


def _exitoso(hora: datetime, usuario: uuid.UUID = ANA) -> Ev:
    return Ev(T.INTENTO_EXITOSO, hora, actor_id=usuario)


def _fallido(hora: datetime, causa: str | None = "AUSENTE") -> Ev:
    payload = {} if causa is None else {"causa": causa}
    return Ev(T.INTENTO_FALLIDO, hora, actor_id=ANA, payload=payload)


def _recibido() -> list[Ev]:
    return llegada() + recepcion(DIA, ANA, HOJA)


def _en_ruta() -> list[Ev]:
    return [*_recibido(), _salida(en(DIA, 9))]


# --- las once filas de la tabla -----------------------------------------------------------------------


def test_fila_custodia_con_hoja_abre_tramo() -> None:
    tramos, entregas = _correr(_recibido())

    (tramo,) = tramos
    assert (tramo.repartidor_id, tramo.recibido_en, tramo.dia) == (R_ANA, en(DIA, 8), DIA)
    assert (tramo.cerrado_en, tramo.cierre, tramo.intentos, tramo.origenes) == (None, None, 0, frozenset())
    assert entregas == ()


def test_fila_custodia_sin_hoja_no_abre_tramo() -> None:
    recogida = [
        Ev(T.ENVIO_CREADO, en(DIA, 7), actor_id=COORDINADOR, payload={"incluye_recogida": True}),
        Ev(T.CUSTODIA_REPARTIDOR, en(DIA, 8), actor_id=ANA),
    ]

    assert _correr(recogida) == ((), ())


def test_fila_transferencia_anula_y_pasa_el_bulto() -> None:
    tramos, _ = _correr(_recibido() + transferencia(DIA, BETO, HOJA_B))

    anulado, vigente = tramos
    assert (anulado.repartidor_id, anulado.cierre, anulado.cerrado_en) == (R_ANA, Cierre.ANULADO, en(DIA, 10))
    assert (vigente.repartidor_id, vigente.dia, vigente.cierre) == (R_BETO, DIA, None)
    assert vigente.bulto_id == anulado.bulto_id


def test_fila_intento_fallido_suma_intento_y_origen() -> None:
    tramos, _ = _correr([*_en_ruta(), _fallido(en(DIA, 11)), _fallido(en(DIA, 12), "DANO")])

    (tramo,) = tramos
    assert (tramo.intentos, tramo.origenes, tramo.cierre) == (2, frozenset({"DESTINATARIO", "LUCG"}), None)


def test_fila_intento_exitoso_entrega_y_cierra() -> None:
    tramos, entregas = _correr([*_en_ruta(), _exitoso(en(DIA, 11))])

    (tramo,), (entrega,) = tramos, entregas
    assert (tramo.intentos, tramo.cierre, tramo.cerrado_en) == (1, Cierre.ENTREGA, en(DIA, 11))
    assert (entrega.repartidor_id, entrega.hecho_en, entrega.con_hoja) == (R_ANA, en(DIA, 11), True)
    assert (entrega.bulto_id, entrega.envio_id) == (tramo.bulto_id, tramo.envio_id)


def test_fila_imile_con_tramo_entrega_quien_lo_tenia() -> None:
    # El DA del archivo es de Beto, pero el bulto lo tenía Ana.
    tramos, entregas = _correr(_recibido() + imile_entrega(DIA, DA))

    (tramo,), (entrega,) = tramos, entregas
    assert (tramo.cierre, tramo.intentos) == (Cierre.ENTREGA, 0)
    assert (entrega.repartidor_id, entrega.con_hoja) == (R_ANA, True)


def test_fila_imile_sin_tramo_es_entrega_sin_hoja() -> None:
    tramos, entregas = _correr(llegada() + imile_entrega(DIA, DA))

    (entrega,) = entregas
    assert tramos == ()
    assert (entrega.repartidor_id, entrega.con_hoja) == (R_BETO, False)


def test_fila_imile_que_confirma_la_propia_no_suma() -> None:
    tramos, entregas = _correr([*_en_ruta(), _exitoso(en(DIA, 11)), *imile_entrega(mas(1), DA)])

    (tramo,), (entrega,) = tramos, entregas
    assert entrega.hecho_en == en(DIA, 11)
    assert tramo.cerrado_en == en(DIA, 11)


def test_fila_correccion_de_conflicto_entrega_quien_tenia_la_hoja() -> None:
    vuelta = _recibido() + retorno(DIA, ANA)

    tramos, entregas = _correr(vuelta + conflicto(DIA, COORDINADOR, HOJA, hora=19))

    (tramo,), (entrega,) = tramos, entregas
    assert (entrega.repartidor_id, entrega.con_hoja) == (R_ANA, True)
    assert (tramo.cierre, tramo.cerrado_en, tramo.intentos) == (Cierre.ENTREGA, en(DIA, 19), 1)


def test_fila_correccion_que_saca_de_entregado_borra_la_entrega() -> None:
    corregir = Ev(
        T.CORRECCION,
        en(DIA, 13),
        actor_id=COORDINADOR,
        payload={**RETIRO, "estado_destino": "DEVUELTO_BODEGA"},
    )

    tramos, entregas = _correr([*_en_ruta(), _exitoso(en(DIA, 11)), corregir])

    (tramo,) = tramos
    assert entregas == ()
    assert (tramo.cierre, tramo.cerrado_en) == (Cierre.SIN_ENTREGA, en(DIA, 11))


def test_fila_retorno_faltante_y_siniestro_cierran_sin_entrega() -> None:
    finales = {
        T.RETORNO_BODEGA: en(DIA, 14),
        T.FALTANTE: en(DIA, 15),
        T.SINIESTRO: en(DIA, 16),
    }
    for tipo, hora in finales.items():
        tramos, entregas = _correr([*_en_ruta(), Ev(tipo, hora, actor_id=COORDINADOR)])

        (tramo,) = tramos
        assert (tramo.cierre, tramo.cerrado_en) == (Cierre.SIN_ENTREGA, hora), tipo
        assert entregas == ()


# --- casos borde --------------------------------------------------------------------------------------


def test_correccion_que_devuelve_a_ruta_reabre_el_tramo() -> None:
    corregir = Ev(
        T.CORRECCION, en(DIA, 13), actor_id=COORDINADOR, payload={**RETIRO, "estado_destino": "EN_RUTA"}
    )

    tramos, entregas = _correr([*_en_ruta(), _exitoso(en(DIA, 11)), corregir])

    (tramo,) = tramos
    assert (tramo.cierre, tramo.cerrado_en, entregas) == (None, None, ())


def test_correccion_a_entregado_sin_tramo_ni_conflicto_queda_sin_repartidor() -> None:
    corregir = Ev(T.CORRECCION, en(DIA, 13), actor_id=ANA, payload={**RETIRO, "estado_destino": "ENTREGADO"})

    tramos, entregas = _correr([*llegada(), corregir])

    (entrega,) = entregas
    assert tramos == ()
    assert (entrega.repartidor_id, entrega.con_hoja) == (None, True)


def test_conflicto_aplicado_con_otro_tramo_abierto_no_entrega_al_otro() -> None:
    otra_salida = [
        Ev(T.NOVEDAD_DECISION, en(mas(1), 6), actor_id=COORDINADOR),
        Ev(T.ASIGNADO, en(mas(1), 7), actor_id=COORDINADOR, payload={"hoja_ruta_id": str(HOJA_B)}),
        Ev(T.CUSTODIA_REPARTIDOR, en(mas(1), 8), actor_id=BETO, payload={"hoja_ruta_id": str(HOJA_B)}),
    ]
    aplicada = conflicto(mas(1), COORDINADOR, HOJA, hora=12)

    tramos, entregas = _correr(_recibido() + retorno(DIA, ANA) + otra_salida + aplicada)

    de_ana, de_beto = tramos
    (entrega,) = entregas
    assert entrega.repartidor_id == R_ANA
    assert (de_ana.cierre, de_beto.cierre) == (Cierre.ENTREGA, Cierre.SIN_ENTREGA)


def _con_el_ultimo_hecho_a_las(
    eventos: Sequence[Ev], hecho: datetime, despues: Sequence[Ev] = ()
) -> tuple[tuple[Tramo, ...], tuple[Entrega, ...]]:
    """El último de `eventos` se registra cuando dice su hora, pero ocurrió en `hecho`; luego `despues`."""
    h = historia([*eventos, *despues], cuenta_id=CUENTA)
    registrados = list(h.eventos)
    registrados[len(eventos) - 1] = replace(registrados[len(eventos) - 1], hecho_en=hecho)
    return tramos_y_entregas(_envio(replace(h, eventos=tuple(registrados))), _identidades())


def _sin_hoja_aplicada(
    previos: Sequence[Ev], hecho: datetime, conflicto_id: uuid.UUID = CONFLICTO
) -> tuple[tuple[Tramo, ...], tuple[Entrega, ...]]:
    """La entrega de Ana que el coordinador aplica a las 19:00, sin hoja en el conflicto."""
    aplicada = conflicto(DIA, COORDINADOR, None, hora=19, conflicto_id=conflicto_id)
    return _con_el_ultimo_hecho_a_las([*previos, *aplicada], hecho)


def test_conflicto_sin_hoja_tras_transferir_entrega_quien_reporto() -> None:
    previos = _recibido() + transferencia(DIA, BETO, HOJA_B)

    tramos, (entrega,) = _sin_hoja_aplicada(previos, en(DIA, 9, 30))

    de_ana, de_beto = tramos
    assert (entrega.repartidor_id, entrega.con_hoja) == (R_ANA, True)
    assert (de_ana.cierre, de_ana.cerrado_en) == (Cierre.ENTREGA, en(DIA, 9, 30))
    assert de_beto.cierre is Cierre.ANULADO  # ya estaba entregado: no pudo recibirlo


def test_conflicto_sin_hoja_entregado_despues_de_que_otro_lo_recibio() -> None:
    previos = _recibido() + transferencia(DIA, BETO, HOJA_B)

    tramos, (entrega,) = _sin_hoja_aplicada(previos, en(DIA, 11))

    assert entrega.repartidor_id == R_ANA
    assert [t.cierre for t in tramos] == [Cierre.ENTREGA, Cierre.SIN_ENTREGA]


def test_conflicto_sin_hoja_tras_volver_a_bodega_entrega_quien_reporto() -> None:
    tramos, (entrega,) = _sin_hoja_aplicada(_recibido() + retorno(DIA, ANA), en(DIA, 11))

    (tramo,) = tramos
    assert (entrega.repartidor_id, entrega.con_hoja) == (R_ANA, True)
    assert (tramo.cierre, tramo.cerrado_en) == (Cierre.ENTREGA, en(DIA, 11))


def test_conflicto_sin_hoja_y_sin_persona_no_se_le_entrega_a_otro() -> None:
    previos = _recibido() + transferencia(DIA, BETO, HOJA_B)

    tramos, (entrega,) = _sin_hoja_aplicada(previos, en(DIA, 9, 30), uuid.uuid4())

    assert entrega.repartidor_id is None
    assert [t.cierre for t in tramos] == [Cierre.ANULADO, Cierre.ANULADO]


def test_imile_cargada_tras_cerrar_el_tramo_es_de_quien_lo_tenia_a_esa_hora() -> None:
    faltante = Ev(T.FALTANTE, en(DIA, 19), actor_id=COORDINADOR)

    tramos, (entrega,) = _con_el_ultimo_hecho_a_las(
        [*_recibido(), faltante, *imile_entrega(mas(1), DA)], en(DIA, 15)
    )

    (tramo,) = tramos
    assert (entrega.repartidor_id, entrega.con_hoja) == (R_ANA, True)
    assert (tramo.cierre, tramo.cerrado_en) == (Cierre.ENTREGA, en(DIA, 15))


def test_imile_de_una_hora_en_que_nadie_lo_tenia_es_entrega_sin_hoja() -> None:
    previos = [*_recibido(), *retorno(DIA, ANA, hora=14)]

    tramos, (entrega,) = _con_el_ultimo_hecho_a_las([*previos, *imile_entrega(mas(1), DA)], en(DIA, 15))

    assert (entrega.repartidor_id, entrega.con_hoja) == (R_BETO, False)
    assert [t.cierre for t in tramos] == [Cierre.SIN_ENTREGA]


def test_imile_cargada_despues_no_usa_un_tramo_anulado() -> None:
    previos = [*_recibido(), *transferencia(DIA, BETO, HOJA_B), Ev(T.FALTANTE, en(DIA, 19), actor_id=BETO)]

    tramos, (entrega,) = _con_el_ultimo_hecho_a_las([*previos, *imile_entrega(mas(1), DA)], en(DIA, 9))

    assert entrega.con_hoja is False
    assert [t.cierre for t in tramos] == [Cierre.ANULADO, Cierre.SIN_ENTREGA]


def _deshacer(hora: datetime, destino: str) -> Ev:
    return Ev(T.CORRECCION, hora, actor_id=COORDINADOR, payload={**RETIRO, "estado_destino": destino})


def _conflicto_deshecho(
    destino: str, despues: Sequence[Ev] = ()
) -> tuple[tuple[Tramo, ...], tuple[Entrega, ...]]:
    """Ana transfiere a Beto; se aplica su entrega de antes (sin hoja) y después se deshace."""
    hasta_el_conflicto = [
        *_recibido(),
        *transferencia(DIA, BETO, HOJA_B),
        *conflicto(DIA, COORDINADOR, None, hora=19, conflicto_id=CONFLICTO),
    ]
    deshecha = [_deshacer(en(DIA, 20), destino), *despues]
    return _con_el_ultimo_hecho_a_las(hasta_el_conflicto, en(DIA, 9, 30), deshecha)


def test_deshacer_la_entrega_de_un_conflicto_devuelve_el_bulto_a_quien_lo_tenia() -> None:
    tramos, (entrega,) = _conflicto_deshecho("EN_RUTA", [_exitoso(en(mas(1), 11), BETO)])

    de_ana, de_beto = tramos
    assert entrega.repartidor_id == R_BETO
    assert (de_ana.cierre, de_ana.cerrado_en) == (Cierre.ANULADO, en(DIA, 10))
    assert (de_beto.cierre, de_beto.cerrado_en) == (Cierre.ENTREGA, en(mas(1), 11))


def test_deshacer_la_entrega_de_un_conflicto_hacia_bodega_conserva_la_recepcion_del_otro() -> None:
    tramos, entregas = _conflicto_deshecho("DEVUELTO_BODEGA")

    de_ana, de_beto = tramos
    assert entregas == ()
    assert (de_ana.cierre, de_ana.cerrado_en) == (Cierre.ANULADO, en(DIA, 10))
    assert (de_beto.cierre, de_beto.cerrado_en) == (Cierre.SIN_ENTREGA, en(DIA, 20))


def test_deshacer_una_entrega_de_imile_tardia_deja_el_tramo_como_se_habia_cerrado() -> None:
    faltante = Ev(T.FALTANTE, en(DIA, 19), actor_id=COORDINADOR)

    tramos, entregas = _con_el_ultimo_hecho_a_las(
        [*_recibido(), faltante, *imile_entrega(mas(1), DA)],
        en(DIA, 15),
        [_deshacer(en(mas(1), 16), "FALTANTE")],
    )

    (tramo,) = tramos
    assert entregas == ()
    assert (tramo.cierre, tramo.cerrado_en) == (Cierre.SIN_ENTREGA, en(DIA, 19))


def test_la_hora_de_la_entrega_es_la_menor_entre_la_app_y_imile() -> None:
    # Como el detalle y el tablero: la app la registró a las 00:05 y el archivo dice 23:50.
    previos = [*_en_ruta(), _exitoso(en(mas(1), 0, 5)), *imile_entrega(mas(1), DA)]

    tramos, (entrega,) = _con_el_ultimo_hecho_a_las(previos, en(DIA, 23, 50))

    (tramo,) = tramos
    assert (entrega.repartidor_id, entrega.hecho_en) == (R_ANA, en(DIA, 23, 50))
    assert (tramo.cierre, tramo.cerrado_en, tramo.intentos) == (Cierre.ENTREGA, en(DIA, 23, 50), 1)


def test_evento_en_conflicto_no_cuenta() -> None:
    # Una segunda entrega de IMILE sobre un entregado sin la marca de entrega propia queda en conflicto.
    tramos, entregas = _correr(llegada() + imile_entrega(DIA, DA) + imile_entrega(mas(1), DA))

    assert tramos == ()
    assert [e.hecho_en for e in entregas] == [en(DIA, 15)]


def test_novedad_con_causa_desconocida_o_sin_causa_cuenta_como_otro() -> None:
    for causa in ("NO_EXISTE", None):
        tramos, _ = _correr([*_en_ruta(), _fallido(en(DIA, 11), causa)])

        assert tramos[0].origenes == frozenset({"OTRO"}), causa


def test_novedad_sin_mapa_de_origenes_no_desaparece() -> None:
    tramos, _ = _correr([*_en_ruta(), _fallido(en(DIA, 11))], identidades=_identidades(origenes={}))

    assert (tramos[0].intentos, tramos[0].origenes) == (1, frozenset({"OTRO"}))


def test_entrega_subida_al_otro_dia_cuenta_a_la_hora_del_hecho() -> None:
    h = historia([*_en_ruta(), _exitoso(en(mas(1), 7))], cuenta_id=CUENTA)
    hecho = en(DIA, 23, 50)
    tarde = replace(h, eventos=(*h.eventos[:-1], replace(h.eventos[-1], hecho_en=hecho)))

    tramos, entregas = tramos_y_entregas(_envio(tarde), _identidades())

    assert (entregas[0].hecho_en, tramos[0].cerrado_en) == (hecho, hecho)


def test_cierre_con_hora_anterior_a_la_apertura_se_cuenta() -> None:
    h = historia([*_en_ruta(), _exitoso(en(DIA, 11))], cuenta_id=CUENTA)
    hecho = en(DIA, 5)
    atrasado = replace(h, eventos=(*h.eventos[:-1], replace(h.eventos[-1], hecho_en=hecho)))

    tramos, entregas = tramos_y_entregas(_envio(atrasado), _identidades())

    assert (tramos[0].recibido_en, tramos[0].cerrado_en) == (en(DIA, 8), hecho)
    assert len(entregas) == 1


def test_el_dia_es_el_de_bogota() -> None:
    tramos, _ = _correr(llegada() + recepcion(DIA, ANA, HOJA, hora=23))

    assert tramos[0].dia == DIA


def test_persona_sin_ficha_queda_sin_repartidor() -> None:
    tramos, _ = _correr(llegada() + recepcion(DIA, COORDINADOR, HOJA))

    assert tramos[0].repartidor_id is None


def test_cada_bulto_lleva_su_tramo() -> None:
    eventos = llegada() + recepcion(DIA, ANA, HOJA, bulto=0) + recepcion(DIA, BETO, HOJA_B, bulto=1)

    tramos, _ = _correr(eventos, bultos=2)

    assert [t.repartidor_id for t in tramos] == [R_ANA, R_BETO]
    assert len({t.bulto_id for t in tramos}) == 2


def test_imile_de_un_da_sin_equivalencia() -> None:
    _, entregas = _correr(llegada() + imile_entrega(DIA, "otro"))

    assert entregas[0].repartidor_id is None


def test_quien_lo_tenia() -> None:
    tramos, _ = _correr(_recibido() + transferencia(DIA, BETO, HOJA_B))
    bulto = tramos[0].bulto_id

    def quien(instante: datetime) -> uuid.UUID | None:
        tramo = quien_lo_tenia(tramos, bulto, instante)
        return None if tramo is None else tramo.repartidor_id

    assert quien(en(DIA, 7)) is None
    assert quien(en(DIA, 8)) == R_ANA
    assert quien(en(DIA, 9)) == R_ANA  # antes de transferirlo lo tenía ella, aunque el tramo se anule
    assert quien(en(DIA, 10)) == R_BETO
    assert quien_lo_tenia(tramos, uuid.uuid4(), en(DIA, 9)) is None


def test_actor_conector_no_abre_tramo() -> None:
    tramos, _ = _correr([Ev(T.IMILE_LLEGADA, en(DIA, 6), A.CONECTOR)])

    assert tramos == ()


def test_historia_vieja_sin_hoja_se_le_entrega_a_quien_marco_la_entrega() -> None:
    sin_hoja = [replace(e, payload={}) for e in recepcion(DIA, ANA, HOJA)]
    eventos = [*llegada(), *sin_hoja, _salida(en(DIA, 9)), _exitoso(en(DIA, 11))]

    tramos, entregas = _correr(eventos)

    assert tramos == ()
    assert (entregas[0].repartidor_id, entregas[0].con_hoja) == (R_ANA, True)

    corregir = Ev(
        T.CORRECCION, en(DIA, 13), actor_id=COORDINADOR, payload={**RETIRO, "estado_destino": "EN_RUTA"}
    )
    assert _correr([*eventos, corregir]) == ((), ())
