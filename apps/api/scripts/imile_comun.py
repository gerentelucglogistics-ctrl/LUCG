"""Funciones comunes de las herramientas locales de IMILE (anonimizador y cruce de DA).

Son herramientas locales: nunca corren en CI con datos reales y esta biblioteca nunca
imprime valores de celdas. Solo usa la biblioteca estándar y openpyxl.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import subprocess
import sys
import unicodedata
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

CREADOR = "lucg-anonimizar-imile"
SIN_COORDENADAS = "0.00000,0.00000"
CENTINELAS = {"", SIN_COORDENADAS}
CABECERAS_LLEGADA = {"Waybill Number", "Scan Type"}
CABECERAS_ENTREGAS = {"Waybill No.", "Delivered time"}


def normalizar(texto: str) -> str:
    """Regla 5 de la skill imile-conector: sin acentos, espacios simples, minúsculas."""
    sin_acentos = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sin_acentos).strip().lower()


def _flujo(clave: bytes, semilla: str, cantidad: int) -> bytes:
    """Bytes pseudoaleatorios deterministas (HMAC-SHA256 en modo contador)."""
    salida = b""
    i = 0
    while len(salida) < cantidad:
        salida += hmac.new(clave, f"{semilla}#{i}".encode(), hashlib.sha256).digest()
        i += 1
    return salida[:cantidad]


def entero_derivado(clave: bytes, semilla: str) -> int:
    """Entero no negativo determinista de 64 bits derivado del HMAC."""
    return int.from_bytes(_flujo(clave, semilla, 8), "big")


def seudonimo_digitos(clave: bytes, espacio: str, valor: str) -> str:
    """Mismo valor + misma clave → mismo resultado; conserva longitud, letras y separadores.

    Un valor de exactamente 10 dígitos nunca produce un resultado que empiece por 3, para
    que ningún seudónimo parezca un celular colombiano.
    """
    flujo = _flujo(clave, f"{espacio}:{valor}", len(valor) + 1)
    salida: list[str] = []
    for i, ch in enumerate(valor):
        salida.append(str(flujo[i] % 10) if ch.isdigit() else ch)
    if len(valor) == 10 and valor.isdigit() and salida[0] == "3":
        salida[0] = str(4 + flujo[-1] % 6)
    return "".join(salida)


def seudonimo_uuid(clave: bytes, valor: str) -> str:
    """UUID derivado del HMAC, con el mismo formato (guiones y mayúsculas) del original."""
    derivado = uuid.UUID(bytes=_flujo(clave, f"uuid:{valor}", 16))
    texto = str(derivado) if "-" in valor else derivado.hex
    return texto.upper() if valor.isupper() else texto


def desplazar(clave: bytes, valor: str | None, radio_grados: float = 0.003) -> str | None:
    """Desplaza una coordenada «lat,lng» con clave por coordenada; los centinelas no cambian."""
    if valor is None or valor.strip() in CENTINELAS:
        return valor
    lat_s, lng_s = (p.strip() for p in valor.split(","))
    dec = len(lat_s.partition(".")[2]) or 5
    lat, lng = round(float(lat_s), dec), round(float(lng_s), dec)
    if lat == 0 and lng == 0:
        return valor
    d = _flujo(clave, f"coord:{lat:.5f},{lng:.5f}", 8)
    dlat = (int.from_bytes(d[:4], "big") / 2**32 - 0.5) * 2 * radio_grados
    dlng = (int.from_bytes(d[4:8], "big") / 2**32 - 0.5) * 2 * radio_grados
    return f"{lat + dlat:.{dec}f},{lng + dlng:.{dec}f}"


def hash_contenido(ruta: Path) -> str:
    """sha256 del contenido (títulos, valores y tipos); los bytes del xlsx no son deterministas."""
    wb = load_workbook(ruta, read_only=True)
    h = hashlib.sha256()
    for ws in wb.worksheets:
        h.update(ws.title.encode())
        for fila in ws.iter_rows(values_only=True):
            h.update(repr(tuple((type(v).__name__, v) for v in fila)).encode())
    wb.close()
    return h.hexdigest()


def dentro_del_repo(ruta: Path) -> bool:
    """True si la ruta (existente o no) queda dentro del repositorio git de estas herramientas.

    Si git falta o no responde, falla cerrado: sin la raíz no se puede probar que la ruta esté fuera.
    """
    try:
        raiz = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=True,
            cwd=Path(__file__).resolve().parent,
        ).stdout.strip()
    except (subprocess.CalledProcessError, OSError) as e:
        raise Fallo("no se pudo ubicar la raíz del repo con git") from e
    return Path(ruta).resolve().is_relative_to(Path(raiz).resolve())


class Fallo(Exception):
    """Fallo cerrado: el mensaje nunca incluye valores de celdas."""


def aviso(mensaje: str) -> None:
    print(f"imile: {mensaje}", file=sys.stderr)


def ejecutar(fn: Callable[[], int]) -> int:
    """Corre la acción de una herramienta: un fallo cerrado devuelve 1 sin valores de celdas."""
    try:
        return fn()
    except Fallo as e:
        aviso(f"fallo cerrado: {e}")
        return 1
    except (OSError, KeyError, ValueError) as e:
        aviso(f"fallo cerrado: {type(e).__name__}")
        return 1


@contextmanager
def hojas(ruta: str | Path) -> Iterator[list[tuple[str, list[str], Iterator[tuple[Any, ...]]]]]:
    """Abre el libro de solo lectura y entrega (título, cabecera, filas) de cada hoja; lo cierra al salir."""
    wb = load_workbook(ruta, read_only=True, data_only=True)
    try:
        yield [
            (ws.title, [str(v) if v is not None else "" for v in next(filas, ())], filas)
            for ws in wb.worksheets
            for filas in [ws.iter_rows(values_only=True)]
        ]
    finally:
        wb.close()


def das_de(archivos: list[str], *, solo_entregas: bool = False) -> Iterator[tuple[str, str]]:
    """(DA crudo, DA normalizado con la regla 5) de cada fila con DA no vacío de las hojas con columna `DA`;
    con `solo_entregas`, solo de las hojas con cabecera de entregas."""
    for ruta in archivos:
        with hojas(ruta) as libro:
            for _titulo, cab, filas in libro:
                if "DA" not in cab or (solo_entregas and not CABECERAS_ENTREGAS <= set(cab)):
                    continue
                k = cab.index("DA")
                for f in filas:
                    if len(f) <= k or f[k] is None:
                        continue
                    crudo = str(f[k])
                    norm = normalizar(crudo)
                    if norm:
                        yield crudo, norm
