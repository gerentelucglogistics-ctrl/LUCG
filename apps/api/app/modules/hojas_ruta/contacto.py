"""Teléfono, WhatsApp y mapa de una parada, calculados en la API (fase 3.2, D-10; ADR-030 §5; regla 5).

El teléfono no decide si un número es celular ni arma enlaces: solo abre lo que le llega.

- `contacto`: del número guardado (solo dígitos, `recepcion/plantilla._telefono`; se limpia por si acaso)
  salen el número para `tel:` y el de `wa.me`. Celular colombiano (10 dígitos que empiezan por 3, o 57 +
  esos 10) → `+57…` y `57…`; fijo (10 dígitos que empiezan por 60) → solo `+57…`; cualquier otro → sus
  dígitos tal cual y sin WhatsApp; vacío → nada. `wa.me` va con el número internacional solo en dígitos,
  sin «+».
- `enlace_mapa`: búsqueda de Google Maps por «dirección, municipio, Antioquia», codificada con `quote` (nada
  de lo que escribió la cuenta cambia la URL fuera del parámetro, T-3.2-21). Sin dirección no hay enlace:
  buscar solo el municipio llevaría al centro del pueblo. `app.envios` no tiene coordenadas.
"""

import re
from urllib.parse import quote

URL_MAPA = "https://www.google.com/maps/search/?api=1&query="
_DEPARTAMENTO = "Antioquia"
_INDICATIVO = "57"
_NO_DIGITOS = re.compile(r"\D")
_CELULAR = re.compile(r"3\d{9}")
_FIJO = re.compile(r"60\d{8}")


def contacto(telefono: str | None) -> tuple[str | None, str | None]:
    """(número para `tel:`, número para `wa.me`) del teléfono guardado; (None, None) si no hay dígitos."""
    digitos = _NO_DIGITOS.sub("", telefono or "")
    if not digitos:
        return None, None
    sin_indicativo = digitos.removeprefix(_INDICATIVO)
    for nacional in (digitos, sin_indicativo):
        if _CELULAR.fullmatch(nacional):
            return f"+{_INDICATIVO}{nacional}", f"{_INDICATIVO}{nacional}"
    if _FIJO.fullmatch(digitos):
        return f"+{_INDICATIVO}{digitos}", None
    return digitos, None


def enlace_mapa(direccion: str | None, municipio: str | None) -> str | None:
    """Búsqueda de Google Maps por «dirección, municipio, Antioquia»; None sin dirección."""
    direccion = (direccion or "").strip()
    if not direccion:
        return None
    partes = [direccion, (municipio or "").strip(), _DEPARTAMENTO]
    return URL_MAPA + quote(", ".join(p for p in partes if p), safe="")
