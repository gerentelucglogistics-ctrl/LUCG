"""Borrador de la lista de facturables de una cuenta y un mes (D-10..D-13, D-15 de 4.2, ADR-036; D-13, D-15 y
D-20 de 5.1, ADR-040 §11).

`panorama` lee una vez todo lo que la cuenta tiene sin confirmar y le asigna su mes destino; `lista_de` arma
la de un mes. Solo lectura y bajo la RLS de la sesión: ni escribe eventos ni pasa envíos a PREFACTURADO.

- Un hecho DEVUELTO_REMITENTE nunca es facturable, aunque un contrato viejo lo diga (D-12).
- Los motivos de «Por revisar» son códigos; el texto libre de la CORRECCION no sale.
- Un hecho con una fecha que no es creíble (`meses.mes_del_hecho`) ni suma ni va a devueltos: sale en «Por
  revisar» del mes en que se registró. Ninguna fila cae en un mes inválido.
- El valor es el precio guardado con el envío: aquí no se calcula. Un devuelto suma solo si su tarifa cobra la
  devolución, y un envío se cobra una sola vez, como entrega o como devolución.
- «Por revisar» no repite en otra lista la misma terna (envío, motivo, evento) de una confirmada.
"""

import uuid
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.modules.devoluciones.motivos import describir_motivo
from app.modules.envios.estados import TERMINALES, EstadoOperativo, TipoEvento, devuelto_completo
from app.modules.envios.intentos import politicas_de
from app.modules.envios.pasos import (
    EventoHistoria,
    Historia,
    HistoriaNoDerivable,
    Paso,
    facturable_por_fecha,
    hecho_facturable,
    leer_historias,
    pasos,
)
from app.modules.liquidacion.calculo import fecha_bogota, periodo_de
from app.modules.reportes.contenido import CuentaReporte
from app.modules.reportes.contenido_facturables import (
    CodigoRevision,
    ContenidoConValores,
    DevueltoConValor,
    FacturableConValor,
    FilaPorRevisar,
    MunicipioConValor,
    TotalesConValores,
    sumar_valores,
    texto_kilos,
)
from app.modules.reportes.meses import mes_de, mes_del_hecho, mes_destino, ultimo_dia
from app.modules.tarifas.calculo import lineas

_DEVUELTO = EstadoOperativo.DEVUELTO_REMITENTE

_CUENTA = text("select id, nombre from app.cuentas where id = :cuenta")
# Solo lo que se usa: el contenido entero de cada mes confirmado puede pesar varios MB.
_LISTAS = text(
    "select periodo, contenido -> 'totales' -> 'envios' as envios, contenido -> 'por_revisar' as por_revisar"
    " from app.listas_facturables where cuenta_id = :cuenta"
)
# Candidatos: lo facturable o devuelto que no está en una lista, y lo ya cobrado en una, como entrega o como
# devolución, que se corrigió. Una lista solo congela hechos vigentes: si hoy uno está deshecho, al confirmar
# no se vio la corrección. No se comparan las horas: una transacción simultánea pudo terminar después con una
# anterior.
# `terminales` va como parámetro. Con `listado_en`, solo lo que está en la lista de ese mes.
_CANDIDATOS = text(
    "select e.id, e.guia_lucg, coalesce(m.nombre, '') as municipio,"
    " (select min(r.valor) from app.referencias_externas r"
    "   where r.envio_id = e.id and r.tipo <> 'captura') as referencia,"
    " f.periodo as periodo_listado, coalesce(f.hecho_en, d.hecho_en) as listado_hecho_en,"
    " d.envio_id is not null as devuelto_listado,"
    " case when d.cobrado then d.periodo end as devolucion_cobrada_en"
    " from app.envios e"
    " left join app.municipios m on m.codigo = e.municipio_codigo"
    " left join (select x.envio_id, x.hecho_en, l.periodo"
    "   from app.lista_facturable_envios x join app.listas_facturables l on l.id = x.lista_id"
    "   where x.cuenta_id = :cuenta and x.clase = 'FACTURABLE') f on f.envio_id = e.id"
    " left join (select x.envio_id, x.hecho_en, x.cobrado, l.periodo"
    "   from app.lista_facturable_envios x join app.listas_facturables l on l.id = x.lista_id"
    "   where x.cuenta_id = :cuenta and x.clase = 'DEVUELTO') d on d.envio_id = e.id"
    " where e.cuenta_id = :cuenta"
    " and (cast(:listado_en as text) is null or e.id in (select x.envio_id"
    "   from app.lista_facturable_envios x join app.listas_facturables l on l.id = x.lista_id"
    "   where l.cuenta_id = :cuenta and l.periodo = :listado_en)) and ("
    "  (f.envio_id is null"
    "    and not (d.envio_id is not null and e.estado_operativo = 'DEVUELTO_REMITENTE')"
    "    and (e.estado_facturacion <> 'NO_FACTURABLE' or ("
    "      exists (select 1 from app.bultos b where b.envio_id = e.id and b.estado = 'DEVUELTO_REMITENTE')"
    "      and not exists (select 1 from app.bultos b where b.envio_id = e.id"
    "        and b.estado::text <> all(:terminales)))))"
    "  or ((f.envio_id is not null or d.cobrado)"
    "    and exists (select 1 from app.eventos v where v.envio_id = e.id"
    "    and v.tipo = 'CORRECCION' and v.payload ->> 'estado_destino' is not null)))"
)
# El motivo de la decisión vigente de devolver (ADR-035 §2); un retorno sin decisión no lo tiene.
_MOTIVOS = text(
    "select d.envio_id, d.motivo_origen, coalesce(cn.codigo, m.codigo) as codigo,"
    " coalesce(cn.nombre, m.nombre) as nombre, coalesce(cn.alias, '{}') as alias"
    " from app.devoluciones d"
    " left join app.causas_novedad cn on cn.codigo = d.causa_codigo"
    " left join app.motivos_devolucion m on m.codigo = d.motivo_codigo"
    " where d.envio_id = any(:envios) and d.estado <> 'CANCELADA'"
    " order by d.decidido_en, d.id"
)

