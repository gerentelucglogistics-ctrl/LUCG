"""Lecturas de las tarifas de cuenta y del precio de un envío (fase 5.1).

El día es el de Bogotá y lo entrega quien llama.
"""

import uuid
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.permisos import permisos_de
from app.modules.cuentas.errores import CuentaNoEncontrada
from app.modules.envios.estados import EstadoOperativo, devuelto_completo
from app.modules.tarifas.calculo import exceso, lineas
from app.modules.tarifas.errores import TarifaCuentaNoEncontrada
from app.modules.tarifas.esquemas import (
    AccionTarifa,
    CambioDestinoOut,
    CambioDestinoPrecioOut,
    CambioDevolucionOut,
    CambioFechaOut,
    CambioPesoOut,
    CambioPrecioOut,
    CambioValorOut,
    CampoTarifa,
    DestinoPrecioOut,
    DestinoTarifaOut,
    DevolucionPrecioOut,
    EstadoTarifa,
    LineaPrecioOut,
    ListaDelPrecioOut,
    PanelTarifasOut,
    PrecioEnvioOut,
    RedondeoPrecioOut,
    RevisionTarifaOut,
    SituacionTarifa,
    TarifaCuentaOut,
    TarifaDelPrecioOut,
    TarifaDetalleOut,
    TarifaResumenOut,
)
from app.modules.tarifas.por_resolver import ASIGNABLE, FILTRO_SIN_TARIFA, MOTIVO_SIN_TARIFA, PENDIENTE
from app.modules.tarifas.precios import RENGLON_CONGELA
from app.modules.tarifas.vigencia import fecha_minima

_CUENTA = text("select tipo::text from app.cuentas where id = :c")
_UNA = text(
    "select t.id, t.cuenta_id, c.nombre as cuenta_nombre, t.servicio, s.nombre as servicio_nombre,"
    " t.vigente_desde, t.vigente_hasta, t.revision_actual"
    " from app.tarifas_cuenta t join app.servicios s on s.codigo = t.servicio"
    " left join app.cuentas c on c.id = t.cuenta_id where t.id = :t"
)
_HISTORIAL = text(
    "select t.id, t.vigente_desde, t.vigente_hasta, v.base,"
    " (select count(*) from app.tarifa_valores x where x.revision_id = r.id"
    "   and x.municipio_codigo is not null) as excepciones,"
    " (select max(x.creado_en) from app.tarifa_revisiones x where x.tarifa_id = t.id"
    "   and x.tipo = 'CORREGIDA') as corregida_en"
    " from app.tarifas_cuenta t"
    " join app.tarifa_revisiones r on r.tarifa_id = t.id and r.numero = t.revision_actual"
    " join app.tarifa_valores v on v.revision_id = r.id and v.municipio_codigo is null"
    " where t.cuenta_id is not distinct from cast(:c as uuid) order by t.vigente_desde desc"
)
#: Los de todas las revisiones; en cada una, primero el de todos los destinos.
VALORES_DE_REVISION = text(
    "select r.numero, v.municipio_codigo, m.nombre as municipio, v.zona_id, z.nombre as zona, v.base,"
    " v.kilos_incluidos, v.kilo_adicional, v.bulto_adicional, v.devolucion"
    " from app.tarifa_revisiones r join app.tarifa_valores v on v.revision_id = r.id"
    " left join app.municipios m on m.codigo = v.municipio_codigo"
    " left join app.zonas z on z.id = v.zona_id"
    " where r.tarifa_id = :t and (cast(:n as int) is null or r.numero = :n)"
    " order by r.numero, m.nombre nulls first, z.nombre nulls first"
)
_REVISIONES = text(
    "select r.numero, r.tipo, u.nombre as autor, r.creado_en, r.motivo, r.envios_cambiados"
    " from app.tarifa_revisiones r join app.usuarios u on u.id = r.creado_por"
    " where r.tarifa_id = :t order by r.numero"
)
# La revisión no guarda la fecha: el movimiento de una programada está en la auditoría de su edición.
_FECHAS = text(
    "select cast(valor_nuevo ->> 'revision' as int) as numero, valor_anterior ->> 'vigente_desde' as antes,"
    " valor_nuevo ->> 'vigente_desde' as despues"
    " from app.auditoria where accion = 'TARIFA_EDITADA' and objeto_id = :t"
)
_HAY_GENERAL = text(
    "select exists (select 1 from app.tarifas_cuenta where cuenta_id is null and vigente_desde <= :hoy"
    " and (vigente_hasta is null or vigente_hasta >= :hoy))"
)
# Los mismos que cuenta «Precios por resolver» con esa cuenta y ese aviso.
_SIN_TARIFA = text(f"select count(*){FILTRO_SIN_TARIFA}").bindparams(aviso="SIN_TARIFA")
_USAN_LA_GENERAL = text(
    "select count(*) from app.cuentas c where c.tipo <> 'ALIADO' and c.estado = 'ACTIVA'"
    " and not exists (select 1 from app.tarifas_cuenta t where t.cuenta_id = c.id"
    "   and t.vigente_desde <= :hoy and (t.vigente_hasta is null or t.vigente_hasta >= :hoy))"
)
_DESTINOS = text(
    "select m.codigo as municipio_codigo, m.nombre as municipio, z.id as zona_id, z.nombre as zona"
    " from app.municipios m cross join lateral ("
    "   select null::uuid as id, null::text as nombre"
    "   union all select x.id, x.nombre from app.zonas x where x.municipio_codigo = m.codigo and x.activo"
    "     and (select count(*) from app.zonas y where y.municipio_codigo = m.codigo and y.activo) > 1) z"
    " where m.activo order by m.nombre, z.nombre nulls first"
)
#: Código de cada valor y su columna, en el orden de la tabla de valores.
_CAMPOS: tuple[tuple[CampoTarifa, str], ...] = (
    ("BASE", "base"),
    ("KILOS_INCLUIDOS", "kilos_incluidos"),
    ("KILO_ADICIONAL", "kilo_adicional"),
    ("BULTO_ADICIONAL", "bulto_adicional"),
    ("DEVOLUCION", "devolucion"),
)


