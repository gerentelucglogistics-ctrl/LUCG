"""Plantilla LUCG de relación de llegada (D-01) y códigos de bulto (D-05): lectura y validación puras.

Capa pura (sin base ni red). El .xlsx se abre con la misma apertura endurecida del conector IMILE
(contenedor zip con topes, defusedxml obligatoria, solo lectura y sin evaluar fórmulas); el .csv, con la
librería estándar (`utf-8-sig` por el BOM de Excel y separador `,` o `;`, el de Excel es-CO). Todo se lee
como texto o número nativo: una celda que empieza con `=`, `+`, `-` o `@` es texto literal y una fórmula de
xlsx nunca se evalúa.

La cabecera se reconoce por nombre normalizado (minúsculas, sin acentos, espacios internos como `_`), en
cualquier orden. Cada fila se valida aparte; un error de fila es `ErrorFila` con un código fijo y nunca el
valor recibido (docs/legal/datos-personales.md).

`validar_datos` (D-04) es la misma validación sin el contexto del archivo: la usa la captura rápida, así el
archivo y el formulario siguen las mismas reglas. Motivos: REFERENCIA_OBLIGATORIA, REFERENCIA_INVALIDA,
REFERENCIA_REPETIDA, CODIGO_EN_OTRA_FILA, CODIGO_RESERVADO (referencia o código de bulto con forma de
etiqueta LUCG, ADR-027), BULTOS_*, CODIGOS_*, CODIGO_BULTO_INVALIDO, {campo}_OBLIGATORIO/INVALIDO,
TELEFONO_INVALIDO, VALOR_INVALIDO, RECAUDO_INVALIDO, OBSERVACIONES_INVALIDAS, PESO_INVALIDO,
REMITENTE_OBLIGATORIO, REMITENTE_INVALIDO y TELEFONO_REMITENTE_INVALIDO.

`peso_kg` (D-10 de 5.1) es opcional: un archivo de la plantilla anterior, sin la columna, entra igual.
"""

import csv
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from io import BytesIO, StringIO
from typing import Any, Literal

from openpyxl import Workbook

from app.modules.conectores.imile.errores import ArchivoInvalido, ErrorFila
from app.modules.conectores.imile.lectura import FilaLeida, _libro, _vacia
from app.modules.conectores.imile.normalizacion import normalizar_texto
from app.modules.envios.esquemas import MAX_REFERENCIA
from app.modules.envios.pesos import MAX_PESO_KG, PesoInvalido, leer_peso
from app.modules.etiquetas.codigo import es_codigo_reservado

COLUMNAS: tuple[str, ...] = (
    "referencia",
    "bultos",
    "codigos_bulto",
    "destinatario",
    "telefono",
    "direccion",
    "municipio",
    "valor_declarado",
    "recaudo",
    "observaciones",
    "peso_kg",
)
OBLIGATORIAS: tuple[str, ...] = ("referencia", "bultos", "destinatario", "telefono", "direccion", "municipio")
MAX_FILAS = 5000
MAX_BULTOS = 99
MAX_DESTINATARIO = 200
MAX_DIRECCION = 300
MAX_OBSERVACIONES = 500
TELEFONO_DIGITOS = (7, 20)
SEPARADOR_CODIGOS = ";"

Formato = Literal["XLSX", "CSV"]

_SIN_CABECERA = "el archivo no tiene la cabecera de la plantilla de relación"
_NO_ES_CSV = "el archivo no es un CSV de texto válido"
# es-CO: punto de miles opcional y coma decimal («1.234,50», «1234,5», «1.234» = 1234). Sin signo: nunca < 0.
_DECIMAL_ES_CO = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?")
# Punto decimal sin miles («1234.50»); se prueba después, así «1.234» queda como miles.
_DECIMAL_PUNTO = re.compile(r"\d+\.\d+")
_MAX_LARGO_DECIMAL = 30
#: Tope de `envios.valor_declarado` y `envios.monto_recaudo`, numeric(14,2): por encima la base da 500.
_MAX_MONTO = Decimal("999999999999.99")
_ENTERO = re.compile(r"\d+")
_TELEFONO = re.compile(r"[0-9]+")
_SEPARADORES_TELEFONO = re.compile(r"[\s+\-().]")


