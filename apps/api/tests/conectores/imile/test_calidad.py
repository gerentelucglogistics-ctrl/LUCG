"""Controles de calidad puros sobre IMILE_ENTREGA (plan 01.3-03; R25, D-12, D-13, supuesto A5).

Sin base de datos: cada control tiene un caso sintético que lo dispara y otro que no. La proximidad de
MISMO_PUNTO se prueba con desplazamientos construidos a mano (Pitfall 4: las fixtures desplazan cada
coordenada hasta ±0,003°, así que no prueban el radio).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.modules.conectores.imile.calidad import (
    ControlCalidad,
    EntregaEvaluada,
    Hallazgo,
    UmbralesCalidad,
    dia_bogota,
    distancia_m,
    evaluar,
    huella_umbrales,
    umbrales_efectivos,
)
from app.modules.envios.plazos import BOGOTA

C = ControlCalidad
DEFECTO = UmbralesCalidad()
HORA_BASE = datetime(2026, 11, 4, 12, 0, tzinfo=BOGOTA)
PUNTO = [7.88, -76.63]


def payload_base(**cambios: Any) -> dict[str, Any]:
    """Payload IMILE_ENTREGA válido (claves de payloads.py) que no dispara ningún control."""
    base: dict[str, Any] = {
        "guia": "GUIA0001",
        "hora_local": HORA_BASE.isoformat(),
        "pedido": None,
        "da": "Juan  Pérez",
        "da_normalizado": "juan perez",
        "municipio_texto": "APARTADO",
        "municipio_codigo": "05045",
        "fuera_cobertura": False,
        "consignatario": "Destinatario Prueba",
        "firmante": "Firmante Prueba",
        "relacion_firmante": "En persona",
        "tipo_receptor": "DESTINATARIO",
        "coordenadas_reportadas": list(PUNTO),
        "coordenadas_foto": list(PUNTO),
        "origen_datos": "REDeliveryApp",
        "dispositivo": "android",
        "entrega_sin_conexion": None,
        "pod_origen": None,
    }
    return base | cambios


def entrega(
    *,
    hora: datetime = HORA_BASE,
    municipio_llegada: str | None = "05045",
    evento_id: uuid.UUID | None = None,
    **payload: Any,
) -> EntregaEvaluada:
    return EntregaEvaluada(
        evento_id=evento_id or uuid.uuid4(),
        envio_id=uuid.uuid4(),
        hora=hora,
        payload=payload_base(**payload),
        municipio_llegada=municipio_llegada,
    )


def controles(hallazgos: list[Hallazgo]) -> list[ControlCalidad]:
    return [h.control for h in hallazgos]


def con(**controles_calidad: dict[str, Any]) -> UmbralesCalidad:
    return umbrales_efectivos({"controles_calidad": controles_calidad})


# --- umbrales -------------------------------------------------------------------------------------------


def test_umbrales_sin_controles_son_los_por_defecto() -> None:
    assert umbrales_efectivos({}) == DEFECTO
    assert umbrales_efectivos({"controles_calidad": None}) == DEFECTO
    assert DEFECTO.MISMO_PUNTO.max_por_dia == 5
    assert DEFECTO.MISMO_PUNTO.radio_m == 20.0
    assert DEFECTO.RAFAGA.min_segundos == 60
    assert (DEFECTO.FUERA_HORARIO.desde, DEFECTO.FUERA_HORARIO.hasta) == ("06:00", "21:00")
    assert DEFECTO.OFFLINE_TARDIO.max_horas == 6.0
    assert all(getattr(DEFECTO, c.value).activo for c in C)


def test_umbrales_fusionan_clave_a_clave() -> None:
    u = con(RAFAGA={"min_segundos": 90})
    assert u.RAFAGA.activo is True
    assert u.RAFAGA.min_segundos == 90
    assert u.model_copy(update={"RAFAGA": DEFECTO.RAFAGA}) == DEFECTO


def test_umbrales_desactivar_conserva_los_demas_valores() -> None:
    u = con(MISMO_PUNTO={"activo": False})
    assert u.MISMO_PUNTO.activo is False
    assert (u.MISMO_PUNTO.max_por_dia, u.MISMO_PUNTO.radio_m) == (5, 20.0)


def test_umbrales_radio_entero_se_acepta_como_real() -> None:
    assert con(MISMO_PUNTO={"radio_m": 50}).MISMO_PUNTO.radio_m == 50.0


@pytest.mark.parametrize(
    "controles_calidad",
    [
        {"OTRO_CONTROL": {"activo": True}},
        {"RAFAGA": {"umbral_x": 1}},
        {"MISMO_PUNTO": {"radio_m": -1}},
        {"MISMO_PUNTO": {"radio_m": 10_001}},
        {"MISMO_PUNTO": {"max_por_dia": True}},
        {"MISMO_PUNTO": {"max_por_dia": 1001}},
        {"RAFAGA": {"min_segundos": 0}},
        {"RAFAGA": {"min_segundos": "60"}},
        {"FUERA_HORARIO": {"desde": "21:00", "hasta": "06:00"}},
        {"FUERA_HORARIO": {"desde": "06:00", "hasta": "06:00"}},
        {"FUERA_HORARIO": {"desde": "6am"}},
        {"FUERA_HORARIO": {"hasta": "24:00"}},
        {"OFFLINE_TARDIO": {"max_horas": 0}},
        {"OFFLINE_TARDIO": {"max_horas": 721}},
        {"WEB_SIN_APP": {"activo": "si"}},
        {"WEB_SIN_APP": True},
    ],
)
def test_umbrales_invalidos_lanzan_value_error(controles_calidad: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="controles_calidad"):
        umbrales_efectivos({"controles_calidad": controles_calidad})


def test_umbrales_controles_que_no_son_objeto_lanzan_value_error() -> None:
    with pytest.raises(ValueError, match="objeto"):
        umbrales_efectivos({"controles_calidad": ["RAFAGA"]})


def test_umbrales_mensaje_no_copia_el_valor_recibido() -> None:
    with pytest.raises(ValueError) as exc:
        umbrales_efectivos({"controles_calidad": {"RAFAGA": {"min_segundos": "valor-secreto"}}})
    assert "valor-secreto" not in str(exc.value)


# --- huella ---------------------------------------------------------------------------------------------


def test_huella_no_depende_del_orden_de_las_claves() -> None:
    a = umbrales_efectivos(
        {"controles_calidad": {"RAFAGA": {"min_segundos": 61, "activo": True}, "WEB_SIN_APP": {}}}
    )
    b = umbrales_efectivos(
        {"controles_calidad": {"WEB_SIN_APP": {}, "RAFAGA": {"activo": True, "min_segundos": 61}}}
    )
    assert huella_umbrales(a) == huella_umbrales(b)


def test_huella_cambia_con_cualquier_umbral() -> None:
    base = huella_umbrales(con(RAFAGA={"min_segundos": 60}))
    assert base == huella_umbrales(DEFECTO)
    assert huella_umbrales(con(RAFAGA={"min_segundos": 61})) != base
    assert huella_umbrales(con(WEB_SIN_APP={"activo": False})) != base
    assert len(base) == 64
    int(base, 16)


# --- web ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("origen", ["Web", " web ", "WEB"])
def test_web_sin_app_se_marca(origen: str) -> None:
    [h] = evaluar([entrega(origen_datos=origen)], DEFECTO)
    assert h.control is C.WEB_SIN_APP
    assert h.detalle == {"origen_datos": "Web"}


@pytest.mark.parametrize("origen", ["REDeliveryApp", None, ""])
def test_web_app_o_vacio_no_se_marca(origen: str | None) -> None:
    assert evaluar([entrega(origen_datos=origen)], DEFECTO) == []


# --- sin_coordenadas ------------------------------------------------------------------------------------


def test_sin_coordenadas_se_marca() -> None:
    [h] = evaluar([entrega(coordenadas_foto=None, coordenadas_reportadas=None)], DEFECTO)
    assert h.control is C.SIN_COORDENADAS
    assert h.detalle == {}


@pytest.mark.parametrize("cambios", [{"coordenadas_foto": None}, {"coordenadas_reportadas": None}])
def test_sin_coordenadas_con_una_no_se_marca(cambios: dict[str, Any]) -> None:
    assert evaluar([entrega(**cambios)], DEFECTO) == []


# --- receptor_otros -------------------------------------------------------------------------------------


@pytest.mark.parametrize("firmante", ["", "  ", None])
def test_receptor_otros_sin_nombre_se_marca(firmante: str | None) -> None:
    [h] = evaluar([entrega(tipo_receptor="OTRO", relacion_firmante="otros", firmante=firmante)], DEFECTO)
    assert h.control is C.RECEPTOR_OTROS_SIN_NOMBRE
    assert h.detalle == {}


def test_receptor_otros_por_texto_crudo_sin_codigo() -> None:
    [h] = evaluar([entrega(tipo_receptor=None, relacion_firmante=" Otros ", firmante="")], DEFECTO)
    assert h.control is C.RECEPTOR_OTROS_SIN_NOMBRE


@pytest.mark.parametrize(
    "cambios",
    [
        {"tipo_receptor": "OTRO", "relacion_firmante": "otros", "firmante": "Ana"},
        {"tipo_receptor": "FAMILIAR", "relacion_firmante": "Padres", "firmante": None},
        {"tipo_receptor": None, "relacion_firmante": None, "firmante": None},
    ],
)
def test_receptor_otros_con_nombre_u_otro_tipo_no_se_marca(cambios: dict[str, Any]) -> None:
    assert evaluar([entrega(**cambios)], DEFECTO) == []


# --- fuera_horario --------------------------------------------------------------------------------------


@pytest.mark.parametrize(("h", "m", "s"), [(5, 59, 59), (21, 0, 1), (0, 0, 0), (23, 59, 59)])
def test_fuera_horario_se_marca(h: int, m: int, s: int) -> None:
    hora = datetime(2026, 11, 4, h, m, s, tzinfo=BOGOTA)
    [hallazgo] = evaluar([entrega(hora=hora)], DEFECTO)
    assert hallazgo.control is C.FUERA_HORARIO
    assert hallazgo.detalle == {"hora_local": f"{h:02d}:{m:02d}:{s:02d}", "desde": "06:00", "hasta": "21:00"}


@pytest.mark.parametrize(("h", "m", "s"), [(6, 0, 0), (21, 0, 0), (12, 0, 0)])
def test_fuera_horario_en_los_bordes_no_se_marca(h: int, m: int, s: int) -> None:
    assert evaluar([entrega(hora=datetime(2026, 11, 4, h, m, s, tzinfo=BOGOTA))], DEFECTO) == []


def test_fuera_horario_usa_la_hora_de_bogota_no_la_utc() -> None:
    # 02:00 UTC del 5 = 21:00 de Bogotá del 4 (borde, no se marca); 02:00:01 UTC sí.
    assert evaluar([entrega(hora=datetime(2026, 11, 5, 2, 0, 0, tzinfo=UTC))], DEFECTO) == []
    [h] = evaluar([entrega(hora=datetime(2026, 11, 5, 2, 0, 1, tzinfo=UTC))], DEFECTO)
    assert h.detalle["hora_local"] == "21:00:01"
    assert h.dia == datetime(2026, 11, 4).date()


def test_fuera_horario_con_umbral_propio() -> None:
    u = con(FUERA_HORARIO={"desde": "07:00", "hasta": "19:30"})
    [h] = evaluar([entrega(hora=datetime(2026, 11, 4, 19, 30, 1, tzinfo=BOGOTA))], u)
    assert h.detalle == {"hora_local": "19:30:01", "desde": "07:00", "hasta": "19:30"}


# --- offline --------------------------------------------------------------------------------------------

HORA_18Z = datetime(2026, 11, 4, 18, 0, tzinfo=UTC)


def test_offline_tardio_se_marca() -> None:
    [h] = evaluar([entrega(hora=HORA_18Z, entrega_sin_conexion="2026-11-04T11:00:00Z")], DEFECTO)
    assert h.control is C.OFFLINE_TARDIO
    assert h.detalle == {"horas": 7.0, "max_horas": 6.0}


def test_offline_tardio_inverso_conserva_el_signo() -> None:
    [h] = evaluar([entrega(hora=HORA_18Z, entrega_sin_conexion="2026-11-05T01:00:00Z")], DEFECTO)
    assert h.detalle == {"horas": -7.0, "max_horas": 6.0}


def test_offline_tardio_redondea_a_dos_decimales() -> None:
    [h] = evaluar([entrega(hora=HORA_18Z, entrega_sin_conexion="2026-11-04T11:39:59Z")], DEFECTO)
    assert h.detalle["horas"] == 6.33


@pytest.mark.parametrize(
    "sin_conexion",
    [
        "2026-11-04T13:00:00Z",  # 5 h
        "2026-11-04T12:00:00Z",  # 6 h justas
        None,
        "",
        "ilegible",
        "2026-11-04T11:00:00",  # sin zona: no se compara
        12345,
    ],
)
def test_offline_no_se_marca(sin_conexion: object) -> None:
    assert evaluar([entrega(hora=HORA_18Z, entrega_sin_conexion=sin_conexion)], DEFECTO) == []


def test_offline_compara_datetimes_no_texto() -> None:
    # La misma hora escrita con -05:00 y con Z da 0 h.
    e = entrega(hora=datetime(2026, 11, 4, 13, 0, tzinfo=BOGOTA), entrega_sin_conexion="2026-11-04T18:00:00Z")
    assert evaluar([e], con(OFFLINE_TARDIO={"max_horas": 0.001})) == []


# --- municipio ------------------------------------------------------------------------------------------


def test_municipio_distinto_se_marca() -> None:
    [h] = evaluar([entrega(municipio_codigo="05045", municipio_llegada="05837")], DEFECTO)
    assert h.control is C.MUNICIPIO_DISTINTO
    assert h.detalle == {"llegada": "05837", "entrega": "05045"}


@pytest.mark.parametrize(
    ("codigo", "llegada"),
    [("05045", "05045"), ("05045", None), (None, "05837")],
)
def test_municipio_igual_o_sin_dato_no_se_marca(codigo: str | None, llegada: str | None) -> None:
    assert evaluar([entrega(municipio_codigo=codigo, municipio_llegada=llegada)], DEFECTO) == []


# --- inactivo -------------------------------------------------------------------------------------------


def entregas_que_disparan_todo() -> list[EntregaEvaluada]:
    """Una entrega por control individual (cada una con su DA) y un grupo para MISMO_PUNTO y RAFAGA."""
    individuales = [
        entrega(origen_datos="Web"),
        entrega(coordenadas_foto=None, coordenadas_reportadas=None),
        entrega(tipo_receptor="OTRO", firmante=""),
        entrega(hora=datetime(2026, 11, 4, 5, 0, tzinfo=BOGOTA)),
        entrega(hora=HORA_18Z, entrega_sin_conexion="2026-11-04T11:00:00Z"),
        entrega(municipio_codigo="05045", municipio_llegada="05837"),
    ]
    individuales = [
        EntregaEvaluada(
            e.evento_id, e.envio_id, e.hora, {**e.payload, "da_normalizado": f"da {i}"}, e.municipio_llegada
        )
        for i, e in enumerate(individuales)
    ]
    grupo = [entrega(hora=HORA_BASE + timedelta(seconds=30 * i), da_normalizado="grupo") for i in range(6)]
    return individuales + grupo


@pytest.mark.parametrize("control", list(C))
def test_inactivo_no_produce_hallazgos(control: ControlCalidad) -> None:
    xs = entregas_que_disparan_todo()
    assert control in controles(evaluar(xs, DEFECTO))
    assert control not in controles(evaluar(xs, con(**{control.value: {"activo": False}})))


def test_inactivo_individuales_no_se_cruzan_con_los_de_grupo() -> None:
    hallazgos = evaluar(entregas_que_disparan_todo()[:6], DEFECTO)
    assert sorted(controles(hallazgos)) == sorted(set(C) - {C.MISMO_PUNTO, C.RAFAGA})


# --- privacidad y contrato ------------------------------------------------------------------------------

_PROHIBIDAS = {"coordenadas_foto", "coordenadas_reportadas", "firmante", "consignatario"}


def test_privacidad_el_detalle_no_lleva_datos_personales() -> None:
    hallazgos = evaluar(entregas_que_disparan_todo(), DEFECTO)
    assert {h.control for h in hallazgos} == set(C)
    for h in hallazgos:
        assert not _PROHIBIDAS & h.detalle.keys()
        texto = repr(h.detalle)
        assert "7.88" not in texto and "-76.63" not in texto
        assert "Destinatario Prueba" not in texto and "Firmante Prueba" not in texto


def test_hallazgo_lleva_dia_de_bogota_y_da_normalizado() -> None:
    e = entrega(origen_datos="Web")
    [h] = evaluar([e], DEFECTO)
    assert (h.evento_id, h.envio_id, h.da_normalizado) == (e.evento_id, e.envio_id, "juan perez")
    assert h.dia == dia_bogota(e.hora) == datetime(2026, 11, 4).date()


def test_dia_bogota_y_entrega_exigen_hora_aware() -> None:
    with pytest.raises(ValueError, match="zona horaria"):
        dia_bogota(datetime(2026, 11, 4, 12, 0))
    with pytest.raises(ValueError, match="zona horaria"):
        entrega(hora=datetime(2026, 11, 4, 12, 0))


def test_codigos_estables() -> None:
    assert [c.value for c in C] == [
        "WEB_SIN_APP",
        "SIN_COORDENADAS",
        "MISMO_PUNTO",
        "RAFAGA",
        "RECEPTOR_OTROS_SIN_NOMBRE",
        "FUERA_HORARIO",
        "OFFLINE_TARDIO",
        "MUNICIPIO_DISTINTO",
    ]
    assert list(UmbralesCalidad.model_fields) == [c.value for c in C]


# --- distancia ------------------------------------------------------------------------------------------

LAT, LNG = PUNTO
DIEZ_M = 0.00009  # ~10 m de latitud
TREINTA_M = 0.00027  # ~30 m de latitud


def test_distancia_cero_y_desplazamientos_conocidos() -> None:
    assert distancia_m((LAT, LNG), (LAT, LNG)) == 0
    assert 9.5 <= distancia_m((LAT, LNG), (LAT + DIEZ_M, LNG)) <= 10.5
    assert 29.5 <= distancia_m((LAT, LNG), (LAT + TREINTA_M, LNG)) <= 30.5
    assert distancia_m((LAT, LNG), (LAT + DIEZ_M, LNG)) == distancia_m((LAT + DIEZ_M, LNG), (LAT, LNG))


# --- mismo_punto ----------------------------------------------------------------------------------------


def en_punto(
    dlat: float, i: int, *, da: str | None = "juan perez", hora: datetime = HORA_BASE
) -> EntregaEvaluada:
    """Entrega con foto desplazada `dlat` grados de PUNTO; separadas 10 min para no disparar RAFAGA."""
    coordenada = [LAT + dlat, LNG]
    return entrega(
        hora=hora + timedelta(minutes=10 * i),
        da_normalizado=da,
        coordenadas_foto=coordenada,
        coordenadas_reportadas=coordenada,
    )


def mismo_punto(hallazgos: list[Hallazgo]) -> list[Hallazgo]:
    return [h for h in hallazgos if h.control is C.MISMO_PUNTO]


def test_mismo_punto_seis_a_diez_metros_se_marcan() -> None:
    xs = [en_punto(DIEZ_M * (i % 2), i) for i in range(6)]
    hallazgos = mismo_punto(evaluar(xs, DEFECTO))
    assert {h.evento_id for h in hallazgos} == {e.evento_id for e in xs}
    esperado = {"entregas_en_radio": 6, "max_por_dia": 5, "radio_m": 20.0, "fuente": "foto"}
    assert all(h.detalle == esperado for h in hallazgos)


def test_mismo_punto_cinco_no_se_marcan() -> None:
    assert evaluar([en_punto(0, i) for i in range(5)], DEFECTO) == []


def test_mismo_punto_una_a_treinta_metros_no_cuenta_con_radio_20() -> None:
    xs = [en_punto(0, i) for i in range(5)] + [en_punto(TREINTA_M, 5)]
    assert mismo_punto(evaluar(xs, DEFECTO)) == []


def test_mismo_punto_con_radio_50_la_de_treinta_metros_cuenta() -> None:
    xs = [en_punto(0, i) for i in range(5)] + [en_punto(TREINTA_M, 5)]
    hallazgos = mismo_punto(evaluar(xs, con(MISMO_PUNTO={"radio_m": 50})))
    assert len(hallazgos) == 6
    assert {h.detalle["radio_m"] for h in hallazgos} == {50.0}


def test_mismo_punto_sin_foto_usa_la_reportada() -> None:
    xs = [
        entrega(
            hora=HORA_BASE + timedelta(minutes=10 * i), coordenadas_foto=None, coordenadas_reportadas=PUNTO
        )
        for i in range(6)
    ]
    hallazgos = mismo_punto(evaluar(xs, DEFECTO))
    assert len(hallazgos) == 6
    assert {h.detalle["fuente"] for h in hallazgos} == {"reportada"}


def test_mismo_punto_sin_coordenadas_o_sin_da_no_participan() -> None:
    cerca = [en_punto(0, i) for i in range(5)]
    sin_coordenadas = entrega(
        hora=HORA_BASE + timedelta(hours=2), coordenadas_foto=None, coordenadas_reportadas=None
    )
    sin_da = en_punto(0, 6, da=None)
    malformada = entrega(
        hora=HORA_BASE + timedelta(hours=3), coordenadas_foto=["x", 1], coordenadas_reportadas=None
    )
    hallazgos = evaluar([*cerca, sin_coordenadas, sin_da, malformada], DEFECTO)
    assert mismo_punto(hallazgos) == []
    assert {h.evento_id for h in hallazgos} == {sin_coordenadas.evento_id}


def test_mismo_punto_dos_da_distintos_no_se_suman() -> None:
    xs = [en_punto(0, i, da="ana") for i in range(3)] + [en_punto(0, i, da="beto") for i in range(3, 6)]
    assert evaluar(xs, DEFECTO) == []


def test_mismo_punto_dos_dias_de_bogota_no_se_suman() -> None:
    hoy = datetime(2026, 11, 4, 9, 0, tzinfo=BOGOTA)
    manana = hoy + timedelta(days=1)
    xs = [en_punto(0, i, hora=hoy) for i in range(3)] + [en_punto(0, i, hora=manana) for i in range(3)]
    assert evaluar(xs, DEFECTO) == []


def test_mismo_punto_max_por_dia_cero_marca_cualquier_entrega_con_punto() -> None:
    [h] = evaluar([en_punto(0, 0)], con(MISMO_PUNTO={"max_por_dia": 0}))
    assert h.detalle["entregas_en_radio"] == 1


# --- rafaga ---------------------------------------------------------------------------------------------


def a_las(
    segundos: int, *, da: str | None = "juan perez", evento_id: uuid.UUID | None = None
) -> EntregaEvaluada:
    return entrega(hora=HORA_BASE + timedelta(seconds=segundos), da_normalizado=da, evento_id=evento_id)


def test_rafaga_dos_a_59_segundos_se_marcan() -> None:
    a, b = a_las(0), a_las(59)
    hallazgos = evaluar([a, b], DEFECTO)
    assert controles(hallazgos) == [C.RAFAGA, C.RAFAGA]
    detalle = {h.evento_id: h.detalle for h in hallazgos}
    assert detalle[a.evento_id] == {"segundos": 59, "min_segundos": 60, "evento_vecino": str(b.evento_id)}
    assert detalle[b.evento_id] == {"segundos": 59, "min_segundos": 60, "evento_vecino": str(a.evento_id)}


def test_rafaga_a_60_segundos_no_se_marca() -> None:
    assert evaluar([a_las(0), a_las(60)], DEFECTO) == []


def test_rafaga_tres_seguidas_se_marcan_una_vez_cada_una() -> None:
    a, b, c = a_las(0), a_las(30), a_las(50)
    hallazgos = evaluar([c, a, b], DEFECTO)
    assert sorted(h.evento_id for h in hallazgos) == sorted([a.evento_id, b.evento_id, c.evento_id])
    medio = next(h for h in hallazgos if h.evento_id == b.evento_id)
    assert medio.detalle["segundos"] == 20
    assert medio.detalle["evento_vecino"] == str(c.evento_id)


def test_rafaga_da_distintos_o_sin_da_no_se_marca() -> None:
    assert evaluar([a_las(0, da="ana"), a_las(10, da="beto")], DEFECTO) == []
    assert evaluar([a_las(0, da=None), a_las(10, da=None)], DEFECTO) == []


def test_rafaga_empate_de_hora_ordena_por_evento_id() -> None:
    menor, mayor = uuid.UUID(int=1), uuid.UUID(int=2)
    hallazgos = evaluar([a_las(0, evento_id=mayor), a_las(0, evento_id=menor)], DEFECTO)
    assert [h.evento_id for h in hallazgos] == [menor, mayor]
    assert [h.detalle["evento_vecino"] for h in hallazgos] == [str(mayor), str(menor)]
    assert all(h.detalle["segundos"] == 0 for h in hallazgos)


def test_rafaga_segundos_fraccionarios() -> None:
    a = entrega(hora=HORA_BASE)
    b = entrega(hora=HORA_BASE + timedelta(seconds=1, milliseconds=500))
    assert {h.detalle["segundos"] for h in evaluar([a, b], DEFECTO)} == {1.5}


def test_rafaga_con_umbral_propio() -> None:
    xs = [a_las(0), a_las(90)]
    assert evaluar(xs, DEFECTO) == []
    assert len(evaluar(xs, con(RAFAGA={"min_segundos": 120}))) == 2


# --- orden (propiedades) --------------------------------------------------------------------------------

_DAS = st.sampled_from(["ana", "beto", "carla"])
_REJILLA = st.tuples(st.integers(0, 3), st.integers(0, 3)).map(
    lambda c: [LAT + c[0] * 1e-4, LNG + c[1] * 1e-4]
)
_COORDENADA = st.one_of(st.none(), _REJILLA)


@st.composite
def entregas(draw: st.DrawFn) -> list[EntregaEvaluada]:
    """0..30 entregas de 3 DA, en un mismo día, con coordenadas en una rejilla de ~11 m o null."""
    ids = draw(st.lists(st.uuids(), max_size=30, unique=True))
    return [
        EntregaEvaluada(
            evento_id=evento_id,
            envio_id=uuid.uuid4(),
            hora=HORA_BASE + timedelta(seconds=draw(st.integers(0, 1800))),
            payload=payload_base(
                da_normalizado=draw(_DAS),
                coordenadas_foto=draw(_COORDENADA),
                coordenadas_reportadas=draw(_COORDENADA),
                origen_datos=draw(st.sampled_from(["REDeliveryApp", "Web", None])),
                tipo_receptor=draw(st.sampled_from(["DESTINATARIO", "OTRO", None])),
                firmante=draw(st.sampled_from(["Ana", "", None])),
            ),
            municipio_llegada="05045",
        )
        for evento_id in ids
    ]


@settings(max_examples=200, deadline=None)
@given(entregas())
def test_orden_evaluar_no_depende_del_orden_de_entrada(xs: list[EntregaEvaluada]) -> None:
    resultado = evaluar(xs, DEFECTO)
    assert evaluar(list(reversed(xs)), DEFECTO) == resultado
    assert evaluar(sorted(xs, key=lambda e: e.evento_id), DEFECTO) == resultado
    claves = [(h.evento_id, h.control) for h in resultado]
    assert len(claves) == len(set(claves))
    assert {h.evento_id for h in resultado} <= {e.evento_id for e in xs}
    assert resultado == sorted(resultado, key=lambda h: (h.dia, h.control, h.evento_id))


@settings(max_examples=200, deadline=None)
@given(entregas())
def test_umbral_cambia_rafaga_mas_alto_es_superconjunto_y_sin_mismo_punto(xs: list[EntregaEvaluada]) -> None:
    def ids(u: UmbralesCalidad, control: ControlCalidad) -> set[uuid.UUID]:
        return {h.evento_id for h in evaluar(xs, u) if h.control is control}

    assert ids(DEFECTO, C.RAFAGA) <= ids(con(RAFAGA={"min_segundos": 120}), C.RAFAGA)
    assert ids(con(MISMO_PUNTO={"activo": False}), C.MISMO_PUNTO) == set()