def _estado(f: RowMapping, hoy: date) -> EstadoTarifa:
    if f["vigente_desde"] > hoy:
        return "PROGRAMADA"
    if f["vigente_hasta"] is not None and f["vigente_hasta"] < hoy:
        return "CERRADA"
    return "VIGENTE"


def _leer(s: Session, tarifa_id: uuid.UUID, hoy: date) -> dict[str, Any]:
    """La tarifa con los valores de su revisión actual."""
    fila = s.execute(_UNA, {"t": tarifa_id}).mappings().one_or_none()
    if fila is None:  # no existe o la RLS no la deja ver
        raise TarifaCuentaNoEncontrada()
    general, *excepciones = s.execute(
        VALORES_DE_REVISION, {"t": tarifa_id, "n": fila["revision_actual"]}
    ).mappings()
    return dict(fila) | {
        "estado": _estado(fila, hoy),
        "valores": dict(general),
        "excepciones": [dict(e) for e in excepciones],
    }


def obtener(s: Session, tarifa_id: uuid.UUID, *, hoy: date) -> TarifaCuentaOut:
    return TarifaCuentaOut.model_validate(_leer(s, tarifa_id, hoy))


# --- panel de una cuenta o de la general --------------------------------------------------------------


def _situacion(s: Session, tipo: str | None, con_tarifa: bool, hoy: date) -> SituacionTarifa:
    """`tipo` nulo es la general. Un aliado nunca usa la general (D-05)."""
    if con_tarifa:
        return "CON_TARIFA"
    if tipo == "ALIADO":
        return "ALIADO_SIN_TARIFA"
    if tipo is not None and s.execute(_HAY_GENERAL, {"hoy": hoy}).scalar_one():
        return "USA_GENERAL"
    return "SIN_GENERAL"


def panel(s: Session, cuenta_id: uuid.UUID | None, *, hoy: date) -> PanelTarifasOut:
    """Situación, tarifa vigente e historial de la cuenta o, con `cuenta_id` nulo, de la general."""
    tipo: str | None = None
    if cuenta_id is not None:
        tipo = s.execute(_CUENTA, {"c": cuenta_id}).scalar_one_or_none()
        if tipo is None:
            raise CuentaNoEncontrada()
    historial = [
        TarifaResumenOut(**f, estado=_estado(f, hoy))
        for f in s.execute(_HISTORIAL, {"c": cuenta_id}).mappings()
    ]
    vigente = next((t.id for t in historial if t.estado == "VIGENTE"), None)
    es_general = cuenta_id is None
    return PanelTarifasOut(
        situacion=_situacion(s, tipo, vigente is not None, hoy),
        envios_sin_tarifa=None if es_general else s.execute(_SIN_TARIFA, {"cuenta": cuenta_id}).scalar_one(),
        cuentas_que_la_usan=s.execute(_USAN_LA_GENERAL, {"hoy": hoy}).scalar_one() if es_general else None,
        fecha_minima=fecha_minima(s, cuenta_id, hoy=hoy),
        vigente=obtener(s, vigente, hoy=hoy) if vigente else None,
        historial=historial,
    )