@dataclass(frozen=True)
class FilaRelacion:
    """Una fila válida de la relación. `codigos_bulto` vacío = sin códigos propios (se generan, D-05)."""

    numero: int
    referencia: str
    bultos: int
    codigos_bulto: tuple[str, ...]
    destinatario: str
    telefono: str
    direccion: str
    municipio_texto: str
    valor_declarado: Decimal | None
    recaudo: Decimal | None
    observaciones: str | None
    #: Del envío completo, con todos sus bultos.
    peso_kg: Decimal | None


# --- lectura ------------------------------------------------------------------------------------------


def leer_filas(datos: bytes, formato: Formato) -> list[FilaLeida]:
    """Filas no vacías con su número (fila de Excel o línea del CSV; cabecera = 1) y valores por columna.

    `valores` trae todas las `COLUMNAS` (None si la columna falta). `ArchivoInvalido` (mensaje fijo) si el
    archivo no se puede leer, no tiene la cabecera de la plantilla o supera `MAX_FILAS`.
    """
    if formato == "XLSX":
        return _leer_xlsx(datos)
    return _leer_csv(datos)


def _leer_xlsx(datos: bytes) -> list[FilaLeida]:
    # `_libro` corre `validar_contenedor` (topes de tamaño y zip) antes de abrir y traduce errores de lectura.
    with _libro(datos) as wb:
        for ws in wb.worksheets:
            filas: Iterator[Sequence[Any]] = ws.iter_rows(values_only=True)
            indices = _indices(next(filas, ()))
            if indices is not None:
                return _recoger(enumerate(filas, start=2), indices)
    raise ArchivoInvalido(_SIN_CABECERA)


def _leer_csv(datos: bytes) -> list[FilaLeida]:
    try:
        texto = datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ArchivoInvalido(_NO_ES_CSV) from None
    if "\x00" in texto:
        raise ArchivoInvalido(_NO_ES_CSV)
    lector = csv.reader(StringIO(texto, newline=""), delimiter=_separador(texto.split("\n", 1)[0]))
    try:
        indices = _indices(next(lector, []))
        if indices is None:
            raise ArchivoInvalido(_SIN_CABECERA)
        return _recoger(_numeradas(lector), indices)
    except csv.Error:
        raise ArchivoInvalido(_NO_ES_CSV) from None


def _separador(cabecera: str) -> str:
    """`,` o `;` según la línea de cabecera (Excel es-CO guarda con `;`)."""
    try:
        return csv.Sniffer().sniff(cabecera, delimiters=",;").delimiter
    except csv.Error:
        return ";" if cabecera.count(";") > cabecera.count(",") else ","


def _numeradas(lector: Iterator[list[str]]) -> Iterator[tuple[int, list[str]]]:
    """Cada registro con la línea donde empieza (un campo entre comillas puede ocupar varias líneas)."""
    anterior = 1
    for fila in lector:
        yield anterior + 1, fila
        anterior = lector.line_num  # type: ignore[attr-defined]


def _nombre_columna(valor: Any) -> str:
    return "" if valor is None else normalizar_texto(str(valor)).replace(" ", "_")


def _indices(cabecera: Sequence[Any]) -> dict[str, int] | None:
    """Posición de cada columna conocida (la primera si se repite); None si falta alguna obligatoria."""
    indices: dict[str, int] = {}
    for i, valor in enumerate(cabecera):
        nombre = _nombre_columna(valor)
        if nombre in COLUMNAS:
            indices.setdefault(nombre, i)
    return indices if all(c in indices for c in OBLIGATORIAS) else None


def _recoger(filas: Iterable[tuple[int, Sequence[Any]]], indices: Mapping[str, int]) -> list[FilaLeida]:
    leidas: list[FilaLeida] = []
    for numero, fila in filas:
        if _vacia(tuple(fila)):
            continue
        if len(leidas) == MAX_FILAS:
            raise ArchivoInvalido(f"el archivo supera el máximo de {MAX_FILAS} filas")
        valores = {c: _celda(fila, indices.get(c)) for c in COLUMNAS}
        leidas.append(FilaLeida(numero, valores))
    return leidas


def _celda(fila: Sequence[Any], i: int | None) -> Any:
    return fila[i] if i is not None and i < len(fila) else None


# --- validación ---------------------------------------------------------------------------------------


