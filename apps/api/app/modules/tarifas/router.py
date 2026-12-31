"""Rutas de las tarifas de cuenta (fase 5.1, D-16): `tarifas.ver` para leer, `tarifas.editar` para
escribir una tarifa y `precios.resolver` para asignarla a envíos."""

import uuid
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.auth import Principal, requiere_permiso
from app.core.db import SesionDep
from app.core.idempotency import ClaveIdempotencia, idempotente, idempotente_sin_datos
from app.core.paginacion import Limite, Posicion
from app.core.permisos import permisos_de
from app.modules.envios.plazos import BOGOTA
from app.modules.tarifas import asignacion, consulta, correccion, por_resolver, precios, vigencia
from app.modules.tarifas.esquemas import (
    DestinoTarifaOut,
    PanelTarifasOut,
    TarifaCuentaIn,
    TarifaCuentaOut,
    TarifaDetalleOut,
    TarifaEdicionIn,
)
from app.modules.tarifas.esquemas_asignacion import (
    AsignacionTarifaIn,
    AsignacionTarifaOut,
    AvisoPrecio,
    EfectoAsignacionIn,
    EfectoAsignacionOut,
    OpcionTarifaOut,
    PaginaPorResolver,
)
from app.modules.tarifas.esquemas_correccion import (
    CorreccionTarifaIn,
    EfectoCorreccionIn,
    EfectoCorreccionOut,
)

PrincipalVeDep = Annotated[Principal, Depends(requiere_permiso("tarifas.ver"))]
PrincipalEditaDep = Annotated[Principal, Depends(requiere_permiso("tarifas.editar"))]
PrincipalResuelveDep = Annotated[Principal, Depends(requiere_permiso("precios.resolver"))]

router = APIRouter(tags=["tarifas"], dependencies=[Depends(requiere_permiso("tarifas.ver"))])


def hora_actual() -> datetime:
    """Único punto que lee el reloj; los servicios reciben la fecha inyectada (las pruebas la fijan)."""
    return datetime.now(UTC)


def _hoy() -> date:
    return hora_actual().astimezone(BOGOTA).date()


def _escribir(
    p: Principal,
    s: Session,
    clave: str,
    destino: Mapping[str, str | None],
    datos: BaseModel,
    ejecutar: Callable[[], uuid.UUID],
) -> TarifaCuentaOut:
    """Alta, edición o corrección idempotente. Quien llama ya tomó el candado exclusivo, antes de buscar la
    clave: un reenvío simultáneo espera ahí y ya encuentra lo que escribió el primero."""

    def _obtener(tarifa_id: uuid.UUID) -> TarifaCuentaOut:
        return consulta.obtener(s, tarifa_id, hoy=_hoy())

    tarifa, _ = idempotente_sin_datos(
        s,
        ambito=f"tarifas:{p.org_id or 'lucg'}",
        clave=clave,
        cuerpo={**destino, **datos.model_dump(mode="json")},
        ejecutar=lambda: _obtener(ejecutar()),
        releer=_obtener,
    )
    return tarifa


def _crear(
    p: Principal, s: Session, clave: str, cuenta_id: uuid.UUID | None, datos: TarifaCuentaIn
) -> TarifaCuentaOut:
    precios.excluir(s, cuenta_id)
    return _escribir(
        p,
        s,
        clave,
        {"cuenta_id": str(cuenta_id) if cuenta_id else None},
        datos,
        lambda: vigencia.crear(s, cuenta_id, datos, hoy=_hoy(), actor_id=uuid.UUID(p.user_id)),
    )


@router.get("/cuentas/{cuenta_id}/tarifas", response_model=PanelTarifasOut)
def tarifas_de_la_cuenta(cuenta_id: uuid.UUID, s: SesionDep) -> PanelTarifasOut:
    """Qué se le cobra hoy a la cuenta, desde cuándo puede empezar otra tarifa y su historial."""
    return consulta.panel(s, cuenta_id, hoy=_hoy())


@router.post("/cuentas/{cuenta_id}/tarifas", response_model=TarifaCuentaOut, status_code=201)
def crear_tarifa_cuenta(
    cuenta_id: uuid.UUID, datos: TarifaCuentaIn, p: PrincipalEditaDep, s: SesionDep, clave: ClaveIdempotencia
) -> TarifaCuentaOut:
    """Tarifa nueva de la cuenta: la primera desde hoy y las siguientes desde mañana (D-08)."""
    return _crear(p, s, clave, cuenta_id, datos)


# Las rutas literales (`general`, `destinos`, `por-resolver`…) van antes de cualquiera con `{tarifa_id}`.
@router.get("/tarifas/general", response_model=PanelTarifasOut)
def tarifa_general(s: SesionDep) -> PanelTarifasOut:
    """La tarifa de las cuentas que no son aliados y no tienen la suya (D-05)."""
    return consulta.panel(s, None, hoy=_hoy())


@router.post("/tarifas/general", response_model=TarifaCuentaOut, status_code=201)
def crear_tarifa_general(
    datos: TarifaCuentaIn, p: PrincipalEditaDep, s: SesionDep, clave: ClaveIdempotencia
) -> TarifaCuentaOut:
    """Tarifa general nueva, con la misma regla de fechas que la de una cuenta."""
    return _crear(p, s, clave, None, datos)


@router.get("/tarifas/destinos", response_model=list[DestinoTarifaOut])
def destinos_de_tarifa(s: SesionDep) -> list[DestinoTarifaOut]:
    """Destinos que pueden tener excepción: cada municipio y las zonas del que tenga varias (D-03)."""
    return consulta.destinos(s)


