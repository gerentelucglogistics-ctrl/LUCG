"""distancia (paridad con scripts/imile_da.py) y sugerir (D-13): nunca confirma; empate o lejos -> sin candidato."""

import uuid

from hypothesis import given
from hypothesis import strategies as st
from imile_da import distancia as distancia_script

from app.modules.liquidacion.calculo import UMBRAL_SUGERENCIA, Candidato, Sugerencia, distancia, sugerir

A = Candidato(uuid.UUID(int=1), "repartidor 01")
B = Candidato(uuid.UUID(int=2), "repartidor 11")
C = Candidato(uuid.UUID(int=3), "repartidor 02")

texto = st.text(alphabet="abc 01", max_size=8)


@given(texto, texto)
def test_distancia_paridad_y_simetria(a: str, b: str) -> None:
    assert distancia(a, b) == distancia_script(a, b)
    assert distancia(a, b) == distancia(b, a)


def test_umbral() -> None:
    assert UMBRAL_SUGERENCIA == 2


def test_exacto() -> None:
    assert sugerir("repartidor 01", [A, B]) == Sugerencia(A.repartidor_id, 0)


def test_empate_sin_candidato() -> None:
    assert sugerir("repartidor 0x", [A, C]) == Sugerencia(None, None)


def test_lejos_sin_candidato() -> None:
    assert sugerir("zzzz", [A]) == Sugerencia(None, None)


def test_mismo_repartidor_no_es_empate() -> None:
    dup = Candidato(A.repartidor_id, "repartidor 01 ")
    assert sugerir("repartidor 01", [A, dup]) == Sugerencia(A.repartidor_id, 0)


def test_vacio() -> None:
    assert sugerir("x", []) == Sugerencia(None, None)


@given(st.permutations([A, B, C]), texto)
def test_sugerir_invariante_al_orden(orden: list[Candidato], da: str) -> None:
    assert sugerir(da, orden) == sugerir(da, [A, B, C])
