from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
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


def registrar_manejadores(app: FastAPI) -> None:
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
