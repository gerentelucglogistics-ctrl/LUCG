"""Payload mínimo y DatosEnvioNuevo de cada fila IMILE (plan 01.2-03, D-11, D-12).

El catálogo de prueba replica la migración 0005: 9 municipios de cobertura (nombre y alias) y los alias de
`tipos_receptor`, indexados con `clave_catalogo`, igual que lo hará el servicio desde la base.
"""

from __future__ import annotations

import json
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook

from app.modules.conectores.imile import columnas as c
from app.modules.conectores.imile import lectura
from app.modules.conectores.imile.columnas import TipoArchivo
from app.modules.conectores.imile.errores import ErrorFila
from app.modules.conectores.imile.lectura import FilaLeida
from app.modules.conectores.imile.normalizacion import Catalogos, clave_catalogo, id_evento
from app.modules.conectores.imile.payloads import FilaArmada, Origen, armar
from app.modules.envios.esquemas import CLAVE_ORIGEN, MAX_PAYLOAD_BYTES, serializar_json
from app.modules.envios.estados import ActorTipo, TipoEvento

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "imile"
CUENTA = uuid.UUID("00000000-0000-0000-0000-000000000001")
ORIGEN = Origen(importacion_id=uuid.UUID("11111111-1111-1111-1111-111111111111"), sha256="ab" * 32)
#: Bodega principal (el servicio la lee del catálogo; aquí cualquier id: la capa es pura).
BODEGA = uuid.UUID("22222222-2222-2222-2222-222222222222")

_MUNICIPIOS = [
    ("05045", "APARTADÓ", "APARTADO"),
    ("05147", "CAREPA", "CAREPA"),
    ("05172", "CHIGORODÓ", "CHIGORODO"),
    ("05480", "MUTATÁ", "MUTATA"),
    ("05490", "NECOCLÍ", "NECOCLI"),
    ("05665", "SAN PEDRO DE URABÁ", "SAN PEDRO DE URABA"),
    ("05659", "SAN JUAN DE URABÁ", "SAN JUAN DE URABA"),
    ("05051", "ARBOLETES", "ARBOLETES"),
    ("05837", "TURBO", "TURBO"),
]
_RECEPTORES = [
    ("DESTINATARIO", "En persona"),
    ("HIJO", "Hijo/Hija"),
    ("PADRE", "Padres"),
    ("AMIGO", "Amigo"),
    ("PORTERIA", "Concierge"),
    ("VECINO", "Vecino"),
    ("OTRO", "otros"),
]
CAT = Catalogos(
    municipios={clave_catalogo(t): cod for cod, nombre, alias in _MUNICIPIOS for t in (nombre, alias)},
    receptores={clave_catalogo(alias): cod for cod, alias in _RECEPTORES},
)

CLAVES_LLEGADA = {
    "guia",
    "hora_local",
    "lote",
    "cliente_codigo",
    "cliente_nombre",
    "municipio_texto",
    "municipio_codigo",
    "fuera_cobertura",
    "codigo_postal",
    "operador",
    CLAVE_ORIGEN,
}
CLAVES_ENTREGA = {
    "guia",
    "hora_local",
    "pedido",
    "da",
    "da_normalizado",
    "municipio_texto",
    "municipio_codigo",
    "fuera_cobertura",
    "consignatario",
    "firmante",
    "relacion_firmante",
    "tipo_receptor",
    "coordenadas_reportadas",
    "coordenadas_foto",
    "origen_datos",
    "dispositivo",
    "entrega_sin_conexion",
    "pod_origen",
    CLAVE_ORIGEN,
}


def _leer(archivo: str) -> tuple[TipoArchivo, list[FilaLeida]]:
    return lectura.leer((FIXTURES / archivo).read_bytes())


def _armar_todo(archivo: str) -> tuple[TipoArchivo, list[FilaLeida], list[FilaArmada]]:
    tipo, filas = _leer(archivo)
    return tipo, filas, [_armar(tipo, f) for f in filas]


def _llegada(**cambios: Any) -> FilaLeida:
    valores: dict[str, Any] = {
        c.LL_HORA: "2026-11-01 09:33:29",
        c.LL_GUIA: "7369978886086",
        c.LL_TIPO_ESCANEO: c.ESCANEO_LLEGADA,
        c.LL_LOTE: "lote-1",
        c.LL_CLIENTE_CODIGO: "TEMU",
        c.LL_CLIENTE_NOMBRE: "Temu",
        c.LL_MUNICIPIO: "APARTADO",
        c.LL_CODIGO_POSTAL: "057840",
        c.LL_OPERADOR: "operador-1",
    }
    valores.update(cambios)
    return FilaLeida(7, valores)