# --- detalle con sus revisiones -------------------------------------------------------------------------


def _valores_cambiados(
    previo: Mapping[Any, Any] | None, nuevo: Mapping[Any, Any] | None
) -> list[CambioValorOut]:
    """Los valores distintos; todos si el destino es nuevo o se quitó."""
    todos = previo is None or nuevo is None
    pares = [(campo, previo and previo[col], nuevo and nuevo[col]) for campo, col in _CAMPOS]
    return [CambioValorOut(campo=c, antes=a, despues=d) for c, a, d in pares if todos or a != d]


def comparar_valores(
    antes: Sequence[Mapping[Any, Any]], despues: Sequence[Mapping[Any, Any]]
) -> list[CambioDestinoOut]:
    """Lo que cambió entre los valores de dos revisiones: todos los destinos y después por nombre."""
    previos, nuevos = (
        {(f["municipio_codigo"], f["zona_id"]): f for f in filas} for filas in (antes, despues)
    )
    cambios: list[CambioDestinoOut] = []
    for destino, fila in (previos | nuevos).items():
        previo, nuevo = previos.get(destino), nuevos.get(destino)
        if valores := _valores_cambiados(previo, nuevo):
            cambios.append(
                CambioDestinoOut(
                    municipio=fila["municipio"],
                    zona=fila["zona"],
                    tipo="NUEVO" if previo is None else "QUITADO" if nuevo is None else "CAMBIADO",
                    valores=valores,
                )
            )
    return sorted(cambios, key=lambda c: (c.municipio or "", c.zona or ""))


def _revisiones(s: Session, tarifa_id: uuid.UUID) -> list[RevisionTarifaOut]:
    filas = s.execute(_REVISIONES, {"t": tarifa_id}).mappings().all()
    valores: dict[int, list[RowMapping]] = {f["numero"]: [] for f in filas}
    for v in s.execute(VALORES_DE_REVISION, {"t": tarifa_id, "n": None}).mappings():
        valores[v["numero"]].append(v)
    fechas: dict[int, CambioFechaOut] = {}
    if any(f["tipo"] == "EDITADA" for f in filas):
        fechas = {
            f["numero"]: CambioFechaOut(antes=f["antes"], despues=f["despues"])
            for f in s.execute(_FECHAS, {"t": tarifa_id}).mappings()
            if f["antes"] != f["despues"]
        }
    salidas = []
    previos: list[RowMapping] | None = None
    for f in filas:
        actuales = valores[f["numero"]]
        cambios = [] if previos is None else comparar_valores(previos, actuales)
        salidas.append(RevisionTarifaOut(**f, vigente_desde=fechas.get(f["numero"]), cambios=cambios))
        previos = actuales
    return salidas[::-1]


def detalle(s: Session, tarifa_id: uuid.UUID, principal: Principal, *, hoy: date) -> TarifaDetalleOut:
    """La tarifa con lo que esta persona puede hacer con ella y todos sus cambios."""
    tarifa = _leer(s, tarifa_id, hoy)
    programada = tarifa["estado"] == "PROGRAMADA"
    acciones: list[AccionTarifa] = []
    if "tarifas.editar" in permisos_de(principal.roles):
        acciones = ["EDITAR" if programada else "CORREGIR"]
    minima = fecha_minima(s, tarifa["cuenta_id"], hoy=hoy, excluir_tarifa=tarifa_id) if programada else None
    return TarifaDetalleOut.model_validate(
        tarifa
        | {
            "acciones_permitidas": acciones,
            "fecha_minima": minima,
            "revisiones": _revisiones(s, tarifa_id),
        }
    )


def destinos(s: Session) -> list[DestinoTarifaOut]:
    """Cada municipio activo y, solo si tiene varias zonas activas, sus zonas (D-03)."""
    return [DestinoTarifaOut.model_validate(dict(f)) for f in s.execute(_DESTINOS).mappings()]


