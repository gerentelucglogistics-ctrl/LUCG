"""De pasos a movimientos del reporte diario (R52, R54; D-01, D-03, D-09 de 4.2, ADR-036 §3).

Puras, sin base: reusa los constructores de `tests/envios/test_pasos.py`. Días de diciembre de 2026; el 7 es
lunes. El reporte del día D se emite a las 07:00 del día D+1 y solo ve lo registrado hasta entonces.
"""

import uuid
from collections.abc import Collection
from datetime import datetime, timedelta

from app.modules.envios.estados import NO_TERMINALES
from app.modules.envios.pasos import EventoHistoria, Historia, estado_al_cierre
from app.modules.reportes.contenido import CodigoMovimiento, FilaMovimiento
from app.modules.reportes.movimientos import (
    Movimiento,
    confirmaciones_sin_fila,
    movimientos_nuevos,
    texto_correccion,
    totales_de_movimientos,
)
from tests.envios.test_pasos import (
    BULTO_A,
    BULTO_B,
    A,
    E,
    T,
    a_ruta,
    corr,
    en,
    h,
    historia,
    llegada,
    recorrer,
)

M = CodigoMovimiento
BULTO_C = uuid.UUID(int=3)
LUNES = 7
MARTES = 8
MICRO = timedelta(microseconds=1)


def cierre_de(dia: int) -> datetime:
    return en(dia + 1, 0) - MICRO


def mov(
    hist: Historia,
    dia: int,
    informados: Collection[uuid.UUID] = (),
    *,
    tramo: int = 1,
) -> list[Movimiento]:
    """Los movimientos del reporte del día `dia`, con lo registrado hasta las 07:00 del día siguiente."""
    vistos = tuple(p for p in recorrer(hist) if p.evento.hora_servidor <= en(dia + 1, 7))
    return movimientos_nuevos(
        vistos,
        inicio_tramo=en(tramo, 0),
        inicio_dia=en(dia, 0),
        cierre=cierre_de(dia),
        informados=frozenset(informados),
    )


def codigos(ms: list[Movimiento]) -> list[CodigoMovimiento]:
    return [m.codigo for m in ms]


def ids(ms: list[Movimiento]) -> set[uuid.UUID]:
    return {i for m in ms for i in m.eventos}


def en_ruta(*eventos: EventoHistoria, bultos: int = 1) -> Historia:
    """Llega el día 1, sale a ruta el día 2 y sigue con `eventos`."""
    return historia(llegada(), *a_ruta(2), *eventos, bultos=bultos)


def tres_bultos(*eventos: EventoHistoria) -> Historia:
    codigos_ = ((BULTO_A, "G"), (BULTO_B, "G-2"), (BULTO_C, "G-3"))
    return Historia(uuid.uuid4(), uuid.uuid4(), None, codigos_, (llegada(), *a_ruta(2), *eventos))


def exito(dia: int, bulto: uuid.UUID | None = None, **kw: object) -> EventoHistoria:
    return h(T.INTENTO_EXITOSO, dia, bulto=bulto, **kw)  # type: ignore[arg-type]


def fallido(dia: int, hora: int = 12, causa: str = "CLIENTE_AUSENTE") -> EventoHistoria:
    return h(T.INTENTO_FALLIDO, dia, hora=hora, payload={"causa": causa})


def correccion_a(destino: E, dia: int, hora: int = 12, **kw: object) -> EventoHistoria:
    payload = {"estado_destino": destino.value, "motivo": "prueba"}
    return h(T.CORRECCION, dia, hora=hora, payload=payload, **kw)  # type: ignore[arg-type]


# --- marca «registrada después» y bordes del cierre -------------------------------------------------


def test_entrega_del_lunes_registrada_el_martes_sale_el_martes_con_marca() -> None:
    hist = en_ruta(h(T.INTENTO_EXITOSO, MARTES, hora=10, hecho=en(LUNES, 16)))
    assert M.ENTREGADO not in codigos(mov(hist, LUNES))
    (m,) = [x for x in mov(hist, MARTES) if x.codigo is M.ENTREGADO]
    assert (m.hecho_en, m.registrada_despues, m.registrado_en) == (en(LUNES, 16), True, en(MARTES, 10))


