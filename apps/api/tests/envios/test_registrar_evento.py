"""registrar_evento contra Postgres local con RLS y el trigger de D-02 activos (D-01, D-03..D-07, D-11, D-12).

Todo corre en la transacción externa de `sesion_lucg` (contexto interno coordinador) y se revierte al final:
nunca se borran eventos.
"""

import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.modules.envios import servicio
from app.modules.envios.consulta import obtener_envio
from app.modules.envios.derivacion import Proyeccion, derivar_estado
from app.modules.envios.errores import (
    BultoNoEncontrado,
    CodigoDeOtroEnvio,
    CuentaInactiva,
    EnvioNoEncontrado,
    EventoIdReutilizado,
    PayloadInvalido,
    ReglasContratoInvalidas,
    TransicionInvalida,
)
from app.modules.envios.esquemas import CLAVE_ORIGEN, DatosEnvioNuevo, EventoNuevo, EventoRegistrado
from app.modules.envios.estados import (
    MARCA_CONFLICTO,
    MARCA_SIN_LLEGADA,
    ActorTipo,
    EstadoFacturacion,
    EstadoOperativo,
    EstadoRecaudo,
    TipoCustodia,
    TipoEvento,
)
from app.modules.envios.plazos import BOGOTA, calcular_fecha_limite
from app.modules.envios.servicio import registrar_evento
from app.modules.tarifas import precios
from tests.envios.conftest import (
    PAYLOAD_SINIESTRO,
    UBICACION,
    Actores,
    bultos_detalle,
    comparar_con_derivacion,
    datos_envio,
    de_usuario,
    entregar_bulto,
    envio_dos_bultos,
    eventos_aplicables,
    hoja_de,
    llevar_a_ruta,
    nuevo_evento,
    payload_bodega,
    payload_rutas,
)
from tests.fabricas import crear_contrato, crear_cuenta, fijar_contexto, poner_estado_cuenta

LLEGADA, ENTREGA = TipoEvento.IMILE_LLEGADA, TipoEvento.IMILE_ENTREGA
SIN_NADA = {"referencias": 0, "bultos": 0, "envios": 0, "eventos": 0}
CONECTOR, USUARIO = ActorTipo.CONECTOR, ActorTipo.USUARIO


def _guia() -> str:
    return f"GUIA{uuid.uuid4().hex[:10].upper()}"


def _llegada(
    s: Session, cuenta: uuid.UUID, guia: str, *, datos: DatosEnvioNuevo | None = None, **kw: Any
) -> tuple[EventoNuevo, EventoRegistrado]:
    """IMILE_LLEGADA del conector; deja custodia BODEGA, así que lleva la bodega del catálogo (D-11)."""
    ev = nuevo_evento(LLEGADA, CONECTOR, **{"ubicacion_id": UBICACION, **kw})
    return ev, registrar_evento(s, ev, envio_nuevo=datos or datos_envio(cuenta, guia))


def _envio(s: Session, envio_id: uuid.UUID) -> Any:
    return s.execute(text("select * from app.envios where id = :id"), {"id": envio_id}).mappings().one()


def _bultos(s: Session, envio_id: uuid.UUID) -> list[Any]:
    return list(
        s.execute(
            text("select * from app.bultos where envio_id = :id order by codigo"), {"id": envio_id}
        ).mappings()
    )


def _conteo_eventos(s: Session, envio_id: uuid.UUID) -> int:
    return int(
        s.execute(
            text("select count(*) from app.eventos where envio_id = :id"), {"id": envio_id}
        ).scalar_one()
    )


def _conteo_guia(s: Session, cuenta: uuid.UUID, guia: str) -> dict[str, int]:
    """Envíos, bultos, referencias y eventos que existan para una guía de la cuenta."""
    sql = {
        "referencias": "select count(*) from app.referencias_externas where cuenta_id = :c and valor = :g",
        "bultos": "select count(*) from app.bultos where cuenta_id = :c and codigo = :g",
        "envios": (
            "select count(*) from app.envios e where e.cuenta_id = :c and exists"
            " (select 1 from app.bultos b where b.envio_id = e.id and b.codigo = :g)"
        ),
        "eventos": (
            "select count(*) from app.eventos v join app.referencias_externas r on r.envio_id = v.envio_id"
            " where r.cuenta_id = :c and r.valor = :g"
        ),
    }
    return {k: int(s.execute(text(q), {"c": cuenta, "g": guia}).scalar_one()) for k, q in sql.items()}


def _proyeccion(fila: Any) -> tuple[Any, ...]:
    return (
        fila["estado_operativo"],
        fila["custodia_tipo"],
        fila["custodia_id"],
        fila["estado_recaudo"],
        fila["estado_facturacion"],
        sorted(fila["marcas"]),
    )


def _evento_guardado(s: Session, evento_id: uuid.UUID) -> Any:
    return (
        s.execute(
            text("select *, coordenadas[0] as cx, coordenadas[1] as cy from app.eventos where id = :id"),
            {"id": evento_id},
        )
        .mappings()
        .one()
    )


# --- creación (D-07) -------------------------------------------------------------------------------


