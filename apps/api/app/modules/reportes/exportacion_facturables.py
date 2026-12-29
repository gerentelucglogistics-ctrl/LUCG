"""La lista de facturables en .xlsx (D-12, D-13, D-14 y D-16 de 4.2, UI-SPEC superficie 7).

Sale solo de la lista leída: no abre sesión ni recalcula, así que una confirmada dice siempre lo mismo.
No lleva ids internos, datos personales ni columnas de valor, tampoco vacías.
"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime
from io import BytesIO

from openpyxl import Workbook

from app.modules.envios.estados import NOMBRE_ESTADO
from app.modules.envios.plazos import BOGOTA
from app.modules.reportes.confirmacion import ListaLeida
from app.modules.reportes.contenido_facturables import (
    CodigoRevision,
    ContenidoConValores,
    ContenidoFacturables,
    FilaFacturable,
    FilaPorRevisar,
)
from app.modules.reportes.libro import Celda, Columna, agregar_hoja, hoja_datos

_MESES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)
_SIN_FACTURABLES = "Sin envíos facturables en este mes."
_DE_PERIODO_ANTERIOR = "De periodo anterior"

_GUIA = Columna("Guía LUCG", 18)
_REFERENCIA = Columna("Referencia", 20)
_FECHA_HECHO = Columna("Fecha del hecho (hora de Bogotá)", 32)
_MARCA = Columna("Marca", 20)
_MUNICIPIO = Columna("Municipio", 18)
_INTENTOS = Columna("Intentos", 10)
_BULTOS_ENTREGADOS = Columna("Bultos entregados", 18)

_FACTURABLES = (
    _GUIA,
    _REFERENCIA,
    _FECHA_HECHO,
    _MARCA,
    _MUNICIPIO,
    Columna("Bultos totales", 15),
    _BULTOS_ENTREGADOS,
    _INTENTOS,
)
_POR_MUNICIPIO = (_MUNICIPIO, Columna("Fecha", 12), Columna("Envíos", 9), _BULTOS_ENTREGADOS)
_POR_REVISAR = (
    _GUIA,
    _REFERENCIA,
    _FECHA_HECHO,
    Columna("Corregido el (hora de Bogotá)", 30),
    Columna("Motivo", 62),
)
_DEVUELTOS = (
    _GUIA,
    _REFERENCIA,
    Columna("Devuelto el (hora de Bogotá)", 30),
    _MARCA,
    Columna("Motivo de la devolución", 34),
    _INTENTOS,
    Columna("Bultos", 9),
    _MUNICIPIO,
)


def nombre_facturables(periodo: str, confirmada: bool) -> str:
    """La cuenta va dentro del libro, no en el nombre."""
    return f"facturables-{periodo}{'' if confirmada else '-borrador'}.xlsx"


def nombre_mes(periodo: str) -> str:
    """«2026-11» → «noviembre de 2026»."""
    anio, mes = periodo.split("-")
    return f"{_MESES[int(mes) - 1]} de {anio}"


def texto_motivo(fila: FilaPorRevisar) -> str:
    """Por qué un envío está en «Por revisar», con frases fijas."""
    if fila.motivo is CodigoRevision.HECHO_CORREGIDO:
        assert fila.estado_corregido is not None
        return f"Se corrigió: {NOMBRE_ESTADO[fila.estado_corregido]}"
    if fila.motivo is CodigoRevision.CORREGIDO_TRAS_CONFIRMAR:
        assert fila.periodo_listado is not None
        return f"Ya incluido en la lista de {nombre_mes(fila.periodo_listado)} y corregido después"
    if fila.motivo is CodigoRevision.FECHA_NO_CREIBLE:
        return "Su fecha no es correcta: muy antigua o posterior a su registro"
    if fila.motivo is CodigoRevision.YA_COBRADO_EN_OTRA_LISTA:
        assert fila.periodo_listado is not None
        return f"Ya se cobró su devolución en la lista de {nombre_mes(fila.periodo_listado)}"
    return "No se pudo leer su historia"


def _resumen(lista: ListaLeida, generado_en: datetime) -> list[tuple[str, Celda]]:
    c = lista.contenido
    confirmada = lista.estado == "CONFIRMADA"
    pares: list[tuple[str, Celda]] = [
        ("Cuenta", c.cuenta.nombre),
        ("Mes", nombre_mes(c.periodo)),
        ("Estado", "Confirmada" if confirmada else "Borrador: puede cambiar hasta que se confirme"),
        ("Hecho que se factura", NOMBRE_ESTADO[c.evento_facturable]),
        ("Envíos facturables", c.totales.envios),
        ("Bultos entregados", c.totales.bultos_entregados),
        (_DE_PERIODO_ANTERIOR, c.totales.de_periodo_anterior),
        ("Por revisar", c.totales.por_revisar),
        ("Devueltos", c.totales.devueltos),
    ]
    if confirmada:
        pares += [
            ("Confirmada el (hora de Bogotá)", lista.confirmada_en),
            ("Confirmada por", lista.confirmada_por_nombre),
            ("Huella", lista.huella),
        ]
    pares += [
        ("Generado (hora de Bogotá)", generado_en),
        ("Sin valores. Los envíos por revisar y los devueltos no suman.", None),
    ]
    return pares


def _marca(de_periodo_anterior: bool) -> str | None:
    return _DE_PERIODO_ANTERIOR if de_periodo_anterior else None


def _por_municipio_y_fecha(filas: Sequence[FilaFacturable]) -> list[list[Celda]]:
    """Se cuenta de las filas de «Facturables», así que suman lo mismo. Sin municipio, al final."""
    grupos: defaultdict[tuple[str, date], list[int]] = defaultdict(list)
    for f in filas:
        grupos[f.municipio, f.hecho_en.astimezone(BOGOTA).date()].append(f.bultos_entregados)
    return [
        [municipio, fecha, len(bultos), sum(bultos)]
        for (municipio, fecha), bultos in sorted(grupos.items(), key=lambda g: (not g[0][0], g[0]))
    ]


def _facturables(c: ContenidoFacturables | ContenidoConValores) -> list[list[Celda]]:
    return [
        [
            f.guia_lucg,
            f.referencia,
            f.hecho_en,
            _marca(f.de_periodo_anterior),
            f.municipio or None,
            f.bultos_totales,
            f.bultos_entregados,
            f.intentos,
        ]
        for f in c.facturables
    ]


def _devueltos(c: ContenidoFacturables | ContenidoConValores) -> list[list[Celda]]:
    return [
        [
            f.guia_lucg,
            f.referencia,
            f.hecho_en,
            _marca(f.de_periodo_anterior),
            f.motivo,
            f.intentos,
            f.bultos,
            f.municipio or None,
        ]
        for f in c.devueltos
    ]


def exportar_facturables(lista: ListaLeida, *, generado_en: datetime) -> bytes:
    """Hojas «Resumen», «Facturables», «Por municipio y fecha», «Por revisar» y «Devueltos»."""
    c = lista.contenido
    por_revisar: list[list[Celda]] = [
        [f.guia_lucg, f.referencia, f.hecho_en, f.corregido_en, texto_motivo(f)] for f in c.por_revisar
    ]
    libro = Workbook(write_only=True)
    hoja_datos(libro, "Resumen", _resumen(lista, generado_en))
    agregar_hoja(libro, "Facturables", _FACTURABLES, _facturables(c), _SIN_FACTURABLES)
    agregar_hoja(
        libro,
        "Por municipio y fecha",
        _POR_MUNICIPIO,
        _por_municipio_y_fecha(c.facturables),
        _SIN_FACTURABLES,
    )
    agregar_hoja(libro, "Por revisar", _POR_REVISAR, por_revisar, "Sin envíos por revisar.")
    agregar_hoja(libro, "Devueltos", _DEVUELTOS, _devueltos(c), "Sin envíos devueltos en este mes.")
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
