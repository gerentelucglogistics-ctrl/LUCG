"""Normalización pura de las celdas IMILE e identidad determinista de cada fila (D-11 de 1.2).

Capa pura (sin base de datos). Una misma celda puede llegar como texto, número o `datetime` según cómo
IMILE (o Excel) la guardó; aquí todas convergen a una forma canónica antes de calcular el id del evento,
para que reimportar un archivo con otro tipo de celda dé `repetida` y no un evento nuevo (Pitfall 3).

Ningún mensaje de `ErrorFila` incluye el valor recibido (datos personales).
"""

import math
import re
import unicodedata
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from openpyxl.utils.datetime import from_excel

from app.modules.conectores.imile.errores import ErrorFila
from app.modules.envios.esquemas import MAX_REFERENCIA
from app.modules.envios.estados import TipoEvento
from app.modules.envios.plazos import BOGOTA

# Constante fija: cambiarla cambia el id de todo lo ya importado y rompe la idempotencia (D-11).
NAMESPACE_EVENTOS_IMILE = uuid.UUID("f88ff01d-40ae-44c4-a8b8-5da3aa227528")

# Copiado de scripts/imile_comun.py (app no importa scripts): coordenada que IMILE usa como «sin dato».
SIN_COORDENADAS = "0.00000,0.00000"
FORMATO_HORA = "%Y-%m-%d %H:%M:%S"

_GUIA_INVALIDA = "guía ausente o con formato no reconocido"
_HORA_INVALIDA = "hora ausente o con formato no reconocido"


def normalizar_texto(texto: str) -> str:
    """Regla 5 de la skill imile-conector: sin acentos, espacios simples, minúsculas.

    Copia literal de `scripts/imile_comun.normalizar`; la paridad la fija `test_normalizacion.py`.
    """
    sin_acentos = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sin_acentos).strip().lower()


def clave_catalogo(texto: str) -> str:
    """Clave para buscar en los catálogos (municipios, tipos de receptor): normalizada en mayúsculas."""
    return normalizar_texto(texto).upper()


def texto_opcional(valor: object) -> str | None:
    """Texto de la celda sin espacios en los extremos; vacío o ausente → None."""
    if valor is None:
        return None
    texto = str(valor).strip()
    return texto or None


def guia(valor: object) -> str:
    """Guía IMILE canónica: texto sin espacios en los extremos y en mayúsculas.

    Un número entero (int, o float sin parte decimal) se escribe sin «.0», para que la misma guía
    guardada como número o como texto dé el mismo id.
    """
    if isinstance(valor, str):
        texto = valor.strip().upper()
    elif isinstance(valor, int) and not isinstance(valor, bool):
        texto = str(valor)
    elif isinstance(valor, float) and valor.is_integer():
        texto = str(int(valor))
    else:
        raise ErrorFila(_GUIA_INVALIDA)
    if not 1 <= len(texto) <= MAX_REFERENCIA:
        raise ErrorFila(_GUIA_INVALIDA)
    return texto


def _serial_excel(valor: float) -> datetime:
    """Serial de Excel sin formato → datetime local, redondeado al segundo (error de coma flotante)."""
    local: datetime = from_excel(valor)
    if local.microsecond >= 500_000:
        local += timedelta(seconds=1)
    return local.replace(microsecond=0)


def hora_bogota_a_utc(valor: object) -> datetime:
    """Hora de IMILE (America/Bogota) → UTC aware, con precisión de segundos.

    Admite texto `%Y-%m-%d %H:%M:%S`, `datetime` (naive = Bogotá; aware se respeta) y serial de Excel.
    """
    try:
        if isinstance(valor, datetime):
            local = valor if valor.tzinfo else valor.replace(tzinfo=BOGOTA)
        elif isinstance(valor, str):
            local = datetime.strptime(valor.strip(), FORMATO_HORA).replace(tzinfo=BOGOTA)
        elif isinstance(valor, int | float) and not isinstance(valor, bool):
            local = _serial_excel(valor).replace(tzinfo=BOGOTA)
        else:
            raise ErrorFila(_HORA_INVALIDA)
        return local.astimezone(UTC).replace(microsecond=0)
    except (ValueError, OverflowError, TypeError):
        raise ErrorFila(_HORA_INVALIDA) from None


def hora_opcional(valor: object) -> datetime | None:
    """Como `hora_bogota_a_utc`, pero vacía, ausente o mal formada → None.

    Igual que una coordenada mal formada: un dato opcional ilegible no invalida la fila.
    """
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    try:
        return hora_bogota_a_utc(valor)
    except ErrorFila:
        return None


def coordenadas(valor: object) -> list[float] | None:
    """Texto «lat,lng» → [lat, lng]. Vacío, «0.00000,0.00000» o mal formado → None.

    Una coordenada mal formada no invalida la entrega: 1.3 la cuenta como SIN_COORDENADAS.
    """
    texto = texto_opcional(valor)
    if texto is None or texto == SIN_COORDENADAS:
        return None
    partes = texto.split(",")
    if len(partes) != 2:
        return None
    try:
        lat, lng = float(partes[0]), float(partes[1])
    except ValueError:
        return None
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return None
    return [lat, lng]


def utc_iso(hora: datetime) -> str:
    """Hora en UTC como `%Y-%m-%dT%H:%M:%SZ` (sin microsegundos); forma fija de `id_evento`."""
    return hora.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def id_evento(cuenta_id: uuid.UUID, tipo: TipoEvento, guia: str, hora_utc: datetime) -> uuid.UUID:
    """Id determinista del evento de una fila (D-11 de 1.2).

    uuid5(NAMESPACE_EVENTOS_IMILE, f"{cuenta_id}|{tipo.value}|{guia}|{hora UTC %Y-%m-%dT%H:%M:%SZ}"),
    con la guía ya normalizada y la hora sin microsegundos. Cambiar la fórmula rompe la idempotencia de
    todo lo ya importado.
    """
    return uuid.uuid5(NAMESPACE_EVENTOS_IMILE, f"{cuenta_id}|{tipo.value}|{guia}|{utc_iso(hora_utc)}")


@dataclass(frozen=True)
class Catalogos:
    """Catálogos de la base indexados por `clave_catalogo` (de nombre y alias) → código estable."""

    municipios: Mapping[str, str]
    receptores: Mapping[str, str]


def _buscar(texto: str | None, mapa: Mapping[str, str]) -> str | None:
    if texto is None or not texto.strip():
        return None
    return mapa.get(clave_catalogo(texto))


def municipio(texto: str | None, cat: Catalogos) -> str | None:
    """Código DANE del municipio por nombre o alias; desconocido o vacío → None (regla 6 de la skill)."""
    return _buscar(texto, cat.municipios)


def tipo_receptor(texto: str | None, cat: Catalogos) -> str | None:
    """Código del tipo de receptor por alias de `Signer Relationship`; desconocido o vacío → None."""
    return _buscar(texto, cat.receptores)