_PRECIOS = text(
    "select envio_id, total, base, kilos_adicionales, kilo_adicional, bultos_adicionales, bulto_adicional,"
    " devolucion, peso_kg, sin_peso from app.precios_envio where envio_id = any(:envios)"
)


@dataclass(frozen=True)
class Panorama:
    """Lo que la cuenta tiene sin confirmar, por mes destino. `confirmados`: mes → envíos facturables de su
    lista; `corregidos`: los cobrados en una lista confirmada (`periodo_listado`) cuya entrega o devolución se
    deshizo después."""

    cuenta: CuentaReporte
    hoy: date
    confirmados: Mapping[str, int]
    facturable_en: Callable[[date], str]
    facturables: Mapping[str, list[FacturableConValor]]
    por_revisar: Mapping[str, list[FilaPorRevisar]]
    devueltos: Mapping[str, list[DevueltoConValor]]
    corregidos: tuple[FilaPorRevisar, ...]


@dataclass(frozen=True)
class MesFacturables:
    periodo: str
    estado: Literal["BORRADOR", "CONFIRMADA"]
    facturables: int


@dataclass(frozen=True)
class MesesFacturables:
    periodo_inicial: str
    meses: tuple[MesFacturables, ...]


@dataclass(frozen=True)
class _Envio:
    """Lo que un candidato aporta antes de saber sus intentos y su motivo de devolución."""

    fila: RowMapping
    bultos: int
    entregados: int
    devuelto_completo: bool
    facturable: Paso | None
    devolucion: Paso | None


def _devueltos(estados: tuple[Any, ...]) -> int:
    return sum(b.estado is _DEVUELTO for b in estados)


def _completo(estados: tuple[Any, ...]) -> bool:
    return devuelto_completo([b.estado for b in estados])


def _devolucion(ps: tuple[Paso, ...]) -> Paso | None:
    """El último paso que devolvió un bulto, si todos terminaron y alguno quedó devuelto."""
    final = ps[-1].despues.bultos
    if not _devueltos(final) or any(b.estado not in TERMINALES for b in final):
        return None
    return next((p for p in reversed(ps) if _devueltos(p.despues.bultos) > _devueltos(p.antes.bultos)), None)


def _devolucion_deshecha(ps: tuple[Paso, ...]) -> Paso | None:
    """La CORRECCION con la que el envío dejó de contar como devuelto, si sigue así. Puede ser de otro bulto:
    un siniestrado que aparece."""
    if _completo(ps[-1].despues.bultos):
        return None
    return next(
        (
            p
            for p in reversed(ps)
            if p.evento.tipo is TipoEvento.CORRECCION
            and _completo(p.antes.bultos)
            and not _completo(p.despues.bultos)
        ),
        None,
    )


