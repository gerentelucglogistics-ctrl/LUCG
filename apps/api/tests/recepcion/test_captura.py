"""Captura rápida: «Nuevo envío» y sobrante con envío (D-01..D-05 de 2.4; R30, R01; ADR-027).

Corre en `sesion_lucg` (rollback al terminar). Los eventos solo los escribe `registrar_evento`; las relaciones
por archivo se importan con el servicio real (CSV sintético, `storage_falso`).
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import fijar_contexto
from app.core.errors import ErrorDominio
from app.modules.envios.errores import CuentaInactiva
from app.modules.envios.plazos import calcular_fecha_limite
from app.modules.recepcion import actas, captura, lecturas
from app.modules.recepcion.errores import RelacionNoAbierta
from app.modules.recepcion.esquemas import (
    CapturaIn,
    CapturaOut,
    EnvioDeSobranteIn,
    RelacionOut,
    SobranteCreadoOut,
)
from app.modules.recepcion.relaciones import avance
from tests.conftest import StorageFalso
from tests.fabricas import BODEGA_PRINCIPAL, crear_actor, crear_contrato, crear_cuenta
from tests.recepcion.conftest import REGLAS_RELACION, fila_csv, importar_relacion, principal

AHORA = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)
#: Hora del navegador muy atrasada: el plazo no se mide con ella (ADR-026).
HORA_DISPOSITIVO = datetime(2026, 1, 2, 8, 0, tzinfo=UTC)


def datos(cuenta: uuid.UUID, **cambios: Any) -> CapturaIn:
    base: dict[str, Any] = {
        "cuenta_id": cuenta,
        "caja_aqui": True,
        "bultos": 2,
        "destinatario": "Destinatario Prueba",
        "telefono": "3000000000",
        "direccion": "Calle 1",
        "municipio": "Apartadó",
        "hora_dispositivo": HORA_DISPOSITIVO,
    }
    return CapturaIn.model_validate({**base, **cambios})


def capturar(
    s: Session, usuario: uuid.UUID, d: CapturaIn, *, rol: str = "coordinador", clave: str | None = None
) -> CapturaOut:
    return captura.capturar(s, principal=principal(usuario, rol), datos=d, ahora=AHORA, clave=clave)


def eventos(s: Session, envio_id: uuid.UUID) -> list[dict[str, Any]]:
    fijar_contexto(s, None)
    filas = s.execute(
        text("select * from app.eventos where envio_id = :e order by hora_servidor, id"), {"e": envio_id}
    ).mappings()
    return [dict(f) for f in filas]


def envio(s: Session, envio_id: uuid.UUID) -> dict[str, Any]:
    fijar_contexto(s, None)
    return dict(
        s.execute(
            text(
                "select *, estado_operativo::text as estado from app.envios where id = :e",
            ),
            {"e": envio_id},
        )
        .mappings()
        .one()
    )


def bultos(s: Session, envio_id: uuid.UUID) -> list[dict[str, Any]]:
    fijar_contexto(s, None)
    filas = s.execute(
        text(
            "select b.id, b.codigo, b.estado::text as estado, b.custodia_tipo::text as custodia_tipo,"
            " b.custodia_id, rb.relacion_id, rb.posicion, rb.anunciado, rb.codigo_propio"
            " from app.bultos b join app.relacion_bultos rb on rb.bulto_id = b.id"
            " where b.envio_id = :e order by rb.posicion"
        ),
        {"e": envio_id},
    ).mappings()
    return [dict(f) for f in filas]


def relacion(s: Session, relacion_id: uuid.UUID) -> dict[str, Any]:
    fijar_contexto(s, None)
    return dict(
        s.execute(text("select * from app.relaciones where id = :r"), {"r": relacion_id}).mappings().one()
    )


def referencias(s: Session, envio_id: uuid.UUID) -> list[tuple[str, str]]:
    fijar_contexto(s, None)
    filas = s.execute(
        text("select tipo, valor from app.referencias_externas where envio_id = :e"), {"e": envio_id}
    )
    return [(f.tipo, f.valor) for f in filas]


def motivo(e: pytest.ExceptionInfo[ErrorDominio]) -> tuple[int, str]:
    return e.value.status, e.value.codigo


# --- «Nuevo envío» (D-03, D-05) ---------------------------------------------------------------------


def test_formulario_caja_aqui_crea_y_recibe(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, usuario_coordinador: uuid.UUID
) -> None:
    out = capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo))

    assert out.recibido is True
    assert out.estado_operativo == "RECIBIDO_BODEGA"
    assert [b.codigo_etiqueta for b in out.bultos] == [f"{out.guia_lucg}-01", f"{out.guia_lucg}-02"]
    assert [(b.posicion, b.total) for b in out.bultos] == [(1, 2), (2, 2)]
    evs = eventos(sesion_lucg, out.id)
    assert [e["tipo"] for e in evs] == ["ENVIO_CREADO", "RECEPCION_ESCANEO", "RECEPCION_ESCANEO"]
    assert {e["actor_tipo"] for e in evs} == {"USUARIO"}
    assert {e["actor_id"] for e in evs} == {usuario_coordinador}
    assert {e["hora_dispositivo"] for e in evs} == {HORA_DISPOSITIVO}
    assert evs[0]["payload"] == {
        "relacion_id": str(out.relacion_id),
        "origen": "FORMULARIO",
        "incluye_recogida": False,
    }
    assert {e["payload"]["relacion_id"] for e in evs[1:]} == {str(out.relacion_id)}
    bs = bultos(sesion_lucg, out.id)
    assert {(b["estado"], b["custodia_tipo"], b["custodia_id"]) for b in bs} == {
        ("RECIBIDO_BODEGA", "BODEGA", BODEGA_PRINCIPAL)
    }
    assert {b["relacion_id"] for b in bs} == {out.relacion_id}
    assert all(b["anunciado"] for b in bs)


def test_formulario_fecha_limite_con_hora_del_servidor(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, usuario_coordinador: uuid.UUID
) -> None:
    out = capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo))
    primera = next(e for e in eventos(sesion_lucg, out.id) if e["tipo"] == "RECEPCION_ESCANEO")
    esperada = calcular_fecha_limite(primera["hora_servidor"], REGLAS_RELACION)
    assert esperada is not None
    assert envio(sesion_lucg, out.id)["fecha_limite"] == esperada
    assert calcular_fecha_limite(HORA_DISPOSITIVO, REGLAS_RELACION) != esperada


def test_formulario_payload_sin_datos_personales(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, usuario_coordinador: uuid.UUID
) -> None:
    out = capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo, referencia="PED-PRIV"))
    texto = str([e["payload"] for e in eventos(sesion_lucg, out.id)])
    for dato in ("Destinatario Prueba", "3000000000", "Calle 1"):
        assert dato not in texto
    e = envio(sesion_lucg, out.id)
    assert e["destinatario"] == {"nombre": "Destinatario Prueba", "telefono": "3000000000"}
    assert e["direccion"] == "Calle 1"


def test_captura_relacion_creada_y_reutilizada(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, usuario_coordinador: uuid.UUID
) -> None:
    primera = capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo, caja_aqui=False))
    rel = relacion(sesion_lucg, primera.relacion_id)
    assert (rel["origen"], rel["estado"], rel["nombre_archivo"]) == (
        "CAPTURA",
        "ABIERTA",
        "Captura en consola",
    )
    assert rel["fecha_anunciada"] == AHORA.date()
    assert (rel["sha256"], rel["formato"], rel["ruta_original"]) == (None, None, None)
    assert rel["creado_por"] == usuario_coordinador

    segunda = capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo, bultos=1))
    assert segunda.relacion_id == primera.relacion_id
    assert [b.posicion for b in segunda.bultos] == [1]
    rel = relacion(sesion_lucg, primera.relacion_id)
    assert (rel["envios_creados"], rel["estado"]) == (2, "EN_RECEPCION")


def test_captura_relacion_cerrada_crea_otra(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, usuario_coordinador: uuid.UUID
) -> None:
    primera = capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo))
    fijar_contexto(sesion_lucg, None)
    sesion_lucg.execute(
        text("update app.relaciones set estado = 'CERRADA' where id = :r"), {"r": primera.relacion_id}
    )
    segunda = capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo))
    assert segunda.relacion_id != primera.relacion_id
    assert relacion(sesion_lucg, segunda.relacion_id)["origen"] == "CAPTURA"
    assert relacion(sesion_lucg, primera.relacion_id)["estado"] == "CERRADA"


def test_formulario_sin_caja_queda_guia_creada_y_se_recibe_por_etiqueta(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    out = capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo, caja_aqui=False))
    assert (out.recibido, out.estado_operativo) == (False, "GUIA_CREADA")
    assert [e["tipo"] for e in eventos(sesion_lucg, out.id)] == ["ENVIO_CREADO"]
    assert {(b["estado"], b["custodia_tipo"]) for b in bultos(sesion_lucg, out.id)} == {
        ("GUIA_CREADA", "REMITENTE")
    }
    assert relacion(sesion_lucg, out.relacion_id)["estado"] == "ABIERTA"

    otra = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("OTRA-1", 1))
    p = principal(usuario_bodega)
    hora = datetime.now(UTC)
    r1 = lecturas.recibir(
        sesion_lucg,
        principal=p,
        relacion_id=out.relacion_id,
        codigo=f"{out.guia_lucg}-01",
        danado=None,
        hora_dispositivo=hora,
    )
    assert (r1.resultado, r1.codigo_bulto) == ("RECIBIDO", f"{out.guia_lucg}-01")
    r2 = lecturas.recibir(
        sesion_lucg,
        principal=p,
        relacion_id=otra.id,
        codigo=f"{out.guia_lucg}-02",
        danado=None,
        hora_dispositivo=hora,
    )
    assert (r2.resultado, r2.relacion_id) == ("RECIBIDO_OTRA_RELACION", out.relacion_id)
    assert {b["estado"] for b in bultos(sesion_lucg, out.id)} == {"RECIBIDO_BODEGA"}


def test_formulario_sin_referencia_usa_la_sintetica(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, usuario_coordinador: uuid.UUID
) -> None:
    out = capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo))
    creado = eventos(sesion_lucg, out.id)[0]
    ref = str(creado["id"])
    assert referencias(sesion_lucg, out.id) == [("captura", ref)]
    assert [(b["codigo"], b["codigo_propio"]) for b in bultos(sesion_lucg, out.id)] == [
        (f"{ref}#1", False),
        (f"{ref}#2", False),
    ]


def test_formulario_con_referencia_de_la_cuenta(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, usuario_coordinador: uuid.UUID
) -> None:
    out = capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo, referencia=" PED-9 ", bultos=1))
    assert referencias(sesion_lucg, out.id) == [("referencia_cuenta", "PED-9")]
    assert [b["codigo"] for b in bultos(sesion_lucg, out.id)] == ["PED-9"]
    with pytest.raises(ErrorDominio) as e:
        capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo, referencia="PED-9"))
    assert motivo(e) == (409, "ENVIO_YA_ANUNCIADO")


def test_ocasional_sin_remitente_es_422(
    sesion_lucg: Session, cuenta_ocasional: uuid.UUID, usuario_coordinador: uuid.UUID
) -> None:
    with pytest.raises(ErrorDominio) as e:
        capturar(sesion_lucg, usuario_coordinador, datos(cuenta_ocasional))
    assert motivo(e) == (422, "REMITENTE_OBLIGATORIO")
    assert "Destinatario" not in e.value.detalle


def test_ocasional_con_remitente_lo_guarda(
    sesion_lucg: Session, cuenta_ocasional: uuid.UUID, usuario_coordinador: uuid.UUID
) -> None:
    d = datos(cuenta_ocasional, remitente_nombre="Quien Envía", remitente_telefono="300 111 2233")
    out = capturar(sesion_lucg, usuario_coordinador, d)
    assert envio(sesion_lucg, out.id)["remitente"] == {"nombre": "Quien Envía", "telefono": "3001112233"}


def test_formulario_remitente_opcional_en_directo_se_valida(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, usuario_coordinador: uuid.UUID
) -> None:
    with pytest.raises(ErrorDominio) as e:
        capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo, remitente_nombre="Quien Envía"))
    assert motivo(e) == (422, "TELEFONO_REMITENTE_INVALIDO")
    out = capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo))
    assert envio(sesion_lucg, out.id)["remitente"] == {}


@pytest.mark.parametrize(
    ("cambios", "codigo"),
    [
        ({"bultos": 0}, "BULTOS_FUERA_DE_RANGO"),
        ({"bultos": 100}, "BULTOS_FUERA_DE_RANGO"),
        ({"bultos": -1}, "BULTOS_FUERA_DE_RANGO"),
        ({"telefono": "12"}, "TELEFONO_INVALIDO"),
        ({"municipio": "Ciudad Inexistente"}, "MUNICIPIO_DESCONOCIDO"),
        ({"referencia": "LUCG000000123-02"}, "CODIGO_RESERVADO"),
        ({"destinatario": "  "}, "DESTINATARIO_OBLIGATORIO"),
        ({"recaudo": "abc"}, "RECAUDO_INVALIDO"),
        ({"peso": "4.500"}, "PESO_INVALIDO"),
        ({"peso": "0"}, "PESO_INVALIDO"),
        ({"peso": "1000,5"}, "PESO_INVALIDO"),
    ],
)
def test_formulario_datos_invalidos_con_el_motivo_de_la_plantilla(
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    cambios: dict[str, Any],
    codigo: str,
) -> None:
    with pytest.raises(ErrorDominio) as e:
        capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo, **cambios))
    assert motivo(e) == (422, codigo)
    assert e.value.detalle == "Revisa los datos del envío"
    fijar_contexto(sesion_lucg, None)
    n = sesion_lucg.execute(
        text("select count(*) from app.envios where cuenta_id = :c"), {"c": cuenta_directo}
    ).scalar_one()
    assert n == 0


@pytest.mark.parametrize(
    ("peso", "esperado"), [("7,2", Decimal("7.2")), ("7.2", Decimal("7.2")), (None, None), (" ", None)]
)
def test_formulario_guarda_el_peso_declarado(
    sesion_lucg: Session,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    peso: str | None,
    esperado: Decimal | None,
) -> None:
    out = capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo, peso=peso))
    assert envio(sesion_lucg, out.id)["peso_kg"] == esperado


def test_formulario_recaudo_no_permitido_por_el_contrato(
    sesion_lucg: Session, usuario_coordinador: uuid.UUID
) -> None:
    cuenta = crear_cuenta(sesion_lucg, tipo="DIRECTO")
    crear_contrato(sesion_lucg, cuenta, {"plazo_dias": 2, "plazo_corte": "fin_de_dia"})
    with pytest.raises(ErrorDominio) as e:
        capturar(sesion_lucg, usuario_coordinador, datos(cuenta, recaudo="10.000"))
    assert motivo(e) == (422, "RECAUDO_NO_PERMITIDO")
    out = capturar(sesion_lucg, usuario_coordinador, datos(cuenta, recaudo="0"))
    assert envio(sesion_lucg, out.id)["monto_recaudo"] is None


def test_imile_no_captura(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, usuario_coordinador: uuid.UUID
) -> None:
    with pytest.raises(ErrorDominio) as e:
        capturar(sesion_lucg, usuario_coordinador, datos(cuenta_imile))
    assert motivo(e) == (409, "CUENTA_CON_CONECTOR")
    fijar_contexto(sesion_lucg, None)
    n = sesion_lucg.execute(
        text("select count(*) from app.relaciones where cuenta_id = :c"), {"c": cuenta_imile}
    ).scalar_one()
    assert n == 0


def test_formulario_cuenta_inactiva_o_sin_contrato(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, usuario_coordinador: uuid.UUID
) -> None:
    sin_contrato = crear_cuenta(sesion_lucg, tipo="DIRECTO")
    with pytest.raises(ErrorDominio) as e:
        capturar(sesion_lucg, usuario_coordinador, datos(sin_contrato))
    assert motivo(e) == (409, "CUENTA_SIN_CONTRATO")
    fijar_contexto(sesion_lucg, None)
    sesion_lucg.execute(
        text("update app.cuentas set estado = 'INACTIVA' where id = :c"), {"c": cuenta_directo}
    )
    with pytest.raises(CuentaInactiva):
        capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo))


def test_formulario_bodega_puede_capturar(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    out = capturar(sesion_lucg, usuario_bodega, datos(cuenta_directo), rol="bodega")
    assert out.recibido is True


def test_idempotencia_misma_clave_un_solo_envio(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, usuario_coordinador: uuid.UUID
) -> None:
    clave = str(uuid.uuid4())
    primera = capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo), clave=clave)
    otra_hora = datos(cuenta_directo, hora_dispositivo=HORA_DISPOSITIVO + timedelta(minutes=3))
    segunda = capturar(sesion_lucg, usuario_coordinador, otra_hora, clave=clave)
    assert segunda == primera
    fijar_contexto(sesion_lucg, None)
    n = sesion_lucg.execute(
        text("select count(*) from app.envios where cuenta_id = :c"), {"c": cuenta_directo}
    ).scalar_one()
    assert n == 1
    guardada = sesion_lucg.execute(
        text("select respuesta::text from app.idempotencia where clave = :c"),
        {"c": f"recepcion.capturas:{clave}"},
    ).scalar_one()
    assert "Destinatario" not in guardada
    assert "3000000000" not in guardada
    for otros in ({"bultos": 3}, {"peso": "7,2"}):
        with pytest.raises(ErrorDominio) as e:
            capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo, **otros), clave=clave)
        assert e.value.codigo == "IDEMPOTENCY_KEY_REUTILIZADA"


# --- sobrante con envío (D-02) ---------------------------------------------------------------------


def sobrante_de(cuenta: uuid.UUID, **cambios: Any) -> EnvioDeSobranteIn:
    base = datos(cuenta).model_dump(exclude={"cuenta_id", "caja_aqui"})
    return EnvioDeSobranteIn.model_validate({**base, **cambios})


def registrar(s: Session, usuario: uuid.UUID, relacion_id: uuid.UUID, codigo: str) -> SobranteCreadoOut:
    return lecturas.registrar_sobrante(
        s,
        principal=principal(usuario),
        relacion_id=relacion_id,
        codigo=codigo,
        observacion=None,
        foto_id=None,
        ahora=AHORA,
    )


def capturar_sobrante(
    s: Session,
    usuario: uuid.UUID,
    relacion_id: uuid.UUID,
    novedad_id: uuid.UUID,
    d: EnvioDeSobranteIn,
    *,
    rol: str = "bodega",
    clave: str | None = None,
) -> CapturaOut:
    return captura.capturar_sobrante(
        s,
        principal=principal(usuario, rol),
        relacion_id=relacion_id,
        novedad_id=novedad_id,
        datos=d,
        ahora=AHORA,
        clave=clave,
    )


def contar(s: Session, tabla: str, cuenta: uuid.UUID) -> int:
    fijar_contexto(s, None)
    sql = f"select count(*) from app.{tabla} where cuenta_id = :c"  # noqa: S608 (tablas de la prueba)
    return int(s.execute(text(sql), {"c": cuenta}).scalar_one())


@pytest.fixture
def relacion_a(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> RelacionOut:
    """Relación por archivo ABIERTA con un envío A1 de dos bultos (sin código propio)."""
    return importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("A1", 2))


def test_sobrante_crea_envio_recibido_sin_cambiar_lo_anunciado(
    sesion_lucg: Session, relacion_a: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    novedad = registrar(sesion_lucg, usuario_bodega, relacion_a.id, "AJENO-1")
    antes = avance(sesion_lucg, relacion_a.id)

    out = capturar_sobrante(
        sesion_lucg, usuario_bodega, relacion_a.id, novedad.id, sobrante_de(cuenta_directo)
    )

    assert (out.relacion_id, out.recibido, out.estado_operativo) == (relacion_a.id, True, "RECIBIDO_BODEGA")
    bs = bultos(sesion_lucg, out.id)
    assert [(b["relacion_id"], b["posicion"], b["anunciado"]) for b in bs] == [
        (relacion_a.id, 1, False),
        (relacion_a.id, 2, False),
    ]
    assert {(b["estado"], b["custodia_tipo"], b["custodia_id"]) for b in bs} == {
        ("RECIBIDO_BODEGA", "BODEGA", BODEGA_PRINCIPAL)
    }
    evs = eventos(sesion_lucg, out.id)
    assert [e["tipo"] for e in evs] == ["ENVIO_CREADO", "RECEPCION_ESCANEO", "RECEPCION_ESCANEO"]
    assert evs[0]["payload"]["origen"] == "SOBRANTE"
    assert {e["actor_id"] for e in evs} == {usuario_bodega}
    fijar_contexto(sesion_lucg, None)
    envio_de_la_novedad = sesion_lucg.execute(
        text("select envio_id from app.recepcion_novedades where id = :n"), {"n": novedad.id}
    ).scalar_one()
    assert envio_de_la_novedad == out.id
    despues = avance(sesion_lucg, relacion_a.id)
    assert (despues.esperados, despues.recibidos, despues.sobrantes) == (antes.esperados, antes.recibidos, 1)
    assert relacion(sesion_lucg, relacion_a.id)["estado"] == "EN_RECEPCION"


def test_sobrante_en_estado_recepcion_con_su_envio(
    sesion_lucg: Session, relacion_a: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    novedad = registrar(sesion_lucg, usuario_bodega, relacion_a.id, "AJENO-1")
    out = capturar_sobrante(
        sesion_lucg, usuario_bodega, relacion_a.id, novedad.id, sobrante_de(cuenta_directo)
    )
    estado = lecturas.estado_recepcion(sesion_lucg, relacion_a.id)
    assert [(x.id, x.envio_id, x.guia_lucg) for x in estado.sobrantes] == [
        (novedad.id, out.id, out.guia_lucg)
    ]


def test_sobrante_releer_etiqueta_o_codigo_no_crea_nada(
    sesion_lucg: Session, relacion_a: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    novedad = registrar(sesion_lucg, usuario_bodega, relacion_a.id, "AJENO-1")
    out = capturar_sobrante(
        sesion_lucg, usuario_bodega, relacion_a.id, novedad.id, sobrante_de(cuenta_directo)
    )
    eventos_antes = contar(sesion_lucg, "eventos", cuenta_directo)

    lectura = lecturas.recibir(
        sesion_lucg,
        principal=principal(usuario_bodega),
        relacion_id=relacion_a.id,
        codigo=f"{out.guia_lucg}-01",
        danado=None,
        hora_dispositivo=HORA_DISPOSITIVO,
    )
    assert (lectura.resultado, lectura.admite_sobrante) == ("YA_RECIBIDO", False)
    otra_vez = registrar(sesion_lucg, usuario_bodega, relacion_a.id, "AJENO-1")
    assert (otra_vez.id, otra_vez.ya_registrado) == (novedad.id, True)
    assert contar(sesion_lucg, "eventos", cuenta_directo) == eventos_antes


def test_sobrante_doble_toque_crea_un_solo_envio(
    sesion_lucg: Session, relacion_a: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    novedad = registrar(sesion_lucg, usuario_bodega, relacion_a.id, "AJENO-1")
    d = sobrante_de(cuenta_directo)
    clave = str(uuid.uuid4())
    primera = capturar_sobrante(sesion_lucg, usuario_bodega, relacion_a.id, novedad.id, d, clave=clave)
    misma = capturar_sobrante(sesion_lucg, usuario_bodega, relacion_a.id, novedad.id, d, clave=clave)
    assert misma == primera
    envios = contar(sesion_lucg, "envios", cuenta_directo)
    with pytest.raises(ErrorDominio) as e:
        capturar_sobrante(sesion_lucg, usuario_bodega, relacion_a.id, novedad.id, d, clave=str(uuid.uuid4()))
    assert motivo(e) == (409, "SOBRANTE_YA_CAPTURADO")
    assert contar(sesion_lucg, "envios", cuenta_directo) == envios


def test_sobrante_en_acta_es_409(
    sesion_lucg: Session, relacion_a: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    novedad = registrar(sesion_lucg, usuario_bodega, relacion_a.id, "AJENO-1")
    actas.cerrar(sesion_lucg, principal=principal(usuario_bodega), relacion_id=relacion_a.id, ahora=AHORA)
    with pytest.raises(ErrorDominio) as e:
        capturar_sobrante(sesion_lucg, usuario_bodega, relacion_a.id, novedad.id, sobrante_de(cuenta_directo))
    assert motivo(e) == (409, "SOBRANTE_EN_ACTA")


@pytest.mark.parametrize(
    ("con_acta", "esperado"),
    [(False, (409, "LECTURA_NO_ANULABLE")), (True, (409, "LECTURA_EN_ACTA"))],
)
def test_sobrante_con_envio_no_se_deshace_su_lectura(
    sesion_lucg: Session,
    relacion_a: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
    con_acta: bool,
    esperado: tuple[int, str],
) -> None:
    """HI-01: el sobrante con envío se recibe entero (D-02); su renglón SOBRANTE lo representa en el acta."""
    novedad = registrar(sesion_lucg, usuario_bodega, relacion_a.id, "AJENO-1")
    out = capturar_sobrante(
        sesion_lucg, usuario_bodega, relacion_a.id, novedad.id, sobrante_de(cuenta_directo)
    )
    if con_acta:
        actas.cerrar(sesion_lucg, principal=principal(usuario_bodega), relacion_id=relacion_a.id, ahora=AHORA)
    eventos_antes = contar(sesion_lucg, "eventos", cuenta_directo)
    with pytest.raises(ErrorDominio) as e:
        lecturas.anular_lectura(
            sesion_lucg,
            principal=principal(usuario_coordinador, "coordinador"),
            relacion_id=relacion_a.id,
            bulto_id=out.bultos[0].bulto_id,
            motivo="Lectura errónea",
        )
    assert motivo(e) == esperado
    assert contar(sesion_lucg, "eventos", cuenta_directo) == eventos_antes
    assert {b["estado"] for b in bultos(sesion_lucg, out.id)} == {"RECIBIDO_BODEGA"}


def test_sobrante_de_otra_relacion_o_inexistente_es_404(
    sesion_lucg: Session,
    relacion_a: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    otra = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("B1", 1))
    ajena = registrar(sesion_lucg, usuario_bodega, otra.id, "AJENO-2")
    for novedad_id in (ajena.id, uuid.uuid4()):
        with pytest.raises(ErrorDominio) as e:
            capturar_sobrante(
                sesion_lucg, usuario_bodega, relacion_a.id, novedad_id, sobrante_de(cuenta_directo)
            )
        assert motivo(e) == (404, "SOBRANTE_NO_ENCONTRADO")


@pytest.mark.parametrize("estado", ["IMPORTANDO", "FALLIDA"])
def test_sobrante_en_relacion_que_no_recibe_es_409(
    sesion_lucg: Session,
    relacion_a: RelacionOut,
    cuenta_directo: uuid.UUID,
    usuario_bodega: uuid.UUID,
    estado: str,
) -> None:
    novedad = registrar(sesion_lucg, usuario_bodega, relacion_a.id, "AJENO-1")
    fijar_contexto(sesion_lucg, None)
    sesion_lucg.execute(
        text("update app.relaciones set estado = :e where id = :r"), {"e": estado, "r": relacion_a.id}
    )
    with pytest.raises(RelacionNoAbierta):
        capturar_sobrante(sesion_lucg, usuario_bodega, relacion_a.id, novedad.id, sobrante_de(cuenta_directo))


def test_sobrante_ocasional_sin_remitente_es_422(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_ocasional: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    rel = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_ocasional, fila_csv("O1", 1))
    novedad = registrar(sesion_lucg, usuario_bodega, rel.id, "AJENO-3")
    with pytest.raises(ErrorDominio) as e:
        capturar_sobrante(sesion_lucg, usuario_bodega, rel.id, novedad.id, sobrante_de(cuenta_ocasional))
    assert motivo(e) == (422, "REMITENTE_OBLIGATORIO")
    con_remitente = sobrante_de(
        cuenta_ocasional, remitente_nombre="Quien Envía", remitente_telefono="3001112233"
    )
    out = capturar_sobrante(sesion_lucg, usuario_bodega, rel.id, novedad.id, con_remitente)
    assert envio(sesion_lucg, out.id)["remitente"] == {"nombre": "Quien Envía", "telefono": "3001112233"}


def test_estado_recepcion_dice_si_la_cuenta_exige_remitente(
    sesion_lucg: Session,
    relacion_a: RelacionOut,
    cuenta_ocasional: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    """ME-03: la bodega no ve el tipo de la cuenta; la API le dice si el sobrante necesita el remitente."""
    ocasional = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_ocasional, fila_csv("O1", 1))
    assert lecturas.estado_recepcion(sesion_lucg, ocasional.id).exige_remitente is True
    assert lecturas.estado_recepcion(sesion_lucg, relacion_a.id).exige_remitente is False


def test_sobrante_actor_sin_permiso_de_crear_envios(
    sesion_lucg: Session, relacion_a: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    novedad = registrar(sesion_lucg, usuario_bodega, relacion_a.id, "AJENO-1")
    repartidor = crear_actor(sesion_lucg, "repartidor")
    with pytest.raises(ErrorDominio) as e:
        capturar_sobrante(
            sesion_lucg, repartidor, relacion_a.id, novedad.id, sobrante_de(cuenta_directo), rol="repartidor"
        )
    assert motivo(e) == (403, "EVENTO_SIN_PERMISO")


# --- una relación de captura CERRADA no recibe (ADR-027 §4) -----------------------------------------


def _captura_cerrada_con_sobrante(
    s: Session, cuenta: uuid.UUID, coordinador: uuid.UUID, bodega: uuid.UUID
) -> tuple[CapturaOut, uuid.UUID]:
    """Relación de captura X con un envío recibido y un sobrante pendiente, CERRADA (sembrada)."""
    x = capturar(s, coordinador, datos(cuenta, bultos=1))
    novedad = registrar(s, bodega, x.relacion_id, "AJENO-X")
    fijar_contexto(s, None)
    s.execute(text("update app.relaciones set estado = 'CERRADA' where id = :r"), {"r": x.relacion_id})
    return x, novedad.id


def _operaciones_rechazadas(
    s: Session,
    cuenta: uuid.UUID,
    coordinador: uuid.UUID,
    bodega: uuid.UUID,
    x: CapturaOut,
    novedad: uuid.UUID,
) -> None:
    conteos = [contar(s, t, cuenta) for t in ("envios", "eventos", "recepcion_novedades")]
    operaciones = [
        lambda: capturar_sobrante(s, bodega, x.relacion_id, novedad, sobrante_de(cuenta)),
        lambda: registrar(s, bodega, x.relacion_id, "OTRO-AJENO"),
        lambda: lecturas.recibir(
            s,
            principal=principal(bodega),
            relacion_id=x.relacion_id,
            codigo=f"{x.guia_lucg}-01",
            danado=None,
            hora_dispositivo=HORA_DISPOSITIVO,
        ),
        lambda: lecturas.anular_lectura(
            s,
            principal=principal(coordinador, "coordinador"),
            relacion_id=x.relacion_id,
            bulto_id=x.bultos[0].bulto_id,
            motivo="Lectura errónea",
        ),
    ]
    for operacion in operaciones:
        with pytest.raises(RelacionNoAbierta):
            operacion()
    assert [contar(s, t, cuenta) for t in ("envios", "eventos", "recepcion_novedades")] == conteos
    assert relacion(s, x.relacion_id)["estado"] == "CERRADA"


def test_captura_cerrada_con_otra_abierta_no_recibe(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, usuario_coordinador: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    x, novedad = _captura_cerrada_con_sobrante(
        sesion_lucg, cuenta_directo, usuario_coordinador, usuario_bodega
    )
    y = capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo, caja_aqui=False))
    assert y.relacion_id != x.relacion_id
    _operaciones_rechazadas(sesion_lucg, cuenta_directo, usuario_coordinador, usuario_bodega, x, novedad)
    assert relacion(sesion_lucg, y.relacion_id)["estado"] == "ABIERTA"


def test_captura_cerrada_sola_no_recibe_y_la_siguiente_crea_otra(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, usuario_coordinador: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    x, novedad = _captura_cerrada_con_sobrante(
        sesion_lucg, cuenta_directo, usuario_coordinador, usuario_bodega
    )
    _operaciones_rechazadas(sesion_lucg, cuenta_directo, usuario_coordinador, usuario_bodega, x, novedad)
    siguiente = capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo))
    assert siguiente.relacion_id != x.relacion_id
    assert relacion(sesion_lucg, siguiente.relacion_id)["origen"] == "CAPTURA"


def test_captura_cerrada_no_cambia_la_relacion_por_archivo_cerrada(
    sesion_lucg: Session, relacion_a: RelacionOut, cuenta_directo: uuid.UUID, usuario_bodega: uuid.UUID
) -> None:
    """Regresión ADR-024: una relación por archivo CERRADA sigue recibiendo y vuelve a EN_RECEPCION."""
    fijar_contexto(sesion_lucg, None)
    sesion_lucg.execute(
        text("update app.relaciones set estado = 'CERRADA' where id = :r"), {"r": relacion_a.id}
    )
    nuevo = registrar(sesion_lucg, usuario_bodega, relacion_a.id, "AJENO-T")
    assert nuevo.ya_registrado is False
    assert relacion(sesion_lucg, relacion_a.id)["estado"] == "EN_RECEPCION"
    fijar_contexto(sesion_lucg, None)
    sesion_lucg.execute(
        text("update app.relaciones set estado = 'CERRADA' where id = :r"), {"r": relacion_a.id}
    )
    lectura = lecturas.recibir(
        sesion_lucg,
        principal=principal(usuario_bodega),
        relacion_id=relacion_a.id,
        codigo="A1",
        danado=None,
        hora_dispositivo=HORA_DISPOSITIVO,
    )
    assert lectura.resultado == "RECIBIDO"
    assert relacion(sesion_lucg, relacion_a.id)["estado"] == "EN_RECEPCION"
