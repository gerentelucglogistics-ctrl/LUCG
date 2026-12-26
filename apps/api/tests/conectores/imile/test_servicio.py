"""Servicio del conector IMILE: crear, procesar y consultar importaciones (R20, R21, R22; D-04..D-13)."""

import hashlib
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest
import sentry_sdk
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.modules.conectores.imile import lectura, normalizacion, payloads, servicio, storage
from app.modules.conectores.imile.columnas import MAX_BYTES
from app.modules.conectores.imile.errores import (
    ArchivoDemasiadoGrande,
    ArchivoNoReconocido,
    CuentaSinContrato,
    ImportacionNoEncontrada,
    StorageNoConfigurado,
    StorageNoDisponible,
)
from app.modules.conectores.imile.esquemas import FilaImportacionOut, ImportacionOut
from app.modules.conectores.imile.lectura import FilaLeida
from app.modules.conectores.imile.normalizacion import hora_bogota_a_utc
from app.modules.envios.errores import CuentaInactiva
from app.modules.envios.esquemas import DatosEnvioNuevo, EventoNuevo
from app.modules.envios.estados import MARCA_CONFLICTO, MARCA_SIN_LLEGADA, ActorTipo, TipoEvento
from app.modules.envios.plazos import BOGOTA, calcular_fecha_limite
from app.modules.envios.servicio import registrar_evento
from tests.conectores.imile.conftest import fixture_bytes, hacer_libro, importar_bytes, libro_de, valores_fila
from tests.fabricas import (
    BODEGA_PRINCIPAL,
    CONTEXTO_COORDINADOR,
    crear_actor,
    crear_contrato,
    crear_cuenta,
    crear_cuenta_imile,
    fijar_contexto,
    poner_estado_cuenta,
)

COORDINADOR = Principal(
    user_id=str(uuid.uuid4()), org_tipo="lucg", org_id=None, roles=["coordinador"], dispositivo_id=None
)


def _crear(
    s: Session,
    cuenta: uuid.UUID,
    datos: bytes,
    *,
    clave: str | None = None,
    principal: Principal | None = None,
    origen: servicio.OrigenImportacion = "CLI",
) -> servicio.ImportacionCreada:
    return servicio.crear_importacion(
        s,
        cuenta_id=cuenta,
        datos=datos,
        nombre_archivo="archivo.xlsx",
        origen=origen,
        principal=principal,
        clave=clave,
    )


def _fila_bd(s: Session, importacion_id: uuid.UUID) -> dict[str, object]:
    fijar_contexto(s, "lucg", None, ["coordinador"])
    return dict(
        s.execute(text("select * from app.importaciones where id = :id"), {"id": importacion_id})
        .mappings()
        .one()
    )


def _cantidad_importaciones(s: Session, cuenta: uuid.UUID) -> int:
    fijar_contexto(s, "lucg", None, ["coordinador"])
    sql = "select count(*) from app.importaciones where cuenta_id = :c"
    return int(s.execute(text(sql), {"c": cuenta}).scalar_one())


# --- crear_importacion -----------------------------------------------------------------------------