def test_creacion_llegada_crea_envio_bulto_referencia_y_evento(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    ubicacion = UBICACION
    ev, r = _llegada(sesion_lucg, cuenta, guia, ubicacion_id=ubicacion)

    assert r.duplicado is False and r.conflicto is None
    assert r.estado_operativo is EstadoOperativo.RECIBIDO_BODEGA
    envio = _envio(sesion_lucg, r.envio_id)
    assert envio["cuenta_id"] == cuenta
    assert envio["estado_operativo"] == "RECIBIDO_BODEGA"
    assert envio["custodia_tipo"] == "BODEGA" and envio["custodia_id"] == ubicacion
    assert re.fullmatch(r"LUCG\d{9}", envio["guia_lucg"])
    bultos = _bultos(sesion_lucg, r.envio_id)
    assert [(b["codigo"], b["estado"], b["custodia_tipo"]) for b in bultos] == [
        (guia, "RECIBIDO_BODEGA", "BODEGA")
    ]
    refs = sesion_lucg.execute(
        text("select tipo, valor from app.referencias_externas where envio_id = :id"), {"id": r.envio_id}
    ).all()
    assert [tuple(x) for x in refs] == [("guia_aliado", guia)]
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1
    assert _evento_guardado(sesion_lucg, ev.id)["envio_id"] == r.envio_id


def test_creacion_existente_reutiliza_el_envio(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    _, primero = _llegada(sesion_lucg, cuenta, guia)
    segundo = registrar_evento(
        sesion_lucg, nuevo_evento(ENTREGA, CONECTOR), envio_nuevo=datos_envio(cuenta, guia)
    )
    assert segundo.envio_id == primero.envio_id
    assert segundo.estado_operativo is EstadoOperativo.ENTREGADO
    assert _conteo_guia(sesion_lucg, cuenta, guia) == {
        "referencias": 1,
        "bultos": 1,
        "envios": 1,
        "eventos": 2,
    }


def test_creacion_con_envio_id_distinto_de_la_referencia_es_payload_invalido(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    _, r = _llegada(sesion_lucg, cuenta, guia)
    ev = nuevo_evento(ENTREGA, CONECTOR, envio_id=uuid.uuid4())
    with pytest.raises(PayloadInvalido):
        registrar_evento(sesion_lucg, ev, envio_nuevo=datos_envio(cuenta, guia))
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1


@pytest.mark.parametrize(
    "cambio",
    [
        {"referencias": [("guia_aliado", "A1"), ("guia_aliado", " A1 ")]},
        {"bultos": ["B1", "B1 "]},
    ],
)
def test_creacion_duplicados_en_la_entrada_se_rechazan(cambio: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="repet"):
        datos_envio(uuid.uuid4(), "A1", **cambio)


def test_creacion_destinatario_no_json_se_rechaza() -> None:
    with pytest.raises(ValidationError, match="JSON"):
        datos_envio(uuid.uuid4(), "G1", destinatario={"nacido": datetime(2000, 1, 1, tzinfo=UTC)})


def test_creacion_remitente_se_guarda_tal_cual(sesion_lucg: Session) -> None:
    """D-04 (R01): la cuenta OCASIONAL exige remitente; se guarda por el único camino de escritura."""
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    remitente = {"nombre": "Tienda X", "telefono": "3001234567"}
    _, r = _llegada(sesion_lucg, cuenta, guia, datos=datos_envio(cuenta, guia, remitente=remitente))
    assert _envio(sesion_lucg, r.envio_id)["remitente"] == remitente


def test_creacion_sin_remitente_queda_vacio(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    _, r = _llegada(sesion_lucg, cuenta, guia)
    assert _envio(sesion_lucg, r.envio_id)["remitente"] == {}


def test_creacion_remitente_no_json_se_rechaza() -> None:
    with pytest.raises(ValidationError, match="JSON"):
        datos_envio(uuid.uuid4(), "G1", remitente={"desde": datetime(2000, 1, 1, tzinfo=UTC)})


def test_creacion_bulto_se_normaliza_como_las_referencias() -> None:
    """Lo que se guarda es lo que el resolvedor busca: sin espacios y de 1 a 100 caracteres."""
    assert datos_envio(uuid.uuid4(), "G1", bultos=["  B1  "]).bultos == ["B1"]
    with pytest.raises(ValidationError):
        datos_envio(uuid.uuid4(), "G1", bultos=["B" * 101])


def test_creacion_codigo_de_otro_envio_es_error_de_dominio_y_no_deja_nada(sesion_lucg: Session) -> None:
    """Una referencia externa es única por cuenta: la de otro envío es CodigoDeOtroEnvio (409)."""
    cuenta, ajena, guia = crear_cuenta(sesion_lucg), _guia(), _guia()
    _, r = _llegada(sesion_lucg, cuenta, ajena)
    referencias = [("guia_aliado", guia), ("guia_aliado", ajena)]
    with pytest.raises(CodigoDeOtroEnvio) as e:
        _llegada(sesion_lucg, cuenta, guia, datos=datos_envio(cuenta, guia, referencias=referencias))
    assert (e.value.codigo, e.value.status) == ("CODIGO_DE_OTRO_ENVIO", 409)
    assert _conteo_guia(sesion_lucg, cuenta, guia) == SIN_NADA
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1


def test_codigo_de_bulto_repetido_entre_envios_de_la_cuenta_se_admite(sesion_lucg: Session) -> None:
    """Códigos de bulto únicos por envío (0018, ADR-026): un rótulo genérico se repite en la cuenta."""
    cuenta, guia_a, guia_b, rotulo = crear_cuenta(sesion_lucg), _guia(), _guia(), _guia()
    _, a = _llegada(sesion_lucg, cuenta, guia_a, datos=datos_envio(cuenta, guia_a, bultos=[rotulo]))
    _, b = _llegada(sesion_lucg, cuenta, guia_b, datos=datos_envio(cuenta, guia_b, bultos=[guia_b, rotulo]))
    assert a.envio_id != b.envio_id
    envios_con_rotulo = sesion_lucg.execute(
        text("select envio_id from app.bultos where cuenta_id = :c and codigo = :r"),
        {"c": cuenta, "r": rotulo},
    ).scalars()
    assert sorted(envios_con_rotulo) == sorted([a.envio_id, b.envio_id])


# --- fecha_limite y facturación (A6, D-15) -------------------------------------------------------


def test_fecha_limite_desde_contrato_vigente(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, {"plazo_dias": 2, "plazo_corte": "fin_de_dia"})
    martes_10 = datetime(2026, 12, 1, 10, 0, tzinfo=BOGOTA)
    _, r = _llegada(sesion_lucg, cuenta, _guia(), hora_dispositivo=martes_10)
    assert _envio(sesion_lucg, r.envio_id)["fecha_limite"] == datetime(2026, 12, 4, 4, 59, tzinfo=UTC)


def test_fecha_limite_nula_sin_contrato_y_facturable_por_defecto(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    envio = _envio(sesion_lucg, r.envio_id)
    assert envio["fecha_limite"] is None
    assert envio["estado_facturacion"] == "NO_FACTURABLE"
    registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id))
    assert _envio(sesion_lucg, r.envio_id)["estado_facturacion"] == "FACTURABLE"  # «ENTREGADO» por defecto


def test_fecha_limite_sin_hora_dispositivo_usa_hora_servidor(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, {"plazo_dias": 1, "plazo_corte": "horas"})
    _, r = _llegada(sesion_lucg, cuenta, _guia(), hora_dispositivo=None)
    envio = _envio(sesion_lucg, r.envio_id)
    assert (envio["fecha_limite"] - r.hora_servidor).total_seconds() == 24 * 3600


@pytest.mark.parametrize("marca", ["FUTURA", "ANTERIOR_A_ASIGNACION"])
def test_fecha_limite_hora_efectiva_con_hora_descartada_usa_hora_servidor(
    sesion_lucg: Session, marca: str
) -> None:
    """D-17: con `hora_dispositivo_descartada` la llegada es la hora del servidor, no la del teléfono."""
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, {"plazo_dias": 1, "plazo_corte": "horas"})
    adelantada = datetime.now(UTC) + timedelta(days=400)
    ev = nuevo_evento(LLEGADA, CONECTOR, ubicacion_id=UBICACION, hora_dispositivo=adelantada)
    r = registrar_evento(
        sesion_lucg,
        ev,
        envio_nuevo=datos_envio(cuenta, _guia()),
        anotaciones={"hora_dispositivo_descartada": marca},
    )
    assert _envio(sesion_lucg, r.envio_id)["fecha_limite"] == r.hora_servidor + timedelta(days=1)
    assert _evento_guardado(sesion_lucg, ev.id)["hora_dispositivo"] == adelantada  # la columna no cambia


def test_fecha_limite_hora_efectiva_sin_marca_usa_hora_dispositivo(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, {"plazo_dias": 1, "plazo_corte": "horas"})
    hora = datetime.now(UTC) - timedelta(hours=5)
    _, r = _llegada(sesion_lucg, cuenta, _guia(), hora_dispositivo=hora)
    assert _envio(sesion_lucg, r.envio_id)["fecha_limite"] == hora + timedelta(days=1)


def test_facturable_por_contrato_en_llegada(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, {"evento_facturable": "RECIBIDO_BODEGA"})
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    envio = _envio(sesion_lucg, r.envio_id)
    assert envio["estado_facturacion"] == "FACTURABLE"
    assert envio["fecha_limite"] is None  # sin plazo_dias en las reglas


@pytest.mark.parametrize(
    "reglas",
    [{"plazo_dias": "dos"}, {"plazo_dias": 2, "plazo_habiles": "si"}, {"evento_facturable": 5}],
)
def test_reglas_contrato_invalidas_son_error_de_dominio(sesion_lucg: Session, reglas: dict[str, Any]) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    crear_contrato(sesion_lucg, cuenta, reglas)
    with pytest.raises(ReglasContratoInvalidas) as e:
        _llegada(sesion_lucg, cuenta, guia)
    assert e.value.codigo == "REGLAS_CONTRATO_INVALIDAS"
    assert _conteo_guia(sesion_lucg, cuenta, guia) == {
        "referencias": 0,
        "bultos": 0,
        "envios": 0,
        "eventos": 0,
    }


# --- contrato del día de llegada (D-09 de 2.1, Pitfall 4) -----------------------------------------


def _hoy_bogota(s: Session) -> date:
    hoy: date = s.execute(text("select (now() at time zone 'America/Bogota')::date")).scalar_one()
    return hoy


def _cadena_a_b(s: Session, cuenta: uuid.UUID) -> date:
    """Contrato A (plazo 2) hasta ayer Bogotá y B (plazo 3) desde hoy, sin huecos (0012). Devuelve hoy."""
    hoy = _hoy_bogota(s)
    crear_contrato(s, cuenta, {"plazo_dias": 2}, hoy - timedelta(days=30), hoy - timedelta(days=1))
    crear_contrato(s, cuenta, {"plazo_dias": 3}, hoy)
    return hoy


def _vence(dia: date, plazo: int) -> datetime:
    return datetime.combine(dia + timedelta(days=plazo), time(23, 59), tzinfo=BOGOTA).astimezone(UTC)


def test_contrato_llegada_usa_plazo_del_dia_de_llegada(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    hoy = _cadena_a_b(sesion_lucg, cuenta)
    ayer = hoy - timedelta(days=1)
    _, r = _llegada(
        sesion_lucg, cuenta, _guia(), hora_dispositivo=datetime.combine(ayer, time(10), tzinfo=BOGOTA)
    )
    assert _envio(sesion_lucg, r.envio_id)["fecha_limite"] == _vence(ayer, 2)


def test_contrato_llegada_hoy_usa_contrato_nuevo(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    hoy = _cadena_a_b(sesion_lucg, cuenta)
    _, r = _llegada(
        sesion_lucg, cuenta, _guia(), hora_dispositivo=datetime.combine(hoy, time(0, 5), tzinfo=BOGOTA)
    )
    assert _envio(sesion_lucg, r.envio_id)["fecha_limite"] == _vence(hoy, 3)


def test_contrato_llegada_futuro_no_mueve_fechas(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    hoy = _hoy_bogota(sesion_lucg)
    contrato_a = crear_contrato(sesion_lucg, cuenta, {"plazo_dias": 2}, hoy - timedelta(days=30))
    _, r = _llegada(sesion_lucg, cuenta, _guia(), hora_dispositivo=datetime.now(UTC))
    antes = _envio(sesion_lucg, r.envio_id)["fecha_limite"]
    assert antes == _vence(hoy, 2)
    sesion_lucg.execute(
        text("update app.contratos set vigente_hasta = :h where id = :i"), {"h": hoy, "i": contrato_a}
    )
    crear_contrato(sesion_lucg, cuenta, {"plazo_dias": 9}, hoy + timedelta(days=1))
    registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id))
    assert _envio(sesion_lucg, r.envio_id)["fecha_limite"] == antes


def test_contrato_llegada_sin_contrato_en_fecha_usa_vigente(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    hoy = _hoy_bogota(sesion_lucg)
    crear_contrato(sesion_lucg, cuenta, {"plazo_dias": 4}, hoy - timedelta(days=30))
    antes_del_primero = hoy - timedelta(days=60)
    _, r = _llegada(
        sesion_lucg,
        cuenta,
        _guia(),
        hora_dispositivo=datetime.combine(antes_del_primero, time(9), tzinfo=BOGOTA),
    )
    assert _envio(sesion_lucg, r.envio_id)["fecha_limite"] == _vence(antes_del_primero, 4)


def test_contrato_llegada_borde_bogota(sesion_lucg: Session) -> None:
    """23:30 de ayer en Bogotá es 04:30 UTC de hoy: manda el día de Bogotá (contrato A)."""
    cuenta = crear_cuenta(sesion_lucg)
    hoy = _cadena_a_b(sesion_lucg, cuenta)
    ayer = hoy - timedelta(days=1)
    llegada = datetime.combine(ayer, time(23, 30), tzinfo=BOGOTA).astimezone(UTC)
    assert llegada.date() == hoy
    _, r = _llegada(sesion_lucg, cuenta, _guia(), hora_dispositivo=llegada)
    assert _envio(sesion_lucg, r.envio_id)["fecha_limite"] == _vence(ayer, 2)


# --- recepción por escaneo: plazo y contrato con la hora del servidor (D-06 de 2.3.1, ME-03) ------------


def _recibir_relacion(
    s: Session, actores: Actores, cuenta: uuid.UUID, hora_dispositivo: datetime
) -> EventoRegistrado:
    """RELACION_IMPORTADA de un bulto y su RECEPCION_ESCANEO con la hora del dispositivo dada."""
    guia = _guia()
    rel = registrar_evento(
        s,
        de_usuario(actores, TipoEvento.RELACION_IMPORTADA),
        envio_nuevo=datos_envio(cuenta, guia),
    )
    assert _envio(s, rel.envio_id)["fecha_limite"] is None
    (bulto,) = bultos_detalle(s, rel.envio_id)
    ev = de_usuario(
        actores,
        TipoEvento.RECEPCION_ESCANEO,
        envio_id=rel.envio_id,
        bulto_id=bulto["id"],
        ubicacion_id=UBICACION,
        hora_dispositivo=hora_dispositivo,
    )
    return registrar_evento(s, ev)


def _horas_del_evento(s: Session, evento_id: uuid.UUID) -> Any:
    sql = "select hora_servidor, hora_dispositivo from app.eventos where id = :id"
    return s.execute(text(sql), {"id": evento_id}).mappings().one()


def test_recepcion_hora_servidor_fija_la_fecha_limite(sesion_lucg: Session, actores: Actores) -> None:
    """Un PC con el reloj 90 días adelante no corre el plazo; su hora queda en el evento (regla 7)."""
    cuenta = crear_cuenta(sesion_lucg)
    reglas = {"plazo_dias": 2, "plazo_corte": "fin_de_dia"}
    crear_contrato(sesion_lucg, cuenta, reglas)
    adelantada = datetime.now(UTC) + timedelta(days=90)
    r = _recibir_relacion(sesion_lucg, actores, cuenta, adelantada)
    horas = _horas_del_evento(sesion_lucg, r.evento_id)
    assert horas["hora_dispositivo"] == adelantada
    assert horas["hora_servidor"] == r.hora_servidor
    fecha_limite = _envio(sesion_lucg, r.envio_id)["fecha_limite"]
    assert fecha_limite == calcular_fecha_limite(horas["hora_servidor"], reglas)
    assert fecha_limite < adelantada


def test_recepcion_hora_servidor_elige_el_contrato_de_hoy(sesion_lucg: Session, actores: Actores) -> None:
    """Un contrato programado no se aplica aunque la hora del dispositivo caiga en su vigencia."""
    cuenta = crear_cuenta(sesion_lucg)
    hoy = _hoy_bogota(sesion_lucg)
    inicio_futuro = hoy + timedelta(days=60)
    hasta = inicio_futuro - timedelta(days=1)
    crear_contrato(sesion_lucg, cuenta, {"plazo_dias": 2}, hoy - timedelta(days=30), hasta)
    crear_contrato(sesion_lucg, cuenta, {"plazo_dias": 10}, inicio_futuro)
    en_el_futuro = datetime.combine(inicio_futuro + timedelta(days=1), time(10), tzinfo=BOGOTA)
    r = _recibir_relacion(sesion_lucg, actores, cuenta, en_el_futuro)
    assert _envio(sesion_lucg, r.envio_id)["fecha_limite"] == calcular_fecha_limite(
        r.hora_servidor, {"plazo_dias": 2}
    )


# --- cuenta INACTIVA (D-11 de 2.1) -----------------------------------------------------------------


def test_inactiva_entrega_de_envio_existente_sigue(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    _, r = _llegada(sesion_lucg, cuenta, guia)
    poner_estado_cuenta(sesion_lucg, cuenta, "INACTIVA")
    # Como el conector: con los datos del envío; la referencia ya existe, así que no se crea nada.
    entrega = registrar_evento(
        sesion_lucg, nuevo_evento(ENTREGA, CONECTOR), envio_nuevo=datos_envio(cuenta, guia)
    )
    assert (entrega.envio_id, entrega.envio_creado) == (r.envio_id, False)
    assert entrega.estado_operativo is EstadoOperativo.ENTREGADO


@pytest.mark.parametrize("tipo", [LLEGADA, ENTREGA])
def test_inactiva_no_crea_envio_nuevo(sesion_lucg: Session, tipo: TipoEvento) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    poner_estado_cuenta(sesion_lucg, cuenta, "INACTIVA")
    with pytest.raises(CuentaInactiva) as e:
        registrar_evento(
            sesion_lucg,
            nuevo_evento(tipo, CONECTOR, ubicacion_id=UBICACION),
            envio_nuevo=datos_envio(cuenta, guia),
        )
    assert (e.value.codigo, e.value.status) == ("CUENTA_INACTIVA", 409)
    assert _conteo_guia(sesion_lucg, cuenta, guia) == SIN_NADA


def test_inactiva_reactivada_vuelve_a_crear_envios(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    poner_estado_cuenta(sesion_lucg, cuenta, "INACTIVA")
    with pytest.raises(CuentaInactiva):
        _llegada(sesion_lucg, cuenta, _guia())
    poner_estado_cuenta(sesion_lucg, cuenta, "ACTIVA")
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    assert r.envio_creado is True


# --- entrega, custodia y conflictos (D-06, D-12) ----------------------------------------------------


def test_sin_llegada_entrega_crea_entregado_marcado(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    r = registrar_evento(
        sesion_lucg, nuevo_evento(ENTREGA, CONECTOR), envio_nuevo=datos_envio(cuenta, _guia())
    )
    assert r.estado_operativo is EstadoOperativo.ENTREGADO
    assert MARCA_SIN_LLEGADA in r.marcas
    envio = _envio(sesion_lucg, r.envio_id)
    assert MARCA_SIN_LLEGADA in envio["marcas"]
    assert envio["estado_facturacion"] == "FACTURABLE"
    assert envio["fecha_limite"] is None


def test_custodia_entrega_mueve_envio_y_todos_los_bultos(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    datos = datos_envio(cuenta, guia, bultos=[guia, f"{guia}-2"])
    _, r = _llegada(sesion_lucg, cuenta, guia, datos=datos)
    assert [b["estado"] for b in _bultos(sesion_lucg, r.envio_id)] == ["RECIBIDO_BODEGA"] * 2

    registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id))
    envio = _envio(sesion_lucg, r.envio_id)
    assert (envio["estado_operativo"], envio["custodia_tipo"]) == ("ENTREGADO", "DESTINATARIO")
    assert [
        (b["estado"], b["custodia_tipo"], b["custodia_id"]) for b in _bultos(sesion_lucg, r.envio_id)
    ] == [("ENTREGADO", "DESTINATARIO", None)] * 2


def test_conflicto_conector_marca_sin_cambiar_estado(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    _, r = _llegada(sesion_lucg, cuenta, guia)
    registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id))
    ev = nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id, payload={"fila": 7})
    c = registrar_evento(sesion_lucg, ev)

    assert c.conflicto and c.duplicado is False
    assert c.estado_operativo is EstadoOperativo.ENTREGADO
    assert MARCA_CONFLICTO in c.marcas
    envio = _envio(sesion_lucg, r.envio_id)
    assert envio["estado_operativo"] == "ENTREGADO" and MARCA_CONFLICTO in envio["marcas"]
    guardado = _evento_guardado(sesion_lucg, ev.id)
    assert guardado["payload"]["fila"] == 7
    assert guardado["payload"]["_servidor"]["conflicto"] == c.conflicto
    assert guardado["payload"]["_servidor"]["estado_actual"] == "ENTREGADO"
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 3


# --- transiciones inválidas (D-05) -----------------------------------------------------------------


def test_invalida_no_inserta(sesion_lucg: Session, actores: Actores) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    antes = _proyeccion(_envio(sesion_lucg, r.envio_id))
    with pytest.raises(TransicionInvalida) as e:
        registrar_evento(sesion_lucg, de_usuario(actores, TipoEvento.INTENTO_EXITOSO, envio_id=r.envio_id))
    assert e.value.status == 409
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1
    assert _proyeccion(_envio(sesion_lucg, r.envio_id)) == antes


def test_invalida_no_inserta_nuevo(sesion_lucg: Session, actores: Actores) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    with pytest.raises(TransicionInvalida):
        registrar_evento(
            sesion_lucg,
            de_usuario(actores, TipoEvento.INTENTO_EXITOSO),
            envio_nuevo=datos_envio(cuenta, guia),
        )
    assert _conteo_guia(sesion_lucg, cuenta, guia) == {
        "referencias": 0,
        "bultos": 0,
        "envios": 0,
        "eventos": 0,
    }


# --- idempotencia (D-11) ---------------------------------------------------------------------------


def test_idempotencia_mismo_contenido_es_duplicado(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    ev, r = _llegada(sesion_lucg, cuenta, guia, coordenadas=(7.88, -76.63), payload={"scan": "x"})
    otra = registrar_evento(sesion_lucg, ev, envio_nuevo=datos_envio(cuenta, guia))
    assert otra.duplicado is True
    assert (otra.evento_id, otra.envio_id, otra.hora_servidor) == (ev.id, r.envio_id, r.hora_servidor)
    assert otra.estado_operativo is EstadoOperativo.RECIBIDO_BODEGA
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1


def test_idempotencia_conflicto_reenviado_es_duplicado(sesion_lucg: Session) -> None:
    """Pitfall 4: el `_servidor` agregado al payload no rompe la comparación."""
    cuenta = crear_cuenta(sesion_lucg)
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id))
    ev = nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id, payload={"fila": 3})
    primero = registrar_evento(sesion_lucg, ev)
    otra = registrar_evento(sesion_lucg, ev)
    assert otra.duplicado is True
    assert otra.conflicto == primero.conflicto and otra.conflicto
    assert otra.hora_servidor == primero.hora_servidor
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 3


@pytest.mark.parametrize(
    "cambio",
    [{"payload": {"scan": "otro"}}, {"tipo": TipoEvento.IMILE_ENTREGA}, {"dispositivo_id": "otro"}],
)
def test_idempotencia_distinto_contenido_es_id_reutilizado(
    sesion_lucg: Session, cambio: dict[str, Any]
) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    ev, r = _llegada(sesion_lucg, cuenta, guia, payload={"scan": "x"}, dispositivo_id="d1")
    antes = _proyeccion(_envio(sesion_lucg, r.envio_id))
    with pytest.raises(EventoIdReutilizado) as e:
        registrar_evento(sesion_lucg, ev.model_copy(update=cambio), envio_nuevo=datos_envio(cuenta, guia))
    assert (e.value.codigo, e.value.status) == ("EVENTO_ID_REUTILIZADO", 422)
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1
    assert _proyeccion(_envio(sesion_lucg, r.envio_id)) == antes


def test_idempot_bodega_principal_solo_equivale_a_nula_en_el_conector(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    """D-15 de 2.2: la equivalencia «sin bodega = principal» es solo para eventos legados del conector
    (tests/envios/test_custodia.py); un evento de usuario guardado sin bodega reenviado con ella no es el
    mismo evento."""
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    _, r = _llegada(sesion_lucg, cuenta, guia)
    ev = _de_bodega(actores, TipoEvento.CLASIFICADO, zona_activa, envio_id=r.envio_id)
    registrar_evento(sesion_lucg, ev)
    with pytest.raises(EventoIdReutilizado) as e:
        registrar_evento(sesion_lucg, ev.model_copy(update={"ubicacion_id": UBICACION}))
    assert e.value.diferencias == ["ubicacion_id"]
    assert registrar_evento(sesion_lucg, ev).duplicado is True


def test_idempotencia_antes_de_validar(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    ev, r = _llegada(sesion_lucg, cuenta, guia)
    registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id))
    otra = registrar_evento(sesion_lucg, ev, envio_nuevo=datos_envio(cuenta, guia))  # ya está ENTREGADO
    assert otra.duplicado is True
    assert otra.estado_operativo is EstadoOperativo.ENTREGADO


def test_idempot_mismo_id_con_otra_guia_es_id_reutilizado_sin_crear(sesion_lucg: Session) -> None:
    """El mismo id con envio_nuevo de otro envío (otra primera referencia) no es un reenvío."""
    cuenta, guia, otra_guia = crear_cuenta(sesion_lucg), _guia(), _guia()
    ev, _ = _llegada(sesion_lucg, cuenta, guia)
    with pytest.raises(EventoIdReutilizado):
        registrar_evento(sesion_lucg, ev, envio_nuevo=datos_envio(cuenta, otra_guia))
    assert _conteo_guia(sesion_lucg, cuenta, otra_guia) == SIN_NADA


def test_idempot_reenvio_conector_sin_envio_id(sesion_lucg: Session) -> None:
    """El conector reenvía sin envio_id: se compara contra el envio_id del evento guardado."""
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    ev, r = _llegada(sesion_lucg, cuenta, guia)
    assert ev.envio_id is None
    otra = registrar_evento(sesion_lucg, ev, envio_nuevo=datos_envio(cuenta, guia))
    assert otra.duplicado is True and otra.envio_id == r.envio_id
    # Con el envio_id explícito y correcto también es el mismo evento.
    explicito = registrar_evento(sesion_lucg, ev.model_copy(update={"envio_id": r.envio_id}))
    assert explicito.duplicado is True
    # Con otro envio_id ya no es el mismo contenido.
    with pytest.raises(EventoIdReutilizado):
        registrar_evento(sesion_lucg, ev.model_copy(update={"envio_id": uuid.uuid4()}))


@pytest.mark.parametrize("payload", [{"n": 1e20}, {"x": 1.50}, {"a": [1e-7, 2.0, {"b": 3.10}]}])
def test_idempot_payload_numerico_normalizado_por_jsonb_es_duplicado(
    sesion_lucg: Session, payload: dict[str, Any]
) -> None:
    """JSONB reescribe los números (1e20 vuelve como 100000000000000000000): el reenvío sigue siendo igual."""
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    ev, r = _llegada(sesion_lucg, cuenta, guia, payload=payload)
    otra = registrar_evento(sesion_lucg, ev, envio_nuevo=datos_envio(cuenta, guia))
    assert otra.duplicado is True and otra.envio_id == r.envio_id
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1


def _carrera(monkeypatch: pytest.MonkeyPatch, consultas_ocultas: int) -> None:
    """Simula que otra transacción registró el evento entre consultas: las primeras `consultas_ocultas`
    búsquedas del id no lo ven (1 = pasa la idempotencia temprana; 2 = además la posterior al bloqueo)."""
    real = servicio._evento_existente
    llamadas = {"n": 0}

    def simulada(s: Session, evento_id: uuid.UUID) -> Any:
        llamadas["n"] += 1
        return None if llamadas["n"] <= consultas_ocultas else real(s, evento_id)

    monkeypatch.setattr(servicio, "_evento_existente", simulada)


@pytest.mark.parametrize("consultas_ocultas", [1, 2])
def test_idempot_carrera_mismo_contenido_es_duplicado(
    sesion_lucg: Session, monkeypatch: pytest.MonkeyPatch, consultas_ocultas: int
) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    ev, r = _llegada(sesion_lucg, cuenta, guia)
    _carrera(monkeypatch, consultas_ocultas)
    otra = registrar_evento(sesion_lucg, ev, envio_nuevo=datos_envio(cuenta, guia))
    assert otra.duplicado is True and otra.envio_id == r.envio_id
    assert _conteo_guia(sesion_lucg, cuenta, guia) == {
        "referencias": 1,
        "bultos": 1,
        "envios": 1,
        "eventos": 1,
    }


@pytest.mark.parametrize("consultas_ocultas", [1, 2, 99])
def test_idempot_carrera_otra_guia_no_deja_envio_huerfano(
    sesion_lucg: Session, monkeypatch: pytest.MonkeyPatch, consultas_ocultas: int
) -> None:
    """El envío nuevo creado dentro del savepoint antes de detectar el id repetido no queda (D-05).
    Con 2, el id aparece al chocar con la PK de eventos; con 99 nunca se ve (como si la RLS lo ocultara
    por ser de otra cuenta) y también es EventoIdReutilizado, nunca un 500."""
    cuenta, guia, otra_guia = crear_cuenta(sesion_lucg), _guia(), _guia()
    ev, _ = _llegada(sesion_lucg, cuenta, guia)
    _carrera(monkeypatch, consultas_ocultas)
    with pytest.raises(EventoIdReutilizado):
        registrar_evento(sesion_lucg, ev, envio_nuevo=datos_envio(cuenta, otra_guia))
    assert _conteo_guia(sesion_lucg, cuenta, otra_guia) == SIN_NADA


# --- orden y proyección (D-02, D-03) ---------------------------------------------------------------


def test_hora_servidor_creciente_en_una_transaccion_y_derivacion_coincide(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    # Horas del dispositivo al revés: no deben influir en el orden (D-03).
    _, r1 = _llegada(sesion_lucg, cuenta, _guia(), hora_dispositivo=datetime(2026, 12, 2, tzinfo=UTC))
    r2 = registrar_evento(
        sesion_lucg,
        nuevo_evento(
            ENTREGA, CONECTOR, envio_id=r1.envio_id, hora_dispositivo=datetime(2026, 12, 1, tzinfo=UTC)
        ),
    )
    r3 = registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r1.envio_id))
    assert r1.hora_servidor < r2.hora_servidor < r3.hora_servidor

    envio = _envio(sesion_lucg, r1.envio_id)
    derivada = derivar_estado(
        eventos_aplicables(sesion_lucg, r1.envio_id), monto_recaudo=envio["monto_recaudo"]
    )
    guardada = Proyeccion(
        EstadoOperativo(envio["estado_operativo"]),
        TipoCustodia(envio["custodia_tipo"]),
        envio["custodia_id"],
        EstadoRecaudo(envio["estado_recaudo"]),
        EstadoFacturacion(envio["estado_facturacion"]),
        frozenset(envio["marcas"]),
    )
    assert derivada == guardada


def test_hora_update_directo_tras_registrar_es_rechazado(sesion_lucg: Session) -> None:
    """registrar_evento limpia app.evento_en_curso: otro UPDATE de la proyección en la transacción falla."""
    cuenta = crear_cuenta(sesion_lucg)
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    assert sesion_lucg.execute(text("select current_setting('app.evento_en_curso', true)")).scalar_one() == ""
    with pytest.raises(DBAPIError, match="solo cambia con registrar_evento"), sesion_lucg.begin_nested():
        sesion_lucg.execute(
            text("update app.envios set estado_operativo = 'ANULADO' where id = :id"), {"id": r.envio_id}
        )
    with pytest.raises(DBAPIError, match="solo cambia con registrar_evento"), sesion_lucg.begin_nested():
        sesion_lucg.execute(
            text("update app.bultos set estado = 'ANULADO' where envio_id = :id"), {"id": r.envio_id}
        )
    assert _envio(sesion_lucg, r.envio_id)["estado_operativo"] == "RECIBIDO_BODEGA"


# --- campos (R11) ----------------------------------------------------------------------------------


def test_campos_r11_se_guardan(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    actor, ubicacion = uuid.uuid4(), UBICACION  # actor del CONECTOR: sin roles ni fila de usuario
    hora = datetime(2026, 12, 1, 9, 30, 15, 123456, tzinfo=BOGOTA)
    ev, r = _llegada(
        sesion_lucg,
        cuenta,
        _guia(),
        actor_id=actor,
        hora_dispositivo=hora,
        ubicacion_id=ubicacion,
        coordenadas=(7.8833, -76.6333),
        dispositivo_id="importador-1",
        payload={"scan_time": "2026-12-01 09:30", "ñandú": [1, 2.5, None]},
    )
    g = _evento_guardado(sesion_lucg, ev.id)
    assert (g["envio_id"], g["cuenta_id"], g["tipo"], g["actor_tipo"]) == (
        r.envio_id,
        cuenta,
        "IMILE_LLEGADA",
        "CONECTOR",
    )
    assert g["actor_id"] == actor and g["ubicacion_id"] == ubicacion
    assert g["hora_dispositivo"] == hora
    assert g["hora_servidor"] == r.hora_servidor
    assert (g["cx"], g["cy"]) == (7.8833, -76.6333)
    assert g["dispositivo_id"] == "importador-1"
    assert g["payload"] == {"scan_time": "2026-12-01 09:30", "ñandú": [1, 2.5, None]}
    assert g["bulto_id"] is None and g["corrige_evento_id"] is None


def test_payload_con_clave_reservada_se_rechaza() -> None:
    with pytest.raises(ValueError, match="_servidor"):
        nuevo_evento(LLEGADA, CONECTOR, payload={"_servidor": {}})


@pytest.mark.parametrize("actor", [ActorTipo.USUARIO, ActorTipo.SISTEMA])
def test_payload_con_origen_fuera_de_un_conector_se_rechaza(actor: ActorTipo) -> None:
    with pytest.raises(ValidationError, match=CLAVE_ORIGEN):
        nuevo_evento(LLEGADA, actor, payload={CLAVE_ORIGEN: {"fila": 2}})
    assert CLAVE_ORIGEN in nuevo_evento(LLEGADA, CONECTOR, payload={CLAVE_ORIGEN: {"fila": 2}}).payload


@pytest.mark.parametrize(
    "payload", [{"d": datetime(2026, 12, 1, tzinfo=UTC)}, {"m": Decimal("1.5")}, {"n": float("nan")}]
)
def test_payload_no_json_se_rechaza(payload: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="JSON"):
        nuevo_evento(LLEGADA, CONECTOR, payload=payload)


# --- errores de entrada y RLS ----------------------------------------------------------------------


def test_envio_inexistente(sesion_lucg: Session) -> None:
    with pytest.raises(EnvioNoEncontrado) as e:
        registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=uuid.uuid4()))
    assert e.value.status == 404


