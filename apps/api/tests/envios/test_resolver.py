"""Pruebas de `resolver_referencia` (R10, D-08): niveles, deduplicación, ambigüedad y RLS.

Se siembra con SQL directo y contexto interno: el trigger de 0004 admite INSERT con la proyección inicial.
Los valores llevan un sufijo aleatorio para no chocar con datos de otras pruebas que corren en paralelo.
"""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.envios.resolver import MAX_CANDIDATOS, Candidato, Resolucion, resolver_referencia
from tests.fabricas import crear_cuenta, fijar_contexto


def valor_unico(prefijo: str) -> str:
    return f"{prefijo}{uuid.uuid4().hex[:10].upper()}"


def sembrar_envio(
    s: Session,
    cuenta_id: uuid.UUID,
    *,
    bultos: tuple[str, ...] = (),
    referencias: tuple[str, ...] = (),
    guia_lucg: str | None = None,
) -> tuple[uuid.UUID, str]:
    """Envío con la proyección por defecto, sus bultos y sus referencias (tipo GUIA_ALIADO).

    Requiere contexto interno."""
    guia = guia_lucg or valor_unico("LUCGT")
    envio_id = uuid.UUID(
        str(
            s.execute(
                text("insert into app.envios (guia_lucg, cuenta_id) values (:g, :c) returning id"),
                {"g": guia, "c": cuenta_id},
            ).scalar_one()
        )
    )
    for codigo in bultos:
        s.execute(
            text("insert into app.bultos (envio_id, cuenta_id, codigo) values (:e, :c, :v)"),
            {"e": envio_id, "c": cuenta_id, "v": codigo},
        )
    for valor in referencias:
        s.execute(
            text(
                "insert into app.referencias_externas (envio_id, cuenta_id, tipo, valor)"
                " values (:e, :c, 'GUIA_ALIADO', :v)"
            ),
            {"e": envio_id, "c": cuenta_id, "v": valor},
        )
    return envio_id, guia


def ids(r: Resolucion) -> set[uuid.UUID]:
    return {c.envio_id for c in r.candidatos}


