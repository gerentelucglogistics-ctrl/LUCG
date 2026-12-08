from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class ErrorDominio(Exception):
    """Error de negocio con código estable para la interfaz (p. ej. TRANSICION_INVALIDA).

    `extra` (opcional, JSON serializable) va en el cuerpo como clave `extra`: datos estructurados para la
    interfaz, nunca datos personales (p. ej. los bloqueos de un cierre con códigos y conteos).
    """

    def __init__(
        self, codigo: str, detalle: str, status: int = 409, extra: Mapping[str, Any] | None = None
    ) -> None:
        super().__init__(detalle)
        self.codigo, self.detalle, self.status, self.extra = codigo, detalle, status, extra


# Mensajes de validación en español operativo: la consola los muestra junto al campo. Se conservan `type`
# y `loc` (la interfaz ubica el campo con `loc`); `input` y `ctx` no se devuelven, para no reflejar lo
# enviado (p. ej. correos).
_MENSAJES: dict[str, str] = {
    "missing": "Campo obligatorio.",
    "string_too_long": "Debe tener como máximo {max_length} caracteres.",
    "string_pattern_mismatch": "El formato no es válido.",
    "literal_error": "Elige una de las opciones.",
    "enum": "Elige una de las opciones.",
    "int_parsing": "Debe ser un número entero.",
    "int_type": "Debe ser un número entero.",
    "int_from_float": "Debe ser un número entero.",
    "float_parsing": "Debe ser un número.",
    "float_type": "Debe ser un número.",
    "decimal_parsing": "Debe ser un número.",
    "decimal_type": "Debe ser un número.",
    "decimal_max_digits": "El número tiene demasiadas cifras.",
    "decimal_max_places": "El número tiene demasiados decimales.",
    "greater_than": "Debe ser mayor que {gt}.",
    "greater_than_equal": "Debe ser mayor o igual que {ge}.",
    "less_than": "Debe ser menor que {lt}.",
    "less_than_equal": "Debe ser menor o igual que {le}.",
    "bool_parsing": "Debe ser sí o no.",
    "bool_type": "Debe ser sí o no.",
    "date_parsing": "La fecha no es válida (AAAA-MM-DD).",
    "date_from_datetime_parsing": "La fecha no es válida (AAAA-MM-DD).",
    "date_type": "La fecha no es válida (AAAA-MM-DD).",
    "datetime_parsing": "La fecha y hora no son válidas.",
    "datetime_from_date_parsing": "La fecha y hora no son válidas.",
    "time_parsing": "La hora no es válida (HH:MM).",
    "uuid_parsing": "El identificador no es válido.",
    "uuid_type": "El identificador no es válido.",
    "string_type": "Debe ser texto.",
    "list_type": "Debe ser una lista.",
    "dict_type": "Debe ser un objeto.",
    "model_type": "Debe ser un objeto.",
    "extra_forbidden": "Campo no permitido.",
    "json_invalid": "El cuerpo no es JSON válido.",
}
_PREFIJOS = ("Value error, ", "Assertion failed, ")


def mensaje_validacion(error: Mapping[str, Any]) -> str:
    """Texto en español de un error de Pydantic; los validadores propios ya traen el suyo (sin prefijo)."""
    tipo = str(error.get("type", ""))
    ctx = error.get("ctx") or {}
    if tipo in ("value_error", "assertion_error"):
        msg = str(error.get("msg", ""))
        for prefijo in _PREFIJOS:
            msg = msg.removeprefix(prefijo)
        return msg
    if tipo in ("string_too_short", "too_short"):
        minimo = ctx.get("min_length", 1)
        if minimo == 1:
            return "Campo obligatorio."
        unidad = "caracteres" if tipo == "string_too_short" else "elementos"
        return f"Debe tener al menos {minimo} {unidad}."
    if tipo == "too_long":
        return f"Debe tener como máximo {ctx.get('max_length')} elementos."
    plantilla = _MENSAJES.get(tipo)
    if plantilla is None:
        return "El valor no es válido."
    try:
        return plantilla.format(**ctx)
    except (KeyError, IndexError):
        return "El valor no es válido."


def registrar_manejadores(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def _validacion(_: Request, e: RequestValidationError) -> JSONResponse:
        detalle = [
            {"type": err.get("type"), "loc": list(err.get("loc", ())), "msg": mensaje_validacion(err)}
            for err in e.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": detalle})

    @app.exception_handler(ErrorDominio)
    async def _dominio(_: Request, e: ErrorDominio) -> JSONResponse:
        cuerpo: dict[str, Any] = {
            "type": f"urn:lucg:error:{e.codigo}",
            "title": e.codigo,
            "status": e.status,
            "detail": e.detalle,
        }
        if e.extra is not None:
            cuerpo["extra"] = dict(e.extra)
        return JSONResponse(status_code=e.status, media_type="application/problem+json", content=cuerpo)