def test_envio_inexistente_sin_envio_id_ni_envio_nuevo(sesion_lucg: Session) -> None:
    with pytest.raises(PayloadInvalido):
        registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR))


def test_envio_inexistente_de_otra_cuenta_por_rls(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    fijar_contexto(sesion_lucg, "cuenta", crear_cuenta(sesion_lucg), [])
    with pytest.raises(EnvioNoEncontrado):
        registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id))
    fijar_contexto(sesion_lucg, "lucg", None, ["coordinador"])
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1


# --- recaudo (D-15) --------------------------------------------------------------------------------


def test_recaudo_pendiente_y_cobrado_sin_tocar_estado(sesion_lucg: Session, actores: Actores) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    datos = datos_envio(cuenta, guia, monto_recaudo=Decimal("45000"))
    _, r = _llegada(sesion_lucg, cuenta, guia, datos=datos)
    assert _envio(sesion_lucg, r.envio_id)["estado_recaudo"] == "PENDIENTE"

    c = registrar_evento(sesion_lucg, de_usuario(actores, TipoEvento.RECAUDO_COBRADO, envio_id=r.envio_id))
    envio = _envio(sesion_lucg, r.envio_id)
    assert envio["estado_recaudo"] == "COBRADO"
    assert c.estado_operativo is EstadoOperativo.RECIBIDO_BODEGA
    assert envio["estado_operativo"] == "RECIBIDO_BODEGA"


