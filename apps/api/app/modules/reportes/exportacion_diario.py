"""El reporte diario en .xlsx (D-02, D-03, D-04 y D-09 de 4.2, UI-SPEC superficie 2).

Sale solo del contenido congelado: no abre sesión ni lee configuración, así que sus cifras son las del correo
y la consola. No lleva ids internos, montos ni los envíos no derivables, que se informan en la consola.
"""

from collections.abc import Mapping
from datetime import date
from io import BytesIO
from typing import Any

from openpyxl import Workbook

from app.modules.envios.estados import NOMBRE_ESTADO
from app.modules.envios.plazos import BOGOTA
from app.modules.reportes.contenido import NOMBRE_MOVIMIENTO, CodigoMovimiento, ContenidoDiario
from app.modules.reportes.libro import Celda, Columna, agregar_hoja, hoja_datos

#: Campo de `TotalesDiario` y su nombre, el mismo en el correo y en el Excel.
NOMBRE_TOTAL: tuple[tuple[str, str], ...] = (
    ("recibidos", "Recibidos en el día"),
    ("entregados", "Entregados en el día"),
    ("con_novedad", "Con novedad en el día"),
    ("devueltos", "Devueltos en el día"),
    ("pendientes", "Pendientes al cierre del día"),
)

_GUIA = Columna("Guía LUCG", 18)
_REFERENCIA = Columna("Referencia", 20)
_FECHA_ACORDADA = Columna("Fecha acordada", 16)
_BULTOS = Columna("Bultos", 9)
_MUNICIPIO = Columna("Municipio", 18)
_TELEFONO = Columna("Teléfono de LUCG", 20)

_MOVIMIENTOS = (
    _GUIA,
    _REFERENCIA,
    Columna("Movimiento", 36),
    Columna("Fecha del hecho (hora de Bogotá)", 32),
    Columna("Marca", 20),
    Columna("Registrado el (hora de Bogotá)", 30),
    _BULTOS,
    Columna("Causa", 34),
    Columna("Intento", 9),
    _FECHA_ACORDADA,
    _MUNICIPIO,
)
_PENDIENTES = (
    _GUIA,
    _REFERENCIA,
    Columna("Estado", 36),
    Columna("Recibido (hora de Bogotá)", 26),
    Columna("Fecha límite (hora de Bogotá)", 30),
    Columna("Vencido", 10),
    Columna("Días de retraso", 16),
    Columna("Última causa", 34),
    Columna("Intentos", 10),
    _FECHA_ACORDADA,
    _BULTOS,
    _MUNICIPIO,
)


def nombre_diario(dia: date) -> str:
    return f"reporte-diario-{dia.isoformat()}.xlsx"


def texto_aviso_datos(contenido: ContenidoDiario) -> str | None:
    """El aviso de que faltan datos (D-08), con las palabras del correo; None si no hay aviso."""
    if contenido.aviso_datos is None:
        return None
    ultimo = contenido.aviso_datos.ultimo_archivo_en
    if ultimo is None:
        return "Atención: aún no se ha cargado ningún archivo de entregas de IMILE."
    cargado = ultimo.astimezone(BOGOTA).strftime("%d/%m/%Y %H:%M")
    return (
        f"Atención: el último archivo de entregas de IMILE se cargó el {cargado}. "
        "Las entregas que falten saldrán en el siguiente reporte, con su fecha real."
    )


def _movimientos(c: ContenidoDiario) -> list[list[Celda]]:
    filas: list[list[Celda]] = []
    for f in c.movimientos:
        fila: list[Celda] = [
            f.guia_lucg,
            f.referencia,
            NOMBRE_MOVIMIENTO[f.movimiento],
            f.hecho_en,
            "Registrada después" if f.registrada_despues else None,
            f.registrado_en if f.registrada_despues else None,
            f.bultos,
            f.causa,
            f.intento,
            f.fecha_acordada,
            f.municipio,
        ]
        if c.telefono is not None:
            fila.append(c.telefono if f.movimiento is CodigoMovimiento.NOVEDAD else None)
        filas.append(fila)
    return filas


def _pendientes(c: ContenidoDiario) -> list[list[Celda]]:
    filas: list[list[Celda]] = []
    for f in c.pendientes:
        fila: list[Celda] = [
            f.guia_lucg,
            f.referencia,
            NOMBRE_ESTADO[f.estado],
            f.recibido_en,
            f.fecha_limite or "Sin plazo",
            "Sí" if f.vencido else "No",
            f.dias_retraso,
            f.ultima_causa,
            f.intentos,
            f.fecha_acordada,
            f.bultos,
            f.municipio,
        ]
        if c.telefono is not None:
            fila.append(c.telefono if f.con_novedad else None)
        filas.append(fila)
    return filas


def _reporte(c: ContenidoDiario) -> list[tuple[str, Celda]]:
    pares: list[tuple[str, Celda]] = [
        ("Cuenta", c.cuenta.nombre),
        ("Día cubierto", c.dia),
        ("Datos registrados hasta (hora de Bogotá)", c.datos_hasta),
    ]
    if (aviso := texto_aviso_datos(c)) is not None:
        pares.append(("Aviso de datos", aviso))
    pares += [(nombre, getattr(c.totales, campo)) for campo, nombre in NOMBRE_TOTAL]
    pares += [
        ("Vencidos", c.totales.vencidos),
        ("Movimientos registrados después", c.registrados_despues),
        ("Correcciones", c.correcciones),
    ]
    if c.telefono is not None:
        pares.append((_TELEFONO.titulo, c.telefono))
    pares += [
        ("Generado (hora de Bogotá)", c.emitido_en),
        ("Los totales cuentan envíos, no bultos.", None),
    ]
    return pares


def exportar_diario(contenido: Mapping[str, Any]) -> bytes:
    """Hojas «Movimientos», «Pendientes» y «Reporte». Con teléfono, las dos primeras ganan su columna.

    Los bytes cambian en cada llamada (openpyxl fecha el archivo): quien reenvía guarda el primero.
    """
    c = ContenidoDiario.model_validate(contenido)
    extra = (_TELEFONO,) if c.telefono is not None else ()
    libro = Workbook(write_only=True)
    agregar_hoja(libro, "Movimientos", _MOVIMIENTOS + extra, _movimientos(c), "Sin movimientos en este día.")
    agregar_hoja(libro, "Pendientes", _PENDIENTES + extra, _pendientes(c), "Sin envíos pendientes.")
    hoja_datos(libro, "Reporte", _reporte(c))
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
