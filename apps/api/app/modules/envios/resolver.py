"""Resolvedor único del escáner (R10, D-08): cualquier referencia escaneada lleva a un envío.

Busca por niveles (etiqueta LUCG, guía LUCG, código de bulto, referencia externa) y se detiene en el primero
con coincidencias. Dentro del nivel deduplica por envío: uno ⇒ ENCONTRADO; varios ⇒ AMBIGUO sin elegir.
La RLS de la sesión decide qué envíos ve cada cuenta; el filtro `cuenta_id` explícito solo se agrega si llega.
Solo igualdad exacta con parámetros enlazados: los comodines (`%`, `_`) no tienen significado.

Nivel etiqueta (D-07, D-08 de 2.4): un valor con forma `LUCG000000123-02` se busca por la guía del envío y la
posición del bulto en `relacion_bultos` (derivado: no se guarda nada). Excluye las cuentas con conector (IMILE
se escanea con su propio código). Si ningún bulto calza, siguen los niveles de siempre: un código de cuenta
antiguo con la misma forma se sigue encontrando por bulto o referencia.
"""

import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.cuentas.servicio import PREDICADO_CONECTOR
from app.modules.envios.errores import ReferenciaInvalida
from app.modules.envios.esquemas import MAX_REFERENCIA
from app.modules.etiquetas.codigo import leer_etiqueta

Resultado = Literal["ENCONTRADO", "AMBIGUO", "NO_ENCONTRADO"]
Nivel = Literal["etiqueta", "guia_lucg", "bulto", "referencia"]

LONGITUD_MAXIMA = MAX_REFERENCIA  # la misma con que se validan referencias y bultos al guardarlos
# Tope de candidatos de un AMBIGUO; se pide uno más para saber si hubo más (`truncado`).
MAX_CANDIDATOS = 50
# Conector cuyas cuentas nunca resuelven por etiqueta LUCG (D-08).
_CONECTOR_SIN_ETIQUETA = "IMILE"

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
# Guía única y (envio_id, posicion) único (0019): a lo sumo una fila. Solo compone constantes de módulo.
_ETIQUETA = f"""
    select e.id, e.cuenta_id, e.guia_lucg, e.estado_operativo, rb.bulto_id, rb.posicion
    from app.envios e
    join app.relacion_bultos rb on rb.envio_id = e.id
    join app.cuentas c on c.id = e.cuenta_id
    where e.guia_lucg = :g and rb.posicion = :p and not ({PREDICADO_CONECTOR})
"""  # noqa: S608
_FILTRO_CUENTA = " and e.cuenta_id = :c"
_ORDEN = f" order by e.guia_lucg limit {MAX_CANDIDATOS + 1}"


@dataclass(frozen=True)
class Candidato:
    envio_id: uuid.UUID
    cuenta_id: uuid.UUID
    guia_lucg: str
    estado_operativo: str
    # Solo en el nivel etiqueta: el bulto que identifica la etiqueta y su posición en el envío.
    bulto_id: uuid.UUID | None = None
    posicion: int | None = None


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


def _por_etiqueta(s: Session, v: str, cuenta_id: uuid.UUID | None) -> Resolucion | None:
    """ENCONTRADO por etiqueta si `v` tiene la forma y un bulto la calza; si no, None (siguen los niveles)."""
    leida = leer_etiqueta(v)
    if leida is None:
        return None
    guia, posicion = leida
    params: dict[str, object] = {"g": guia, "p": posicion, "conector": _CONECTOR_SIN_ETIQUETA}
    sql = _ETIQUETA
    if cuenta_id is not None:
        params["c"] = cuenta_id
        sql += _FILTRO_CUENTA
    f = s.execute(text(sql), params).first()
    if f is None:
        return None
    candidato = Candidato(
        uuid.UUID(str(f.id)),
        uuid.UUID(str(f.cuenta_id)),
        f.guia_lucg,
        str(f.estado_operativo),
        uuid.UUID(str(f.bulto_id)),
        int(f.posicion),
    )
    return Resolucion("ENCONTRADO", "etiqueta", (candidato,))


def resolver_referencia(s: Session, valor: str, cuenta_id: uuid.UUID | None = None) -> Resolucion:
    v = _normalizar(valor)
    if (por_etiqueta := _por_etiqueta(s, v, cuenta_id)) is not None:
        return por_etiqueta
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