def test_crear_importacion_pendiente_con_original(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    datos = fixture_bytes("llegada.xlsx")
    creada = _crear(sesion_lucg, cuenta_imile, datos)
    imp = creada.importacion
    sha = hashlib.sha256(datos).hexdigest()
    assert creada.encolar is True
    assert (imp.estado, imp.tipo.value, imp.sha256, imp.origen) == ("PENDIENTE", "LLEGADA", sha, "CLI")
    assert imp.cuenta_id == cuenta_imile
    assert imp.nombre_archivo == "archivo.xlsx"
    assert imp.filas_total is None
    assert imp.conteos.creadas == 0
    fila = _fila_bd(sesion_lucg, imp.id)
    assert fila["usuario_id"] is None
    ruta = str(fila["ruta_storage"])
    hoy = imp.creado_en.astimezone(BOGOTA).date().isoformat()
    assert ruta == f"imile/{hoy}/{sha}.xlsx"
    assert storage_falso[ruta] == datos


def test_crear_importacion_guarda_usuario_y_origen_api(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    creada = _crear(
        sesion_lucg, cuenta_imile, fixture_bytes("entregas_dia.xlsx"), principal=COORDINADOR, origen="API"
    )
    assert creada.importacion.tipo.value == "ENTREGAS"
    assert creada.importacion.origen == "API"
    assert str(_fila_bd(sesion_lucg, creada.importacion.id)["usuario_id"]) == COORDINADOR.user_id


def test_crear_cabecera_desconocida_no_sube_ni_inserta(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    datos = hacer_libro(["Columna", "Otra"], [["a", "b"]])
    with pytest.raises(ArchivoNoReconocido):
        _crear(sesion_lucg, cuenta_imile, datos)
    assert storage_falso == {}
    assert _cantidad_importaciones(sesion_lucg, cuenta_imile) == 0


def test_crear_archivo_demasiado_grande(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    with pytest.raises(ArchivoDemasiadoGrande):
        _crear(sesion_lucg, cuenta_imile, b"PK\x03\x04" + b"\x00" * MAX_BYTES)
    assert storage_falso == {}


def test_crear_cuenta_inexistente_sin_contrato(sesion_lucg: Session, storage_falso: dict[str, bytes]) -> None:
    with pytest.raises(CuentaSinContrato):
        _crear(sesion_lucg, uuid.uuid4(), fixture_bytes("llegada.xlsx"))
    assert storage_falso == {}


def test_crear_contrato_futuro_o_vencido(sesion_lucg: Session, storage_falso: dict[str, bytes]) -> None:
    futura = crear_cuenta(sesion_lucg, f"IMILE {uuid.uuid4().hex[:8]}")
    crear_contrato(sesion_lucg, futura, {"plazo_dias": 2}, vigente_desde=date.today() + timedelta(days=5))
    vencida = crear_cuenta(sesion_lucg, f"IMILE {uuid.uuid4().hex[:8]}")
    crear_contrato(
        sesion_lucg,
        vencida,
        {"plazo_dias": 2},
        vigente_desde=date.today() - timedelta(days=30),
        vigente_hasta=date.today() - timedelta(days=5),
    )
    for cuenta in (futura, vencida):
        with pytest.raises(CuentaSinContrato):
            _crear(sesion_lucg, cuenta, fixture_bytes("llegada.xlsx"))
    assert storage_falso == {}


def test_crear_mismo_archivo_sin_clave_o_con_claves_distintas_d04(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    datos = fixture_bytes("llegada.xlsx")
    a = _crear(sesion_lucg, cuenta_imile, datos).importacion
    b = _crear(sesion_lucg, cuenta_imile, datos).importacion
    c = _crear(sesion_lucg, cuenta_imile, datos, clave=f"k-{uuid.uuid4()}").importacion
    d = _crear(sesion_lucg, cuenta_imile, datos, clave=f"k-{uuid.uuid4()}").importacion
    assert len({a.id, b.id, c.id, d.id}) == 4
    assert {a.sha256, b.sha256, c.sha256, d.sha256} == {hashlib.sha256(datos).hexdigest()}
    assert len(storage_falso) == 1  # misma ruta, upsert


def test_crear_misma_clave_mismo_cuerpo_devuelve_la_misma(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    datos = fixture_bytes("llegada.xlsx")
    clave = f"k-{uuid.uuid4()}"
    primera = _crear(sesion_lucg, cuenta_imile, datos, clave=clave, principal=COORDINADOR)
    storage_falso.clear()
    segunda = _crear(sesion_lucg, cuenta_imile, datos, clave=clave, principal=COORDINADOR)
    assert segunda.importacion.id == primera.importacion.id
    assert segunda.encolar is True  # sigue PENDIENTE en la base
    assert storage_falso == {}  # el reenvío no vuelve a subir
    assert _cantidad_importaciones(sesion_lucg, cuenta_imile) == 1


def _poner_estado(s: Session, importacion_id: uuid.UUID, estado: str) -> None:
    fijar_contexto(s, "lucg", None, ["coordinador"])
    s.execute(
        text("update app.importaciones set estado = :e where id = :id"), {"id": importacion_id, "e": estado}
    )
    s.commit()


def test_crear_reenvio_de_importacion_completada_no_encola(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    datos = fixture_bytes("llegada.xlsx")
    clave = f"k-{uuid.uuid4()}"
    primera = _crear(sesion_lucg, cuenta_imile, datos, clave=clave)
    _poner_estado(sesion_lucg, primera.importacion.id, "COMPLETADA")
    segunda = _crear(sesion_lucg, cuenta_imile, datos, clave=clave)
    assert segunda.importacion.id == primera.importacion.id
    assert segunda.importacion.estado == "COMPLETADA"
    assert segunda.encolar is False


def test_crear_reenvio_de_importacion_procesando_reencola(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    """El job se cayó a mitad: subir el mismo archivo la reanuda (misma importación, otra vez en cola)."""
    datos = fixture_bytes("llegada.xlsx")
    clave = f"k-{uuid.uuid4()}"
    primera = _crear(sesion_lucg, cuenta_imile, datos, clave=clave)
    _poner_estado(sesion_lucg, primera.importacion.id, "PROCESANDO")
    segunda = _crear(sesion_lucg, cuenta_imile, datos, clave=clave)
    assert segunda.importacion.id == primera.importacion.id
    assert segunda.importacion.estado == "PROCESANDO"
    assert segunda.encolar is True
    assert _cantidad_importaciones(sesion_lucg, cuenta_imile) == 1


def test_crear_reenvio_de_importacion_fallida_crea_una_nueva(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    """La repetida quedó FALLIDA: el mismo archivo con la misma clave es una importación nueva PENDIENTE,
    con el original subido otra vez, y desde entonces la clave devuelve la nueva."""
    datos = fixture_bytes("llegada.xlsx")
    clave = f"k-{uuid.uuid4()}"
    primera = _crear(sesion_lucg, cuenta_imile, datos, clave=clave)
    servicio.marcar_fallida(sesion_lucg, primera.importacion.id, "PRUEBA")
    storage_falso.clear()
    segunda = _crear(sesion_lucg, cuenta_imile, datos, clave=clave)
    assert segunda.importacion.id != primera.importacion.id
    assert (segunda.importacion.estado, segunda.encolar) == ("PENDIENTE", True)
    assert list(storage_falso.values()) == [datos]
    tercera = _crear(sesion_lucg, cuenta_imile, datos, clave=clave)
    assert tercera.importacion.id == segunda.importacion.id
    assert _cantidad_importaciones(sesion_lucg, cuenta_imile) == 2
    assert _fila_bd(sesion_lucg, primera.importacion.id)["estado"] == "FALLIDA"


def test_crear_misma_clave_otro_archivo_422(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    clave = f"k-{uuid.uuid4()}"
    _crear(sesion_lucg, cuenta_imile, fixture_bytes("llegada.xlsx"), clave=clave)
    with pytest.raises(ErrorDominio) as e:
        _crear(sesion_lucg, cuenta_imile, fixture_bytes("entregas_dia.xlsx"), clave=clave)
    assert (e.value.codigo, e.value.status) == ("IDEMPOTENCY_KEY_REUTILIZADA", 422)


# --- cuenta INACTIVA (D-11 de 2.1; pregunta 3 de RESEARCH) -----------------------------------------


def test_inactiva_importacion_nueva_se_rechaza_sin_subir(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    poner_estado_cuenta(sesion_lucg, cuenta_imile, "INACTIVA")
    with pytest.raises(CuentaInactiva) as e:
        _crear(sesion_lucg, cuenta_imile, fixture_bytes("llegada.xlsx"))
    assert (e.value.codigo, e.value.status) == ("CUENTA_INACTIVA", 409)
    assert storage_falso == {}
    assert _cantidad_importaciones(sesion_lucg, cuenta_imile) == 0


def test_inactiva_importacion_encolada_termina(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    """Encolada con la cuenta ACTIVA: termina; la guía ya existente se aplica y las nuevas fallan por fila."""
    s = sesion_lucg
    filas = [valores_fila("llegada.xlsx", i) for i in range(3)]
    previa = importar_bytes(s, cuenta_imile, libro_de("llegada.xlsx", filas[:1]))
    assert previa.conteos.creadas == 1
    creada = _crear(s, cuenta_imile, libro_de("llegada.xlsx", filas))
    poner_estado_cuenta(s, cuenta_imile, "INACTIVA")

    imp = servicio.procesar_importacion(s, creada.importacion.id)

    assert imp.estado == "COMPLETADA_CON_ERRORES"
    assert (imp.conteos.repetidas, imp.conteos.errores, imp.conteos.creadas) == (1, 2, 0)
    assert [(f.resultado, f.motivo) for f in _filas(s, imp.id)] == [
        ("repetida", None),
        ("error", "CUENTA_INACTIVA"),
        ("error", "CUENTA_INACTIVA"),
    ]


def test_inactiva_reactivada_vuelve_a_importar(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    datos = libro_de("llegada.xlsx", [valores_fila("llegada.xlsx", 0)])
    poner_estado_cuenta(sesion_lucg, cuenta_imile, "INACTIVA")
    with pytest.raises(CuentaInactiva):
        _crear(sesion_lucg, cuenta_imile, datos)
    poner_estado_cuenta(sesion_lucg, cuenta_imile, "ACTIVA")
    imp = importar_bytes(sesion_lucg, cuenta_imile, datos)
    assert (imp.estado, imp.conteos.creadas) == ("COMPLETADA", 1)


# --- obtener_importacion ---------------------------------------------------------------------------


def _con_filas(s: Session, cuenta: uuid.UUID, resultados: list[str]) -> uuid.UUID:
    """Importación con filas de reporte insertadas a mano (fila 2, 3, ...)."""
    imp = _crear(s, cuenta, fixture_bytes("llegada.xlsx")).importacion
    fijar_contexto(s, "lucg", None, ["coordinador"])
    for i, r in enumerate(resultados, start=2):
        s.execute(
            text(
                "insert into app.importacion_filas (importacion_id, cuenta_id, fila, guia, resultado, motivo)"
                " values (:i, :c, :f, :g, :r, :m)"
            ),
            {"i": imp.id, "c": cuenta, "f": i, "g": f"G{i}", "r": r, "m": "x" if r == "error" else None},
        )
    return imp.id


def test_reporte_pagina_por_desde_fila_y_limite(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    imp_id = _con_filas(sesion_lucg, cuenta_imile, ["creada"] * 5)
    r = servicio.obtener_importacion(sesion_lucg, imp_id, limite=2)
    assert [f.fila for f in r.filas] == [2, 3]
    assert r.siguiente_fila == 4
    r = servicio.obtener_importacion(sesion_lucg, imp_id, desde_fila=4, limite=2)
    assert [f.fila for f in r.filas] == [4, 5]
    assert r.siguiente_fila == 6
    r = servicio.obtener_importacion(sesion_lucg, imp_id, desde_fila=6, limite=2)
    assert [f.fila for f in r.filas] == [6]
    assert r.siguiente_fila is None
    assert r.id == imp_id
    assert r.filas[0].guia == "G6"
    assert r.filas[0].diferencias == []


def test_reporte_filtra_por_resultado(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    imp_id = _con_filas(sesion_lucg, cuenta_imile, ["creada", "error", "repetida", "error"])
    r = servicio.obtener_importacion(sesion_lucg, imp_id, resultado="error")
    assert [(f.fila, f.resultado, f.motivo) for f in r.filas] == [(3, "error", "x"), (5, "error", "x")]
    assert r.siguiente_fila is None


def test_reporte_inexistente_o_de_otra_cuenta(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    imp_id = _con_filas(sesion_lucg, cuenta_imile, ["creada"])
    with pytest.raises(ImportacionNoEncontrada):
        servicio.obtener_importacion(sesion_lucg, uuid.uuid4())
    otra = crear_cuenta(sesion_lucg)
    fijar_contexto(sesion_lucg, "cuenta", otra, [])
    with pytest.raises(ImportacionNoEncontrada):
        servicio.obtener_importacion(sesion_lucg, imp_id)
    fijar_contexto(sesion_lucg, "cuenta", cuenta_imile, [])
    assert servicio.obtener_importacion(sesion_lucg, imp_id).cuenta_id == cuenta_imile


# --- procesar_importacion --------------------------------------------------------------------------

REGLAS = {"plazo_dias": 2, "plazo_corte": "fin_de_dia"}
CONTEOS = (
    "creadas",
    "aplicadas",
    "repetidas",
    "conflictos",
    "errores",
    "sin_llegada_registrada",
    "fuera_cobertura",
)


def _importar(s: Session, cuenta: uuid.UUID, datos: bytes) -> ImportacionOut:
    return importar_bytes(s, cuenta, datos)


def _conteos(imp: ImportacionOut) -> dict[str, int]:
    return imp.conteos.model_dump()


def _esperado(**kw: int) -> dict[str, int]:
    return {**dict.fromkeys(CONTEOS, 0), **kw}


def _totales(s: Session, cuenta: uuid.UUID) -> tuple[int, int]:
    fijar_contexto(s, "lucg", None, ["coordinador"])
    envios = s.execute(text("select count(*) from app.envios where cuenta_id = :c"), {"c": cuenta})
    eventos = s.execute(text("select count(*) from app.eventos where cuenta_id = :c"), {"c": cuenta})
    return int(envios.scalar_one()), int(eventos.scalar_one())


def _filas(s: Session, importacion_id: uuid.UUID) -> list[FilaImportacionOut]:
    fijar_contexto(s, "lucg", None, ["coordinador"])
    return servicio.obtener_importacion(s, importacion_id, limite=10_000).filas


def _envio(s: Session, envio_id: uuid.UUID | None) -> dict[str, Any]:
    fijar_contexto(s, "lucg", None, ["coordinador"])
    sql = "select estado_operativo::text as estado, marcas, fecha_limite from app.envios where id = :id"
    return dict(s.execute(text(sql), {"id": envio_id}).mappings().one())


def _custodias(s: Session, cuenta: uuid.UUID) -> set[tuple[str, str, uuid.UUID | None]]:
    """Ternas distintas (envío o bulto, custodia_tipo, custodia_id) de la cuenta."""
    fijar_contexto(s, "lucg", None, ["coordinador"])
    filas = s.execute(
        text(
            "select 'envio', custodia_tipo::text, custodia_id from app.envios where cuenta_id = :c"
            " union select 'bulto', b.custodia_tipo::text, b.custodia_id from app.bultos b"
            " join app.envios e on e.id = b.envio_id where e.cuenta_id = :c"
        ),
        {"c": cuenta},
    )
    return {(origen, tipo, custodio) for origen, tipo, custodio in filas}


def _scan_time(fila: FilaLeida) -> datetime:
    return hora_bogota_a_utc(fila.valores["Scan Time"])


def test_llegada_entregas_y_reimportar_conteos_de_las_fixtures(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    s = sesion_lucg
    llegada = _importar(s, cuenta_imile, fixture_bytes("llegada.xlsx"))
    assert (llegada.estado, llegada.filas_total, llegada.error) == ("COMPLETADA", 219, None)
    assert llegada.iniciado_en is not None
    assert llegada.terminado_en is not None
    assert _conteos(llegada) == _esperado(creadas=219, fuera_cobertura=1)

    # R20: guia_aliado, RECIBIDO_BODEGA y fecha_limite = 23:59 Bogotá (glosario) del Scan Time + 2 días.
    primera = _filas(s, llegada.id)[0]
    _, filas_llegada = lectura.leer(fixture_bytes("llegada.xlsx"))
    scan = _scan_time(filas_llegada[0])
    envio = _envio(s, primera.envio_id)
    assert envio["estado"] == "RECIBIDO_BODEGA"
    dia = scan.astimezone(BOGOTA).date() + timedelta(days=2)
    assert envio["fecha_limite"] == datetime.combine(dia, time(23, 59), tzinfo=BOGOTA)
    referencia = s.execute(
        text("select tipo, valor from app.referencias_externas where envio_id = :e"), {"e": primera.envio_id}
    ).one()
    assert tuple(referencia) == ("guia_aliado", primera.guia)
    # D-15 de 2.2: cada envío creado por la llegada (y su bulto) queda en custodia de la bodega principal.
    en_bodega = {("envio", "BODEGA", BODEGA_PRINCIPAL), ("bulto", "BODEGA", BODEGA_PRINCIPAL)}
    assert _custodias(s, cuenta_imile) == en_bodega

    del_dia = _importar(s, cuenta_imile, fixture_bytes("entregas_dia.xlsx"))
    assert (del_dia.estado, del_dia.filas_total) == ("COMPLETADA", 13)
    assert _conteos(del_dia) == _esperado(aplicadas=13)
    assert {_envio(s, f.envio_id)["estado"] for f in _filas(s, del_dia.id)} == {"ENTREGADO"}

    mes = _importar(s, cuenta_imile, fixture_bytes("entregas_mes.xlsx"))
    assert (mes.estado, mes.filas_total) == ("COMPLETADA", 503)
    assert _conteos(mes) == _esperado(creadas=503, sin_llegada_registrada=503, fuera_cobertura=2)
    assert _totales(s, cuenta_imile) == (722, 735)

    # R22 / D-04: reimportar crea una importación nueva con todas sus filas repetida y no cambia nada.
    for nombre, total in (("llegada.xlsx", 219), ("entregas_dia.xlsx", 13), ("entregas_mes.xlsx", 503)):
        otra = _importar(s, cuenta_imile, fixture_bytes(nombre))
        assert otra.id not in (llegada.id, del_dia.id, mes.id)
        assert otra.estado == "COMPLETADA"
        assert _conteos(otra) == _esperado(repetidas=total)
        assert _totales(s, cuenta_imile) == (722, 735)


def test_plazo_de_imile_en_dias_calendario_aunque_venza_en_domingo(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    """D-17 de 4.3 (ADR-037 §7): el calendario de festivos no toca los plazos en días calendario."""
    fila = valores_fila("llegada.xlsx")
    fila["Scan Time"] = "2026-12-04 10:00:00"  # viernes
    imp = _importar(sesion_lucg, cuenta_imile, libro_de("llegada.xlsx", [fila]))
    envio = _envio(sesion_lucg, _filas(sesion_lucg, imp.id)[0].envio_id)
    assert envio["fecha_limite"] == datetime(2026, 12, 6, 23, 59, tzinfo=BOGOTA)


def test_orden_inverso_entregas_y_luego_llegada_d09(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    s = sesion_lucg
    del_dia = _importar(s, cuenta_imile, fixture_bytes("entregas_dia.xlsx"))
    assert _conteos(del_dia) == _esperado(creadas=13, sin_llegada_registrada=13)

    llegada = _importar(s, cuenta_imile, fixture_bytes("llegada.xlsx"))
    assert _conteos(llegada) == _esperado(creadas=206, aplicadas=13, fuera_cobertura=1)

    _, filas_llegada = lectura.leer(fixture_bytes("llegada.xlsx"))
    scan_por_guia = {normalizacion.guia(f.valores["Waybill Number"]): _scan_time(f) for f in filas_llegada}
    entregados = _filas(s, del_dia.id)
    assert len(entregados) == 13
    for f in entregados:
        envio = _envio(s, f.envio_id)
        assert envio["estado"] == "ENTREGADO"
        assert MARCA_SIN_LLEGADA not in envio["marcas"]
        assert f.guia is not None
        assert envio["fecha_limite"] == calcular_fecha_limite(scan_por_guia[f.guia], REGLAS)


def test_error_fila_hora_invalida_y_las_demas_entran(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    filas = [valores_fila("llegada.xlsx", i) for i in range(3)]
    filas[1]["Scan Time"] = "ayer por la tarde"
    imp = _importar(sesion_lucg, cuenta_imile, libro_de("llegada.xlsx", filas))
    assert imp.estado == "COMPLETADA_CON_ERRORES"
    assert _conteos(imp) == _esperado(creadas=2, errores=1)
    error = [f for f in _filas(sesion_lucg, imp.id) if f.resultado == "error"]
    assert [f.fila for f in error] == [3]
    assert error[0].motivo
    assert "ayer" not in error[0].motivo
    assert error[0].evento_id is None


def test_error_fila_error_de_dominio_de_registrar_evento(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    storage_falso: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def falla(*_a: Any, **_k: Any) -> Any:
        raise ErrorDominio("REGLA_DE_PRUEBA", "detalle con datos", status=409)

    monkeypatch.setattr(servicio, "registrar_evento", falla)
    filas = [valores_fila("llegada.xlsx", i) for i in range(2)]
    imp = _importar(sesion_lucg, cuenta_imile, libro_de("llegada.xlsx", filas))
    assert imp.estado == "COMPLETADA_CON_ERRORES"
    assert _conteos(imp) == _esperado(errores=2)
    resultado = {(f.motivo, f.guia is not None) for f in _filas(sesion_lucg, imp.id)}
    assert resultado == {("REGLA_DE_PRUEBA", True)}


def test_diferencias_mismo_id_otro_pod_source_d11(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    primera = _importar(sesion_lucg, cuenta_imile, fixture_bytes("entregas_dia.xlsx"))
    fila = valores_fila("entregas_dia.xlsx")
    fila["POD Source"] = f"{fila['POD Source']}-OTRO"
    imp = _importar(sesion_lucg, cuenta_imile, libro_de("entregas_dia.xlsx", [fila]))
    assert _conteos(imp) == _esperado(repetidas=1)
    (f,) = _filas(sesion_lucg, imp.id)
    original = _filas(sesion_lucg, primera.id)[0]
    assert (f.resultado, f.diferencias) == ("repetida", ["pod_origen"])
    assert (f.evento_id, f.envio_id) == (original.evento_id, original.envio_id)
    assert _totales(sesion_lucg, cuenta_imile) == (13, 13)


def test_guia_duplicada_en_la_llegada_otro_scan_time_d13(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    base = valores_fila("llegada.xlsx")
    despues = dict(base)
    despues["Scan Time"] = (
        (_scan_time(FilaLeida(2, base)) + timedelta(hours=3)).astimezone(BOGOTA).strftime("%Y-%m-%d %H:%M:%S")
    )
    imp = _importar(sesion_lucg, cuenta_imile, libro_de("llegada.xlsx", [base, despues]))
    filas = _filas(sesion_lucg, imp.id)
    assert [f.resultado for f in filas] == ["creada", "conflicto"]
    assert _conteos(imp)["conflictos"] == 1
    assert filas[0].envio_id == filas[1].envio_id
    envio = _envio(sesion_lucg, filas[0].envio_id)
    assert envio["fecha_limite"] == calcular_fecha_limite(_scan_time(FilaLeida(2, base)), REGLAS)


def test_llegada_sobre_envio_de_relacion_en_guia_creada_queda_en_conflicto_d03(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    """D-03 de 2.3: no ocurre (la importación de relaciones rechaza cuentas con conector IMILE); si
    ocurriera, la llegada encuentra el envío por su guia_aliado, no lo crea de nuevo, no cambia su estado y
    queda en conflicto. El código del conector no cambia (D-02)."""
    s = sesion_lucg
    fila = valores_fila("llegada.xlsx")
    guia = normalizacion.guia(fila["Waybill Number"])
    relacion = EventoNuevo(
        id=uuid.uuid4(),
        tipo=TipoEvento.RELACION_IMPORTADA,
        actor_tipo=ActorTipo.USUARIO,
        actor_id=crear_actor(s, "coordinador"),
        hora_dispositivo=datetime.now(UTC),
    )
    datos = DatosEnvioNuevo(cuenta_id=cuenta_imile, referencias=[("guia_aliado", guia)], bultos=[guia])
    creado = registrar_evento(s, relacion, envio_nuevo=datos)
    envios_antes, eventos_antes = _totales(s, cuenta_imile)

    imp = _importar(s, cuenta_imile, libro_de("llegada.xlsx", [fila]))

    (f,) = _filas(s, imp.id)
    assert (f.resultado, f.envio_id) == ("conflicto", creado.envio_id)
    assert _conteos(imp) == _esperado(conflictos=1)
    envio = _envio(s, creado.envio_id)
    assert envio["estado"] == "GUIA_CREADA"
    assert MARCA_CONFLICTO in envio["marcas"]
    assert envio["fecha_limite"] is None
    assert _totales(s, cuenta_imile) == (envios_antes, eventos_antes + 1)


def test_guia_duplicada_mismo_scan_time_repetida_d13(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    base = valores_fila("llegada.xlsx")
    imp = _importar(sesion_lucg, cuenta_imile, libro_de("llegada.xlsx", [base, dict(base)]))
    assert [f.resultado for f in _filas(sesion_lucg, imp.id)] == ["creada", "repetida"]
    assert _conteos(imp) == _esperado(creadas=1, repetidas=1)


def test_procesar_importacion_terminada_no_hace_nada(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    imp = _importar(sesion_lucg, cuenta_imile, libro_de("llegada.xlsx", [valores_fila("llegada.xlsx")]))
    storage_falso.clear()  # si volviera a procesar, la descarga fallaría
    assert servicio.procesar_importacion(sesion_lucg, imp.id) == imp
    assert len(_filas(sesion_lucg, imp.id)) == 1


def test_procesar_importacion_inexistente(sesion_lucg: Session) -> None:
    with pytest.raises(ImportacionNoEncontrada):
        servicio.procesar_importacion(sesion_lucg, uuid.uuid4())


def test_sin_bodega_principal_activa_falla_sin_eventos(
    conexion: Connection, storage_falso: dict[str, bytes]
) -> None:
    """D-11/D-15 de 2.2: sin bodega principal activa la importación queda FALLIDA antes de procesar filas."""
    # `lucg_api` solo lee el catálogo: se desactiva como `postgres` en la transacción de la prueba (rollback).
    conexion.execute(text("update app.bodegas set activo = false where principal"))
    conexion.execute(text("set local role lucg_api"))
    conexion.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    s = Session(bind=conexion, join_transaction_mode="create_savepoint")
    try:
        cuenta = crear_cuenta_imile(s)
        imp = _importar(s, cuenta, fixture_bytes("llegada.xlsx"))
        assert (imp.estado, imp.error) == ("FALLIDA", servicio.SIN_BODEGA_PRINCIPAL)
        assert _conteos(imp) == _esperado()
        assert _filas(s, imp.id) == []
        assert _totales(s, cuenta) == (0, 0)
    finally:
        s.close()


# --- fallos, reanudación y errores inesperados -----------------------------------------------------


def _sustituir_original(
    s: Session, storage_falso: dict[str, bytes], importacion_id: uuid.UUID, datos: bytes, *, con_sha: bool
) -> None:
    """Cambia el original guardado; con `con_sha` también el sha256 registrado (pasa la verificación)."""
    fila = _fila_bd(s, importacion_id)
    storage_falso[str(fila["ruta_storage"])] = datos
    if con_sha:
        s.execute(
            text("update app.importaciones set sha256 = :sha where id = :id"),
            {"sha": hashlib.sha256(datos).hexdigest(), "id": importacion_id},
        )


def _libro_llegada(n: int) -> bytes:
    return libro_de("llegada.xlsx", [valores_fila("llegada.xlsx", i) for i in range(n)])


def test_fallida_original_ausente(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    imp = _crear(sesion_lucg, cuenta_imile, _libro_llegada(1)).importacion
    storage_falso.clear()
    out = servicio.procesar_importacion(sesion_lucg, imp.id)
    assert (out.estado, out.error) == ("FALLIDA", "ORIGINAL_NO_ENCONTRADO")
    assert out.terminado_en is not None
    assert _filas(sesion_lucg, imp.id) == []


def test_fallida_sha256_no_coincide(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    imp = _crear(sesion_lucg, cuenta_imile, _libro_llegada(1)).importacion
    _sustituir_original(sesion_lucg, storage_falso, imp.id, _libro_llegada(2), con_sha=False)
    out = servicio.procesar_importacion(sesion_lucg, imp.id)
    assert (out.estado, out.error) == ("FALLIDA", "SHA256_NO_COINCIDE")
    assert _filas(sesion_lucg, imp.id) == []


@pytest.mark.parametrize(
    ("datos", "codigo"),
    [
        (b"esto no es un xlsx", "ARCHIVO_INVALIDO"),
        (hacer_libro(["Columna"], [["x"]]), "ARCHIVO_NO_RECONOCIDO"),
        (fixture_bytes("entregas_dia.xlsx"), "TIPO_NO_COINCIDE"),
    ],
)
def test_fallida_original_ilegible_o_de_otro_tipo(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    storage_falso: dict[str, bytes],
    datos: bytes,
    codigo: str,
) -> None:
    imp = _crear(sesion_lucg, cuenta_imile, _libro_llegada(1)).importacion
    _sustituir_original(sesion_lucg, storage_falso, imp.id, datos, con_sha=True)
    out = servicio.procesar_importacion(sesion_lucg, imp.id)
    assert (out.estado, out.error) == ("FALLIDA", codigo)


@pytest.mark.parametrize("error", [StorageNoDisponible, StorageNoConfigurado])
def test_fallida_no_se_marca_si_storage_falla(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    storage_falso: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
    error: type[ErrorDominio],
) -> None:
    imp = _crear(sesion_lucg, cuenta_imile, _libro_llegada(1)).importacion
    descargar_real = storage.descargar

    def caido(_ruta: str) -> bytes:
        raise error()

    monkeypatch.setattr(storage, "descargar", caido)
    with pytest.raises(error):
        servicio.procesar_importacion(sesion_lucg, imp.id)
    fila = _fila_bd(sesion_lucg, imp.id)
    assert (fila["estado"], fila["error"]) == ("PROCESANDO", None)
    monkeypatch.setattr(storage, "descargar", descargar_real)
    assert servicio.procesar_importacion(sesion_lucg, imp.id).estado == "COMPLETADA"


def test_fallida_marcar_fallida_y_no_op_con_id_inexistente(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    servicio.marcar_fallida(sesion_lucg, uuid.uuid4(), "JOB_HUERFANO")  # no lanza
    imp = _crear(sesion_lucg, cuenta_imile, _libro_llegada(1)).importacion
    servicio.marcar_fallida(sesion_lucg, imp.id, "PRUEBA")
    fila = _fila_bd(sesion_lucg, imp.id)
    assert (fila["estado"], fila["error"]) == ("FALLIDA", "PRUEBA")
    assert fila["terminado_en"] is not None


def _falla_en_llamada(monkeypatch: pytest.MonkeyPatch, numero: int, error: BaseException) -> list[int]:
    """registrar_evento real, salvo la llamada `numero` (1-based), que lanza `error`."""
    original = servicio.registrar_evento
    llamadas: list[int] = []

    def envoltura(*a: Any, **k: Any) -> Any:
        llamadas.append(1)
        if len(llamadas) == numero:
            raise error
        return original(*a, **k)

    monkeypatch.setattr(servicio, "registrar_evento", envoltura)
    return llamadas


@pytest.mark.parametrize(
    "error",
    [
        OperationalError("select 1", {}, Exception("conexión perdida")),
        DBAPIError("select 1", {}, Exception("conexión invalidada"), connection_invalidated=True),
    ],
)
def test_reanudar_tras_caida_de_la_base_no_duplica(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    storage_falso: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
    error: DBAPIError,
) -> None:
    imp = _crear(sesion_lucg, cuenta_imile, _libro_llegada(4)).importacion
    _falla_en_llamada(monkeypatch, 3, error)
    with pytest.raises(DBAPIError):
        servicio.procesar_importacion(sesion_lucg, imp.id)
    assert [f.fila for f in _filas(sesion_lucg, imp.id)] == [2, 3]  # ni la 4 (la que falló) ni la 5
    assert _fila_bd(sesion_lucg, imp.id)["estado"] == "PROCESANDO"

    monkeypatch.setattr(servicio, "registrar_evento", registrar_evento)
    out = servicio.procesar_importacion(sesion_lucg, imp.id)
    assert out.estado == "COMPLETADA"
    assert _conteos(out) == _esperado(creadas=4)
    assert [f.fila for f in _filas(sesion_lucg, imp.id)] == [2, 3, 4, 5]
    assert _totales(sesion_lucg, cuenta_imile) == (4, 4)


@pytest.mark.parametrize(
    "error",
    [
        RuntimeError("dato personal de la celda"),
        IntegrityError("insert", {}, Exception("dato personal de la celda")),
    ],
)
def test_inesperado_fila_en_error_y_sentry_sinvalores_fila(
    sesion_lucg: Session,
    cuenta_imile: uuid.UUID,
    storage_falso: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
) -> None:
    avisos: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(sentry_sdk, "capture_message", lambda m, **k: avisos.append((m, k)))
    monkeypatch.setattr(
        sentry_sdk, "capture_exception", lambda *_a, **_k: pytest.fail("capture_exception no se usa")
    )
    _falla_en_llamada(monkeypatch, 2, error)
    imp = _importar(sesion_lucg, cuenta_imile, _libro_llegada(3))
    assert imp.estado == "COMPLETADA_CON_ERRORES"
    assert _conteos(imp) == _esperado(creadas=2, errores=1)
    (fila,) = [f for f in _filas(sesion_lucg, imp.id) if f.resultado == "error"]
    assert (fila.fila, fila.motivo) == (3, "ERROR_INESPERADO")
    ((mensaje, kw),) = avisos
    assert type(error).__name__ in mensaje
    assert "dato personal" not in mensaje
    assert kw["level"] == "error"
    assert kw["tags"] == {"importacion_id": str(imp.id), "fila": "3"}


# --- concurrencia: una sola ejecución por importación ------------------------------------------------


def _intentar_bloqueo(engine: Engine, importacion_id: uuid.UUID) -> bool:
    """Toma y suelta el advisory lock de la importación desde otra conexión; True si estaba libre."""
    clave = {"k": f"importacion-imile:{importacion_id}"}
    with engine.connect() as con:
        libre = bool(
            con.execute(text("select pg_try_advisory_lock(hashtextextended(:k, 0))"), clave).scalar()
        )
        if libre:
            con.execute(text("select pg_advisory_unlock(hashtextextended(:k, 0))"), clave)
        return libre


def test_otra_ejecucion_con_el_bloqueo_no_procesa(
    sesion_lucg: Session, engine_lucg: Engine, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    imp = _crear(sesion_lucg, cuenta_imile, _libro_llegada(2)).importacion
    clave = {"k": f"importacion-imile:{imp.id}"}
    with engine_lucg.connect() as otra:
        otra.execute(text("select pg_advisory_lock(hashtextextended(:k, 0))"), clave)
        out = servicio.procesar_importacion(sesion_lucg, imp.id)
        assert out.estado == "PENDIENTE"
        assert _filas(sesion_lucg, imp.id) == []
        otra.execute(text("select pg_advisory_unlock(hashtextextended(:k, 0))"), clave)

    assert servicio.procesar_importacion(sesion_lucg, imp.id).estado == "COMPLETADA"
    assert _intentar_bloqueo(engine_lucg, imp.id)  # se soltó al terminar


def test_el_bloqueo_sobrevive_a_los_commits_por_fila(
    sesion_lucg: Session,
    engine_lucg: Engine,
    cuenta_imile: uuid.UUID,
    storage_falso: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imp = _crear(sesion_lucg, cuenta_imile, _libro_llegada(3)).importacion
    original = servicio.registrar_evento
    libre_durante: list[bool] = []

    def envoltura(*a: Any, **k: Any) -> Any:
        libre_durante.append(_intentar_bloqueo(engine_lucg, imp.id))
        return original(*a, **k)

    monkeypatch.setattr(servicio, "registrar_evento", envoltura)
    assert servicio.procesar_importacion(sesion_lucg, imp.id).estado == "COMPLETADA"
    assert libre_durante == [False, False, False]
    assert _intentar_bloqueo(engine_lucg, imp.id)


def test_el_bloqueo_se_suelta_si_el_proceso_falla(sesion_lucg: Session, engine_lucg: Engine) -> None:
    inexistente = uuid.uuid4()
    with pytest.raises(ImportacionNoEncontrada):
        servicio.procesar_importacion(sesion_lucg, inexistente)
    assert _intentar_bloqueo(engine_lucg, inexistente)


def test_fila_del_reporte_repetida_no_lanza(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    imp = _crear(sesion_lucg, cuenta_imile, _libro_llegada(1)).importacion
    ctx = servicio._Contexto(
        importacion_id=imp.id,
        cuenta_id=cuenta_imile,
        tipo=imp.tipo,
        origen=payloads.Origen(importacion_id=imp.id, sha256=imp.sha256),
        catalogos=normalizacion.Catalogos(municipios={}, receptores={}),
        bodega_principal=BODEGA_PRINCIPAL,
    )
    fijar_contexto(sesion_lucg, "lucg", None, ["sistema"])
    servicio._insertar_fila(sesion_lucg, ctx, 2, "error", motivo="PRIMERA")
    servicio._insertar_fila(sesion_lucg, ctx, 2, "creada")  # otra ejecución con la misma fila: no-op
    filas = _filas(sesion_lucg, imp.id)
    assert [(f.fila, f.resultado, f.motivo) for f in filas] == [(2, "error", "PRIMERA")]


def test_dos_peticiones_con_la_misma_clave_a_la_vez_no_dejan_huerfanas(
    cuenta_confirmada: uuid.UUID,
    engine_admin: Engine,
    storage_falso: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Las dos pasan la lectura de la clave antes de que ninguna la guarde (barrera en la subida)."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from app.core.db import SessionLocal

    barrera = Barrier(2, timeout=10)
    subir_real = storage.subir

    def subir(ruta: str, datos: bytes) -> None:
        barrera.wait()
        subir_real(ruta, datos)

    monkeypatch.setattr(storage, "subir", subir)
    datos = _libro_llegada(1)
    clave = f"k-{uuid.uuid4()}"

    def crear() -> uuid.UUID:
        with SessionLocal() as s:
            return _crear(s, cuenta_confirmada, datos, clave=clave, principal=COORDINADOR).importacion.id

    with ThreadPoolExecutor(2) as ex:
        ids = list(ex.map(lambda _: crear(), range(2)))

    assert ids[0] == ids[1]
    with engine_admin.connect() as con:
        sql = "select id from app.importaciones where cuenta_id = :c"
        assert [r[0] for r in con.execute(text(sql), {"c": cuenta_confirmada})] == [ids[0]]