class _Borrador:
    """Acumula las filas de `panorama`."""

    def __init__(
        self,
        confirmados: Mapping[str, int],
        informados: set[tuple[str, str, str]],
        facturable_en: Callable[[date], str],
    ) -> None:
        self.confirmados = confirmados
        self.facturable_en = facturable_en
        self.informados = informados
        self.envios: list[_Envio] = []
        self.por_revisar: defaultdict[str, list[FilaPorRevisar]] = defaultdict(list)
        self.corregidos: list[FilaPorRevisar] = []

    def destino(self, p: Paso | EventoHistoria) -> str:
        """El mes de lista de un evento: el de su hecho o, si no es creíble, el de su registro."""
        registrado = p.evento.hora_servidor
        return mes_destino(mes_del_hecho(p.hecho_en, registrado) or mes_de(registrado), self.confirmados)

    def revisar(
        self,
        f: RowMapping,
        motivo: CodigoRevision,
        evento_id: uuid.UUID,
        periodo: str,
        **datos: Any,
    ) -> FilaPorRevisar:
        fila = FilaPorRevisar(
            envio_id=f["id"],
            guia_lucg=f["guia_lucg"],
            referencia=f["referencia"],
            motivo=motivo,
            evento_id=evento_id,
            **datos,
        )
        if (str(f["id"]), motivo.value, str(evento_id)) not in self.informados:
            self.por_revisar[periodo].append(fila)
        return fila

    def clasificar(self, f: RowMapping, h: Historia) -> None:
        if not h.eventos:
            return
        try:
            ps = pasos(h, self.facturable_en)
        except HistoriaNoDerivable:
            ultimo = max(h.eventos, key=lambda x: (x.evento.hora_servidor, x.evento.id))
            motivo = CodigoRevision.HISTORIA_NO_LEGIBLE
            self.revisar(f, motivo, ultimo.evento.id, self.destino(ultimo))
            return
        hecho = hecho_facturable(ps)
        listado = f["periodo_listado"]
        vigente = hecho.paso if hecho.paso and hecho.paso.evento_facturable != _DEVUELTO else None
        devolucion = None if vigente or f["devuelto_listado"] else _devolucion(ps)
        cobrada_en = f["devolucion_cobrada_en"]
        if vigente and cobrada_en:
            self.revisar(
                f,
                CodigoRevision.YA_COBRADO_EN_OTRA_LISTA,
                vigente.evento.id,
                self.destino(vigente),
                hecho_en=vigente.hecho_en,
                periodo_listado=cobrada_en,
            )
        facturable = None if listado or cobrada_en else vigente

        if cobrado_en := listado or cobrada_en:
            c = None
            if listado:
                c = hecho.correccion
            elif not vigente:
                c = _devolucion_deshecha(ps)
            if c:
                self.corregidos.append(
                    self.revisar(
                        f,
                        CodigoRevision.CORREGIDO_TRAS_CONFIRMAR,
                        c.evento.id,
                        mes_destino(cobrado_en, self.confirmados),
                        hecho_en=f["listado_hecho_en"],
                        corregido_en=c.hecho_en,
                        periodo_listado=cobrado_en,
                    )
                )
        elif not vigente and not devolucion and hecho.deshecho and hecho.correccion:
            estado = EstadoOperativo(hecho.deshecho.evento_facturable)
            if estado is not _DEVUELTO:
                self.revisar(
                    f,
                    CodigoRevision.HECHO_CORREGIDO,
                    hecho.correccion.evento.id,
                    self.destino(hecho.deshecho),
                    hecho_en=hecho.deshecho.hecho_en,
                    corregido_en=hecho.correccion.hecho_en,
                    estado_corregido=estado,
                )

        p = facturable or devolucion  # nunca los dos
        if p and mes_del_hecho(p.hecho_en, p.evento.hora_servidor) is None:
            self.revisar(
                f, CodigoRevision.FECHA_NO_CREIBLE, p.evento.id, self.destino(p), hecho_en=p.hecho_en
            )
        elif p:
            final = ps[-1].despues.bultos
            entregados = sum(b.estado is EstadoOperativo.ENTREGADO for b in final)
            completo = _completo(final)
            self.envios.append(_Envio(f, len(h.bultos), entregados, completo, facturable, devolucion))