def _entrega(**cambios: Any) -> FilaLeida:
    valores: dict[str, Any] = {
        c.EN_GUIA: "7369978886086",
        c.EN_PEDIDO: "pedido-1",
        c.EN_HORA: "2026-11-02 10:00:00",
        c.EN_DA: " Juan  Pérez ",
        c.EN_MUNICIPIO: "TURBO",
        c.EN_CONSIGNATARIO: "Consignatario X",
        c.EN_FIRMANTE: "Firmante Y",
        c.EN_RELACION: "otros",
        c.EN_COORD_REPORTADAS: "8.09,-76.72",
        c.EN_COORD_FOTO: "0.00000,0.00000",
        c.EN_ORIGEN_DATOS: "REDeliveryApp",
        c.EN_DISPOSITIVO: "dispositivo-1",
        c.EN_SIN_CONEXION: "2026-11-02 09:00:00",
        c.EN_POD_ORIGEN: "Tomar una foto",
    }
    valores.update(cambios)
    return FilaLeida(3, valores)


def _armar(tipo: TipoArchivo, fila: FilaLeida) -> FilaArmada:
    return armar(tipo, fila, cuenta_id=CUENTA, origen=ORIGEN, catalogos=CAT, bodega=BODEGA)


# --- fixtures --------------------------------------------------------------------------------------


def test_llegada_fixture_completa() -> None:
    tipo, filas, armadas = _armar_todo("llegada.xlsx")
    assert tipo is TipoArchivo.LLEGADA
    assert len(armadas) == 219
    for fila, a in zip(filas, armadas, strict=True):
        ev = a.evento
        assert ev.tipo is TipoEvento.IMILE_LLEGADA
        assert ev.actor_tipo is ActorTipo.CONECTOR
        assert ev.hora_dispositivo is not None and ev.hora_dispositivo.tzinfo is not None
        assert ev.id == id_evento(CUENTA, TipoEvento.IMILE_LLEGADA, a.guia, ev.hora_dispositivo)
        assert ev.ubicacion_id == BODEGA  # D-15 de 2.2: la llegada deja custodia en la bodega principal
        assert a.envio.cuenta_id == CUENTA
        assert a.envio.referencias == [("guia_aliado", a.guia)]
        assert a.envio.bultos == [a.guia]
        assert a.envio.municipio_codigo == ev.payload["municipio_codigo"]
        assert set(ev.payload) == CLAVES_LLEGADA
        assert ev.payload[CLAVE_ORIGEN]["fila"] == fila.numero
    fuera = [a for a in armadas if a.evento.payload["fuera_cobertura"]]
    assert len(fuera) == 1
    assert fuera[0].evento.payload["municipio_codigo"] is None
    assert fuera[0].envio.municipio_codigo is None


@pytest.mark.parametrize(
    ("archivo", "filas", "fuera"), [("entregas_dia.xlsx", 13, 0), ("entregas_mes.xlsx", 503, 2)]
)
def test_entregas_fixture_completa(archivo: str, filas: int, fuera: int) -> None:
    tipo, _, armadas = _armar_todo(archivo)
    assert tipo is TipoArchivo.ENTREGAS
    assert len(armadas) == filas
    for a in armadas:
        assert a.evento.tipo is TipoEvento.IMILE_ENTREGA
        assert a.evento.actor_tipo is ActorTipo.CONECTOR
        assert a.evento.ubicacion_id is None  # custodia DESTINATARIO: la entrega no aporta bodega
        assert set(a.evento.payload) == CLAVES_ENTREGA
        assert a.envio.referencias == [("guia_aliado", a.guia)]
    assert sum(a.evento.payload["fuera_cobertura"] for a in armadas) == fuera
    con_receptor = [a for a in armadas if a.evento.payload["relacion_firmante"] is not None]
    assert all(a.evento.payload["tipo_receptor"] is not None for a in con_receptor)


@pytest.mark.parametrize("archivo", ["llegada.xlsx", "entregas_dia.xlsx", "entregas_mes.xlsx"])
def test_payload_bajo_el_tope(archivo: str) -> None:
    _, _, armadas = _armar_todo(archivo)
    assert max(len(serializar_json(a.evento.payload).encode()) for a in armadas) < MAX_PAYLOAD_BYTES


