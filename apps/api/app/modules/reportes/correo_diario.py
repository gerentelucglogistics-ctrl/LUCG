"""El correo del reporte diario (D-01, D-03, D-04, D-08 de 4.2, UI-SPEC superficie 1, ADR-036 §6).

Sale solo del contenido congelado y de los bytes del Excel guardado: no abre sesión ni lee configuración, así
que todos los intentos y reenvíos llevan el mismo correo. Totales, sin guías, montos ni datos personales.
"""

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from html import escape
from typing import Any

from app.core.correo import Adjunto, Mensaje
from app.modules.envios.exportacion import MIME_XLSX
from app.modules.envios.plazos import BOGOTA
from app.modules.recepcion.notificaciones import Bloque, armar_correo, limpio
from app.modules.reportes.contenido import ContenidoDiario, TotalesDiario
from app.modules.reportes.exportacion_diario import NOMBRE_TOTAL, nombre_diario, texto_aviso_datos


def _fecha(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _hora(t: datetime) -> str:
    return t.astimezone(BOGOTA).strftime("%d/%m/%Y %H:%M")


def _totales(totales: TotalesDiario) -> Bloque:
    """Las cinco filas, también en 0; la de pendientes lleva los vencidos (D-04)."""
    cifras = {campo: str(getattr(totales, campo)) for campo, _ in NOMBRE_TOTAL}
    cifras["pendientes"] += f" ({totales.vencidos} {'vencido' if totales.vencidos == 1 else 'vencidos'})"
    filas = [(nombre, cifras[campo]) for campo, nombre in NOMBRE_TOTAL]
    return Bloque(
        texto="\n".join(f"{nombre}: {cifra}" for nombre, cifra in filas),
        html='<table border="1" cellpadding="8" style="border-collapse:collapse">'
        + "".join(
            f'<tr><th scope="row" align="left">{escape(nombre)}</th>'
            f'<td align="right">{escape(cifra)}</td></tr>'
            for nombre, cifra in filas
        )
        + "</table>",
    )


def _registrados_despues(n: int) -> str:
    if n == 1:
        return (
            "Los totales incluyen 1 movimiento de un día anterior que se registró tarde. En el Excel lleva la"
            " marca «Registrada después»."
        )
    return (
        f"Los totales incluyen {n} movimientos de días anteriores que se registraron tarde. En el Excel"
        " llevan la marca «Registrada después»."
    )


def _correcciones(n: int) -> str:
    if n == 1:
        return (
            "1 movimiento ya informado se corrigió. Está en el Excel como «Corrección» y no cambia los"
            " totales de este día."
        )
    return (
        f"{n} movimientos ya informados se corrigieron. Están en el Excel como «Corrección» y no cambian los"
        " totales de este día."
    )


def mensaje_diario(contenido: Mapping[str, Any], para: Sequence[str], datos: bytes) -> Mensaje:
    """El correo del reporte, con `datos` (el Excel guardado) como único adjunto."""
    c = ContenidoDiario.model_validate(contenido)
    cuenta, dia = limpio(c.cuenta.nombre), _fecha(c.dia)
    telefono = limpio(c.telefono or "")
    llame = f"llame a LUCG al {telefono} o responda" if telefono else "responda"

    parrafos: list[str | Bloque] = [
        f"Le enviamos el reporte de {cuenta} del {dia}. El detalle por guía va en el Excel adjunto."
    ]
    if (aviso := texto_aviso_datos(c)) is not None:
        parrafos.append(aviso)
    parrafos += [
        _totales(c.totales),
        "Los totales cuentan envíos, no bultos. Un envío puede estar en más de una fila.",
    ]
    if c.registrados_despues:
        parrafos.append(_registrados_despues(c.registrados_despues))
    if c.correcciones:
        parrafos.append(_correcciones(c.correcciones))
    parrafos += [
        f"Para consultar una novedad, {llame} este correo.",
        f"Datos registrados hasta el {_hora(c.datos_hasta)} (hora de Colombia).",
    ]
    return armar_correo(
        para,
        f"LUCG · Reporte diario del {dia} · {cuenta}",
        parrafos,
        Adjunto(nombre=nombre_diario(c.dia), datos=datos, mime=MIME_XLSX),
    )
