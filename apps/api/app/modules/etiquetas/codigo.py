"""Código de la etiqueta LUCG de un bulto (D-06, D-07): `<guía LUCG>-<posición de 2 dígitos>`.

Derivado, nunca se guarda (D-07): sale de `envios.guia_lucg` y `relacion_bultos.posicion` (1..99).
Nunca se usa para cuentas con conector (D-08, IMILE se escanea con su código); lo hacen cumplir quienes lo
usan (resolvedor, recepción, impresión). Capa pura: no importa nada de `app.modules`, así plantilla y
resolvedor la importan sin ciclos. `ANCHO_POSICION` y `MAX_POSICION` deben cubrir `plantilla.MAX_BULTOS`
(prueba de paridad).
"""

from __future__ import annotations

import re

PREFIJO_GUIA = "LUCG"
DIGITOS_GUIA = 9
ANCHO_POSICION = 2
MAX_POSICION = 99
MAX_LEIDO = 200  # lecturas más largas no se miran con regex (T-2.4-12)

_GUIA = re.compile(rf"^{PREFIJO_GUIA}\d{{{DIGITOS_GUIA}}}$")
_PATRON = re.compile(rf"^({PREFIJO_GUIA}\d{{{DIGITOS_GUIA}}})-(\d{{{ANCHO_POSICION}}})$")
# Lector HID configurado en EE. UU. sobre distribución latinoamericana: envía «'» en lugar de «-» (Pitfall 6).
_PATRON_APOSTROFO = re.compile(rf"^({PREFIJO_GUIA}\d{{{DIGITOS_GUIA}}})'(\d{{{ANCHO_POSICION}}})$")


def codigo_etiqueta(guia: str, posicion: int) -> str:
    """`LUCG000000123-02` para la guía y la posición dadas; ValueError fuera de forma o de 1..99."""
    if not _GUIA.fullmatch(guia):
        raise ValueError("La guía LUCG no tiene la forma esperada")
    if not 1 <= posicion <= MAX_POSICION:
        raise ValueError("La posición del bulto está fuera de rango")
    return f"{guia}-{posicion:0{ANCHO_POSICION}d}"


def leer_etiqueta(valor: str) -> tuple[str, int] | None:
    """(guía, posición) si `valor` es etiqueta LUCG (normaliza mayúsculas, espacios y «'»); si no, None."""
    if len(valor) > MAX_LEIDO:
        return None
    limpio = valor.strip().upper()
    m = _PATRON.fullmatch(limpio) or _PATRON_APOSTROFO.fullmatch(limpio)
    if m is None:
        return None
    posicion = int(m.group(2))
    if not 1 <= posicion <= MAX_POSICION:
        return None
    return m.group(1), posicion


def normalizar_lectura(valor: str) -> str:
    """Lectura limpia antes de buscarla (D-12 de 3.2): la etiqueta LUCG canónica si `leer_etiqueta` la
    reconoce; si no, `valor.strip()`, la misma limpieza de `resolver.identificar_bulto`.

    Los casos de `packages/domain/src/casos-lectura.json` se comprueban aquí y en la versión TS del teléfono
    (regla 5: el teléfono no decide, solo normaliza igual que el servidor).
    """
    leida = leer_etiqueta(valor)
    return codigo_etiqueta(*leida) if leida is not None else valor.strip()


def es_codigo_reservado(valor: str) -> bool:
    """True si `valor` tiene forma de etiqueta LUCG: ninguna cuenta lo anuncia como referencia o rótulo."""
    return leer_etiqueta(valor) is not None


def codigo_mostrado(codigo: str, *, de_captura: bool, guia: str, posicion: int) -> str:
    """Código que ve la operación: lo capturado se muestra con su etiqueta; lo anunciado, con su rótulo."""
    return codigo_etiqueta(guia, posicion) if de_captura else codigo
