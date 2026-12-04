"""Servicio del conector IMILE: crear, procesar y consultar importaciones (R20, R21, R22; D-04..D-13)."""

import hashlib
import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.errors import ErrorDominio
from app.modules.conectores.imile import servicio
from app.modules.conectores.imile.columnas import MAX_BYTES
from app.modules.conectores.imile.errores import (
    ArchivoDemasiadoGrande,
    ArchivoNoReconocido,
    CuentaSinContrato,
    ImportacionNoEncontrada,
)
from app.modules.envios.plazos import BOGOTA
from tests.conectores.imile.conftest import fixture_bytes, hacer_libro
from tests.envios.conftest import crear_contrato, crear_cuenta, fijar_contexto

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
    futura = crear_cuenta(sesion_lucg)
    crear_contrato(sesion_lucg, futura, {"plazo_dias": 2}, vigente_desde=date.today() + timedelta(days=5))
    vencida = crear_cuenta(sesion_lucg)
    contrato = crear_contrato(sesion_lucg, vencida, {"plazo_dias": 2})
    sesion_lucg.execute(
        text("update app.contratos set vigente_hasta = :h where id = :id"),
        {"h": date.today() - timedelta(days=5), "id": contrato},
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


def test_crear_reenvio_de_importacion_terminada_no_encola(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    datos = fixture_bytes("llegada.xlsx")
    clave = f"k-{uuid.uuid4()}"
    primera = _crear(sesion_lucg, cuenta_imile, datos, clave=clave)
    servicio.marcar_fallida(sesion_lucg, primera.importacion.id, "PRUEBA")
    segunda = _crear(sesion_lucg, cuenta_imile, datos, clave=clave)
    assert segunda.importacion.id == primera.importacion.id
    assert segunda.importacion.estado == "FALLIDA"
    assert segunda.encolar is False


def test_crear_misma_clave_otro_archivo_422(
    sesion_lucg: Session, cuenta_imile: uuid.UUID, storage_falso: dict[str, bytes]
) -> None:
    clave = f"k-{uuid.uuid4()}"
    _crear(sesion_lucg, cuenta_imile, fixture_bytes("llegada.xlsx"), clave=clave)
    with pytest.raises(ErrorDominio) as e:
        _crear(sesion_lucg, cuenta_imile, fixture_bytes("entregas_dia.xlsx"), clave=clave)
    assert (e.value.codigo, e.value.status) == ("IDEMPOTENCY_KEY_REUTILIZADA", 422)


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