@dataclass
class Vistos:
    """Lo ya leído en el archivo (D-02): referencias y códigos de bulto (propios o sintéticos) previos.

    Dentro de una relación cada valor identifica un solo envío o un solo bulto. Solo guarda los valores para
    comparar; ningún motivo de error los copia.
    """

    referencias: set[str] = field(default_factory=set)
    codigos: set[str] = field(default_factory=set)


def validar_fila(fila: FilaLeida, vistos: Vistos) -> FilaRelacion:
    """Valida una fila y agrega su referencia y sus códigos de bulto a `vistos`.

    Los códigos quedan vistos en cuanto pasan su validación, aunque la fila falle después (como la
    referencia): el resultado es determinista y reanudar la importación da los mismos motivos. Lanza
    `ErrorFila` con un código fijo (p. ej. `TELEFONO_INVALIDO`); nunca copia el valor recibido.
    """
    v = fila.valores
    referencia = validar_referencia_opcional(v.get("referencia"))
    if referencia is None:
        raise ErrorFila("REFERENCIA_OBLIGATORIA")
    if referencia in vistos.referencias:
        raise ErrorFila("REFERENCIA_REPETIDA")
    if referencia in vistos.codigos:
        raise ErrorFila("CODIGO_EN_OTRA_FILA")
    vistos.referencias.add(referencia)

    bultos, codigos = _validar_bultos(v, referencia)
    de_bultos = [c for c, _ in codigos_de_bultos(referencia, bultos, codigos)]
    # Un código puede repetir la referencia de su fila (el sintético de un bulto lo hace), nunca la de otra.
    if any(c in vistos.codigos or (c in vistos.referencias and c != referencia) for c in de_bultos):
        raise ErrorFila("CODIGO_EN_OTRA_FILA")
    vistos.codigos.update(de_bultos)

    return _validar_resto(v, numero=fila.numero, referencia=referencia, bultos=bultos, codigos=codigos)


def validar_datos(v: Mapping[str, Any], *, referencia: str, numero: int = 0) -> FilaRelacion:
    """Los datos de un envío con las mismas reglas y motivos que una fila, sin el contexto del archivo (D-04).

    `referencia` ya validada (`validar_referencia_opcional`) o sintética; `v` trae las columnas de la
    plantilla salvo `referencia`. Lanza `ErrorFila` con el mismo código fijo que daría la fila.
    """
    bultos, codigos = _validar_bultos(v, referencia)
    return _validar_resto(v, numero=numero, referencia=referencia, bultos=bultos, codigos=codigos)


def validar_referencia_opcional(valor: Any) -> str | None:
    """Referencia limpia o None si viene vacía; REFERENCIA_INVALIDA si es larga, CODIGO_RESERVADO si imita
    una etiqueta LUCG (ADR-027)."""
    referencia = _texto(valor)
    if referencia is None:
        return None
    if len(referencia) > MAX_REFERENCIA:
        raise ErrorFila("REFERENCIA_INVALIDA")
    if es_codigo_reservado(referencia):
        raise ErrorFila("CODIGO_RESERVADO")
    return referencia


def validar_remitente(nombre: Any, telefono: Any) -> dict[str, str]:
    """Nombre y teléfono del remitente con las reglas del destinatario.

    Motivos: REMITENTE_OBLIGATORIO, REMITENTE_INVALIDO y TELEFONO_REMITENTE_INVALIDO.
    """
    return {
        "nombre": _obligatorio(nombre, MAX_DESTINATARIO, "REMITENTE"),
        "telefono": _telefono(telefono, "TELEFONO_REMITENTE_INVALIDO"),
    }


def _validar_bultos(v: Mapping[str, Any], referencia: str) -> tuple[int, tuple[str, ...]]:
    """Cantidad y códigos propios; ningún código imita una etiqueta y los sintéticos caben (D-05)."""
    bultos = _bultos(v.get("bultos"))
    codigos = _codigos(v.get("codigos_bulto"), bultos)
    if any(es_codigo_reservado(c) for c in codigos):
        raise ErrorFila("CODIGO_RESERVADO")
    if not codigos and max(len(c) for c, _ in codigos_de_bultos(referencia, bultos, ())) > MAX_REFERENCIA:
        raise ErrorFila("REFERENCIA_INVALIDA")  # el código sintético `{referencia}#{i}` no cabría
    return bultos, codigos