# --- precio de un envío -----------------------------------------------------------------------------------

_PRECIO = text(
    f"select p.situacion_precio, case when p.situacion_precio = 'SIN_TARIFA' then {MOTIVO_SIN_TARIFA} end"  # noqa: S608
    f" as motivo, {PENDIENTE} and {ASIGNABLE} as asignable,"
    " p.total, p.base, p.kilos_incluidos, p.kilo_adicional,"
    " p.kilos_adicionales, p.bulto_adicional, p.bultos_adicionales, p.fecha_aceptacion, p.fecha_provisional,"
    " p.sin_peso, p.peso_kg, p.devolucion, p.tarifa_id, p.valores_id, t.cuenta_id is null as general,"
    " t.vigente_desde, m.nombre as municipio, z.nombre as zona, li.clase as clase_en_lista, li.periodo,"
    " li.cuenta_id as cuenta_de_lista,"
    " array(select b.estado::text from app.bultos b where b.envio_id = p.envio_id) as bultos"
    " from app.precios_envio p join app.envios e on e.id = p.envio_id"
    " join app.cuentas c on c.id = p.cuenta_id"
    " left join lateral (select l.clase, l.cuenta_id, x.periodo from app.lista_facturable_envios l"
    "   join app.listas_facturables x on x.id = l.lista_id"
    f"  where l.envio_id = e.id and {RENGLON_CONGELA} order by l.cobrado desc, x.periodo desc limit 1)"
    "   li on true"
    " left join app.tarifas_cuenta t on t.id = p.tarifa_id"
    " left join app.tarifa_valores v on v.id = p.valores_id"
    " left join app.municipios m on m.codigo = v.municipio_codigo"
    " left join app.zonas z on z.id = v.zona_id"
    " where p.envio_id = :e"
)

# Los montos y los ids están en el JSON de cada fila; el peso se convierte aquí para no pasar por `float`.
_CAMBIOS = text(
    "select h.causa, h.motivo, h.creado_en, u.nombre as autor,"
    " cast(h.antes ->> 'total' as bigint) as antes, cast(h.despues ->> 'total' as bigint) as despues,"
    " h.antes is null as es_el_primero,"
    " cast(h.antes ->> 'peso_kg' as numeric(10, 3)) as peso_antes,"
    " cast(h.despues ->> 'peso_kg' as numeric(10, 3)) as peso_despues,"
    " cast(h.antes ->> 'devolucion' as bigint) as devolucion_antes,"
    " cast(h.despues ->> 'devolucion' as bigint) as devolucion_despues,"
    " va.municipio_codigo as municipio_codigo_antes, vd.municipio_codigo as municipio_codigo_despues,"
    " va.zona_id as zona_id_antes, vd.zona_id as zona_id_despues,"
    " ma.nombre as municipio_antes, za.nombre as zona_antes,"
    " md.nombre as municipio_despues, zd.nombre as zona_despues"
    " from app.precios_envio_historial h"
    " left join app.usuarios u on u.id = h.actor_id"
    " left join app.tarifa_valores va on va.id = cast(h.antes ->> 'valores_id' as uuid)"
    " left join app.municipios ma on ma.codigo = va.municipio_codigo"
    " left join app.zonas za on za.id = va.zona_id"
    " left join app.tarifa_valores vd on vd.id = cast(h.despues ->> 'valores_id' as uuid)"
    " left join app.municipios md on md.codigo = vd.municipio_codigo"
    " left join app.zonas zd on zd.id = vd.zona_id"
    " where h.envio_id = :e order by h.creado_en desc, h.id desc"
)
_ENTREGADO = EstadoOperativo.ENTREGADO.value
_DEVUELTO = EstadoOperativo.DEVUELTO_REMITENTE.value


def _lineas(f: RowMapping) -> list[LineaPrecioOut]:
    if f["total"] is None:
        return []
    sumandos = lineas(
        f["base"], f["kilos_adicionales"], f["kilo_adicional"], f["bultos_adicionales"], f["bulto_adicional"]
    )
    return [LineaPrecioOut.model_validate(x, from_attributes=True) for x in sumandos if x.subtotal]


