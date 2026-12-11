"""Captura rápida: «Nuevo envío» y sobrante con envío (D-01..D-05 de 2.4; R30, R01; ADR-027).

Corre en `sesion_lucg` (rollback al terminar). Los eventos solo los escribe `registrar_evento`; las relaciones
por archivo se importan con el servicio real (CSV sintético, `storage_falso`).
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import fijar_contexto
from app.core.errors import ErrorDominio
from app.modules.envios.errores import CuentaInactiva
from app.modules.envios.plazos import calcular_fecha_limite
from app.modules.recepcion import captura, lecturas
from app.modules.recepcion.esquemas import CapturaIn, CapturaOut
from tests.conftest import StorageFalso
from tests.fabricas import BODEGA_PRINCIPAL, crear_contrato, crear_cuenta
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
    with pytest.raises(ErrorDominio) as e:
        capturar(sesion_lucg, usuario_coordinador, datos(cuenta_directo, bultos=3), clave=clave)
    assert e.value.codigo == "IDEMPOTENCY_KEY_REUTILIZADA"
