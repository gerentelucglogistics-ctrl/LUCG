"""Vencidos en devolución en el reporte de cierre IMILE (D-16 de 4.1; ADR-018, ADR-035 §10).

El borrador trae el grupo aparte; un mes congelado antes de 4.1 no tiene el campo: se lee con null, su huella
sigue coincidiendo y su Excel no cambia. Cada prueba corre en el SAVEPOINT de `sesion_compartida`.
"""

import io
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.conectores.imile import cierre_mes, exportacion_cierre
from app.modules.conectores.imile.cierre_mes import calcular_reporte, cerrar_mes, huella_reporte
from app.modules.conectores.imile.esquemas_cierre import FilaCorteImile, ReporteCierreImileOut, ReporteImile
from app.modules.conectores.imile.exportacion_cierre import CABECERA_VENCIMIENTOS, libro_reporte
from app.modules.envios.errores import ExportacionDemasiadoGrande
from app.modules.envios.estados import EstadoOperativo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.liquidacion import router as router_liquidacion
from tests.conectores.imile.test_cierre_mes import _congelar_a_mano, reporte_minimo
from tests.envios.conftest import EventoSembrado, sembrar_envio
from tests.fabricas import PLAZO_IMILE, crear_contrato, crear_cuenta, crear_usuario

CIERRES = "/api/v1/cierres/imile"
CIFRA = "vencidos en devolución al corte"
LLEGO = datetime(2026, 11, 20, 9, 0, tzinfo=BOGOTA)
VENCE = datetime(2026, 11, 28, 23, 59, tzinfo=BOGOTA)  # 3 días iniciados al corte de noviembre
NOV_29 = datetime(2026, 11, 29, 10, 0, tzinfo=BOGOTA)
DIC_5 = datetime(2026, 12, 5, 10, 0, tzinfo=BOGOTA)
DIA_15 = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
_T = TipoEvento
_E = EstadoOperativo


@pytest.fixture
def sesion_lucg(sesion_compartida: Session) -> Session:
    return sesion_compartida


@pytest.fixture
def coordinador(sesion_lucg: Session) -> uuid.UUID:
    return crear_usuario(sesion_lucg, ["coordinador"])


@pytest.fixture
def cuenta(sesion_lucg: Session) -> uuid.UUID:
    """Cuenta con multa de 1000 por día y un envío de cada grupo: vencido, en devolución y tarde."""
    s = sesion_lucg
    cuenta = crear_cuenta(s, f"IMILE {uuid.uuid4().hex[:8]}")
    reglas = {**PLAZO_IMILE, "multa": {"tipo": "FIJO_POR_DIA", "valor": 1000}}
    crear_contrato(s, cuenta, reglas, vigente_desde=date(2026, 11, 1))
    lote = EventoSembrado(_T.LOTE_DEVOLUCION, NOV_29, 0)
    entrega = EventoSembrado(_T.IMILE_ENTREGA, NOV_29)
    for eventos, estado in (
        ([], _E.RECIBIDO_BODEGA),
        ([lote], _E.EN_DEVOLUCION),
        ([entrega], _E.ENTREGADO),
    ):
        llegada = EventoSembrado(_T.IMILE_LLEGADA, LLEGO)
        sembrar_envio(s, cuenta, [llegada, *eventos], estado=estado, fecha_limite=VENCE)
    return cuenta


def _libro(contenido: bytes) -> tuple[dict[str, Any], list[tuple[Any, ...]]]:
    """(hoja resumen como dict, filas de la hoja vencimientos con su cabecera)."""
    libro = load_workbook(io.BytesIO(contenido))
    resumen = {f[0]: f[1] for f in libro["resumen"].iter_rows(values_only=True)}
    return resumen, list(libro["vencimientos"].iter_rows(values_only=True))


def _salida(reporte: ReporteImile) -> ReporteCierreImileOut:
    return ReporteCierreImileOut(
        periodo=reporte.periodo,
        cuenta_id=uuid.uuid4(),
        estado="BORRADOR",
        mes_terminado=True,
        corte=reporte.corte,
        huella=None,
        congelado_en=None,
        cerrado_por=None,
        reporte=reporte,
    )