def test_variante_de_da_comparte_normalizado() -> None:
    _, _, armadas = _armar_todo("entregas_mes.xlsx")
    crudos: defaultdict[str, set[str]] = defaultdict(set)
    for a in armadas:
        p = a.evento.payload
        if p["da"] is not None:
            crudos[p["da_normalizado"]].add(p["da"])
    variantes = {norm: v for norm, v in crudos.items() if len(v) > 1}
    assert variantes, "la fixture del mes trae una variante de DA"


# --- llegada ---------------------------------------------------------------------------------------


def test_llegada_sintetica() -> None:
    a = _armar(TipoArchivo.LLEGADA, _llegada())
    p = a.evento.payload
    assert a.guia == "7369978886086"
    assert a.evento.ubicacion_id == BODEGA
    assert a.evento.hora_dispositivo == datetime(2026, 11, 1, 14, 33, 29, tzinfo=UTC)
    assert p["hora_local"] == "2026-11-01T09:33:29-05:00"
    assert p["municipio_codigo"] == "05045"
    assert p["fuera_cobertura"] is False
    assert p["cliente_codigo"] == "TEMU"
    assert p[CLAVE_ORIGEN] == {
        "importacion_id": str(ORIGEN.importacion_id),
        "fila": 7,
        "sha256": ORIGEN.sha256,
    }


def test_llegada_municipio_vacio_no_es_fuera_de_cobertura() -> None:
    p = _armar(TipoArchivo.LLEGADA, _llegada(**{c.LL_MUNICIPIO: "  "})).evento.payload
    assert p["municipio_texto"] is None
    assert p["municipio_codigo"] is None
    assert p["fuera_cobertura"] is False


def test_llegada_municipio_desconocido_es_fuera_de_cobertura() -> None:
    a = _armar(TipoArchivo.LLEGADA, _llegada(**{c.LL_MUNICIPIO: " Medellín "}))
    assert a.evento.payload["municipio_texto"] == "Medellín"
    assert a.evento.payload["fuera_cobertura"] is True
    assert a.envio.municipio_codigo is None


@pytest.mark.parametrize("escaneo", ["Salir", "", None])
def test_llegada_con_otro_tipo_de_escaneo_es_error(escaneo: object) -> None:
    with pytest.raises(ErrorFila) as e:
        _armar(TipoArchivo.LLEGADA, _llegada(**{c.LL_TIPO_ESCANEO: escaneo}))
    assert e.value.motivo == "tipo de escaneo no soportado"


@pytest.mark.parametrize(
    ("columna", "valor"), [(c.LL_GUIA, None), (c.LL_GUIA, 1.5), (c.LL_HORA, "ayer"), (c.LL_HORA, None)]
)
def test_llegada_guia_u_hora_invalidas(columna: str, valor: object) -> None:
    with pytest.raises(ErrorFila):
        _armar(TipoArchivo.LLEGADA, _llegada(**{columna: valor}))


def test_guia_numerica_da_el_mismo_evento_que_texto() -> None:
    texto = _armar(TipoArchivo.LLEGADA, _llegada())
    numero = _armar(TipoArchivo.LLEGADA, _llegada(**{c.LL_GUIA: 7369978886086.0}))
    assert numero.evento.id == texto.evento.id
    assert numero.envio == texto.envio


# --- entrega ---------------------------------------------------------------------------------------


def test_entrega_sintetica() -> None:
    a = _armar(TipoArchivo.ENTREGAS, _entrega())
    p = a.evento.payload
    assert a.evento.tipo is TipoEvento.IMILE_ENTREGA
    assert a.evento.hora_dispositivo == datetime(2026, 11, 2, 15, tzinfo=UTC)
    assert a.evento.coordenadas is None
    assert a.evento.dispositivo_id is None
    assert a.evento.ubicacion_id is None
    assert p["pedido"] == "pedido-1"
    assert p["da"] == " Juan  Pérez "
    assert p["da_normalizado"] == "juan perez"
    assert p["municipio_codigo"] == "05837"
    assert p["relacion_firmante"] == "otros"
    assert p["tipo_receptor"] == "OTRO"
    assert p["coordenadas_reportadas"] == [8.09, -76.72]
    assert p["coordenadas_foto"] is None
    assert p["entrega_sin_conexion"] == "2026-11-02T14:00:00Z"
    assert p["dispositivo"] == "dispositivo-1"
    # Order No. solo en el payload, nunca como referencia externa.
    assert a.envio.referencias == [("guia_aliado", "7369978886086")]


