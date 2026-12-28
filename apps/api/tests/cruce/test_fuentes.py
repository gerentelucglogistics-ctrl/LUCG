"""Las fuentes del día contra la base: plataforma, bodega, app y archivos (ADR-038 §1 a §3).

Todo corre en la transacción de `sesion_lucg`. Los hechos de los archivos se siembran directos en las tablas
`cruce_*`: leer el original es de otro módulo.
"""

import uuid
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.modules.cruce import fuentes
from app.modules.cruce.comparacion import RegistrosPropios
from app.modules.cruce.tipos import TipoArchivoCruce
from app.modules.envios.cargos import registrar_cargo_generado, registrar_reverso_cargo
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.envios.conftest import (
    UBICACION,
    Actores,
    bultos_detalle,
    crear_actores,
    datos_envio,
    entregar_bulto,
    llevar_a_ruta,
    nuevo_evento,
    sembrar_envio,
)
from tests.fabricas import BODEGA_PRINCIPAL, crear_actor, crear_cuenta_imile, fijar_contexto

#: Días pasados: sábado y domingo, y un lunes a miércoles.
SABADO, DOMINGO = date(2026, 10, 3), date(2026, 10, 4)
D1, D2, D3 = date(2026, 10, 5), date(2026, 10, 6), date(2026, 10, 7)

CUENTAN = frozenset(
    {
        TipoEvento.ENVIO_CREADO,
        TipoEvento.RELACION_IMPORTADA,
        TipoEvento.RECEPCION_ESCANEO,
        TipoEvento.RECEPCION_CERRADA,
        TipoEvento.DIFERENCIA_RECEPCION,
        TipoEvento.CLASIFICADO,
        TipoEvento.BLOQUEADO,
        TipoEvento.DESBLOQUEADO,
        TipoEvento.ASIGNADO,
        TipoEvento.DESASIGNADO,
        TipoEvento.CUSTODIA_REPARTIDOR,
        TipoEvento.RUTA_INICIADA,
        TipoEvento.INTENTO_EXITOSO,
        TipoEvento.INTENTO_PARCIAL,
        TipoEvento.INTENTO_FALLIDO,
        TipoEvento.NOVEDAD_DECISION,
        TipoEvento.REPROGRAMADO,
        TipoEvento.TRANSFERENCIA,
        TipoEvento.RETORNO_BODEGA,
        TipoEvento.FALTANTE,
        TipoEvento.LOTE_DEVOLUCION,
        TipoEvento.DEVUELTO,
        TipoEvento.ENTREGA_TRANSPORTADOR_TERCERO,
        TipoEvento.SINIESTRO,
        TipoEvento.ANULADO,
        TipoEvento.RECAUDO_COBRADO,
        TipoEvento.RECAUDO_LEGALIZADO,
        TipoEvento.RECAUDO_GIRADO,
        TipoEvento.IMILE_LLEGADA,
        TipoEvento.IMILE_ENTREGA,
        TipoEvento.CORRECCION,  # menos la que reversa un cargo
    }
)
NO_CUENTAN = frozenset({TipoEvento.CARGO_GENERADO})


def guia_unica() -> str:
    return f"FTE{uuid.uuid4().hex[:12].upper()}"


def a_las(dia: date, hora: int = 12) -> datetime:
    return datetime.combine(dia, time(hora), BOGOTA)


def llegada(s: Session, cuenta: uuid.UUID, dia: date, guia: str | None = None) -> tuple[str, uuid.UUID]:
    guia = guia or guia_unica()
    r = registrar_evento(
        s,
        nuevo_evento(
            TipoEvento.IMILE_LLEGADA,
            ActorTipo.CONECTOR,
            ubicacion_id=UBICACION,
            hora_dispositivo=a_las(dia, 8),
        ),
        envio_nuevo=datos_envio(cuenta, guia),
    )
    return guia, r.envio_id


def entrega_imile(s: Session, envio: uuid.UUID, hora: datetime) -> None:
    registrar_evento(
        s,
        nuevo_evento(TipoEvento.IMILE_ENTREGA, ActorTipo.CONECTOR, envio_id=envio, hora_dispositivo=hora),
    )


