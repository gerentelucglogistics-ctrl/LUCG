"""Contenido canónico del acta, su huella y el PDF (plan 02.3-08, D-11 y D-13).

Capa pura: sin base ni red. El contenido no tiene campos del destinatario (docs/legal/datos-personales.md).
Para leer el texto del PDF sin dependencias nuevas, `_texto_pdf` descomprime los flujos y traduce las cadenas
con los CMap ToUnicode que fpdf2 escribe para cada fuente TTF embebida.
"""

from __future__ import annotations

import copy
import re
import zlib
from typing import Any

import pytest
from pydantic import ValidationError

from app.modules.recepcion.contenido import ContenidoActa, Renglon, huella
from app.modules.recepcion.pdf import renderizar_acta

OBSERVACION_UNICODE = "Caja rota — “sin cinta”, año"


def _renglon(tipo: str, referencia: str, bulto: str, **extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "tipo": tipo,
        "referencia": referencia,
        "codigo_bulto": bulto,
        "causa": None,
        "origen": None,
        "observacion": None,
        "foto": False,
    }
    return base | extra


def _contenido(renglones: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    if renglones is None:
        renglones = [
            _renglon("RECIBIDO", "REF-001", "REF-001#1"),
            _renglon("FALTANTE", "REF-002", "REF-002#1", causa="NO_LLEGO"),
            _renglon("DANADO", "REF-003", "REF-003#1", observacion=OBSERVACION_UNICODE, foto=True),
            _renglon("SOBRANTE", "", "XYZ-999", origen="LECTURA"),
        ]
    return {
        "version": 1,
        "cuenta": {"id": "8f1d7c1e-3c55-4c55-9a3b-1b2b3c4d5e6f", "nombre": "Cuenta Ñandú S.A.S."},
        "relacion": {
            "id": "1a2b3c4d-1111-2222-3333-444455556666",
            "fecha_anunciada": "2026-12-09",
            "nombre_archivo": "relacion-diciembre.xlsx",
        },
        "acta": {"numero": 1, "tipo": "PRINCIPAL", "cerrada_en": "2026-12-09T20:30:00Z"},
        "totales": {"esperados": 3, "recibidos": 2, "faltantes": 1, "sobrantes": 1, "danados": 1},
        "renglones": renglones,
    }


def _canonico() -> dict[str, Any]:
    return ContenidoActa.model_validate(_contenido()).model_dump(mode="json")


def _desescapar(cadena: bytes) -> bytes:
    """Cadena literal PDF → bytes (\\n, \\r, \\t, \\b, \\f, \\(, \\), \\\\ y octales)."""
    simples = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}

    def reemplazar(m: re.Match[bytes]) -> bytes:
        s = m.group(1)
        if s[:1] in b"01234567":
            return bytes([int(s, 8) & 0xFF])  # la norma PDF ignora lo que pase de un byte
        return simples.get(s, s)

    return re.sub(rb"\\([0-7]{1,3}|.)", reemplazar, cadena, flags=re.S)


def _flujos(datos: bytes) -> list[bytes]:
    """Los flujos del PDF, cortados por su `/Length`. Buscar el salto antes de `endstream` le quitaba un
    byte al flujo comprimido que termina en `\\r`, y el texto de la página se perdía (1 de cada 256)."""
    inicios = re.finditer(rb"/Length (\d+)[^>]*>>\s*?stream\r?\n", datos)
    return [datos[m.end() : m.end() + int(m.group(1))] for m in inicios]


def _texto_pdf(datos: bytes) -> list[str]:
    """Texto del PDF decodificado con cada CMap ToUnicode (uno por fuente): una cadena por fuente."""
    flujos = [datos]
    for crudo in _flujos(datos):
        try:
            flujos.append(zlib.decompress(crudo))
        except zlib.error:
            flujos.append(crudo)
    todo = b"\n".join(flujos)
    par = rb"<([0-9A-Fa-f]{4})> <([0-9A-Fa-f]{4})>"
    cmaps = [
        {int(a, 16): chr(int(b, 16)) for a, b in re.findall(par, bloque)}
        for bloque in re.findall(rb"begincmap(.*?)endcmap", todo, re.S)
    ]
    # Cadenas de Tj y de los arreglos TJ (texto justificado) dentro de cada bloque BT ... ET.
    textos = b"".join(re.findall(rb"\bBT\b(.*?)\bET\b", todo, re.S))
    cadenas = [_desescapar(c) for c in re.findall(rb"\(((?:\\.|[^\\)])*)\)", textos, re.S)]
    codigos = [int.from_bytes(c[i : i + 2], "big") for c in cadenas for i in range(0, len(c), 2)]
    return ["".join(cmap.get(g, "�") for g in codigos) for cmap in cmaps]


