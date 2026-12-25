"""Contenidos cerrados, errores y configuración de reportes (fase 4.2, ADR-036). Pruebas sin base."""

import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any, get_args

import pytest
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.modules.recepcion.contenido import huella
from app.modules.reportes import errores
from app.modules.reportes.contenido import (
    NOMBRE_MOVIMIENTO,
    CodigoMovimiento,
    ContenidoDiario,
)
from app.modules.reportes.contenido_facturables import ContenidoFacturables

AHORA = datetime(2040, 3, 13, 12, tzinfo=UTC)
CUENTA = {"id": uuid.UUID(int=1), "nombre": "Cuenta de prueba"}


def _envio(n: int) -> dict[str, Any]:
    return {"envio_id": uuid.UUID(int=n), "guia_lucg": f"LUCG-{n:04d}", "referencia": None}


def _movimiento(n: int, horas: int) -> dict[str, Any]:
    hora = AHORA - timedelta(hours=horas)
    return {
        **_envio(n),
        "movimiento": CodigoMovimiento.ENTREGADO,
        "hecho_en": hora,
        "registrado_en": hora,
        "registrada_despues": False,
        "bultos": 1,
    }


def _pendiente(n: int, limite: datetime | None, vencido: bool) -> dict[str, Any]:
    return {
        **_envio(n),
        "estado": "RECIBIDO_BODEGA",
        "recibido_en": AHORA,
        "fecha_limite": limite,
        "vencido": vencido,
        "intentos": 0,
        "bultos": 1,
        "con_novedad": False,
    }


def _diario(**cambios: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "cuenta": CUENTA,
        "dia": date(2040, 3, 12),
        "emitido_en": AHORA,
        "datos_hasta": AHORA,
        "aviso_datos": None,
        "telefono": None,
        "totales": dict.fromkeys(
            ("recibidos", "entregados", "con_novedad", "devueltos", "pendientes", "vencidos"), 0
        ),
        "registrados_despues": 0,
        "correcciones": 0,
        "movimientos": [],
        "pendientes": [],
        "no_derivables": [],
    }
    return {**base, **cambios}


def _facturables(**cambios: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "cuenta": CUENTA,
        "periodo": "2040-03",
        "evento_facturable": "ENTREGADO",
        "totales": dict.fromkeys(
            (
                "envios",
                "bultos_totales",
                "bultos_entregados",
                "de_periodo_anterior",
                "por_revisar",
                "devueltos",
            ),
            0,
        ),
        "por_municipio": [],
        "facturables": [],
        "por_revisar": [],
        "devueltos": [],
    }
    return {**base, **cambios}


def _modelos(raiz: type[BaseModel]) -> Iterator[type[BaseModel]]:
    """El modelo y todos los que anidan sus campos."""

    def _anidados(anotacion: Any) -> Iterator[type[BaseModel]]:
        if isinstance(anotacion, type) and issubclass(anotacion, BaseModel):
            yield from _modelos(anotacion)
        for interno in get_args(anotacion):
            yield from _anidados(interno)

    yield raiz
    for campo in raiz.model_fields.values():
        yield from _anidados(campo.annotation)


PROHIBIDOS = (
    "destinatario",
    "receptor",
    "repartidor",
    "direccion",
    "coordenada",
    "observacion",
    "documento",
    "celular",
    "monto",
    "valor",
    "flete",
    "multa",
    "precio",
    "recaudo",
)


@pytest.mark.parametrize("raiz", [ContenidoDiario, ContenidoFacturables])
def test_sin_campos_de_datos_personales_ni_montos(raiz: type[BaseModel]) -> None:
    modelos = list(_modelos(raiz))
    assert len(modelos) > 4
    campos = [(m.__name__, c) for m in modelos for c in m.model_fields]
    assert [(m, c) for m, c in campos if any(p in c for p in PROHIBIDOS)] == []
    # El único teléfono es el de coordinación de LUCG y el único nombre, el de la cuenta.
    assert {m for m, c in campos if "telefono" in c} <= {"ContenidoDiario"}
    assert {m for m, c in campos if "nombre" in c} == {"CuentaReporte"}
    assert all(m.model_config["extra"] == "forbid" and m.model_config["frozen"] for m in modelos)


@pytest.mark.parametrize(
    "datos",
    [
        _diario(destinatario="x"),
        _diario(cuenta={**CUENTA, "direccion": "x"}),
        _diario(movimientos=[{**_movimiento(1, 1), "observacion": "x"}]),
    ],
)
def test_un_campo_desconocido_se_rechaza(datos: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="extra_forbidden"):
        ContenidoDiario.model_validate(datos)


