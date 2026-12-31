"""Lectura de un envío con su historia (D-16, D-03; R11).

Solo lectura y siempre en la sesión con el contexto del usuario: la RLS decide qué ve cada cuenta. Un envío
que no existe o que la RLS oculta es el mismo `EnvioNoEncontrado` (404 uniforme, no 403; T-01.1-29).

Todo sale de UNA sentencia: en READ COMMITTED cada sentencia toma su propia instantánea, y con varias la
proyección del envío y la lista de eventos podían venir de momentos distintos (code-review ola 6). La RLS
aplica igual dentro de las subconsultas.

La devolución (fase 4.1; D-05, ADR-035) viaja en esa misma sentencia y solo sale con `con_devolucion`, para
quien tiene `devoluciones.ver`: la tarjeta, la marca «por devolver» y las acciones. Quién recibió y la
observación pueden llevar datos personales: solo con `con_receptor` (`devoluciones.confirmar`; ADR-035 §7).

El plazo (fase 4.3; D-14) sale de la misma sentencia más el umbral del contrato; el número de PQR sin cerrar
es una consulta aparte y solo corre con `con_pqr`; el precio (fase 5.1; D-16) es otra, con `con_precio`.
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.devoluciones.motivos import describir_motivo
from app.modules.envios.devolucion import acciones_devolucion, hay_devolvible
from app.modules.envios.errores import EnvioNoEncontrado
from app.modules.envios.esquemas import CLAVE_SERVIDOR, CLAVES_METADATOS
from app.modules.envios.estados import NO_TERMINALES, EstadoOperativo, TipoEvento
from app.modules.envios.pesos import ORIGEN_SQL, admite_corregir_peso
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.semaforo import horas_amarillo_por_cuenta, nivel_de
from app.modules.tarifas.consulta import precio_de_envio

# ADR-034 §8 (D-06): la «CORRECCION de conflicto», la entrega que el coordinador aplica desde la bandeja,
# cuenta como entrega en los lectores SQL (prueba de entrega, `entregado_en` del seguimiento). Mismo criterio
# que `derivacion.es_entrega_de_conflicto` (un `conflicto_id` JSON null no cuenta). Fragmento constante sobre
# el alias `v` de `app.eventos`; nunca lleva datos de la petición.
ES_ENTREGA_DE_CONFLICTO_SQL = (
    "(v.tipo = 'CORRECCION' and v.payload ->> 'conflicto_id' is not null"
    " and v.payload ->> 'estado_destino' = 'ENTREGADO')"
)

# Las dos fuentes de `entregado_en` (ver el docstring de `seguimiento`), sobre `app.envios e`, con
# `:entrega`, `:exito` y `:clave_servidor`. Las usan el detalle, `seguimiento` y el tablero «Operación»
# (4.3), que fecha con ellas los entregados del día.
ENTREGA_IMILE_SQL = (
    "(select min(app.hora_efectiva(v)) from app.eventos v"
    " where v.envio_id = e.id and v.tipo = cast(:entrega as app.tipo_evento)"
    " and (v.payload -> :clave_servidor -> 'conflicto') is null)"
)
ENTREGA_APP_SQL = (
    "  (select case when bool_and(x.hora is not null) then max(x.hora) end"  # noqa: S608 (constantes)
    "    from app.bultos b cross join lateral (select min(app.hora_efectiva(v)) as hora from app.eventos v"
    "     where v.envio_id = e.id and (v.bulto_id = b.id or v.bulto_id is null)"
    f"     and (v.tipo = cast(:exito as app.tipo_evento) or {ES_ENTREGA_DE_CONFLICTO_SQL})"
    "     and (v.payload -> :clave_servidor -> 'conflicto') is null) x"
    "    where b.envio_id = e.id)"
)

# Lista explícita de columnas. Sin `coordenadas`: el `point` crudo no se expone (T-01.1-31).
# Eventos en el orden de la derivación (hora_servidor, id) (D-03).
# D-15 de 2.2 (ADR-023): una custodia BODEGA con id nulo (eventos del conector anteriores a 0014) se presenta
# como la bodega principal de `app.bodegas` (por `principal`, nunca por id fijo). Solo al leer: la proyección
# y los eventos guardados no se tocan (regla 2, regla 3).
# La zona del envío (ADR-028 §1) va con su código y nombre; null si aún no se clasificó.
# La hoja vigente de cada bulto (R34, ADR-029 §2) va con número, fecha, repartidor y placa; null si no tiene.
# WR-06 de la revisión de 3.4 (reglas 5 y 8): cada INTENTO_FALLIDO lleva `causa_nombre`, la descripción
# vigente de su causa en `app.causas_novedad` (catálogo legible por LUCG y por las cuentas), para todo rol que
# ve el evento: la causa ya es visible (ADR-033 §9); la nota, las fotos y el GPS no.
# `hojas_ruta`, `repartidores` y `vehiculos` son solo internas: para un usuario de cuenta el join da null
# (RLS) y además `_vista_cuenta` la anula (T-3.1-16).
# Fase 4.1 (ADR-035): `devolucion` es la decisión más reciente no cancelada (la vigente, si la hay: mientras
# exista no se crea otra), con el motivo congelado en LOTE_DEVOLUCION y el último recibo de sus bultos. Quien
# recibió se lee del recibo, nunca del payload (C8). Las tablas son solo internas: a una cuenta no le llega.
_DETALLE = text(
    "select e.id, e.guia_lucg, e.cuenta_id, e.estado_operativo, e.custodia_tipo,"  # noqa: S608 (constantes)
    " case when e.custodia_tipo = 'BODEGA'"
    "  then coalesce(e.custodia_id, (select p.id from app.bodegas p where p.principal))"
    "  else e.custodia_id end as custodia_id,"
    " e.estado_recaudo, e.estado_facturacion, e.marcas, e.fecha_limite, e.municipio_codigo, e.creado_en,"
    f" e.valor_declarado, e.peso_kg, {ORIGEN_SQL} as peso_origen,"
    " (select json_build_object('codigo', sv.codigo, 'nombre', sv.nombre) from app.servicios sv"
    "   where sv.codigo = e.servicio) as servicio,"
    f" least({ENTREGA_IMILE_SQL}, {ENTREGA_APP_SQL}) as entregado_en,"
    " case when z.id is null then null"
    "  else json_build_object('id', z.id, 'codigo', z.codigo, 'nombre', z.nombre) end as zona,"
    " coalesce((select json_agg(json_build_object("
    "   'id', b.id, 'codigo', b.codigo, 'estado', b.estado, 'custodia_tipo', b.custodia_tipo,"
    "   'custodia_id', case when b.custodia_tipo = 'BODEGA'"
    "    then coalesce(b.custodia_id, (select p.id from app.bodegas p where p.principal))"
    "    else b.custodia_id end,"
    "   'hoja_ruta', case when h.id is null then null else json_build_object("
    "    'id', h.id, 'numero', h.numero, 'fecha', h.fecha, 'repartidor_nombre', rp.nombre,"
    "    'vehiculo_placa', vh.placa) end) order by b.codigo)"
    "  from app.bultos b left join app.hojas_ruta h on h.id = b.hoja_ruta_id"
    "  left join app.repartidores rp on rp.id = h.repartidor_id"
    "  left join app.vehiculos vh on vh.id = h.vehiculo_id"
    "  where b.envio_id = e.id), '[]'::json) as bultos,"
    " coalesce((select json_agg(json_build_object('tipo', r.tipo, 'valor', r.valor) order by r.tipo, r.valor)"
    "  from app.referencias_externas r where r.envio_id = e.id), '[]'::json) as referencias,"
    " coalesce((select json_agg(json_build_object("
    "   'id', v.id, 'tipo', v.tipo, 'actor_tipo', v.actor_tipo, 'actor_id', v.actor_id,"
    "   'bulto_id', v.bulto_id, 'hora_servidor', v.hora_servidor, 'hora_dispositivo', v.hora_dispositivo,"
    "   'ubicacion_id', v.ubicacion_id, 'dispositivo_id', v.dispositivo_id, 'payload', v.payload,"
    "   'corrige_evento_id', v.corrige_evento_id,"
    "   'causa_nombre', case when v.tipo = 'INTENTO_FALLIDO' then (select cn.nombre"
    "    from app.causas_novedad cn where cn.codigo = v.payload ->> 'causa') end,"
    "   'recibio_nombre', case when v.tipo = 'DEVUELTO' then (select rd.recibio_nombre"
    "    from app.recibos_devolucion rd where rd.id = cast(v.payload ->> 'recibo_id' as uuid)) end)"
    "  order by v.hora_servidor, v.id)"
    "  from app.eventos v where v.envio_id = e.id), '[]'::json) as eventos,"
    " (select json_build_object("
    "   'estado', d.estado, 'motivo_origen', d.motivo_origen, 'codigo', coalesce(cn.codigo, m.codigo),"
    "   'nombre', coalesce(cn.nombre, m.nombre), 'alias', coalesce(cn.alias, '{}'),"
    "   'observacion', d.observacion, 'decidido_por_nombre', u.nombre, 'decidido_en', d.decidido_en,"
    "   'lote_id', l.id, 'lote_numero', l.numero, 'salida_en', l.salida_en,"
    "   'congelado', (select json_build_object('motivo', v.payload ->> 'motivo',"
    "     'motivo_crc', v.payload ->> 'motivo_crc') from app.eventos v where v.envio_id = d.envio_id"
    "     and v.tipo = 'LOTE_DEVOLUCION' and v.payload ->> 'lote_id' = cast(d.lote_id as text) limit 1),"
    "   'recibo', (select json_build_object('recibido_por', r.recibio_nombre,"
    "     'fecha_recibo', r.fecha_recibo) from app.recibo_devolucion_bultos rb"
    "     join app.recibos_devolucion r on r.id = rb.recibo_id join app.bultos b on b.id = rb.bulto_id"
    "     where b.envio_id = d.envio_id and rb.lote_id = d.lote_id"
    "     order by r.registrado_en desc, r.id desc limit 1))"
    "  from app.devoluciones d left join app.causas_novedad cn on cn.codigo = d.causa_codigo"
    "  left join app.motivos_devolucion m on m.codigo = d.motivo_codigo"
    "  left join app.usuarios u on u.id = d.decidido_por"
    "  left join app.lotes_devolucion l on l.id = d.lote_id"
    "  where d.envio_id = e.id and d.estado <> 'CANCELADA'"
    "  order by d.estado = 'POR_DEVOLVER' desc, d.decidido_en desc, d.id limit 1) as devolucion"
    " from app.envios e left join app.zonas z on z.id = e.zona_id where e.id = :id"
)

# Solo con `pqr.ver`. SQL propio: el módulo de PQR ya depende de `envios` y no se importa desde aquí.
_PQR_SIN_CERRAR = text(
    "select count(*) from app.pqr where envio_id = :id and estado in ('ABIERTA', 'REABIERTA')"
)

# Vista para usuarios de cuenta (aliados, clientes): sin identificadores internos de LUCG (quién operó,
# con qué dispositivo, en qué ubicación, qué repartidor custodia) ni lo que agrega el servidor al payload.
_EVENTO_INTERNO = ("actor_id", "ubicacion_id", "dispositivo_id")
# ADR-029 §1 y §3: los eventos de ruta llevan ids de la operación de LUCG (hoja, vehículo, ficha y usuario del
# repartidor); son solo internos, como la hoja del bulto (CR-01 de la revisión de 3.1).
_PAYLOAD_INTERNO = (
    *CLAVES_METADATOS,
    "custodia_id",
    "hoja_ruta_id",
    "vehiculo_id",
    "repartidor_id",
    "entrega_repartidor_id",
    "entrega_id",  # enlace a la prueba de entrega, que la cuenta no ve (WR-06)
    "novedad_id",  # enlace a la prueba de la novedad, que la cuenta tampoco ve (Hallazgo 5, ADR-033 §9)
    "conflicto_id",  # enlace a la bandeja de conflictos, solo interna (ADR-034 §2)
    "lote_id",  # ids del lote y del recibo de devolución, solo internos (T-4.1-13)
    "recibo_id",
)
# IN-02 de la revisión de 3.4: los textos libres internos de la fase 3.4 (la observación del FALTANTE que
# confirma la bodega y el motivo del intento extra del coordinador) pueden nombrar al repartidor o razones
# internas; la cuenta ve el evento pero no ese texto. Igual el motivo del SINIESTRO de una devolución (4.1),
# que se guarda como `soporte`; el valor cobrado sí lo ve. Por tipo: el motivo y la observación de BLOQUEADO y
# DESBLOQUEADO (cuarentena, D-08 de 2.2) siguen como estaban.
_PAYLOAD_INTERNO_POR_TIPO: dict[str, tuple[str, ...]] = {
    "FALTANTE": ("observacion",),
    "NOVEDAD_DECISION": ("motivo",),
    "SINIESTRO": ("soporte",),
}
# D-10 (ADR-031 §6, Pitfall 3): el documento del receptor de una entrega se guarda en el payload del
# INTENTO_EXITOSO pero no sale en NINGUNA vista que muestre eventos (interna, de cuenta, custodia). Solo
# `/envios/{id}/entregas` lo devuelve, y enmascarado.
PAYLOAD_SENSIBLE = ("receptor_documento", "receptor_documento_tipo")
# WR-06 de la revisión de 3.3 (A7, ADR-031 §6 y §8): el resto de la prueba de entrega (quién recibió, notas
# del repartidor, evidencias, GPS) tampoco sale en `/envios/{id}`, que ven todos los roles con `envios.ver`
# (bodega, repartidores, usuarios de cuenta). Solo `/envios/{id}/entregas` la muestra, con `entregas.ver`
# {S, C}. En la vista interna queda `entrega_id` como enlace neutro a esa prueba.
# Hallazgo 5 de 3.4 (Pitfall 9, ADR-033 §9): lo mismo con la prueba de la novedad (INTENTO_FALLIDO): la nota,
# las fotos de la fachada y el GPS solo salen en `/envios/{id}/novedades` ({S, C}); la causa sí se ve.
PAYLOAD_PRUEBA = (
    "receptor_tipo",
    "receptor_nombre",
    "observaciones",
    "nota",
    "evidencias",
    "gps",
    "ubicacion_falta",
)
_TIPOS_CON_PRUEBA = frozenset({"INTENTO_EXITOSO", "INTENTO_FALLIDO"})


def sin_sensibles(payload: Mapping[str, Any]) -> dict[str, Any]:
    """El payload sin las claves de `PAYLOAD_SENSIBLE` (D-10)."""
    return {k: v for k, v in payload.items() if k not in PAYLOAD_SENSIBLE}


def sin_prueba(tipo: str, payload: Mapping[str, Any]) -> dict[str, Any]:
    """El payload sin el documento (D-10) y, en una entrega o una novedad, sin el resto de la prueba (WR-06,
    Hallazgo 5). Una CORRECCION con `entrega_id` (la entrega aplicada desde la bandeja, D-07, Pitfall 3 de
    3.5) lleva la misma prueba: también se quita."""
    limpio = sin_sensibles(payload)
    con_prueba = tipo in _TIPOS_CON_PRUEBA or (tipo == "CORRECCION" and payload.get("entrega_id") is not None)
    if not con_prueba:
        return limpio
    return {k: v for k, v in limpio.items() if k not in PAYLOAD_PRUEBA}


def _vista_interna(detalle: dict[str, Any]) -> dict[str, Any]:
    """Todo el detalle salvo la prueba de entrega y la de la novedad (D-10, WR-06, Hallazgo 5)."""
    return {
        **detalle,
        "eventos": [{**ev, "payload": sin_prueba(ev["tipo"], ev["payload"])} for ev in detalle["eventos"]],
    }


def _vista_cuenta(detalle: dict[str, Any]) -> dict[str, Any]:
    """Mismo esquema que la vista interna con los campos internos en null (el OpenAPI no se bifurca)."""
    return {
        **detalle,
        "custodia_id": None,
        "valor_declarado": None,
        "peso_kg": None,
        "peso_origen": None,
        "servicio": None,
        "puede_corregir_peso": False,
        "bultos": [{**b, "custodia_id": None, "hoja_ruta": None} for b in detalle["bultos"]],
        "eventos": [
            {
                **ev,
                **dict.fromkeys(_EVENTO_INTERNO),
                "payload": {
                    k: v
                    for k, v in sin_prueba(ev["tipo"], ev["payload"]).items()
                    if k not in _PAYLOAD_INTERNO and k not in _PAYLOAD_INTERNO_POR_TIPO.get(ev["tipo"], ())
                },
            }
            for ev in detalle["eventos"]
        ],
    }


def devolucion_de(fila: Mapping[str, Any]) -> dict[str, Any]:
    """La tarjeta de devolución a partir de la subconsulta `devolucion`. Con el lote cerrado, `motivo` y
    `motivo_crc` son los del evento (no cambian si se edita el catálogo); antes, `describir_motivo`."""
    d = dict(fila)
    origen, codigo, nombre, alias = (d.pop(k) for k in ("motivo_origen", "codigo", "nombre", "alias"))
    congelado, recibo = d.pop("congelado"), d.pop("recibo")
    if congelado is None:
        descrito = describir_motivo(origen, codigo, nombre, alias)
        congelado = {"motivo": descrito.nombre, "motivo_crc": descrito.crc}
    return {**d, **congelado, **(recibo or {})}


def _con_devolucion(detalle: dict[str, Any], decision: Mapping[str, Any] | None) -> dict[str, Any]:
    """Marca, acciones y tarjeta, con los bultos y la decisión de la misma sentencia. Rige como en
    `envios.devolucion`: POR_DEVOLVER y algún bulto devolvible."""
    estados = [b["estado"] for b in detalle["bultos"]]
    marcado = decision is not None and decision["estado"] == "POR_DEVOLVER" and hay_devolvible(estados)
    return {
        **detalle,
        "por_devolver": marcado,
        "acciones_devolucion": acciones_devolucion(estados, marcado),
        "devolucion": None if decision is None else devolucion_de(decision),
    }


def _sin_receptor(detalle: dict[str, Any]) -> dict[str, Any]:
    """Sin quién recibió la devolución, en la tarjeta y en la línea de eventos, ni la observación (T-4.1-12,
    T-4.1-37)."""
    tarjeta = detalle.get("devolucion")
    return {
        **detalle,
        "devolucion": tarjeta and {**tarjeta, "recibido_por": None, "observacion": None},
        "eventos": [{**ev, "recibio_nombre": None} for ev in detalle["eventos"]],
    }


def _plazo(s: Session, detalle: Mapping[str, Any], ahora: datetime | None) -> dict[str, Any]:
    """Semáforo del envío pendiente o, ya entregado, si llegó a tiempo (D-14 de 4.3). Cualquier otro estado
    terminal no tiene ninguno de los dos. El contrato solo se lee si hay un nivel que calcular."""
    estado = EstadoOperativo(detalle["estado_operativo"])
    limite = detalle["fecha_limite"]
    entregado_en = detalle["entregado_en"] if estado is EstadoOperativo.ENTREGADO else None
    nivel = None
    if ahora is not None and limite is not None and estado in NO_TERMINALES:
        cuenta = detalle["cuenta_id"]
        nivel = nivel_de(limite, horas_amarillo_por_cuenta(s, [cuenta])[cuenta], ahora)
    return {
        "nivel": nivel,
        "calculado_en": ahora,
        "entregado_en": entregado_en,
        "entregado_a_tiempo": None if entregado_en is None or limite is None else entregado_en <= limite,
    }


def obtener_envio(
    s: Session,
    envio_id: uuid.UUID,
    *,
    interno: bool = True,
    con_devolucion: bool = False,
    con_receptor: bool = False,
    ahora: datetime | None = None,
    con_pqr: bool = False,
    con_valor_declarado: bool = False,
    con_precio: bool = False,
    asigna_tarifa: bool = False,
    corrige_peso: bool = False,
) -> dict[str, Any]:
    """Envío visible en el contexto de `s`, con bultos, referencias y eventos. Si no, EnvioNoEncontrado.

    `interno=False` (usuario de cuenta) devuelve la vista reducida (`_vista_cuenta`). Ninguna de las dos
    lleva el documento del receptor (D-10) ni el resto de la prueba de entrega (WR-06).
    `con_devolucion` (quien tiene `devoluciones.ver`) agrega la devolución; sin él va en null, vacío o false.
    `con_receptor` (quien tiene `devoluciones.confirmar`) deja ver quién la recibió y su observación.
    `ahora` es la hora del semáforo; sin ella no hay `nivel` ni `calculado_en`. `con_pqr` (`pqr.ver`)
    cuenta las PQR sin cerrar, `con_valor_declarado` (`pqr.gestionar`) deja el valor declarado y
    `con_precio` (`tarifas.ver`) agrega el precio; sin ellas van en null. `asigna_tarifa`
    (`precios.resolver`) y `corrige_peso` (`envios.corregir_peso`) ofrecen esa acción si el envío la admite.
    """
    params = {
        "id": envio_id,
        "entrega": TipoEvento.IMILE_ENTREGA.value,
        "exito": TipoEvento.INTENTO_EXITOSO.value,
        "clave_servidor": CLAVE_SERVIDOR,
    }
    fila = s.execute(_DETALLE, params).mappings().one_or_none()
    if fila is None:
        raise EnvioNoEncontrado(envio_id)
    detalle = dict(fila)
    decision = detalle.pop("devolucion")
    detalle |= _plazo(s, detalle, ahora)
    if not con_valor_declarado:
        detalle["valor_declarado"] = None
    if con_pqr:
        detalle["pqr_sin_cerrar"] = s.execute(_PQR_SIN_CERRAR, {"id": envio_id}).scalar_one()
    if con_precio:
        detalle["precio"] = precio_de_envio(
            s,
            envio_id,
            hoy=(ahora or datetime.now(UTC)).astimezone(BOGOTA).date(),
            asigna_tarifa=asigna_tarifa,
        )
    detalle["puede_corregir_peso"] = corrige_peso and admite_corregir_peso(detalle["estado_operativo"])
    if con_devolucion:
        detalle = _con_devolucion(detalle, decision)
    if not (con_devolucion and con_receptor):
        detalle = _sin_receptor(detalle)
    return _vista_interna(detalle) if interno else _vista_cuenta(detalle)


# --- Lecturas tipadas de entregas IMILE para otros módulos (ADR-006) -------------------------------------
#
# Los módulos no comparten tablas: el conector IMILE (controles de calidad, 1.3) pide aquí los datos de
# envíos y eventos en vez de leerlos con SQL propio. Solo lectura (regla 3: solo `registrar_evento` escribe
# eventos) y siempre con el contexto RLS de `s`. Se excluyen los eventos con `payload._servidor.conflicto`
# (CLAVE_SERVIDOR -> 'conflicto'): son los repetidos con otra hora (Pitfall 4 de 1.2) y contarlos duplicaría
# entregas. ADR-030 §4: _servidor no implica conflicto (también lleva anotaciones del servidor, D-15 de 3.2,
# y esos eventos sí cuentan); por eso se mira la clave `conflicto` y no la presencia de `_servidor`.
# La hora de cada entrega es la hora efectiva `app.hora_efectiva(v)` (D-17 de 3.3, ADR-030 §4): la del
# teléfono salvo que el servidor la haya descartado; nunca la columna `hora_dispositivo` sola (lo vigila
# `tests/test_hora_dispositivo_cruda.py`). Los días son de America/Bogota; los límites se convierten a UTC en
# Python para usar el índice de expresión (cuenta_id, tipo, app.hora_efectiva(eventos)) de 0023
# (`eventos_cuenta_tipo_hora_efectiva`); el alias de fila `v` es el que lo activa.

# `ll`: llegadas sin conflicto del envío de cada entrega. Municipio de la primera (orden de la derivación),
# cuántas son y su mayor hora_servidor (marca de agua del recalculo, ADR-015). Un agregado sin group by
# siempre da una fila. `_MARCAS_POR_DIA` repite el mismo lateral (literal: sin SQL armado).
_ENTREGAS_DEL_DIA = text(
    "select v.id as evento_id, v.envio_id, app.hora_efectiva(v) as hora, v.payload,"
    " ll.municipio as municipio_llegada, v.hora_servidor, ll.n as llegadas, ll.marca as marca_llegadas"
    " from app.eventos v cross join lateral (select"
    "  (array_agg(l.payload ->> 'municipio_codigo' order by l.hora_servidor, l.id))[1] as municipio,"
    "  count(*) as n, max(l.hora_servidor) as marca"
    "  from app.eventos l where l.envio_id = v.envio_id and l.tipo = 'IMILE_LLEGADA'"
    "  and (l.payload -> cast(:clave as text) -> 'conflicto') is null) ll"
    " where v.cuenta_id = :c and v.tipo = 'IMILE_ENTREGA'"
    " and (v.payload -> cast(:clave as text) -> 'conflicto') is null"
    " and app.hora_efectiva(v) >= :inicio and app.hora_efectiva(v) < :fin"
    " order by app.hora_efectiva(v), v.id"
)

# Lo mismo que `marca_de(entregas_imile_del_dia(...))`, agregado en SQL por cada día pedido. Los límites
# del día de Bogotá se calculan por fila: cada día usa el índice de la hora efectiva.
_MARCAS_POR_DIA = text(
    "select d.dia, count(*) as entregas, coalesce(sum(ll.n), 0) as llegadas,"
    " max(greatest(v.hora_servidor, ll.marca)) as marca"
    " from unnest(cast(:dias as date[])) as d(dia)"
    " join app.eventos v on v.cuenta_id = :c and v.tipo = 'IMILE_ENTREGA'"
    " and (v.payload -> cast(:clave as text) -> 'conflicto') is null"
    " and app.hora_efectiva(v) >= (d.dia::timestamp at time zone 'America/Bogota')"
    " and app.hora_efectiva(v) < ((d.dia + 1)::timestamp at time zone 'America/Bogota')"
    " cross join lateral (select count(*) as n, max(l.hora_servidor) as marca"
    "  from app.eventos l where l.envio_id = v.envio_id and l.tipo = 'IMILE_LLEGADA'"
    "  and (l.payload -> cast(:clave as text) -> 'conflicto') is null) ll"
    " group by d.dia"
)

# Días de Bogotá tocados por eventos con hora_servidor >= `desde` de la cuenta: entregas recientes y
# entregas de envíos con una llegada reciente. Por cuenta (lateral sobre app.cuentas) con el índice
# (cuenta_id, tipo, hora_servidor) de 0001; una cuenta sin `desde` se revisa completa.
_DIAS_DESDE = text(
    "select c.id as cuenta_id, d.dia from app.cuentas c"
    " left join unnest(cast(:ids as uuid[]), cast(:desdes as timestamptz[])) as p(cuenta_id, desde)"
    " on p.cuenta_id = c.id"
    " cross join lateral ("
    " select (app.hora_efectiva(v) at time zone 'America/Bogota')::date as dia from app.eventos v"
    " where v.cuenta_id = c.id and v.tipo = 'IMILE_ENTREGA'"
    " and (v.payload -> cast(:clave as text) -> 'conflicto') is null"
    " and v.hora_servidor >= coalesce(p.desde, '-infinity')"
    " union"
    " select (app.hora_efectiva(v) at time zone 'America/Bogota')::date from app.eventos l"
    " join app.eventos v on v.envio_id = l.envio_id and v.tipo = 'IMILE_ENTREGA'"
    " and (v.payload -> cast(:clave as text) -> 'conflicto') is null"
    " where l.cuenta_id = c.id and l.tipo = 'IMILE_LLEGADA'"
    " and (l.payload -> cast(:clave as text) -> 'conflicto') is null"
    " and l.hora_servidor >= coalesce(p.desde, '-infinity')"
    ") d order by c.id, d.dia"
)

_DIAS_DE_ENTREGA = text(
    "select distinct (app.hora_efectiva(v) at time zone 'America/Bogota')::date as dia from app.eventos v"
    " where v.envio_id = any(:ids) and v.tipo = 'IMILE_ENTREGA'"
    " and (v.payload -> cast(:clave as text) -> 'conflicto') is null order by dia"
)

_ENTREGAS_POR_DIA = text(
    "select (app.hora_efectiva(v) at time zone 'America/Bogota')::date as dia, count(*) as n"
    " from app.eventos v"
    " where v.cuenta_id = :c and v.tipo = 'IMILE_ENTREGA'"
    " and (v.payload -> cast(:clave as text) -> 'conflicto') is null"
    " and (cast(:inicio as timestamptz) is null or app.hora_efectiva(v) >= :inicio)"
    " and (cast(:fin as timestamptz) is null or app.hora_efectiva(v) < :fin)"
    " group by dia order by dia"
)

# Liquidación (fase 1.4, ADR-006): la generación de cargos no lee eventos con SQL propio. Entregas IMILE sin
# conflicto con el DA (para la equivalencia de repartidor), el municipio de la propia entrega, el estado
# actual del envío (una entrega corregida fuera de ENTREGADO no se cobra) y si es la última entrega sin
# conflicto de su envío por (hora efectiva, id): se paga una vez por envío. `ultima` se calcula sobre
# todas las entregas del envío dentro de la ventana opcional [desde, hasta] (sin ventana, todas), antes de los
# filtros opcionales por DA o por evento.
_ENTREGAS_PARA_CARGOS = text(
    "select x.evento_id, x.envio_id, x.cuenta_id, x.hora, x.da_normalizado, x.municipio_codigo,"
    " x.estado_operativo, x.ultima from ("
    " select v.id as evento_id, v.envio_id, v.cuenta_id, app.hora_efectiva(v) as hora,"
    " v.payload ->> 'da_normalizado' as da_normalizado, v.payload ->> 'municipio_codigo' as municipio_codigo,"
    " e.estado_operativo::text as estado_operativo,"
    " row_number() over (partition by v.envio_id order by app.hora_efectiva(v) desc, v.id desc) = 1 as ultima"
    " from app.eventos v join app.envios e on e.id = v.envio_id"
    " where v.cuenta_id = :c and v.tipo = 'IMILE_ENTREGA'"
    " and (v.payload -> cast(:clave as text) -> 'conflicto') is null"
    " and (cast(:desde as timestamptz) is null or app.hora_efectiva(v) >= :desde)"
    " and (cast(:hasta as timestamptz) is null or app.hora_efectiva(v) <= :hasta)"
    " and (cast(:ids as uuid[]) is null or v.envio_id in (select w.envio_id from app.eventos w"
    "  where w.id = any(cast(:ids as uuid[]))))"
    ") x where (cast(:da as text) is null or x.da_normalizado = :da)"
    " and (cast(:ids as uuid[]) is null or x.evento_id = any(cast(:ids as uuid[])))"
    " order by x.hora, x.evento_id"
)

_ENTREGAS_POR_DA = text(
    "select v.payload ->> 'da_normalizado' as da, count(*) as n from app.eventos v"
    " where v.cuenta_id = :c and v.tipo = 'IMILE_ENTREGA'"
    " and (v.payload -> cast(:clave as text) -> 'conflicto') is null"
    " and coalesce(v.payload ->> 'da_normalizado', '') <> ''"
    " group by da order by da"
)

# Por cuenta con `exists`: usa el índice (cuenta_id, tipo, ...) en vez de recorrer todos los eventos.
_CUENTAS_CON_ENTREGAS = text(
    "select c.id from app.cuentas c where exists (select 1 from app.eventos v"
    " where v.cuenta_id = c.id and v.tipo = 'IMILE_ENTREGA'"
    " and (v.payload -> cast(:clave as text) -> 'conflicto') is null)"
    " order by c.id"
)

# Meses de Bogotá (AAAA-MM) con alguna entrega de `_ENTREGAS_PARA_CARGOS`, en las cuentas visibles.
_PERIODOS_CON_ENTREGAS = text(
    "select distinct to_char(app.hora_efectiva(v) at time zone 'America/Bogota', 'YYYY-MM')"
    " from app.eventos v join app.envios e on e.id = v.envio_id"
    " where v.tipo = 'IMILE_ENTREGA' and (v.payload -> cast(:clave as text) -> 'conflicto') is null"
)

_GUIAS_ALIADO = text(
    "select r.envio_id, min(r.valor) from app.referencias_externas r"
    " where r.envio_id = any(:ids) and r.tipo = 'guia_aliado' group by r.envio_id"
)


@dataclass(frozen=True)
class EntregaImile:
    """Un IMILE_ENTREGA sin conflicto: `hora` = hora efectiva (aware) y municipio de su primera llegada.

    `hora_servidor`, `llegadas` (llegadas sin conflicto del envío) y `marca_llegadas` (su mayor hora_servidor)
    alimentan la marca de agua del recalculo (`marca_de`).
    """

    evento_id: uuid.UUID
    envio_id: uuid.UUID
    hora: datetime
    payload: dict[str, Any]
    municipio_llegada: str | None
    hora_servidor: datetime
    llegadas: int
    marca_llegadas: datetime | None


@dataclass(frozen=True)
class MarcaEventos:
    """Marca de agua de un (cuenta, día) (ADR-015).

    Entregas sin conflicto del día, llegadas sin conflicto de esos envíos y la mayor hora_servidor entre todas
    (None sin entregas). Los eventos nunca se borran: si la marca no cambia, el cálculo del día tampoco.
    """

    entregas: int
    llegadas: int
    marca: datetime | None


def marca_de(entregas: Sequence[EntregaImile]) -> MarcaEventos:
    """Marca de agua de las entregas de un día leídas con `entregas_imile_del_dia` (misma instantánea)."""
    horas = [h for e in entregas for h in (e.hora_servidor, e.marca_llegadas) if h is not None]
    return MarcaEventos(len(entregas), sum(e.llegadas for e in entregas), max(horas, default=None))


def _inicio_utc(dia: date) -> datetime:
    """Inicio del día de Bogotá en UTC."""
    return datetime.combine(dia, time(0), BOGOTA).astimezone(UTC)


def entregas_imile_del_dia(s: Session, cuenta_id: uuid.UUID, dia: date) -> list[EntregaImile]:
    """IMILE_ENTREGA sin conflicto de la cuenta cuya hora efectiva cae en `dia` de Bogotá."""
    filas = s.execute(
        _ENTREGAS_DEL_DIA,
        {
            "c": cuenta_id,
            "clave": CLAVE_SERVIDOR,
            "inicio": _inicio_utc(dia),
            "fin": _inicio_utc(dia + timedelta(days=1)),
        },
    ).mappings()
    return [EntregaImile(**f) for f in filas]


def dias_de_entrega(s: Session, envio_ids: Sequence[uuid.UUID]) -> list[date]:
    """Días de Bogotá (distintos, ordenados) de los IMILE_ENTREGA sin conflicto de esos envíos."""
    if not envio_ids:
        return []
    filas = s.execute(_DIAS_DE_ENTREGA, {"ids": list(envio_ids), "clave": CLAVE_SERVIDOR}).scalars()
    return list(filas)


def entregas_por_dia(
    s: Session, cuenta_id: uuid.UUID, *, desde: date | None = None, hasta: date | None = None
) -> dict[date, int]:
    """Número de IMILE_ENTREGA sin conflicto por día de Bogotá, con `desde` y `hasta` incluidos."""
    filas = s.execute(
        _ENTREGAS_POR_DIA,
        {
            "c": cuenta_id,
            "clave": CLAVE_SERVIDOR,
            "inicio": None if desde is None else _inicio_utc(desde),
            "fin": None if hasta is None else _inicio_utc(hasta + timedelta(days=1)),
        },
    )
    return {dia: int(n) for dia, n in filas}


def marcas_por_dia(s: Session, cuenta_id: uuid.UUID, dias: Sequence[date]) -> dict[date, MarcaEventos]:
    """Marca de agua actual de cada día pedido; los días sin entregas no aparecen."""
    if not dias:
        return {}
    filas = s.execute(_MARCAS_POR_DIA, {"c": cuenta_id, "clave": CLAVE_SERVIDOR, "dias": list(dias)})
    return {dia: MarcaEventos(int(e), int(n), m) for dia, e, n, m in filas}


def dias_imile_desde(
    s: Session, desde_por_cuenta: Mapping[uuid.UUID, datetime]
) -> dict[uuid.UUID, list[date]]:
    """Días de Bogotá, por cuenta visible en el contexto de `s`, con entregas IMILE (sin conflicto) que tocan
    eventos de hora_servidor >= `desde` de la cuenta: la entrega misma o una llegada de su envío.

    Una cuenta fuera de `desde_por_cuenta` se revisa completa. Solo aparecen cuentas con días; días ordenados.
    """
    cuentas = list(desde_por_cuenta)
    params = {"clave": CLAVE_SERVIDOR, "ids": cuentas, "desdes": [desde_por_cuenta[c] for c in cuentas]}
    salida: dict[uuid.UUID, list[date]] = {}
    for cuenta, dia in s.execute(_DIAS_DESDE, params):
        salida.setdefault(cuenta, []).append(dia)
    return salida


def guias_aliado(s: Session, envio_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Referencia `guia_aliado` de cada envío, la menor si hay varias (los que no la tienen no aparecen)."""
    if not envio_ids:
        return {}
    filas = s.execute(_GUIAS_ALIADO, {"ids": list(envio_ids)})
    return {envio_id: valor for envio_id, valor in filas}