def test_registrada_hoy_a_las_6_sin_marca_y_el_hecho_de_hoy_queda_sin_informar() -> None:
    ayer = h(T.INTENTO_EXITOSO, MARTES, hora=6, hecho=en(LUNES, 17), bulto=BULTO_A)
    hoy = h(T.INTENTO_EXITOSO, MARTES, hora=6, hecho=en(MARTES, 5), bulto=BULTO_B)
    ms = mov(en_ruta(ayer, hoy, bultos=2), LUNES)
    (m,) = [x for x in ms if x.codigo is M.ENTREGADO_PARCIAL]
    assert not m.registrada_despues
    assert hoy.evento.id not in ids(ms)


def test_hecho_exactamente_al_cierre_entra_y_un_instante_despues_no() -> None:
    al_cierre = en_ruta(h(T.INTENTO_EXITOSO, MARTES, hora=6, hecho=cierre_de(LUNES)))
    despues = en_ruta(h(T.INTENTO_EXITOSO, MARTES, hora=6, hecho=cierre_de(LUNES) + MICRO))
    assert M.ENTREGADO in codigos(mov(al_cierre, LUNES))
    assert M.ENTREGADO not in codigos(mov(despues, LUNES))


def test_evento_ya_informado_no_vuelve_a_salir() -> None:
    hist = en_ruta(exito(LUNES))
    primero = mov(hist, LUNES)
    assert codigos(primero) == [M.RECIBIDO, M.ENTREGADO]
    assert mov(hist, MARTES, ids(primero)) == []


def test_lo_registrado_antes_del_tramo_no_sale() -> None:
    assert codigos(mov(en_ruta(exito(LUNES)), LUNES, tramo=LUNES)) == [M.ENTREGADO]


# --- agrupación y nombre de la entrega ---------------------------------------------------------------


def test_tres_bultos_en_la_misma_accion_son_una_fila() -> None:
    eventos = [exito(LUNES, b) for b in (BULTO_A, BULTO_B, BULTO_C)]
    (m,) = mov(tres_bultos(*eventos), LUNES, tramo=LUNES)
    assert (m.codigo, m.bultos) == (M.ENTREGADO, 3)
    assert set(m.eventos) == {e.evento.id for e in eventos}


def test_dos_de_tres_es_parcial() -> None:
    (m,) = mov(tres_bultos(exito(LUNES, BULTO_A), exito(LUNES, BULTO_B)), LUNES, tramo=LUNES)
    assert (m.codigo, m.bultos) == (M.ENTREGADO_PARCIAL, 2)


def test_un_bulto_entregado_y_otro_devuelto_no_dice_entregado() -> None:
    hist = en_ruta(
        exito(3, BULTO_A),
        h(T.RETORNO_BODEGA, 4, bulto=BULTO_B),
        h(T.LOTE_DEVOLUCION, 5, bulto=BULTO_B),
        h(T.DEVUELTO, LUNES, bulto=BULTO_B),
        bultos=2,
    )
    ms = mov(hist, LUNES, tramo=LUNES)
    assert codigos(ms) == [M.DEVUELTO]


def test_devuelto_en_el_mismo_dia_es_una_fila() -> None:
    """Del recibo solo hay fecha: los eventos de un mismo recibo tienen horas distintas."""
    hist = en_ruta(
        h(T.INTENTO_FALLIDO, 3),
        h(T.RETORNO_BODEGA, 4),
        h(T.LOTE_DEVOLUCION, 5),
        h(T.DEVUELTO, LUNES, hora=9, bulto=BULTO_A),
        h(T.DEVUELTO, LUNES, hora=10, bulto=BULTO_B),
        bultos=2,
    )
    (m,) = mov(hist, LUNES, tramo=LUNES)
    assert (m.codigo, m.bultos, m.hecho_en) == (M.DEVUELTO, 2, en(LUNES, 10))


