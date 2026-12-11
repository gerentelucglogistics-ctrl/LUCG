"""Resolvedor único del escáner (R10, D-08): cualquier referencia escaneada lleva a un envío.

Busca por niveles (etiqueta LUCG, guía LUCG, código de bulto, referencia externa) y se detiene en el primero
con coincidencias. Dentro del nivel deduplica por envío: uno ⇒ ENCONTRADO; varios ⇒ AMBIGUO sin elegir.
La RLS de la sesión decide qué envíos ve cada cuenta; el filtro `cuenta_id` explícito solo se agrega si llega.
Solo igualdad exacta con parámetros enlazados: los comodines (`%`, `_`) no tienen significado.

Nivel etiqueta (D-07, D-08 de 2.4): un valor con forma `LUCG000000123-02` se busca por la guía del envío y la
posición del bulto en `relacion_bultos` (derivado: no se guarda nada). Excluye las cuentas con conector (IMILE
se escanea con su propio código). Si ningún bulto calza, siguen los niveles de siempre: un código de cuenta
antiguo con la misma forma se sigue encontrando por bulto o referencia.

`identificar_bulto` (2.5) es el par por bulto para bodega e inventario: devuelve un bulto único o un resultado
terminal (AMBIGUO, LEER_CODIGO_BULTO, AGOTADO, NO_ENCONTRADO); `resolver_referencia` deduplica por envío.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import Row, TextClause, text
from sqlalchemy.orm import Session

from app.modules.cuentas.servicio import PREDICADO_CONECTOR
from app.modules.envios.errores import ReferenciaInvalida
from app.modules.envios.esquemas import MAX_REFERENCIA
from app.modules.envios.estados import TERMINALES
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


# --- identificar un bulto (bodega e inventario; D-02, D-03, D-04 de 2.5) ------------------------------

ResultadoTerminal = Literal["AMBIGUO", "LEER_CODIGO_BULTO", "AGOTADO", "NO_ENCONTRADO"]

_TERMINALES = sorted(e.value for e in TERMINALES)
# Un bulto con su envío, su cuenta y su relación (si la tiene; IMILE nunca). Sin fila en relacion_bultos el
# envío cuenta como de código propio (D-02: el bulto IMILE trae su guía como código). `vigente`: el envío no
# es terminal; `admite_etiqueta`: la cuenta no tiene conector (ADR-027, nada de IMILE se reetiqueta).
_BULTO = f"""
    select b.id as bulto_id, b.envio_id, e.cuenta_id, c.nombre as cuenta_nombre, e.guia_lucg, b.codigo,
      rb.posicion, coalesce(rb.codigo_propio, true) as codigo_propio,
      (select count(*) from app.bultos x where x.envio_id = b.envio_id) as total_bultos,
      b.estado::text as estado, b.custodia_tipo::text as custodia_tipo, b.custodia_id,
      e.estado_operativo::text <> all(:terminales) as vigente,
      not ({PREDICADO_CONECTOR}) as admite_etiqueta
    from app.bultos b
    join app.envios e on e.id = b.envio_id
    join app.cuentas c on c.id = e.cuenta_id
    left join app.relacion_bultos rb on rb.bulto_id = b.id
