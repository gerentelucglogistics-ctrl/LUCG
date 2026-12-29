"""La lista de facturables en .xlsx (D-12 a D-14 de 4.2; D-15 de 5.1, UI-SPEC superficie 8).

Sale solo de la lista leída: no abre sesión ni recalcula, así que una confirmada dice siempre lo mismo.
No lleva ids internos ni datos personales. Los valores salen del contenido y son números. Una lista de la
versión 1 da el mismo libro de siempre, sin columnas de valor, tampoco vacías.
"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook

from app.modules.envios.estados import NOMBRE_ESTADO
from app.modules.envios.plazos import BOGOTA
from app.modules.reportes.confirmacion import ListaLeida
from app.modules.reportes.contenido_facturables import (
    AvisoFacturable,
    CodigoRevision,
    ContenidoConValores,
    DevueltoConValor,
    FacturableConValor,
    FilaDevuelto,
    FilaFacturable,
    FilaPorRevisar,
    sumar_valores,
)
from app.modules.reportes.libro import PESOS, Celda, Columna, Par, agregar_hoja, hoja_datos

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

# Lo que la versión 2 agrega al final de cada hoja.
_VALORES = (
    Columna("Peso (kg)", 11),
    Columna("Kilos adicionales", 17),
    Columna("Bultos adicionales", 18),
    Columna("Precio base", 14, PESOS),
    Columna("Valor por kilos", 16, PESOS),
    Columna("Valor por bultos", 16, PESOS),
    Columna("Valor", 14, PESOS),
    Columna("Aviso", 12),
)
_VALOR_ENTREGAS = Columna("Valor de entregas", 18, PESOS)
_VALOR_DEVOLUCION = Columna("Valor de la devolución", 23, PESOS)
_AVISOS: dict[AvisoFacturable, str] = {"SIN_TARIFA": "Sin tarifa", "SIN_PESO": "Sin peso"}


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


def _resumen(lista: ListaLeida, generado_en: datetime) -> list[Par]:
    c = lista.contenido
    confirmada = lista.estado == "CONFIRMADA"
    pares: list[Par] = [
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
    nota = "Sin valores. Los envíos por revisar y los devueltos no suman."
    if isinstance(c, ContenidoConValores):
        nota = "Valores en pesos, antes de impuestos. No es una factura. Los envíos por revisar no suman."
        pares += [
            ("Total antes de impuestos", c.totales.total, PESOS),
            ("Total de entregas", c.totales.total_entregas, PESOS),
            ("Total de devoluciones", c.totales.total_devoluciones, PESOS),
            ("Envíos sin tarifa", c.totales.sin_tarifa),
            ("Envíos sin peso", c.totales.sin_peso),
        ]
    if confirmada:
        pares += [
            ("Confirmada el (hora de Bogotá)", lista.confirmada_en),
            ("Confirmada por", lista.confirmada_por_nombre),
            ("Huella", lista.huella),
        ]
    pares += [("Generado (hora de Bogotá)", generado_en), (nota, None)]
    return pares


def _marca(de_periodo_anterior: bool) -> str | None:
    return _DE_PERIODO_ANTERIOR if de_periodo_anterior else None


def _por_municipio_y_fecha(filas: Sequence[FilaFacturable]) -> list[list[Celda]]:
    """Se cuenta de las filas de «Facturables», así que suman lo mismo. Sin municipio, al final."""
    grupos: defaultdict[tuple[str, date], list[FilaFacturable]] = defaultdict(list)
    for f in filas:
        grupos[f.municipio, f.hecho_en.astimezone(BOGOTA).date()].append(f)
    return [
        [municipio, fecha, len(grupo), sum(f.bultos_entregados for f in grupo), *_valor_entregas(grupo)]
        for (municipio, fecha), grupo in sorted(grupos.items(), key=lambda g: (not g[0][0], g[0]))
    ]


def _valor_entregas(grupo: Sequence[FilaFacturable]) -> list[Celda]:
    """La columna de la versión 2; vacía en la 1."""
    con_valor = [f.valor for f in grupo if isinstance(f, FacturableConValor)]
    return [sumar_valores(con_valor)] if con_valor else []


def _facturable(f: FilaFacturable) -> list[Celda]:
    fila: list[Celda] = [
        f.guia_lucg,
        f.referencia,
        f.hecho_en,
        _marca(f.de_periodo_anterior),
        f.municipio or None,
        f.bultos_totales,
        f.bultos_entregados,
        f.intentos,
    ]
    if isinstance(f, FacturableConValor):
        fila += [
            None if f.peso_kg is None else Decimal(f.peso_kg),
            f.kilos_adicionales,
            f.bultos_adicionales,
            f.base,
            f.valor_kilos,
            f.valor_bultos,
            f.valor,
            None if f.aviso is None else _AVISOS[f.aviso],
        ]
    return fila


def _devuelto(f: FilaDevuelto) -> list[Celda]:
    fila: list[Celda] = [
        f.guia_lucg,
        f.referencia,
        f.hecho_en,
        _marca(f.de_periodo_anterior),
        f.motivo,
        f.intentos,
        f.bultos,
        f.municipio or None,
    ]
    return [*fila, f.valor] if isinstance(f, DevueltoConValor) else fila


def exportar_facturables(lista: ListaLeida, *, generado_en: datetime) -> bytes:
    """Hojas «Resumen», «Facturables», «Por municipio y fecha», «Por revisar» y «Devueltos»."""
    c = lista.contenido
    facturables: tuple[Columna, ...] = _FACTURABLES
    por_municipio: tuple[Columna, ...] = _POR_MUNICIPIO
    devueltos: tuple[Columna, ...] = _DEVUELTOS
    if isinstance(c, ContenidoConValores):
        facturables += _VALORES
        por_municipio += (_VALOR_ENTREGAS,)
        devueltos += (_VALOR_DEVOLUCION,)
    por_revisar: list[list[Celda]] = [
        [f.guia_lucg, f.referencia, f.hecho_en, f.corregido_en, texto_motivo(f)] for f in c.por_revisar
    ]
    libro = Workbook(write_only=True)
    hoja_datos(libro, "Resumen", _resumen(lista, generado_en))
    agregar_hoja(libro, "Facturables", facturables, [_facturable(f) for f in c.facturables], _SIN_FACTURABLES)
    agregar_hoja(
        libro,
        "Por municipio y fecha",
        por_municipio,
        _por_municipio_y_fecha(c.facturables),
        _SIN_FACTURABLES,
    )
    agregar_hoja(libro, "Por revisar", _POR_REVISAR, por_revisar, "Sin envíos por revisar.")
    agregar_hoja(
        libro,
        "Devueltos",
        devueltos,
        [_devuelto(f) for f in c.devueltos],
        "Sin envíos devueltos en este mes.",
    )
    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()
