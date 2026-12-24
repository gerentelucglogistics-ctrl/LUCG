"""Libro .xlsx del reporte de cierre de mes IMILE (fase 1.5; D-06, D-07, ADR-018).

- Sale SOLO del modelo ya leído (`ReporteCierreImileOut`): borrador al corte o JSON congelado con la huella
  verificada. Nunca consulta la base, así que un periodo cerrado nunca se recalcula (P-01.5-08).
- Hojas: `resumen`, `por_repartidor`, `por_municipio` y `vencimientos` (vencidos al corte, vencidos en
  devolución al corte y entregados tarde). Un mes congelado antes de 4.1 no tiene el grupo en devolución y
  sale sin su cifra ni sus filas (ADR-035 §10).
- Horas en America/Bogota y sin zona (Excel no admite zona; Pitfall 3 de 1.3). Sin fórmulas desde los datos:
  todo valor pasa por `celda_segura` (T-01.3-22, T-01.5-18). Sin valor de multa: «por confirmar: gerencia».
- Tope de filas de 1.3 (`MAX_FILAS_XLSX` → 422, T-01.5-20).
"""

from collections.abc import Sequence
from datetime import datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.worksheet._write_only import WriteOnlyWorksheet

from app.modules.conectores.imile.esquemas_cierre import FilaCorteImile, ReporteCierreImileOut
from app.modules.envios.errores import ExportacionDemasiadoGrande
from app.modules.envios.exportacion import (
    CABECERA,
    MAX_FILAS_XLSX,
    MIME_XLSX,
    Celda,
    _monto,
    celda_segura,
)
from app.modules.envios.exportacion import _hora as _hora_bogota

__all__ = ["CABECERA_VENCIMIENTOS", "MIME_XLSX", "libro_reporte", "nombre_archivo"]

# Las columnas de vencimientos de 1.3 que tiene el reporte al corte, con el tipo del cierre.
CABECERA_VENCIMIENTOS = (
    CABECERA[0],  # Guía IMILE
    CABECERA[1],  # Guía LUCG
    "Tipo (VENCIDO_AL_CORTE/VENCIDO_EN_DEVOLUCION_AL_CORTE/TARDE)",
    CABECERA[3],  # Llegada
    CABECERA[4],  # Fecha límite
    CABECERA[5],  # Entregado en
    CABECERA[7],  # Días de retraso
    CABECERA[8],  # Multa
    CABECERA[10],  # Municipio
)
CABECERA_POR_REPARTIDOR = ("Clase", "Repartidor", "DA", "Entregas")
CABECERA_POR_MUNICIPIO = ("Municipio", "Entregas")


def _hora(valor: datetime | None) -> datetime | None:
    """Hora de Bogotá sin zona y truncada al segundo: Excel redondea los microsegundos y el corte
    (23:59:59.999999) se vería como las 00:00 del mes siguiente."""
    local = _hora_bogota(valor)
    return None if local is None else local.replace(microsecond=0)


def nombre_archivo(periodo: str, estado: str) -> str:
    """Solo el periodo y el estado: nunca datos del usuario en la cabecera (T-01.5-19)."""
    return f"cierre-imile-{periodo}{'' if estado == 'CERRADO' else '-borrador'}.xlsx"


def _agregar(hoja: WriteOnlyWorksheet, valores: Sequence[Celda]) -> None:
    hoja.append([celda_segura(hoja, v) for v in valores])


def _fila_vencimiento(tipo: str, f: FilaCorteImile) -> list[Celda]:
    return [
        f.guia,
        f.guia_lucg,
        tipo,
        _hora(f.llegada),
        _hora(f.fecha_limite),
        _hora(f.entregado_en),
        f.retraso_dias,
        _monto(f.multa_estado, f.multa_monto),
        f.municipio_codigo,
    ]


def libro_reporte(r: ReporteCierreImileOut, *, generado_en: datetime) -> bytes:
    """Libro de cuatro hojas del reporte (modo `write_only`, una sola pasada)."""
    rep = r.reporte
    en_devolucion = rep.vencidos_en_devolucion or []
    filas = len(rep.vencidos) + len(en_devolucion) + len(rep.tarde) + len(rep.entregas.por_repartidor)
    if filas > MAX_FILAS_XLSX:
        raise ExportacionDemasiadoGrande()
    libro = Workbook(write_only=True)

    cifra_en_devolucion: list[tuple[str, Celda]] = (
        []
        if rep.vencidos_en_devolucion is None
        else [("vencidos en devolución al corte", len(en_devolucion))]
    )
    resumen = libro.create_sheet("resumen")
    for campo, valor in (
        ("periodo", r.periodo),
        ("cuenta_id", str(r.cuenta_id)),
        ("estado", r.estado),
        ("corte (hora de Bogotá)", _hora(r.corte)),
        ("huella", r.huella),
        ("congelado_en (hora de Bogotá)", _hora(r.congelado_en)),
        ("entregas del mes", rep.entregas.total),
        ("pendientes al corte", rep.pendientes_al_corte),
        ("vencidos al corte", len(rep.vencidos)),
        *cifra_en_devolucion,
        ("entregados tarde", len(rep.tarde)),
        ("multa estimada", _monto(rep.multa.estado, rep.multa.total)),
        ("tipo de multa", rep.multa.tipo),
        ("calculado al (hora de Bogotá)", _hora(rep.aviso.calculado_en)),
        ("última entrega importada (hora de Bogotá)", _hora(rep.aviso.ultima_entrega_importada)),
        ("generado_en (hora de Bogotá)", _hora(generado_en)),
    ):
        _agregar(resumen, [campo, valor])

    por_repartidor = libro.create_sheet("por_repartidor")
    _agregar(por_repartidor, CABECERA_POR_REPARTIDOR)
    for x in rep.entregas.por_repartidor:
        _agregar(por_repartidor, [x.clase, x.nombre, ", ".join(x.das), x.entregas])

    por_municipio = libro.create_sheet("por_municipio")
    _agregar(por_municipio, CABECERA_POR_MUNICIPIO)
    for m in rep.entregas.por_municipio:
        _agregar(por_municipio, [m.municipio_codigo, m.entregas])

    vencimientos = libro.create_sheet("vencimientos")
    _agregar(vencimientos, CABECERA_VENCIMIENTOS)
    for f in rep.vencidos:
        _agregar(vencimientos, _fila_vencimiento("VENCIDO_AL_CORTE", f))
    for f in en_devolucion:
        _agregar(vencimientos, _fila_vencimiento("VENCIDO_EN_DEVOLUCION_AL_CORTE", f))
    for f in rep.tarde:
        _agregar(vencimientos, _fila_vencimiento("TARDE", f))

    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