"""  # noqa: S608
_LIMITE = f" limit {MAX_CANDIDATOS + 1}"
_BULTO_POR_ETIQUETA = text(
    _BULTO + f" where e.guia_lucg = :g and rb.posicion = :p and not ({PREDICADO_CONECTOR})"
)
# Los vigentes primero: si hay más de MAX_CANDIDATOS homónimos, los terminales son los que se pierden.
_BULTOS_POR_CODIGO = text(_BULTO + " where b.codigo = :v order by vigente desc, e.guia_lucg, b.id" + _LIMITE)
_BULTOS_DE_ENVIOS = text(
    _BULTO + " where b.envio_id = any(:envios) order by e.guia_lucg, b.codigo, b.id" + _LIMITE
)
_BULTOS_DE_ENVIO = text(_BULTO + " where b.envio_id = :e order by b.codigo, b.id")
_ENVIO = "select e.id, e.estado_operativo::text <> all(:terminales) as vigente from app.envios e"
_ENVIOS_POR_NIVEL: tuple[tuple[Nivel, TextClause], ...] = (
    ("guia_lucg", text(_ENVIO + " where e.guia_lucg = :v")),  # guía única: a lo sumo uno
    (
        "referencia",
        text(
            _ENVIO + " where e.id in (select r.envio_id from app.referencias_externas r where r.valor = :v)"  # noqa: S608
            " order by vigente desc, e.guia_lucg" + _LIMITE
        ),
    ),
)


@dataclass(frozen=True)
class BultoIdentificado:
    bulto_id: uuid.UUID
    envio_id: uuid.UUID
    cuenta_id: uuid.UUID
    guia_lucg: str
    codigo: str
    posicion: int | None  # en relacion_bultos; None si el bulto no llegó por una relación (IMILE)
    total_bultos: int
    estado: str
    custodia_tipo: str
    custodia_id: uuid.UUID | None
    nivel: Nivel  # cómo se identificó: etiqueta, código de bulto, guía LUCG o referencia


@dataclass(frozen=True)
class CandidatoBulto:
    bulto_id: uuid.UUID
    envio_id: uuid.UUID
    guia_lucg: str
    cuenta_id: uuid.UUID
    cuenta_nombre: str
    posicion: int | None
    admite_etiqueta: bool  # la cuenta no tiene conector: se le puede imprimir la etiqueta LUCG (D-04)


@dataclass(frozen=True)
class Terminal:
    """Lo leído no señala un bulto único; quien llama no escribe nada."""

    resultado: ResultadoTerminal
    candidatos: tuple[CandidatoBulto, ...] = ()


def _uuid(valor: object) -> uuid.UUID:
    return uuid.UUID(str(valor))


def _identificado(f: Row[Any], nivel: Nivel) -> BultoIdentificado:
    return BultoIdentificado(
        bulto_id=_uuid(f.bulto_id),
        envio_id=_uuid(f.envio_id),
        cuenta_id=_uuid(f.cuenta_id),
        guia_lucg=f.guia_lucg,
        codigo=f.codigo,
        posicion=None if f.posicion is None else int(f.posicion),
        total_bultos=int(f.total_bultos),
        estado=f.estado,
        custodia_tipo=f.custodia_tipo,
        custodia_id=None if f.custodia_id is None else _uuid(f.custodia_id),
        nivel=nivel,
    )


def _ambiguo(filas: Sequence[Row[Any]]) -> Terminal:
    candidatos = tuple(
        CandidatoBulto(
            bulto_id=_uuid(f.bulto_id),
            envio_id=_uuid(f.envio_id),
            guia_lucg=f.guia_lucg,
            cuenta_id=_uuid(f.cuenta_id),
            cuenta_nombre=f.cuenta_nombre,
            posicion=None if f.posicion is None else int(f.posicion),
            admite_etiqueta=bool(f.admite_etiqueta),
        )
        for f in filas[:MAX_CANDIDATOS]
    )
    return Terminal("AMBIGUO", candidatos)


def _vigentes(filas: Sequence[Row[Any]]) -> Sequence[Row[Any]]:
    """Entre varias coincidencias cuentan solo las de envíos vigentes; si ninguno lo es, todas."""
    if len(filas) <= 1:
        return filas
    return [f for f in filas if f.vigente] or filas


def _del_envio(
    s: Session,
    envio_id: object,
    nivel: Nivel,
    params: dict[str, object],
    admite: frozenset[str],
    excluir: frozenset[uuid.UUID],
    elegir_por_guia: bool,
) -> BultoIdentificado | Terminal:
    """El bulto que señala la guía o la referencia de un envío (D-03; criterio de D-05 de 2.3)."""
    bultos = s.execute(_BULTOS_DE_ENVIO, {**params, "e": envio_id}).all()
    if not bultos:
        return Terminal("NO_ENCONTRADO")
    if len(bultos) == 1:
        return _identificado(bultos[0], nivel)
    if not elegir_por_guia or any(f.codigo_propio for f in bultos):
        # Cada caja trae su rótulo, o quien llama no admite elegir una (conteo, HI-01 de 2.5): leer la guía o
        # la referencia no dice cuál está.
        return Terminal("LEER_CODIGO_BULTO")
    for f in bultos:  # ya en orden (codigo, id)
        if f.estado in admite and _uuid(f.bulto_id) not in excluir:
            return _identificado(f, nivel)
    return Terminal("AGOTADO")


def identificar_bulto(
    s: Session,
    valor: str,
    *,
    admite: frozenset[str],
    excluir: frozenset[uuid.UUID] = frozenset(),
    elegir_por_guia: bool = True,
) -> BultoIdentificado | Terminal:
    """El bulto único que señala lo leído en bodega o inventario, o por qué no hay uno (nunca adivina).

    Contexto interno, sin filtro de cuenta (la RLS decide qué se ve). Por niveles, en orden:
    1. Etiqueta LUCG `guía-NN` de una cuenta sin conector: el bulto de esa posición; nunca AMBIGUO.
    2. Código de bulto: uno ⇒ ese bulto (IMILE: su guía, D-02); varios ⇒ solo cuentan los de envíos
       vigentes; si siguen siendo varios, AMBIGUO con un candidato por bulto (D-04).
    3. Guía LUCG y 4. referencia externa: de varios envíos vigentes ⇒ AMBIGUO; de un envío con un bulto ⇒
       ese bulto; con varios bultos de código propio (o sin relación, como IMILE) ⇒ LEER_CODIGO_BULTO; sin
       código propio ⇒ el primero por (codigo, id) con estado en `admite` y fuera de `excluir`, o AGOTADO
       (P1 de ADR-028); con `elegir_por_guia=False` (el conteo, que certifica presencia caja por caja) ⇒
       LEER_CODIGO_BULTO: hay que leer la etiqueta LUCG del bulto.
    Vacío, más largo que LONGITUD_MAXIMA o sin coincidencias ⇒ NO_ENCONTRADO.
    """
    v = valor.strip()
    if not v or len(v) > LONGITUD_MAXIMA:
        return Terminal("NO_ENCONTRADO")
    params: dict[str, object] = {"v": v, "conector": _CONECTOR_SIN_ETIQUETA, "terminales": _TERMINALES}

    if (leida := leer_etiqueta(v)) is not None:
        guia, posicion = leida
        f = s.execute(_BULTO_POR_ETIQUETA, {**params, "g": guia, "p": posicion}).first()
        if f is not None:
            return _identificado(f, "etiqueta")

    por_codigo = _vigentes(s.execute(_BULTOS_POR_CODIGO, params).all())
    if len(por_codigo) == 1:
        return _identificado(por_codigo[0], "bulto")
    if por_codigo:
        return _ambiguo(por_codigo)

    for nivel, sql in _ENVIOS_POR_NIVEL:
        envios = _vigentes(s.execute(sql, params).all())
        if len(envios) == 1:
            return _del_envio(s, envios[0].id, nivel, params, admite, excluir, elegir_por_guia)
        if envios:
            ids = [_uuid(f.id) for f in envios[:MAX_CANDIDATOS]]
            return _ambiguo(s.execute(_BULTOS_DE_ENVIOS, {**params, "envios": ids}).all())
    return Terminal("NO_ENCONTRADO")