def test_resuelve_por_guia_lucg(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    envio, guia = sembrar_envio(sesion_lucg, cuenta)
    r = resolver_referencia(sesion_lucg, guia)
    assert r.resultado == "ENCONTRADO"
    assert r.nivel == "guia_lucg"
    assert r.candidatos == (Candidato(envio, cuenta, guia, "GUIA_CREADA"),)


def test_resuelve_por_bulto_sin_duplicar(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    codigo = valor_unico("BUL")
    envio, _ = sembrar_envio(sesion_lucg, cuenta, bultos=(codigo, valor_unico("OTRO")))
    r = resolver_referencia(sesion_lucg, codigo)
    assert (r.resultado, r.nivel) == ("ENCONTRADO", "bulto")
    assert len(r.candidatos) == 1
    assert r.candidatos[0].envio_id == envio


def test_dedup_bulto_y_referencia_iguales_un_candidato(sesion_lucg: Session) -> None:
    """Caso D-07: el código del bulto coincide con la guía del aliado del mismo envío.

    La unicidad de bultos es por envío (0018, ADR-026): un mismo envío no repite código de bulto, así que la
    deduplicación se prueba con bulto + referencia."""
    cuenta = crear_cuenta(sesion_lucg)
    codigo = valor_unico("DUP")
    envio, _ = sembrar_envio(sesion_lucg, cuenta, bultos=(codigo,), referencias=(codigo,))
    r = resolver_referencia(sesion_lucg, codigo)
    assert (r.resultado, r.nivel) == ("ENCONTRADO", "bulto")
    assert ids(r) == {envio}
    assert len(r.candidatos) == 1


def test_resuelve_por_referencia(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    guia_aliado = valor_unico("ALI")
    envio, _ = sembrar_envio(sesion_lucg, cuenta, referencias=(guia_aliado,))
    r = resolver_referencia(sesion_lucg, guia_aliado)
    assert (r.resultado, r.nivel) == ("ENCONTRADO", "referencia")
    assert ids(r) == {envio}


def test_orden_bulto_gana_a_referencia(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    valor = valor_unico("ORD")
    envio_a, _ = sembrar_envio(sesion_lucg, cuenta, bultos=(valor,))
    envio_b, _ = sembrar_envio(sesion_lucg, cuenta, referencias=(valor,))
    r = resolver_referencia(sesion_lucg, valor)
    assert (r.resultado, r.nivel) == ("ENCONTRADO", "bulto")
    assert ids(r) == {envio_a}
    assert envio_b not in ids(r)


def test_orden_guia_lucg_gana_a_bulto(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    valor = valor_unico("LUCGX")
    envio_a, _ = sembrar_envio(sesion_lucg, cuenta, guia_lucg=valor)
    sembrar_envio(sesion_lucg, cuenta, bultos=(valor,))
    r = resolver_referencia(sesion_lucg, valor)
    assert (r.resultado, r.nivel) == ("ENCONTRADO", "guia_lucg")
    assert ids(r) == {envio_a}


def test_ambiguo_mismo_bulto_en_dos_cuentas(sesion_lucg: Session) -> None:
    cuenta_a, cuenta_b = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    codigo = valor_unico("AMB")
    envio_a, _ = sembrar_envio(sesion_lucg, cuenta_a, bultos=(codigo,))
    envio_b, _ = sembrar_envio(sesion_lucg, cuenta_b, bultos=(codigo,))
    r = resolver_referencia(sesion_lucg, codigo)
    assert (r.resultado, r.nivel) == ("AMBIGUO", "bulto")
    assert {(c.envio_id, c.cuenta_id) for c in r.candidatos} == {(envio_a, cuenta_a), (envio_b, cuenta_b)}


def test_cuenta_id_explicito_desambigua(sesion_lucg: Session) -> None:
    cuenta_a, cuenta_b = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    codigo = valor_unico("CTA")
    sembrar_envio(sesion_lucg, cuenta_a, bultos=(codigo,))
    envio_b, _ = sembrar_envio(sesion_lucg, cuenta_b, bultos=(codigo,))
    r = resolver_referencia(sesion_lucg, codigo, cuenta_id=cuenta_b)
    assert (r.resultado, r.nivel) == ("ENCONTRADO", "bulto")
    assert r.candidatos[0].envio_id == envio_b
    assert r.candidatos[0].cuenta_id == cuenta_b


def test_rls_cuenta_solo_ve_lo_propio(sesion_lucg: Session) -> None:
    cuenta_a, cuenta_b = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    codigo = valor_unico("RLS")
    envio_a, _ = sembrar_envio(sesion_lucg, cuenta_a, bultos=(codigo,))
    sembrar_envio(sesion_lucg, cuenta_b, bultos=(codigo,))
    fijar_contexto(sesion_lucg, "cuenta", cuenta_a, [])
    r = resolver_referencia(sesion_lucg, codigo)
    assert (r.resultado, r.nivel) == ("ENCONTRADO", "bulto")
    assert {(c.envio_id, c.cuenta_id) for c in r.candidatos} == {(envio_a, cuenta_a)}


def test_rls_valor_de_otra_cuenta_no_encontrado(sesion_lucg: Session) -> None:
    cuenta_a, cuenta_b = crear_cuenta(sesion_lucg), crear_cuenta(sesion_lucg)
    guia_aliado = valor_unico("SOLOB")
    _, guia_b = sembrar_envio(sesion_lucg, cuenta_b, referencias=(guia_aliado,))
    fijar_contexto(sesion_lucg, "cuenta", cuenta_a, [])
    for valor in (guia_aliado, guia_b):
        r = resolver_referencia(sesion_lucg, valor)
        assert r == Resolucion("NO_ENCONTRADO", None, ())


def test_normaliza_espacios(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    guia_aliado = valor_unico("GUIA")
    envio, _ = sembrar_envio(sesion_lucg, cuenta, referencias=(guia_aliado,))
    r = resolver_referencia(sesion_lucg, f"  {guia_aliado}  ")
    assert r.resultado == "ENCONTRADO"
    assert ids(r) == {envio}


@pytest.mark.parametrize("valor", ["", "   ", "X" * 101])
def test_normaliza_rechaza_vacio_o_largo(sesion_lucg: Session, valor: str) -> None:
    with pytest.raises(ErrorDominio) as exc:
        resolver_referencia(sesion_lucg, valor)
    assert exc.value.codigo == "REFERENCIA_INVALIDA"
    assert exc.value.status == 422


def test_normaliza_acepta_cien_caracteres(sesion_lucg: Session) -> None:
    r = resolver_referencia(sesion_lucg, "Y" * 100)
    assert r.resultado == "NO_ENCONTRADO"


def test_normaliza_sin_like(sesion_lucg: Session) -> None:
    cuenta = crear_cuenta(sesion_lucg)
    guia_aliado = valor_unico("GUIA")
    sembrar_envio(sesion_lucg, cuenta, referencias=(guia_aliado,), bultos=(valor_unico("B"),))
    for comodin in (guia_aliado[:6] + "%", guia_aliado[:-1] + "_", "%"):
        assert resolver_referencia(sesion_lucg, comodin).resultado == "NO_ENCONTRADO"


def test_no_encontrado(sesion_lucg: Session) -> None:
    r = resolver_referencia(sesion_lucg, valor_unico("NADA"))
    assert r == Resolucion("NO_ENCONTRADO", None, ())
    assert r.truncado is False


def test_ambiguo_acotado_a_cincuenta_candidatos(sesion_lucg: Session) -> None:
    """Code-review ola 6: los candidatos de un AMBIGUO se acotan; `truncado` avisa que hay más."""
    codigo = valor_unico("TOPE")
    for _ in range(MAX_CANDIDATOS + 1):
        sembrar_envio(sesion_lucg, crear_cuenta(sesion_lucg), bultos=(codigo,))
    r = resolver_referencia(sesion_lucg, codigo)
    assert (r.resultado, r.nivel) == ("AMBIGUO", "bulto")
    assert len(r.candidatos) == MAX_CANDIDATOS == 50
    assert r.truncado is True


def test_ambiguo_justo_en_el_tope_no_trunca(sesion_lucg: Session) -> None:
    codigo = valor_unico("TOPE")
    for _ in range(MAX_CANDIDATOS):
        sembrar_envio(sesion_lucg, crear_cuenta(sesion_lucg), bultos=(codigo,))
    r = resolver_referencia(sesion_lucg, codigo)
    assert (r.resultado, len(r.candidatos)) == ("AMBIGUO", MAX_CANDIDATOS)
    assert r.truncado is False