def insertar(
    s: Session,
    cuenta: uuid.UUID,
    envio: uuid.UUID,
    tipo: TipoEvento,
    hora: datetime,
    actor: ActorTipo = ActorTipo.USUARIO,
    corrige: uuid.UUID | None = None,
    payload: str = "{}",
    registrado: datetime | None = None,
) -> uuid.UUID:
    """Evento tal cual, sin la matriz: aquí importan el tipo, el actor y la hora."""
    id_ = uuid.uuid4()
    s.execute(
        text(
            "insert into app.eventos (id, envio_id, cuenta_id, tipo, hora_servidor, hora_dispositivo,"
            " actor_tipo, payload, corrige_evento_id) values (:id, :e, :c, cast(:t as app.tipo_evento), :s,"
            " :h, cast(:a as app.actor_tipo), cast(:p as jsonb), :x)"
        ),
        {
            "id": id_,
            "e": envio,
            "c": cuenta,
            "t": tipo.value,
            "h": hora,
            "s": registrado or hora,
            "a": actor.value,
            "p": payload,
            "x": corrige,
        },
    )
    return id_


def corregir(s: Session, envio: uuid.UUID, destino: EstadoOperativo) -> None:
    fijar_contexto(s, "lucg", None, ["coordinador"])
    registrar_evento(
        s,
        nuevo_evento(
            TipoEvento.CORRECCION,
            ActorTipo.USUARIO,
            actor_id=crear_actor(s, "coordinador"),
            envio_id=envio,
            payload={"estado_destino": destino.value, "motivo": "Prueba"},
        ),
    )


def lectura_de_conteo(
    s: Session, cuenta: uuid.UUID | None, codigo: str, dia: date, envio: uuid.UUID | None = None
) -> None:
    usuario = crear_actor(s, "bodega")
    conteo = s.execute(
        text("select id from app.conteos_inventario where bodega_id = :b and estado = 'ABIERTO' limit 1"),
        {"b": BODEGA_PRINCIPAL},
    ).scalar_one_or_none()
    if conteo is None:
        conteo = s.execute(
            text("insert into app.conteos_inventario (bodega_id, abierto_por) values (:b, :u) returning id"),
            {"b": BODEGA_PRINCIPAL, "u": usuario},
        ).scalar_one()
    bulto = None if envio is None else bultos_detalle(s, envio)[0]["id"]
    s.execute(
        text(
            "insert into app.conteo_lecturas (conteo_id, cuenta_id, codigo_leido, resultado, envio_id,"
            " bulto_id, leido_por, leido_en) values (:k, :c, :codigo, :r, :e, :b, :u, :h)"
        ),
        {
            "k": conteo,
            "c": cuenta,
            "codigo": codigo,
            "r": "NO_IDENTIFICADO" if envio is None else "IDENTIFICADO",
            "e": envio,
            "b": bulto,
            "u": usuario,
            "h": a_las(dia, 9),
        },
    )


def sembrar_archivo(
    s: Session,
    cuenta: uuid.UUID,
    tipo: TipoArchivoCruce,
    hechos: list[tuple[str, datetime]],
    *,
    cargado: datetime,
    ilegibles: str = "[]",
    error: str | None = None,
) -> None:
    importacion = s.execute(
        text(
            "insert into app.importaciones (cuenta_id, tipo, origen, sha256, nombre_archivo, ruta_storage,"
            " estado) values (:c, :t, 'CLI', :h, 'x.xlsx', :r, 'COMPLETADA') returning id"
        ),
        {"c": cuenta, "t": tipo.value, "h": uuid.uuid4().hex * 2, "r": f"prueba/{uuid.uuid4()}"},
    ).scalar_one()
    dias = [h.astimezone(BOGOTA).date() for _, h in hechos]
    archivo = s.execute(
        text(
            "insert into app.cruce_archivos (cuenta_id, importacion_id, tipo, sha256, cargado_en, filas,"
            " ilegibles, primer_dia, ultimo_dia, error) values (:c, :i, :t, :h, :cargado, :n,"
            " cast(:il as jsonb), :p, :u, :e) returning id"
        ),
        {
            "c": cuenta,
            "i": importacion,
            "t": tipo.value,
            "h": "a" * 64,
            "cargado": cargado,
            "n": len(hechos),
            "il": ilegibles,
            "p": min(dias, default=None),
            "u": max(dias, default=None),
            "e": error,
        },
    ).scalar_one()
    for guia, hora in hechos:
        s.execute(
            text(
                "insert into app.cruce_hechos (cuenta_id, archivo_id, tipo, guia, hora, dia)"
                " values (:c, :a, :t, :g, :h, :d)"
            ),
            {
                "c": cuenta,
                "a": archivo,
                "t": tipo.value,
                "g": guia,
                "h": hora,
                "d": hora.astimezone(BOGOTA).date(),
            },
        )


