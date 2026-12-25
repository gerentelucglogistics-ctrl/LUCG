"""El reconteo no conoce las devoluciones: compara `vencidos` con la suma de los dos grupos (4.1)."""

from typing import Any

import imile_reconteo as rc
import pytest

BASE: dict[str, Any] = {
    "entregas": {"total": 9},
    "pendientes_al_corte": 5,
    "vencidos": [{}, {}],
    "tarde": [{}],
}
SIN_GRUPO = {"entregas": 9, "vencidos": 2, "tarde": 1, "pendientes_al_corte": 5}


def test_suma_los_dos_grupos_de_vencidos() -> None:
    conteos = rc._conteos_reporte({"reporte": {**BASE, "vencidos_en_devolucion": [{}, {}, {}]}})
    assert conteos == {**SIN_GRUPO, "vencidos": 5}


@pytest.mark.parametrize("extra", [{}, {"vencidos_en_devolucion": None}, {"vencidos_en_devolucion": []}])
def test_grupo_ausente_null_o_vacio_no_cambia_nada(extra: dict[str, Any]) -> None:
    assert rc._conteos_reporte({**BASE, **extra}) == SIN_GRUPO


def test_grupo_mal_formado_falla_fuerte() -> None:
    with pytest.raises(rc.Fallo):
        rc._conteos_reporte({**BASE, "vencidos_en_devolucion": 3})


def test_sin_la_lista_de_vencidos_sigue_fallando() -> None:
    sin_vencidos = {k: v for k, v in BASE.items() if k != "vencidos"}
    with pytest.raises(rc.Fallo, match="vencidos"):
        rc._conteos_reporte({**sin_vencidos, "vencidos_en_devolucion": [{}]})