def _redondeo(f: RowMapping) -> RedondeoPrecioOut | None:
    if not f["kilos_adicionales"]:  # sin precio, sin kilo adicional o dentro de los incluidos
        return None
    kilos = exceso(f["peso_kg"], f["kilos_incluidos"])
    if kilos == f["kilos_adicionales"]:
        return None
    return RedondeoPrecioOut(peso_kg=f["peso_kg"], exceso_kg=kilos, cobrados=f["kilos_adicionales"])


def _devolucion(f: RowMapping) -> DevolucionPrecioOut | None:
    """Mira los bultos como la lista de facturables: solo se cobra la devolución si todos terminaron, alguno
    volvió y ninguno se entregó. Si ya se cobró lo contrario en una lista confirmada, no dice nada."""
    estados = f["bultos"]
    if f["total"] is None or _DEVUELTO not in estados:
        return None
    parcial = _ENTREGADO in estados
    if not parcial and not devuelto_completo(estados):
        return None
    if f["clase_en_lista"] is not None and (f["clase_en_lista"] == "FACTURABLE") is not parcial:
        return None
    if parcial:
        return DevolucionPrecioOut(caso="ENTREGA_PARCIAL", valor=None)
    if f["devolucion"] is None:
        return DevolucionPrecioOut(caso="DEVOLUCION_SIN_COBRO", valor=None)
    return DevolucionPrecioOut(caso="DEVOLUCION_COBRADA", valor=f["devolucion"])


def _cambio_de_precio(f: RowMapping) -> CambioPrecioOut:
    peso = destino = devolucion = None
    if not f["es_el_primero"] and f["peso_antes"] != f["peso_despues"]:
        peso = CambioPesoOut(antes=f["peso_antes"], despues=f["peso_despues"])
    if f["antes"] is not None and f["despues"] is not None:
        previo = (f["municipio_codigo_antes"], f["zona_id_antes"])
        if previo != (f["municipio_codigo_despues"], f["zona_id_despues"]):
            destino = CambioDestinoPrecioOut(
                antes=DestinoPrecioOut(municipio=f["municipio_antes"], zona=f["zona_antes"]),
                despues=DestinoPrecioOut(municipio=f["municipio_despues"], zona=f["zona_despues"]),
            )
        if f["devolucion_antes"] != f["devolucion_despues"]:
            devolucion = CambioDevolucionOut(antes=f["devolucion_antes"], despues=f["devolucion_despues"])
    return CambioPrecioOut(
        causa=f["causa"],
        antes=f["antes"],
        despues=f["despues"],
        peso=peso,
        destino=destino,
        devolucion=devolucion,
        motivo=f["motivo"],
        autor=f["autor"],
        creado_en=f["creado_en"],
    )


def precio_de_envio(
    s: Session, envio_id: uuid.UUID, *, hoy: date, asigna_tarifa: bool
) -> PrecioEnvioOut | None:
    """El precio guardado del envío y sus cambios; None si no tiene fila. No mira permisos: quien llama lo
    hace solo con `tarifas.ver` (D-16) y dice si la persona tiene `precios.resolver`."""
    f = s.execute(_PRECIO, {"e": envio_id, "hoy": hoy}).mappings().one_or_none()
    if f is None:
        return None
    tarifa = None
    if f["tarifa_id"] is not None:
        destino = DestinoPrecioOut(municipio=f["municipio"], zona=f["zona"]) if f["valores_id"] else None
        tarifa = TarifaDelPrecioOut(
            id=f["tarifa_id"], general=f["general"], vigente_desde=f["vigente_desde"], destino=destino
        )
    lista = None
    if f["periodo"] is not None:
        lista = ListaDelPrecioOut(periodo=f["periodo"], cuenta_id=f["cuenta_de_lista"])
    return PrecioEnvioOut(
        situacion=f["situacion_precio"],
        motivo=f["motivo"],
        total=f["total"],
        lineas=_lineas(f),
        kilos_incluidos=f["kilos_incluidos"] if f["kilo_adicional"] else None,
        tarifa=tarifa,
        aceptado_el=f["fecha_aceptacion"],
        provisional=f["fecha_provisional"],
        sin_peso=f["sin_peso"],
        redondeo=_redondeo(f),
        devolucion=_devolucion(f),
        lista=lista,
        acciones_permitidas=["ASIGNAR"] if asigna_tarifa and f["asignable"] else [],
        historial=[_cambio_de_precio(x) for x in s.execute(_CAMBIOS, {"e": envio_id}).mappings()],
    )