def test_recaudo_sin_monto_rechaza_cobro(sesion_lucg: Session, actores: Actores) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    assert _envio(sesion_lucg, r.envio_id)["estado_recaudo"] == "NO_APLICA"
    with pytest.raises(TransicionInvalida):
        registrar_evento(sesion_lucg, de_usuario(actores, TipoEvento.RECAUDO_COBRADO, envio_id=r.envio_id))
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1


# --- llegada tardía (D-09 de 1.2) y envio_creado (D-06 de 1.2) ------------------------------------

PLAZO_2_DIAS = {"plazo_dias": 2, "plazo_corte": "fin_de_dia"}


def test_llegada_tardia_fija_plazo_y_quita_marca_sin_conflicto(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    crear_contrato(sesion_lucg, cuenta, PLAZO_2_DIAS)
    entrega = registrar_evento(
        sesion_lucg, nuevo_evento(ENTREGA, CONECTOR), envio_nuevo=datos_envio(cuenta, guia)
    )
    assert entrega.envio_creado is True
    assert _envio(sesion_lucg, entrega.envio_id)["fecha_limite"] is None

    martes_10 = datetime(2026, 12, 1, 10, 0, tzinfo=BOGOTA)
    _, r = _llegada(sesion_lucg, cuenta, guia, hora_dispositivo=martes_10)
    assert (r.envio_id, r.conflicto, r.envio_creado, r.duplicado) == (entrega.envio_id, None, False, False)
    assert r.estado_operativo is EstadoOperativo.ENTREGADO
    assert MARCA_SIN_LLEGADA not in r.marcas and MARCA_CONFLICTO not in r.marcas
    envio = _envio(sesion_lucg, r.envio_id)
    esperado = calcular_fecha_limite(martes_10, PLAZO_2_DIAS)
    assert esperado is not None
    assert envio["fecha_limite"] == esperado
    assert esperado.astimezone(BOGOTA).date() == date(2026, 12, 3)
    assert envio["estado_operativo"] == "ENTREGADO" and envio["marcas"] == []


def test_llegada_tardia_sin_marca_es_conflicto_y_no_fija_plazo(sesion_lucg: Session) -> None:
    """D-13: el reingreso no mueve la fecha límite; la llegada sobre un ENTREGADO normal es conflicto."""
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    crear_contrato(sesion_lucg, cuenta, PLAZO_2_DIAS)
    _, primera = _llegada(
        sesion_lucg, cuenta, guia, hora_dispositivo=datetime(2026, 12, 1, 10, tzinfo=BOGOTA)
    )
    plazo = _envio(sesion_lucg, primera.envio_id)["fecha_limite"]
    assert primera.envio_creado is True and plazo is not None

    _, reingreso = _llegada(
        sesion_lucg, cuenta, guia, hora_dispositivo=datetime(2026, 12, 5, 10, tzinfo=BOGOTA)
    )
    assert reingreso.conflicto and MARCA_CONFLICTO in reingreso.marcas
    assert reingreso.envio_creado is False
    assert _envio(sesion_lucg, primera.envio_id)["fecha_limite"] == plazo

    registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=primera.envio_id))
    _, tarde = _llegada(sesion_lucg, cuenta, guia, hora_dispositivo=datetime(2026, 12, 9, 10, tzinfo=BOGOTA))
    assert tarde.conflicto and tarde.estado_operativo is EstadoOperativo.ENTREGADO
    assert _envio(sesion_lucg, primera.envio_id)["fecha_limite"] == plazo