def _contiene(textos: list[str], buscado: str) -> bool:
    return any(buscado in t for t in textos)


@pytest.mark.parametrize(
    ("cadena", "esperado"),
    [(rb"\101", b"A"), (rb"\9", b"9"), (rb"\18", b"\x018"), (rb"\777", b"\xff"), (rb"\(\n", b"(\n")],
)
def test_desescapar_acepta_cualquier_escape(cadena: bytes, esperado: bytes) -> None:
    """En los bytes comprimidos puede salir cualquier escape: uno raro no debe tumbar la lectura."""
    assert _desescapar(cadena) == esperado


# --- contenido y huella ------------------------------------------------------------------------------------


def test_huella_estable_ante_el_orden_de_claves() -> None:
    c = _canonico()
    invertido = {k: c[k] for k in reversed(list(c))}
    invertido["cuenta"] = dict(reversed(list(c["cuenta"].items())))
    h = huella(c)
    assert re.fullmatch(r"[0-9a-f]{64}", h)
    assert huella(invertido) == h


def test_huella_cambia_si_cambia_un_renglon() -> None:
    c = _canonico()
    otro = copy.deepcopy(c)
    otro["renglones"][0]["observacion"] = "cambio"
    assert huella(otro) != huella(c)


def test_contenido_rechaza_datos_del_destinatario() -> None:
    con_destinatario = _contenido()
    con_destinatario["renglones"][0]["destinatario"] = "Persona"
    with pytest.raises(ValidationError):
        ContenidoActa.model_validate(con_destinatario)
    con_telefono = _contenido()
    con_telefono["telefono"] = "3000000000"
    with pytest.raises(ValidationError):
        ContenidoActa.model_validate(con_telefono)
    campos = set(ContenidoActa.model_fields) | set(Renglon.model_fields)
    assert not campos & {"destinatario", "telefono", "direccion", "nombre_destinatario"}


def test_renglones_ordenados_por_tipo_referencia_y_bulto() -> None:
    c = _canonico()
    claves = [(r["tipo"], r["referencia"] or "", r["codigo_bulto"] or "") for r in c["renglones"]]
    assert claves == sorted(claves)
    assert c["version"] == 1
    assert c["acta"]["cerrada_en"].endswith("Z")


def test_contenido_rechaza_version_y_tipo_desconocidos() -> None:
    otra_version = _contenido() | {"version": 2}
    with pytest.raises(ValidationError):
        ContenidoActa.model_validate(otra_version)
    with pytest.raises(ValidationError):
        ContenidoActa.model_validate(_contenido([_renglon("PERDIDO", "R", "R#1")]))


# --- PDF ---------------------------------------------------------------------------------------------------


def test_leer_un_flujo_que_termina_en_retorno_de_carro() -> None:
    """La lectura del PDF en las pruebas no depende de con qué byte termine el flujo comprimido."""
    crudo = next(z for i in range(256) if (z := zlib.compress(b"pagina" + bytes([i]))).endswith(b"\r"))
    pdf = b"1 0 obj\n<</Filter /FlateDecode /Length %d>>\nstream\n%s\nendstream\nendobj" % (len(crudo), crudo)
    assert _flujos(pdf) == [crudo]


def test_pdf_empieza_por_cabecera_y_es_determinista() -> None:
    c = _canonico()
    h = huella(c)
    primero = renderizar_acta(c, h)
    assert primero.startswith(b"%PDF")
    assert renderizar_acta(c, h) == primero


def test_pdf_imprime_titulo_huella_datos_y_aviso() -> None:
    c = _canonico()
    h = huella(c)
    textos = _texto_pdf(renderizar_acta(c, h))
    assert _contiene(textos, "Acta de recepción")
    assert _contiene(textos, h)
    assert _contiene(textos, "Cuenta Ñandú S.A.S.")
    assert _contiene(textos, "relacion-diciembre.xlsx")
    assert _contiene(textos, "24 horas")
    # cerrada_en 20:30 UTC = 15:30 en America/Bogota
    assert _contiene(textos, "15:30")
    assert _contiene(textos, "REF-002")


def test_pdf_admite_texto_fuera_de_latin1() -> None:
    c = _canonico()
    textos = _texto_pdf(renderizar_acta(c, huella(c)))
    assert _contiene(textos, "“sin cinta”")


def test_pdf_con_muchos_renglones_ocupa_varias_paginas() -> None:
    renglones = [_renglon("RECIBIDO", f"REF-{i:04d}", f"REF-{i:04d}#1") for i in range(300)]
    c = ContenidoActa.model_validate(_contenido(renglones)).model_dump(mode="json")
    datos = renderizar_acta(c, huella(c))
    assert datos.startswith(b"%PDF")
    assert len(re.findall(rb"/Type /Page\b", datos)) > 1
