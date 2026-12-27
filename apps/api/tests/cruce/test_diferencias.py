"""Diferencias de un día y catálogo de causas (ADR-038 §2 y §6; D-07, D-09)."""

import json
import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.cruce.test_consulta import LLEGADA, Leer, Llave, causa, hace, leer, medicion
from tests.cruce.test_fuentes import llegada

__all__ = ["leer"]  # fixture compartida con las otras lecturas

DIA = hace(0)
RUTA = f"/dias/{DIA}/diferencias"


def valores(
    s: Session,
    medicion_id: uuid.UUID,
    cuenta: uuid.UUID,
    llave: Llave,
    *,
    archivo: list[dict[str, Any]] | None = None,
    plataforma: list[dict[str, Any]] | None = None,
    envio: uuid.UUID | None = None,
) -> None:
    """Una diferencia con sus valores en una medición ya sembrada."""
    s.execute(
        text(
            "insert into app.cruce_diferencias (cuenta_id, medicion_id, dia, guia, concepto, situacion,"
            " envio_id, valor_archivo, valor_plataforma) values (:c, :m, :d, :g, :k, :s, :e,"
            " cast(:a as jsonb), cast(:p as jsonb))"
        ),
        {
            "c": cuenta,
            "m": medicion_id,
            "d": DIA,
            "g": llave[0],
            "k": llave[1],
            "s": llave[2],
            "e": envio,
            "a": None if archivo is None else json.dumps(archivo),
            "p": None if plataforma is None else json.dumps(plataforma),
        },
    )


