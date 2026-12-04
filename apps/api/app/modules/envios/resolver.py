"""Resolvedor único del escáner (R10, D-08): cualquier referencia escaneada lleva a un envío.

Busca por niveles (guía LUCG, código de bulto, referencia externa) y se detiene en el primero con
coincidencias. Dentro del nivel deduplica por envío: uno ⇒ ENCONTRADO; varios ⇒ AMBIGUO sin elegir.
La RLS de la sesión decide qué envíos ve cada cuenta; el filtro `cuenta_id` explícito solo se agrega si llega.
Solo igualdad exacta con parámetros enlazados: los comodines (`%`, `_`) no tienen significado.
"""

import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.errores import ReferenciaInvalida
from app.modules.envios.esquemas import MAX_REFERENCIA

Resultado = Literal["ENCONTRADO", "AMBIGUO", "NO_ENCONTRADO"]
Nivel = Literal["guia_lucg", "bulto", "referencia"]

LONGITUD_MAXIMA = MAX_REFERENCIA  # la misma con que se validan referencias y bultos al guardarlos
# Tope de candidatos de un AMBIGUO; se pide uno más para saber si hubo más (`truncado`).
MAX_CANDIDATOS = 50

# Cada nivel devuelve envíos distintos con su cuenta, guía y estado. Los fragmentos son constantes.
_NIVELES: tuple[tuple[Nivel, str], ...] = (
    (
        "guia_lucg",
        "select e.id, e.cuenta_id, e.guia_lucg, e.estado_operativo from app.envios e where e.guia_lucg = :v",
    ),
    (
        "bulto",
        "select distinct e.id, e.cuenta_id, e.guia_lucg, e.estado_operativo"
        " from app.bultos b join app.envios e on e.id = b.envio_id where b.codigo = :v",
    ),
    (
        "referencia",
        "select distinct e.id, e.cuenta_id, e.guia_lucg, e.estado_operativo"
        " from app.referencias_externas r join app.envios e on e.id = r.envio_id where r.valor = :v",
    ),
)
_FILTRO_CUENTA = " and e.cuenta_id = :c"
_ORDEN = f" order by e.guia_lucg limit {MAX_CANDIDATOS + 1}"


@dataclass(frozen=True)
class Candidato:
    envio_id: uuid.UUID
    cuenta_id: uuid.UUID
    guia_lucg: str
    estado_operativo: str


@dataclass(frozen=True)
class Resolucion:
    resultado: Resultado
    nivel: Nivel | None
    candidatos: tuple[Candidato, ...]
    truncado: bool = False  # True si había más de MAX_CANDIDATOS y solo se devuelven los primeros


def _normalizar(valor: str) -> str:
    v = valor.strip()
    if not v or len(v) > LONGITUD_MAXIMA:
        raise ReferenciaInvalida(LONGITUD_MAXIMA)
    return v


def resolver_referencia(s: Session, valor: str, cuenta_id: uuid.UUID | None = None) -> Resolucion:
    v = _normalizar(valor)
    params: dict[str, object] = {"v": v}
    filtro = ""
    if cuenta_id is not None:
        params["c"] = cuenta_id
        filtro = _FILTRO_CUENTA
    for nivel, sql in _NIVELES:
        filas = s.execute(text(sql + filtro + _ORDEN), params).all()
        if filas:
            candidatos = tuple(
                Candidato(
                    uuid.UUID(str(f.id)), uuid.UUID(str(f.cuenta_id)), f.guia_lucg, str(f.estado_operativo)
                )
                for f in filas[:MAX_CANDIDATOS]
            )
            resultado: Resultado = "ENCONTRADO" if len(filas) == 1 else "AMBIGUO"
            return Resolucion(resultado, nivel, candidatos, truncado=len(filas) > MAX_CANDIDATOS)
    return Resolucion("NO_ENCONTRADO", None, ())