def test_entrega_con_vacios() -> None:
    a = _armar(
        TipoArchivo.ENTREGAS,
        _entrega(**{c.EN_DA: "   ", c.EN_RELACION: None, c.EN_SIN_CONEXION: "", c.EN_COORD_REPORTADAS: None}),
    )
    p = a.evento.payload
    assert p["da"] is None and p["da_normalizado"] is None
    sin_da = _armar(TipoArchivo.ENTREGAS, _entrega(**{c.EN_DA: None})).evento.payload
    assert sin_da["da"] is None and sin_da["da_normalizado"] is None
    assert p["relacion_firmante"] is None and p["tipo_receptor"] is None
    assert p["entrega_sin_conexion"] is None
    assert p["coordenadas_reportadas"] is None


def test_entrega_receptor_desconocido_queda_crudo() -> None:
    p = _armar(TipoArchivo.ENTREGAS, _entrega(**{c.EN_RELACION: "Primo"})).evento.payload
    assert p["relacion_firmante"] == "Primo"
    assert p["tipo_receptor"] is None


def test_pod_origen_distinto_mismo_evento() -> None:
    uno = _armar(TipoArchivo.ENTREGAS, _entrega(**{c.EN_POD_ORIGEN: "Tomar una foto"}))
    otra_fila = FilaLeida(9, {**_entrega().valores, c.EN_POD_ORIGEN: "Álbum de fotos"})
    otro = _armar(TipoArchivo.ENTREGAS, otra_fila)
    assert uno.evento.id == otro.evento.id
    distintas = {k for k in CLAVES_ENTREGA if uno.evento.payload[k] != otro.evento.payload[k]}
    assert distintas == {"pod_origen", CLAVE_ORIGEN}


def test_payload_demasiado_grande_es_error_sin_valores() -> None:
    centinela = "CENTINELA-GRANDE-"
    with pytest.raises(ErrorFila) as e:
        _armar(TipoArchivo.ENTREGAS, _entrega(**{c.EN_FIRMANTE: centinela * 600}))
    assert e.value.motivo == "datos del evento inválidos"
    assert centinela not in str(e.value)
    assert e.value.__cause__ is None
    assert e.value.__suppress_context__ is True


def test_entrega_sin_conexion_invalida_queda_vacia() -> None:
    """Dato opcional: mal formado → None (como las coordenadas), la fila no se rechaza."""
    p = _armar(TipoArchivo.ENTREGAS, _entrega(**{c.EN_SIN_CONEXION: "ayer"})).evento.payload
    assert p["entrega_sin_conexion"] is None


# --- minimización (D-12, T-01.2-09) ----------------------------------------------------------------

_SENSIBLES = [
    "Certificate Id",
    "Certificate Type",
    "Delivered Remark",
    "Consignee Phone",
    "Consignee Address",
    "Phone",
    "Address",
]


def _libro_con_sensibles(cabecera: list[str], fila: dict[str, Any], centinela: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "sheet1"
    columnas = cabecera + _SENSIBLES
    ws.append(columnas)
    ws.append([fila.get(col, centinela) for col in columnas])
    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()


@pytest.mark.parametrize(
    ("cabecera", "fila"),
    [
        ([c.EN_GUIA, c.EN_HORA, c.EN_DA, c.EN_MUNICIPIO, c.EN_FIRMANTE], _entrega().valores),
        ([c.LL_GUIA, c.LL_TIPO_ESCANEO, c.LL_HORA, c.LL_MUNICIPIO], _llegada().valores),
    ],
    ids=["entregas", "llegada"],
)
def test_columnas_sensibles_no_entran_al_payload(cabecera: list[str], fila: dict[str, Any]) -> None:
    centinela = "CENTINELA-SENSIBLE-123"
    tipo, filas = lectura.leer(_libro_con_sensibles(cabecera, fila, centinela))
    assert all(filas[0].valores[s] == centinela for s in _SENSIBLES)
    a = _armar(tipo, filas[0])
    assert centinela not in json.dumps(a.evento.payload, ensure_ascii=False)
    assert centinela not in a.envio.model_dump_json()