def test_envio_creado_falso_sin_envio_nuevo_y_en_duplicado(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    ev, r = _llegada(sesion_lucg, cuenta, guia)
    assert r.envio_creado is True
    otra = registrar_evento(sesion_lucg, ev, envio_nuevo=datos_envio(cuenta, guia))
    assert (otra.duplicado, otra.envio_creado) == (True, False)
    entrega = registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id))
    assert entrega.envio_creado is False


# --- trazabilidad _origen y diferencias (D-12, D-11 de 1.2) --------------------------------------


def test_origen_distinto_es_duplicado(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    origen = {"archivo": "llegada-1.xlsx", "fila": 4}
    ev, r = _llegada(sesion_lucg, cuenta, guia, payload={"scan": "x", CLAVE_ORIGEN: origen})
    otro_origen = {"scan": "x", CLAVE_ORIGEN: {"archivo": "otro", "fila": 9}}
    otra = registrar_evento(
        sesion_lucg, ev.model_copy(update={"payload": otro_origen}), envio_nuevo=datos_envio(cuenta, guia)
    )
    assert (otra.duplicado, otra.envio_creado, otra.envio_id) == (True, False, r.envio_id)
    sin_origen = ev.model_copy(update={"payload": {"scan": "x"}})
    assert registrar_evento(sesion_lucg, sin_origen, envio_nuevo=datos_envio(cuenta, guia)).duplicado is True
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1
    assert _evento_guardado(sesion_lucg, ev.id)["payload"][CLAVE_ORIGEN] == origen  # gana la primera


def test_origen_no_sale_en_la_vista_de_cuenta(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    _, r = _llegada(sesion_lucg, cuenta, guia, payload={"scan": "x", CLAVE_ORIGEN: {"fila": 4}})
    interno = obtener_envio(sesion_lucg, r.envio_id, interno=True)
    vista_cuenta = obtener_envio(sesion_lucg, r.envio_id, interno=False)
    assert CLAVE_ORIGEN in interno["eventos"][0]["payload"]
    assert vista_cuenta["eventos"][0]["payload"] == {"scan": "x"}


def test_diferencias_en_el_payload(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    payload = {"pod_origen": "a", "scan": "x", CLAVE_ORIGEN: {"fila": 1}}
    ev, r = _llegada(sesion_lucg, cuenta, guia, payload=payload)
    cambiado = {**payload, "pod_origen": "b", CLAVE_ORIGEN: {"fila": 2}}
    with pytest.raises(EventoIdReutilizado) as e:
        registrar_evento(
            sesion_lucg, ev.model_copy(update={"payload": cambiado}), envio_nuevo=datos_envio(cuenta, guia)
        )
    assert e.value.diferencias == ["pod_origen"]
    assert (e.value.codigo, e.value.status, e.value.evento_id) == ("EVENTO_ID_REUTILIZADO", 422, ev.id)
    assert _conteo_eventos(sesion_lucg, r.envio_id) == 1


def test_diferencias_claves_que_sobran_o_faltan(sesion_lucg: Session) -> None:
    """Las claves que solo están de un lado cuentan; los números iguales para JSONB no."""
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    ev, _ = _llegada(sesion_lucg, cuenta, guia, payload={"a": 1, "b": 2})
    otro = ev.model_copy(update={"payload": {"b": 2.0, "c": 3}})
    with pytest.raises(EventoIdReutilizado) as e:
        registrar_evento(sesion_lucg, otro, envio_nuevo=datos_envio(cuenta, guia))
    assert e.value.diferencias == ["a", "c"]


def test_diferencias_en_columnas_y_envio(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    ev, _ = _llegada(sesion_lucg, cuenta, guia, dispositivo_id="d1")
    otra = ev.model_copy(
        update={"hora_dispositivo": datetime(2026, 1, 1, tzinfo=UTC), "dispositivo_id": "d2"}
    )
    with pytest.raises(EventoIdReutilizado) as e:
        registrar_evento(sesion_lucg, otra, envio_nuevo=datos_envio(cuenta, _guia()))
    assert e.value.diferencias == ["dispositivo_id", "envio", "hora_dispositivo"]


def test_diferencias_ignoran_lo_que_agrega_el_servidor(sesion_lucg: Session) -> None:
    """El `_servidor` guardado en un conflicto no aparece como diferencia."""
    cuenta = crear_cuenta(sesion_lucg)
    _, r = _llegada(sesion_lucg, cuenta, _guia())
    registrar_evento(sesion_lucg, nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id))
    ev = nuevo_evento(ENTREGA, CONECTOR, envio_id=r.envio_id, payload={"fila": 3})
    assert registrar_evento(sesion_lucg, ev).conflicto
    with pytest.raises(EventoIdReutilizado) as e:
        registrar_evento(sesion_lucg, ev.model_copy(update={"payload": {"fila": 4}}))
    assert e.value.diferencias == ["fila"]


# --- eventos por bulto (D-01..D-05 de 2.2, ADR-023) ----------------------------------------------


def _de_bodega(actores: Actores, tipo: TipoEvento, zona: uuid.UUID, **kw: Any) -> EventoNuevo:
    """Evento de bodega con el payload que exige el servicio (ADR-028)."""
    return de_usuario(actores, tipo, payload=payload_bodega(tipo, zona), **kw)


def _estados(s: Session, envio_id: uuid.UUID) -> list[str]:
    return [b["estado"] for b in bultos_detalle(s, envio_id)]


def _rastro(s: Session, envio_id: uuid.UUID) -> tuple[Any, ...]:
    """Todo lo que un evento rechazado no debe tocar: eventos, envío, bultos y auditoría (T-2.2-22)."""
    auditoria = s.execute(text("select count(*) from app.auditoria")).scalar_one()
    return (
        _conteo_eventos(s, envio_id),
        _proyeccion(_envio(s, envio_id)),
        bultos_detalle(s, envio_id),
        auditoria,
    )


def test_bulto_evento_dirigido_cambia_solo_ese_bulto(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    envio_id, (b1, b2) = envio_dos_bultos(sesion_lucg, crear_cuenta(sesion_lucg))
    ev = _de_bodega(actores, TipoEvento.CLASIFICADO, zona_activa, envio_id=envio_id, bulto_id=b1)
    r = registrar_evento(sesion_lucg, ev)

    assert _estados(sesion_lucg, envio_id) == ["DISPONIBLE_ASIGNACION", "RECIBIDO_BODEGA"]
    assert _evento_guardado(sesion_lucg, ev.id)["bulto_id"] == b1
    # El agregado es el del bulto más atrasado (D-02): el envío sigue en bodega.
    assert r.estado_operativo is EstadoOperativo.RECIBIDO_BODEGA
    assert _envio(sesion_lucg, envio_id)["estado_operativo"] == "RECIBIDO_BODEGA"
    comparar_con_derivacion(sesion_lucg, envio_id)

    registrar_evento(
        sesion_lucg, _de_bodega(actores, TipoEvento.CLASIFICADO, zona_activa, envio_id=envio_id, bulto_id=b2)
    )
    assert _estados(sesion_lucg, envio_id) == ["DISPONIBLE_ASIGNACION"] * 2
    assert _envio(sesion_lucg, envio_id)["estado_operativo"] == "DISPONIBLE_ASIGNACION"
    comparar_con_derivacion(sesion_lucg, envio_id)


def test_bulto_sin_bulto_id_cambia_solo_los_que_lo_admiten(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    """D-03: CLASIFICADO del envío con un bulto en RECIBIDO_BODEGA y otro BLOQUEADO_BODEGA."""
    envio_id, (_, b2) = envio_dos_bultos(sesion_lucg, crear_cuenta(sesion_lucg))
    registrar_evento(
        sesion_lucg, _de_bodega(actores, TipoEvento.BLOQUEADO, zona_activa, envio_id=envio_id, bulto_id=b2)
    )
    assert _estados(sesion_lucg, envio_id) == ["RECIBIDO_BODEGA", "BLOQUEADO_BODEGA"]

    ev = _de_bodega(actores, TipoEvento.CLASIFICADO, zona_activa, envio_id=envio_id)
    registrar_evento(sesion_lucg, ev)
    assert _estados(sesion_lucg, envio_id) == ["DISPONIBLE_ASIGNACION", "BLOQUEADO_BODEGA"]
    assert _evento_guardado(sesion_lucg, ev.id)["bulto_id"] is None
    assert _envio(sesion_lucg, envio_id)["estado_operativo"] == "BLOQUEADO_BODEGA"
    comparar_con_derivacion(sesion_lucg, envio_id)


def test_bulto_ninguno_admite_es_409_sin_rastro(sesion_lucg: Session, actores: Actores) -> None:
    envio_id, _ = envio_dos_bultos(sesion_lucg, crear_cuenta(sesion_lucg))
    antes = _rastro(sesion_lucg, envio_id)
    with pytest.raises(TransicionInvalida) as e:
        registrar_evento(sesion_lucg, de_usuario(actores, TipoEvento.INTENTO_EXITOSO, envio_id=envio_id))
    assert e.value.status == 409
    assert _rastro(sesion_lucg, envio_id) == antes


def test_bulto_dirigido_que_no_lo_admite_es_409_sin_rastro(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    envio_id, (b1, _) = envio_dos_bultos(sesion_lucg, crear_cuenta(sesion_lucg))
    antes = _rastro(sesion_lucg, envio_id)
    with pytest.raises(TransicionInvalida):
        registrar_evento(
            sesion_lucg,
            _de_bodega(actores, TipoEvento.DESBLOQUEADO, zona_activa, envio_id=envio_id, bulto_id=b1),
        )
    assert _rastro(sesion_lucg, envio_id) == antes


def test_bulto_de_otro_envio_o_inexistente_es_bulto_no_encontrado(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    envio_id, _ = envio_dos_bultos(sesion_lucg, cuenta)
    _, (ajeno, _) = envio_dos_bultos(sesion_lucg, cuenta)
    antes = _rastro(sesion_lucg, envio_id)
    for bulto_id in (ajeno, uuid.uuid4()):
        with pytest.raises(BultoNoEncontrado) as e:
            registrar_evento(
                sesion_lucg,
                _de_bodega(
                    actores, TipoEvento.CLASIFICADO, zona_activa, envio_id=envio_id, bulto_id=bulto_id
                ),
            )
        assert (e.value.codigo, e.value.status) == ("BULTO_NO_ENCONTRADO", 422)
    assert _rastro(sesion_lucg, envio_id) == antes


def test_bulto_id_con_envio_nuevo_es_payload_invalido(sesion_lucg: Session) -> None:
    cuenta, guia = crear_cuenta(sesion_lucg), _guia()
    with pytest.raises(PayloadInvalido):
        _llegada(sesion_lucg, cuenta, guia, bulto_id=uuid.uuid4())
    assert _conteo_guia(sesion_lucg, cuenta, guia) == SIN_NADA


def test_bulto_proyeccion_igual_a_derivacion_tras_cada_evento(
    sesion_lucg: Session, actores: Actores, zona_activa: uuid.UUID
) -> None:
    """D-05: tras cada evento válido, bultos y envío guardados == derivar_envio sobre lo guardado."""
    envio_id, (b1, b2) = envio_dos_bultos(sesion_lucg, crear_cuenta(sesion_lucg))
    comparar_con_derivacion(sesion_lucg, envio_id)
    pasos = [
        _de_bodega(actores, TipoEvento.BLOQUEADO, zona_activa, envio_id=envio_id, bulto_id=b2),
        _de_bodega(actores, TipoEvento.CLASIFICADO, zona_activa, envio_id=envio_id),
        _de_bodega(actores, TipoEvento.DESBLOQUEADO, zona_activa, envio_id=envio_id, bulto_id=b2),
        de_usuario(
            actores,
            TipoEvento.ASIGNADO,
            envio_id=envio_id,
            bulto_id=b1,
            payload=payload_rutas(TipoEvento.ASIGNADO, hoja_de(sesion_lucg, actores["repartidor"])),
        ),
        nuevo_evento(ENTREGA, CONECTOR, envio_id=envio_id),
    ]
    for ev in pasos:
        registrar_evento(sesion_lucg, ev)
        comparar_con_derivacion(sesion_lucg, envio_id)
    assert _estados(sesion_lucg, envio_id) == ["ENTREGADO"] * 2


def test_bulto_siniestro_por_bulto_y_agregacion(sesion_lucg: Session, actores: Actores) -> None:
    """D-04: el envío queda SINIESTRADO solo cuando el último bulto vivo lo está."""
    envio_id, (b1, b2) = envio_dos_bultos(sesion_lucg, crear_cuenta(sesion_lucg))
    llevar_a_ruta(sesion_lucg, actores, envio_id)
    assert _estados(sesion_lucg, envio_id) == ["EN_RUTA"] * 2

    def siniestro(bulto_id: uuid.UUID) -> EventoRegistrado:
        ev = de_usuario(
            actores, TipoEvento.SINIESTRO, envio_id=envio_id, bulto_id=bulto_id, payload=PAYLOAD_SINIESTRO
        )
        return registrar_evento(sesion_lucg, ev)

    assert siniestro(b1).estado_operativo is EstadoOperativo.EN_RUTA
    assert _estados(sesion_lucg, envio_id) == ["SINIESTRADO", "EN_RUTA"]
    assert _envio(sesion_lucg, envio_id)["estado_operativo"] == "EN_RUTA"
    comparar_con_derivacion(sesion_lucg, envio_id)

    assert siniestro(b2).estado_operativo is EstadoOperativo.SINIESTRADO
    assert _estados(sesion_lucg, envio_id) == ["SINIESTRADO"] * 2
    envio = _envio(sesion_lucg, envio_id)
    assert (envio["estado_operativo"], envio["custodia_tipo"]) == ("SINIESTRADO", "NINGUNA")
    comparar_con_derivacion(sesion_lucg, envio_id)


def test_diferencias_error_sin_lista_y_ordenado() -> None:
    evento_id = uuid.uuid4()
    assert EventoIdReutilizado(evento_id).diferencias == []
    e = EventoIdReutilizado(evento_id, ["b", "a", "b"])
    assert e.diferencias == ["a", "b"]
    assert e.detalle == f"El evento {evento_id} ya fue registrado con otro contenido"  # sin claves ni valores


# --- el gancho del precio (fase 5.1, ADR-040 §4) -----------------------------------------------------


@contextmanager
def _contar(s: Session) -> Iterator[list[str]]:
    """Las sentencias que ejecuta la sesión."""
    vistas: list[str] = []

    def _anotar(conn: object, cursor: object, sql: str, *resto: object) -> None:
        vistas.append(sql)

    conexion = s.connection()
    event.listen(conexion, "before_cursor_execute", _anotar)
    try:
        yield vistas
    finally:
        event.remove(conexion, "before_cursor_execute", _anotar)


@pytest.mark.parametrize("caso", ["recepcion-directo", "conflicto-aliado", "entrega-aliado"])
def test_un_evento_sin_efecto_en_el_precio_hace_las_mismas_consultas(
    sesion_lucg: Session, actores: Actores, monkeypatch: pytest.MonkeyPatch, caso: str
) -> None:
    """Se cuenta el mismo evento con el gancho y sin él. La recepción fija la llegada y la entrega deja el envío
    en un estado terminal: los dos casos que en otro envío sí darían precio."""
    s = sesion_lucg
    cuenta = crear_cuenta(s, tipo="DIRECTO" if caso == "recepcion-directo" else "ALIADO")

    def consultas() -> int:
        guia = _guia()
        if caso == "recepcion-directo":
            creado = registrar_evento(
                s, de_usuario(actores, TipoEvento.ENVIO_CREADO), envio_nuevo=datos_envio(cuenta, guia)
            )
            ev = de_usuario(
                actores, TipoEvento.RECEPCION_ESCANEO, envio_id=creado.envio_id, ubicacion_id=UBICACION
            )
            with _contar(s) as vistas:
                registrar_evento(s, ev)
            return len(vistas)
        _, llegada = _llegada(s, cuenta, guia)
        if caso == "conflicto-aliado":
            with _contar(s) as vistas:
                _llegada(s, cuenta, guia)
            return len(vistas)
        llevar_a_ruta(s, actores, llegada.envio_id)
        with _contar(s) as vistas:
            entregar_bulto(s, actores, llegada.envio_id)
        return len(vistas)

    con_gancho = consultas()
    real = precios.al_registrar

    def solo_al_crear(s: Session, *, creado: bool, **kw: Any) -> None:
        if creado:
            real(s, creado=creado, **kw)

    monkeypatch.setattr(precios, "al_registrar", solo_al_crear)
    assert con_gancho == consultas()
