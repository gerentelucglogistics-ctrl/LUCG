"""API de etiquetas LUCG (D-07, D-08, D-09; R30).

- `POST /etiquetas`: PDF de etiquetas de un envío o de una relación, con `Idempotency-Key` (el reenvío
  devuelve los mismos bytes sin otra fila de auditoría). Responde `application/pdf` inline y sin caché: el PDF
  no se guarda en Storage ni en el navegador (regla 6, T-2.4-29).

Solo internos con `etiquetas.imprimir` (superadministrador, coordinador, bodega).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.idempotency import ClaveIdempotencia
from app.modules.etiquetas import servicio
from app.modules.etiquetas.esquemas import EtiquetasIn

_puede_imprimir = requiere_permiso("etiquetas.imprimir")

router = APIRouter(prefix="/etiquetas", tags=["etiquetas"], dependencies=[Depends(_puede_imprimir)])

ImpresorDep = Annotated[Principal, Depends(_puede_imprimir)]


@router.post("", response_class=Response, responses={200: {"content": {"application/pdf": {}}}})
def imprimir(datos: EtiquetasIn, p: ImpresorDep, s: SesionDep, clave: ClaveIdempotencia) -> Response:
    """PDF con una etiqueta por bulto seleccionado (D-08); 409 para cuentas con conector o sin bultos."""
    pdf = servicio.imprimir_etiquetas(s, principal=p, datos=datos, clave=clave)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="etiquetas-lucg.pdf"', "Cache-Control": "no-store"},
    )