def _validar_resto(
    v: Mapping[str, Any], *, numero: int, referencia: str, bultos: int, codigos: tuple[str, ...]
) -> FilaRelacion:
    return FilaRelacion(
        numero=numero,
        referencia=referencia,
        bultos=bultos,
        codigos_bulto=codigos,
        destinatario=_obligatorio(v.get("destinatario"), MAX_DESTINATARIO, "DESTINATARIO"),
        telefono=_telefono(v.get("telefono")),
        direccion=_obligatorio(v.get("direccion"), MAX_DIRECCION, "DIRECCION", femenino=True),
        municipio_texto=_obligatorio(v.get("municipio"), None, "MUNICIPIO"),
        valor_declarado=_decimal(v.get("valor_declarado"), "VALOR_INVALIDO"),
        recaudo=_decimal(v.get("recaudo"), "RECAUDO_INVALIDO"),
        observaciones=_opcional(v.get("observaciones"), MAX_OBSERVACIONES, "OBSERVACIONES_INVALIDAS"),
        peso_kg=_peso(v.get("peso_kg")),
    )


def codigos_de_bultos(referencia: str, n: int, codigos: Sequence[str]) -> list[tuple[str, bool]]:
    """Códigos de los `n` bultos con `codigo_propio` (D-05).

    Los de la cuenta se usan tal cual (True): nunca se reetiqueta. Sin códigos, sintéticos (False): la
    referencia si hay un bulto, `{referencia}#{i}` (i = 1..n) si hay varios.
    """
    if codigos:
        return [(c, True) for c in codigos]
    if n == 1:
        return [(referencia, False)]
    return [(f"{referencia}#{i}", False) for i in range(1, n + 1)]


def _texto(valor: Any) -> str | None:
    """Texto de la celda sin espacios en los extremos (números nativos sin «.0»); vacío → None."""
    if valor is None:
        return None
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    texto = str(valor).strip()
    return texto or None


def _obligatorio(valor: Any, maximo: int | None, campo: str, *, femenino: bool = False) -> str:
    texto = _texto(valor)
    if texto is None:
        raise ErrorFila(f"{campo}_{'OBLIGATORIA' if femenino else 'OBLIGATORIO'}")
    if maximo is not None and len(texto) > maximo:
        raise ErrorFila(f"{campo}_{'INVALIDA' if femenino else 'INVALIDO'}")
    return texto


def _opcional(valor: Any, maximo: int, codigo: str) -> str | None:
    texto = _texto(valor)
    if texto is not None and len(texto) > maximo:
        raise ErrorFila(codigo)
    return texto


def _bultos(valor: Any) -> int:
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        raise ErrorFila("BULTOS_OBLIGATORIO")
    if isinstance(valor, bool):
        raise ErrorFila("BULTOS_INVALIDO")
    if isinstance(valor, int):
        n = valor
    elif isinstance(valor, float) and valor.is_integer():  # NaN e infinito no lo son
        n = int(valor)
    elif isinstance(valor, Decimal) and valor.is_finite() and valor == valor.to_integral_value():
        n = int(valor)
    elif isinstance(valor, str) and _ENTERO.fullmatch(valor.strip()):
        n = int(valor.strip())
    else:
        raise ErrorFila("BULTOS_INVALIDO")
    if not 1 <= n <= MAX_BULTOS:
        raise ErrorFila("BULTOS_FUERA_DE_RANGO")
    return n


def _codigos(valor: Any, bultos: int) -> tuple[str, ...]:
    texto = _texto(valor)
    if texto is None:
        return ()
    codigos = tuple(c for c in (p.strip() for p in texto.split(SEPARADOR_CODIGOS)) if c)
    if not codigos:
        return ()
    if len(codigos) != bultos:
        raise ErrorFila("CODIGOS_NO_COINCIDEN")
    if len(set(codigos)) != len(codigos):
        raise ErrorFila("CODIGOS_REPETIDOS")
    if any(len(c) > MAX_REFERENCIA for c in codigos):
        raise ErrorFila("CODIGO_BULTO_INVALIDO")
    return codigos


def _telefono(valor: Any, codigo: str = "TELEFONO_INVALIDO") -> str:
    texto = _texto(valor)
    limpio = "" if texto is None else _SEPARADORES_TELEFONO.sub("", texto)
    minimo, maximo = TELEFONO_DIGITOS
    if not _TELEFONO.fullmatch(limpio) or not minimo <= len(limpio) <= maximo:
        raise ErrorFila(codigo)
    return limpio