def test_imile_que_confirma_la_entrega_propia_no_deja_fila() -> None:
    hist = en_ruta(exito(3), h(T.IMILE_ENTREGA, LUNES, A.CONECTOR))
    assert mov(hist, LUNES, tramo=LUNES) == []


def test_confirmaciones_sin_fila() -> None:
    """Solo la entrega de IMILE que no cambió nada, sin conflicto y ocurrida hasta el cierre."""

    def sin_fila(
        hist: Historia, dia: int = LUNES, tramo: int = 1, informados: Collection[uuid.UUID] = ()
    ) -> list[uuid.UUID]:
        return confirmaciones_sin_fila(
            recorrer(hist), inicio_tramo=en(tramo, 0), cierre=cierre_de(dia), informados=informados
        )

    confirma = h(T.IMILE_ENTREGA, LUNES, A.CONECTOR)
    assert sin_fila(en_ruta(exito(3), confirma)) == [confirma.evento.id]
    assert sin_fila(en_ruta(exito(3), confirma), LUNES - 1) == []
    assert sin_fila(en_ruta(exito(3), confirma), tramo=MARTES) == []
    assert sin_fila(en_ruta(exito(3), confirma), informados={confirma.evento.id}) == []
    assert sin_fila(en_ruta(h(T.IMILE_ENTREGA, LUNES, A.CONECTOR))) == []  # es la entrega
    # Entrega el bulto que faltaba: deja fila.
    assert sin_fila(en_ruta(exito(3, BULTO_A), h(T.IMILE_ENTREGA, LUNES, A.CONECTOR), bultos=2)) == []
    en_conflicto = historia(llegada(), h(T.IMILE_ENTREGA, 2, A.CONECTOR), h(T.IMILE_ENTREGA, 3, A.CONECTOR))
    assert recorrer(en_conflicto)[-1].conflicto
    assert sin_fila(en_conflicto) == []
    assert sin_fila(en_ruta(exito(3), correccion_a(E.EN_RUTA, LUNES))) == []


def test_evento_en_conflicto_no_deja_fila() -> None:
    hist = historia(llegada(), h(T.IMILE_ENTREGA, 2, A.CONECTOR), h(T.IMILE_ENTREGA, LUNES, A.CONECTOR))
    assert recorrer(hist)[-1].conflicto
    assert mov(hist, LUNES, tramo=LUNES) == []


def test_correccion_a_entregado_de_la_bandeja_entrega_y_no_deshace_la_novedad() -> None:
    hist = en_ruta(fallido(LUNES, 9), corr(E.ENTREGADO, LUNES, conflicto_id=str(uuid.uuid4())))
    assert codigos(mov(hist, LUNES, tramo=LUNES)) == [M.NOVEDAD, M.ENTREGADO]


# --- correcciones ------------------------------------------------------------------------------------


def test_correccion_de_algo_informado_sale_como_correccion_y_no_suma() -> None:
    entrega, correccion = exito(LUNES), correccion_a(E.EN_RUTA, MARTES)
    hist = en_ruta(entrega, correccion)
    (m,) = mov(hist, MARTES, {entrega.evento.id}, tramo=LUNES)
    assert (m.codigo, m.corregido, m.bultos) == (M.CORRECCION, M.ENTREGADO, 1)
    assert m.eventos == (correccion.evento.id,)
    assert texto_correccion(M.ENTREGADO) == "Se corrigió: Entregado"
    fila = FilaMovimiento(
        envio_id=hist.envio_id,
        guia_lucg="G",
        movimiento=m.codigo,
        hecho_en=m.hecho_en,
        registrado_en=m.registrado_en,
        registrada_despues=m.registrada_despues,
        bultos=m.bultos,
    )
    totales = totales_de_movimientos([fila])
    assert (totales.recibidos, totales.entregados, totales.con_novedad, totales.devueltos) == (0, 0, 0, 0)