def test_borrador_separa_el_grupo_y_la_multa_suma_los_tres(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    r = calcular_reporte(sesion_lucg, cuenta, "2026-11", ahora=DIA_15)
    assert r.vencidos_en_devolucion is not None
    grupos = (r.vencidos, r.vencidos_en_devolucion, r.tarde)
    assert [[f.multa_monto for f in g] for g in grupos] == [
        [Decimal("3000.00")],
        [Decimal("3000.00")],
        [Decimal("1000.00")],
    ]
    assert r.multa.total == Decimal("7000.00")
    assert r.pendientes_al_corte == 2


def test_borrador_sin_devoluciones_trae_lista_vacia(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    r = calcular_reporte(sesion_lucg, cuenta, "2026-11", ahora=DIA_15)
    assert r.vencidos_en_devolucion == []


def test_confirmar_el_recibo_no_cambia_la_huella_del_mes_anterior(sesion_lucg: Session) -> None:
    """T-4.1-14: el borrador de noviembre no cambia si en diciembre se recibe lo que iba en devolución."""
    s = sesion_lucg
    recibo = EventoSembrado(_T.DEVUELTO, DIC_5, 0, payload={"fecha_recibo": "2026-12-05"})
    reportes = []
    for extra, estado in (([], _E.EN_DEVOLUCION), ([recibo], _E.DEVUELTO_REMITENTE)):
        cuenta = crear_cuenta(s)
        eventos = [EventoSembrado(_T.IMILE_LLEGADA, LLEGO), EventoSembrado(_T.LOTE_DEVOLUCION, NOV_29, 0)]
        sembrar_envio(s, cuenta, [*eventos, *extra], estado=estado, fecha_limite=VENCE)
        r = calcular_reporte(s, cuenta, "2026-11", ahora=DIA_15)
        (fila,) = r.vencidos_en_devolucion or []
        # La guía LUCG es lo único propio de cada envío sembrado.
        filas = [fila.model_copy(update={"guia_lucg": "LUCG"})]
        reportes.append(r.model_copy(update={"vencidos_en_devolucion": filas}))
    assert huella_reporte(reportes[0]) == huella_reporte(reportes[1])


def test_cierre_congela_el_grupo(
    sesion_lucg: Session,
    cuenta: uuid.UUID,
    coordinador: uuid.UUID,
    cierre_sin_bloqueos: Callable[[Session], None],
) -> None:
    s = sesion_lucg
    s.execute(
        text(
            "insert into app.periodos_liquidacion (periodo, estado, totales, huella, cerrado_en)"
            " values ('2026-10', 'CERRADO', '{}'::jsonb, 'prueba', now()) on conflict (periodo) do nothing"
        )
    )
    cierre_sin_bloqueos(s)
    borrador = calcular_reporte(s, cuenta, "2026-11", ahora=DIA_15)
    cerrado = cerrar_mes(s, "2026-11", actor_id=coordinador, ahora=DIA_15)
    (mio,) = [x for x in cerrado.reportes if x.cuenta_id == cuenta]
    assert mio.huella == huella_reporte(borrador)
    leido = cierre_mes.obtener_reporte(s, "2026-11", cuenta, ahora=DIA_15)
    assert leido.estado == "CERRADO" and leido.reporte == borrador


def test_mes_congelado_antes_de_41_se_lee_igual_y_su_huella_coincide(
    api_lectura: TestClient,
    emitir_token: Callable[..., str],
    sesion_lucg: Session,
    coordinador: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T-4.1-15: el JSON guardado no tiene el campo; se lee con null y ni la huella ni el Excel cambian."""
    s = sesion_lucg
    monkeypatch.setattr(router_liquidacion, "hora_actual", lambda: DIA_15)
    cuenta = crear_cuenta(s, f"IMILE {uuid.uuid4().hex[:8]}")
    antiguo = reporte_minimo("2026-09").model_dump(mode="json")
    del antiguo["vencidos_en_devolucion"]
    huella = cierre_mes._huella(antiguo)
    _congelar_a_mano(s, cuenta, "2026-09", antiguo, huella, huella)

    h = {"Authorization": f"Bearer {emitir_token(sub=str(coordinador))}"}
    r = api_lectura.get(f"{CIERRES}/2026-09?cuenta_id={cuenta}", headers=h)
    assert r.status_code == 200, r.text  # con la huella rota sería INTEGRIDAD_REPORTE
    cuerpo = r.json()
    assert (cuerpo["estado"], cuerpo["huella"]) == ("CERRADO", huella)
    assert cuerpo["reporte"] == {**antiguo, "vencidos_en_devolucion": None}

    libro = api_lectura.get(f"{CIERRES}/2026-09/reporte.xlsx?cuenta_id={cuenta}", headers=h)
    resumen, filas = _libro(libro.content)
    assert CIFRA not in resumen and resumen["vencidos al corte"] == 0
    assert filas == [CABECERA_VENCIMIENTOS]


def test_excel_con_el_grupo(sesion_lucg: Session, cuenta: uuid.UUID) -> None:
    r = calcular_reporte(sesion_lucg, cuenta, "2026-11", ahora=DIA_15)
    resumen, filas = _libro(libro_reporte(_salida(r), generado_en=DIA_15))
    assert (resumen["vencidos al corte"], resumen[CIFRA], resumen["entregados tarde"]) == (1, 1, 1)
    assert filas[0][2] == "Tipo (VENCIDO_AL_CORTE/VENCIDO_EN_DEVOLUCION_AL_CORTE/TARDE)"
    assert [f[2] for f in filas[1:]] == ["VENCIDO_AL_CORTE", "VENCIDO_EN_DEVOLUCION_AL_CORTE", "TARDE"]


def test_excel_con_el_grupo_vacio_muestra_la_cifra_en_cero() -> None:
    r = reporte_minimo("2026-11").model_copy(update={"vencidos_en_devolucion": []})
    resumen, filas = _libro(libro_reporte(_salida(r), generado_en=DIA_15))
    assert resumen[CIFRA] == 0 and len(filas) == 1


def test_tope_de_filas_cuenta_el_grupo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(exportacion_cierre, "MAX_FILAS_XLSX", 1)
    fila = FilaCorteImile(
        guia=None,
        guia_lucg="LUCG000000001",
        municipio_codigo=None,
        llegada=LLEGO,
        fecha_limite=VENCE,
        entregado_en=None,
        retraso_dias=3,
        multa_estado="POR_CONFIRMAR",
        multa_monto=None,
    )
    r = reporte_minimo("2026-11").model_copy(update={"vencidos_en_devolucion": [fila] * 2})
    with pytest.raises(ExportacionDemasiadoGrande):
        libro_reporte(_salida(r), generado_en=DIA_15)