@router.get("/tarifas/por-resolver", response_model=PaginaPorResolver)
def precios_por_resolver(
    p: PrincipalVeDep,
    s: SesionDep,
    cuenta_id: uuid.UUID | None = None,
    aviso: AvisoPrecio | None = None,
    posicion: Posicion = 0,
    limite: Limite = 50,
) -> PaginaPorResolver:
    """Envíos sin tarifa o sin peso que todavía pueden cambiar de precio, con su motivo (D-11, D-12)."""
    return por_resolver.listar(
        s,
        cuenta_id=cuenta_id,
        aviso=aviso,
        posicion=posicion,
        limite=limite,
        permisos=permisos_de(p.roles),
        hoy=_hoy(),
    )


@router.get(
    "/tarifas/asignacion/opciones",
    response_model=list[OpcionTarifaOut],
    dependencies=[Depends(requiere_permiso("precios.resolver"))],
)
def opciones_de_asignacion(cuenta_id: uuid.UUID, s: SesionDep) -> list[OpcionTarifaOut]:
    """Las tarifas que se les pueden asignar a los envíos de la cuenta (D-05)."""
    return asignacion.opciones(s, cuenta_id, hoy=_hoy())


@router.post(
    "/tarifas/asignacion/efecto",
    response_model=EfectoAsignacionOut,
    dependencies=[Depends(requiere_permiso("precios.resolver"))],
)
def efecto_de_la_asignacion(datos: EfectoAsignacionIn, s: SesionDep) -> EfectoAsignacionOut:
    """El precio que tomaría el envío, o el total de los de la cuenta. No escribe: no lleva
    `Idempotency-Key`."""
    return asignacion.ver_efecto(s, datos.alcance, datos.tarifa_id, hoy=_hoy())


@router.post("/tarifas/asignacion", response_model=AsignacionTarifaOut)
def asignar_tarifa(
    datos: AsignacionTarifaIn, p: PrincipalResuelveDep, s: SesionDep, clave: ClaveIdempotencia
) -> AsignacionTarifaOut:
    """Asigna la tarifa a un envío sin precio o a todos los de la cuenta, en una transacción (D-12). 409 sin
    cambiar nada si el efecto ya no es el de `huella`."""
    asignacion.excluir_de(s, datos.alcance)  # antes de buscar la clave, como en `_escribir`

    def _ejecutar() -> dict[str, Any]:
        salida = asignacion.asignar(
            s,
            datos.alcance,
            datos.tarifa_id,
            motivo=datos.motivo,
            huella_vista=datos.huella,
            hoy=_hoy(),
            actor_id=uuid.UUID(p.user_id),
        )
        return salida.model_dump(mode="json")

    respuesta = idempotente(
        s,
        ambito=f"tarifas:{p.org_id or 'lucg'}",
        clave=clave,
        cuerpo={"asignacion": datos.model_dump(mode="json")},
        ejecutar=_ejecutar,
    )
    return AsignacionTarifaOut.model_validate(respuesta)


@router.get("/tarifas/{tarifa_id}", response_model=TarifaDetalleOut)
def obtener_tarifa(tarifa_id: uuid.UUID, p: PrincipalVeDep, s: SesionDep) -> TarifaDetalleOut:
    """Una tarifa con sus cambios y lo que esta persona puede hacer con ella."""
    return consulta.detalle(s, tarifa_id, p, hoy=_hoy())


@router.patch("/tarifas/{tarifa_id}", response_model=TarifaCuentaOut)
def editar_tarifa_programada(
    tarifa_id: uuid.UUID, datos: TarifaEdicionIn, p: PrincipalEditaDep, s: SesionDep, clave: ClaveIdempotencia
) -> TarifaCuentaOut:
    """Reemplaza la fecha, los valores y las excepciones de una tarifa que aún no empieza. 409 si ya empezó
    o si otra persona la cambió después de `revision_vista`."""
    vigencia.excluir_de(s, tarifa_id)
    return _escribir(
        p,
        s,
        clave,
        {"tarifa_id": str(tarifa_id)},
        datos,
        lambda: vigencia.editar_programada(
            s,
            tarifa_id,
            datos,
            revision_vista=datos.revision_vista,
            hoy=_hoy(),
            actor_id=uuid.UUID(p.user_id),
        ),
    )


@router.post(
    "/tarifas/{tarifa_id}/correccion/efecto",
    response_model=EfectoCorreccionOut,
    dependencies=[Depends(requiere_permiso("tarifas.editar"))],
)
def efecto_de_la_correccion(
    tarifa_id: uuid.UUID, datos: EfectoCorreccionIn, s: SesionDep
) -> EfectoCorreccionOut:
    """Qué cambiaría al corregir la tarifa con esos valores (D-09). No escribe: no lleva `Idempotency-Key`."""
    return correccion.ver_efecto(s, tarifa_id, datos, hoy=_hoy())


@router.post("/tarifas/{tarifa_id}/correccion", response_model=TarifaCuentaOut)
def corregir_tarifa_cuenta(
    tarifa_id: uuid.UUID,
    datos: CorreccionTarifaIn,
    p: PrincipalEditaDep,
    s: SesionDep,
    clave: ClaveIdempotencia,
) -> TarifaCuentaOut:
    """Corrige una tarifa que ya empezó y recalcula sus envíos, en una transacción. 409 sin cambiar nada si
    otra persona la cambió después de `revision_vista` o si el efecto ya no es el de `huella`."""
    vigencia.excluir_de(s, tarifa_id)
    return _escribir(
        p,
        s,
        clave,
        {"correccion_de": str(tarifa_id)},
        datos,
        lambda: correccion.corregir(
            s,
            tarifa_id,
            datos,
            motivo=datos.motivo,
            huella_vista=datos.huella,
            revision_vista=datos.revision_vista,
            hoy=_hoy(),
            actor_id=uuid.UUID(p.user_id),
        ),
    )
