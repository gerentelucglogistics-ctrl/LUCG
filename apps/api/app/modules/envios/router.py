"""API de lectura de envíos (D-16, D-08; R10, R11) y su cadena de custodia (D-14 de 2.2; R13). Solo GET.

Cualquier usuario autenticado (interno o de cuenta) puede consultar; la RLS de la sesión decide qué ve.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.permisos import permisos_de
from app.modules.envios.consulta import obtener_envio
from app.modules.envios.custodia import obtener_cadena
from app.modules.envios.errores import ReferenciaNoEncontrada
from app.modules.envios.esquemas import CadenaCustodiaOut, EnvioOut, ResolucionOut
from app.modules.envios.resolver import resolver_referencia

# Una sola instancia: FastAPI la resuelve una vez por petición. Exige el token (401) y el permiso (403);
# SesionDep fija con el principal el contexto de RLS, que decide qué ve cada uno.
_puede_ver = requiere_permiso("envios.ver")

router = APIRouter(prefix="/envios", tags=["envios"], dependencies=[Depends(_puede_ver)])


# Declarada ANTES de /{envio_id}: si no, «resolver» se tomaría como un id (Pitfall 8).
@router.get("/resolver", response_model=ResolucionOut)
def resolver(
    # Sin max_length: el resolvedor recorta (el escáner agrega «\n») y LUEGO mide (ReferenciaInvalida, 422).
    ref: Annotated[str, Query(min_length=1)],
    s: SesionDep,
    cuenta_id: uuid.UUID | None = None,
) -> ResolucionOut:
    """Resuelve una referencia escaneada: 200 ENCONTRADO o AMBIGUO; 404 si no hay coincidencias (D-08)."""
    r = resolver_referencia(s, ref, cuenta_id)
    if r.resultado == "NO_ENCONTRADO":
        raise ReferenciaNoEncontrada
    return ResolucionOut.model_validate(r)


@router.get("/{envio_id}", response_model=EnvioOut)
def detalle(envio_id: uuid.UUID, s: SesionDep, p: Annotated[Principal, Depends(_puede_ver)]) -> EnvioOut:
    """Envío con bultos, referencias y eventos en orden (hora_servidor, id); 404 si no es visible.

    Un usuario de cuenta recibe la vista reducida: sin ids internos de actor, dispositivo, ubicación ni
    custodia, y sin la clave `_servidor` del payload (los campos van en null; mismo esquema). La devolución
    (tarjeta, marca y acciones) solo llega a quien tiene `devoluciones.ver`; quién la recibió y su
    observación, solo a quien tiene `devoluciones.confirmar`. Trae el semáforo del plazo (`nivel` a la hora
    `calculado_en`) o, ya entregado, si fue a tiempo; el número de PQR sin cerrar solo con `pqr.ver`, el
    valor declarado solo con `pqr.gestionar` y el precio solo con `tarifas.ver`. El peso y el servicio van
    solo al personal de LUCG.
    """
    permisos = permisos_de(p.roles)
    detalle = obtener_envio(
        s,
        envio_id,
        interno=p.org_tipo == "lucg",
        con_devolucion="devoluciones.ver" in permisos,
        con_receptor="devoluciones.confirmar" in permisos,
        ahora=datetime.now(UTC),
        con_pqr="pqr.ver" in permisos,
        con_valor_declarado="pqr.gestionar" in permisos,
        con_precio="tarifas.ver" in permisos,
        asigna_tarifa="precios.resolver" in permisos,
        corrige_peso="envios.corregir_peso" in permisos,
    )
    return EnvioOut.model_validate(detalle)


@router.get("/{envio_id}/custodia", response_model=CadenaCustodiaOut)
def custodia(
    envio_id: uuid.UUID,
    s: SesionDep,
    p: Annotated[Principal, Depends(_puede_ver)],
    bulto_id: uuid.UUID | None = None,
) -> CadenaCustodiaOut:
    """Cadena de custodia derivada de los eventos: del envío y de cada bulto (o solo de `bulto_id`).

    404 uniforme si el envío no es visible o el bulto no es suyo. Un usuario de cuenta recibe el mismo esquema
    sin ids internos ni el nombre del repartidor.
    """
    cadena = obtener_cadena(s, envio_id, interno=p.org_tipo == "lucg", bulto_id=bulto_id)
    return CadenaCustodiaOut.model_validate(cadena)
