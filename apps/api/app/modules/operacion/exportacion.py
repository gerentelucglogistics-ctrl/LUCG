"""El Excel de indicadores (R53; D-10 y D-13 de 4.3, UI-SPEC superficie 4).

Sale solo de `IndicadoresOut`, así dice lo mismo que la pantalla. Un porcentaje va como fracción, junto a
sus dos números; sin divisor, la celda queda vacía. Sin total, posición ni datos personales del repartidor
más allá del nombre.
"""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Final

from app.modules.operacion.esquemas import FilaIndicadoresOut, IndicadoresOut, PorcentajeOut
from app.modules.reportes.libro import Celda, Columna, agregar_hoja, bytes_de, hoja_datos, nuevo_libro

#: Las fórmulas, con las palabras de la pantalla (UI-SPEC, «Cómo se calcula»). Si cambia una, cambia allá.
COMO_SE_CALCULA: Final[tuple[tuple[str, str], ...]] = (
    (
        "Recibidos",
        "Bultos que el repartidor recibió por escaneo. Cuentan en el día en que los recibió. "
        "Debajo, los envíos a los que pertenecen.",
    ),
    (
        "Entrega sobre recibidos",
        "Bultos entregados de los que el repartidor recibió por escaneo. Cuenta en el día en que los "
        "recibió. No incluye las entregas sin hoja de ruta.",
    ),
    (
        "Cumplimiento de plazo",
        "Bultos entregados a tiempo de los que tenían su fecha límite en estos días y ya se cumplió. "
        "Incluye las entregas sin hoja de ruta. No incluye envíos sin plazo. Un bulto que venció en "
        "bodega no se le cuenta a ningún repartidor; sí sale por municipio y por cuenta.",
    ),
    (
        "Tasa de novedades",
        "Bultos con al menos una novedad de los que el repartidor recibió. Cuenta en el día en que los "
        "recibió.",
    ),
    (
        "Novedades por origen",
        "Bultos con novedad según el origen de la causa, en el día en que se recibieron. Un bulto con "
        "novedades de dos orígenes cuenta en los dos, así que la suma puede pasar de los bultos con "
        "novedad.",
    ),
    (
        "Intentos",
        "Intentos de entrega, con y sin éxito, de los bultos recibidos en estos días. "
        "Se cuentan por bulto, no por envío.",
    ),
    (
        "Pendientes al cierre",
        "Bultos que al terminar el día en que se recibieron no estaban entregados ni de vuelta en bodega. "
        "No cuenta un día que todavía no ha terminado.",
    ),
    (
        "Entregados",
        "Todos los bultos entregados, con y sin hoja de ruta. Cuentan en el día de la entrega, por eso "
        "pueden no coincidir con «Entrega sobre recibidos».",
    ),
    (
        "Entregas sin hoja de ruta",
        "Entregas que llegaron en el archivo de IMILE sin recepción por escaneo. Ya están en "
        "«Entregados». No tienen divisor, por eso no entran en «Entrega sobre recibidos».",
    ),
    (
        "Transferencias y salidas repetidas",
        "Si se transfiere, cuenta para quien lo recibió. Si vuelve a bodega y sale otro día, es una "
        "recepción nueva.",
    ),
)
NOTA_FINAL: Final = (
    "Es información de la operación. No califica al repartidor ni cambia sus rutas o sus pagos."
)
_VACIA: Final = "Sin datos en este rango."


def _formato_porcentaje(fraccion: Celda) -> str:
    """Hasta un decimal y sin «,0», como en la pantalla."""
    assert isinstance(fraccion, Decimal)
    return "0%" if fraccion * 100 % 1 == 0 else "0.0%"


def _fraccion(p: PorcentajeOut) -> Decimal | None:
    return None if p.porcentaje is None else p.porcentaje / 100


def _porcentaje(titulo: str) -> Columna:
    return Columna(titulo, 20, _formato_porcentaje)


# Mismo orden que `_fila`.
_COLUMNAS: Final = (
    Columna("Recibidos", 12),
    Columna("Envíos recibidos", 17),
    Columna("Entregados de los recibidos", 27),
    _porcentaje("Entrega sobre recibidos (%)"),
    Columna("Entregados a tiempo", 20),
    Columna("Con fecha límite en el rango", 28),
    _porcentaje("Cumplimiento de plazo (%)"),
    Columna("Bultos con novedad", 20),
    _porcentaje("Tasa de novedades (%)"),
    Columna("Novedades: Destinatario", 24),
    Columna("Novedades: Remitente", 22),
    Columna("Novedades: LUCG", 18),
    Columna("Novedades: Externo", 20),
    Columna("Novedades: Otro", 18),
    Columna("Intentos", 10),
    Columna("Pendientes al cierre", 21),
    Columna("Entregados", 12),
    Columna("Entregas sin hoja de ruta", 26),
)


def _fila(f: FilaIndicadoresOut) -> list[Celda]:
    origen = f.novedades_por_origen
    return [
        f.nombre,
        f.recibidos,
        f.envios_recibidos,
        f.entrega_sobre_recibidos.numerador,
        _fraccion(f.entrega_sobre_recibidos),
        f.cumplimiento.numerador,
        f.cumplimiento.divisor,
        _fraccion(f.cumplimiento),
        f.tasa_novedades.numerador,
        _fraccion(f.tasa_novedades),
        origen.destinatario,
        origen.remitente,
        origen.lucg,
        origen.externo,
        origen.otro,
        f.intentos,
        f.pendientes_cierre,
        f.entregados,
        f.entregas_sin_hoja,
    ]


def _datos(datos: IndicadoresOut) -> list[tuple[str, Celda]]:
    cuenta = "Todas las cuentas" if datos.cuenta_id is None else datos.cuenta_nombre
    pares: list[tuple[str, Celda]] = [
        ("Desde", datos.desde),
        ("Hasta", datos.hasta),
        ("Cuenta", cuenta),
        ("Generado (hora de Bogotá)", datos.calculado_en),
    ]
    if datos.no_derivables:
        pares.append(("Envíos que no se pudieron leer y no están en las cifras", datos.no_derivables))
    return [*pares, *COMO_SE_CALCULA, (NOTA_FINAL, None)]


def nombre_archivo(desde: date, hasta: date) -> str:
    return f"indicadores-{desde.isoformat()}-a-{hasta.isoformat()}.xlsx"


def libro_indicadores(datos: IndicadoresOut) -> bytes:
    """Hojas «Por repartidor», «Por municipio», «Por cuenta» y «Cómo se calcula»."""
    tablas: tuple[tuple[str, Sequence[FilaIndicadoresOut]], ...] = (
        ("Repartidor", datos.por_repartidor),
        ("Municipio", datos.por_municipio),
        ("Cuenta", datos.por_cuenta),
    )
    libro = nuevo_libro()
    for nombre, filas in tablas:
        columnas = (Columna(nombre, 32), *_COLUMNAS)
        agregar_hoja(libro, f"Por {nombre.lower()}", columnas, map(_fila, filas), _VACIA)
    hoja_datos(libro, "Cómo se calcula", _datos(datos))
    return bytes_de(libro)