def test_cada_fila_trae_sus_dos_lados_y_su_envio_si_existe(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    _, envio = llegada(s, c, DIA)
    m = medicion(s, c, DIA, "POR_EXPLICAR")
    reconteo: Llave = ("B-RECONTEO", "RECONTEO", "RECONTEO_NO_COINCIDE")
    valores(s, m, c, LLEGADA, archivo=[{"hora": "2026-10-05T15:10:00-05:00"}])
    valores(
        s,
        m,
        c,
        reconteo,
        envio=envio,
        plataforma=[
            {"total": "recibidos", "situacion": "SOLO_REPORTE"},
            {"total": "pendientes", "situacion": "SOLO_RECONTEO"},
        ],
    )
    ilegible: Llave = ("archivo 1a2b3c4d fila 7", "ARCHIVO", "FILA_ILEGIBLE")
    valores(s, m, c, ilegible, archivo=[{"archivo": "1a2b3c4d", "fila": 7, "motivo": "HORA_ILEGIBLE"}])

    r = leer(RUTA)

    assert (r["total"], r["sin_causa"], r["medicion_id"]) == (3, 3, str(m))
    assert r["situaciones"] == ["ARCHIVO_SIN_PLATAFORMA", "FILA_ILEGIBLE", "RECONTEO_NO_COINCIDE"]
    filas = {f["guia"]: f for f in r["items"]}
    agrupada = filas["B-RECONTEO"]
    assert agrupada["envio_id"] == str(envio) and agrupada["archivo"] == []
    assert [(v["total"], v["situacion"]) for v in agrupada["plataforma"]] == [
        ("recibidos", "SOLO_REPORTE"),
        ("pendientes", "SOLO_RECONTEO"),
    ]
    assert filas["GUIA-L"]["envio_id"] is None and filas["GUIA-L"]["plataforma"] == []
    assert filas["GUIA-L"]["archivo"][0]["hora"] == "2026-10-05T20:10:00Z"
    sin_guia = filas[ilegible[0]]
    assert sin_guia["envio_id"] is None
    assert (sin_guia["archivo"][0]["fila"], sin_guia["archivo"][0]["motivo"]) == (7, "HORA_ILEGIBLE")
    assert all(f["causa"] is None and f["acciones_permitidas"] == ["ANOTAR_CAUSA"] for f in r["items"])
    assert r["acciones_permitidas"] == ["ANOTAR_CAUSAS"]


def test_la_causa_vigente_los_filtros_y_las_acciones_por_rol(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    error: Llave = ("A-ERROR", "ENTREGAS", "APP_SIN_ARCHIVO")
    corregida: Llave = ("B-CORREGIDA", "ENTREGAS", "FECHA_DISTINTA")
    sin: Llave = ("C-SIN", "LLEGADAS", "ARCHIVO_SIN_PLATAFORMA")
    m = medicion(s, c, DIA, "ERROR_PLATAFORMA", diferencias=[error, corregida, sin])
    causa(s, c, DIA, m, error, "ERROR_PLATAFORMA")
    primera = causa(s, c, DIA, m, corregida, "OTRA")
    causa(s, c, DIA, m, corregida, "ERROR_IMILE", reemplaza=primera, nota="La nota que quedó")

    r = leer(RUTA)

    assert [f["guia"] for f in r["items"]] == ["C-SIN", "A-ERROR", "B-CORREGIDA"]
    assert (r["total"], r["sin_causa"]) == (3, 1)
    assert r["acciones_permitidas"] == []  # con una sola no hay lote
    anotada = r["items"][2]["causa"]
    assert (anotada["codigo"], anotada["nombre"]) == ("ERROR_IMILE", "Error en el archivo de IMILE")
    assert (anotada["nota"], bool(anotada["autor"])) == ("La nota que quedó", True)
    assert anotada["registrada_en"].endswith("Z")
    assert [f["acciones_permitidas"] for f in r["items"]] == [["ANOTAR_CAUSA"], [], ["CORREGIR_CAUSA"]]
    superadmin = leer(RUTA, rol="superadministrador")["items"]
    assert superadmin[1]["acciones_permitidas"] == ["CORREGIR_CAUSA"]

    con = leer(RUTA, causa="CON_CAUSA")
    assert ([f["guia"] for f in con["items"]], con["sin_causa"]) == (["A-ERROR", "B-CORREGIDA"], 0)
    solo = leer(RUTA, situacion="FECHA_DISTINTA")
    assert (solo["total"], solo["sin_causa"]) == (1, 0)
    # Las situaciones del día no dependen del filtro: son las opciones del selector.
    assert solo["situaciones"] == ["APP_SIN_ARCHIVO", "ARCHIVO_SIN_PLATAFORMA", "FECHA_DISTINTA"]


def test_tres_paginas_de_200_no_repiten_ni_pierden_guias(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    llaves: list[Llave] = [(f"G{i:04d}", "LLEGADAS", "ARCHIVO_SIN_PLATAFORMA") for i in range(600)]
    m = medicion(s, c, DIA, "POR_EXPLICAR", diferencias=llaves)
    for llave in llaves[:3]:
        causa(s, c, DIA, m, llave, "ERROR_IMILE")

    paginas = [leer(RUTA, causa="SIN_CAUSA", posicion=p, limite=200) for p in (0, 200, 400)]
    todas = [leer(RUTA, posicion=p, limite=200) for p in (0, 200, 400)]

    assert [p["sin_causa"] for p in paginas] == [597] * 3
    assert [p["total"] for p in paginas] == [597] * 3
    guias = [f["guia"] for p in todas for f in p["items"]]
    assert len(guias) == 600 and set(guias) == {llave[0] for llave in llaves}
    assert guias[-3:] == ["G0000", "G0001", "G0002"]
    # El lote cuenta las del filtro: sale también donde la página solo trae anotadas.
    ultima = leer(RUTA, posicion=597, limite=200)
    assert [f["acciones_permitidas"] for f in ultima["items"]] == [["CORREGIR_CAUSA"]] * 3
    assert ultima["acciones_permitidas"] == ["ANOTAR_CAUSAS"]


def test_solo_salen_las_de_la_medicion_vigente_y_ningun_dato_del_destinatario(
    leer: Leer, sesion_lucg: Session, cuenta_imile: uuid.UUID
) -> None:
    s, c = sesion_lucg, cuenta_imile
    _, envio = llegada(s, c, DIA)
    medicion(s, c, DIA, "POR_EXPLICAR", diferencias=[("VIEJA", "LLEGADAS", "VISTO_SIN_ARCHIVO")])
    m = medicion(s, c, DIA, "POR_EXPLICAR", numero=2, motivo="ARCHIVO_LLEGADA")
    # Aunque un valor guardado trajera datos de más, el esquema no los deja salir (T-4.4-35).
    valores(
        s,
        m,
        c,
        LLEGADA,
        envio=envio,
        plataforma=[{"estado": "EN_BODEGA", "nombre": "Ana", "telefono": "3000000000", "direccion": "x"}],
    )

    r = leer(RUTA)

    assert [f["guia"] for f in r["items"]] == ["GUIA-L"]
    assert r["items"][0]["plataforma"][0]["estado"] == "EN_BODEGA"
    claves: set[str] = set()

    def recorrer(v: Any) -> None:
        if isinstance(v, dict):
            claves.update(v)
            for x in v.values():
                recorrer(x)
        elif isinstance(v, list):
            for x in v:
                recorrer(x)

    recorrer(r)
    assert not claves & {"destinatario", "telefono", "direccion", "nombre_destinatario", "documento"}
    assert "Ana" not in json.dumps(r) and "3000000000" not in json.dumps(r)


def test_un_dia_sin_medicion_es_404(leer: Leer) -> None:
    assert leer(RUTA, estado=404)["title"] == "CRUCE_DIA_NO_ENCONTRADO"


@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_sin_permiso_403(leer: Leer, rol: str) -> None:
    leer(RUTA, rol=rol, estado=403)
    leer("/causas", rol=rol, estado=403)


def test_las_causas_activas_en_su_orden(leer: Leer) -> None:
    assert [c["codigo"] for c in leer("/causas")] == [
        "ARCHIVO_TARDIO",
        "REGISTRO_TARDIO",
        "ERROR_OPERACION",
        "ERROR_IMILE",
        "ERROR_PLATAFORMA",
        "OTRA",
    ]