# --- la plataforma --------------------------------------------------------------------------------------


def test_una_entrega_importada_y_corregida_despues_no_esta_entregada_en_su_dia(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    guia, envio = llegada(s, cuenta, D1)
    entrega_imile(s, envio, a_las(D2))
    antes = fuentes.plataforma(s, cuenta, D2).envios[guia]
    assert (antes.entrega, antes.con_hoja, antes.pendiente) == (a_las(D2), False, False)
    assert antes.pendiente_anterior

    corregir(s, envio, EstadoOperativo.RECIBIDO_BODEGA)

    despues = fuentes.plataforma(s, cuenta, D2).envios[guia]
    assert (despues.entrega, despues.pendiente, despues.excluido) == (None, True, False)
    assert despues.estado is EstadoOperativo.RECIBIDO_BODEGA
    assert despues.llegada == a_las(D1, 8)


def test_un_pendiente_se_lee_al_cierre_de_cada_dia(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    guia, envio = llegada(s, cuenta, D1)
    entrega_imile(s, envio, a_las(D3))

    por_dia = {d: fuentes.plataforma(s, cuenta, d).envios[guia] for d in (D1, D2, D3)}

    assert {d: (e.pendiente, e.pendiente_anterior) for d, e in por_dia.items()} == {
        D1: (True, False),
        D2: (True, True),
        D3: (False, True),
    }


def test_lo_terminado_antes_de_la_ventana_no_se_lee_aunque_se_haya_registrado_hoy(
    sesion_lucg: Session,
) -> None:
    """La carga inicial registra meses de historia el mismo día: de lo terminado manda la hora del hecho."""
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    dia = hoy_bogota() - timedelta(days=20)
    viejo, envio_viejo = llegada(s, cuenta, dia - timedelta(days=10))
    entrega_imile(s, envio_viejo, a_las(dia - timedelta(days=9)))
    pendiente, envio_pendiente = llegada(s, cuenta, dia - timedelta(days=10))
    entrega_imile(s, envio_pendiente, a_las(dia + timedelta(days=5)))
    posterior, _ = llegada(s, cuenta, dia + timedelta(days=1))

    envios = fuentes.plataforma(s, cuenta, dia).envios

    assert viejo not in envios and posterior not in envios
    assert (envios[pendiente].pendiente, envios[pendiente].pendiente_anterior) == (True, True)


def test_un_anulado_queda_excluido_de_pendientes(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    guia, envio = llegada(s, cuenta, D1)
    insertar(
        s,
        cuenta,
        envio,
        TipoEvento.CORRECCION,
        a_las(D2),
        payload='{"estado_destino": "ANULADO", "motivo": "Prueba"}',
        registrado=datetime.now(BOGOTA),  # después de la llegada, como se aplica la historia
    )

    e = fuentes.plataforma(s, cuenta, D2).envios[guia]

    assert (e.excluido, e.pendiente, e.pendiente_anterior) == (True, False, True)


def test_la_entrega_en_la_app_confirmada_por_imile_cuenta_una_vez_y_es_propia(sesion_lucg: Session) -> None:
    s = sesion_lucg
    hoy = hoy_bogota()
    cuenta = crear_cuenta_imile(s)
    actores: Actores = crear_actores(s)
    guia, envio = llegada(s, cuenta, hoy - timedelta(days=1))
    llevar_a_ruta(s, actores, envio)
    entregar_bulto(s, actores, envio)
    entrega_imile(s, envio, datetime.now(BOGOTA))

    p = fuentes.plataforma(s, cuenta, hoy)
    propios = fuentes.propios(s, cuenta, hoy)

    assert p.envios[guia].entrega is not None
    assert p.envios[guia].con_hoja
    assert list(propios.entregas) == [guia]
    assert propios.entregas[guia].envio_id == envio
    assert list(propios.vistos) == [guia]


def test_la_hora_de_la_app_se_conserva_cuando_imile_adelanta_la_entrega(sesion_lucg: Session) -> None:
    s = sesion_lucg
    hoy = hoy_bogota()
    ayer = hoy - timedelta(days=1)
    cuenta = crear_cuenta_imile(s)
    actores: Actores = crear_actores(s)
    guia, envio = llegada(s, cuenta, hoy - timedelta(days=2))
    solo_imile, otro = llegada(s, cuenta, hoy - timedelta(days=2))
    llevar_a_ruta(s, actores, envio)
    entregar_bulto(s, actores, envio)
    entrega_imile(s, envio, a_las(ayer, 18))
    entrega_imile(s, otro, a_las(ayer, 18))

    envios = fuentes.plataforma(s, cuenta, ayer).envios

    assert envios[guia].entrega == envios[solo_imile].entrega == a_las(ayer, 18)
    propia = envios[guia].entrega_propia
    assert propia is not None and propia.astimezone(BOGOTA).date() == hoy
    assert envios[solo_imile].entrega_propia is None


def test_una_historia_ilegible_sale_con_su_error_y_sus_horas(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    envio = sembrar_envio(s, cuenta, [], estado=EstadoOperativo.EN_RUTA)

    envios = fuentes.plataforma(s, cuenta, hoy_bogota()).envios

    (e,) = envios.values()
    assert (e.envio_id, e.error, e.pendiente, e.entrega) == (envio, "TransicionInvalida", False, None)


def test_un_envio_de_otra_cuenta_nunca_aparece(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta, otra = crear_cuenta_imile(s), crear_cuenta_imile(s)
    guia, _ = llegada(s, cuenta, D1)
    _, ajeno = llegada(s, otra, D1)
    lectura_de_conteo(s, otra, "AJENA", D1, ajeno)
    sembrar_archivo(s, otra, TipoArchivoCruce.LLEGADA, [("AJENA-ARCHIVO", a_las(D1))], cargado=a_las(D2))

    assert list(fuentes.plataforma(s, cuenta, D1).envios) == [guia]
    assert fuentes.plataforma(s, cuenta, D1).registros == 1
    assert fuentes.propios(s, cuenta, D1) == RegistrosPropios({}, {}, 0)
    assert fuentes.archivos_del_dia(s, cuenta, D1).llegadas == {}


def test_las_consultas_no_crecen_con_el_numero_de_envios(sesion_lucg: Session) -> None:
    s = sesion_lucg

    def consultas(cuantos: int) -> int:
        cuenta = crear_cuenta_imile(s)
        for _ in range(cuantos):
            _, envio = llegada(s, cuenta, D1)
            entrega_imile(s, envio, a_las(D2))
        sentencias: list[str] = []

        def contar(*args: Any) -> None:
            sentencias.append(args[2])

        conexion = s.connection()
        event.listen(conexion, "before_cursor_execute", contar)
        try:
            fuentes.archivos_del_dia(s, cuenta, D2)
            fuentes.plataforma(s, cuenta, D2)
            fuentes.propios(s, cuenta, D2)
        finally:
            event.remove(conexion, "before_cursor_execute", contar)
        return len(sentencias)

    assert consultas(2) == consultas(6)


# --- lo que cuenta como operación (D-08) ----------------------------------------------------------------


def test_cada_tipo_de_evento_esta_clasificado() -> None:
    assert CUENTAN | NO_CUENTAN == set(TipoEvento)
    assert not CUENTAN & NO_CUENTAN
    assert set(fuentes.NO_ES_OPERACION) == NO_CUENTAN


def test_cada_tipo_de_operacion_cuenta_como_registro_de_su_dia(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    _, envio = llegada(s, cuenta, SABADO)
    for n, tipo in enumerate(sorted(CUENTAN)):
        dia = D1 + timedelta(days=n)
        insertar(s, cuenta, envio, tipo, a_las(dia))
        assert fuentes.plataforma(s, cuenta, dia).registros == 1, tipo
        assert fuentes.propios(s, cuenta, dia).registros == 1, tipo
    assert fuentes.plataforma(s, cuenta, DOMINGO).registros == 0


def test_un_cargo_y_su_reverso_no_son_registro_ni_visto(sesion_lucg: Session) -> None:
    s = sesion_lucg
    hoy = hoy_bogota()
    cuenta = crear_cuenta_imile(s)
    guia, envio = llegada(s, cuenta, D1)
    cargo = uuid.uuid4()
    registrar_cargo_generado(s, cargo_id=cargo, envio_id=envio, payload={"valor": "1"})
    registrar_reverso_cargo(
        s,
        reverso_id=uuid.uuid4(),
        envio_id=envio,
        cargo_id=cargo,
        actor_id=crear_actor(s, "coordinador"),
        motivo="Prueba de reverso",
        cargo={"valor": "-1"},
    )

    assert fuentes.plataforma(s, cuenta, hoy).registros == 0
    assert fuentes.propios(s, cuenta, hoy) == RegistrosPropios({}, {}, 0)

    corregir(s, envio, EstadoOperativo.RECIBIDO_BODEGA)  # cualquier otra corrección sí

    assert fuentes.plataforma(s, cuenta, hoy).registros == 1
    assert list(fuentes.propios(s, cuenta, hoy).vistos) == [guia]


def test_el_archivo_del_sabado_importado_el_domingo_cuenta_el_sabado(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    llegada(s, cuenta, SABADO)  # la hora del servidor es la de ahora

    assert fuentes.plataforma(s, cuenta, SABADO).registros == 1
    assert fuentes.plataforma(s, cuenta, DOMINGO).registros == 0
    assert fuentes.propios(s, cuenta, SABADO).registros == 0  # es del conector


# --- el conteo ------------------------------------------------------------------------------------------


def test_un_bulto_leido_en_el_conteo_aparece_como_visto(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    guia, envio = llegada(s, cuenta, SABADO)
    lectura_de_conteo(s, cuenta, "CUALQUIER-BULTO", D1, envio)
    sin_cuenta, desconocida = guia_unica(), guia_unica()
    sembrar_archivo(s, cuenta, TipoArchivoCruce.LLEGADA, [(sin_cuenta, a_las(SABADO))], cargado=a_las(D2))
    lectura_de_conteo(s, None, f" {sin_cuenta.lower()} ", D1)
    lectura_de_conteo(s, None, desconocida, D1)

    propios = fuentes.propios(s, cuenta, D1)

    assert {g: v.envio_id for g, v in propios.vistos.items()} == {guia: envio, sin_cuenta: None}
    assert propios.registros == 2
    assert fuentes.plataforma(s, cuenta, D1).registros == 0


# --- los archivos ---------------------------------------------------------------------------------------


def test_los_archivos_del_dia(sesion_lucg: Session) -> None:
    s = sesion_lucg
    cuenta = crear_cuenta_imile(s)
    a, b = guia_unica(), guia_unica()
    ilegible = '[{"fila": 3, "guia": null, "motivo": "GUIA_ILEGIBLE"}]'
    sembrar_archivo(
        s,
        cuenta,
        TipoArchivoCruce.LLEGADA,
        [(a, a_las(D2)), (b, a_las(D1))],
        cargado=a_las(D3),
        ilegibles=ilegible,
    )
    sembrar_archivo(s, cuenta, TipoArchivoCruce.LLEGADA, [(a, a_las(D1))], cargado=a_las(D3))
    sembrar_archivo(s, cuenta, TipoArchivoCruce.ENTREGAS, [(a, a_las(D2, 15))], cargado=a_las(D3))
    sembrar_archivo(s, cuenta, TipoArchivoCruce.ENTREGAS, [], cargado=a_las(D3), error="LIBRO_ILEGIBLE")

    archivos = fuentes.archivos_del_dia(s, cuenta, D2)

    assert archivos.llegadas == {a: a_las(D1), b: a_las(D1)}  # la más temprana de cada guía
    assert archivos.entregas == {a: a_las(D2, 15)}
    assert archivos.hechos == 2
    assert sorted((x.tipo, x.primer_dia, x.ultimo_dia, len(x.ilegibles)) for x in archivos.archivos) == [
        (TipoArchivoCruce.ENTREGAS, D2, D2, 0),
        (TipoArchivoCruce.LLEGADA, D1, D1, 0),
        (TipoArchivoCruce.LLEGADA, D1, D2, 1),
    ]
    assert archivos.pendiente(a, D1)
    assert not archivos.pendiente(a, D2)
    assert archivos.pendiente(b, D2)