@dataclass(frozen=True)
class EntregaParaCargo:
    """Un IMILE_ENTREGA sin conflicto para la liquidación: `hora` = hora efectiva (aware), DA normalizado y
    municipio del payload de la entrega (None fuera de cobertura), estado actual del envío y `ultima` (es la
    última entrega sin conflicto de su envío)."""

    evento_id: uuid.UUID
    envio_id: uuid.UUID
    cuenta_id: uuid.UUID
    hora: datetime
    da_normalizado: str | None
    municipio_codigo: str | None
    estado_operativo: str
    ultima: bool


def entregas_para_cargos(
    s: Session,
    cuenta_id: uuid.UUID,
    *,
    da_normalizado: str | None = None,
    evento_ids: Sequence[uuid.UUID] | None = None,
    desde: datetime | None = None,
    hasta: datetime | None = None,
) -> list[EntregaParaCargo]:
    """IMILE_ENTREGA sin conflicto de la cuenta (solo las de un DA o las de esos eventos si se pide), en
    orden (hora, id), para generar cargos (ADR-006). Un evento con conflicto o de otra cuenta no aparece.

    Con `desde`/`hasta` solo cuentan las entregas con `hora` en esa ventana (inclusive) y `ultima` es la
    última de la ventana: el reporte de cierre de un mes no cambia con una entrega posterior al corte
    (1.5)."""
    filas = s.execute(
        _ENTREGAS_PARA_CARGOS,
        {
            "c": cuenta_id,
            "clave": CLAVE_SERVIDOR,
            "da": da_normalizado,
            "ids": None if evento_ids is None else list(evento_ids),
            "desde": desde,
            "hasta": hasta,
        },
    ).mappings()
    return [EntregaParaCargo(**f) for f in filas]


def entregas_por_da(s: Session, cuenta_id: uuid.UUID) -> dict[str, int]:
    """Número de IMILE_ENTREGA sin conflicto por DA normalizado; los DA vacíos o ausentes no aparecen."""
    filas = s.execute(_ENTREGAS_POR_DA, {"c": cuenta_id, "clave": CLAVE_SERVIDOR})
    return {da: int(n) for da, n in filas}


def cuentas_con_entregas_imile(s: Session) -> list[uuid.UUID]:
    """Cuentas visibles en el contexto de `s` con al menos un IMILE_ENTREGA sin conflicto."""
    return list(s.execute(_CUENTAS_CON_ENTREGAS, {"clave": CLAVE_SERVIDOR}).scalars())


def periodos_con_entregas_imile(s: Session) -> list[str]:
    """Meses de Bogotá (AAAA-MM) con algún IMILE_ENTREGA sin conflicto en las cuentas visibles en `s`."""
    return list(s.execute(_PERIODOS_CON_ENTREGAS, {"clave": CLAVE_SERVIDOR}).scalars())