def test_correccion_de_algo_sin_informar_no_deja_ninguna_de_las_dos() -> None:
    hist = en_ruta(exito(LUNES), correccion_a(E.EN_RUTA, LUNES, 15))
    assert mov(hist, LUNES, tramo=LUNES) == []


def test_correccion_de_hoy_antes_de_emitir_no_toca_ayer_y_sale_hoy() -> None:
    entrega = h(T.INTENTO_EXITOSO, LUNES, hora=15)
    correccion = correccion_a(E.EN_RUTA, MARTES, 6)
    hist = en_ruta(entrega, correccion)
    ayer = mov(hist, LUNES, tramo=LUNES)
    assert codigos(ayer) == [M.ENTREGADO]
    assert correccion.evento.id not in ids(ayer)
    hoy = mov(hist, MARTES, ids(ayer), tramo=LUNES)
    assert codigos(hoy) == [M.CORRECCION]


def test_correccion_con_hecho_de_ayer_registrada_antes_de_emitir() -> None:
    hist = en_ruta(exito(LUNES), correccion_a(E.EN_RUTA, MARTES, 6, hecho=en(LUNES, 18)))
    assert mov(hist, LUNES, tramo=LUNES) == []
    al_cierre = estado_al_cierre(recorrer(hist), cierre_de(LUNES))
    assert al_cierre is not None and al_cierre.estado in NO_TERMINALES


def test_correccion_con_hecho_de_ayer_registrada_despues_de_emitir() -> None:
    entrega = exito(LUNES)
    hist = en_ruta(entrega, correccion_a(E.EN_RUTA, MARTES, 10, hecho=en(LUNES, 18)))
    assert codigos(mov(hist, LUNES, tramo=LUNES)) == [M.ENTREGADO]
    (m,) = mov(hist, MARTES, {entrega.evento.id}, tramo=LUNES)
    assert (m.codigo, m.registrada_despues) == (M.CORRECCION, True)


def test_correccion_con_hecho_posterior_al_cierre_no_deshace_nada() -> None:
    entrega = exito(LUNES)
    correccion = correccion_a(E.EN_RUTA, MARTES, 6, hecho=cierre_de(LUNES) + MICRO)
    ms = mov(en_ruta(entrega, correccion), LUNES, tramo=LUNES)
    assert codigos(ms) == [M.ENTREGADO]
    assert ids(ms) == {entrega.evento.id}


def test_correccion_de_un_bulto_de_una_entrega_sin_informar_la_deja_parcial() -> None:
    eventos = [exito(LUNES, b) for b in (BULTO_A, BULTO_B, BULTO_C)]
    hist = tres_bultos(*eventos, correccion_a(E.EN_RUTA, LUNES, 15, bulto=BULTO_A))
    (m,) = mov(hist, LUNES, tramo=LUNES)
    assert (m.codigo, m.bultos) == (M.ENTREGADO_PARCIAL, 2)
    assert set(m.eventos) == {e.evento.id for e in eventos[1:]}


def test_entrega_deshecha_y_vuelta_a_registrar_cuenta_una_vez() -> None:
    hist = en_ruta(exito(LUNES), correccion_a(E.EN_RUTA, LUNES, 14), exito(LUNES, hora=16))
    (m,) = mov(hist, LUNES, tramo=LUNES)
    assert (m.codigo, m.hecho_en) == (M.ENTREGADO, en(LUNES, 16))


def test_correccion_de_zona_o_desde_un_paso_interno_no_sale() -> None:
    zona = h(T.CORRECCION, LUNES, payload={"motivo": "prueba", "zona_id": str(uuid.uuid4())})
    assert mov(en_ruta(zona), LUNES, tramo=LUNES) == []
    interno = en_ruta(correccion_a(E.DISPONIBLE_ASIGNACION, LUNES))
    informados = {p.evento.id for p in recorrer(interno)}
    assert mov(interno, LUNES, informados - {interno.eventos[-1].evento.id}, tramo=LUNES) == []


