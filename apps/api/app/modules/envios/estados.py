"""Matriz de estados del envío, declarativa (R12, R13, R14; ADR-004).

Es la única fuente de la matriz en el código: la usan la derivación del estado y `registrar_evento`.
`FILAS` copia literalmente las dos tablas de `docs/dominio/transiciones.md` (acta firmada), en el mismo orden;
`tests/envios/test_estados_vs_doc.py` exige igualdad exacta con el documento. Lo que no está en `MATRIZ`
ni en `EVENTOS_SIN_CAMBIO` es una transición inválida.

Los casos de borde del conector no están en la matriz a propósito; los resuelve la derivación:
- IMILE_ENTREGA sobre ENTREGADO o SINIESTRADO e IMILE_LLEGADA sobre RECIBIDO_BODEGA (reingreso): conflicto
  (`MARCA_CONFLICTO`), D-12.
- IMILE_LLEGADA sobre ENTREGADO con `MARCA_SIN_LLEGADA` (llegada tardía, D-09 de 1.2): no cambia el estado,
  quita la marca y fija el plazo, sin conflicto. Sin la marca sigue siendo conflicto.
- IMILE_LLEGADA sobre GUIA_CREADA (D-10 de 1.2): conflicto hasta la fase 2.3.
- IMILE_ENTREGA sobre ENTREGADO con `MARCA_ENTREGA_PROPIA` (D-21 de 3.3, ADR-032): confirma la entrega hecha
  en la app de LUCG sin cambio ni conflicto. Sin la marca sigue siendo conflicto.
Ninguna regla depende del nombre de una cuenta (D-07 de 0.4); `IMILE_*` son solo valores del enum.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum, StrEnum
from types import MappingProxyType
from typing import Literal


class TipoCustodia(StrEnum):
    """Espejo de app.tipo_custodia (mismo orden)."""

    ALIADO = "ALIADO"
    VEHICULO_TRONCAL = "VEHICULO_TRONCAL"
    BODEGA = "BODEGA"
    REPARTIDOR = "REPARTIDOR"
    DESTINATARIO = "DESTINATARIO"
    REMITENTE = "REMITENTE"
    TRANSPORTADOR_TERCERO = "TRANSPORTADOR_TERCERO"
    NINGUNA = "NINGUNA"


class EstadoOperativo(StrEnum):
    """Espejo de app.estado_operativo (mismo orden). Lista cerrada de 21 estados (D-11)."""

    GUIA_CREADA = "GUIA_CREADA"
    PENDIENTE_RECOGIDA = "PENDIENTE_RECOGIDA"
    EN_TRANSITO_A_LUCG = "EN_TRANSITO_A_LUCG"
    RECIBIDO_BODEGA = "RECIBIDO_BODEGA"
    CON_DIFERENCIA_RECEPCION = "CON_DIFERENCIA_RECEPCION"
    DISPONIBLE_ASIGNACION = "DISPONIBLE_ASIGNACION"
    BLOQUEADO_BODEGA = "BLOQUEADO_BODEGA"
    ASIGNADO = "ASIGNADO"
    EN_PODER_REPARTIDOR = "EN_PODER_REPARTIDOR"
    EN_RUTA = "EN_RUTA"
    ENTREGADO = "ENTREGADO"
    ENTREGADO_PARCIAL = "ENTREGADO_PARCIAL"
    CON_NOVEDAD = "CON_NOVEDAD"
    REPROGRAMADO = "REPROGRAMADO"
    DEVUELTO_BODEGA = "DEVUELTO_BODEGA"
    FALTANTE = "FALTANTE"
    EN_DEVOLUCION = "EN_DEVOLUCION"
    DEVUELTO_REMITENTE = "DEVUELTO_REMITENTE"
    ENTREGADO_TRANSPORTADOR_TERCERO = "ENTREGADO_TRANSPORTADOR_TERCERO"
    SINIESTRADO = "SINIESTRADO"
    ANULADO = "ANULADO"


class EstadoRecaudo(StrEnum):
    """Espejo de app.estado_recaudo (mismo orden)."""

    NO_APLICA = "NO_APLICA"
    PENDIENTE = "PENDIENTE"
    COBRADO = "COBRADO"
    LEGALIZADO = "LEGALIZADO"
    GIRADO = "GIRADO"


class EstadoFacturacion(StrEnum):
    """Espejo de app.estado_facturacion (mismo orden)."""

    NO_FACTURABLE = "NO_FACTURABLE"
    FACTURABLE = "FACTURABLE"
    PREFACTURADO = "PREFACTURADO"
    FACTURADO = "FACTURADO"


class TipoEvento(StrEnum):
    """Espejo de app.tipo_evento (mismo orden). No se inventan tipos de evento."""

    ENVIO_CREADO = "ENVIO_CREADO"
    RELACION_IMPORTADA = "RELACION_IMPORTADA"
    RECEPCION_ESCANEO = "RECEPCION_ESCANEO"
    RECEPCION_CERRADA = "RECEPCION_CERRADA"
    DIFERENCIA_RECEPCION = "DIFERENCIA_RECEPCION"
    CLASIFICADO = "CLASIFICADO"
    BLOQUEADO = "BLOQUEADO"
    DESBLOQUEADO = "DESBLOQUEADO"
    ASIGNADO = "ASIGNADO"
    DESASIGNADO = "DESASIGNADO"
    CUSTODIA_REPARTIDOR = "CUSTODIA_REPARTIDOR"
    RUTA_INICIADA = "RUTA_INICIADA"
    INTENTO_EXITOSO = "INTENTO_EXITOSO"
    INTENTO_PARCIAL = "INTENTO_PARCIAL"
    INTENTO_FALLIDO = "INTENTO_FALLIDO"
    NOVEDAD_DECISION = "NOVEDAD_DECISION"
    REPROGRAMADO = "REPROGRAMADO"
    TRANSFERENCIA = "TRANSFERENCIA"
    RETORNO_BODEGA = "RETORNO_BODEGA"
    FALTANTE = "FALTANTE"
    LOTE_DEVOLUCION = "LOTE_DEVOLUCION"
    DEVUELTO = "DEVUELTO"
    ENTREGA_TRANSPORTADOR_TERCERO = "ENTREGA_TRANSPORTADOR_TERCERO"
    SINIESTRO = "SINIESTRO"
    ANULADO = "ANULADO"
    RECAUDO_COBRADO = "RECAUDO_COBRADO"
    RECAUDO_LEGALIZADO = "RECAUDO_LEGALIZADO"
    RECAUDO_GIRADO = "RECAUDO_GIRADO"
    CARGO_GENERADO = "CARGO_GENERADO"
    IMILE_LLEGADA = "IMILE_LLEGADA"
    IMILE_ENTREGA = "IMILE_ENTREGA"
    CORRECCION = "CORRECCION"


class ActorTipo(StrEnum):
    """Espejo de app.actor_tipo (mismo orden)."""

    USUARIO = "USUARIO"
    CONECTOR = "CONECTOR"
    SISTEMA = "SISTEMA"


_E = EstadoOperativo
TERMINALES: frozenset[EstadoOperativo] = frozenset(
    {_E.ENTREGADO, _E.DEVUELTO_REMITENTE, _E.ENTREGADO_TRANSPORTADOR_TERCERO, _E.SINIESTRADO, _E.ANULADO}
)
NO_TERMINALES: frozenset[EstadoOperativo] = frozenset(e for e in EstadoOperativo if e not in TERMINALES)

# --- presentación: nombre del estado y grupo del panel (fase 1.5; skill lucg-ui, regla 5) -------------------
# Copia de `docs/dominio/estados.md`; `tests/envios/test_grupo_panel.py` exige paridad con el documento.
# La consola recibe estos valores calculados y nunca los deriva. Los códigos de grupo son estables (regla 8).

GrupoPanel = Literal[
    "por-recibir",
    "en-inventario",
    "asignados",
    "en-ruta",
    "con-novedades",
    "devueltos-bodega",
    "en-devolucion",
    "entregados",
    "cerrados",
]

NOMBRE_GRUPO: Mapping[GrupoPanel, str] = MappingProxyType(
    {
        "por-recibir": "Por recibir",
        "en-inventario": "En inventario",
        "asignados": "Asignados a repartidores",
        "en-ruta": "En ruta",
        "con-novedades": "Con novedades",
        "devueltos-bodega": "Devueltos a bodega",
        "en-devolucion": "En devolución",
        "entregados": "Entregados",
        "cerrados": "Cerrados sin entrega",
    }
)

NOMBRE_ESTADO: Mapping[EstadoOperativo, str] = MappingProxyType(
    {
        _E.GUIA_CREADA: "Guía creada",
        _E.PENDIENTE_RECOGIDA: "Pendiente de recogida",
        _E.EN_TRANSITO_A_LUCG: "En viaje troncal hacia LUCG",
        _E.RECIBIDO_BODEGA: "Recibido en bodega",
        _E.CON_DIFERENCIA_RECEPCION: "Recibido con diferencia",
        _E.DISPONIBLE_ASIGNACION: "Disponible para asignación",
        _E.BLOQUEADO_BODEGA: "Retenido en bodega",
        _E.ASIGNADO: "Asignado al repartidor",
        _E.EN_PODER_REPARTIDOR: "Recibido por repartidor",
        _E.EN_RUTA: "En ruta de entrega",
        _E.ENTREGADO: "Entregado",
        _E.ENTREGADO_PARCIAL: "Entregado parcialmente",
        _E.CON_NOVEDAD: "Novedad reportada",
        _E.REPROGRAMADO: "Pendiente de reintento / Reprogramado",
        _E.DEVUELTO_BODEGA: "Devuelto a bodega",
        _E.FALTANTE: "Faltante",
        _E.EN_DEVOLUCION: "En proceso de devolución al remitente",
        _E.DEVUELTO_REMITENTE: "Devuelto al remitente",
        _E.ENTREGADO_TRANSPORTADOR_TERCERO: "Entregado a otra transportadora",
        _E.SINIESTRADO: "Siniestrado (perdido o dañado sin reparación)",
        _E.ANULADO: "Anulado",
    }
)

GRUPO_PANEL: Mapping[EstadoOperativo, GrupoPanel] = MappingProxyType(
    {
        _E.GUIA_CREADA: "por-recibir",
        _E.PENDIENTE_RECOGIDA: "por-recibir",
        _E.EN_TRANSITO_A_LUCG: "por-recibir",
        _E.RECIBIDO_BODEGA: "en-inventario",
        _E.CON_DIFERENCIA_RECEPCION: "en-inventario",
        _E.DISPONIBLE_ASIGNACION: "en-inventario",
        _E.BLOQUEADO_BODEGA: "en-inventario",
        _E.ASIGNADO: "asignados",
        _E.EN_PODER_REPARTIDOR: "asignados",
        _E.EN_RUTA: "en-ruta",
        _E.ENTREGADO: "entregados",
        _E.ENTREGADO_PARCIAL: "en-ruta",
        _E.CON_NOVEDAD: "con-novedades",
        _E.REPROGRAMADO: "con-novedades",
        _E.DEVUELTO_BODEGA: "devueltos-bodega",
        _E.FALTANTE: "con-novedades",
        _E.EN_DEVOLUCION: "en-devolucion",
        _E.DEVUELTO_REMITENTE: "cerrados",
        _E.ENTREGADO_TRANSPORTADOR_TERCERO: "entregados",
        _E.SINIESTRADO: "cerrados",
        _E.ANULADO: "cerrados",
    }
)

# Estados del grupo «En inventario» (D-09 de 2.5): el lógico del conteo de inventario. Sale de GRUPO_PANEL.
EN_INVENTARIO: frozenset[EstadoOperativo] = frozenset(
    e for e, g in GRUPO_PANEL.items() if g == "en-inventario"
)

# --- agregación de bultos al envío (fase 2.2, D-02) ---------------------------------------------------------
# Copia de `docs/dominio/transiciones.md`, sección Agregación de bultos al envío;
# `tests/envios/test_agregacion.py` exige paridad. La matriz se aplica a cada bulto; el estado y la custodia
# del envío se derivan de sus bultos.
POR_RECIBIR: frozenset[EstadoOperativo] = frozenset(
    {_E.GUIA_CREADA, _E.PENDIENTE_RECOGIDA, _E.EN_TRANSITO_A_LUCG}
)

# Orden de flujo, «menos avanzado» primero; los terminales van detrás de todos los no terminales (17-21).
ORDEN_FLUJO: tuple[EstadoOperativo, ...] = (
    _E.GUIA_CREADA,
    _E.PENDIENTE_RECOGIDA,
    _E.EN_TRANSITO_A_LUCG,
    _E.FALTANTE,
    _E.RECIBIDO_BODEGA,
    _E.CON_DIFERENCIA_RECEPCION,
    _E.BLOQUEADO_BODEGA,
    _E.DEVUELTO_BODEGA,
    _E.DISPONIBLE_ASIGNACION,
    _E.ASIGNADO,
    _E.EN_PODER_REPARTIDOR,
    _E.CON_NOVEDAD,
    _E.REPROGRAMADO,
    _E.EN_RUTA,
    _E.ENTREGADO_PARCIAL,
    _E.EN_DEVOLUCION,
    _E.SINIESTRADO,
    _E.ENTREGADO,
    _E.ENTREGADO_TRANSPORTADOR_TERCERO,
    _E.DEVUELTO_REMITENTE,
    _E.ANULADO,
)
POSICION: Mapping[EstadoOperativo, int] = MappingProxyType({e: i for i, e in enumerate(ORDEN_FLUJO, 1)})

ReglaAgregacion = Literal["A1", "A2", "A3", "A4"]
# Estado fijo de cada regla; None = el de menor posición entre los bultos (A1 iguales, A4 menos avanzado).
REGLAS_AGREGACION: Mapping[ReglaAgregacion, EstadoOperativo | None] = MappingProxyType(
    {"A1": None, "A2": _E.ENTREGADO_PARCIAL, "A3": _E.CON_DIFERENCIA_RECEPCION, "A4": None}
)


def regla_agregacion(estados: Collection[EstadoOperativo]) -> ReglaAgregacion:
    """Primera regla de la tabla que aplica a los estados de los bultos. Sin bultos → ValueError."""
    distintos = frozenset(estados)
    if not distintos:
        raise ValueError("un envío sin bultos no tiene estado agregado")
    if len(distintos) == 1:
        return "A1"
    no_terminales = distintos & NO_TERMINALES
    if _E.ENTREGADO in distintos and no_terminales:
        return "A2"
    if distintos & POR_RECIBIR and no_terminales - POR_RECIBIR:
        return "A3"
    return "A4"


def agregar_estado(estados: Collection[EstadoOperativo]) -> EstadoOperativo:
    """Estado del envío derivado de los estados de sus bultos (tabla de agregación)."""
    fijo = REGLAS_AGREGACION[regla_agregacion(estados)]
    return fijo if fijo is not None else min(estados, key=POSICION.__getitem__)


def devuelto_completo(estados: Collection[str | None]) -> bool:
    """Todos los bultos terminaron, alguno volvió al remitente y ninguno se entregó: se cobra la devolución
    y no la entrega (D-20 de 5.1). El estado agregado no lo dice: con otro bulto siniestrado es SINIESTRADO"""
    return (
        _E.DEVUELTO_REMITENTE in estados
        and _E.ENTREGADO not in estados
        and all(e in TERMINALES for e in estados)
    )


def indice_representante(estados: Sequence[EstadoOperativo]) -> int:
    """Índice del bulto representante en `estados`, ya ordenados por (codigo, id); el envío toma su custodia.

    Es el primer bulto con el estado agregado; si ninguno lo tiene (A2, A3), el primero de menor posición
    entre los no terminales (A2) o los no terminales fuera de por recibir (A3).
    """
    regla = regla_agregacion(estados)
    agregado = agregar_estado(estados)
    if agregado in estados:
        return estados.index(agregado)
    excluidos = TERMINALES if regla == "A2" else TERMINALES | POR_RECIBIR
    return min((POSICION[e], i) for i, e in enumerate(estados) if e not in excluidos)[1]


class Igual(Enum):
    """Centinela de custodia «(igual)»: el evento no mueve la custodia."""

    IGUAL = "(igual)"


IGUAL = Igual.IGUAL

MARCA_CONFLICTO = "CONFLICTO_CONECTOR"
MARCA_SIN_LLEGADA = "sin_llegada_registrada"
# D-08 de 1.2: derivada del indicador `fuera_cobertura` que trae el payload de un evento del conector.
MARCA_FUERA_COBERTURA = "fuera_cobertura"
# D-21 de 3.3 (ADR-032): la agrega la derivación cuando un INTENTO_EXITOSO de USUARIO entra por la matriz;
# con ella, la IMILE_ENTREGA del conector sobre ENTREGADO confirma la entrega sin conflicto.
# Nunca sale del payload.
MARCA_ENTREGA_PROPIA = "entregado_por_lucg"

# Literales del documento.
NUEVO = "(nuevo)"
NO_TERMINAL = "* no terminal"
CUALQUIERA = "*"
CORREGIDO = "(corregido)"


@dataclass(frozen=True)
class Destino:
    hacia: EstadoOperativo
    custodia: TipoCustodia | Literal[Igual.IGUAL]
    hito: str
    condicion: str


@dataclass(frozen=True)
class Fila:
    """Una fila de transiciones.md, con los literales del documento."""

    desde: str
    evento: TipoEvento
    actor: ActorTipo
    hacia: str
    custodia: str
    hito: str
    condicion: str


_T = TipoEvento
_U = ActorTipo.USUARIO
_C = ActorTipo.CONECTOR

#: Llegadas cuyo plazo y contrato se fijan con la hora del servidor (ME-03 de 2.3, fase 2.3.1, ADR-026): el
#: reloj del PC o del teléfono de bodega no es fiable; la hora del dispositivo se conserva en el evento
#: (regla 7). IMILE_LLEGADA no está: su hora es el Scan Time del archivo del aliado.
LLEGADA_CON_HORA_DEL_SERVIDOR: frozenset[TipoEvento] = frozenset({_T.RECEPCION_ESCANEO})

# Tabla «Transiciones por actor USUARIO y SISTEMA» y tabla «Transiciones por actor CONECTOR», en orden.
# Las filas «por confirmar: gerencia» (TRANSFERENCIA troncal, recogida) se implementan tal como se firmaron.
FILAS: tuple[Fila, ...] = (
    Fila("(nuevo)", _T.ENVIO_CREADO, _U, "GUIA_CREADA", "REMITENTE", "H2", "guía creada en consola o portal"),
    Fila(
        "(nuevo)",
        _T.ENVIO_CREADO,
        _U,
        "PENDIENTE_RECOGIDA",
        "REMITENTE",
        "H5",
        "el servicio incluye recogida",
    ),
    Fila(
        "(nuevo)",
        _T.RELACION_IMPORTADA,
        _U,
        "GUIA_CREADA",
        "ALIADO",
        "H2",
        "relación de llegada de una cuenta",
    ),
    Fila(
        "GUIA_CREADA",
        _T.RECEPCION_ESCANEO,
        _U,
        "RECIBIDO_BODEGA",
        "BODEGA",
        "H2",
        "la bodega escanea el envío al recibirlo",
    ),
    Fila(
        "GUIA_CREADA",
        _T.TRANSFERENCIA,
        _U,
        "EN_TRANSITO_A_LUCG",
        "VEHICULO_TRONCAL",
        "H5",
        "entrega al vehículo del viaje troncal «por confirmar: gerencia»",
    ),
    Fila("GUIA_CREADA", _T.ANULADO, _U, "ANULADO", "NINGUNA", "H2", "antes de cualquier recepción física"),
    Fila(
        "PENDIENTE_RECOGIDA",
        _T.CUSTODIA_REPARTIDOR,
        _U,
        "EN_TRANSITO_A_LUCG",
        "REPARTIDOR",
        "H5",
        "acta de recogida",
    ),
    Fila(
        "PENDIENTE_RECOGIDA",
        _T.RECEPCION_ESCANEO,
        _U,
        "RECIBIDO_BODEGA",
        "BODEGA",
        "H5",
        "el remitente lo lleva a bodega",
    ),
    Fila("PENDIENTE_RECOGIDA", _T.ANULADO, _U, "ANULADO", "NINGUNA", "H5", "«por confirmar: gerencia»"),
    Fila(
        "EN_TRANSITO_A_LUCG",
        _T.RECEPCION_ESCANEO,
        _U,
        "RECIBIDO_BODEGA",
        "BODEGA",
        "H5",
        "llegada del vehículo o del repartidor a la bodega",
    ),
    Fila(
        "RECIBIDO_BODEGA", _T.CLASIFICADO, _U, "DISPONIBLE_ASIGNACION", "(igual)", "H2", "asigna zona (D-07)"
    ),
    Fila(
        "RECIBIDO_BODEGA",
        _T.DIFERENCIA_RECEPCION,
        _U,
        "CON_DIFERENCIA_RECEPCION",
        "(igual)",
        "H2",
        "la recepción encontró una diferencia",
    ),
    Fila("RECIBIDO_BODEGA", _T.BLOQUEADO, _U, "BLOQUEADO_BODEGA", "(igual)", "H2", "la bodega lo retiene"),
    Fila(
        "RECIBIDO_BODEGA",
        _T.LOTE_DEVOLUCION,
        _U,
        "EN_DEVOLUCION",
        "(igual)",
        "H4",
        "se devuelve sin clasificar",
    ),
    Fila(
        "CON_DIFERENCIA_RECEPCION",
        _T.CLASIFICADO,
        _U,
        "DISPONIBLE_ASIGNACION",
        "(igual)",
        "H2",
        "diferencia aceptada «por confirmar: bodega»",
    ),
    Fila(
        "CON_DIFERENCIA_RECEPCION",
        _T.BLOQUEADO,
        _U,
        "BLOQUEADO_BODEGA",
        "(igual)",
        "H2",
        "la bodega lo retiene mientras se resuelve",
    ),
    Fila(
        "CON_DIFERENCIA_RECEPCION",
        _T.LOTE_DEVOLUCION,
        _U,
        "EN_DEVOLUCION",
        "(igual)",
        "H4",
        "«por confirmar: bodega»",
    ),
    Fila("DISPONIBLE_ASIGNACION", _T.ASIGNADO, _U, "ASIGNADO", "(igual)", "H3", "asignar no mueve custodia"),
    Fila(
        "DISPONIBLE_ASIGNACION", _T.BLOQUEADO, _U, "BLOQUEADO_BODEGA", "(igual)", "H2", "la bodega lo retiene"
    ),
    Fila(
        "DISPONIBLE_ASIGNACION",
        _T.LOTE_DEVOLUCION,
        _U,
        "EN_DEVOLUCION",
        "(igual)",
        "H4",
        "se incluye en un lote de devolución",
    ),
    Fila(
        "DISPONIBLE_ASIGNACION",
        _T.ENTREGA_TRANSPORTADOR_TERCERO,
        _U,
        "ENTREGADO_TRANSPORTADOR_TERCERO",
        "TRANSPORTADOR_TERCERO",
        "H5",
        "destino fuera de cobertura «por confirmar: gerencia»",
    ),
    Fila(
        "BLOQUEADO_BODEGA",
        _T.DESBLOQUEADO,
        _U,
        "DISPONIBLE_ASIGNACION",
        "(igual)",
        "H2",
        "el coordinador libera el envío (B-04)",
    ),
    Fila(
        "BLOQUEADO_BODEGA",
        _T.LOTE_DEVOLUCION,
        _U,
        "EN_DEVOLUCION",
        "(igual)",
        "H4",
        "se incluye en un lote de devolución",
    ),
    Fila(
        "ASIGNADO",
        _T.CUSTODIA_REPARTIDOR,
        _U,
        "EN_PODER_REPARTIDOR",
        "REPARTIDOR",
        "H3",
        "escaneo del repartidor",
    ),
    Fila("ASIGNADO", _T.DESASIGNADO, _U, "DISPONIBLE_ASIGNACION", "(igual)", "H3", "se retira la asignación"),
    Fila(
        "EN_PODER_REPARTIDOR",
        _T.RUTA_INICIADA,
        _U,
        "EN_RUTA",
        "(igual)",
        "H3",
        "el repartidor inicia la ruta",
    ),
    Fila(
        "EN_PODER_REPARTIDOR",
        _T.RETORNO_BODEGA,
        _U,
        "DEVUELTO_BODEGA",
        "BODEGA",
        "H3",
        "el repartidor regresa el envío sin salir a ruta",
    ),
    Fila(
        "EN_PODER_REPARTIDOR",
        _T.FALTANTE,
        _U,
        "FALTANTE",
        "NINGUNA",
        "H3",
        "no vuelve al cerrar ruta; responsable = último custodio (D-11)",
    ),
    Fila(
        "EN_RUTA", _T.INTENTO_EXITOSO, _U, "ENTREGADO", "DESTINATARIO", "H3", "entrega completa con evidencia"
    ),
    Fila(
        "EN_RUTA",
        _T.INTENTO_PARCIAL,
        _U,
        "ENTREGADO_PARCIAL",
        "(igual)",
        "H3",
        "los bultos restantes siguen con el repartidor",
    ),
    Fila(
        "EN_RUTA",
        _T.INTENTO_FALLIDO,
        _U,
        "CON_NOVEDAD",
        "(igual)",
        "H3",
        "causa del catálogo; la novedad es visible para la cuenta desde este primer intento (R54)",
    ),
    Fila(
        "EN_RUTA",
        _T.RETORNO_BODEGA,
        _U,
        "DEVUELTO_BODEGA",
        "BODEGA",
        "H3",
        "el repartidor regresa el envío a la bodega",
    ),
    Fila(
        "EN_RUTA",
        _T.FALTANTE,
        _U,
        "FALTANTE",
        "NINGUNA",
        "H3",
        "al cerrar ruta; responsable = último custodio",
    ),
    Fila(
        "ENTREGADO_PARCIAL",
        _T.INTENTO_EXITOSO,
        _U,
        "ENTREGADO",
        "DESTINATARIO",
        "H3",
        "se entregan los bultos restantes",
    ),
    Fila(
        "ENTREGADO_PARCIAL",
        _T.RETORNO_BODEGA,
        _U,
        "DEVUELTO_BODEGA",
        "BODEGA",
        "H3",
        "los bultos restantes regresan a la bodega",
    ),
    Fila(
        "ENTREGADO_PARCIAL",
        _T.FALTANTE,
        _U,
        "FALTANTE",
        "NINGUNA",
        "H3",
        "los bultos restantes no aparecen al cerrar ruta",
    ),
    Fila("CON_NOVEDAD", _T.REPROGRAMADO, _U, "REPROGRAMADO", "(igual)", "H3", "D-08"),
    Fila(
        "CON_NOVEDAD",
        _T.INTENTO_EXITOSO,
        _U,
        "ENTREGADO",
        "DESTINATARIO",
        "H3",
        "reintento en la misma salida (D-03)",
    ),
    Fila(
        "CON_NOVEDAD",
        _T.NOVEDAD_DECISION,
        _U,
        "DISPONIBLE_ASIGNACION",
        "(igual)",
        "H3",
        "decisión del coordinador: reasignar",
    ),
    Fila(
        "CON_NOVEDAD",
        _T.RETORNO_BODEGA,
        _U,
        "DEVUELTO_BODEGA",
        "BODEGA",
        "H3",
        "el repartidor regresa el envío a la bodega",
    ),
    Fila(
        "CON_NOVEDAD",
        _T.INTENTO_FALLIDO,
        _U,
        "CON_NOVEDAD",
        "(igual)",
        "H3",
        "otra visita el mismo día; cuenta un intento por día (D-05)",
    ),
    Fila(
        "CON_NOVEDAD",
        _T.FALTANTE,
        _U,
        "FALTANTE",
        "NINGUNA",
        "H3",
        "no vuelve al cerrar ruta; responsable = último custodio (D-11)",
    ),
    Fila("REPROGRAMADO", _T.RUTA_INICIADA, _U, "EN_RUTA", "(igual)", "H3", "sigue con el mismo repartidor"),
    Fila(
        "REPROGRAMADO",
        _T.ASIGNADO,
        _U,
        "ASIGNADO",
        "(igual)",
        "H3",
        "nueva hoja de ruta en la fecha acordada; solo con custodia BODEGA: el que sigue con el repartidor"
        " vuelve antes por RETORNO_BODEGA (EN_PODER_REPARTIDOR, ADR-033 enmienda)",
    ),
    Fila(
        "REPROGRAMADO",
        _T.RETORNO_BODEGA,
        _U,
        "DEVUELTO_BODEGA",
        "BODEGA",
        "H3",
        "el repartidor regresa el envío a la bodega",
    ),
    Fila(
        "REPROGRAMADO",
        _T.FALTANTE,
        _U,
        "FALTANTE",
        "NINGUNA",
        "H3",
        "no vuelve al cerrar ruta; responsable = último custodio (D-11)",
    ),
    Fila(
        "DEVUELTO_BODEGA",
        _T.NOVEDAD_DECISION,
        _U,
        "DISPONIBLE_ASIGNACION",
        "(igual)",
        "H3",
        "decisión: reintentar",
    ),
    Fila(
        "DEVUELTO_BODEGA",
        _T.LOTE_DEVOLUCION,
        _U,
        "EN_DEVOLUCION",
        "(igual)",
        "H4",
        "decisión: devolver al remitente",
    ),
    Fila("DEVUELTO_BODEGA", _T.BLOQUEADO, _U, "BLOQUEADO_BODEGA", "(igual)", "H3", "la bodega lo retiene"),
    Fila(
        "FALTANTE",
        _T.RETORNO_BODEGA,
        _U,
        "DEVUELTO_BODEGA",
        "BODEGA",
        "H3",
        "el bulto aparece; lo escanea bodega en el cierre (D-11)",
    ),
    Fila("EN_DEVOLUCION", _T.DEVUELTO, _U, "DEVUELTO_REMITENTE", "REMITENTE", "H4", "acta de devolución"),
    Fila(
        "* no terminal",
        _T.SINIESTRO,
        _U,
        "SINIESTRADO",
        "NINGUNA",
        "H1",
        "declarado por IMILE o por la cuenta, con el valor cobrado; genera el cargo PERDIDO (D-15)",
    ),
    # Tabla «Transiciones por actor CONECTOR».
    Fila(
        "(nuevo)",
        _T.IMILE_LLEGADA,
        _C,
        "RECIBIDO_BODEGA",
        "BODEGA",
        "H1",
        "crea el envío (cuenta IMILE, referencia guia_aliado) y fija fecha_limite",
    ),
    Fila(
        "(nuevo)",
        _T.IMILE_ENTREGA,
        _C,
        "ENTREGADO",
        "DESTINATARIO",
        "H1",
        "crea el envío con marca sin_llegada_registrada",
    ),
    Fila(
        "* no terminal",
        _T.IMILE_ENTREGA,
        _C,
        "ENTREGADO",
        "DESTINATARIO",
        "H1",
        "el repartidor entregó en la aplicación de IMILE, sin hoja de ruta LUCG",
    ),
)

# Fila `* · CORRECCION · USUARIO · (corregido)`: no entra en MATRIZ; la corrección no se revalida (D-09).
FILA_CORRECCION = Fila(
    "*", _T.CORRECCION, _U, "(corregido)", "(igual)", "H1", "única salida de un terminal (R14, ADR-004)"
)

Clave = tuple[EstadoOperativo | None, TipoEvento, ActorTipo]


def _origenes(desde: str) -> Iterable[EstadoOperativo | None]:
    if desde == NUEVO:
        return (None,)
    if desde == NO_TERMINAL:
        return tuple(e for e in EstadoOperativo if e in NO_TERMINALES)
    return (EstadoOperativo(desde),)


def _destino(f: Fila) -> Destino:
    custodia = IGUAL if f.custodia == IGUAL.value else TipoCustodia(f.custodia)
    return Destino(EstadoOperativo(f.hacia), custodia, f.hito, f.condicion)


def _expandir(filas: Iterable[Fila]) -> Mapping[Clave, tuple[Destino, ...]]:
    """Expande comodines. Si dos filas comparten clave (solo ENVIO_CREADO), el valor es la tupla de destinos;
    la elección por `payload["incluye_recogida"]` la hace la derivación."""
    res: dict[Clave, tuple[Destino, ...]] = {}
    for f in filas:
        destino = _destino(f)
        for origen in _origenes(f.desde):
            clave = (origen, f.evento, f.actor)
            res[clave] = (*res.get(clave, ()), destino)
    return MappingProxyType(res)


MATRIZ: Mapping[Clave, tuple[Destino, ...]] = _expandir(FILAS)


def origenes(tipo: TipoEvento) -> frozenset[str]:
    """Estados desde los que un usuario puede registrar `tipo`, según la matriz (la usan los `ADMITE_*` de
    bodega, hojas de ruta y devoluciones)."""
    return frozenset(
        desde.value
        for desde, evento, actor in MATRIZ
        if evento is tipo and actor is ActorTipo.USUARIO and desde is not None
    )


def _cambia_pertenencia(desde: EstadoOperativo | None, d: Destino) -> bool:
    """El destino entra o sale de EN_INVENTARIO; `hacia` None = sin cambio, origen None = fuera del grupo."""
    hacia = desde if d.hacia is None else d.hacia
    return (desde in EN_INVENTARIO) != (hacia in EN_INVENTARIO)


# Tipos de evento que pueden meter o sacar un bulto del grupo «En inventario» (D-09 de 2.5, ADR-028 §6):
# los de MATRIZ con alguna fila que cambia la pertenencia, más los que no pasan (solo) por la matriz:
# CORRECCION, IMILE_LLEGADA, IMILE_ENTREGA y SINIESTRO. CLASIFICADO y DESBLOQUEADO no están (pasan entre
# estados del grupo). Es un prefiltro por tipo, condición necesaria y no suficiente: BLOQUEADO está por
# DEVUELTO_BODEGA → BLOQUEADO_BODEGA, pero desde RECIBIDO_BODEGA no mueve el bulto, y una CORRECCION solo
# de zona tampoco. «Se movió durante el conteo» se decide por bulto re-aplicando sus eventos (plan 10 de 2.5).
EVENTOS_QUE_MUEVEN_INVENTARIO: frozenset[TipoEvento] = frozenset(
    {
        evento
        for (desde, evento, _), destinos in MATRIZ.items()
        if any(_cambia_pertenencia(desde, d) for d in destinos)
    }
    | {_T.CORRECCION, _T.IMILE_LLEGADA, _T.IMILE_ENTREGA, _T.SINIESTRO}
)

# Tabla «Eventos sin cambio de estado» de transiciones.md, con los estados de origen permitidos (Pitfall 3).
# Recaudo y CARGO_GENERADO ocurren sobre cualquier estado, también terminales (el cargo PERDIDO llega tras
# SINIESTRADO; el recaudo se cobra al entregar): no cambian el estado operativo, así que no violan R14.
# TRANSFERENCIA sin cambio es solo entre repartidores (EN_PODER_REPARTIDOR).
# RECEPCION_CERRADA (fase 2.3, D-11): el acta cierra también envíos con bultos por recibir (GUIA_CREADA),
# además de los de recepción en bodega; sin estado ni fila nueva en la matriz (D-10).
_TODOS: frozenset[EstadoOperativo] = frozenset(EstadoOperativo)
EVENTOS_SIN_CAMBIO: Mapping[tuple[TipoEvento, ActorTipo], frozenset[EstadoOperativo]] = MappingProxyType(
    {
        (_T.RECEPCION_CERRADA, _U): frozenset(
            {_E.GUIA_CREADA, _E.RECIBIDO_BODEGA, _E.CON_DIFERENCIA_RECEPCION}
        ),
        (_T.TRANSFERENCIA, _U): frozenset({_E.EN_PODER_REPARTIDOR}),
        # Intento extra o fecha acordada de un envío disponible (D-06, D-08, ADR-033 §1).
        (_T.NOVEDAD_DECISION, _U): frozenset({_E.DISPONIBLE_ASIGNACION}),
        (_T.RECAUDO_COBRADO, _U): _TODOS,
        (_T.RECAUDO_LEGALIZADO, _U): _TODOS,
        (_T.RECAUDO_GIRADO, _U): _TODOS,
        (_T.CARGO_GENERADO, ActorTipo.SISTEMA): _TODOS,
    }
)