def test_la_huella_del_diario_no_depende_del_orden_de_las_filas() -> None:
    movimientos = [_movimiento(1, 1), _movimiento(2, 3), _movimiento(3, 3)]
    pendientes = [
        _pendiente(4, None, False),
        _pendiente(5, AHORA + timedelta(days=1), False),
        _pendiente(6, AHORA - timedelta(days=1), True),
        _pendiente(7, AHORA, False),
    ]
    no_derivables = [{"envio_id": uuid.UUID(int=n), "guia_lucg": f"LUCG-{n:04d}"} for n in (9, 8)]
    uno = ContenidoDiario.model_validate(
        _diario(movimientos=movimientos, pendientes=pendientes, no_derivables=no_derivables)
    )
    otro = ContenidoDiario.model_validate(
        _diario(movimientos=movimientos[::-1], pendientes=pendientes[::-1], no_derivables=no_derivables[::-1])
    )
    assert huella(uno.model_dump(mode="json")) == huella(otro.model_dump(mode="json"))
    # Hora del hecho y guía; vencidos primero, fecha límite más próxima y sin plazo al final.
    assert [f.guia_lucg for f in uno.movimientos] == ["LUCG-0002", "LUCG-0003", "LUCG-0001"]
    assert [f.guia_lucg for f in uno.pendientes] == ["LUCG-0006", "LUCG-0007", "LUCG-0005", "LUCG-0004"]
    assert [f.guia_lucg for f in uno.no_derivables] == ["LUCG-0008", "LUCG-0009"]
    # Lo congelado en jsonb vuelve a dar el mismo contenido.
    assert ContenidoDiario.model_validate(uno.model_dump(mode="json")) == uno


def test_la_huella_de_facturables_no_depende_del_orden_de_las_filas() -> None:
    facturables = [
        {
            **_envio(n),
            "hecho_en": AHORA - timedelta(hours=horas),
            "de_periodo_anterior": False,
            "municipio": "",
            "bultos_totales": 1,
            "bultos_entregados": 1,
            "intentos": 1,
        }
        for n, horas in ((1, 1), (2, 5))
    ]
    municipios = [{"municipio": m, "envios": 1, "bultos_entregados": 1} for m in ("", "Turbo", "Apartadó")]
    por_revisar = [
        {
            **_envio(n),
            "hecho_en": hecho,
            "corregido_en": hecho,
            "motivo": "HISTORIA_NO_LEGIBLE",
            "evento_id": uuid.UUID(int=n),
        }
        for n, hecho in ((3, None), (4, AHORA))
    ]
    devueltos = [
        {
            **_envio(n),
            "hecho_en": AHORA - timedelta(hours=horas),
            "de_periodo_anterior": False,
            "motivo": None,
            "intentos": 3,
            "bultos": 1,
            "municipio": "",
        }
        for n, horas in ((5, 1), (6, 2))
    ]
    listas = {
        "facturables": facturables,
        "por_municipio": municipios,
        "por_revisar": por_revisar,
        "devueltos": devueltos,
    }
    uno = ContenidoFacturables.model_validate(_facturables(**listas))
    otro = ContenidoFacturables.model_validate(_facturables(**{k: v[::-1] for k, v in listas.items()}))
    assert huella(uno.model_dump(mode="json")) == huella(otro.model_dump(mode="json"))
    assert [f.guia_lucg for f in uno.facturables] == ["LUCG-0002", "LUCG-0001"]
    assert [f.municipio for f in uno.por_municipio] == ["Apartadó", "Turbo", ""]
    assert [f.guia_lucg for f in uno.por_revisar] == ["LUCG-0004", "LUCG-0003"]
    assert [f.guia_lucg for f in uno.devueltos] == ["LUCG-0006", "LUCG-0005"]


def test_los_doce_movimientos_tienen_nombre() -> None:
    assert len(CodigoMovimiento) == 12
    assert set(NOMBRE_MOVIMIENTO) == set(CodigoMovimiento)
    assert len(set(NOMBRE_MOVIMIENTO.values())) == 12


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(None, None), ("", None), ("   ", None), ("  +57 300 000 0000 ", "+57 300 000 0000")],
)
def test_telefono_de_coordinacion(
    monkeypatch: pytest.MonkeyPatch, valor: str | None, esperado: str | None
) -> None:
    if valor is None:
        monkeypatch.delenv("TELEFONO_COORDINACION", raising=False)
    else:
        monkeypatch.setenv("TELEFONO_COORDINACION", valor)
    ajustes = Settings(_env_file=None)  # type: ignore[call-arg]
    assert ajustes.telefono_de_coordinacion == esperado
    assert ajustes.storage_bucket_reportes == "reportes"


@pytest.mark.parametrize(
    ("error", "codigo", "status"),
    [
        (errores.ReporteNoEncontrado(), "REPORTE_NO_ENCONTRADO", 404),
        (errores.ReporteSinContenido(), "REPORTE_SIN_CONTENIDO", 409),
        (errores.ExcelEnProceso(), "EXCEL_EN_PROCESO", 409),
        (errores.DiaNoTerminado(), "DIA_NO_TERMINADO", 409),
        (errores.ListaCambio(), "LISTA_CAMBIO", 409),
        (errores.ListaSinFacturables(), "LISTA_SIN_FACTURABLES", 409),
        (errores.ListaBloqueada([("MES_NO_TERMINADO", 1)]), "LISTA_BLOQUEADA", 409),
        (errores.IntegridadReporte(), "INTEGRIDAD_REPORTE", 500),
    ],
)
def test_errores(error: errores.ErrorDominio, codigo: str, status: int) -> None:
    assert (error.codigo, error.status) == (codigo, status)


def test_lista_bloqueada_dice_los_bloqueos() -> None:
    error = errores.ListaBloqueada([("MES_NO_TERMINADO", 1), ("IMPORTACIONES_SIN_TERMINAR", 2)])
    assert error.extra == {
        "bloqueos": [
            {"codigo": "MES_NO_TERMINADO", "conteo": 1},
            {"codigo": "IMPORTACIONES_SIN_TERMINAR", "conteo": 2},
        ]
    }