def _danado(*despues: EventoHistoria) -> Historia:
    """Bodega recibe el lunes y marca el daño en el mismo acto (`recepcion.lecturas`)."""
    creado = h(T.ENVIO_CREADO, 1)
    return historia(
        creado, h(T.RECEPCION_ESCANEO, LUNES, hora=9), h(T.DIFERENCIA_RECEPCION, LUNES, hora=10), *despues
    )


def test_recepcion_con_dano_deshecha_antes_de_informar_no_sale() -> None:
    assert codigos(mov(_danado(), LUNES)) == [M.RECIBIDO]
    assert mov(_danado(correccion_a(E.GUIA_CREADA, LUNES, 15)), LUNES) == []


def test_recepcion_con_dano_deshecha_despues_de_informar_sale_como_correccion() -> None:
    hist = _danado(correccion_a(E.GUIA_CREADA, MARTES))
    (m,) = mov(hist, MARTES, ids(mov(hist, LUNES)))
    assert (m.codigo, m.corregido) == (M.CORRECCION, M.RECIBIDO)


def test_quitar_solo_el_dano_no_deshace_la_recepcion() -> None:
    sin_dano = correccion_a(E.RECIBIDO_BODEGA, LUNES, 15)
    hist = _danado(sin_dano, correccion_a(E.GUIA_CREADA, MARTES))
    ayer = mov(hist, LUNES)
    assert codigos(ayer) == [M.RECIBIDO]
    assert sin_dano.evento.id not in ids(ayer)
    # La recepción sigue siendo lo que deshace la corrección siguiente.
    assert codigos(mov(hist, MARTES, ids(ayer))) == [M.CORRECCION]


# --- intentos y totales ------------------------------------------------------------------------------


def test_intento_por_dia_de_bogota() -> None:
    hist = en_ruta(
        fallido(LUNES, 9),
        fallido(LUNES, 11, "DIRECCION_ERRADA"),
        h(T.REPROGRAMADO, LUNES, hora=12),
        h(T.RUTA_INICIADA, MARTES, hora=7),
        fallido(MARTES, 9),
    )
    lunes = [m for m in mov(hist, LUNES, tramo=LUNES) if m.codigo is M.NOVEDAD]
    assert [(m.intento, m.causa_codigo) for m in lunes] == [(1, "CLIENTE_AUSENTE"), (1, "DIRECCION_ERRADA")]
    (martes,) = [m for m in mov(hist, MARTES, ids(mov(hist, LUNES))) if m.codigo is M.NOVEDAD]
    assert martes.intento == 2


def test_correccion_deshace_las_dos_novedades_que_dejaron_el_estado() -> None:
    hist = en_ruta(fallido(LUNES, 9), fallido(LUNES, 11), correccion_a(E.EN_RUTA, LUNES, 15))
    assert mov(hist, LUNES, tramo=LUNES) == []


def test_totales_cuentan_envios_distintos_por_clase() -> None:
    uno, dos = uuid.uuid4(), uuid.uuid4()

    def fila(envio: uuid.UUID, codigo: CodigoMovimiento) -> FilaMovimiento:
        return FilaMovimiento(
            envio_id=envio,
            guia_lucg="G",
            movimiento=codigo,
            hecho_en=en(LUNES),
            registrado_en=en(LUNES),
            registrada_despues=False,
            bultos=1,
        )

    t = totales_de_movimientos(
        [
            fila(uno, M.RECIBIDO),
            fila(uno, M.NOVEDAD),
            fila(uno, M.NOVEDAD),
            fila(uno, M.ENTREGADO_PARCIAL),
            fila(uno, M.REPROGRAMADO),
            fila(uno, M.FALTANTE),
            fila(dos, M.ENTREGADO),
            fila(dos, M.ENTREGADO_TERCERO),
            fila(dos, M.DEVUELTO),
        ]
    )
    assert (t.recibidos, t.entregados, t.con_novedad, t.devueltos) == (1, 1, 1, 1)