def _valor_facturable(precio: Mapping[str, Any]) -> dict[str, Any]:
    """Los sumandos guardados con el envío; sin total, todos nulos y la marca «sin tarifa»."""
    total = precio.get("total")
    campos: dict[str, Any] = dict.fromkeys(
        ("base", "kilos_adicionales", "bultos_adicionales", "valor_kilos", "valor_bultos")
    )
    if total is not None:
        kilos, bultos = precio["kilos_adicionales"] or 0, precio["bultos_adicionales"] or 0
        base, por_kilos, por_bultos = lineas(
            precio["base"], kilos, precio["kilo_adicional"], bultos, precio["bulto_adicional"]
        )
        campos = {
            "base": base.subtotal,
            "kilos_adicionales": kilos,
            "bultos_adicionales": bultos,
            "valor_kilos": por_kilos.subtotal,
            "valor_bultos": por_bultos.subtotal,
        }
    return campos | {
        "peso_kg": texto_kilos(precio.get("peso_kg")),
        "valor": total,
        "sin_peso": precio.get("sin_peso", False),
        "sin_tarifa": total is None,
    }


def _valor_devuelto(precio: Mapping[str, Any], *, con_entrega: bool) -> dict[str, Any]:
    """D-13: la devolución que trae su tarifa. No lleva valor ni aviso si el envío ya se cobró como entrega o
    si tiene un bulto entregado (D-20)."""
    return {
        "peso_kg": texto_kilos(precio.get("peso_kg")),
        "valor": None if con_entrega else precio.get("devolucion"),
        "sin_tarifa": not con_entrega and precio.get("total") is None,
    }


def _clasificar(s: Session, cuenta_id: uuid.UUID, *, listado_en: str | None = None) -> _Borrador:
    """Los candidatos de la cuenta, clasificados. Con `listado_en`, solo los de la lista de ese mes, y
    de ellos solo sirve `corregidos`: no se leen las listas, que deciden el mes destino y lo ya informado."""
    listas = [] if listado_en else s.execute(_LISTAS, {"cuenta": cuenta_id}).mappings().all()
    confirmados = {x["periodo"]: x["envios"] for x in listas}
    informados = {(r["envio_id"], r["motivo"], r["evento_id"]) for x in listas for r in x["por_revisar"]}
    candidatos = {
        f["id"]: f
        for f in s.execute(
            _CANDIDATOS,
            {
                "cuenta": cuenta_id,
                "terminales": [e.value for e in TERMINALES],
                "listado_en": listado_en,
            },
        ).mappings()
    }
    b = _Borrador(confirmados, informados, facturable_por_fecha(s, cuenta_id))
    for h in leer_historias(s, list(candidatos)):
        b.clasificar(candidatos[h.envio_id], h)
    return b


def panorama(s: Session, cuenta_id: uuid.UUID) -> Panorama:
    """Todas las filas de la cuenta sin confirmar, ya con su mes destino, más los corregidos después de
    confirmar. La cuenta debe existir y ser visible."""
    cuenta = CuentaReporte.model_validate(dict(s.execute(_CUENTA, {"cuenta": cuenta_id}).mappings().one()))
    b = _clasificar(s, cuenta_id)

    ahora = datetime.now(UTC)
    ids = [e.fila["id"] for e in b.envios]
    intentos = politicas_de(s, ids, ahora)
    motivos = {
        m["envio_id"]: describir_motivo(m["motivo_origen"], m["codigo"], m["nombre"], m["alias"]).nombre
        for m in s.execute(_MOTIVOS, {"envios": ids}).mappings()
    }
    # Sin fila (la completa el worker) va sin valor y «sin tarifa».
    precios: dict[uuid.UUID, dict[str, Any]] = {
        x["envio_id"]: dict(x) for x in s.execute(_PRECIOS, {"envios": ids}).mappings()
    }

    facturables: defaultdict[str, list[FacturableConValor]] = defaultdict(list)
    devueltos: defaultdict[str, list[DevueltoConValor]] = defaultdict(list)
    for e in b.envios:
        precio = precios.get(e.fila["id"], {})
        comun: dict[str, Any] = {
            "envio_id": e.fila["id"],
            "guia_lucg": e.fila["guia_lucg"],
            "referencia": e.fila["referencia"],
            "municipio": e.fila["municipio"],
            "intentos": intentos[e.fila["id"]].usados,
        }
        if e.facturable:
            periodo = b.destino(e.facturable)
            facturables[periodo].append(
                FacturableConValor(
                    **comun,
                    **_valor_facturable(precio),
                    hecho_en=e.facturable.hecho_en,
                    de_periodo_anterior=mes_de(e.facturable.hecho_en) < periodo,
                    bultos_totales=e.bultos,
                    bultos_entregados=e.entregados,
                )
            )
        if e.devolucion:
            periodo = b.destino(e.devolucion)
            devueltos[periodo].append(
                DevueltoConValor(
                    **comun,
                    **_valor_devuelto(
                        precio, con_entrega=not e.devuelto_completo or e.fila["periodo_listado"] is not None
                    ),
                    hecho_en=e.devolucion.hecho_en,
                    de_periodo_anterior=mes_de(e.devolucion.hecho_en) < periodo,
                    motivo=motivos.get(e.fila["id"]),
                    bultos=e.bultos,
                )
            )
    return Panorama(
        cuenta,
        fecha_bogota(ahora),
        b.confirmados,
        b.facturable_en,
        dict(facturables),
        dict(b.por_revisar),
        dict(devueltos),
        tuple(b.corregidos),
    )