def _decimal(valor: Any, codigo: str) -> Decimal | None:
    """Decimal de 0 a `_MAX_MONTO`: nativo de xlsx, o texto es-CO («1.234,50») o con punto («1234.50»)."""
    if valor is None:
        return None
    if isinstance(valor, bool):
        raise ErrorFila(codigo)
    if isinstance(valor, int | float | Decimal):
        # str(float) da el decimal corto que Excel muestra (1234.5, no 1234.4999…).
        numero = Decimal(str(valor)) if isinstance(valor, float) else Decimal(valor)
    else:
        texto = str(valor).strip()
        if not texto:
            return None
        if len(texto) > _MAX_LARGO_DECIMAL:
            raise ErrorFila(codigo)
        if _DECIMAL_ES_CO.fullmatch(texto):
            numero = Decimal(texto.replace(".", "").replace(",", "."))
        elif _DECIMAL_PUNTO.fullmatch(texto):
            numero = Decimal(texto)
        else:
            raise ErrorFila(codigo)
    # NaN e infinito no pasan (`is_finite` va primero: comparar un NaN lanza).
    if not numero.is_finite() or not 0 <= numero <= _MAX_MONTO:
        raise ErrorFila(codigo)
    return numero


def _peso(valor: Any) -> Decimal | None:
    try:
        return leer_peso(valor)
    except PesoInvalido as e:
        raise ErrorFila(e.codigo) from None


# --- plantilla descargable ----------------------------------------------------------------------------

_EJEMPLO = (
    "REF-0001",
    2,
    "CAJA-0001;CAJA-0002",
    "Destinatario de ejemplo",
    "3000000000",
    "Calle 1 # 2-3",
    "Apartadó",
    "150000",
    "0",
    "Borre esta fila de ejemplo",
    "4,5",
)
_INSTRUCCIONES = (
    ("columna", "obligatoria", "cómo llenarla"),
    (
        "referencia",
        "sí",
        f"Número de guía o pedido de la cuenta, único en el archivo (hasta {MAX_REFERENCIA}).",
    ),
    ("bultos", "sí", f"Cantidad de bultos del envío, de 1 a {MAX_BULTOS}."),
    (
        "codigos_bulto",
        "no",
        "Códigos impresos en cada bulto separados por «;», uno por bulto. Cada código es único en el archivo "
        "y no puede repetir la referencia de otra fila. Si se deja vacío, LUCG usa la referencia (un bulto) "
        "o referencia#1, referencia#2… (varios). Los códigos nunca se cambian.",
    ),
    ("destinatario", "sí", f"Nombre de quien recibe (hasta {MAX_DESTINATARIO} caracteres)."),
    ("telefono", "sí", "De 7 a 20 dígitos; se ignoran espacios, guiones, paréntesis y «+»."),
    ("direccion", "sí", f"Dirección de entrega (hasta {MAX_DIRECCION} caracteres)."),
    ("municipio", "sí", "Municipio de entrega."),
    (
        "valor_declarado",
        "no",
        "Pesos sin signo. Se acepta 1234,50 o 1.234,50 (coma decimal) y 1234.50 (punto decimal sin miles). "
        "Atención: 1.234 se lee como mil doscientos treinta y cuatro (punto de miles).",
    ),
    ("recaudo", "no", "Valor a cobrar al destinatario, con el mismo formato que valor_declarado."),
    ("observaciones", "no", f"Indicaciones para la entrega (hasta {MAX_OBSERVACIONES} caracteres)."),
    (
        "peso_kg",
        "no",
        f"Peso de todo el envío en kilos, con todos sus bultos: mayor que 0, hasta {MAX_PESO_KG} y con "
        "máximo tres decimales. Se acepta 4,5 o 4.5. Atención: 4.500 se rechaza, porque puede ser 4,5 o "
        "4500; escriba 4,5.",
    ),
)


def plantilla_xlsx() -> bytes:
    """Plantilla descargable: hoja `relacion` (cabecera `COLUMNAS` y una fila sintética) e instrucciones."""
    wb = Workbook()
    ws = wb.active
    ws.title = "relacion"
    ws.append(COLUMNAS)
    ws.append(_EJEMPLO)
    ayuda = wb.create_sheet("instrucciones")
    for fila in _INSTRUCCIONES:
        ayuda.append(fila)
    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()