def corregidos_de(s: Session, cuenta_id: uuid.UUID, periodo: str) -> tuple[FilaPorRevisar, ...]:
    """Los `corregidos` de la lista de un mes, sin repasar lo que la cuenta tiene pendiente."""
    b = _clasificar(s, cuenta_id, listado_en=periodo)
    return tuple(f for f in b.corregidos if f.periodo_listado == periodo)


def meses_por_cobrar(p: Panorama) -> list[str]:
    """Los meses sin confirmar con algo que cobrar, una entrega o una devolución con valor, en orden. Son los
    que se pueden confirmar, los que bloquean a los siguientes y aquellos en que abre la pantalla."""
    con_devolucion = {m for m, filas in p.devueltos.items() if any(f.valor is not None for f in filas)}
    return sorted(p.facturables.keys() | con_devolucion)


def lista_de(p: Panorama, periodo: str) -> ContenidoConValores:
    """La lista en borrador de un mes sin confirmar; las cifras se cuentan de las filas.

    `evento_facturable` = el del contrato del último día del mes, o de hoy si el mes no ha terminado.
    """
    facturables = p.facturables.get(periodo, [])
    por_revisar = p.por_revisar.get(periodo, [])
    devueltos = p.devueltos.get(periodo, [])
    entregas = sumar_valores(f.valor for f in facturables)
    devoluciones = sumar_valores(f.valor for f in devueltos)
    municipios: defaultdict[str, list[FacturableConValor]] = defaultdict(list)
    for f in facturables:
        municipios[f.municipio].append(f)
    return ContenidoConValores(
        cuenta=p.cuenta,
        periodo=periodo,
        evento_facturable=EstadoOperativo(p.facturable_en(min(ultimo_dia(periodo), p.hoy))),
        totales=TotalesConValores(
            envios=len(facturables),
            bultos_totales=sum(f.bultos_totales for f in facturables),
            bultos_entregados=sum(f.bultos_entregados for f in facturables),
            de_periodo_anterior=sum(f.de_periodo_anterior for f in facturables),
            por_revisar=len(por_revisar),
            devueltos=len(devueltos),
            total=sumar_valores((entregas, devoluciones)),
            total_entregas=entregas,
            total_devoluciones=devoluciones,
            devueltos_cobrados=sum(f.valor is not None for f in devueltos),
            sin_tarifa=sum(f.sin_tarifa for f in facturables) + sum(f.sin_tarifa for f in devueltos),
            sin_peso=sum(f.sin_peso for f in facturables),
        ),
        por_municipio=[
            MunicipioConValor(
                municipio=nombre,
                envios=len(filas),
                bultos_entregados=sum(f.bultos_entregados for f in filas),
                valor_entregas=sumar_valores(f.valor for f in filas),
            )
            for nombre, filas in municipios.items()
        ],
        facturables=facturables,
        por_revisar=por_revisar,
        devueltos=devueltos,
    )


def calcular_lista(s: Session, cuenta_id: uuid.UUID, periodo: str) -> ContenidoConValores:
    return lista_de(panorama(s, cuenta_id), periodo)


def meses(s: Session, cuenta_id: uuid.UUID, *, ahora: datetime) -> MesesFacturables:
    """Los meses confirmados, los que tienen algo por confirmar y el actual, en orden. `periodo_inicial`: el
    primero con algo que cobrar o, si no hay, el actual de Bogotá."""
    p = panorama(s, cuenta_id)
    actual = periodo_de(fecha_bogota(ahora))
    periodos = {actual, *p.confirmados, *p.facturables, *p.por_revisar, *p.devueltos}
    return MesesFacturables(
        periodo_inicial=next(iter(meses_por_cobrar(p)), actual),
        meses=tuple(
            MesFacturables(m, "CONFIRMADA", p.confirmados[m])
            if m in p.confirmados
            else MesFacturables(m, "BORRADOR", len(p.facturables.get(m, [])))
            for m in sorted(periodos)
        ),
    )
